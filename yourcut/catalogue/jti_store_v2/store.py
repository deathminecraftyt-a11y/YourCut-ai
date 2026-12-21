"""Magasin ``jti`` v2 : prototype durable, corrections QA F1–F7.

Successeur **non câblé** de ``jti_store`` v1 (voir
``docs/catalogue/qa-jti-store.md`` et ``docs/catalogue/jti-store-v2.md``).
Même logique métier (usage unique atomique, brûlé après signature
vérifiée en amont, TTL par scope, rejeu/conflit/révoqué distincts,
capacité fail-closed sans éviction), avec les causes racines corrigées :

- **F1 types non hashables** : tout test d'appartenance (``scope``,
  ``status``…) est précédé d'un ``isinstance(..., str)`` ; une liste ou
  un dict donne ``invalid_argument`` / ``jti_store_corrupt``, jamais un
  ``TypeError`` hors contrat.
- **F2 intégrité d'instantané** : l'instantané v2 porte un MAC
  HMAC-SHA256 (clé injectée, jamais sérialisée), un ``key_id`` dérivé
  et une ``generation`` monotone. Effacer/forger un instantané sans la
  clé échoue (``jti_store_integrity``) ; un instantané vide valide ne
  peut être produit que par le détenteur de la clé. Le rollback vers un
  ancien instantané *authentique* reste possible sans ancre externe :
  ``min_generation`` permet à l'appelant qui persiste la génération
  ailleurs de le refuser (``jti_store_rollback``).
- **F3 empreintes salées/HMAC** : ``jti``/``sub``/``sid``/liaison sont
  des HMAC-SHA256 sous une sous-clé dérivée de la clé injectée — le
  recalcul par dictionnaire sans la clé ne retrouve rien. Le ``jti``
  doit en outre ressembler à un jeton CSPRNG ≥ 128 bits (≥ 22
  caractères, ≥ 8 caractères distincts) : ``"aaaaaaaaaaaaaaaa"`` est
  refusé. L'émission réelle reste au serveur (contrat G2).
- **F4 révocation de session bornée** : ``until <= now + plafond``
  (défaut 630 s = TTL max + skew, configurable jusqu'à 86 400 s),
  renouvelable par extensions successives bornées chacune.
- **F5 tombstone cohérent** : ``iat`` futur au-delà du skew refusé,
  comme ``consume``.
- **F6 diagnostic tombstone** : ``verify_consumed`` sur un tombstone
  rend ``jti_revoked`` (après contrôle de liaison), pas
  ``approval_unverified``.
- **F7 cohérence d'instantané** : clés JSON dupliquées refusées à tous
  les niveaux, ``consumed_at``/``revoked_at`` bornés par la fenêtre
  ``iat``/``exp`` (+ skew), ``revoked_at >= consumed_at``, sessions
  bornées par le plafond, epoch bornés. Toute mutation produit un
  instantané rechargeable (horodatages clampés si l'horloge recule).

La clé est **injectée** par l'appelant (coffre en production ; aucun
secret réel ici, les tests utilisent une clé de test publique).
Rotation de clé = nouveau magasin : les empreintes HMAC ne sont pas
comparables entre clés, et ``key_id`` rend l'erreur explicite
(``jti_store_key_mismatch``) au lieu d'un magasin silencieusement vide.

Durabilité fichier : voir ``durable.py`` (écriture atomique + fsync,
verrou inter-processus, relecture avant mutation). Aucun câblage
produit dans ce prototype.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Optional

# Constantes recopiées de l'oracle p0_approbation (comme v1 : duplication
# assumée en zone exclusive, l'oracle reste la référence).
SCOPES = frozenset({
    "yourcut.mcp.write_path.approve",
    "yourcut.export.publish.approve",
})
MAX_TTL = {"yourcut.mcp.write_path.approve": 600,
           "yourcut.export.publish.approve": 300}
CLOCK_SKEW = 30
DEFAULT_MAX_RECORDS = 10_000
# F4 : une révocation de session n'a à couvrir que les assertions déjà
# émises (exp <= iat + TTL max, iat <= now + skew) ; au-delà, renouveler.
DEFAULT_MAX_SESSION_REVOKE_SECONDS = max(MAX_TTL.values()) + CLOCK_SKEW
_HARD_MAX_SESSION_REVOKE_SECONDS = 86_400
_MIN_KEY_BYTES = 32
_MAX_KEY_BYTES = 1024
_MIN_JTI_LEN = 22          # ~128 bits en base64url (22 car.) ou hex (32)
_MIN_JTI_DISTINCT = 8      # rejette l'entropie nulle ("aaaa…")
_EPOCH_MAX = 4_102_444_800  # 2100-01-01 UTC, borne de cohérence
_MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_FP_RE = re.compile(r"^hmac-sha256:[0-9a-f]{64}$")
_MAC_RE = re.compile(r"^hmac-sha256:[0-9a-f]{64}$")
_KEY_ID_RE = re.compile(r"^k2-[0-9a-f]{16}$")
_SNAPSHOT_KEYS = frozenset({
    "v", "key_id", "generation", "records", "revoked_sessions", "mac"})
_RECORD_KEYS = frozenset({
    "jti", "binding", "sub", "sid", "scope", "status",
    "iat", "exp", "consumed_at", "revoked_at",
})
_SESSION_KEYS = frozenset({"sid", "until", "revoked_at"})
_STATUSES = frozenset({"consumed", "revoked"})


class JtiError(Exception):
    """Refus typé ; ``code`` est le contrat stable, sans secret dedans."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, message: str) -> JtiError:
    return JtiError(code, message)


