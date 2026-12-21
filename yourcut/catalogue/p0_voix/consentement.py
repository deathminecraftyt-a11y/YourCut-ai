"""P0 — Consentement vocal authentifié, lié au compte Quantum.

Audit Notion : le consentement de clonage vocal n'était pas
authentifié. ``engines/voice/consent.py`` (zone d'un autre agent,
non touchée ici) a depuis ajouté une signature v2 Ed25519/HMAC, mais
il reste trois trous que ce module comble en logique pure :

1. **Identité compte Quantum** : v2 lie ``subject_id``/``signed_name``
   déclaratifs, pas le compte Quantum qui utilisera le clonage. Un
   consentement signé pouvait donc être rejoué par un autre compte.
   Ici, le document porte ``quantum_account_id`` *dans les octets
   signés*, la clé de vérification est enregistrée par l'hôte pour ce
   compte précis (registre de confiance), et ``autoriser`` exige que
   le compte demandeur soit le compte signataire.
2. **Empreinte audio canonique** : v2 déclare un SHA-256 hex sans
   définir comment il est calculé. ``empreinte_audio`` définit le
   calcul (domaine séparé, longueur totale, streaming indépendant du
   découpage en chunks) pour que l'hôte recalcule et compare.
3. **Révocation authentifiée** : v2 laisse la révocation à des listes
   hôte non signées. Ici une révocation est elle-même signée par une
   clé du compte et vérifiée avant d'entrer au registre.

Schéma ``yourcut.voice-consent/3``. Aucun nom personnel dans le
document (pas de ``signed_name``) : identité = compte Quantum +
``subject_id`` pseudonyme. Fail-closed partout : non signé, clé
inconnue/révoquée, compte différent, portée dépassée, expiré,
révoqué ou empreinte différente = refus typé, jamais d'autorisation.

Limites honnêtes : ce module ne prouve pas la possession du compte
Quantum — il vérifie la liaison document ↔ clé ↔ compte telle que
l'hôte l'a enregistrée après authentification Quantum (MCP/OAuth,
dernière étape). L'enregistrement initial des clés et la diffusion
des révocations relèvent de l'hôte. Signature Ed25519 pure-Python :
côté signataire uniquement (pas durcie side-channel) ; la
vérification ne touche que des données publiques. À l'intégration,
extraire le crypto Ed25519 partagé avec ``engines/voice`` au lieu de
le dupliquer (duplication assumée ici : zone exclusive autonome).
"""
from __future__ import annotations

import base64
import hashlib
import hmac as _hmac
import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

__all__ = [
    "SCHEMA", "SCHEMA_REVOCATION", "ALGORITHMES", "FINALITES",
    "ConsentementError", "CleCompte", "RegistreConfiance",
    "ConsentementVerifie", "empreinte_audio", "empreinte_audio_octets",
    "cle_publique_ed25519", "creer_document", "signer_document",
    "analyser_document", "autoriser", "creer_revocation",
    "signer_revocation", "appliquer_revocation",
]

SCHEMA = "yourcut.voice-consent/3"
SCHEMA_REVOCATION = "yourcut.voice-consent-revocation/1"
VERSION_DECLARATION = 1
ALGORITHMES = ("ed25519", "hmac-sha256")
FINALITES = frozenset({"narration", "dialogue", "podcast",
                       "accessibility"})
VALIDITE_MAX = timedelta(days=366)       # renouvellement = re-signer
DERIVE_HORLOGE = timedelta(minutes=5)
AUDIO_MAX_OCTETS = 512 * 1024 * 1024
_DOMAINE = b"yourcut.voice-consent/3\n"
_DOMAINE_REVOCATION = b"yourcut.voice-consent-revocation/1\n"
_DOMAINE_AUDIO = b"yourcut.voice-reference/1\n"

