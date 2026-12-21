"""Modèle de jobs MCP local YourCut : start/status/cancel + progression.

P0-2 de ``docs/parite/ia.md`` : captions/voix/scènes/rendu/QA sont des
moteurs lents ; le transport stdio synchrone ne doit pas bloquer un
appel pendant leur exécution. Ce module fournit le modèle commun :

- un job est démarré par ``job_start`` (kind allowlisté, paramètres
  typés bornés, clé d'idempotence obligatoire), exécuté dans un pool
  de threads borné **dans le processus serveur local** (aucun réseau,
  aucun sous-processus lancé par ce module) ;
- ``job_status`` / ``job_list`` exposent état, progression monotone
  0..1, message FR, résultat ou erreur typée — jamais de chemin, de
  stack ni de paramètre brut ;
- ``job_cancel`` est coopératif : un job en file ne démarre jamais,
  un job en cours reçoit un événement d'annulation que le handler
  doit consulter (``ctx.check_cancelled()`` / ``ctx.progress()`` le
  lève). Un job annulé ou en échec ne publie **aucun résultat
  partiel** (``result=None``) ;
- idempotence : même clé + même kind/paramètres = même job renvoyé
  (pas de double génération) ; même clé + paramètres différents =
  ``idempotency_conflict`` ;
- les kinds sont enregistrés par l'opérateur du serveur (code local
  de confiance), jamais par le client MCP. Un kind déclaré avec un
  niveau d'approbation autre que ``none`` (voix/rendu/export :
  approbation renforcée) est refusé au démarrage tant qu'il n'est
  pas lié à un plan approuvé : fail-closed, pas de contournement
  par les jobs.

Store persistant (``store_path``, branché par le serveur sur
``<root>/.yourcut-mcp/jobs.json``) : chaque transition (démarrage,
progression, annulation, fin) est écrite atomiquement (tmp + fsync +
replace, 0600 au mieux). Au redémarrage, les jobs terminés et leurs
clés d'idempotence (hash seul, jamais la clé brute) sont relus tels
quels ; un job ``queued``/``running`` interrompu par l'arrêt devient
``failed``/``job_interrupted`` sans résultat partiel — jamais relancé
en silence, l'utilisateur relance avec une nouvelle clé. Un store
corrompu est mis en quarantaine (``.corrupt-<horodatage>``) et signalé
par ``store_warning_fr`` dans ``job_list``, pas effacé en silence.
Sans ``store_path`` : mémoire seule (tests unitaires du manager).
Rétention bornée : les jobs terminés les plus anciens sont purgés
au-delà de ``max_retained`` (store inclus).
"""

from __future__ import annotations

import copy
import hashlib
import os
import json
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.mcp.guard import raw_argument_key

__all__ = [
    "JOB_KIND_RE",
    "JobCancelled",
    "JobContext",
    "JobError",
    "JobManager",
]

JOB_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_MAX_PARAMS_BYTES = 64 * 1024
_MAX_MESSAGE_CHARS = 300
_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})


class JobError(Exception):
    """Refus/erreur typé de job. ``code`` est le contrat stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class JobCancelled(Exception):
    """Levée dans le handler quand l'annulation coopérative est demandée."""


def _invalid(message: str) -> JobError:
    return JobError("invalid_argument", message)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


@dataclass
class _Job:
    job_id: str
    kind: str
    params: dict[str, Any]
    request_hash: str
    status: str = "queued"  # queued|running|succeeded|failed|cancelled
    progress: float = 0.0
    message_fr: str = "En file d'attente."
    result: Optional[dict[str, Any]] = None
    error: Optional[dict[str, str]] = None
    created_at: str = field(default_factory=_now_iso)
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    key_hash: str = ""
    approval_ref: Optional[str] = None

    def public(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "kind": self.kind,
            "status": self.status,
            "progress": round(self.progress, 4),
            "message_fr": self.message_fr,
            "result": copy.deepcopy(self.result),
            "error": copy.deepcopy(self.error),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "cancel_requested": self.cancel_event.is_set(),
            "approval_ref": self.approval_ref,
        }

    def stored(self) -> dict[str, Any]:
        """Forme persistée (interne : params + hash de clé, jamais la clé)."""
        return {**self.public(), "params": copy.deepcopy(self.params),
                "request_hash": self.request_hash,
                "key_hash": self.key_hash}


