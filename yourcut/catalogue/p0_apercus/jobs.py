"""Contrat P0 — jobs persistants et reprise après redémarrage (logique pure).

Constat d'audit (2026-12-21) : ``yourcut/mcp/jobs.py`` déclare lui-même
« Les jobs sont en mémoire : un redémarrage du serveur les perd ».
Un rendu/captions/voix de plusieurs minutes disparaît donc au moindre
redémarrage du serveur MCP local : l'IA ne peut ni suivre, ni reprendre,
ni prouver l'issue — et risque de relancer (double génération).

Ce module définit la couche manquante, sans thread ni exécution :

- un job est un enregistrement JSON versionné, persisté atomiquement
  (écriture tmp + ``os.replace`` + fsync) dans un répertoire fourni par
  l'appelant — ici testé sur répertoire temporaire uniquement ;
- machine à états fermée : queued → running → succeeded|failed|cancelled,
  running → interrupted (reprise) → queued ; toute autre transition est
  refusée typée. Progression monotone 0..1, jamais de résultat partiel
  publié pour un job failed/cancelled/interrupted ;
- reprise : au rechargement, un job ``running`` dont le bail (heartbeat)
  est expiré devient ``interrupted`` puis re-queuable avec son
  ``checkpoint`` borné ; un job ``queued`` survit tel quel ; les états
  terminaux sont immuables. Tentatives plafonnées (pas de boucle infinie) ;
- idempotence durable : même clé + même kind/paramètres = même job,
  même après redémarrage ; même clé + paramètres différents =
  ``idempotency_conflict``. La clé n'est stockée que hashée ;
- approbation : un kind sensible (rendu/voix/export) exige une
  approbation liée au ``plan_hash`` (et, si fournie, au ``pair_hash``
  d'aperçu avant/après) — fail-closed, comme l'existant, mais durable ;
- hygiène : paramètres/checkpoint JSON bornés, aucune clé ressemblant à
  un secret ou un chemin absolu n'est acceptée ni persistée.

Le temps est injecté partout ; l'exécution réelle reste au gestionnaire
existant (``yourcut/mcp``), qui brancherait ce store sans changer son API.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = [
    "JOB_KINDS_SENSITIVE",
    "MAX_ATTEMPTS",
    "JobError",
    "JobRecord",
    "JobStore",
]

SCHEMA_VERSION = 1
MAX_ATTEMPTS = 3
LEASE_TTL = timedelta(seconds=90)        # heartbeat attendu < 90 s
_MAX_PARAMS_BYTES = 64 * 1024
_MAX_CHECKPOINT_BYTES = 64 * 1024
_MAX_MESSAGE_CHARS = 300

# Kinds exigeant une approbation liée à un plan (miroir de mcp/scopes.py).
JOB_KINDS_SENSITIVE = frozenset({"render", "voice", "export"})

_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_SECRET_KEY_RE = re.compile(
    r"(?i)(secret|token|password|passwd|api[_-]?key|credential|bearer|cookie)")

STATUSES = ("queued", "running", "interrupted",
            "succeeded", "failed", "cancelled")
TERMINAL = frozenset({"succeeded", "failed", "cancelled"})

# Transitions autorisées (hors création en queued).
_TRANSITIONS = {
    "queued": frozenset({"running", "cancelled"}),
    "running": frozenset({"succeeded", "failed", "cancelled", "interrupted"}),
    "interrupted": frozenset({"queued", "cancelled", "failed"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


class JobError(Exception):
    """Erreur typée du store de jobs (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _invalid(message: str) -> JobError:
    return JobError("invalid_job", message)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _hash_json(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical(value)).hexdigest()


def _check_no_secrets_or_paths(value: Any, where: str) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise _invalid(f"{where} : clé non textuelle refusée.")
            if _SECRET_KEY_RE.search(key):
                raise _invalid(
                    f"{where} : clé « {key} » refusée (secret jamais "
                    "persisté dans un job).")
            _check_no_secrets_or_paths(item, where)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_no_secrets_or_paths(item, where)
    elif isinstance(value, str):
        if value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", value):
            raise _invalid(
                f"{where} : chemin absolu refusé (référencer par asset_id).")


def _bounded_json(value: Any, where: str, cap: int) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise _invalid(f"{where} : objet JSON requis.")
    try:
        raw = _canonical(dict(value))
    except (TypeError, ValueError):
        raise _invalid(f"{where} : JSON non sérialisable refusé.") from None
    if len(raw) > cap:
        raise _invalid(f"{where} : {len(raw)} octets > plafond {cap}.")
    _check_no_secrets_or_paths(value, where)
    return json.loads(raw.decode("utf-8"))  # copie détachée, types JSON purs


def _check_now(now: Any) -> datetime:
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise _invalid("now : datetime conscient du fuseau requis.")
    return now


def _parse_dt(value: Any) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise _invalid("Horodatage persisté sans fuseau refusé.")
    return dt


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    kind: str
    status: str
    project_id: str
    params: Mapping[str, Any]
    params_hash: str
    idempotency_key_hash: str
    plan_hash: Optional[str] = None
    pair_hash: Optional[str] = None
    progress: float = 0.0
    message: str = ""
    attempt: int = 0
    checkpoint: Mapping[str, Any] = field(default_factory=dict)
    result: Optional[Mapping[str, Any]] = None
    error_code: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    heartbeat_at: Optional[datetime] = None

    def to_dict(self) -> dict[str, Any]:
        """Vue publique : jamais la clé d'idempotence en clair."""
        return {
            "job_id": self.job_id, "kind": self.kind,
            "status": self.status, "project_id": self.project_id,
            "params": dict(self.params), "params_hash": self.params_hash,
            "plan_hash": self.plan_hash, "pair_hash": self.pair_hash,
            "progress": self.progress, "message": self.message,
            "attempt": self.attempt, "checkpoint": dict(self.checkpoint),
            "result": dict(self.result) if self.result is not None else None,
            "error_code": self.error_code,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "heartbeat_at": (self.heartbeat_at.isoformat()
                             if self.heartbeat_at else None),
        }

    def _to_persisted(self) -> dict[str, Any]:
        data = self.to_dict()
        data["idempotency_key_hash"] = self.idempotency_key_hash
        return data

    @classmethod
    def _from_persisted(cls, data: Mapping[str, Any]) -> "JobRecord":
        if data.get("status") not in STATUSES:
            raise _invalid("Statut persisté inconnu refusé.")
        return cls(
            job_id=data["job_id"], kind=data["kind"], status=data["status"],
            project_id=data["project_id"], params=data.get("params") or {},
            params_hash=data["params_hash"],
            idempotency_key_hash=data["idempotency_key_hash"],
            plan_hash=data.get("plan_hash"), pair_hash=data.get("pair_hash"),
            progress=float(data.get("progress") or 0.0),
            message=str(data.get("message") or ""),
            attempt=int(data.get("attempt") or 0),
            checkpoint=data.get("checkpoint") or {},
            result=data.get("result"), error_code=data.get("error_code"),
            created_at=_parse_dt(data["created_at"]),
            updated_at=_parse_dt(data["updated_at"]),
            heartbeat_at=(_parse_dt(data["heartbeat_at"])
                          if data.get("heartbeat_at") else None),
        )


class JobStore:
    """Store durable de jobs : un fichier JSON, écritures atomiques.

    ``directory`` est fourni par l'appelant (bundle du projet côté
    produit) ; ce module ne choisit aucun emplacement et n'exécute rien.
    """

    def __init__(self, directory: Path | str) -> None:
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._file = self._dir / "jobs.json"
        self._jobs: dict[str, JobRecord] = {}
        self._load()

    # -- persistance ----------------------------------------------------

    def _load(self) -> None:
        if not self._file.exists():
            return
        try:
            doc = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise JobError(
                "job_store_corrupt",
                "Store de jobs illisible : refus de deviner l'état "
                f"({type(exc).__name__}).") from None
        if not isinstance(doc, dict) or doc.get("schema_version") != SCHEMA_VERSION \
                or not isinstance(doc.get("jobs"), list):
            raise JobError("job_store_corrupt",
                           "Schéma du store de jobs inconnu refusé.")
        for entry in doc["jobs"]:
            record = JobRecord._from_persisted(entry)
            self._jobs[record.job_id] = record

    def _persist(self) -> None:
        doc = {"schema_version": SCHEMA_VERSION,
               "jobs": [r._to_persisted() for r in
                        sorted(self._jobs.values(),
                               key=lambda r: (r.created_at, r.job_id))]}
        tmp = self._dir / f".jobs.json.tmp-{uuid.uuid4().hex}"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, ensure_ascii=False, indent=1))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self._file)  # atomique : jamais d'état à moitié écrit

    # -- création idempotente + approbation ------------------------------

    def create(self, *, kind: str, project_id: str,
               params: Optional[Mapping[str, Any]], idempotency_key: str,
               now: datetime, plan_hash: Optional[str] = None,
               pair_hash: Optional[str] = None) -> JobRecord:
        """Crée (ou retrouve) un job. Sensible = plan approuvé obligatoire."""
        _check_now(now)
        if not isinstance(kind, str) or not _KIND_RE.match(kind):
            raise _invalid("kind : [a-z][a-z0-9_]{0,63} requis.")
        if not isinstance(project_id, str) or not _ID_RE.match(project_id):
            raise _invalid("project_id invalide.")
        if not isinstance(idempotency_key, str) \
                or not 8 <= len(idempotency_key) <= 256:
            raise _invalid("Clé d'idempotence : 8..256 caractères requis.")
        clean_params = _bounded_json(params, "params", _MAX_PARAMS_BYTES)
        for name, value in (("plan_hash", plan_hash), ("pair_hash", pair_hash)):
            if value is not None and not (isinstance(value, str)
                                          and _HASH_RE.match(value)):
                raise _invalid(f"{name} : sha256:<64 hex> requis.")
        if kind in JOB_KINDS_SENSITIVE and plan_hash is None:
            raise JobError(
                "approval_required",
                f"Kind sensible « {kind} » refusé sans plan_hash approuvé "
                "(fail-closed, aucun contournement par les jobs).")
        key_hash = _hash_json({"key": idempotency_key})
        params_hash = _hash_json({"kind": kind, "project_id": project_id,
                                  "params": clean_params,
                                  "plan_hash": plan_hash,
                                  "pair_hash": pair_hash})
        for existing in self._jobs.values():
            if hmac.compare_digest(existing.idempotency_key_hash, key_hash):
                if not hmac.compare_digest(existing.params_hash, params_hash):
                    raise JobError(
                        "idempotency_conflict",
                        "Même clé d'idempotence, paramètres différents.")
                return existing  # même job, même après redémarrage
        record = JobRecord(
            job_id="job_" + uuid.uuid4().hex[:24], kind=kind,
            status="queued", project_id=project_id, params=clean_params,
            params_hash=params_hash, idempotency_key_hash=key_hash,
            plan_hash=plan_hash, pair_hash=pair_hash,
            created_at=now, updated_at=now)
        self._jobs[record.job_id] = record
        self._persist()
        return record

    # -- transitions ------------------------------------------------------

    def get(self, job_id: str) -> JobRecord:
        try:
            return self._jobs[job_id]
        except KeyError:
            raise JobError("job_not_found", f"Job inconnu : {job_id!r}.") \
                from None

    def list(self, *, project_id: Optional[str] = None) -> list[JobRecord]:
        records = [r for r in self._jobs.values()
                   if project_id is None or r.project_id == project_id]
        return sorted(records, key=lambda r: (r.created_at, r.job_id))

    def _transition(self, job_id: str, target: str, now: datetime,
                    **changes: Any) -> JobRecord:
        _check_now(now)
        record = self.get(job_id)
        if target not in _TRANSITIONS[record.status]:
            raise JobError(
                "invalid_transition",
                f"Transition {record.status} → {target} refusée.")
        updated = replace(record, status=target, updated_at=now, **changes)
        self._jobs[job_id] = updated
        self._persist()
        return updated

    def start(self, job_id: str, *, now: datetime) -> JobRecord:
        record = self.get(job_id)
        if record.attempt >= MAX_ATTEMPTS:
            raise JobError(
                "attempts_exhausted",
                f"Job déjà tenté {record.attempt} fois (plafond "
                f"{MAX_ATTEMPTS}) : échec définitif, pas de boucle.")
        return self._transition(job_id, "running", now,
                                attempt=record.attempt + 1,
                                heartbeat_at=now, error_code=None)

    def heartbeat(self, job_id: str, *, now: datetime,
                  progress: Optional[float] = None, message: str = "",
                  checkpoint: Optional[Mapping[str, Any]] = None) -> JobRecord:
        """Bail + progression monotone + checkpoint de reprise borné."""
        _check_now(now)
        record = self.get(job_id)
        if record.status != "running":
            raise JobError("invalid_transition",
                           "Heartbeat refusé hors état running.")
        new_progress = record.progress
        if progress is not None:
            if isinstance(progress, bool) \
                    or not isinstance(progress, (int, float)) \
                    or not 0.0 <= float(progress) <= 1.0:
                raise _invalid("progress : nombre 0..1 requis.")
            if float(progress) < record.progress:
                raise _invalid("Progression non monotone refusée.")
            new_progress = float(progress)
        updated = replace(
            record, progress=new_progress,
            message=str(message)[:_MAX_MESSAGE_CHARS],
            checkpoint=(_bounded_json(checkpoint, "checkpoint",
                                      _MAX_CHECKPOINT_BYTES)
                        if checkpoint is not None else record.checkpoint),
            heartbeat_at=now, updated_at=now)
        self._jobs[job_id] = updated
        self._persist()
        return updated

    def succeed(self, job_id: str, *, now: datetime,
                result: Mapping[str, Any]) -> JobRecord:
        clean = _bounded_json(result, "result", _MAX_PARAMS_BYTES)
        return self._transition(job_id, "succeeded", now, progress=1.0,
                                result=clean, error_code=None)

    def fail(self, job_id: str, *, now: datetime, error_code: str) -> JobRecord:
        if not isinstance(error_code, str) or not _KIND_RE.match(error_code):
            raise _invalid("error_code invalide.")
        # Aucun résultat partiel publié : result reste None.
        return self._transition(job_id, "failed", now,
                                error_code=error_code, result=None)

    def cancel(self, job_id: str, *, now: datetime) -> JobRecord:
        return self._transition(job_id, "cancelled", now, result=None)

    # -- reprise après redémarrage ----------------------------------------

    def recover(self, *, now: datetime) -> list[JobRecord]:
        """Après redémarrage : running au bail expiré → interrupted.

        À appeler au démarrage du serveur. Les jobs queued survivent,
        les terminaux sont immuables, un running au bail encore valide
        (autre processus vivant) n'est pas touché. Retourne les jobs
        devenus interrupted (re-queuables via :meth:`requeue`).
        """
        _check_now(now)
        recovered = []
        for record in list(self._jobs.values()):
            if record.status != "running":
                continue
            lease_dead = record.heartbeat_at is None \
                or now - record.heartbeat_at > LEASE_TTL
            if lease_dead:
                recovered.append(self._transition(
                    record.job_id, "interrupted", now, result=None,
                    error_code="interrupted_restart"))
        return recovered

    def requeue(self, job_id: str, *, now: datetime) -> JobRecord:
        """interrupted → queued, checkpoint conservé pour la reprise."""
        record = self.get(job_id)
        if record.attempt >= MAX_ATTEMPTS:
            return self._transition(job_id, "failed", now, result=None,
                                    error_code="attempts_exhausted")
        return self._transition(job_id, "queued", now, error_code=None)


def utcnow() -> datetime:  # pragma: no cover - commodité transport
    return datetime.now(timezone.utc)