_COMPTE_RE = re.compile(r"^qacct_[A-Za-z0-9][A-Za-z0-9_-]{15,63}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_LANGUE_RE = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")
_EMPREINTE_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_CHAMPS = {
    "schema", "consent_id", "quantum_account_id", "subject_id",
    "sujet_est_titulaire", "voice_profile_id",
    "reference_audio_fingerprint", "purposes", "languages",
    "commercial_use", "project_ids", "max_duration_seconds",
    "granted_at", "expires_at", "remplace_consent_id",
    "statement_version", "attestations",
}
_CHAMPS_SIGNATURE = {"algorithm", "key_id", "signed_at", "signature"}
_CHAMPS_REVOCATION = {
    "schema", "revocation_id", "quantum_account_id", "consent_id",
    "reason", "revoked_at",
}
_RAISONS_REVOCATION = frozenset({
    "user_revoked", "consent_withdrawn", "key_compromised",
    "account_closed", "security",
})
_ATTESTATIONS = {
    "is_voice_owner_or_authorized",
    "understands_synthetic_cloning",
    "acknowledges_ai_disclosure",
}
# Aucun secret ne transite par un consentement (même règle que
# quantum_connection) : un payload étranger qui en contient est rejeté.
_CHAMPS_SECRET = frozenset({
    "password", "passwd", "secret", "token", "accesstoken",
    "refreshtoken", "idtoken", "apikey", "authorization",
    "privatekey", "credential", "credentials", "cookie", "otp",
})


class ConsentementError(ValueError):
    """Refus bloquant ; ``code`` stable pour le mapping UI/MCP."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _refus(code: str, message: str):
    raise ConsentementError(code, message)


# --- Empreinte audio de référence -------------------------------------
def empreinte_audio(chunks: Iterable[bytes], *,
                    max_octets: int = AUDIO_MAX_OCTETS) -> str:
    """Empreinte canonique ``sha256:<hex>`` de l'enregistrement.

    ``sha256(domaine ‖ longueur_totale_be64 ‖ sha256(octets_bruts))`` :
    streaming, indépendante du découpage en chunks, séparée de tout
    autre usage de SHA-256. Lie les octets exacts du fichier : un
    ré-encodage change l'empreinte et exige un consentement amendé
    signé (une empreinte perceptuelle ne prouve rien, hors périmètre).
    """
    if isinstance(chunks, (bytes, bytearray, str)):
        _refus("audio_fingerprint_invalid",
               "empreinte_audio attend un itérable de chunks bytes "
               "(voir empreinte_audio_octets pour un bytes unique)")
    inner = hashlib.sha256()
    total = 0
    for chunk in chunks:
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            _refus("audio_fingerprint_invalid",
                   "chunk audio non-bytes refusé")
        total += len(chunk)
        if total > max_octets:
            _refus("audio_too_large",
                   "enregistrement de référence trop volumineux")
        inner.update(bytes(chunk))
    if total == 0:
        _refus("audio_fingerprint_invalid",
               "enregistrement de référence vide")
    outer = hashlib.sha256()
    outer.update(_DOMAINE_AUDIO)
    outer.update(total.to_bytes(8, "big"))
    outer.update(inner.digest())
    return "sha256:" + outer.hexdigest()


def empreinte_audio_octets(data: bytes, **kwargs) -> str:
    if not isinstance(data, (bytes, bytearray)):
        _refus("audio_fingerprint_invalid", "octets audio attendus")
    return empreinte_audio([bytes(data)], **kwargs)


# --- Ed25519 (RFC 8032), stdlib pure ----------------------------------
# Vérification sur données publiques ; signature côté signataire.
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, -1, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)
_BY = (4 * pow(5, -1, _Q)) % _Q


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, -1, _Q) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if (x * x - xx) % _Q != 0:
        raise ValueError("point hors courbe")
    if x & 1:
        x = _Q - x
    return x


def _ext(point):
    x, y = point
    return x, y, x * y % _Q, 1


_B = _ext((_xrecover(_BY), _BY))
_IDENTITE = (0, 1, 0, 1)


def _add(p, q_):
    x1, y1, t1, z1 = p
    x2, y2, t2, z2 = q_
    a = (y1 - x1) * (y2 - x2) % _Q
    b = (y1 + x1) * (y2 + x2) % _Q
    c = 2 * _D * t1 * t2 % _Q
    d = 2 * z1 * z2 % _Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _Q, g * h % _Q, e * h % _Q, f * g % _Q


def _mult(p, e):
    result = _IDENTITE
    while e > 0:
        if e & 1:
            result = _add(result, p)
        p = _add(p, p)
        e >>= 1
    return result


def _egal(p, q_):
    return (p[0] * q_[3] - q_[0] * p[3]) % _Q == 0 and \
        (p[1] * q_[3] - q_[1] * p[3]) % _Q == 0


def _encode(p):
    inv_z = pow(p[3], -1, _Q)
    x, y = p[0] * inv_z % _Q, p[1] * inv_z % _Q
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _decode(data):
    if len(data) != 32:
        raise ValueError("point encodé : 32 octets attendus")
    value = int.from_bytes(data, "little")
    y, sign = value & (2**255 - 1), value >> 255
    if y >= _Q:
        raise ValueError("encodage de point non canonique")
    x = _xrecover(y)
    if x & 1 != sign:
        x = _Q - x
    if x == 0 and sign:
        raise ValueError("bit de signe invalide pour x=0")
    return _ext((x, y))


def _petit_ordre(p):
    return _egal(_mult(p, 8), _IDENTITE)


def _paire_ed25519(seed: bytes):
    if len(seed) != 32:
        raise ValueError("graine Ed25519 : 32 octets attendus")
    digest = hashlib.sha512(seed).digest()
    a = int.from_bytes(digest[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _encode(_mult(_B, a)), a, digest


def cle_publique_ed25519(seed: bytes) -> bytes:
    """Clé publique d'une graine privée (côté signataire)."""
    return _paire_ed25519(bytes(seed))[0]


