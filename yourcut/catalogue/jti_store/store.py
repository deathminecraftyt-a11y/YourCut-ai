"""Magasin ``jti`` d'approbation : usage unique durable, logique pure.

Prototype de la pièce manquante du P0 approbation
(``docs/catalogue/p0-approbation-auth.md`` §2.4 et plan d'intégration
G2, lot « magasin jti durable ») : le ``NonceStore`` mémoire de
``p0_approbation/approval.py`` prouve le rejeu dans un processus ;
ici on modélise le contrat du magasin **durable et partagé** exigé
en production, sans toucher au code produit (ni ``yourcut/mcp``,
ni ``yourcut/export``, ni le journal) :

- **usage unique atomique** : vérifier-et-insérer est une seule
  opération sous verrou (modèle de la contrainte UNIQUE base /
  journal append-only partagée entre processus). Deux présentations
  concurrentes du même ``jti`` : exactement une réussit.
- **brûlé seulement après signature valide** : l'appelant doit avoir
  vérifié la signature Ed25519/JWKS *avant* (contrat P0) ; l'API
  l'exige explicitement (``signature_verified is True``), sinon refus
  sans mutation — une copie corrompue ne brûle pas un ``jti``
  légitime.
- **expiration** : TTL plafonné par scope (600 s write / 300 s
  publish, comme l'oracle P0), assertion expirée refusée sans
  enregistrement, purge seulement après ``exp + skew`` (30 s) pour
  ne jamais rouvrir un rejeu encore présentable.
- **révocation** : par le même ``sub`` signé ou un admin Quantum
  (autorité vérifiée en amont par l'assertion ``decision=revoke``,
  jamais un paramètre déclaratif) ; tombstone possible avant
  consommation ; révocation de session (``sid``) bloquant
  consommation et re-vérification à l'exécution (publish/enhanced).
- **refus rejeu / conflit distincts** : même ``jti`` + même liaison
  = ``approval_replay`` ; même ``jti`` + liaison/identité/expiration
  différente = ``jti_conflict`` (réutilisation ou assertion mutée).
- **sérialisation sans secret** : l'instantané (modèle de la
  persistance : redémarrage = ``from_json(to_json())``) ne contient
  que des empreintes SHA-256 à préfixe de domaine du ``jti``, du
  ``sub``, du ``sid`` et de la liaison, plus scope/statut/horodatages.
  Jamais le jeton, jamais la signature, jamais ``jti``/``sub``/``sid``
  en clair. Chargement strict fail-closed : champ inconnu, doublon
  ou incohérence = instantané entier refusé, aucun état partiel.
- **capacité bornée fail-closed** : plein d'enregistrements non
  expirés = refus des nouveaux, jamais d'éviction d'un ``jti``
  encore présentable (l'éviction rouvrirait le rejeu).

Ce qui n'est **pas** prouvé ici : la durabilité réelle (fsync,
contrainte UNIQUE inter-processus, crash entre consommation et
apply) — c'est le branchement production décrit dans
``docs/catalogue/jti-store-prototype.md``. Ici, la durabilité est
modélisée par la sérialisation/restauration et l'atomicité par le
verrou ; les tests le disent comme tel.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Optional

# Constantes recopiées de l'oracle p0_approbation (zone exclusive :
# duplication assumée, l'oracle reste la référence à ne pas diverger).
SCOPES = frozenset({
    "yourcut.mcp.write_path.approve",
    "yourcut.export.publish.approve",
})
MAX_TTL = {"yourcut.mcp.write_path.approve": 600,
           "yourcut.export.publish.approve": 300}
CLOCK_SKEW = 30
DEFAULT_MAX_RECORDS = 10_000
_MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_FP_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_SNAPSHOT_KEYS = frozenset({"v", "records", "revoked_sessions"})
_RECORD_KEYS = frozenset({
    "jti", "binding", "sub", "sid", "scope", "status",
    "iat", "exp", "consumed_at", "revoked_at",
})
_SESSION_KEYS = frozenset({"sid", "until"})
_STATUSES = frozenset({"consumed", "revoked"})


class JtiError(Exception):
    """Refus typé ; ``code`` est le contrat stable, sans secret dedans."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, message: str) -> JtiError:
    return JtiError(code, message)