# -- clé injectée et sous-clés (séparation de domaines) ---------------------


def _check_key(key: Any) -> bytes:
    # bytes uniquement : une str serait un secret manipulé en clair dans
    # le code appelant ; la clé vient du coffre, en octets.
    if not isinstance(key, bytes) \
            or not (_MIN_KEY_BYTES <= len(key) <= _MAX_KEY_BYTES):
        raise _err("invalid_argument",
                   f"clé injectée : bytes de {_MIN_KEY_BYTES} à "
                   f"{_MAX_KEY_BYTES} octets requis")
    return bytes(key)


def _derive(key: bytes, label: bytes) -> bytes:
    return hmac.new(key, b"yourcut.jti-store.v2:" + label,
                    hashlib.sha256).digest()


def _key_id(key: bytes) -> str:
    return "k2-" + hmac.new(key, b"yourcut.jti-store.v2:key-id",
                            hashlib.sha256).hexdigest()[:16]


def _fingerprint(fp_key: bytes, domain: str, value: str) -> str:
    """HMAC à préfixe de domaine : ni dictionnaire sans clé (F3), ni
    confusion inter-usages (un ``sub`` ne vaut pas un ``sid``)."""
    return "hmac-sha256:" + hmac.new(
        fp_key, f"v2:{domain}\n{value}".encode("utf-8"),
        hashlib.sha256).hexdigest()


def _canonical(payload: Mapping) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _snapshot_mac(mac_key: bytes, payload: Mapping) -> str:
    return "hmac-sha256:" + hmac.new(
        mac_key, b"yourcut.jti-store.v2:snapshot\n" + _canonical(payload),
        hashlib.sha256).hexdigest()


# -- validation d'entrées (F1 : isinstance avant tout test d'appartenance) ---


def _check_id(name: str, value: Any, *, min_len: int = 1) -> str:
    if not isinstance(value, str) or len(value) < min_len \
            or not _ID_RE.match(value) \
            or any(unicodedata.category(c).startswith("C") for c in value):
        raise _err("invalid_argument", f"{name} invalide")
    return value


def _check_jti(value: Any) -> str:
    value = _check_id("jti", value, min_len=_MIN_JTI_LEN)
    if len(set(value)) < _MIN_JTI_DISTINCT:
        raise _err("invalid_argument",
                   "jti à entropie insuffisante : jeton CSPRNG "
                   ">= 128 bits requis")
    return value


def _check_scope(value: Any) -> str:
    if not isinstance(value, str) or value not in SCOPES:
        raise _err("invalid_argument", "scope hors allowlist")
    return value