class JobContext:
    """Poignée donnée au handler : progression + annulation coopérative."""

    def __init__(self, manager: "JobManager", job: _Job) -> None:
        self._manager = manager
        self._job = job

    @property
    def job_id(self) -> str:
        return self._job.job_id

    @property
    def cancelled(self) -> bool:
        return self._job.cancel_event.is_set()

    def check_cancelled(self) -> None:
        if self.cancelled:
            raise JobCancelled()

    def progress(self, value: float, message_fr: Optional[str] = None) -> None:
        """Progression monotone 0..1 ; lève JobCancelled si annulé."""
        self.check_cancelled()
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or value != value or value in (float("inf"), float("-inf")):
            raise _invalid("progression : nombre fini attendu")
        with self._manager._lock:
            # Monotone : un handler ne fait jamais reculer la barre.
            self._job.progress = max(self._job.progress,
                                     min(1.0, max(0.0, float(value))))
            if message_fr is not None:
                if not isinstance(message_fr, str) \
                        or len(message_fr) > _MAX_MESSAGE_CHARS:
                    raise _invalid("message_fr trop long ou invalide")
                self._job.message_fr = message_fr
        self._manager._persist_best_effort()


# Handler : (ctx, params) -> dict JSON-sérialisable (résultat public,
# sans chemin ni secret ; le manager le vérifie avant publication).
JobHandler = Callable[[JobContext, Mapping[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class _Kind:
    handler: JobHandler
    approval_level: str = "none"  # none|plan|enhanced
    validate: Optional[Callable[[Mapping[str, Any]], dict[str, Any]]] = None


class JobManager:
    """Pool borné + registre de kinds allowlistés + idempotence."""

    def __init__(self, *, max_workers: int = 2, max_retained: int = 100,
                 max_active: int = 16,
                 store_path: "str | Path | None" = None) -> None:
        if not 1 <= max_workers <= 8:
            raise ValueError("max_workers entre 1 et 8")
        # RLock : list() appelle kinds() sous le verrou (un Lock
        # simple deadlockait job_list, prouvé par test_jobs_render_export).
        self._lock = threading.RLock()
        self._kinds: dict[str, _Kind] = {}
        self._jobs: dict[str, _Job] = {}
        self._by_key: dict[str, str] = {}  # hash(clé) -> job_id
        self._max_retained = max_retained
        self._max_active = max_active
        self._store_path = Path(store_path) if store_path else None
        self.store_warning_fr: Optional[str] = None
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="yourcut-job")
        self._closed = False
        if self._store_path is not None:
            self._load_store()

    # -- store persistant ---------------------------------------------------

    def _load_store(self) -> None:
        path = self._store_path
        assert path is not None
        if not path.is_file() or path.is_symlink():
            if path.is_symlink():
                self.store_warning_fr = (
                    "Store de jobs ignoré : lien symbolique refusé.")
            return
        try:
            if path.stat().st_size > 16 * 1024 * 1024:
                raise ValueError("store trop volumineux")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) \
                    or data.get("schema") != "yourcut.jobs/v1" \
                    or not isinstance(data.get("jobs"), list):
                raise ValueError("schéma de store inconnu")
            jobs = [self._job_from_stored(entry)
                    for entry in data["jobs"][:1000]]
        except (OSError, ValueError, TypeError, KeyError):
            # Quarantaine, jamais d'effacement silencieux ni de crash du
            # serveur de lecture pour un store illisible.
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            try:
                os.replace(path, path.with_name(
                    f"{path.name}.corrupt-{stamp}"))
            except OSError:
                pass
            self.store_warning_fr = (
                "Store de jobs illisible mis en quarantaine "
                f"({path.name}.corrupt-{stamp}) ; historique reparti "
                "à vide, aucun job relancé.")
            return
        interrupted = False
        for job in jobs:
            if job.status not in _TERMINAL:
                job.status = "failed"
                job.result = None
                job.error = {
                    "code": "job_interrupted",
                    "message": "Job interrompu par l'arrêt du serveur "
                               "local ; aucun résultat partiel publié. "
                               "Relancer avec une nouvelle "
                               "idempotency_key."}
                job.message_fr = "Interrompu par l'arrêt du serveur."
                job.finished_at = _now_iso()
                interrupted = True
            self._jobs[job.job_id] = job
            if job.key_hash:
                self._by_key[job.key_hash] = job.job_id
        self._purge_locked()
        if interrupted:
            self._persist_best_effort()

    @staticmethod
    def _job_from_stored(entry: Any) -> _Job:
        if not isinstance(entry, dict):
            raise ValueError("entrée de job invalide")
        job_id, kind = entry.get("job_id"), entry.get("kind")
        if not isinstance(job_id, str) \
                or not re.fullmatch(r"job_[0-9a-f]{24}", job_id) \
                or not isinstance(kind, str) or not JOB_KIND_RE.match(kind):
            raise ValueError("identifiant de job invalide")
        status = entry.get("status")
        if status not in ("queued", "running", *_TERMINAL):
            raise ValueError("statut de job invalide")
        params = entry.get("params")
        if not isinstance(params, dict) \
                or raw_argument_key(params) is not None:
            raise ValueError("params de job invalides")
        progress = entry.get("progress", 0.0)
        if isinstance(progress, bool) \
                or not isinstance(progress, (int, float)) \
                or not 0.0 <= float(progress) <= 1.0:
            raise ValueError("progression invalide")
        result, error = entry.get("result"), entry.get("error")
        if result is not None and not isinstance(result, dict):
            raise ValueError("résultat invalide")
        if error is not None and not isinstance(error, dict):
            raise ValueError("erreur invalide")
        job = _Job(job_id=job_id, kind=kind, params=params,
                   request_hash=str(entry.get("request_hash") or ""),
                   status=status, progress=float(progress),
                   message_fr=str(entry.get("message_fr") or "")[:300],
                   result=result, error=error,
                   created_at=str(entry.get("created_at") or _now_iso()),
                   started_at=entry.get("started_at"),
                   finished_at=entry.get("finished_at"),
                   key_hash=str(entry.get("key_hash") or ""),
                   approval_ref=entry.get("approval_ref"))
        if entry.get("cancel_requested"):
            job.cancel_event.set()
        return job

    def _persist_locked(self) -> None:
        """Écrit le store atomiquement. Appelé sous ``self._lock``.

        Lève JobError si l'écriture échoue : un job sensible ne doit
        pas démarrer sans trace durable.
        """
        if self._store_path is None:
            return
        payload = {"schema": "yourcut.jobs/v1",
                   "jobs": [job.stored() for job in sorted(
                       self._jobs.values(), key=lambda j: j.created_at)]}
        data = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          allow_nan=False).encode("utf-8")
        path = self._store_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise JobError(
                "job_store_unavailable",
                "Store de jobs persistant indisponible "
                f"({type(exc).__name__}) : rien démarré.") from exc

    def _persist_best_effort_locked(self) -> None:
        try:
            self._persist_locked()
        except JobError as exc:
            self.store_warning_fr = exc.message

    def _persist_best_effort(self) -> None:
        """Transitions en cours de job : un échec d'écriture ne doit pas
        tuer le handler ; il est signalé dans ``store_warning_fr``."""
        if self._store_path is None:
            return
        with self._lock:
            self._persist_best_effort_locked()

    # -- enregistrement (opérateur serveur, jamais le client) -----------

    def register(self, kind: str, handler: JobHandler, *,
                 approval_level: str = "none",
                 validate: Optional[
                     Callable[[Mapping[str, Any]], dict[str, Any]]] = None,
                 ) -> None:
        if not isinstance(kind, str) or not JOB_KIND_RE.match(kind):
            raise ValueError(f"kind de job invalide : {kind!r}")
        if approval_level not in ("none", "plan", "enhanced"):
            raise ValueError("approval_level : none|plan|enhanced")
        if not callable(handler):
            raise ValueError("handler callable requis")
        with self._lock:
            if kind in self._kinds:
                raise ValueError(f"kind déjà enregistré : {kind}")
            self._kinds[kind] = _Kind(handler, approval_level, validate)

    def kinds(self) -> list[dict[str, str]]:
        with self._lock:
            return [{"kind": name, "approval_level": spec.approval_level}
                    for name, spec in sorted(self._kinds.items())]

    # -- cycle de vie ------------------------------------------------------

    def start(self, kind: Any, params: Any, *,
              idempotency_key: Any) -> dict[str, Any]:
        """Démarrage client : les kinds à approbation sont refusés ici."""
        return self._start(kind, params, idempotency_key=idempotency_key,
                           approval_ref=None)

    def start_approved(self, kind: Any, params: Any, *,
                       idempotency_key: Any,
                       approval_ref: str) -> dict[str, Any]:
        """Démarrage après approbation humaine vérifiée par le serveur.

        Réservé au code serveur local (jamais un outil MCP) : l'appelant
        a déjà fait vérifier l'approbation renforcée liée aux paramètres
        exacts (``execute_approved_action``). ``approval_ref`` (id de la
        demande approuvée) est journalisé dans le job et le store.
        """
        if not isinstance(approval_ref, str) or not approval_ref:
            raise _invalid("approval_ref requis pour start_approved")
        return self._start(kind, params, idempotency_key=idempotency_key,
                           approval_ref=approval_ref)

    def _start(self, kind: Any, params: Any, *,
               idempotency_key: Any,
               approval_ref: Optional[str]) -> dict[str, Any]:
        if not isinstance(kind, str) or not JOB_KIND_RE.match(kind):
            raise _invalid("kind : identifiant de job attendu")
        if not isinstance(idempotency_key, str) \
                or not 1 <= len(idempotency_key) <= 256:
            raise _invalid("idempotency_key : chaîne de 1 à 256 requise")
        if params is None:
            params = {}
        if not isinstance(params, Mapping):
            raise _invalid("params : objet attendu")
        if raw_argument_key(params) is not None:
            raise _invalid("Argument d'exécution brute refusé dans params.")
        try:
            params_bytes = _canonical(dict(params))
        except (TypeError, ValueError):
            raise _invalid("params : JSON canonique requis "
                           "(pas de flottant non fini)") from None
        if len(params_bytes) > _MAX_PARAMS_BYTES:
            raise _invalid("params trop volumineux (> 64 Kio)")
        with self._lock:
            spec = self._kinds.get(kind)
            if spec is None:
                raise JobError(
                    "job_kind_not_available",
                    f"Kind de job non branché dans ce serveur local : "
                    f"{kind}. Kinds disponibles : "
                    f"{', '.join(sorted(self._kinds)) or 'aucun'}.")
            if spec.approval_level != "none" and approval_ref is None:
                # Voix/rendu/export via job_start direct : jamais sans
                # approbation renforcée vérifiée par le serveur
                # (render_create/export passent par start_approved).
                raise JobError(
                    "plan_approval_required",
                    f"Le kind {kind} exige une approbation "
                    f"{spec.approval_level} liée aux paramètres exacts "
                    "(outil dédié, approbation humaine hors MCP) ; "
                    "job_start ne contourne pas l'approbation.")
            clean = dict(params)
            if spec.validate is not None:
                clean = spec.validate(clean)
                if not isinstance(clean, dict):
                    raise _invalid("validateur de kind : dict attendu")
            request_hash = "sha256:" + hashlib.sha256(_canonical(
                {"kind": kind, "params": clean})).hexdigest()
            key_hash = hashlib.sha256(
                idempotency_key.encode("utf-8")).hexdigest()
            existing_id = self._by_key.get(key_hash)
            if existing_id is not None and existing_id in self._jobs:
                existing = self._jobs[existing_id]
                if existing.request_hash != request_hash:
                    raise JobError(
                        "idempotency_conflict",
                        "Même idempotency_key, requête différente : "
                        "refusé, rien relancé.")
                return {**existing.public(), "replayed": True}
            active = sum(1 for j in self._jobs.values()
                          if j.status not in _TERMINAL)
            if active >= self._max_active:
                raise JobError(
                    "job_limit_exceeded",
                    f"Trop de jobs actifs ({active}) : attendre ou "
                    "annuler avant d'en lancer d'autres.")
            if self._closed:
                raise JobError("job_not_available",
                               "Gestionnaire de jobs arrêté.")
            job = _Job(job_id="job_" + uuid.uuid4().hex[:24], kind=kind,
                       params=copy.deepcopy(clean),
                       request_hash=request_hash, key_hash=key_hash,
                       approval_ref=approval_ref)
            self._jobs[job.job_id] = job
            self._by_key[key_hash] = job.job_id
            self._purge_locked()
            try:
                # Trace durable avant exécution : un crash ensuite laisse
                # un job_interrupted honnête, pas un job fantôme.
                self._persist_locked()
            except JobError:
                del self._jobs[job.job_id]
                self._by_key.pop(key_hash, None)
                raise
            public = {**job.public(), "replayed": False}
        self._executor.submit(self._run, job, spec)
        return public

    def _run(self, job: _Job, spec: _Kind) -> None:
        with self._lock:
            if job.cancel_event.is_set() or job.status == "cancelled":
                job.status = "cancelled"
                job.message_fr = "Annulé avant démarrage."
                job.finished_at = _now_iso()
                self._persist_best_effort_locked()
                return
            job.status = "running"
            job.started_at = _now_iso()
            job.message_fr = "En cours."
            self._persist_best_effort_locked()
        ctx = JobContext(self, job)
        try:
            result = spec.handler(ctx, copy.deepcopy(job.params))
            ctx.check_cancelled()
            if not isinstance(result, dict):
                raise JobError("job_failed",
                               "Le moteur a renvoyé un résultat invalide.")
            _canonical(result)  # JSON-sérialisable, sans NaN
            # Aucun chemin/secret ne sort par un résultat de job.
            for key in _walk_keys(result):
                if key.lower() in ("path", "paths", "absolute_path",
                                   "file_path", "url", "api_key", "token",
                                   "secret", "password", "credential"):
                    raise JobError(
                        "job_failed",
                        "Résultat de job refusé : champ interdit "
                        f"({key}).")
        except JobCancelled:
            with self._lock:
                job.status = "cancelled"
                job.result = None
                job.message_fr = "Annulé ; aucun résultat partiel publié."
                job.finished_at = _now_iso()
                self._persist_best_effort_locked()
            return
        except JobError as exc:
            self._fail(job, exc.code, exc.message)
            return
        except Exception as exc:  # jamais de stack/chemin vers le client
            self._fail(job, "job_failed",
                       f"Échec du moteur ({type(exc).__name__}) ; "
                       "aucun résultat partiel publié.")
            return
        with self._lock:
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.result = None
                job.message_fr = "Annulé ; aucun résultat partiel publié."
            else:
                job.status = "succeeded"
                job.progress = 1.0
                job.result = result
                job.message_fr = "Terminé."
            job.finished_at = _now_iso()
            self._persist_best_effort_locked()

    def _fail(self, job: _Job, code: str, message: str) -> None:
        with self._lock:
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.message_fr = "Annulé ; aucun résultat partiel publié."
            else:
                job.status = "failed"
                job.error = {"code": code, "message": message}
                job.message_fr = "Échec ; aucun résultat partiel publié."
            job.result = None
            job.finished_at = _now_iso()
            self._persist_best_effort_locked()

    def status(self, job_id: Any) -> dict[str, Any]:
        job = self._get(job_id)
        with self._lock:
            return job.public()

    def list(self, *, limit: int = 50) -> dict[str, Any]:
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 200:
            raise _invalid("limit : entier entre 1 et 200")
        with self._lock:
            jobs = sorted(self._jobs.values(),
                          key=lambda j: j.created_at, reverse=True)
            page = [j.public() for j in jobs[:limit]]
            return {"jobs": page, "total": len(jobs), "limit": limit,
                    "truncated": len(jobs) > limit,
                    "persistent_store": self._store_path is not None,
                    "store_warning_fr": self.store_warning_fr,
                    "kinds": self.kinds()}

    def cancel(self, job_id: Any) -> dict[str, Any]:
        """Annulation coopérative ; terminal = renvoyé tel quel."""
        job = self._get(job_id)
        with self._lock:
            if job.status in _TERMINAL:
                return job.public()
            job.cancel_event.set()
            if job.status == "queued":
                job.status = "cancelled"
                job.message_fr = "Annulé avant démarrage."
                job.finished_at = _now_iso()
            else:
                job.message_fr = "Annulation demandée…"
            self._persist_best_effort_locked()
            return job.public()

    def _get(self, job_id: Any) -> _Job:
        if not isinstance(job_id, str) or not job_id:
            raise _invalid("job_id : chaîne requise")
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise JobError(
                "job_not_found",
                "Job inconnu dans le store local (jamais démarré, "
                "ou purgé de la rétention).")
        return job

    def _purge_locked(self) -> None:
        terminal = [j for j in self._jobs.values()
                    if j.status in _TERMINAL]
        excess = len(terminal) - self._max_retained
        if excess <= 0:
            return
        for job in sorted(terminal, key=lambda j: j.created_at)[:excess]:
            del self._jobs[job.job_id]
            # La clé d'idempotence du job purgé est libérée avec lui.
            self._by_key = {k: v for k, v in self._by_key.items()
                            if v != job.job_id}

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for job in self._jobs.values():
                if job.status not in _TERMINAL:
                    job.cancel_event.set()
        self._executor.shutdown(wait=False, cancel_futures=True)


def _walk_keys(value: Any):
    stack = [value]
    seen = 0
    while stack and seen < 100_000:
        node = stack.pop()
        seen += 1
        if isinstance(node, dict):
            for key, sub in node.items():
                if isinstance(key, str):
                    yield key
                stack.append(sub)
        elif isinstance(node, list):
            stack.extend(node)