def _fingerprint(domain: str, value: str) -> str:
    """Empreinte à préfixe de domaine : pas de confusion inter-usages."""
    return "sha256:" + hashlib.sha256(
        f"yourcut.jti-store.v1:{domain}\n{value}".encode("utf-8")
    ).hexdigest()


def binding_fingerprint(*, scope: str, plan_id: str, plan_hash: str,
                        project_id: str, tool: Optional[str],
                        approval_level: str, actor_id: str) -> str:
    """Empreinte de la liaison exacte figée au challenge (P0 §2.3).

    Le magasin ne stocke que cette empreinte : détecter un conflit
    (même ``jti``, autre plan/hash/projet/outil/niveau/acteur) sans
    conserver le contenu de l'assertion.
    """
    body = json.dumps(
        {"scope": scope, "plan_id": plan_id, "plan_hash": plan_hash,
         "project_id": project_id, "tool": tool,
         "approval_level": approval_level, "actor_id": actor_id},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(
        b"yourcut.jti-store.v1:binding\n" + body).hexdigest()


def _check_id(name: str, value: Any, *, min_len: int = 1) -> str:
    if not isinstance(value, str) or len(value) < min_len \
            or not _ID_RE.match(value) \
            or any(unicodedata.category(c).startswith("C") for c in value):
        raise _err("invalid_argument", f"{name} invalide")
    return value


def _check_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _err("invalid_argument",
                   f"{name} doit être un entier epoch")
    return value


def _check_fingerprint(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _FP_RE.match(value):
        raise _err("invalid_argument", f"{name} : empreinte attendue")
    return value


def _require_verified(signature_verified: Any) -> None:
    # Exactement True : un truthy quelconque ne vaut pas vérification.
    if signature_verified is not True:
        raise _err("approval_unverified",
                   "signature non vérifiée en amont : jti non brûlé")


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
    jti: str                    # empreinte
    binding: str                # empreinte
    sub: str                    # empreinte
    sid: str                    # empreinte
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


class JtiStore:
    """Magasin ``jti`` à usage unique, modèle pur du magasin durable.

    ``now`` est toujours fourni par l'appelant (epoch s) : aucune
    horloge cachée, logique déterministe et testable. Toutes les
    mutations sont sérialisées par un verrou ; en production, ce
    verrou devient la contrainte UNIQUE / le verrou inter-processus
    du journal (cf. ``file_lock`` de la boucle agent), et
    ``to_json``/``from_json`` deviennent l'écriture atomique +
    fsync / la relecture au démarrage.
    """

    def __init__(self, *, max_records: int = DEFAULT_MAX_RECORDS) -> None:
        if isinstance(max_records, bool) \
                or not isinstance(max_records, int) or max_records < 1:
            raise _err("invalid_argument", "max_records >= 1 requis")
        self._max_records = max_records
        self._lock = threading.Lock()
        self._records: dict[str, _Record] = {}        # empreinte jti
        self._revoked_sessions: dict[str, int] = {}   # empreinte sid

    def __repr__(self) -> str:  # aucun identifiant, même en debug
        return (f"JtiStore(records={len(self._records)}, "
                f"revoked_sessions={len(self._revoked_sessions)})")

    # -- consommation -----------------------------------------------------

    def consume(self, jti: Any, *, scope: Any, binding: Any, sub: Any,
                sid: Any, iat: Any, exp: Any, now: Any,
                signature_verified: Any = False) -> Receipt:
        """Brûle ``jti`` atomiquement ou lève ``JtiError`` typé.

        À appeler **après** vérification complète de l'assertion
        (signature, liaison au challenge, step-up — oracle P0) et
        **avant** apply/publish. Aucun refus ne mute l'état, sauf
        la purge d'enregistrements déjà expirés au-delà du skew.
        """
        _require_verified(signature_verified)
        jti = _check_id("jti", jti, min_len=16)
        sub = _check_id("sub", sub)
        sid = _check_id("sid", sid)
        binding = _check_fingerprint("binding", binding)
        if scope not in SCOPES:
            raise _err("invalid_argument", "scope hors allowlist")
        iat = _check_int("iat", iat)
        exp = _check_int("exp", exp)
        now = _check_int("now", now)
        if iat > now + CLOCK_SKEW:
            raise _err("approval_unverified",
                       "assertion pas encore valide")
        if exp <= now:
            # Expirée : refusée à chaque présentation par l'expiration
            # même, inutile de l'enregistrer (anti-pollution/DoS).
            raise _err("approval_expired", "assertion expirée")
        if exp - iat > MAX_TTL[scope] or exp <= iat:
            raise _err("approval_unverified",
                       "TTL hors plafond du scope")
        fp_jti = _fingerprint("jti", jti)
        fp_sub = _fingerprint("sub", sub)
        fp_sid = _fingerprint("sid", sid)
        with self._lock:
            self._purge_locked(now)
            until = self._revoked_sessions.get(fp_sid)
            if until is not None and until > now:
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
                           "expirés : refus fail-closed, aucune "
                           "éviction (elle rouvrirait le rejeu)")
            record = _Record(fp_jti, binding, fp_sub, fp_sid, scope,
                             "consumed", iat, exp, now, None)
            self._records[fp_jti] = record
            return record.receipt()

    @staticmethod
    def _refuse_existing(existing: _Record, *, binding: str,
                         fp_sub: str, fp_sid: str, scope: str,
                         iat: int, exp: int) -> None:
        """Lève toujours : rejeu, conflit ou révoqué, dans cet ordre
        de diagnostic — le conflit prime, car une assertion mutée
        n'est pas un simple rejeu de l'originale."""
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

    def verify_consumed(self, jti: Any, *, binding: Any, now: Any) -> Receipt:
        """Re-contrôle avant apply/publish (P0 §2.2 point 5).

        L'approbation doit avoir été consommée pour cette liaison
        exacte, ne pas avoir été révoquée depuis (y compris par
        révocation de session) et ne pas être expirée.
        """
        jti = _check_id("jti", jti, min_len=16)
        binding = _check_fingerprint("binding", binding)
        now = _check_int("now", now)
        with self._lock:
            record = self._records.get(_fingerprint("jti", jti))
            if record is None or record.consumed_at is None:
                raise _err("approval_unverified",
                           "jti jamais consommé : rien à exécuter")
            if record.binding != binding:
                raise _err("jti_conflict",
                           "jti consommé pour une autre liaison")
            if record.status == "revoked":
                raise _err("jti_revoked", "approbation révoquée")
            until = self._revoked_sessions.get(record.sid)
            if until is not None and until > now:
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
        """Révoque une approbation, ou pose un tombstone pré-consommation.

        Autorité : même ``sub`` que l'approbateur, ou admin Quantum.
        ``revoker_sub``/``is_admin`` doivent venir de l'assertion
        signée ``decision=revoke`` vérifiée en amont — jamais d'un
        paramètre déclaratif (c'est le défaut P0 n°5 corrigé ici).
        Pour un ``jti`` inconnu, la liaison complète est exigée afin
        de créer un tombstone borné par ``exp`` ; sans elle, refus
        plutôt qu'un blocage éternel non borné.
        """
        _require_verified(signature_verified)
        jti = _check_id("jti", jti, min_len=16)
        revoker_sub = _check_id("revoker_sub", revoker_sub)
        now = _check_int("now", now)
        if is_admin is not True and is_admin is not False:
            raise _err("invalid_argument", "is_admin booléen requis")
        fp_jti = _fingerprint("jti", jti)
        fp_revoker = _fingerprint("sub", revoker_sub)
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
                existing.revoked_at = now
                return existing.receipt()
            # Tombstone : liaison complète et expiration future requises.
            if scope not in SCOPES or binding is None or sub is None \
                    or sid is None or iat is None or exp is None:
                raise _err("approval_unverified",
                           "jti inconnu : liaison complète requise "
                           "pour un tombstone borné")
            sub = _check_id("sub", sub)
            sid = _check_id("sid", sid)
            binding = _check_fingerprint("binding", binding)
            iat = _check_int("iat", iat)
            exp = _check_int("exp", exp)
            if not is_admin and revoker_sub != sub:
                raise _err("approval_refused",
                           "révocation par un autre sub refusée")
            if exp <= now:
                raise _err("approval_expired",
                           "assertion déjà expirée : rien à révoquer")
            if exp - iat > MAX_TTL[scope] or exp <= iat:
                raise _err("approval_unverified",
                           "TTL hors plafond du scope")
            if len(self._records) >= self._max_records:
                raise _err("jti_store_full",
                           "magasin plein : tombstone refusé "
                           "fail-closed")
            record = _Record(fp_jti, binding, _fingerprint("sub", sub),
                             _fingerprint("sid", sid), scope, "revoked",
                             iat, exp, None, now)
            self._records[fp_jti] = record
            return record.receipt()

    def revoke_session(self, sid: Any, *, until: Any, now: Any,
                       signature_verified: Any = False) -> None:
        """Bloque toutes les assertions d'une session révoquée (P0 §2.4).

        ``until`` doit couvrir l'expiration maximale des assertions
        émises pour ce ``sid`` ; l'autorité (serveur Quantum) est
        vérifiée en amont, comme pour ``revoke``. Idempotent :
        l'échéance ne peut que s'étendre.
        """
        _require_verified(signature_verified)
        sid = _check_id("sid", sid)
        until = _check_int("until", until)
        now = _check_int("now", now)
        if until <= now:
            raise _err("invalid_argument",
                       "until doit être dans le futur")
        fp_sid = _fingerprint("sid", sid)
        with self._lock:
            self._purge_locked(now)
            if fp_sid not in self._revoked_sessions \
                    and len(self._revoked_sessions) >= self._max_records:
                raise _err("jti_store_full",
                           "liste de révocation pleine : refus "
                           "fail-closed")
            self._revoked_sessions[fp_sid] = max(
                until, self._revoked_sessions.get(fp_sid, until))

    # -- expiration / purge ---------------------------------------------------

    def purge(self, now: Any) -> int:
        """Retire ce qui ne peut plus être présenté ; retourne le compte."""
        now = _check_int("now", now)
        with self._lock:
            return self._purge_locked(now)

    def _purge_locked(self, now: int) -> int:
        # Rétention exp + skew : tant qu'un vérificateur tolérant le
        # skew pourrait encore accepter l'assertion, l'enregistrement
        # doit survivre, sinon la purge rouvrirait le rejeu.
        before = len(self._records) + len(self._revoked_sessions)
        self._records = {k: r for k, r in self._records.items()
                         if r.exp + CLOCK_SKEW >= now}
        self._revoked_sessions = {
            k: u for k, u in self._revoked_sessions.items()
            if u + CLOCK_SKEW >= now}
        return before - len(self._records) - len(self._revoked_sessions)

    # -- sérialisation sans secret ---------------------------------------------

    def to_dict(self) -> dict:
        """Instantané déterministe, empreintes et horodatages seulement."""
        with self._lock:
            records = [{
                "jti": r.jti, "binding": r.binding, "sub": r.sub,
                "sid": r.sid, "scope": r.scope, "status": r.status,
                "iat": r.iat, "exp": r.exp,
                "consumed_at": r.consumed_at,
                "revoked_at": r.revoked_at,
            } for r in sorted(self._records.values(),
                              key=lambda r: r.jti)]
            sessions = [{"sid": sid, "until": until} for sid, until
                        in sorted(self._revoked_sessions.items())]
        return {"v": 1, "records": records,
                "revoked_sessions": sessions}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False)

    @classmethod
    def from_json(cls, raw: Any, *,
                  max_records: int = DEFAULT_MAX_RECORDS) -> "JtiStore":
        if not isinstance(raw, str) \
                or len(raw.encode("utf-8")) > _MAX_SNAPSHOT_BYTES:
            raise _err("jti_store_corrupt", "instantané illisible")
        try:
            data = json.loads(raw)
        except ValueError:
            raise _err("jti_store_corrupt",
                       "instantané JSON invalide") from None
        return cls.from_dict(data, max_records=max_records)

    @classmethod
    def from_dict(cls, data: Any, *,
                  max_records: int = DEFAULT_MAX_RECORDS) -> "JtiStore":
        """Restaure un instantané ou refuse tout, sans état partiel.

        Tout champ inconnu (signature, jeton, secret…) fait échouer
        le chargement : un instantané qui contiendrait un secret est
        par définition hors contrat.
        """
        def corrupt(message: str) -> JtiError:
            return _err("jti_store_corrupt", message)

        store = cls(max_records=max_records)
        if not isinstance(data, Mapping) or set(data) != _SNAPSHOT_KEYS \
                or data.get("v") != 1 or isinstance(data.get("v"), bool):
            raise corrupt("en-tête d'instantané invalide")
        records, sessions = data["records"], data["revoked_sessions"]
        if not isinstance(records, list) \
                or not isinstance(sessions, list) \
                or len(records) > max_records \
                or len(sessions) > max_records:
            raise corrupt("instantané hors capacité ou mal typé")
        for entry in records:
            if not isinstance(entry, Mapping) \
                    or set(entry) != _RECORD_KEYS:
                raise corrupt("enregistrement hors schéma")
            for name in ("jti", "binding", "sub", "sid"):
                if not isinstance(entry[name], str) \
                        or not _FP_RE.match(entry[name]):
                    raise corrupt(f"{name} : empreinte attendue")
            if entry["scope"] not in SCOPES \
                    or entry["status"] not in _STATUSES:
                raise corrupt("scope/statut inconnu")
            for name in ("iat", "exp"):
                if isinstance(entry[name], bool) \
                        or not isinstance(entry[name], int):
                    raise corrupt(f"{name} doit être un entier epoch")
            for name in ("consumed_at", "revoked_at"):
                value = entry[name]
                if value is not None and (isinstance(value, bool)
                                          or not isinstance(value, int)):
                    raise corrupt(f"{name} doit être un entier ou null")
            if entry["exp"] <= entry["iat"] \
                    or entry["exp"] - entry["iat"] \
                    > MAX_TTL[entry["scope"]]:
                raise corrupt("fenêtre iat/exp incohérente")
            if entry["status"] == "consumed" \
                    and (entry["consumed_at"] is None
                         or entry["revoked_at"] is not None):
                raise corrupt("statut consumed incohérent")
            if entry["status"] == "revoked" \
                    and entry["revoked_at"] is None:
                raise corrupt("statut revoked incohérent")
            if entry["consumed_at"] is not None \
                    and entry["consumed_at"] >= entry["exp"]:
                raise corrupt("consommation après expiration")
            if entry["jti"] in store._records:
                raise corrupt("jti en double dans l'instantané")
            store._records[entry["jti"]] = _Record(
                entry["jti"], entry["binding"], entry["sub"],
                entry["sid"], entry["scope"], entry["status"],
                entry["iat"], entry["exp"], entry["consumed_at"],
                entry["revoked_at"])
        for entry in sessions:
            if not isinstance(entry, Mapping) \
                    or set(entry) != _SESSION_KEYS \
                    or not isinstance(entry["sid"], str) \
                    or not _FP_RE.match(entry["sid"]) \
                    or isinstance(entry["until"], bool) \
                    or not isinstance(entry["until"], int):
                raise corrupt("session révoquée hors schéma")
            if entry["sid"] in store._revoked_sessions:
                raise corrupt("session révoquée en double")
            store._revoked_sessions[entry["sid"]] = entry["until"]
        return store
