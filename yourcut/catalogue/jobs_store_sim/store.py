"""Prototype jobs_store_sim — magasin de jobs persistant, simulé (tmp/SQLite).

Contrat modélisé, aucun job réel : aucun handler n'est exécuté, aucun
réseau, aucun sous-processus ; le payload est opaque et borné. Le fichier
SQLite doit vivre sous le répertoire temporaire du système (garde à
l'ouverture) — ce prototype ne doit jamais devenir un magasin produit
par simple branchement.

Garanties visées :
1. **Idempotence scopée** ``(project_id, tool, actor, clé)`` : la clé
   brute n'est jamais stockée (hash scopé seul). Rejeu même scope + même
   ``request_hash`` -> l'enregistrement existant, quel que soit son état.
   Même scope + hash différent -> conflit, original intact. Même clé
   brute sous un autre scope -> job distinct.
2. **États** ``queued -> running -> succeeded|failed|uncertain``,
   ``queued -> cancelled``. ``uncertain`` = effet de bord peut-être
   parti, issue inconnue : **aucun renvoi silencieux** — ni requeue, ni
   retry, ni claim ; seule ``reconcile()`` explicite en sort.
3. **Concurrence bornée** : ``claim_next`` atomique (``BEGIN IMMEDIATE``)
   refuse au-delà de ``max_running`` (global et, si posé, par projet),
   FIFO. Lease + jeton de fencing : un worker périmé ne peut ni
   heartbeat, ni terminer un job repris par un autre.
4. **Reprise après redémarrage simulé** : ``recover_on_startup`` exige la
   confirmation explicite que l'ancien propriétaire est arrêté.
   ``running`` à effet de bord -> ``uncertain`` ; ``running`` pur ->
   requeue bornée par ``max_attempts`` puis ``failed`` ; ``queued`` et
   ``uncertain`` survivent tels quels. Récupération idempotente.
5. **Purge -> tombstone** : seuls les terminaux anciens sont purgeables ;
   le tombstone réserve la clé scopée (rejeu terminal sans
   résurrection, conflit si hash différent) jusqu'à son expiration
   explicite, après quoi la clé redevient utilisable.

Différence avec ``jobs_idempotence_v2`` (non importé, non modifié) :
celui-ci couvre approbation/publication (``prepared/sending/sent``) ;
le présent prototype isole file d'exécution, bornes de concurrence,
leases/fencing et reprise — la pièce « exécution bornée » du contrat.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

__all__ = [
    "IdempotencyConflict", "InvalidTransition", "Job", "JobsStoreError",
    "JobsStoreSim", "NotFound", "StaleLease", "Tombstone", "ValidationError",
    "canonical_json", "request_hash", "scoped_key_hash",
]

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_MAX_JSON_BYTES = 64 * 1024
_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
_STATES = frozenset({"queued", "running", "uncertain"} | _TERMINAL)


class JobsStoreError(Exception):
    """Base ; les messages ne contiennent ni clé brute ni payload."""


class ValidationError(JobsStoreError):
    pass


class IdempotencyConflict(JobsStoreError):
    """Même scope + même clé, request_hash différent."""


class InvalidTransition(JobsStoreError):
    pass


class StaleLease(JobsStoreError):
    """Jeton de lease absent/périmé : le worker n'est plus propriétaire."""


class NotFound(JobsStoreError):
    """Introuvable *dans ce scope* (pas de sonde inter-scope)."""