def _check_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not (0 <= value <= _EPOCH_MAX):
        raise _err("invalid_argument",
                   f"{name} doit être un entier epoch borné")
    return value


def _check_fingerprint(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _FP_RE.match(value):
        raise _err("invalid_argument", f"{name} : empreinte attendue")
    return value


def _check_text(name: str, value: Any, *, max_len: int = 512) -> str:
    if not isinstance(value, str) or not (1 <= len(value) <= max_len) \
            or any(unicodedata.category(c).startswith("C") for c in value):
        raise _err("invalid_argument", f"{name} invalide")
    return value


def _require_verified(signature_verified: Any) -> None:
    if signature_verified is not True:
        raise _err("approval_unverified",
                   "signature non vérifiée en amont : jti non brûlé")


def _check_limits(max_records: Any,
                  max_session_revoke_seconds: Any) -> tuple[int, int]:
    if isinstance(max_records, bool) or not isinstance(max_records, int) \
            or max_records < 1:
        raise _err("invalid_argument", "max_records >= 1 requis")
    if isinstance(max_session_revoke_seconds, bool) \
            or not isinstance(max_session_revoke_seconds, int) \
            or not (1 <= max_session_revoke_seconds
                    <= _HARD_MAX_SESSION_REVOKE_SECONDS):
        raise _err("invalid_argument",
                   "plafond de révocation de session hors bornes")
    return max_records, max_session_revoke_seconds


def binding_fingerprint(key: Any, *, scope: Any, plan_id: Any,
                        plan_hash: Any, project_id: Any, tool: Any,
                        approval_level: Any, actor_id: Any) -> str:
    """Empreinte HMAC de la liaison exacte figée au challenge (P0 §2.3).

    Exige la clé injectée (ou passer par ``JtiStoreV2.binding_fingerprint``
    qui la détient déjà). Entrées typées strictement : une valeur non
    hashable/non str est refusée, jamais sérialisée en douce.
    """
    fp_key = _derive(_check_key(key), b"fingerprint")
    body = {
        "scope": _check_scope(scope),
        "plan_id": _check_text("plan_id", plan_id),
        "plan_hash": _check_text("plan_hash", plan_hash),
        "project_id": _check_text("project_id", project_id),
        "tool": None if tool is None else _check_text("tool", tool),
        "approval_level": _check_text("approval_level", approval_level),
        "actor_id": _check_text("actor_id", actor_id),
    }
    return "hmac-sha256:" + hmac.new(
        fp_key, b"v2:binding\n" + _canonical(body),
        hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Receipt:
    """Preuve de consommation/révocation, empreintes seulement."""
    jti_fingerprint: str
    binding_fingerprint: str
    scope: str
    status: str                 # "consumed" | "revoked"
    expires_at: int
    consumed_at: Optional[int]
    revoked_at: Optional[int]
    already: bool = False       # révocation idempotente rejouée


@dataclass
class _Record:
    jti: str                    # empreinte HMAC
    binding: str                # empreinte HMAC
    sub: str                    # empreinte HMAC
    sid: str                    # empreinte HMAC
    scope: str
    status: str
    iat: int
    exp: int
    consumed_at: Optional[int]
    revoked_at: Optional[int]

    def receipt(self, *, already: bool = False) -> Receipt:
        return Receipt(self.jti, self.binding, self.scope, self.status,
                       self.exp, self.consumed_at, self.revoked_at,
                       already)


@dataclass
class _SessionRevocation:
    until: int
    revoked_at: int             # dernier renouvellement (cohérence F4)


class JtiStoreV2:
    """Magasin ``jti`` à usage unique, instantané authentifié.

    ``key`` est injectée (≥ 32 octets, coffre en production) et n'est
    jamais sérialisée ni affichée. ``now`` est toujours fourni par
    l'appelant. Mutations sérialisées par un verrou thread ; la
    durabilité fichier/inter-processus est dans ``durable.py``.
    """

    def __init__(self, key: Any, *,
                 max_records: int = DEFAULT_MAX_RECORDS,
                 max_session_revoke_seconds: int =
                 DEFAULT_MAX_SESSION_REVOKE_SECONDS) -> None:
        key = _check_key(key)
        self._fp_key = _derive(key, b"fingerprint")
        self._mac_key = _derive(key, b"snapshot-mac")
        self._key_id = _key_id(key)
        # La clé maître n'est pas conservée : seules les sous-clés vivent.
        self._max_records, self._max_session_revoke = _check_limits(
            max_records, max_session_revoke_seconds)
        self._lock = threading.Lock()
        self._records: dict[str, _Record] = {}
        self._revoked_sessions: dict[str, _SessionRevocation] = {}
        self._generation = 0

    def __repr__(self) -> str:  # ni clé, ni identifiant, même en debug
        return (f"JtiStoreV2(records={len(self._records)}, "
                f"revoked_sessions={len(self._revoked_sessions)}, "
                f"generation={self._generation})")

    @property
    def key_id(self) -> str:
        return self._key_id

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    def binding_fingerprint(self, **kw: Any) -> str:
        """Liaison HMAC avec la sous-clé du magasin (voir fonction libre).

        Reconstruit la validation de la fonction libre sans re-dériver
        depuis la clé maître (non conservée) : même corps canonique.
        """
        body = {
            "scope": _check_scope(kw.get("scope")),
            "plan_id": _check_text("plan_id", kw.get("plan_id")),
            "plan_hash": _check_text("plan_hash", kw.get("plan_hash")),
            "project_id": _check_text("project_id", kw.get("project_id")),
            "tool": None if kw.get("tool") is None
                    else _check_text("tool", kw.get("tool")),
            "approval_level": _check_text("approval_level",
                                          kw.get("approval_level")),
            "actor_id": _check_text("actor_id", kw.get("actor_id")),
        }
        if set(kw) != set(body):
            raise _err("invalid_argument", "liaison : champs exacts requis")
        return "hmac-sha256:" + hmac.new(
            self._fp_key, b"v2:binding\n" + _canonical(body),
            hashlib.sha256).hexdigest()

    def _fp(self, domain: str, value: str) -> str:
        return _fingerprint(self._fp_key, domain, value)

    def _touch_locked(self) -> None:
        self._generation += 1

    # -- consommation -----------------------------------------------------

    def consume(self, jti: Any, *, scope: Any, binding: Any, sub: Any,
                sid: Any, iat: Any, exp: Any, now: Any,
                signature_verified: Any = False) -> Receipt:
        """Brûle ``jti`` atomiquement ou lève ``JtiError`` typé.

        Après vérification complète de l'assertion en amont, avant
        apply/publish. Aucun refus ne mute l'état, sauf la purge
        d'enregistrements expirés au-delà du skew (génération avancée,
        à persister aussi en cas de refus — voir ``durable.py``).
        """
        _require_verified(signature_verified)
        jti = _check_jti(jti)
        sub = _check_id("sub", sub)
        sid = _check_id("sid", sid)
        binding = _check_fingerprint("binding", binding)
        scope = _check_scope(scope)
        iat = _check_int("iat", iat)
        exp = _check_int("exp", exp)
        now = _check_int("now", now)
        if iat > now + CLOCK_SKEW:
            raise _err("approval_unverified",
                       "assertion pas encore valide")
        if exp <= now:
            raise _err("approval_expired", "assertion expirée")
        if exp - iat > MAX_TTL[scope] or exp <= iat:
            raise _err("approval_unverified",
                       "TTL hors plafond du scope")
        fp_jti, fp_sub, fp_sid = (self._fp("jti", jti),
                                  self._fp("sub", sub),
                                  self._fp("sid", sid))
        with self._lock:
            self._purge_locked(now)
            session = self._revoked_sessions.get(fp_sid)
            if session is not None and session.until > now:
                raise _err("session_revoked",
                           "session révoquée : assertion refusée")
            existing = self._records.get(fp_jti)
            if existing is not None:
                self._refuse_existing(existing, binding=binding,
                                      fp_sub=fp_sub, fp_sid=fp_sid,
                                      scope=scope, iat=iat, exp=exp)
            if len(self._records) >= self._max_records:
                raise _err("jti_store_full",
                           "magasin plein d'enregistrements non "
                           "expirés : refus fail-closed, aucune éviction")
            record = _Record(fp_jti, binding, fp_sub, fp_sid, scope,
                             "consumed", iat, exp, now, None)
            self._records[fp_jti] = record
            self._touch_locked()
            return record.receipt()

    @staticmethod
    def _refuse_existing(existing: _Record, *, binding: str,
                         fp_sub: str, fp_sid: str, scope: str,
                         iat: int, exp: int) -> None:
        """Lève toujours : conflit d'abord (assertion mutée ≠ rejeu),
        puis révoqué, puis rejeu."""
        if existing.binding != binding or existing.sub != fp_sub \
                or existing.sid != fp_sid or existing.scope != scope \
                or existing.iat != iat or existing.exp != exp:
            raise _err("jti_conflict",
                       "jti déjà vu avec une autre liaison/identité/"
                       "expiration : réutilisation refusée")
        if existing.status == "revoked":
            raise _err("jti_revoked", "approbation révoquée")
        raise _err("approval_replay", "jti déjà utilisé : rejeu refusé")

    # -- re-vérification à l'exécution --------------------------------------

    def verify_consumed(self, jti: Any, *, binding: Any,
                        now: Any) -> Receipt:
        """Re-contrôle avant apply/publish : consommée pour cette
        liaison exacte, non révoquée (tombstone inclus, F6), session
        non révoquée, non expirée."""
        jti = _check_jti(jti)
        binding = _check_fingerprint("binding", binding)
        now = _check_int("now", now)
        with self._lock:
            record = self._records.get(self._fp("jti", jti))
            if record is None:
                raise _err("approval_unverified",
                           "jti jamais consommé : rien à exécuter")
            if record.binding != binding:
                raise _err("jti_conflict",
                           "jti consommé pour une autre liaison")
            if record.status == "revoked":
                # F6 : tombstone (consumed_at None) inclus.
                raise _err("jti_revoked", "approbation révoquée")
            if record.consumed_at is None:  # incohérence interne, fermé
                raise _err("approval_unverified",
                           "jti jamais consommé : rien à exécuter")
            session = self._revoked_sessions.get(record.sid)
            if session is not None and session.until > now:
                raise _err("session_revoked",
                           "session révoquée depuis l'approbation")
            if record.exp <= now:
                raise _err("approval_expired",
                           "approbation expirée avant exécution")
            return record.receipt()

    # -- révocation ---------------------------------------------------------

    def revoke(self, jti: Any, *, revoker_sub: Any, now: Any,
               is_admin: Any = False, signature_verified: Any = False,
               scope: Any = None, binding: Any = None, sub: Any = None,
               sid: Any = None, iat: Any = None,
               exp: Any = None) -> Receipt:
        """Révoque, ou pose un tombstone pré-consommation borné.

        Autorité : même ``sub`` ou admin, depuis l'assertion signée
        vérifiée en amont. Liaison absente (``None``) pour un ``jti``
        inconnu = ``approval_unverified`` ; liaison présente mais mal
        typée (liste/dict…) = ``invalid_argument`` (F1).
        """
        _require_verified(signature_verified)
        jti = _check_jti(jti)
        revoker_sub = _check_id("revoker_sub", revoker_sub)
        now = _check_int("now", now)
        if is_admin is not True and is_admin is not False:
            raise _err("invalid_argument", "is_admin booléen requis")
        fp_jti = self._fp("jti", jti)
        fp_revoker = self._fp("sub", revoker_sub)
        with self._lock:
            self._purge_locked(now)
            existing = self._records.get(fp_jti)
            if existing is not None:
                if not is_admin and fp_revoker != existing.sub:
                    raise _err("approval_refused",
                               "révocation par un autre sub refusée")
                if existing.status == "revoked":
                    return existing.receipt(already=True)
                existing.status = "revoked"
                # Clamp monotone : l'instantané produit doit toujours
                # être rechargeable même si l'horloge a reculé (F7).
                floor = existing.consumed_at \
                    if existing.consumed_at is not None \
                    else existing.iat - CLOCK_SKEW
                existing.revoked_at = min(
                    max(now, floor), existing.exp + CLOCK_SKEW)
                self._touch_locked()
                return existing.receipt()
            # Tombstone : liaison complète requise.
            if scope is None or binding is None or sub is None \
                    or sid is None or iat is None or exp is None:
                raise _err("approval_unverified",
                           "jti inconnu : liaison complète requise "
                           "pour un tombstone borné")
            scope = _check_scope(scope)
            sub = _check_id("sub", sub)
            sid = _check_id("sid", sid)
            binding = _check_fingerprint("binding", binding)
            iat = _check_int("iat", iat)
            exp = _check_int("exp", exp)
            if not is_admin and revoker_sub != sub:
                raise _err("approval_refused",
                           "révocation par un autre sub refusée")
            if iat > now + CLOCK_SKEW:  # F5, aligné sur consume
                raise _err("approval_unverified",
                           "assertion pas encore valide")
            if exp <= now:
                raise _err("approval_expired",
                           "assertion déjà expirée : rien à révoquer")
            if exp - iat > MAX_TTL[scope] or exp <= iat:
                raise _err("approval_unverified",
                           "TTL hors plafond du scope")
            if len(self._records) >= self._max_records:
                raise _err("jti_store_full",
                           "magasin plein : tombstone refusé fail-closed")
            record = _Record(fp_jti, binding, self._fp("sub", sub),
                             self._fp("sid", sid), scope, "revoked",
                             iat, exp, None, now)
            self._records[fp_jti] = record
            self._touch_locked()
            return record.receipt()

    def revoke_session(self, sid: Any, *, until: Any, now: Any,
                       signature_verified: Any = False) -> None:
        """Bloque les assertions d'une session, échéance **bornée** (F4).

        ``until <= now + plafond`` (défaut 630 s) : couvre les assertions
        déjà émises ; prolonger par renouvellements bornés. Idempotent,
        l'échéance ne peut que s'étendre.
        """
        _require_verified(signature_verified)
        sid = _check_id("sid", sid)
        until = _check_int("until", until)
        now = _check_int("now", now)
        if until <= now:
            raise _err("invalid_argument",
                       "until doit être dans le futur")
        if until - now > self._max_session_revoke:
            raise _err("invalid_argument",
                       "until au-delà du plafond de révocation de "
                       "session : renouveler par extensions bornées")
        fp_sid = self._fp("sid", sid)
        with self._lock:
            self._purge_locked(now)
            existing = self._revoked_sessions.get(fp_sid)
            if existing is None \
                    and len(self._revoked_sessions) >= self._max_records:
                raise _err("jti_store_full",
                           "liste de révocation pleine : refus "
                           "fail-closed")
            if existing is None or until > existing.until:
                # revoked_at = dernier renouvellement : la fenêtre
                # until-revoked_at reste <= plafond (cohérence F7).
                self._revoked_sessions[fp_sid] = _SessionRevocation(
                    until, now)
                self._touch_locked()

    # -- expiration / purge ---------------------------------------------------

    def purge(self, now: Any) -> int:
        """Retire ce qui ne peut plus être présenté ; retourne le compte."""
        now = _check_int("now", now)
        with self._lock:
            return self._purge_locked(now)

    def _purge_locked(self, now: int) -> int:
        before = len(self._records) + len(self._revoked_sessions)
        self._records = {k: r for k, r in self._records.items()
                         if r.exp + CLOCK_SKEW >= now}
        self._revoked_sessions = {
            k: s for k, s in self._revoked_sessions.items()
            if s.until + CLOCK_SKEW >= now}
        removed = before - len(self._records) - len(self._revoked_sessions)
        if removed:
            self._touch_locked()
        return removed

    # -- instantané authentifié ------------------------------------------------

    def to_dict(self) -> dict:
        """Instantané déterministe + MAC, empreintes HMAC seulement."""
        with self._lock:
            payload = {
                "v": 2,
                "key_id": self._key_id,
                "generation": self._generation,
                "records": [{
                    "jti": r.jti, "binding": r.binding, "sub": r.sub,
                    "sid": r.sid, "scope": r.scope, "status": r.status,
                    "iat": r.iat, "exp": r.exp,
                    "consumed_at": r.consumed_at,
                    "revoked_at": r.revoked_at,
                } for r in sorted(self._records.values(),
                                  key=lambda r: r.jti)],
                "revoked_sessions": [{
                    "sid": sid, "until": s.until,
                    "revoked_at": s.revoked_at,
                } for sid, s in sorted(self._revoked_sessions.items())],
            }
        return {**payload, "mac": _snapshot_mac(self._mac_key, payload)}

    def to_json(self) -> str:
        return _canonical(self.to_dict()).decode("utf-8")

    @classmethod
    def from_json(cls, raw: Any, *, key: Any,
                  max_records: int = DEFAULT_MAX_RECORDS,
                  max_session_revoke_seconds: int =
                  DEFAULT_MAX_SESSION_REVOKE_SECONDS,
                  min_generation: Any = None) -> "JtiStoreV2":
        if not isinstance(raw, str) \
                or len(raw.encode("utf-8")) > _MAX_SNAPSHOT_BYTES:
            raise _err("jti_store_corrupt", "instantané illisible")

        def no_duplicates(pairs: list) -> dict:
            obj: dict = {}
            for k, v in pairs:  # F7 : doublon = refus, pas « dernier gagne »
                if k in obj:
                    raise ValueError("clé dupliquée")
                obj[k] = v
            return obj

        def no_constants(_value: str) -> Any:
            raise ValueError("constante JSON interdite")

        try:
            data = json.loads(raw, object_pairs_hook=no_duplicates,
                              parse_constant=no_constants)
        except ValueError:
            raise _err("jti_store_corrupt",
                       "instantané JSON invalide") from None
        return cls.from_dict(
            data, key=key, max_records=max_records,
            max_session_revoke_seconds=max_session_revoke_seconds,
            min_generation=min_generation)

    @classmethod
    def from_dict(cls, data: Any, *, key: Any,
                  max_records: int = DEFAULT_MAX_RECORDS,
                  max_session_revoke_seconds: int =
                  DEFAULT_MAX_SESSION_REVOKE_SECONDS,
                  min_generation: Any = None) -> "JtiStoreV2":
        """Restaure un instantané authentifié ou refuse tout.

        Ordre : en-tête/clé, schéma + cohérence (types non hashables
        refusés proprement, F1/F7), MAC (F2), génération minimale.
        Aucun état partiel n'est jamais retourné.
        """
        def corrupt(message: str) -> JtiError:
            return _err("jti_store_corrupt", message)

        store = cls(key, max_records=max_records,
                    max_session_revoke_seconds=max_session_revoke_seconds)
        if min_generation is not None:
            min_generation = _check_int("min_generation", min_generation)
        if not isinstance(data, Mapping) or set(data) != _SNAPSHOT_KEYS:
            raise corrupt("en-tête d'instantané invalide")
        if isinstance(data["v"], bool) or data["v"] != 2:
            raise corrupt("version d'instantané invalide")
        if not isinstance(data["key_id"], str) \
                or not _KEY_ID_RE.match(data["key_id"]):
            raise corrupt("key_id invalide")
        if data["key_id"] != store._key_id:
            raise _err("jti_store_key_mismatch",
                       "instantané d'une autre clé : refus, pas de "
                       "magasin vide silencieux")
        generation = data["generation"]
        if isinstance(generation, bool) or not isinstance(generation, int) \
                or not (0 <= generation <= 2**63 - 1):
            raise corrupt("generation invalide")
        if not isinstance(data["mac"], str) \
                or not _MAC_RE.match(data["mac"]):
            raise corrupt("mac invalide")
        records, sessions = data["records"], data["revoked_sessions"]
        if not isinstance(records, list) \
                or not isinstance(sessions, list) \
                or len(records) > store._max_records \
                or len(sessions) > store._max_records:
            raise corrupt("instantané hors capacité ou mal typé")
        for entry in records:
            if not isinstance(entry, Mapping) \
                    or set(entry) != _RECORD_KEYS:
                raise corrupt("enregistrement hors schéma")
            for name in ("jti", "binding", "sub", "sid"):
                if not isinstance(entry[name], str) \
                        or not _FP_RE.match(entry[name]):
                    raise corrupt(f"{name} : empreinte HMAC attendue")
            # F1 : isinstance avant l'appartenance (liste/dict refusés).
            if not isinstance(entry["scope"], str) \
                    or entry["scope"] not in SCOPES \
                    or not isinstance(entry["status"], str) \
                    or entry["status"] not in _STATUSES:
                raise corrupt("scope/statut inconnu")
            for name in ("iat", "exp"):
                if isinstance(entry[name], bool) \
                        or not isinstance(entry[name], int) \
                        or not (0 <= entry[name] <= _EPOCH_MAX):
                    raise corrupt(f"{name} doit être un entier epoch borné")
            for name in ("consumed_at", "revoked_at"):
                value = entry[name]
                if value is not None and (
                        isinstance(value, bool)
                        or not isinstance(value, int)
                        or not (0 <= value <= _EPOCH_MAX)):
                    raise corrupt(f"{name} doit être un entier borné "
                                  "ou null")
            iat, exp = entry["iat"], entry["exp"]
            consumed_at, revoked_at = entry["consumed_at"], \
                entry["revoked_at"]
            if exp <= iat or exp - iat > MAX_TTL[entry["scope"]]:
                raise corrupt("fenêtre iat/exp incohérente")
            if entry["status"] == "consumed" and (
                    consumed_at is None or revoked_at is not None):
                raise corrupt("statut consumed incohérent")
            if entry["status"] == "revoked" and revoked_at is None:
                raise corrupt("statut revoked incohérent")
            # F7 : horodatages dans la fenêtre présentable (+ skew).
            if consumed_at is not None and not (
                    iat - CLOCK_SKEW <= consumed_at < exp):
                raise corrupt("consumed_at hors fenêtre iat/exp")
            if revoked_at is not None and not (
                    iat - CLOCK_SKEW <= revoked_at <= exp + CLOCK_SKEW):
                raise corrupt("revoked_at hors fenêtre iat/exp")
            if consumed_at is not None and revoked_at is not None \
                    and revoked_at < consumed_at:
                raise corrupt("révocation avant consommation")
            if entry["jti"] in store._records:
                raise corrupt("jti en double dans l'instantané")
            store._records[entry["jti"]] = _Record(
                entry["jti"], entry["binding"], entry["sub"],
                entry["sid"], entry["scope"], entry["status"],
                iat, exp, consumed_at, revoked_at)
        for entry in sessions:
            if not isinstance(entry, Mapping) \
                    or set(entry) != _SESSION_KEYS \
                    or not isinstance(entry["sid"], str) \
                    or not _FP_RE.match(entry["sid"]):
                raise corrupt("session révoquée hors schéma")
            for name in ("until", "revoked_at"):
                if isinstance(entry[name], bool) \
                        or not isinstance(entry[name], int) \
                        or not (0 <= entry[name] <= _EPOCH_MAX):
                    raise corrupt(f"{name} doit être un entier epoch borné")
            # F4/F7 : fenêtre de révocation bornée par le plafond.
            if not (0 < entry["until"] - entry["revoked_at"]
                    <= store._max_session_revoke):
                raise corrupt("fenêtre de révocation de session "
                              "incohérente ou non bornée")
            if entry["sid"] in store._revoked_sessions:
                raise corrupt("session révoquée en double")
            store._revoked_sessions[entry["sid"]] = _SessionRevocation(
                entry["until"], entry["revoked_at"])
        payload = {k: data[k] for k in _SNAPSHOT_KEYS - {"mac"}}
        expected = _snapshot_mac(store._mac_key, payload)
        if not hmac.compare_digest(expected, data["mac"]):
            raise _err("jti_store_integrity",
                       "MAC d'instantané invalide : instantané "
                       "altéré ou forgé, refus fail-closed")
        if min_generation is not None and generation < min_generation:
            raise _err("jti_store_rollback",
                       "génération d'instantané inférieure au minimum "
                       "attendu : rollback refusé")
        store._generation = generation
        return store