def _signer_ed25519(seed: bytes, message: bytes) -> bytes:
    public, a, digest = _paire_ed25519(seed)
    r = int.from_bytes(
        hashlib.sha512(digest[32:] + message).digest(), "little") % _L
    encoded_r = _encode(_mult(_B, r))
    k = int.from_bytes(hashlib.sha512(
        encoded_r + public + message).digest(), "little") % _L
    s = (r + k * a) % _L
    return encoded_r + s.to_bytes(32, "little")


def _verifier_ed25519(public: bytes, message: bytes,
                      signature: bytes) -> bool:
    if len(public) != 32 or len(signature) != 64:
        return False
    try:
        point_a = _decode(public)
        point_r = _decode(signature[:32])
    except ValueError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L or _petit_ordre(point_a) or _petit_ordre(point_r):
        return False
    k = int.from_bytes(hashlib.sha512(
        signature[:32] + public + message).digest(), "little") % _L
    return _egal(_mult(_B, s), _add(point_r, _mult(point_a, k)))


# --- Registre de confiance (hôte) -------------------------------------
@dataclass(frozen=True)
class CleCompte:
    """Clé de vérification enregistrée par l'hôte pour UN compte
    Quantum, après authentification Quantum du titulaire. ``cle`` =
    clé publique Ed25519 (32 octets) ou clé HMAC du coffre hôte
    (>= 32 octets ; HMAC ne prouve que le passage par le service
    tenant le coffre, pas la signature personnelle — préférer
    Ed25519). Jamais de graine privée ici."""
    quantum_account_id: str
    key_id: str
    algorithm: str
    cle: bytes
    valide_de: Optional[datetime] = None
    valide_jusqua: Optional[datetime] = None

    def __post_init__(self):
        _valider_compte(self.quantum_account_id)
        _valider_id(self.key_id, "key_id")
        if self.algorithm not in ALGORITHMES:
            raise ValueError("algorithm doit être %s" % (ALGORITHMES,))
        if not isinstance(self.cle, (bytes, bytearray)):
            raise ValueError("cle doit être bytes")
        object.__setattr__(self, "cle", bytes(self.cle))
        if self.algorithm == "ed25519" and len(self.cle) != 32:
            raise ValueError("clé publique Ed25519 : 32 octets")
        if self.algorithm == "hmac-sha256" and len(self.cle) < 32:
            raise ValueError("clé HMAC du coffre : >= 32 octets")
        for borne in (self.valide_de, self.valide_jusqua):
            if borne is not None and borne.tzinfo is None:
                raise ValueError("bornes de clé : timezone requise")


@dataclass(frozen=True)
class RegistreConfiance:
    """État hôte immuable : clés par compte + révocations. Vide par
    défaut = tout est refusé (fail-closed). Chaque mutation rend un
    nouveau registre ; l'hôte persiste et diffuse les révocations."""
    cles: tuple = ()
    consentements_revoques: frozenset = frozenset()
    cles_revoquees: frozenset = frozenset()
    comptes_revoques: frozenset = frozenset()

    def __post_init__(self):
        object.__setattr__(self, "cles", tuple(self.cles))
        for champ in ("consentements_revoques", "cles_revoquees",
                      "comptes_revoques"):
            object.__setattr__(self, champ,
                               frozenset(getattr(self, champ)))
        ids = [c.key_id for c in self.cles]
        if len(set(ids)) != len(ids):
            raise ValueError("key_id dupliqué dans le registre")

    def cle_pour(self, key_id: str) -> Optional[CleCompte]:
        for cle in self.cles:
            if cle.key_id == key_id:
                return cle
        return None

    def avec_cle(self, cle: CleCompte) -> "RegistreConfiance":
        return replace(self, cles=self.cles + (cle,))

    def revoquer_cle(self, key_id: str) -> "RegistreConfiance":
        return replace(self, cles_revoquees=self.cles_revoquees | {key_id})

    def revoquer_compte(self, compte: str) -> "RegistreConfiance":
        _valider_compte(compte)
        return replace(self,
                       comptes_revoques=self.comptes_revoques | {compte})