def _check_json_keys(value: Any) -> None:
    # {1: "a"} et {"1": "a"} sérialisent pareil : refuser plutôt que
    # traiter deux payloads distincts comme un rejeu.
    if isinstance(value, Mapping):
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValidationError("clés JSON: chaînes requises")
            _check_json_keys(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _check_json_keys(v)


def canonical_json(value: Any) -> str:
    _check_json_keys(value)
    try:
        text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError("valeur non sérialisable en JSON canonique") from exc
    if len(text.encode("utf-8")) > _MAX_JSON_BYTES:
        raise ValidationError("valeur JSON trop grande (> 64 Kio)")
    return text


def request_hash(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def scoped_key_hash(project_id: str, tool: str, actor: str, key: str) -> str:
    material = "\x1f".join((project_id, tool, actor, key))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Job:
    job_id: str
    project_id: str
    tool: str
    actor: str
    state: str
    request_hash: str
    payload: dict
    side_effect: bool
    attempts: int
    max_attempts: int
    revision: int
    created_at: float
    updated_at: float
    result: Optional[dict] = None
    error_code: Optional[str] = None
    retry_of: Optional[str] = None
    lease_token: Optional[str] = None  # seulement rendu au claim gagnant
    created: bool = False              # True uniquement à la création


@dataclass(frozen=True)
class Tombstone:
    project_id: str
    tool: str
    actor: str
    request_hash: str
    original_state: str
    purged_at: float
    expires_at: float


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL UNIQUE,
  project_id TEXT NOT NULL, tool TEXT NOT NULL, actor TEXT NOT NULL,
  key_hash TEXT NOT NULL, request_hash TEXT NOT NULL,
  payload_json TEXT NOT NULL, side_effect INTEGER NOT NULL,
  state TEXT NOT NULL CHECK (state IN
    ('queued','running','succeeded','failed','cancelled','uncertain')),
  attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1,
  lease_token TEXT, lease_expires_at REAL, worker_id TEXT,
  result_json TEXT, error_code TEXT, retry_of TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE (project_id, tool, actor, key_hash)
);
CREATE TABLE IF NOT EXISTS tombstones (
  project_id TEXT NOT NULL, tool TEXT NOT NULL, actor TEXT NOT NULL,
  key_hash TEXT NOT NULL, request_hash TEXT NOT NULL,
  original_state TEXT NOT NULL,
  purged_at REAL NOT NULL, expires_at REAL NOT NULL,
  PRIMARY KEY (project_id, tool, actor, key_hash)
);
"""


def _check_scope(project_id: str, tool: str, actor: str) -> None:
    if not _ID_RE.match(project_id or ""):
        raise ValidationError("project_id invalide")
    if not _TOOL_RE.match(tool or ""):
        raise ValidationError("tool invalide")
    if not _ID_RE.match(actor or ""):
        raise ValidationError("actor invalide")


class JobsStoreSim:
    def __init__(self, db_path: str | Path, *, max_running: int = 2,
                 max_running_per_project: Optional[int] = None,
                 lease_seconds: float = 30.0,
                 clock: Callable[[], float] = time.time) -> None:
        if not 1 <= max_running <= 64:
            raise ValidationError("max_running hors [1, 64]")
        if max_running_per_project is not None and not (
                1 <= max_running_per_project <= max_running):
            raise ValidationError("max_running_per_project hors bornes")
        if not 0 < lease_seconds <= 3600:
            raise ValidationError("lease_seconds hors bornes")
        path = Path(db_path).resolve()
        tmp_root = Path(tempfile.gettempdir()).resolve()
        if tmp_root not in path.parents:
            raise ValidationError(
                "prototype tmp uniquement : le SQLite doit vivre sous "
                "le répertoire temporaire du système")
        path.parent.mkdir(parents=True, exist_ok=True)
        self._max_running = max_running
        self._max_per_project = max_running_per_project
        self._lease_seconds = lease_seconds
        self._clock = clock
        self._conn = sqlite3.connect(str(path), timeout=10.0,
                                     isolation_level=None,
                                     check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=10000")
        self._conn.executescript(_SCHEMA)

    # -- interne ------------------------------------------------------
    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "JobsStoreSim":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _tx(self) -> sqlite3.Connection:
        self._conn.execute("BEGIN IMMEDIATE")
        return self._conn

    def _job(self, row: sqlite3.Row, *, created: bool = False,
             lease_token: Optional[str] = None) -> Job:
        return Job(
            job_id=row["job_id"], project_id=row["project_id"],
            tool=row["tool"], actor=row["actor"], state=row["state"],
            request_hash=row["request_hash"],
            payload=json.loads(row["payload_json"]),
            side_effect=bool(row["side_effect"]), attempts=row["attempts"],
            max_attempts=row["max_attempts"], revision=row["revision"],
            created_at=row["created_at"], updated_at=row["updated_at"],
            result=(json.loads(row["result_json"])
                    if row["result_json"] else None),
            error_code=row["error_code"], retry_of=row["retry_of"],
            lease_token=lease_token, created=created)

    def _scoped_row(self, conn: sqlite3.Connection, job_id: str,
                    project_id: str, tool: str, actor: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM jobs WHERE job_id=? AND project_id=? "
            "AND tool=? AND actor=?",
            (job_id, project_id, tool, actor)).fetchone()
        if row is None:
            raise NotFound("job introuvable dans ce scope")
        return row

    # -- création idempotente -----------------------------------------
    def create(self, *, project_id: str, tool: str, actor: str,
               idempotency_key: str, payload: Mapping[str, Any],
               side_effect: bool = True, max_attempts: int = 3,
               retry_of: Optional[str] = None) -> Job:
        _check_scope(project_id, tool, actor)
        if not isinstance(idempotency_key, str) or not (
                8 <= len(idempotency_key) <= 256):
            raise ValidationError("clé d'idempotence: 8..256 caractères")
        if not isinstance(payload, Mapping):
            raise ValidationError("payload: objet JSON requis")
        if not 1 <= max_attempts <= 10:
            raise ValidationError("max_attempts hors [1, 10]")
        payload_json = canonical_json(dict(payload))
        rhash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        khash = scoped_key_hash(project_id, tool, actor, idempotency_key)
        now = self._clock()
        conn = self._tx()
        try:
            tomb = conn.execute(
                "SELECT * FROM tombstones WHERE project_id=? AND tool=? "
                "AND actor=? AND key_hash=?",
                (project_id, tool, actor, khash)).fetchone()
            if tomb is not None:
                if tomb["request_hash"] != rhash:
                    raise IdempotencyConflict(
                        "clé purgée (tombstone) réutilisée avec un autre "
                        "payload")
                # Rejeu terminal : pas de résurrection. On rend une vue
                # synthétique marquée par error_code, sans recréer de job.
                conn.execute("COMMIT")
                return Job(
                    job_id="tombstone", project_id=project_id, tool=tool,
                    actor=actor, state=tomb["original_state"],
                    request_hash=rhash, payload=dict(payload),
                    side_effect=side_effect, attempts=0,
                    max_attempts=max_attempts, revision=0,
                    created_at=tomb["purged_at"],
                    updated_at=tomb["purged_at"],
                    error_code="purged_tombstone", created=False)
            existing = conn.execute(
                "SELECT * FROM jobs WHERE project_id=? AND tool=? "
                "AND actor=? AND key_hash=?",
                (project_id, tool, actor, khash)).fetchone()
            if existing is not None:
                if existing["request_hash"] != rhash:
                    raise IdempotencyConflict(
                        "même clé scopée, payload différent")
                conn.execute("COMMIT")
                return self._job(existing, created=False)
            job_id = "job_" + secrets.token_hex(12)
            conn.execute(
                "INSERT INTO jobs (job_id, project_id, tool, actor, "
                "key_hash, request_hash, payload_json, side_effect, "
                "state, max_attempts, retry_of, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,'queued',?,?,?,?)",
                (job_id, project_id, tool, actor, khash, rhash,
                 payload_json, int(side_effect), max_attempts, retry_of,
                 now, now))
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                               (job_id,)).fetchone()
            conn.execute("COMMIT")
            return self._job(row, created=True)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def get(self, job_id: str, *, project_id: str, tool: str,
            actor: str) -> Job:
        _check_scope(project_id, tool, actor)
        return self._job(self._scoped_row(self._conn, job_id,
                                          project_id, tool, actor))

    # -- concurrence bornée : claim / lease / fencing ------------------
    def capacity(self) -> dict:
        running = self._conn.execute(
            "SELECT COUNT(*) c FROM jobs WHERE state='running'"
        ).fetchone()["c"]
        queued = self._conn.execute(
            "SELECT COUNT(*) c FROM jobs WHERE state='queued'"
        ).fetchone()["c"]
        return {"running": running, "queued": queued,
                "max_running": self._max_running,
                "slots_free": max(0, self._max_running - running)}

    def claim_next(self, *, worker_id: str,
                   project_id: Optional[str] = None) -> Optional[Job]:
        """Réclame le plus ancien queued si une borne le permet.

        Retourne ``None`` si file vide *ou* borne atteinte — distinguer
        via ``capacity()``. Aucun job ``uncertain`` n'est jamais réclamé.
        """
        if not _ID_RE.match(worker_id or ""):
            raise ValidationError("worker_id invalide")
        now = self._clock()
        conn = self._tx()
        try:
            running = conn.execute(
                "SELECT COUNT(*) c FROM jobs WHERE state='running'"
            ).fetchone()["c"]
            if running >= self._max_running:
                conn.execute("COMMIT")
                return None
            sql = ("SELECT * FROM jobs WHERE state='queued'")
            params: list[Any] = []
            if project_id is not None:
                if self._max_per_project is not None:
                    per = conn.execute(
                        "SELECT COUNT(*) c FROM jobs WHERE "
                        "state='running' AND project_id=?",
                        (project_id,)).fetchone()["c"]
                    if per >= self._max_per_project:
                        conn.execute("COMMIT")
                        return None
                sql += " AND project_id=?"
                params.append(project_id)
            elif self._max_per_project is not None:
                # Sans filtre projet, sauter les projets saturés (FIFO
                # par projet, pas de blocage tête-de-file global).
                sql += (" AND project_id NOT IN (SELECT project_id FROM "
                        "jobs WHERE state='running' GROUP BY project_id "
                        "HAVING COUNT(*) >= ?)")
                params.append(self._max_per_project)
            row = conn.execute(sql + " ORDER BY seq LIMIT 1",
                               params).fetchone()
            if row is None:
                conn.execute("COMMIT")
                return None
            token = secrets.token_hex(16)
            cur = conn.execute(
                "UPDATE jobs SET state='running', attempts=attempts+1, "
                "revision=revision+1, lease_token=?, lease_expires_at=?, "
                "worker_id=?, updated_at=? WHERE job_id=? AND "
                "state='queued' AND revision=?",
                (token, now + self._lease_seconds, worker_id, now,
                 row["job_id"], row["revision"]))
            if cur.rowcount != 1:  # CAS perdu : ne jamais double-claim
                conn.execute("ROLLBACK")
                return None
            fresh = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                                 (row["job_id"],)).fetchone()
            conn.execute("COMMIT")
            return self._job(fresh, lease_token=token)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def _leased_row(self, conn: sqlite3.Connection, job_id: str,
                    lease_token: str) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                           (job_id,)).fetchone()
        if row is None:
            raise NotFound("job introuvable")
        if row["state"] != "running" or not lease_token or \
                not secrets.compare_digest(row["lease_token"] or "",
                                           lease_token):
            raise StaleLease("lease absent, périmé ou job non running")
        if row["lease_expires_at"] is not None and \
                row["lease_expires_at"] < self._clock():
            raise StaleLease("lease expiré")
        return row

    def heartbeat(self, job_id: str, *, lease_token: str) -> Job:
        conn = self._tx()
        try:
            self._leased_row(conn, job_id, lease_token)
            now = self._clock()
            conn.execute(
                "UPDATE jobs SET lease_expires_at=?, revision=revision+1, "
                "updated_at=? WHERE job_id=?",
                (now + self._lease_seconds, now, job_id))
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                               (job_id,)).fetchone()
            conn.execute("COMMIT")
            return self._job(row, lease_token=lease_token)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def _finish(self, job_id: str, lease_token: str, state: str,
                result: Optional[Mapping[str, Any]],
                error_code: Optional[str]) -> Job:
        result_json = (canonical_json(dict(result))
                       if result is not None else None)
        if error_code is not None and not _ID_RE.match(error_code):
            raise ValidationError("error_code invalide")
        conn = self._tx()
        try:
            self._leased_row(conn, job_id, lease_token)
            now = self._clock()
            conn.execute(
                "UPDATE jobs SET state=?, result_json=?, error_code=?, "
                "lease_token=NULL, lease_expires_at=NULL, "
                "revision=revision+1, updated_at=? WHERE job_id=?",
                (state, result_json, error_code, now, job_id))
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                               (job_id,)).fetchone()
            conn.execute("COMMIT")
            return self._job(row)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def succeed(self, job_id: str, *, lease_token: str,
                result: Mapping[str, Any]) -> Job:
        return self._finish(job_id, lease_token, "succeeded", result, None)

    def fail(self, job_id: str, *, lease_token: str,
             error_code: str) -> Job:
        """Échec *certain* (avant tout effet, ou effet annulé prouvé)."""
        return self._finish(job_id, lease_token, "failed", None, error_code)

    def mark_uncertain(self, job_id: str, *, lease_token: str,
                       error_code: str = "outcome_unknown") -> Job:
        """Effet peut-être parti : bloque tout renvoi jusqu'à reconcile."""
        return self._finish(job_id, lease_token, "uncertain", None,
                            error_code)

    # -- transitions explicites scopées --------------------------------
    def cancel(self, job_id: str, *, project_id: str, tool: str,
               actor: str) -> Job:
        """Queued seulement : un running ne s'annule pas en silence."""
        _check_scope(project_id, tool, actor)
        conn = self._tx()
        try:
            row = self._scoped_row(conn, job_id, project_id, tool, actor)
            if row["state"] != "queued":
                raise InvalidTransition(
                    f"cancel impossible depuis {row['state']}")
            now = self._clock()
            conn.execute(
                "UPDATE jobs SET state='cancelled', revision=revision+1, "
                "updated_at=? WHERE job_id=? AND state='queued'",
                (now, job_id))
            fresh = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                                 (job_id,)).fetchone()
            conn.execute("COMMIT")
            return self._job(fresh)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def reconcile(self, job_id: str, *, project_id: str, tool: str,
                  actor: str, confirmed_state: str,
                  result: Optional[Mapping[str, Any]] = None) -> Job:
        """Seule sortie de ``uncertain`` : verdict explicite de l'appelant
        (après vérification hors magasin), jamais une relance."""
        _check_scope(project_id, tool, actor)
        if confirmed_state not in ("succeeded", "failed"):
            raise ValidationError("confirmed_state: succeeded|failed")
        result_json = (canonical_json(dict(result))
                       if result is not None else None)
        conn = self._tx()
        try:
            row = self._scoped_row(conn, job_id, project_id, tool, actor)
            if row["state"] != "uncertain":
                raise InvalidTransition(
                    f"reconcile impossible depuis {row['state']}")
            now = self._clock()
            conn.execute(
                "UPDATE jobs SET state=?, result_json=?, "
                "error_code=CASE WHEN ?='failed' THEN 'reconciled_failed' "
                "ELSE NULL END, revision=revision+1, updated_at=? "
                "WHERE job_id=? AND state='uncertain'",
                (confirmed_state, result_json, confirmed_state, now,
                 job_id))
            fresh = conn.execute("SELECT * FROM jobs WHERE job_id=?",
                                 (job_id,)).fetchone()
            conn.execute("COMMIT")
            return self._job(fresh)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def retry(self, job_id: str, *, project_id: str, tool: str,
              actor: str, new_idempotency_key: str) -> Job:
        """Nouveau job lié, clé neuve obligatoire. ``uncertain`` et
        ``succeeded`` refusés : pas de renvoi silencieux, pas de doublon
        d'un succès."""
        _check_scope(project_id, tool, actor)
        row = self._scoped_row(self._conn, job_id, project_id, tool, actor)
        if row["state"] not in ("failed", "cancelled"):
            raise InvalidTransition(
                f"retry impossible depuis {row['state']}")
        return self.create(
            project_id=project_id, tool=tool, actor=actor,
            idempotency_key=new_idempotency_key,
            payload=json.loads(row["payload_json"]),
            side_effect=bool(row["side_effect"]),
            max_attempts=row["max_attempts"], retry_of=job_id)

    # -- reprise : leases expirés + redémarrage simulé -----------------
    def _recover_running(self, conn: sqlite3.Connection, *,
                         only_expired: bool, reason: str) -> dict:
        now = self._clock()
        sql = "SELECT * FROM jobs WHERE state='running'"
        params: list[Any] = []
        if only_expired:
            sql += " AND lease_expires_at IS NOT NULL AND lease_expires_at < ?"
            params.append(now)
        counts = {"requeued": 0, "uncertain": 0, "failed": 0}
        for row in conn.execute(sql, params).fetchall():
            if row["side_effect"]:
                state, code = "uncertain", reason
                counts["uncertain"] += 1
            elif row["attempts"] >= row["max_attempts"]:
                state, code = "failed", "attempts_exhausted"
                counts["failed"] += 1
            else:
                state, code = "queued", None
                counts["requeued"] += 1
            conn.execute(
                "UPDATE jobs SET state=?, error_code=?, lease_token=NULL, "
                "lease_expires_at=NULL, worker_id=NULL, "
                "revision=revision+1, updated_at=? WHERE job_id=? AND "
                "state='running'",
                (state, code, now, row["job_id"]))
        return counts

    def recover_expired_leases(self) -> dict:
        conn = self._tx()
        try:
            counts = self._recover_running(
                conn, only_expired=True, reason="lease_expired_uncertain")
            conn.execute("COMMIT")
            return counts
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def recover_on_startup(self, *, confirm_previous_stopped: bool) -> dict:
        """Après redémarrage simulé (fermer/rouvrir le même fichier).

        Refuse sans confirmation : récupérer les ``running`` d'une
        instance encore vivante créerait exactement le double envoi que
        ce contrat interdit. Idempotent : un second appel compte 0.
        """
        if confirm_previous_stopped is not True:
            raise ValidationError(
                "confirm_previous_stopped=True requis (ancien "
                "propriétaire arrêté, sinon double exécution)")
        conn = self._tx()
        try:
            counts = self._recover_running(
                conn, only_expired=False, reason="interrupted_restart")
            conn.execute("COMMIT")
            return counts
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    # -- purge + tombstones --------------------------------------------
    def purge_terminal(self, *, older_than_seconds: float,
                       tombstone_retention_seconds: float) -> int:
        """Purge les terminaux anciens -> tombstones. Jamais queued,
        running ou uncertain (une issue inconnue ne se purge pas)."""
        if older_than_seconds < 0 or tombstone_retention_seconds <= 0:
            raise ValidationError("bornes de purge invalides")
        now = self._clock()
        cutoff = now - older_than_seconds
        conn = self._tx()
        try:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE state IN "
                "('succeeded','failed','cancelled') AND updated_at <= ?",
                (cutoff,)).fetchall()
            for row in rows:
                conn.execute(
                    "INSERT OR REPLACE INTO tombstones VALUES "
                    "(?,?,?,?,?,?,?,?)",
                    (row["project_id"], row["tool"], row["actor"],
                     row["key_hash"], row["request_hash"], row["state"],
                     now, now + tombstone_retention_seconds))
                conn.execute("DELETE FROM jobs WHERE job_id=?",
                             (row["job_id"],))
            conn.execute("COMMIT")
            return len(rows)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def purge_tombstones(self) -> int:
        """Supprime les tombstones expirés : la clé redevient libre."""
        conn = self._tx()
        try:
            cur = conn.execute(
                "DELETE FROM tombstones WHERE expires_at <= ?",
                (self._clock(),))
            conn.execute("COMMIT")
            return cur.rowcount
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def tombstone(self, *, project_id: str, tool: str, actor: str,
                  idempotency_key: str) -> Optional[Tombstone]:
        _check_scope(project_id, tool, actor)
        row = self._conn.execute(
            "SELECT * FROM tombstones WHERE project_id=? AND tool=? AND "
            "actor=? AND key_hash=?",
            (project_id, tool, actor,
             scoped_key_hash(project_id, tool, actor,
                             idempotency_key))).fetchone()
        if row is None:
            return None
        return Tombstone(project_id, tool, actor, row["request_hash"],
                         row["original_state"], row["purged_at"],
                         row["expires_at"])
