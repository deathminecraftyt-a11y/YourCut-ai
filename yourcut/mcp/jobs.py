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
- ``job_priority_set`` réordonne réellement la file : priorité
  entière -10..10 (défaut 0, plus haut = plus tôt), FIFO à priorité
  égale, aucun vieillissement automatique (file bornée par
  ``max_active``). Seul un job ``queued`` peut changer de priorité ;
  un job en cours/terminé est refusé ``job_not_queued``, jamais un
  faux succès. ``job_start`` accepte la même priorité initiale ;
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

Propriété du store (CLI bout en bout) : le premier processus vivant
prend un verrou fichier (``jobs.json.owner.lock``) et seul il exécute
la file et convertit les jobs interrompus au redémarrage. Un second
processus (ex. un appel CLI pendant que le serveur MCP vit) s'attache
en lecture + ``job_priority_set``/``job_cancel`` sur le store : il ne
marque rien interrompu, ne démarre aucun job (refus typé
``job_store_owned``) et écrit la priorité sous mutex fichier
(``jobs.json.mutex``) ; le propriétaire relit les changements
externes de priorité/annulation avant chaque choix de job et avant
chaque persistance, donc l'ordre réel d'exécution suit. Sans cela,
changer une priorité depuis la CLI serait un faux succès.

