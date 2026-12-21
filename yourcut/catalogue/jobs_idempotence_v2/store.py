"""Prototype jobs idempotence v2 — logique pure + store SQLite (tmp).

Répond aux défauts §6 de ``qa-plan-corrections-qa-qa-bde.md`` contre
``yourcut/mcp/jobs.py`` (lecture seule, aucun câblage produit) :

1. clé **scopée** ``(project_id, outil, acteur, clé)`` — la clé brute
   n'est jamais stockée, seul son hash scopé l'est ;
2. **rejeu avant refus d'approbation** : un rejeu (même scope, même
   ``request_hash``) renvoie l'enregistrement existant quel que soit
   l'état d'approbation du nouvel appel ; le refus
   ``plan_approval_required`` ne s'applique qu'à une **création**, et
   ne brûle pas la clé ;
3. ``request_hash`` / ``pair_hash`` sur sérialisation canonique nommée
   (celle de ``jobs.py`` : JSON trié, séparateurs compacts, UTF-8,
   ``allow_nan=False``), hash sur la forme **post-validation**
   (``params_clean`` fourni par l'appelant) ;
4. purge → **tombstone** : la clé reste réservée (rejeu terminal sans
   résurrection, conflit si hash différent) jusqu'à expiration
   explicite du tombstone ;
5. **redémarrage** : store fichier durable ; ``queued`` survit,
   ``running`` → ``failed/interrupted_restart`` (aucun résultat
   partiel), ``sending`` → ``send_uncertain`` (jamais renvoyé en
   silence : réconciliation explicite) ;
6. **superseded / consommateurs** : un job consommé (timeline,
   publication) ne peut pas être supplanté/annulé en silence ;
   ``force`` marque les consommateurs ``stale`` et les renvoie —
   il ne défait ni l'insertion ni la publication ;
7. **prepared → sent** : route explicite
   ``prepared → sending → sent`` (claim CAS + réévaluation
   d'approbation au claim), échec d'envoi → retour ``prepared`` ;
8. **concurrence** : transactions ``BEGIN IMMEDIATE`` + contrainte
   d'unicité sur la clé scopée ; transitions en compare-and-swap sur
   ``revision``.

Aucun handler n'est exécuté ici : le prototype modélise le contrat
d'idempotence/cycle de vie, pas les moteurs.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "JobIdempotenceError",
    "JobStoreV2",
    "canonical_json",
    "pair_hash",
    "request_hash",
    "scoped_key_hash",
]

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_MAX_PARAMS_BYTES = 64 * 1024
_APPROVAL_LEVELS = ("none", "plan", "enhanced")
# États terminaux purgeables en tombstone. prepared/sending/scheduled/
# send_uncertain n'y sont jamais : une publication en vol ne se purge pas.
_TERMINAL = frozenset({"succeeded", "failed", "cancelled", "superseded", "sent"})
_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"running", "cancelled"}),
    "running": frozenset({"succeeded", "failed", "cancelled"}),
    "succeeded": frozenset({"superseded"}),
    "failed": frozenset(),
    "cancelled": frozenset(),
    "superseded": frozenset(),
    "prepared": frozenset({"sending", "scheduled", "cancelled"}),
    "sending": frozenset({"sent", "prepared", "send_uncertain"}),
    "send_uncertain": frozenset({"sent", "prepared"}),
    "scheduled": frozenset({"sending", "cancelled"}),
    "sent": frozenset(),
}
_FORBIDDEN_RESULT_KEYS = frozenset(
    {"path", "paths", "absolute_path", "file_path", "url", "api_key",
     "token", "secret", "password", "credential"})


class JobIdempotenceError(Exception):
    """Refus typé ; ``code`` est le contrat stable, ``detail`` sans secret."""

    def __init__(self, code: str, message: str,
                 detail: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message,
                "detail": self.detail}


def _invalid(message: str) -> JobIdempotenceError:
    return JobIdempotenceError("invalid_argument", message)


# --- hash canoniques (sérialisation citée : jobs.py::_canonical) ------

def canonical_json(value: Any) -> bytes:
    """JSON trié, séparateurs compacts, UTF-8, flottants non finis refusés."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha256(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value)).hexdigest()


def scoped_key_hash(project_id: str, tool: str, actor_id: str,
                    idempotency_key: str) -> str:
    """Hash de la clé scopée projet+outil+acteur (préfixe de domaine v2)."""
    return _sha256({"v": 2, "project_id": project_id, "tool": tool,
                    "actor_id": actor_id, "key": idempotency_key})