@dataclass(frozen=True)
class ConsentementVerifie:
    consent_id: str
    quantum_account_id: str
    subject_id: str
    voice_profile_id: str
    reference_audio_fingerprint: str
    purposes: frozenset
    languages: frozenset
    commercial_use: bool
    project_ids: tuple          # vide = tous les projets du compte
    max_duration_seconds: Optional[int]
    granted_at: datetime
    expires_at: datetime
    key_id: str
    algorithm: str
    signed_at: datetime
    document_sha256: str

    def provenance(self) -> dict:
        """Provenance journalisable, sans donnée personnelle."""
        return {
            "consent_id": self.consent_id,
            "quantum_account_id": self.quantum_account_id,
            "key_id": self.key_id,
            "algorithm": self.algorithm,
            "signed_at": self.signed_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "document_sha256": self.document_sha256,
            "reference_audio_fingerprint":
                self.reference_audio_fingerprint,
        }


# --- Validation de base ------------------------------------------------
def _valider_compte(valeur) -> str:
    if not isinstance(valeur, str) or not _COMPTE_RE.match(valeur):
        _refus("consent_account_invalid",
               "quantum_account_id invalide (format qacct_… attendu)")
    return valeur


def _valider_id(valeur, champ: str) -> str:
    if not isinstance(valeur, str) or not _ID_RE.match(valeur):
        _refus("consent_incomplete", "%s invalide" % champ)
    return valeur


def _temps(valeur, champ: str) -> datetime:
    if isinstance(valeur, datetime):
        if valeur.tzinfo is None:
            _refus("consent_incomplete",
                   "%s doit porter une timezone" % champ)
        return valeur.astimezone(timezone.utc)
    if not isinstance(valeur, str):
        _refus("consent_incomplete",
               "%s doit être une chaîne ISO-8601" % champ)
    try:
        parsed = datetime.fromisoformat(valeur.replace("Z", "+00:00"))
    except ValueError:
        _refus("consent_incomplete", "%s n'est pas ISO-8601" % champ)
    if parsed.tzinfo is None:
        _refus("consent_incomplete",
               "%s doit porter une timezone" % champ)
    return parsed.astimezone(timezone.utc)