Activation différée (``defer_store_activation``, branchée par le
serveur MCP dans tous les scopes) : construire le manager ne crée ni
le dossier ``.yourcut-mcp`` ni le verrou, et ne reprend rien — la
lecture (``status``/``list``) lit un instantané du store s'il existe,
sans aucune écriture (quarantaine d'un store corrompu et persistance
des jobs interrompus sont différées, seul l'affichage les signale).
La première soumission valide, persistance ou mutation
(``job_priority_set``/``job_cancel``) active le store : mkdir,
verrou de propriété, reprise complète, puis workers si propriétaire.
Un serveur en lecture seule ne crée donc jamais d'inbox. Sans
l'option, un store déjà présent est repris dès la construction
(contrat historique des tests directs) ; un store absent est aussi
différé jusqu'à la première écriture.
"""

from __future__ import annotations

import copy
import hashlib
import os
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.mcp.guard import raw_argument_key

__all__ = [
    "JOB_KIND_RE",
    "PRIORITY_MIN",
    "PRIORITY_MAX",
    "JobCancelled",
    "JobContext",
    "JobError",
    "JobManager",
]

JOB_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_MAX_PARAMS_BYTES = 64 * 1024
_MAX_MESSAGE_CHARS = 300
_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
PRIORITY_MIN = -10
PRIORITY_MAX = 10


def _check_priority(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not PRIORITY_MIN <= value <= PRIORITY_MAX:
        raise _invalid(
            f"priority : entier entre {PRIORITY_MIN} et "
            f"{PRIORITY_MAX} requis")
    return value


def _try_lock(fd: int) -> bool:
    """Verrou fichier exclusif non bloquant (POSIX/Windows)."""
    try:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except ImportError:
        pass
    except OSError:
        return False
    try:
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return True
    except (ImportError, OSError):
        return False


def _lock_blocking(fd: int) -> None:
    try:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    except ImportError:
        pass
    import msvcrt
    msvcrt.locking(fd, msvcrt.LK_LOCK, 1)


def _unlock(fd: int) -> None:
    try:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    except ImportError:
        pass
    try:
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except (ImportError, OSError):
        pass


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
    priority: int = 0
    seq: int = 0  # ordre d'arrivée, départage FIFO à priorité égale

    def public(self) -> dict[str, Any]:
        # ETA honnête (vague 8) : extrapolée de la progression réelle
        # seulement si le job tourne avec une progression mesurable ;
        # sinon null + base explicite, jamais un chiffre inventé.
        eta_s: Optional[float] = None
        elapsed_s: Optional[float] = None
        if self.status in ("succeeded", "failed", "cancelled"):
            eta_s, eta_basis = 0.0, "terminal"
        elif self.status == "running" and self.started_at:
            try:
                started = datetime.fromisoformat(self.started_at)
                elapsed_s = max(
                    0.0, (datetime.now(timezone.utc)
                          - started).total_seconds())
            except ValueError:
                elapsed_s = None
            if elapsed_s is not None and self.progress >= 0.02:
                eta_s = round(
                    elapsed_s * (1.0 - self.progress) / self.progress, 1)
                eta_basis = "progression_lineaire"
            else:
                eta_basis = "progression_insuffisante"
        else:
            eta_basis = "en_attente"
        return {
            "job_id": self.job_id,
            "kind": self.kind,
            "status": self.status,
            "progress": round(self.progress, 4),
            "eta_s": eta_s,
            "eta_basis": eta_basis,
            "elapsed_s": (round(elapsed_s, 1)
                          if elapsed_s is not None else None),
            "message_fr": self.message_fr,
            "result": copy.deepcopy(self.result),
            "error": copy.deepcopy(self.error),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "cancel_requested": self.cancel_event.is_set(),
            "approval_ref": self.approval_ref,
            "priority": self.priority,
        }

    def stored(self) -> dict[str, Any]:
        """Forme persistée (interne : params + hash de clé, jamais la clé)."""
        return {**self.public(), "params": copy.deepcopy(self.params),
                "request_hash": self.request_hash,
                "key_hash": self.key_hash, "seq": self.seq}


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
                 store_path: "str | Path | None" = None,
                 defer_store_activation: bool = False) -> None:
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
        self._closed = False
        self._cond = threading.Condition(self._lock)
        self._pending: list[tuple[_Job, _Kind]] = []
        self._next_seq = 1
        # Priorité dernière connue sur disque, par job : distingue un
        # changement externe (CLI attachée) d'un changement local pas
        # encore persisté, pour ne jamais écraser l'un par l'autre.
        self._disk_priority: dict[str, int] = {}
        self._owner_fd: Optional[int] = None
        self._mutex_state = threading.local()
        self._attached = False
        self._max_workers = max_workers
        self._workers: list[threading.Thread] = []
        # Store pas encore activé : ni mkdir, ni verrou, ni reprise.
        # La lecture sert un instantané relu du disque ; la première
        # écriture active (voir _activate_store_locked).
        self._store_pending = False
        # Horodatage d'affichage des jobs interrompus en instantané,
        # stable d'une lecture à l'autre sans rien persister.
        self._snapshot_finished: dict[str, str] = {}
        if self._store_path is None:
            self._ensure_workers()
        elif defer_store_activation or not self._store_present():
            self._store_pending = True
            self._refresh_snapshot_locked()
        else:
            # Store déjà présent sans différé demandé : reprise dès la
            # construction (quarantaine, jobs interrompus persistés).
            self._acquire_store_ownership()
            self._load_store()
            if not self._attached:
                self._ensure_workers()

    def _store_present(self) -> bool:
        """Store ou verrou déjà sur disque (aucune création)."""
        path = self._store_path
        assert path is not None
        lock = path.with_name(path.name + ".owner.lock")
        return path.exists() or path.is_symlink() or lock.exists()

    def _ensure_workers(self) -> None:
        if self._workers or self._attached:
            return
        for index in range(self._max_workers):
            worker = threading.Thread(
                target=self._worker_loop,
                name=f"yourcut-job-{index}", daemon=True)
            worker.start()
            self._workers.append(worker)

    def _probe_live_owner(self) -> bool:
        """Un autre processus vivant détient-il le verrou ? Lecture
        seule : ouvre le verrou existant sans le créer, essaie, relâche."""
        path = self._store_path
        if path is None:
            return False
        try:
            fd = os.open(path.with_name(path.name + ".owner.lock"),
                         os.O_RDWR)
        except OSError:
            return False
        try:
            if _try_lock(fd):
                _unlock(fd)
                return False
            return True
        finally:
            os.close(fd)

    def _refresh_snapshot_locked(self) -> None:
        """Instantané lecture seule du store, relu à chaque lecture
        tant que le store n'est pas activé. Zéro écriture."""
        if not self._store_pending:
            return
        self._jobs = {}
        self._by_key = {}
        self._disk_priority = {}
        self._next_seq = 1
        self.store_warning_fr = None
        self._load_store(recover=False)

    def _activate_store_locked(self) -> None:
        """Première soumission/persistance/mutation : mkdir, verrou de
        propriété, reprise complète du store, workers si propriétaire.
        Appelé sous ``self._lock`` ; sans effet si déjà activé."""
        if not self._store_pending:
            return
        if self._closed:
            raise JobError("job_not_available",
                           "Gestionnaire de jobs arrêté.")
        self._store_pending = False
        self._snapshot_finished = {}
        # L'instantané de lecture est abandonné : le disque fait foi.
        self._jobs = {}
        self._by_key = {}
        self._disk_priority = {}
        self._next_seq = 1
        self.store_warning_fr = None
        self._acquire_store_ownership()
        self._load_store()
        if not self._attached:
            self._ensure_workers()

    def _activate_for_mutation(self) -> None:
        """Mutation ciblée (priorité/annulation) : active le store,
        sauf si rien n'existe encore — le job est alors inconnu et le
        refus ne crée pas d'inbox."""
        if self._store_pending and not self._store_present():
            raise JobError(
                "job_not_found",
                "Job inconnu dans le store local (jamais démarré, "
                "ou purgé de la rétention).")
        with self._lock:
            self._activate_store_locked()

    @property
    def attached(self) -> bool:
        """Vrai si un autre processus vivant possède la file."""
        if self._store_pending:
            return self._probe_live_owner()
        return self._attached

    def _acquire_store_ownership(self) -> None:
        path = self._store_path
        assert path is not None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path.with_name(path.name + ".owner.lock"),
                         os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            # Sans verrou, comportement historique mono-processus :
            # propriétaire, jamais attaché en silence.
            return
        if _try_lock(fd):
            self._owner_fd = fd
        else:
            os.close(fd)
            self._attached = True

    # -- store persistant ---------------------------------------------------

    def _load_store(self, *, recover: bool = True) -> None:
        """Relit le store. ``recover=False`` : instantané lecture seule,
        aucune écriture — quarantaine et persistance des interrompus
        sont différées à l'activation, seul l'affichage les signale."""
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
            if not recover:
                self.store_warning_fr = (
                    "Store de jobs illisible ; quarantaine différée à "
                    "la première écriture, historique lu à vide, aucun "
                    "job relancé.")
                return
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
        live_owner: Optional[bool] = None
        for job in jobs:
            self._disk_priority[job.job_id] = job.priority
            self._next_seq = max(self._next_seq, job.seq + 1)
            if job.status not in _TERMINAL:
                if recover:
                    convert = not self._attached
                else:
                    # Instantané : un propriétaire vivant garde sa file
                    # telle quelle ; sans lui, l'interrompu s'affiche
                    # failed sans rien persister.
                    if live_owner is None:
                        live_owner = self._probe_live_owner()
                    convert = not live_owner
                if convert:
                    job.status = "failed"
                    job.result = None
                    job.error = {
                        "code": "job_interrupted",
                        "message": "Job interrompu par l'arrêt du "
                                   "serveur local ; aucun résultat "
                                   "partiel publié. Relancer avec une "
                                   "nouvelle idempotency_key."}
                    job.message_fr = "Interrompu par l'arrêt du serveur."
                    job.finished_at = _now_iso() if recover else \
                        self._snapshot_finished.setdefault(
                            job.job_id, _now_iso())
                    interrupted = True
            self._jobs[job.job_id] = job
            if job.key_hash:
                self._by_key[job.key_hash] = job.job_id
        if recover and not self._attached:
            self._purge_locked()
        if interrupted and recover:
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
        priority = entry.get("priority", 0)
        if isinstance(priority, bool) or not isinstance(priority, int) \
                or not PRIORITY_MIN <= priority <= PRIORITY_MAX:
            raise ValueError("priorité invalide")
        seq = entry.get("seq", 0)
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
            raise ValueError("seq invalide")
        job = _Job(job_id=job_id, kind=kind, params=params,
                   request_hash=str(entry.get("request_hash") or ""),
                   status=status, progress=float(progress),
                   message_fr=str(entry.get("message_fr") or "")[:300],
                   result=result, error=error,
                   created_at=str(entry.get("created_at") or _now_iso()),
                   started_at=entry.get("started_at"),
                   finished_at=entry.get("finished_at"),
                   key_hash=str(entry.get("key_hash") or ""),
                   approval_ref=entry.get("approval_ref"),
                   priority=priority, seq=seq)
        if entry.get("cancel_requested"):
            job.cancel_event.set()
        return job

    def _store_mutex(self):
        """Mutex fichier du store (contexte réentrant par thread)."""
        manager = self

        class _Mutex:
            def __enter__(self):
                self.fd = None
                depth = getattr(manager._mutex_state, "depth", 0)
                manager._mutex_state.depth = depth + 1
                if depth or manager._store_path is None:
                    return self
                path = manager._store_path
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    self.fd = os.open(
                        path.with_name(path.name + ".mutex"),
                        os.O_RDWR | os.O_CREAT, 0o600)
                    _lock_blocking(self.fd)
                except OSError:
                    if self.fd is not None:
                        os.close(self.fd)
                    self.fd = None
                return self

            def __exit__(self, *exc):
                manager._mutex_state.depth -= 1
                if self.fd is not None:
                    _unlock(self.fd)
                    os.close(self.fd)
                return False

        return _Mutex()

    def _read_store_entries(self) -> list[dict[str, Any]]:
        path = self._store_path
        if path is None or not path.is_file() or path.is_symlink():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, dict) \
                or data.get("schema") != "yourcut.jobs/v1" \
                or not isinstance(data.get("jobs"), list):
            return []
        return [e for e in data["jobs"] if isinstance(e, dict)]

    def _merge_external_locked(self) -> None:
        """Adopte priorité/annulation écrites par un processus attaché.

        Appelé sous ``self._lock`` (et sous mutex depuis persist).
        Un changement local pas encore persisté n'est jamais écrasé :
        on ne fusionne que si le disque diffère de la dernière valeur
        disque connue.
        """
        if self._store_path is None or self._attached:
            return
        for entry in self._read_store_entries():
            job = self._jobs.get(str(entry.get("job_id") or ""))
            if job is None or job.status != "queued":
                continue
            disk_priority = entry.get("priority", 0)
            if isinstance(disk_priority, int) \
                    and not isinstance(disk_priority, bool) \
                    and PRIORITY_MIN <= disk_priority <= PRIORITY_MAX \
                    and disk_priority != self._disk_priority.get(
                        job.job_id, job.priority):
                job.priority = disk_priority
                self._disk_priority[job.job_id] = disk_priority
            if entry.get("cancel_requested") \
                    and not job.cancel_event.is_set():
                job.cancel_event.set()
                job.status = "cancelled"
                job.message_fr = "Annulé avant démarrage."
                job.finished_at = _now_iso()

    def _write_store_locked(self, entries: list[dict[str, Any]]) -> None:
        path = self._store_path
        assert path is not None
        payload = {"schema": "yourcut.jobs/v1", "jobs": entries}
        data = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          allow_nan=False).encode("utf-8")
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

    def _persist_locked(self) -> None:
        """Écrit le store atomiquement. Appelé sous ``self._lock``.

        Lève JobError si l'écriture échoue : un job sensible ne doit
        pas démarrer sans trace durable.
        """
        if self._store_path is None:
            return
        if self._store_pending:
            # Persister est une première écriture : elle active.
            self._activate_store_locked()
        if self._attached:
            # Un attaché ne réécrit jamais tout le store depuis sa
            # copie : seules ses mutations ciblées (priorité/annulation)
            # passent par _attached_mutate sous mutex.
            return
        with self._store_mutex():
            self._merge_external_locked()
            entries = [job.stored() for job in sorted(
                self._jobs.values(), key=lambda j: j.created_at)]
            self._write_store_locked(entries)
            self._disk_priority = {j.job_id: j.priority
                                   for j in self._jobs.values()}

    def _attached_mutate(self, job_id: str, mutate) -> dict[str, Any]:
        """Mutation ciblée du store par un processus attaché (mutex)."""
        with self._lock, self._store_mutex():
            entries = self._read_store_entries()
            entry = next((e for e in entries
                          if e.get("job_id") == job_id), None)
            if entry is None:
                raise JobError(
                    "job_not_found",
                    "Job inconnu dans le store local (jamais démarré, "
                    "ou purgé de la rétention).")
            extra = mutate(entry) or {}
            self._write_store_locked(entries)
            self._reload_attached_locked(entries)
            job = self._jobs[job_id]
            return {**self._public_locked(job), **extra}

    def _reload_attached_locked(
            self, entries: Optional[list[dict[str, Any]]] = None) -> None:
        if not self._attached:
            return
        if entries is None:
            entries = self._read_store_entries()
        jobs: dict[str, _Job] = {}
        by_key: dict[str, str] = {}
        for entry in entries[:1000]:
            try:
                job = self._job_from_stored(entry)
            except (ValueError, TypeError, KeyError):
                continue
            jobs[job.job_id] = job
            if job.key_hash:
                by_key[job.key_hash] = job.job_id
        self._jobs, self._by_key = jobs, by_key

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
              idempotency_key: Any,
              priority: Any = 0) -> dict[str, Any]:
        """Démarrage client : les kinds à approbation sont refusés ici."""
        return self._start(kind, params, idempotency_key=idempotency_key,
                           approval_ref=None, priority=priority)

    def start_approved(self, kind: Any, params: Any, *,
                       idempotency_key: Any,
                       approval_ref: str,
                       priority: Any = 0) -> dict[str, Any]:
        """Démarrage après approbation humaine vérifiée par le serveur.

        Réservé au code serveur local (jamais un outil MCP) : l'appelant
        a déjà fait vérifier l'approbation renforcée liée aux paramètres
        exacts (``execute_approved_action``). ``approval_ref`` (id de la
        demande approuvée) est journalisé dans le job et le store.
        """
        if not isinstance(approval_ref, str) or not approval_ref:
            raise _invalid("approval_ref requis pour start_approved")
        return self._start(kind, params, idempotency_key=idempotency_key,
                           approval_ref=approval_ref, priority=priority)

    def _start(self, kind: Any, params: Any, *,
               idempotency_key: Any,
               approval_ref: Optional[str],
               priority: Any = 0) -> dict[str, Any]:
        priority = _check_priority(priority)
        # Sonde lecture seule si le store n'est pas encore activé :
        # un propriétaire vivant refuse sans rien créer.
        if self.attached:
            raise JobError(
                "job_store_owned",
                "La file de jobs est détenue par un autre processus "
                "vivant (serveur MCP local) : démarrer le job par ce "
                "serveur, pas par un processus attaché. Lecture, "
                "job_priority_set et job_cancel restent possibles.")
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
            # Priorité 0 = hash historique (rejeu des stores d'avant
            # job_priority_set) ; non nulle = partie de la requête.
            hash_payload = {"kind": kind, "params": clean}
            if priority:
                hash_payload["priority"] = priority
            request_hash = "sha256:" + hashlib.sha256(
                _canonical(hash_payload)).hexdigest()
            key_hash = hashlib.sha256(
                idempotency_key.encode("utf-8")).hexdigest()
            # Soumission valide : première écriture, elle active le
            # store (mkdir/verrou/reprise). Tous les refus ci-dessus
            # sont purs et ne créent rien. Un propriétaire apparu
            # entre la sonde et l'activation refuse ici, honnêtement.
            self._activate_store_locked()
            if self._attached:
                raise JobError(
                    "job_store_owned",
                    "La file de jobs est détenue par un autre "
                    "processus vivant (serveur MCP local) : démarrer "
                    "le job par ce serveur, pas par un processus "
                    "attaché. Lecture, job_priority_set et job_cancel "
                    "restent possibles.")
            existing_id = self._by_key.get(key_hash)
            if existing_id is not None and existing_id in self._jobs:
                existing = self._jobs[existing_id]
                if existing.request_hash != request_hash:
                    raise JobError(
                        "idempotency_conflict",
                        "Même idempotency_key, requête différente : "
                        "refusé, rien relancé.")
                return {**self._public_locked(existing),
                        "replayed": True}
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
                       approval_ref=approval_ref, priority=priority,
                       seq=self._next_seq)
            self._next_seq += 1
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
            public = {**self._public_locked(job), "replayed": False}
            self._pending.append((job, spec))
            self._cond.notify()
        return public

    # -- file à priorité ---------------------------------------------------

    def _queued_locked(self) -> list[_Job]:
        """Jobs en file dans l'ordre réel d'exécution (priorité, FIFO)."""
        return sorted(
            (j for j in self._jobs.values() if j.status == "queued"),
            key=lambda j: (-j.priority, j.seq))

    def _public_locked(self, job: _Job) -> dict[str, Any]:
        """Forme publique + position de file (1 = prochain), sous verrou."""
        queued = self._queued_locked()
        position = next((i + 1 for i, j in enumerate(queued)
                         if j.job_id == job.job_id), None)
        return {**job.public(), "queue_position": position,
                "queued_total": len(queued)}

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while not self._pending and not self._closed:
                    self._cond.wait()
                if not self._pending:
                    return
                # Choix + marquage running + persistance sous mutex
                # store : un set_priority attaché (CLI) soit termine
                # avant (priorité relue ici, elle décide du choix),
                # soit voit le statut running sur disque et est refusé
                # job_not_queued. Aucune fenêtre de faux succès.
                with self._store_mutex():
                    self._merge_external_locked()
                    index = min(
                        range(len(self._pending)),
                        key=lambda i: (-self._pending[i][0].priority,
                                       self._pending[i][0].seq))
                    job, spec = self._pending.pop(index)
                    if not job.cancel_event.is_set() \
                            and job.status == "queued":
                        job.status = "running"
                        job.started_at = _now_iso()
                        job.message_fr = "En cours."
                    self._persist_best_effort_locked()
            self._run(job, spec)

    def set_priority(self, job_id: Any, priority: Any) -> dict[str, Any]:
        """``yourcut.job_priority_set`` : réordonne un job en file.

        Priorité entière -10..10. Seul ``queued`` est modifiable ;
        en cours/terminé = refus typé ``job_not_queued`` (la priorité
        n'aurait plus aucun effet, pas de faux succès). Persisté
        avant retour ; échec d'écriture = priorité inchangée.
        """
        priority = _check_priority(priority)
        if not isinstance(job_id, str) or not job_id:
            raise _invalid("job_id : chaîne requise")
        self._activate_for_mutation()
        if self._attached:
            def mutate(entry: dict[str, Any]) -> dict[str, Any]:
                if entry.get("status") != "queued":
                    raise JobError(
                        "job_not_queued",
                        f"Job {job_id} en statut "
                        f"{entry.get('status')!r} : seule la priorité "
                        "d'un job en file (queued) peut changer.")
                previous = entry.get("priority", 0)
                entry["priority"] = priority
                return {"previous_priority": previous}

            return self._attached_mutate(job_id, mutate)
        job = self._get(job_id)
        with self._lock:
            if job.status != "queued":
                raise JobError(
                    "job_not_queued",
                    f"Job {job_id} en statut {job.status!r} : seule "
                    "la priorité d'un job en file (queued) peut "
                    "changer.")
            previous = job.priority
            job.priority = priority
            try:
                self._persist_locked()
            except JobError:
                job.priority = previous
                raise
            return {**self._public_locked(job),
                    "previous_priority": previous}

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
        with self._lock:
            if self._store_pending:
                self._refresh_snapshot_locked()
            else:
                self._reload_attached_locked()
            return self._public_locked(self._get(job_id))

    def list(self, *, limit: int = 50) -> dict[str, Any]:
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 200:
            raise _invalid("limit : entier entre 1 et 200")
        with self._lock:
            if self._store_pending:
                self._refresh_snapshot_locked()
            else:
                self._reload_attached_locked()
            jobs = sorted(self._jobs.values(),
                          key=lambda j: j.created_at, reverse=True)
            page = [self._public_locked(j) for j in jobs[:limit]]
            return {"jobs": page, "total": len(jobs), "limit": limit,
                    "truncated": len(jobs) > limit,
                    "persistent_store": self._store_path is not None,
                    "attached": self.attached,
                    "store_warning_fr": self.store_warning_fr,
                    "kinds": self.kinds()}

    def cancel(self, job_id: Any) -> dict[str, Any]:
        """Annulation coopérative ; terminal = renvoyé tel quel."""
        if not isinstance(job_id, str) or not job_id:
            raise _invalid("job_id : chaîne requise")
        self._activate_for_mutation()
        if self._attached:
            def mutate(entry: dict[str, Any]) -> dict[str, Any]:
                if entry.get("status") in _TERMINAL:
                    return {}
                entry["cancel_requested"] = True
                if entry.get("status") == "queued":
                    entry["status"] = "cancelled"
                    entry["message_fr"] = "Annulé avant démarrage."
                    entry["finished_at"] = _now_iso()
                else:
                    entry["message_fr"] = "Annulation demandée…"
                return {}

            return self._attached_mutate(job_id, mutate)
        job = self._get(job_id)
        with self._lock:
            if job.status in _TERMINAL:
                return self._public_locked(job)
            job.cancel_event.set()
            if job.status == "queued":
                job.status = "cancelled"
                job.message_fr = "Annulé avant démarrage."
                job.finished_at = _now_iso()
            else:
                job.message_fr = "Annulation demandée…"
            self._persist_best_effort_locked()
            return self._public_locked(job)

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
        with self._cond:
            self._closed = True
            if not self._attached and not self._store_pending:
                # Un attaché ne possède pas la file : il n'annule rien.
                # Un store jamais activé non plus : ses jobs d'instantané
                # appartiennent à un autre processus (ou sont déjà
                # interrompus), et fermer ne crée rien.
                for job in self._jobs.values():
                    if job.status not in _TERMINAL:
                        job.cancel_event.set()
            self._cond.notify_all()
        if self._owner_fd is not None:
            _unlock(self._owner_fd)
            os.close(self._owner_fd)
            self._owner_fd = None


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
