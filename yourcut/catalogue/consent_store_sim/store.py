"""Simulation — store persistant de consentement voix v3 (prototype tmp).

Comble le trou explicite du gate mémoire-seule
(``yourcut/catalogue/voice_consent_v3_sim/``) : là, un redémarrage perd
consentements **et révocations** (fail-open après restart). Ici, l'état
est persisté dans un fichier JSON **sous le répertoire temporaire
uniquement** (garde ``tmp`` seulement : tout chemin hors tmp, symlink
compris, est refusé — ce prototype ne peut pas devenir un store produit
par accident).

Propriétés simulées et testées :

- **liaison compte + voix + usages + expiration** (fenêtre
  ``[granted_at, expires_at)``, ≤ 366 jours, mêmes codes de refus que
  le gate v3) ; aucune voix réelle, aucun audio : ``voice_id`` est un
  identifiant opaque factice ;
- **révocation immédiate et durable** : chaque opération relit le
  fichier, la révocation est écrite atomiquement (fichier temporaire +
  ``os.replace`` + fsync) **avant** d'être acquittée ; une autre
  instance (ou un redémarrage) voit le refus dès l'autorisation
  suivante ;
- **commercial = step-up déclaré** : l'usage
  ``publication_commercial`` exige ``step_up_declared=True`` à l'octroi
  et le champ est revérifié à l'autorisation. C'est une *déclaration*
  simulée, pas une preuve d'identité vérifiée : aucune identité réelle
  n'est authentifiée ici, la valeur juridique n'est pas tranchée ;
- **fail-closed** : fichier corrompu, schéma inconnu, checksum faux,
  enregistrement altéré (ex. ``revoked_at`` effacé sans recalcul),
  champ inconnu, doublon d'id → autorisation refusée et octroi refusé
  (jamais d'écrasement d'un fichier corrompu, qui effacerait des
  révocations). Le checksum SHA-256 détecte corruption/altération
  naïve ; sans secret, ce n'est **pas** une authenticité
  cryptographique (un attaquant peut le recalculer).

Limites assumées : verrou intra-processus seulement (multi-processus =
dernier écrivain gagne, documenté), pas de chiffrement, pas de preuve
d'identité, pas de serveur Quantum, aucun MCP, aucun câblage produit.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

SCHEMA = "yourcut.voice-consent-store-sim/3"
MAX_VALIDITY = timedelta(days=366)
USAGES = frozenset({"preview_internal", "publication_noncommercial",
                    "publication_commercial"})
COMMERCIAL_USAGE = "publication_commercial"

_ACCOUNT_RE = re.compile(r"^qacct_[A-Za-z0-9_-]{8,64}$")
_VOICE_RE = re.compile(r"^voice_[A-Za-z0-9_-]{8,64}$")
_CONSENT_RE = re.compile(r"^consent_[A-Za-z0-9_-]{8,64}$")

_RECORD_KEYS = frozenset({
    "consent_id", "account_id", "voice_id", "usages", "granted_at",
    "expires_at", "step_up_declared", "revoked_at",
})
_EVENT_KEYS = frozenset({"event", "at", "consent_id", "account_id"})


class ConsentRefused(Exception):
    """Refus codé (octroi/révocation). L'autorisation rend une
    ``Decision`` refusée plutôt que de lever."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class StorePathRefused(Exception):
    """Chemin hors tmp (ou cible symlink hors tmp, ou répertoire)."""


class StoreCorrupt(Exception):
    """Fichier présent mais illisible/invalide : fail-closed, jamais
    écrasé par un octroi."""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str  # "allowed" ou code de refus stable


def _aware(dt: Any) -> bool:
    return (isinstance(dt, datetime) and dt.tzinfo is not None
            and dt.utcoffset() is not None)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if _aware(dt) else None


