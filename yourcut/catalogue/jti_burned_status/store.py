"""Statut ``burned`` distinct pour le magasin ``jti`` : logique pure.

Prototype **non câblé** (voir ``docs/catalogue/jti-burned-status.md``).
Il ferme l'écart documenté par ``approval-verifier-v2.md`` : le burn
d'une preuve vérifiée supplantée/rejetée/révoquée retombait sur un
tombstone ``revoke`` du magasin, indistinct d'une révocation, sans
raison, et ``revoke`` après consommation **mutait** l'enregistrement
consommé. Ici, ``burned`` est un statut terminal propre :

- ``burn(...)`` (signature attendue par le vérificateur v2 : liaison
  complète + ``reason``) crée un enregistrement ``burned`` jamais
  consommé ; la preuve n'est **jamais exécutable** ensuite :
  ``verify_consumed`` et une re-présentation en ``consume`` rendent
  tous deux ``jti_revoked`` (pas ``approval_unverified``, pas
  ``approval_replay``).
- Burn **idempotent** : re-brûler la même liaison rend le reçu
  existant (``already=True``), première raison et ``burned_at``
  conservés, **aucune mutation** (génération incluse), même magasin
  plein ou preuve expirée non encore purgée.
- Burn **après consommation refusé sans mutation**
  (``approval_already_consumed``), y compris après révocation
  post-consommation : l'historique consommé ne se réécrit pas en
  ``burned``. C'est la différence avec ``revoke``, qui lui convertit
  un consommé en ``revoked`` (comportement v2 conservé).
- **Migration tombstone** : un instantané ``jti_store_v2`` (v2) se
  migre explicitement (:meth:`BurnedJtiStore.migrate_v2_dict`) ; les
  tombstones ``revoked`` jamais consommés — l'ancien burn par
  ``revoke`` — deviennent ``burned`` (raison ``revoked``, faute de
  mieux : l'ancien format ne distinguait pas), les consommés et
  révoqués après consommation sont inchangés. Aucune réouverture de
  rejeu : empreintes HMAC et ``key_id`` sont ceux de v2, à dessein,
  pour que la migration soit possible sous la même clé injectée.

Parité v2 conservée : usage unique atomique, rien ne brûle sans
``signature_verified is True``, conflit de liaison distinct du rejeu,
TTL par scope (600/300 s), skew 30 s, capacité fail-closed sans
éviction, révocation même ``sub``/admin, sessions révocables bornées,
instantané authentifié par MAC, aucun identifiant en clair.
Duplication assumée en zone exclusive (comme v2 vis-à-vis de
l'oracle) : ce module n'importe aucun autre prototype. Aucune E/S :
la durabilité fichier/inter-processus reste hors prototype.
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

# Constantes recopiées de jti_store_v2 / oracle p0_approbation.
SCOPES = frozenset({
    "yourcut.mcp.write_path.approve",
    "yourcut.export.publish.approve",
})
MAX_TTL = {"yourcut.mcp.write_path.approve": 600,
           "yourcut.export.publish.approve": 300}
CLOCK_SKEW = 30
DEFAULT_MAX_RECORDS = 10_000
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
_MAC_RE = _FP_RE
_KEY_ID_RE = re.compile(r"^k2-[0-9a-f]{16}$")
_SNAPSHOT_KEYS = frozenset({
    "v", "key_id", "generation", "records", "revoked_sessions", "mac"})
_RECORD_KEYS_V2 = frozenset({
    "jti", "binding", "sub", "sid", "scope", "status",
    "iat", "exp", "consumed_at", "revoked_at",
})
_RECORD_KEYS = _RECORD_KEYS_V2 | {"burned_at", "burn_reason"}
_SESSION_KEYS = frozenset({"sid", "until", "revoked_at"})
_STATUSES_V2 = frozenset({"consumed", "revoked"})
STATUSES = frozenset({"consumed", "revoked", "burned"})
# Raisons de burn alignées sur le vérificateur v2 (_BURN_REASONS).
BURN_REASONS = frozenset(
    {"superseded", "rejected", "revoked", "expired_replaced"})


class JtiError(Exception):
    """Refus typé ; ``code`` est le contrat stable, sans secret dedans."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, message: str) -> JtiError:
    return JtiError(code, message)