def request_hash(tool: str, params_clean: Mapping[str, Any]) -> str:
    """Hash de la requête **post-validation** (forme canonique du kind).

    Le validateur du kind est tenu de conserver les champs du contrat :
    un champ retiré/normalisé par lui collisionne ici, par construction.
    """
    return _sha256({"tool": tool, "params": dict(params_clean)})


def pair_hash(job_id: str, output_asset_id: str, req_hash: str) -> str:
    """``sha256`` canonique de ``{job_id, output_asset_id, request_hash}``."""
    for name, val in (("job_id", job_id),
                      ("output_asset_id", output_asset_id),
                      ("request_hash", req_hash)):
        if not isinstance(val, str) or not val:
            raise _invalid(f"pair_hash : {name} chaîne non vide requise")
    return _sha256({"job_id": job_id, "output_asset_id": output_asset_id,
                    "request_hash": req_hash})


def _check_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _invalid(f"{name} : identifiant 1-128 [A-Za-z0-9_.:-] requis")
    return value


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  scoped_key TEXT PRIMARY KEY,
  job_id TEXT NOT NULL UNIQUE,
  project_id TEXT NOT NULL, tool TEXT NOT NULL, actor_id TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  status TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 0,
  params_json TEXT,
  output_asset_id TEXT, pair_hash TEXT, publish_id TEXT,
  replacement_job_id TEXT,
  error_code TEXT,
  created_seq INTEGER NOT NULL,
  tombstone INTEGER NOT NULL DEFAULT 0,
  tombstone_expires_at REAL
);
CREATE TABLE IF NOT EXISTS consumers (
  job_id TEXT NOT NULL, consumer_id TEXT NOT NULL, kind TEXT NOT NULL,
  stale INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (job_id, consumer_id)
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v INTEGER NOT NULL);
"""


class JobStoreV2:
    """Store durable (fichier SQLite) du contrat d'idempotence v2."""

    def __init__(self, path: str, *, recover_on_open: bool = True) -> None:
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, timeout=5.0,
                                     check_same_thread=False,
                                     isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        if recover_on_open:
            self._recover()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- interne ---------------------------------------------------------

    def _tx(self, fn):
        """BEGIN IMMEDIATE sérialisé ; retry borné sur verrou inter-instance."""
        with self._lock:
            for attempt in range(50):
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                    break
                except sqlite3.OperationalError:
                    if attempt == 49:
                        raise
                    time.sleep(0.01)
            try:
                out = fn(self._conn)
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")
            return out

    def _recover(self) -> None:
        def fn(c: sqlite3.Connection) -> None:
            # running : échec propre, aucun résultat partiel publié.
            c.execute(
                "UPDATE jobs SET status='failed',"
                " error_code='interrupted_restart', output_asset_id=NULL,"
                " pair_hash=NULL, revision=revision+1"
                " WHERE status='running' AND tombstone=0")
            # sending : l'envoi externe a pu partir ; jamais de renvoi
            # silencieux, réconciliation explicite exigée.
            c.execute(
                "UPDATE jobs SET status='send_uncertain',"
                " revision=revision+1"
                " WHERE status='sending' AND tombstone=0")
        self._tx(fn)

    @staticmethod
    def _public(row: sqlite3.Row, *, replayed: bool) -> dict[str, Any]:
        if row["status"] not in _TRANSITIONS:
            raise JobIdempotenceError(
                "job_store_corrupt",
                f"Statut inconnu en store : {row['status']!r} (fail-closed).")
        return {
            "job_id": row["job_id"], "project_id": row["project_id"],
            "tool": row["tool"], "status": row["status"],
            "revision": row["revision"],
            "request_hash": row["request_hash"],
            "output_asset_id": row["output_asset_id"],
            "pair_hash": row["pair_hash"], "publish_id": row["publish_id"],
            "replacement_job_id": row["replacement_job_id"],
            "error_code": row["error_code"],
            "tombstone": bool(row["tombstone"]),
            "replayed": replayed,
        }

    def _get_row(self, c: sqlite3.Connection, job_id: str) -> sqlite3.Row:
        row = c.execute("SELECT * FROM jobs WHERE job_id=?",
                        (job_id,)).fetchone()
        if row is None:
            raise JobIdempotenceError(
                "job_not_found", "Job inconnu dans ce store.")
        return row

    # -- création / rejeu --------------------------------------------------

    def start(self, *, project_id: Any, tool: Any, actor_id: Any,
              idempotency_key: Any, params_clean: Any,
              approval_level: str = "none", plan_approved: bool = False,
              mode: str = "job") -> dict[str, Any]:
        """Crée ou rejoue. Ordre : scope → rejeu/conflit → approbation → création.

        ``mode='publish'`` crée en ``prepared`` (route prepared→sent) ;
        ``mode='job'`` crée en ``queued``.
        """
        project_id = _check_id("project_id", project_id)
        actor_id = _check_id("actor_id", actor_id)
        if not isinstance(tool, str) or not _TOOL_RE.match(tool):
            raise _invalid("tool : nom d'outil [a-z][a-z0-9_]* requis")
        if not isinstance(idempotency_key, str) \
                or not 1 <= len(idempotency_key) <= 256:
            raise _invalid("idempotency_key : chaîne de 1 à 256 requise")
        if approval_level not in _APPROVAL_LEVELS:
            raise _invalid("approval_level : none|plan|enhanced")
        if mode not in ("job", "publish"):
            raise _invalid("mode : job|publish")
        if not isinstance(params_clean, Mapping):
            raise _invalid("params_clean : objet post-validation attendu")
        try:
            params_bytes = canonical_json(dict(params_clean))
        except (TypeError, ValueError):
            raise _invalid("params_clean : JSON canonique requis") from None
        if any(isinstance(k, str) and k.lower() in _FORBIDDEN_RESULT_KEYS
               for k in params_clean):
            raise _invalid("params_clean : champ chemin/secret interdit")
        if len(params_bytes) > _MAX_PARAMS_BYTES:
            raise _invalid("params_clean trop volumineux (> 64 Kio)")
        req = request_hash(tool, params_clean)
        key = scoped_key_hash(project_id, tool, actor_id, idempotency_key)
        initial = "prepared" if mode == "publish" else "queued"

        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            row = c.execute("SELECT * FROM jobs WHERE scoped_key=?",
                            (key,)).fetchone()
            if row is not None:
                # Rejeu/conflit AVANT tout refus d'approbation, quel que
                # soit l'état (y compris failed/cancelled/superseded/
                # tombstone) : le scope garantit que c'est le même acteur.
                if row["request_hash"] != req:
                    raise JobIdempotenceError(
                        "idempotency_conflict",
                        "Même clé scopée, requête différente : refusé, "
                        "rien relancé.")
                return self._public(row, replayed=True)
            if approval_level != "none" and plan_approved is not True:
                # Création refusée : aucune ligne, la clé n'est pas brûlée.
                raise JobIdempotenceError(
                    "plan_approval_required",
                    f"L'outil {tool} exige une approbation "
                    f"{approval_level} liée à un plan ; rien créé.")
            seq_row = c.execute(
                "INSERT INTO meta(k,v) VALUES('seq',1) "
                "ON CONFLICT(k) DO UPDATE SET v=v+1 RETURNING v").fetchone()
            job_id = "job_" + uuid.uuid4().hex[:24]
            c.execute(
                "INSERT INTO jobs(scoped_key,job_id,project_id,tool,"
                "actor_id,request_hash,status,params_json,created_seq) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (key, job_id, project_id, tool, actor_id, req, initial,
                 params_bytes.decode("utf-8"), seq_row[0]))
            return self._public(self._get_row(c, job_id), replayed=False)

        return self._tx(fn)

    def status(self, job_id: Any) -> dict[str, Any]:
        job_id = _check_id("job_id", job_id)
        with self._lock:
            return self._public(self._get_row(self._conn, job_id),
                                replayed=False)

    # -- transitions CAS ---------------------------------------------------

    def transition(self, job_id: Any, *, expected_revision: Any,
                   new_status: str, output_asset_id: Optional[str] = None,
                   publish_id: Optional[str] = None,
                   error_code: Optional[str] = None) -> dict[str, Any]:
        """Transition conditionnelle (CAS révision) ; jamais depuis terminal
        hors table, jamais ``succeeded`` sans ``output_asset_id`` (pair_hash
        calculé ici), jamais ``sent`` sans ``publish_id``."""
        job_id = _check_id("job_id", job_id)
        if isinstance(expected_revision, bool) \
                or not isinstance(expected_revision, int) \
                or expected_revision < 0:
            raise _invalid("expected_revision : entier ≥ 0 requis")
        if new_status not in _TRANSITIONS:
            raise _invalid(f"new_status inconnu : {new_status!r}")
        if output_asset_id is not None:
            _check_id("output_asset_id", output_asset_id)
        if publish_id is not None:
            _check_id("publish_id", publish_id)
        if new_status == "succeeded" and not output_asset_id:
            raise _invalid("succeeded exige output_asset_id")
        if new_status == "sent" and not publish_id:
            raise _invalid("sent exige publish_id")

        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            row = self._get_row(c, job_id)
            if row["tombstone"]:
                raise JobIdempotenceError(
                    "invalid_transition", "Job purgé (tombstone) : figé.")
            if row["revision"] != expected_revision:
                raise JobIdempotenceError(
                    "stale_state",
                    "Révision périmée : relire l'état avant d'agir (CAS).",
                    {"current_revision": row["revision"],
                     "current_status": row["status"]})
            if new_status not in _TRANSITIONS[row["status"]]:
                raise JobIdempotenceError(
                    "invalid_transition",
                    f"{row['status']} → {new_status} interdit.")
            ph = pair_hash(job_id, output_asset_id, row["request_hash"]) \
                if new_status == "succeeded" else row["pair_hash"]
            c.execute(
                "UPDATE jobs SET status=?, revision=revision+1,"
                " output_asset_id=COALESCE(?,output_asset_id), pair_hash=?,"
                " publish_id=COALESCE(?,publish_id), error_code=?"
                " WHERE job_id=? AND revision=?",
                (new_status, output_asset_id, ph, publish_id, error_code,
                 job_id, expected_revision))
            return self._public(self._get_row(c, job_id), replayed=False)

        return self._tx(fn)

    # -- prepared → sent -----------------------------------------------------

    def claim_send(self, job_id: Any, *, expected_revision: Any,
                   approval_level_now: str,
                   plan_approved_now: bool) -> dict[str, Any]:
        """prepared/scheduled → sending, avec réévaluation d'approbation.

        L'appelant n'envoie à l'extérieur qu'après un claim réussi, puis
        ``transition(..., 'sent', publish_id=...)`` ou retour
        ``'prepared'`` si l'envoi a échoué avant départ. Un seul claim
        gagne en concurrence (CAS) : pas de double envoi par cette route.
        """
        if approval_level_now not in _APPROVAL_LEVELS:
            raise _invalid("approval_level_now : none|plan|enhanced")
        if approval_level_now != "none" and plan_approved_now is not True:
            raise JobIdempotenceError(
                "plan_approval_required",
                "Réévaluation à l'envoi : approbation absente ou périmée, "
                "le paquet reste prepared, rien n'est envoyé.")
        return self.transition(job_id, expected_revision=expected_revision,
                               new_status="sending")

    # -- consommateurs / superseded ------------------------------------------

    def register_consumer(self, job_id: Any, *, consumer_id: Any,
                          kind: Any) -> dict[str, Any]:
        """Déclare qu'un consommateur a intégré la sortie (timeline/publish)."""
        job_id = _check_id("job_id", job_id)
        consumer_id = _check_id("consumer_id", consumer_id)
        kind = _check_id("kind", kind)

        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            row = self._get_row(c, job_id)
            if row["status"] not in ("succeeded", "sent"):
                raise JobIdempotenceError(
                    "invalid_transition",
                    "Seule une sortie succeeded/sent peut être consommée.")
            c.execute(
                "INSERT INTO consumers(job_id,consumer_id,kind) VALUES(?,?,?)"
                " ON CONFLICT(job_id,consumer_id) DO NOTHING",
                (job_id, consumer_id, kind))
            return {"job_id": job_id, "consumer_id": consumer_id,
                    "kind": kind}

        return self._tx(fn)

    def _consumers(self, c: sqlite3.Connection,
                   job_id: str) -> list[dict[str, Any]]:
        return [{"consumer_id": r["consumer_id"], "kind": r["kind"],
                 "stale": bool(r["stale"])}
                for r in c.execute(
                    "SELECT * FROM consumers WHERE job_id=? "
                    "ORDER BY consumer_id", (job_id,))]

    def supersede(self, job_id: Any, *, replacement_job_id: Optional[str] = None,
                  force: bool = False) -> dict[str, Any]:
        """succeeded → superseded. Consommé + sans force = refus typé ;
        avec force, consommateurs marqués stale et renvoyés à réparer —
        l'insertion/publication n'est **pas** défaite ici."""
        job_id = _check_id("job_id", job_id)
        if replacement_job_id is not None:
            _check_id("replacement_job_id", replacement_job_id)

        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            row = self._get_row(c, job_id)
            if row["status"] == "superseded":
                out = self._public(row, replayed=True)
                out["consumers"] = self._consumers(c, job_id)
                return out
            if row["status"] != "succeeded":
                raise JobIdempotenceError(
                    "invalid_transition",
                    f"supersede depuis {row['status']} interdit.")
            consumers = self._consumers(c, job_id)
            active = [x for x in consumers if not x["stale"]]
            if active and force is not True:
                raise JobIdempotenceError(
                    "superseded_blocked_by_consumers",
                    "Sortie déjà consommée : superseded ne défait ni "
                    "l'insertion ni la publication ; force explicite ou "
                    "réparation des consommateurs d'abord.",
                    {"consumers": active})
            c.execute(
                "UPDATE jobs SET status='superseded', revision=revision+1,"
                " replacement_job_id=? WHERE job_id=?",
                (replacement_job_id, job_id))
            c.execute("UPDATE consumers SET stale=1 WHERE job_id=?",
                      (job_id,))
            out = self._public(self._get_row(c, job_id), replayed=False)
            out["consumers"] = self._consumers(c, job_id)
            out["consumer_repair_required"] = bool(active)
            return out

        return self._tx(fn)

    def cancel_batch(self, job_ids: Sequence[Any]) -> dict[str, Any]:
        """Annulation de lot atomique (une transaction).

        queued/running/prepared/scheduled → cancelled ; succeeded non
        consommé → superseded ; succeeded consommé ou sent → bloqué,
        intact, rapporté. Un job qui finit en concurrence gagne ou perd
        entièrement : ``transition`` CAS refuse ensuite l'autre issue.
        """
        ids = [_check_id("job_id", j) for j in job_ids]

        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            cancelled, superseded, blocked = [], [], []
            for job_id in ids:
                row = c.execute("SELECT * FROM jobs WHERE job_id=?",
                                (job_id,)).fetchone()
                if row is None:
                    blocked.append({"job_id": job_id, "reason": "job_not_found"})
                    continue
                st = row["status"]
                if st in ("queued", "running", "prepared", "scheduled"):
                    c.execute(
                        "UPDATE jobs SET status='cancelled',"
                        " revision=revision+1 WHERE job_id=?", (job_id,))
                    cancelled.append(job_id)
                elif st == "succeeded":
                    active = [x for x in self._consumers(c, job_id)
                              if not x["stale"]]
                    if active:
                        blocked.append({"job_id": job_id,
                                        "reason": "consumed",
                                        "consumers": active})
                    else:
                        c.execute(
                            "UPDATE jobs SET status='superseded',"
                            " revision=revision+1 WHERE job_id=?", (job_id,))
                        superseded.append(job_id)
                elif st in ("cancelled", "superseded"):
                    cancelled.append(job_id)  # déjà terminal annulé : idempotent
                else:  # failed, sent, sending, send_uncertain
                    blocked.append({"job_id": job_id, "reason": st})
            return {"cancelled": cancelled, "superseded": superseded,
                    "blocked": blocked}

        return self._tx(fn)

    # -- purge tombstone ------------------------------------------------------

    def purge(self, *, max_retained_terminal: int, now: float,
              tombstone_ttl_s: float) -> dict[str, Any]:
        """Terminaux au-delà de la rétention → tombstone (payload effacé,
        clé/hash/sortie/pair_hash conservés jusqu'à ``now+ttl``)."""
        if isinstance(max_retained_terminal, bool) \
                or not isinstance(max_retained_terminal, int) \
                or max_retained_terminal < 0:
            raise _invalid("max_retained_terminal : entier ≥ 0")
        if tombstone_ttl_s <= 0:
            raise _invalid("tombstone_ttl_s > 0 requis (fenêtre explicite)")

        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            rows = c.execute(
                "SELECT job_id FROM jobs WHERE tombstone=0 AND status IN "
                f"({','.join('?' * len(_TERMINAL))}) ORDER BY created_seq",
                tuple(sorted(_TERMINAL))).fetchall()
            excess = rows[:max(0, len(rows) - max_retained_terminal)]
            for r in excess:
                c.execute(
                    "UPDATE jobs SET tombstone=1, params_json=NULL,"
                    " tombstone_expires_at=? WHERE job_id=?",
                    (now + tombstone_ttl_s, r["job_id"]))
            return {"tombstoned": [r["job_id"] for r in excess]}

        return self._tx(fn)

    def purge_tombstones(self, *, now: float) -> dict[str, Any]:
        """Libère les clés dont le tombstone a expiré (seule libération)."""
        def fn(c: sqlite3.Connection) -> dict[str, Any]:
            rows = c.execute(
                "SELECT job_id FROM jobs WHERE tombstone=1 "
                "AND tombstone_expires_at<=?", (now,)).fetchall()
            c.execute(
                "DELETE FROM consumers WHERE job_id IN (SELECT job_id FROM "
                "jobs WHERE tombstone=1 AND tombstone_expires_at<=?)", (now,))
            c.execute(
                "DELETE FROM jobs WHERE tombstone=1 "
                "AND tombstone_expires_at<=?", (now,))
            return {"released": [r["job_id"] for r in rows]}

        return self._tx(fn)