def _checksum(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(
        f"{SCHEMA}\x00{canonical}".encode("utf-8")).hexdigest()


def _validate_record(rec: Any) -> dict[str, Any]:
    """Validation stricte d'un enregistrement relu du disque.

    Toute anomalie = ``StoreCorrupt`` (fail-closed) : on ne « répare »
    jamais un consentement relu.
    """
    if not isinstance(rec, dict) or set(rec) != _RECORD_KEYS:
        raise StoreCorrupt("record_keys")
    if not isinstance(rec["consent_id"], str) \
            or not _CONSENT_RE.match(rec["consent_id"]):
        raise StoreCorrupt("consent_id")
    if not isinstance(rec["account_id"], str) \
            or not _ACCOUNT_RE.match(rec["account_id"]):
        raise StoreCorrupt("account_id")
    if not isinstance(rec["voice_id"], str) \
            or not _VOICE_RE.match(rec["voice_id"]):
        raise StoreCorrupt("voice_id")
    usages = rec["usages"]
    if not isinstance(usages, list) or not usages \
            or len(set(usages)) != len(usages) \
            or not all(isinstance(u, str) and u in USAGES for u in usages):
        raise StoreCorrupt("usages")
    granted = _parse_iso(rec["granted_at"])
    expires = _parse_iso(rec["expires_at"])
    if granted is None or expires is None or expires <= granted \
            or expires - granted > MAX_VALIDITY:
        raise StoreCorrupt("window")
    if not isinstance(rec["step_up_declared"], bool):
        raise StoreCorrupt("step_up_declared")
    if COMMERCIAL_USAGE in usages and rec["step_up_declared"] is not True:
        # Un enregistrement commercial sans step-up déclaré n'a pas pu
        # être produit par grant() : altération ou bug, on refuse tout.
        raise StoreCorrupt("commercial_without_step_up")
    if rec["revoked_at"] is not None:
        revoked = _parse_iso(rec["revoked_at"])
        if revoked is None or revoked < granted:
            raise StoreCorrupt("revoked_at")
    return rec


def _validate_event(ev: Any) -> dict[str, Any]:
    if not isinstance(ev, dict) or set(ev) != _EVENT_KEYS:
        raise StoreCorrupt("event_keys")
    if ev["event"] not in ("granted", "revoked"):
        raise StoreCorrupt("event_kind")
    if _parse_iso(ev["at"]) is None:
        raise StoreCorrupt("event_at")
    if not isinstance(ev["consent_id"], str) \
            or not _CONSENT_RE.match(ev["consent_id"]):
        raise StoreCorrupt("event_consent_id")
    if not isinstance(ev["account_id"], str) \
            or not _ACCOUNT_RE.match(ev["account_id"]):
        raise StoreCorrupt("event_account_id")
    return ev


# Verrous intra-processus partagés par chemin résolu : deux instances du
# même fichier sérialisent leurs lectures-écritures dans ce processus.
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(str(path), threading.Lock())


class ConsentStoreSim:
    """Store JSON persistant simulé, tmp uniquement.

    Aucune donnée n'est cachée en mémoire entre opérations : chaque
    appel relit le fichier sous verrou, donc une révocation commise par
    une autre instance est visible immédiatement, et un « redémarrage »
    (nouvelle instance) conserve octrois et révocations.
    """

    def __init__(self, path: Any) -> None:
        raw = Path(path)
        # resolve() suit les symlinks : un lien dans tmp pointant hors
        # tmp est refusé comme un chemin hors tmp direct.
        resolved = raw.resolve()
        tmp_root = Path(tempfile.gettempdir()).resolve()
        if resolved == tmp_root or tmp_root not in resolved.parents:
            raise StorePathRefused(f"hors tmp: {resolved}")
        if resolved.exists() and resolved.is_dir():
            raise StorePathRefused(f"répertoire: {resolved}")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self._path = resolved
        self._lock = _lock_for(resolved)

    @property
    def path(self) -> Path:
        return self._path

    # -- persistance ---------------------------------------------------
    def _load(self) -> dict[str, Any]:
        """Relit et valide tout l'état. Fichier absent = store vide ;
        fichier présent mais invalide = ``StoreCorrupt``."""
        if not self._path.exists():
            return {"schema": SCHEMA, "records": [], "events": []}
        try:
            raw = self._path.read_bytes()
        except OSError as exc:
            raise StoreCorrupt(f"lecture: {exc}") from exc
        if not raw.strip():
            raise StoreCorrupt("fichier vide")
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StoreCorrupt("json invalide") from exc
        if not isinstance(doc, dict) or set(doc) != {"payload", "checksum"}:
            raise StoreCorrupt("enveloppe")
        payload, checksum = doc["payload"], doc["checksum"]
        if not isinstance(payload, dict) \
                or set(payload) != {"schema", "records", "events"} \
                or payload["schema"] != SCHEMA \
                or not isinstance(payload["records"], list) \
                or not isinstance(payload["events"], list):
            raise StoreCorrupt("payload")
        if not isinstance(checksum, str) or checksum != _checksum(payload):
            raise StoreCorrupt("checksum")
        seen: set[str] = set()
        for rec in payload["records"]:
            _validate_record(rec)
            if rec["consent_id"] in seen:
                raise StoreCorrupt("doublon consent_id")
            seen.add(rec["consent_id"])
        for ev in payload["events"]:
            _validate_event(ev)
        return payload

    def _persist(self, payload: dict[str, Any]) -> None:
        """Écriture atomique : temporaire même répertoire, fsync,
        ``os.replace``, fsync du répertoire. Un crash laisse soit
        l'ancien, soit le nouveau fichier — jamais un fichier tronqué.
        En cas d'échec, l'ancien état reste seul visible (rollback
        naturel : rien n'est caché en mémoire)."""
        doc = {"payload": payload, "checksum": _checksum(payload)}
        data = json.dumps(doc, sort_keys=True,
                          ensure_ascii=False).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(dir=str(self._path.parent),
                                        prefix=".consent-store-sim-",
                                        suffix=".tmp")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self._path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        dir_fd = os.open(str(self._path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    # -- octroi ---------------------------------------------------------
    def grant(self, *, consent_id: Any, account_id: Any, voice_id: Any,
              usages: Any, granted_at: Any, expires_at: Any,
              step_up_declared: Any = False, now: Any) -> None:
        """Enregistre et persiste un consentement v3 simulé.

        Lève ``ConsentRefused`` codé, ou ``StoreCorrupt`` si le fichier
        existant est invalide (jamais écrasé). Le commercial exige
        ``step_up_declared is True`` (déclaration, pas preuve).
        """
        with self._lock:
            if not _aware(now) or not _aware(granted_at) \
                    or not _aware(expires_at):
                raise ConsentRefused("timestamp_naive_or_malformed")
            if not isinstance(consent_id, str) \
                    or not _CONSENT_RE.match(consent_id):
                raise ConsentRefused("consent_id_malformed")
            if not isinstance(account_id, str) \
                    or not _ACCOUNT_RE.match(account_id):
                raise ConsentRefused("account_id_malformed")
            if not isinstance(voice_id, str) \
                    or not _VOICE_RE.match(voice_id):
                raise ConsentRefused("voice_id_malformed")
            if not isinstance(usages, (set, frozenset, list, tuple)) \
                    or not usages \
                    or not all(isinstance(u, str) for u in usages) \
                    or not set(usages) <= USAGES:
                raise ConsentRefused("usage_unknown_or_empty")
            if not isinstance(step_up_declared, bool):
                raise ConsentRefused("step_up_declared_malformed")
            if COMMERCIAL_USAGE in usages and step_up_declared is not True:
                raise ConsentRefused("commercial_requires_step_up_declared")
            if granted_at > now:
                raise ConsentRefused("consent_not_yet_valid")
            if expires_at <= granted_at or expires_at <= now:
                raise ConsentRefused("consent_already_expired")
            if expires_at - granted_at > MAX_VALIDITY:
                raise ConsentRefused("consent_validity_too_long")
            payload = self._load()  # StoreCorrupt si fichier invalide
            if any(r["consent_id"] == consent_id
                   for r in payload["records"]):
                # Même révoqué : un id ne ressuscite jamais.
                raise ConsentRefused("consent_id_duplicate")
            payload["records"].append({
                "consent_id": consent_id,
                "account_id": account_id,
                "voice_id": voice_id,
                "usages": sorted(set(usages)),
                "granted_at": _iso(granted_at),
                "expires_at": _iso(expires_at),
                "step_up_declared": step_up_declared,
                "revoked_at": None,
            })
            payload["events"].append({
                "event": "granted", "at": _iso(now),
                "consent_id": consent_id, "account_id": account_id,
            })
            try:
                self._persist(payload)
            except OSError as exc:
                raise ConsentRefused("store_persist_failed") from exc

    # -- révocation immédiate -------------------------------------------
    def revoke(self, *, consent_id: Any, account_id: Any, now: Any) -> None:
        """Révoque et persiste avant acquittement : l'autorisation
        suivante, y compris via une autre instance ou après
        redémarrage, refuse (``consent_revoked``)."""
        with self._lock:
            if not _aware(now):
                raise ConsentRefused("timestamp_naive_or_malformed")
            payload = self._load()
            rec = next((r for r in payload["records"]
                        if r["consent_id"] == consent_id), None)
            if rec is None:
                raise ConsentRefused("consent_unknown")
            if account_id != rec["account_id"]:
                raise ConsentRefused("account_mismatch")
            if rec["revoked_at"] is not None:
                raise ConsentRefused("consent_already_revoked")
            if now < _parse_iso(rec["granted_at"]):
                # Sinon l'enregistrement persisté serait invalide à la
                # relecture (revoked_at < granted_at) et brickerait le
                # store en store_corrupt permanent.
                raise ConsentRefused("timestamp_before_grant")
            rec["revoked_at"] = _iso(now)
            payload["events"].append({
                "event": "revoked", "at": _iso(now),
                "consent_id": rec["consent_id"],
                "account_id": rec["account_id"],
            })
            try:
                self._persist(payload)
            except OSError as exc:
                raise ConsentRefused("store_persist_failed") from exc

    # -- autorisation -----------------------------------------------------
    def authorize(self, *, consent_id: Any, account_id: Any,
                  voice_id: Any, usage: Any, now: Any) -> Decision:
        """Décision fail-closed, relue du disque à chaque appel.
        Ne reçoit ni audio ni texte ; n'écrit jamais le fichier."""
        if not _aware(now):
            return Decision(False, "timestamp_naive_or_malformed")
        with self._lock:
            try:
                payload = self._load()
            except StoreCorrupt:
                return Decision(False, "store_corrupt")
            rec = next((r for r in payload["records"]
                        if r["consent_id"] == consent_id), None)
            if rec is None:
                return Decision(False, "consent_unknown")
            if rec["revoked_at"] is not None:
                return Decision(False, "consent_revoked")
            if now < _parse_iso(rec["granted_at"]):
                return Decision(False, "consent_not_yet_valid")
            if now >= _parse_iso(rec["expires_at"]):
                return Decision(False, "consent_expired")
            if account_id != rec["account_id"]:
                return Decision(False, "account_mismatch")
            if voice_id != rec["voice_id"]:
                return Decision(False, "voice_mismatch")
            if not isinstance(usage, str) or usage not in USAGES:
                return Decision(False, "usage_unknown")
            if usage not in rec["usages"]:
                return Decision(False, "usage_not_covered_commercial"
                                if usage == COMMERCIAL_USAGE
                                else "usage_not_covered")
            if usage == COMMERCIAL_USAGE \
                    and rec["step_up_declared"] is not True:
                return Decision(False,
                                "commercial_requires_step_up_declared")
            return Decision(True, "allowed")

    # -- lecture pour démo/tests ------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        """Copie validée de l'état relu du disque (scalaires only)."""
        with self._lock:
            payload = self._load()
            return json.loads(json.dumps(payload))