def _canonique(document: dict) -> bytes:
    return json.dumps(document, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _b64_decode(valeur) -> bytes:
    if not isinstance(valeur, str) or not valeur:
        _refus("consent_signature_invalid", "signature absente")
    try:
        raw = base64.b64decode(valeur.encode("ascii"), altchars=b"-_",
                               validate=True)
    except (ValueError, UnicodeEncodeError):
        _refus("consent_signature_invalid",
               "signature non base64url")
    if _b64(raw) != valeur:
        _refus("consent_signature_invalid",
               "signature non canonique")
    return raw


def _sans_secret(payload, profondeur: int = 0) -> None:
    if profondeur > 16:
        _refus("consent_malformed", "payload trop imbriqué")
    if isinstance(payload, dict):
        for cle, valeur in payload.items():
            if isinstance(cle, str) and re.sub(
                    r"[-_ ]", "", cle.lower()) in _CHAMPS_SECRET:
                _refus("secret_field_forbidden",
                       "champ secret interdit dans un consentement")
            _sans_secret(valeur, profondeur + 1)
    elif isinstance(payload, (list, tuple)):
        for valeur in payload:
            _sans_secret(valeur, profondeur + 1)


def _charger(document, schema_attendu: str) -> dict:
    if document is None:
        _refus("consent_missing",
               "clonage vocal : consentement signé requis")
    if isinstance(document, (str, bytes)):
        def _sans_doublon(paires):
            obj = {}
            for cle, valeur in paires:
                if cle in obj:
                    _refus("consent_malformed",
                           "clé dupliquée dans le JSON")
                obj[cle] = valeur
            return obj
        try:
            document = json.loads(document,
                                  object_pairs_hook=_sans_doublon)
        except ConsentementError:
            raise
        except (ValueError, UnicodeDecodeError):
            _refus("consent_malformed", "consentement non JSON")
    if not isinstance(document, dict):
        _refus("consent_malformed", "consentement : objet JSON attendu")
    _sans_secret(document)
    if document.get("schema") != schema_attendu:
        _refus("consent_unauthenticated",
               "schéma %s requis ; tout document non signé ou d'un "
               "ancien schéma est refusé, sans exception"
               % schema_attendu)
    return document


def _champs_stricts(document: dict, attendus: set) -> None:
    cles = set(document)
    if cles != attendus:
        manquants = sorted(attendus - cles)
        inconnus = sorted(cles - attendus)
        detail = []
        if manquants:
            detail.append("manquants: " + ",".join(manquants))
        if inconnus:
            detail.append("inconnus: " + ",".join(inconnus))
        _refus("consent_incomplete",
               "champs du consentement incomplets (%s)"
               % "; ".join(detail))


def _liste_str(valeur, champ: str, *, vide_ok: bool = False) -> list:
    if not isinstance(valeur, list) or (not valeur and not vide_ok) \
            or len(set(map(str, valeur))) != len(valeur) \
            or not all(isinstance(v, str) for v in valeur):
        _refus("consent_incomplete",
               "%s doit être une liste de chaînes sans doublon" % champ)
    return valeur


def _valider_corps(document: dict) -> dict:
    """Validation structurelle du corps (hors signature)."""
    if document["statement_version"] != VERSION_DECLARATION or \
            isinstance(document["statement_version"], bool):
        _refus("consent_incomplete", "statement_version non supportée")
    _valider_compte(document["quantum_account_id"])
    for champ in ("consent_id", "subject_id", "voice_profile_id"):
        _valider_id(document[champ], champ)
    if document["remplace_consent_id"] is not None:
        _valider_id(document["remplace_consent_id"],
                    "remplace_consent_id")
        if document["remplace_consent_id"] == document["consent_id"]:
            _refus("consent_incomplete",
                   "un consentement ne se remplace pas lui-même")
    if not isinstance(document["sujet_est_titulaire"], bool):
        _refus("consent_incomplete",
               "sujet_est_titulaire doit être un booléen")
    empreinte = document["reference_audio_fingerprint"]
    if not isinstance(empreinte, str) \
            or not _EMPREINTE_RE.match(empreinte):
        _refus("consent_incomplete",
               "reference_audio_fingerprint : « sha256:<64 hex> » "
               "calculée par empreinte_audio")
    purposes = _liste_str(document["purposes"], "purposes")
    if not set(purposes) <= FINALITES:
        _refus("consent_incomplete", "finalité inconnue dans purposes")
    languages = _liste_str(document["languages"], "languages")
    for langue in languages:
        if not _LANGUE_RE.match(langue):
            _refus("consent_incomplete", "code langue invalide")
    if not isinstance(document["commercial_use"], bool):
        _refus("consent_incomplete", "commercial_use doit être booléen")
    projets = _liste_str(document["project_ids"], "project_ids",
                         vide_ok=True)
    for projet in projets:
        _valider_id(projet, "project_ids")
    duree = document["max_duration_seconds"]
    if duree is not None and (not isinstance(duree, int)
                              or isinstance(duree, bool)
                              or not 1 <= duree <= 86_400):
        _refus("consent_incomplete",
               "max_duration_seconds : entier 1..86400 ou null")
    granted = _temps(document["granted_at"], "granted_at")
    expires = _temps(document["expires_at"], "expires_at")
    if expires <= granted:
        _refus("consent_incomplete",
               "expires_at doit suivre granted_at")
    if expires - granted > VALIDITE_MAX:
        _refus("consent_incomplete",
               "validité maximale 366 jours ; renouveler = re-signer")
    attestations = document["attestations"]
    if not isinstance(attestations, dict) \
            or set(attestations) != _ATTESTATIONS \
            or any(attestations[n] is not True for n in _ATTESTATIONS):
        _refus("consent_incomplete", "attestations incomplètes")
    return {"granted_at": granted, "expires_at": expires}


# --- Création / signature ----------------------------------------------
def creer_document(*, consent_id, quantum_account_id, subject_id,
                   sujet_est_titulaire, voice_profile_id,
                   reference_audio_fingerprint, purposes, languages,
                   commercial_use, granted_at, expires_at,
                   project_ids=(), max_duration_seconds=None,
                   remplace_consent_id=None) -> dict:
    """Corps non signé v3, validé. Ne vaut rien tant qu'il n'est pas
    signé par une clé enregistrée pour ``quantum_account_id``."""
    document = {
        "schema": SCHEMA,
        "consent_id": consent_id,
        "quantum_account_id": quantum_account_id,
        "subject_id": subject_id,
        "sujet_est_titulaire": sujet_est_titulaire,
        "voice_profile_id": voice_profile_id,
        "reference_audio_fingerprint": reference_audio_fingerprint,
        "purposes": sorted(purposes),
        "languages": sorted(languages),
        "commercial_use": commercial_use,
        "project_ids": sorted(project_ids),
        "max_duration_seconds": max_duration_seconds,
        "granted_at": _temps(granted_at, "granted_at").isoformat(),
        "expires_at": _temps(expires_at, "expires_at").isoformat(),
        "remplace_consent_id": remplace_consent_id,
        "statement_version": VERSION_DECLARATION,
        "attestations": {nom: True for nom in sorted(_ATTESTATIONS)},
    }
    _champs_stricts(document, _CHAMPS)
    _valider_corps(document)
    return document


def _payload_signe(domaine: bytes, corps: dict, meta: dict) -> bytes:
    """Octets signés : domaine séparé + JSON canonique du corps et des
    métadonnées de signature (algorithme/clé/date non modifiables)."""
    return domaine + _canonique({"document": corps, "signature": meta})


def _signer(domaine: bytes, corps: dict, *, key_id, algorithm, cle,
            signe_le) -> dict:
    if algorithm not in ALGORITHMES:
        raise ValueError("algorithm doit être %s" % (ALGORITHMES,))
    _valider_id(key_id, "key_id")
    meta = {
        "algorithm": algorithm,
        "key_id": key_id,
        "signed_at": _temps(signe_le, "signed_at").isoformat(),
    }
    payload = _payload_signe(domaine, corps, meta)
    if algorithm == "ed25519":
        signature = _signer_ed25519(bytes(cle), payload)
    else:
        if len(cle) < 32:
            raise ValueError("clé HMAC du coffre : >= 32 octets")
        signature = _hmac.new(bytes(cle), payload,
                              hashlib.sha256).digest()
    signe = dict(corps)
    signe["signature"] = dict(meta, signature=_b64(signature))
    return signe


def signer_document(document: dict, *, key_id, algorithm, cle,
                    signe_le) -> dict:
    """Acte du signataire (titulaire du compte Quantum, côté
    signataire pour Ed25519). Migration v1/v2 : re-signer le contenu
    en v3 après ré-attestation, jamais de conversion automatique."""
    corps = {c: v for c, v in dict(document).items() if c != "signature"}
    corps["schema"] = SCHEMA
    _champs_stricts(corps, _CHAMPS)
    _valider_corps(corps)
    return _signer(_DOMAINE, corps, key_id=key_id, algorithm=algorithm,
                   cle=cle, signe_le=signe_le)


def _verifier_signature(document: dict, registre: RegistreConfiance, *,
                        domaine: bytes, compte: str,
                        fenetre: Optional[tuple] = None,
                        cle_revoquee_ok: bool = False) -> tuple:
    """Vérifie le bloc signature contre le registre. Retourne
    (CleCompte, signed_at). Algorithme et compte sont épinglés par le
    registre, jamais choisis par le document."""
    bloc = document.get("signature")
    if not isinstance(bloc, dict) or set(bloc) != _CHAMPS_SIGNATURE:
        _refus("consent_unauthenticated",
               "consentement non signé : clonage refusé")
    _valider_id(bloc["key_id"], "key_id")
    if bloc["algorithm"] not in ALGORITHMES:
        _refus("consent_signature_invalid", "algorithme inconnu")
    signe_le = _temps(bloc["signed_at"], "signed_at")
    if fenetre is not None and not (
            fenetre[0] - DERIVE_HORLOGE <= signe_le <= fenetre[1]):
        _refus("consent_signature_invalid",
               "signed_at hors de la fenêtre de validité")
    if registre is None:
        _refus("consent_signer_untrusted",
               "aucun registre de confiance : refus (fail-closed)")
    cle = registre.cle_pour(bloc["key_id"])
    if cle is None:
        _refus("consent_signer_untrusted",
               "clé de signature non enregistrée")
    if cle.quantum_account_id != compte:
        _refus("consent_account_mismatch",
               "la clé signataire appartient à un autre compte Quantum")
    if cle.algorithm != bloc["algorithm"]:
        _refus("consent_signature_invalid",
               "algorithme différent de celui de la clé enregistrée")
    if not cle_revoquee_ok and cle.key_id in registre.cles_revoquees:
        _refus("consent_revoked", "clé de signature révoquée")
    if not cle_revoquee_ok and compte in registre.comptes_revoques:
        _refus("consent_revoked", "compte Quantum révoqué")
    if not cle_revoquee_ok and cle.valide_de is not None \
            and signe_le < cle.valide_de:
        _refus("consent_signer_untrusted",
               "signature antérieure à l'enregistrement de la clé")
    if not cle_revoquee_ok and cle.valide_jusqua is not None \
            and signe_le > cle.valide_jusqua:
        _refus("consent_signer_untrusted", "clé expirée à la signature")
    corps = {c: v for c, v in document.items() if c != "signature"}
    meta = {c: bloc[c] for c in ("algorithm", "key_id", "signed_at")}
    payload = _payload_signe(domaine, corps, meta)
    signature = _b64_decode(bloc["signature"])
    if cle.algorithm == "ed25519":
        valide = _verifier_ed25519(cle.cle, payload, signature)
    else:
        attendu = _hmac.new(cle.cle, payload, hashlib.sha256).digest()
        valide = _hmac.compare_digest(attendu, signature)
    if not valide:
        _refus("consent_signature_invalid",
               "vérification de signature échouée")
    return cle, signe_le


def analyser_document(document, *, registre: RegistreConfiance
                      ) -> ConsentementVerifie:
    """Parse + vérifie signature, identité compte et révocations
    connues. La portée/expiration face à un job concret : autoriser."""
    document = _charger(document, SCHEMA)
    _champs_stricts(document, _CHAMPS | {"signature"})
    temps = _valider_corps(document)
    if registre is not None and \
            document["consent_id"] in registre.consentements_revoques:
        _refus("consent_revoked", "consentement révoqué")
    cle, signe_le = _verifier_signature(
        document, registre, domaine=_DOMAINE,
        compte=document["quantum_account_id"],
        fenetre=(temps["granted_at"], temps["expires_at"]))
    return ConsentementVerifie(
        consent_id=document["consent_id"],
        quantum_account_id=document["quantum_account_id"],
        subject_id=document["subject_id"],
        voice_profile_id=document["voice_profile_id"],
        reference_audio_fingerprint=
        document["reference_audio_fingerprint"],
        purposes=frozenset(document["purposes"]),
        languages=frozenset(document["languages"]),
        commercial_use=document["commercial_use"],
        project_ids=tuple(document["project_ids"]),
        max_duration_seconds=document["max_duration_seconds"],
        granted_at=temps["granted_at"],
        expires_at=temps["expires_at"],
        key_id=cle.key_id,
        algorithm=cle.algorithm,
        signed_at=signe_le,
        document_sha256=hashlib.sha256(_canonique(document)).hexdigest(),
    )


def autoriser(record: ConsentementVerifie, *, quantum_account_id,
              voice_profile_id, empreinte_reference, purpose, language,
              commercial_use, now, registre: RegistreConfiance,
              projet_id=None, duree_secondes=None
              ) -> ConsentementVerifie:
    """Contrôle bloquant face à un job concret, au moment du job :
    compte demandeur = compte signataire, empreinte recalculée par
    l'hôte, portée (finalité/langue/commercial/projet/durée),
    expiration et révocations *actuelles* du registre."""
    now = _temps(now, "now")
    _valider_compte(quantum_account_id)
    if record.quantum_account_id != quantum_account_id:
        _refus("consent_account_mismatch",
               "consentement émis pour un autre compte Quantum")
    if registre is None:
        _refus("consent_signer_untrusted",
               "aucun registre de confiance : refus (fail-closed)")
    if record.consent_id in registre.consentements_revoques:
        _refus("consent_revoked", "consentement révoqué")
    if record.key_id in registre.cles_revoquees:
        _refus("consent_revoked", "clé de signature révoquée")
    if record.quantum_account_id in registre.comptes_revoques:
        _refus("consent_revoked", "compte Quantum révoqué")
    if record.voice_profile_id != voice_profile_id:
        _refus("consent_profile_mismatch",
               "consentement pour un autre profil vocal")
    if not isinstance(empreinte_reference, str) \
            or not _EMPREINTE_RE.match(empreinte_reference) \
            or not _hmac.compare_digest(
                empreinte_reference, record.reference_audio_fingerprint):
        _refus("consent_reference_mismatch",
               "l'empreinte de l'enregistrement ne correspond pas "
               "au consentement")
    if purpose not in record.purposes:
        _refus("consent_scope", "finalité non couverte")
    if language not in record.languages:
        _refus("consent_scope", "langue non couverte")
    if commercial_use and not record.commercial_use:
        _refus("consent_scope", "usage commercial non couvert")
    if record.project_ids and projet_id not in record.project_ids:
        _refus("consent_scope", "projet non couvert")
    if record.max_duration_seconds is not None \
            and duree_secondes is not None \
            and duree_secondes > record.max_duration_seconds:
        _refus("consent_scope", "durée maximale dépassée")
    if record.signed_at > now + DERIVE_HORLOGE \
            or record.granted_at > now + DERIVE_HORLOGE:
        _refus("consent_not_yet_valid",
               "consentement pas encore en vigueur")
    if record.expires_at <= now:
        _refus("consent_expired", "consentement expiré")
    return record


# --- Révocation authentifiée -------------------------------------------
def creer_revocation(*, revocation_id, quantum_account_id, consent_id,
                     reason, revoked_at) -> dict:
    if reason not in _RAISONS_REVOCATION:
        _refus("consent_incomplete", "raison de révocation inconnue")
    _valider_compte(quantum_account_id)
    _valider_id(revocation_id, "revocation_id")
    _valider_id(consent_id, "consent_id")
    return {
        "schema": SCHEMA_REVOCATION,
        "revocation_id": revocation_id,
        "quantum_account_id": quantum_account_id,
        "consent_id": consent_id,
        "reason": reason,
        "revoked_at": _temps(revoked_at, "revoked_at").isoformat(),
    }


def signer_revocation(revocation: dict, *, key_id, algorithm, cle,
                      signe_le) -> dict:
    corps = {c: v for c, v in dict(revocation).items()
             if c != "signature"}
    corps["schema"] = SCHEMA_REVOCATION
    _champs_stricts(corps, _CHAMPS_REVOCATION)
    return _signer(_DOMAINE_REVOCATION, corps, key_id=key_id,
                   algorithm=algorithm, cle=cle, signe_le=signe_le)


def appliquer_revocation(registre: RegistreConfiance, revocation, *,
                         compte_proprietaire: str
                         ) -> RegistreConfiance:
    """Vérifie la révocation signée puis rend le registre mis à jour.

    ``compte_proprietaire`` (compte du consentement visé, connu de
    l'hôte) est obligatoire : sans lui, un autre compte pourrait
    révoquer le consentement d'autrui dans un registre partagé.

    Une clé révoquée/expirée du compte peut encore révoquer : révoquer
    est la direction sûre (au pire un déni de service du propre
    consentement), alors qu'autoriser exige une clé pleinement
    valide. Un autre compte ne peut jamais révoquer à la place.
    Idempotent : ré-appliquer la même révocation ne change rien.
    """
    revocation = _charger(revocation, SCHEMA_REVOCATION)
    _champs_stricts(revocation, _CHAMPS_REVOCATION | {"signature"})
    _valider_compte(revocation["quantum_account_id"])
    _valider_compte(compte_proprietaire)
    if revocation["quantum_account_id"] != compte_proprietaire:
        _refus("consent_account_mismatch",
               "révocation émise par un compte qui n'est pas "
               "propriétaire du consentement")
    _valider_id(revocation["revocation_id"], "revocation_id")
    _valider_id(revocation["consent_id"], "consent_id")
    if revocation["reason"] not in _RAISONS_REVOCATION:
        _refus("consent_incomplete", "raison de révocation inconnue")
    _temps(revocation["revoked_at"], "revoked_at")
    _verifier_signature(
        revocation, registre, domaine=_DOMAINE_REVOCATION,
        compte=revocation["quantum_account_id"],
        cle_revoquee_ok=True)
    return replace(
        registre,
        consentements_revoques=registre.consentements_revoques
        | {revocation["consent_id"]})