# -- clé injectée et sous-clés (identiques à v2 : migration possible) -----


def _check_key(key: Any) -> bytes:
    if not isinstance(key, bytes) \
            or not (_MIN_KEY_BYTES <= len(key) <= _MAX_KEY_BYTES):
        raise _err("invalid_argument",
                   f"clé injectée : bytes de {_MIN_KEY_BYTES} à "
                   f"{_MAX_KEY_BYTES} octets requis")
    return bytes(key)


def _derive(key: bytes, label: bytes) -> bytes:
    # Préfixe v2 conservé à dessein : empreintes, MAC et key_id d'un
    # instantané v2 restent vérifiables/comparables après migration.
    # Changer de domaine = changer de clé = bascule à froid, sans
    # migration (comme v1 -> v2).
    return hmac.new(key, b"yourcut.jti-store.v2:" + label,
                    hashlib.sha256).digest()


def _key_id(key: bytes) -> str:
    return "k2-" + hmac.new(key, b"yourcut.jti-store.v2:key-id",
                            hashlib.sha256).hexdigest()[:16]


def _fingerprint(fp_key: bytes, domain: str, value: str) -> str:
    return "hmac-sha256:" + hmac.new(
        fp_key, f"v2:{domain}\n{value}".encode("utf-8"),
        hashlib.sha256).hexdigest()


def _canonical(payload: Mapping) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _snapshot_mac(mac_key: bytes, payload: Mapping) -> str:
    # Le payload canonique porte "v" : un MAC v2 ne vaut pas pour v3.
    return "hmac-sha256:" + hmac.new(
        mac_key, b"yourcut.jti-store.v2:snapshot\n" + _canonical(payload),
        hashlib.sha256).hexdigest()


# -- validation d'entrées (isinstance avant tout test d'appartenance) ------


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


def _check_reason(value: Any) -> str:
    if not isinstance(value, str) or value not in BURN_REASONS:
        raise _err("invalid_argument", "raison de burn inconnue")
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


def _binding_body(kw: Mapping) -> dict:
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
    return body


def binding_fingerprint(key: Any, **kw: Any) -> str:
    """Empreinte HMAC de la liaison, identique à ``jti_store_v2``."""
    fp_key = _derive(_check_key(key), b"fingerprint")
    return "hmac-sha256:" + hmac.new(
        fp_key, b"v2:binding\n" + _canonical(_binding_body(kw)),
        hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Receipt:
    """Preuve de consommation/révocation/burn, empreintes seulement."""
    jti_fingerprint: str
    binding_fingerprint: str
    scope: str
    status: str                 # "consumed" | "revoked" | "burned"
    expires_at: int
    consumed_at: Optional[int]
    revoked_at: Optional[int]
    burned_at: Optional[int] = None
    burn_reason: Optional[str] = None
    already: bool = False       # terminal idempotent rejoué, sans mutation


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
    burned_at: Optional[int] = None
    burn_reason: Optional[str] = None

    def receipt(self, *, already: bool = False) -> Receipt:
        return Receipt(self.jti, self.binding, self.scope, self.status,
                       self.exp, self.consumed_at, self.revoked_at,
                       self.burned_at, self.burn_reason, already)

    def same_assertion(self, *, binding: str, fp_sub: str, fp_sid: str,
                       scope: str, iat: int, exp: int) -> bool:
        return (self.binding == binding and self.sub == fp_sub
                and self.sid == fp_sid and self.scope == scope
                and self.iat == iat and self.exp == exp)


@dataclass
class _SessionRevocation:
    until: int
    revoked_at: int


class BurnedJtiStore:
    """Magasin ``jti`` à usage unique avec statut ``burned`` distinct.

    ``key`` injectée (≥ 32 octets), jamais sérialisée ni affichée.
    ``now`` toujours fourni par l'appelant. Logique pure : aucune
    E/S, mutations sérialisées par un verrou thread.
    """

    def __init__(self, key: Any, *,
                 max_records: int = DEFAULT_MAX_RECORDS,
                 max_session_revoke_seconds: int =
                 DEFAULT_MAX_SESSION_REVOKE_SECONDS) -> None:
        key = _check_key(key)
        self._fp_key = _derive(key, b"fingerprint")
        self._mac_key = _derive(key, b"snapshot-mac")
        self._key_id = _key_id(key)
        self._max_records, self._max_session_revoke = _check_limits(
            max_records, max_session_revoke_seconds)
        self._lock = threading.Lock()
        self._records: dict[str, _Record] = {}
        self._revoked_sessions: dict[str, _SessionRevocation] = {}
        self._generation = 0

    def __repr__(self) -> str:
        return (f"BurnedJtiStore(records={len(self._records)}, "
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
        return "hmac-sha256:" + hmac.new(
            self._fp_key, b"v2:binding\n" + _canonical(_binding_body(kw)),
            hashlib.sha256).hexdigest()

    def _fp(self, domain: str, value: str) -> str:
        return _fingerprint(self._fp_key, domain, value)

    def _touch_locked(self) -> None:
        self._generation += 1

    # -- validation commune d'une assertion présentée ---------------------

    @staticmethod
    def _check_window(scope: str, iat: int, exp: int, now: int) -> None:
        if iat > now + CLOCK_SKEW:
            raise _err("approval_unverified",
                       "assertion pas encore valide")
        if exp <= now:
            raise _err("approval_expired", "assertion expirée")
        if exp - iat > MAX_TTL[scope] or exp <= iat:
            raise _err("approval_unverified",
                       "TTL hors plafond du scope")

    def _assertion(self, jti: Any, scope: Any, binding: Any, sub: Any,
                   sid: Any, iat: Any, exp: Any, now: Any) -> tuple:
        """Valide les formes (aucune mutation) ; rend valeurs + empreintes."""
        jti = _check_jti(jti)
        sub = _check_id("sub", sub)
        sid = _check_id("sid", sid)
        binding = _check_fingerprint("binding", binding)
        scope = _check_scope(scope)
        iat = _check_int("iat", iat)
        exp = _check_int("exp", exp)
        now = _check_int("now", now)
        return (scope, binding, iat, exp, now, self._fp("jti", jti),
                self._fp("sub", sub), self._fp("sid", sid))

    # -- consommation -------------------------------------------------------

    def consume(self, jti: Any, *, scope: Any, binding: Any, sub: Any,
                sid: Any, iat: Any, exp: Any, now: Any,
                signature_verified: Any = False) -> Receipt:
        """Brûle ``jti`` atomiquement ou lève ``JtiError`` typé.

        Un ``jti`` ``burned`` (ou ``revoked``) re-présenté à l'identique
        rend ``jti_revoked`` — jamais exécutable, jamais un simple
        rejeu. Liaison différente = ``jti_conflict`` d'abord.
        """
        _require_verified(signature_verified)
        (scope, binding, iat, exp, now,
         fp_jti, fp_sub, fp_sid) = self._assertion(
            jti, scope, binding, sub, sid, iat, exp, now)
        self._check_window(scope, iat, exp, now)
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
        """Lève toujours : conflit d'abord, puis terminal non
        exécutable (``burned``/``revoked`` -> ``jti_revoked``), puis
        rejeu d'un consommé."""
        if not existing.same_assertion(binding=binding, fp_sub=fp_sub,
                                       fp_sid=fp_sid, scope=scope,
                                       iat=iat, exp=exp):
            raise _err("jti_conflict",
                       "jti déjà vu avec une autre liaison/identité/"
                       "expiration : réutilisation refusée")
        if existing.status in ("burned", "revoked"):
            raise _err("jti_revoked",
                       "approbation brûlée/révoquée : non exécutable")
        raise _err("approval_replay", "jti déjà utilisé : rejeu refusé")

    # -- re-vérification à l'exécution ----------------------------------------

    def verify_consumed(self, jti: Any, *, binding: Any,
                        now: Any) -> Receipt:
        """Re-contrôle avant apply/publish.

        Ordre : inconnu -> ``approval_unverified`` ; autre liaison ->
        ``jti_conflict`` ; ``burned``/``revoked`` (tombstone inclus)
        -> ``jti_revoked`` ; session -> ``session_revoked`` ; expiré
        -> ``approval_expired``. Un burn n'est donc jamais confondu
        avec un ``jti`` jamais consommé.
        """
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
                           "jti vu pour une autre liaison")
            if record.status in ("burned", "revoked"):
                raise _err("jti_revoked",
                           "approbation brûlée/révoquée : "
                           "rien à exécuter")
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

    # -- burn : terminal non exécutable, idempotent ---------------------------

    def burn(self, jti: Any, *, scope: Any, binding: Any, sub: Any,
             sid: Any, iat: Any, exp: Any, now: Any,
             signature_verified: Any = False,
             reason: Any = "superseded") -> Receipt:
        """Brûle une preuve vérifiée qui cesse d'être courante.

        Raisons : ``superseded`` (supplantée), ``rejected`` (rejetée),
        ``revoked`` (révoquée avant consommation),
        ``expired_replaced`` (expirée puis remplacée). Signature du
        contrat vérificateur v2 ; ``signature_verified is True``
        exigé — une présentation non authentifiée ne peut pas griller
        la preuve d'autrui, et ne mute rien.

        - Inconnu, fenêtre valide : crée ``burned`` (jamais consommé).
          Une session révoquée n'empêche pas d'enregistrer le burn :
          c'est un enregistrement défensif, pas une exécution.
          ``expired_replaced`` se brûle après ``exp`` mais dans
          l'horizon ``exp + skew`` ; au-delà, ``approval_expired``
          (la preuve est morte par expiration, rien à enregistrer).
        - Déjà ``burned`` à l'identique : reçu existant,
          ``already=True``, aucune mutation, raison d'origine
          conservée même si ``reason`` diffère ; vaut aussi magasin
          plein et après ``exp`` tant que non purgé.
        - Tombstone ``revoked`` jamais consommé, à l'identique :
          converti en ``burned`` (``burned_at`` = instant terminal
          d'origine), comme la migration d'instantané.
        - Déjà consommé (même révoqué ensuite) :
          ``approval_already_consumed``, **aucune mutation** —
          génération et instantané inchangés.
        - Autre liaison/identité/expiration : ``jti_conflict``,
          aucune mutation.
        """
        _require_verified(signature_verified)
        reason = _check_reason(reason)
        (scope, binding, iat, exp, now,
         fp_jti, fp_sub, fp_sid) = self._assertion(
            jti, scope, binding, sub, sid, iat, exp, now)
        with self._lock:
            # Lookup avant purge/fenêtre : l'idempotence et le refus
            # après consommation ne doivent muter strictement rien,
            # pas même purger un tiers expiré.
            existing = self._records.get(fp_jti)
            if existing is not None:
                if not existing.same_assertion(
                        binding=binding, fp_sub=fp_sub, fp_sid=fp_sid,
                        scope=scope, iat=iat, exp=exp):
                    raise _err("jti_conflict",
                               "jti déjà vu avec une autre liaison/"
                               "identité/expiration : burn refusé")
                if existing.consumed_at is not None:
                    raise _err("approval_already_consumed",
                               "preuve déjà consommée : burn refusé, "
                               "enregistrement inchangé")
                if existing.status == "burned":
                    return existing.receipt(already=True)
                # Tombstone revoked jamais consommé : conversion,
                # instant terminal d'origine conservé.
                existing.status = "burned"
                existing.burned_at = existing.revoked_at
                existing.burn_reason = reason
                existing.revoked_at = None
                self._touch_locked()
                return existing.receipt()
            # Fenêtre de burn, plus large que consume d'un skew après
            # exp (expired_replaced) : burned_at reste dans
            # [iat-skew, exp+skew], cohérent à la recharge, sans clamp.
            if iat > now + CLOCK_SKEW:
                raise _err("approval_unverified",
                           "assertion pas encore valide")
            if exp - iat > MAX_TTL[scope] or exp <= iat:
                raise _err("approval_unverified",
                           "TTL hors plafond du scope")
            if now > exp + CLOCK_SKEW:
                raise _err("approval_expired",
                           "assertion expirée au-delà du skew : "
                           "rien à brûler")
            self._purge_locked(now)
            if len(self._records) >= self._max_records:
                raise _err("jti_store_full",
                           "magasin plein : burn refusé fail-closed, "
                           "aucune éviction")
            record = _Record(fp_jti, binding, fp_sub, fp_sid, scope,
                             "burned", iat, exp, None, None,
                             burned_at=now, burn_reason=reason)
            self._records[fp_jti] = record
            self._touch_locked()
            return record.receipt()

    # -- révocation (parité v2, burn préservé) --------------------------------

    def revoke(self, jti: Any, *, revoker_sub: Any, now: Any,
               is_admin: Any = False, signature_verified: Any = False,
               scope: Any = None, binding: Any = None, sub: Any = None,
               sid: Any = None, iat: Any = None,
               exp: Any = None) -> Receipt:
        """Révoque, ou pose un tombstone pré-consommation borné.

        Autorité : même ``sub`` ou admin. Un ``burned`` reste
        ``burned`` (reçu ``already=True``, raison préservée) : la
        révocation ne réécrit pas un burn, pas plus que le burn ne
        réécrit une consommation.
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
                if existing.status in ("revoked", "burned"):
                    return existing.receipt(already=True)
                existing.status = "revoked"
                floor = existing.consumed_at \
                    if existing.consumed_at is not None \
                    else existing.iat - CLOCK_SKEW
                existing.revoked_at = min(
                    max(now, floor), existing.exp + CLOCK_SKEW)
                self._touch_locked()
                return existing.receipt()
            if scope is None or binding is None or sub is None \
                    or sid is None or iat is None or exp is None:
                raise _err("approval_unverified",
                           "jti inconnu : liaison complète requise "
                           "pour un tombstone borné")
            (scope, binding, iat, exp, now,
             _fp_jti, fp_sub, fp_sid) = self._assertion(
                jti, scope, binding, sub, sid, iat, exp, now)
            if not is_admin and revoker_sub != sub:
                raise _err("approval_refused",
                           "révocation par un autre sub refusée")
            self._check_window(scope, iat, exp, now)
            if len(self._records) >= self._max_records:
                raise _err("jti_store_full",
                           "magasin plein : tombstone refusé fail-closed")
            record = _Record(fp_jti, binding, fp_sub, fp_sid, scope,
                             "revoked", iat, exp, None, now)
            self._records[fp_jti] = record
            self._touch_locked()
            return record.receipt()

    def revoke_session(self, sid: Any, *, until: Any, now: Any,
                       signature_verified: Any = False) -> None:
        """Bloque les assertions d'une session, échéance bornée (v2)."""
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
                self._revoked_sessions[fp_sid] = _SessionRevocation(
                    until, now)
                self._touch_locked()

    # -- expiration / purge ---------------------------------------------------

    def purge(self, now: Any) -> int:
        """Retire ce qui ne peut plus être présenté ; retourne le compte.

        Un ``burned`` vit jusqu'à ``exp + skew`` comme les autres :
        avant cet horizon, re-présentation = ``jti_revoked`` ; après
        purge, l'assertion est de toute façon expirée.
        """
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

    # -- instantané authentifié v3 + migration tombstone v2 -------------------

    def to_dict(self) -> dict:
        """Instantané v3 déterministe + MAC, empreintes HMAC seulement."""
        with self._lock:
            payload = {
                "v": 3,
                "key_id": self._key_id,
                "generation": self._generation,
                "records": [{
                    "jti": r.jti, "binding": r.binding, "sub": r.sub,
                    "sid": r.sid, "scope": r.scope, "status": r.status,
                    "iat": r.iat, "exp": r.exp,
                    "consumed_at": r.consumed_at,
                    "revoked_at": r.revoked_at,
                    "burned_at": r.burned_at,
                    "burn_reason": r.burn_reason,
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
    def from_json(cls, raw: Any, *, key: Any, **kw: Any) -> "BurnedJtiStore":
        return cls.from_dict(cls._parse_json(raw), key=key, **kw)

    @classmethod
    def migrate_v2_json(cls, raw: Any, *, key: Any,
                        **kw: Any) -> "BurnedJtiStore":
        return cls.migrate_v2_dict(cls._parse_json(raw), key=key, **kw)

    @staticmethod
    def _parse_json(raw: Any) -> Any:
        if not isinstance(raw, str) \
                or len(raw.encode("utf-8")) > _MAX_SNAPSHOT_BYTES:
            raise _err("jti_store_corrupt", "instantané illisible")

        def no_duplicates(pairs: list) -> dict:
            obj: dict = {}
            for k, v in pairs:
                if k in obj:
                    raise ValueError("clé dupliquée")
                obj[k] = v
            return obj

        def no_constants(_value: str) -> Any:
            raise ValueError("constante JSON interdite")

        try:
            return json.loads(raw, object_pairs_hook=no_duplicates,
                              parse_constant=no_constants)
        except ValueError:
            raise _err("jti_store_corrupt",
                       "instantané JSON invalide") from None

    @classmethod
    def from_dict(cls, data: Any, *, key: Any,
                  max_records: int = DEFAULT_MAX_RECORDS,
                  max_session_revoke_seconds: int =
                  DEFAULT_MAX_SESSION_REVOKE_SECONDS,
                  min_generation: Any = None) -> "BurnedJtiStore":
        """Restaure un instantané v3 authentifié ou refuse tout.

        Un instantané v2 ici = ``jti_store_corrupt`` : la migration
        est explicite (:meth:`migrate_v2_dict`), jamais silencieuse.
        """
        return cls._load(data, key=key, version=3,
                         max_records=max_records,
                         max_session_revoke_seconds=
                         max_session_revoke_seconds,
                         min_generation=min_generation)

    @classmethod
    def migrate_v2_dict(cls, data: Any, *, key: Any,
                        max_records: int = DEFAULT_MAX_RECORDS,
                        max_session_revoke_seconds: int =
                        DEFAULT_MAX_SESSION_REVOKE_SECONDS,
                        min_generation: Any = None) -> "BurnedJtiStore":
        """Migre un instantané ``jti_store_v2`` authentifié vers v3.

        Tombstones ``revoked`` jamais consommés (ancien burn par
        ``revoke`` et révocations pré-consommation, indistincts dans
        v2) -> ``burned``, ``burned_at`` = ``revoked_at`` d'origine,
        ``burn_reason="revoked"``. Consommés, révoqués après
        consommation et sessions : inchangés. Empreintes inchangées
        (même clé) : ``verify_consumed``/re-consommation des migrés
        rendent ``jti_revoked``, aucun rejeu rouvert. Génération
        +1 si au moins une conversion, sinon préservée ;
        ``min_generation`` refuse un rollback authentique comme en
        v2. L'entrée n'est pas mutée ; aucun état partiel retourné.
        """
        return cls._load(data, key=key, version=2,
                         max_records=max_records,
                         max_session_revoke_seconds=
                         max_session_revoke_seconds,
                         min_generation=min_generation)

    @classmethod
    def _load(cls, data: Any, *, key: Any, version: int,
              max_records: int, max_session_revoke_seconds: int,
              min_generation: Any) -> "BurnedJtiStore":
        def corrupt(message: str) -> JtiError:
            return _err("jti_store_corrupt", message)

        store = cls(key, max_records=max_records,
                    max_session_revoke_seconds=max_session_revoke_seconds)
        if min_generation is not None:
            min_generation = _check_int("min_generation", min_generation)
        if not isinstance(data, Mapping) or set(data) != _SNAPSHOT_KEYS:
            raise corrupt("en-tête d'instantané invalide")
        if isinstance(data["v"], bool) or data["v"] != version:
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
        record_keys = _RECORD_KEYS if version == 3 else _RECORD_KEYS_V2
        statuses = STATUSES if version == 3 else _STATUSES_V2
        converted = 0
        for entry in records:
            if not isinstance(entry, Mapping) \
                    or set(entry) != record_keys:
                raise corrupt("enregistrement hors schéma")
            for name in ("jti", "binding", "sub", "sid"):
                if not isinstance(entry[name], str) \
                        or not _FP_RE.match(entry[name]):
                    raise corrupt(f"{name} : empreinte HMAC attendue")
            if not isinstance(entry["scope"], str) \
                    or entry["scope"] not in SCOPES \
                    or not isinstance(entry["status"], str) \
                    or entry["status"] not in statuses:
                raise corrupt("scope/statut inconnu")
            for name in ("iat", "exp"):
                if isinstance(entry[name], bool) \
                        or not isinstance(entry[name], int) \
                        or not (0 <= entry[name] <= _EPOCH_MAX):
                    raise corrupt(f"{name} doit être un entier epoch borné")
            stamp_names = ("consumed_at", "revoked_at") + (
                ("burned_at",) if version == 3 else ())
            for name in stamp_names:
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
            burned_at = entry["burned_at"] if version == 3 else None
            burn_reason = entry["burn_reason"] if version == 3 else None
            if exp <= iat or exp - iat > MAX_TTL[entry["scope"]]:
                raise corrupt("fenêtre iat/exp incohérente")
            status = entry["status"]
            if status == "consumed" and (
                    consumed_at is None or revoked_at is not None
                    or burned_at is not None or burn_reason is not None):
                raise corrupt("statut consumed incohérent")
            if status == "revoked" and (
                    revoked_at is None or burned_at is not None
                    or burn_reason is not None):
                raise corrupt("statut revoked incohérent")
            if status == "burned" and (
                    burned_at is None or consumed_at is not None
                    or revoked_at is not None
                    or not isinstance(burn_reason, str)
                    or burn_reason not in BURN_REASONS):
                # Un burned a été consommé = historique falsifié :
                # refus, jamais réparation silencieuse.
                raise corrupt("statut burned incohérent")
            if consumed_at is not None and not (
                    iat - CLOCK_SKEW <= consumed_at < exp):
                raise corrupt("consumed_at hors fenêtre iat/exp")
            for stamp in (revoked_at, burned_at):
                if stamp is not None and not (
                        iat - CLOCK_SKEW <= stamp <= exp + CLOCK_SKEW):
                    raise corrupt("horodatage terminal hors fenêtre")
            if consumed_at is not None and revoked_at is not None \
                    and revoked_at < consumed_at:
                raise corrupt("révocation avant consommation")
            if entry["jti"] in store._records:
                raise corrupt("jti en double dans l'instantané")
            if version == 2 and status == "revoked" \
                    and consumed_at is None:
                # Migration tombstone : voir migrate_v2_dict.
                status, burned_at, burn_reason = \
                    "burned", revoked_at, "revoked"
                revoked_at = None
                converted += 1
            store._records[entry["jti"]] = _Record(
                entry["jti"], entry["binding"], entry["sub"],
                entry["sid"], entry["scope"], status,
                iat, exp, consumed_at, revoked_at,
                burned_at, burn_reason)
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
        store._generation = generation + (1 if converted else 0)
        return store
