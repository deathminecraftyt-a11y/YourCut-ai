"""Simulation — contrat de consentement voix v3 (prototype pur, isolé).

Contexte (``docs/catalogue/synthese-p0-p1.md``, chantier P0 consentement
voix) : le moteur Pocket TTS actuel consomme un consentement v2 signé
**sans identité de compte** (rejeu inter-comptes possible) ; la v3 exigée
lie le consentement au compte Quantum. Ce module simule le *contrat de
gate* v3, sans aucun câblage produit :

- consentement lié à **compte + voix + usages + expiration** (≤ 366 j) ;
- **révocation immédiate** : toute génération (y compris en cours, via
  re-vérification par chunk) est bloquée dès la révocation enregistrée ;
- **preuve d'identité injectée** : le module ne fabrique, ne stocke et ne
  journalise aucun secret ; il reçoit une preuve opaque déjà vérifiée par
  l'appelant plus un vérificateur injecté, et refuse si le vérificateur
  est absent, lève, ou répond autre chose que ``True`` (fail-closed) ;
- **texte de consentement versionné et hashé** : seules les versions du
  registre injecté sont acceptées, l'empreinte SHA-256 à domaine séparé
  doit correspondre au texte du registre, à l'octroi *et* à chaque
  autorisation (un texte modifié après coup bloque) ;
- **refus fail-closed** : compte différent (session ou preuve), expiré,
  pas encore valide, révoqué, voix différente, usage non couvert — en
  particulier l'usage commercial n'est jamais implicite ;
- **journal sans audio** : événements scalaires uniquement (ids, usage,
  code, version + empreinte du texte) ; aucun audio, aucun texte à
  synthétiser, aucune référence de preuve brute n'y entre — l'API
  d'autorisation ne reçoit d'ailleurs ni audio ni texte.

Aucun clonage réel, aucune synthèse, aucun serveur Quantum, aucun MCP :
c'est une machine à états pure, testable hors ligne. La valeur juridique
du texte et le provisionnement réel du registre restent hors périmètre.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Optional

SCHEMA = "yourcut.voice-consent/3"
MAX_VALIDITY = timedelta(days=366)
USAGES = frozenset({"preview_internal", "publication_noncommercial",
                    "publication_commercial"})
COMMERCIAL_USAGE = "publication_commercial"

_ACCOUNT_RE = re.compile(r"^qacct_[A-Za-z0-9_-]{8,64}$")
_VOICE_RE = re.compile(r"^voice_[A-Za-z0-9_-]{8,64}$")
_CONSENT_RE = re.compile(r"^consent_[A-Za-z0-9_-]{8,64}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")

# Registre par défaut des textes de consentement versionnés. Le texte est
# un gabarit de simulation : sa valeur juridique n'est pas établie ici.
DEFAULT_TEXT_REGISTRY: Mapping[str, str] = {
    "3.0": ("Je consens à la création d'un modèle de ma voix et à son "
            "utilisation dans YourCut AI by Quantum, pour les usages "
            "cochés, jusqu'à expiration ou révocation. Je peux révoquer "
            "à tout moment ; la révocation bloque toute génération."),
}


def consent_text_hash(version: str, text: str) -> str:
    """Empreinte SHA-256 à domaine séparé du texte versionné."""
    payload = f"{SCHEMA}-text\x00{version}\x00{text}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class ConsentRefused(Exception):
    """Refus codé (octroi/révocation). L'autorisation, elle, rend une
    ``Decision`` refusée plutôt que de lever, pour le chemin génération."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class IdentityProof:
    """Preuve d'identité opaque, injectée déjà émise par l'appelant.

    Aucun secret : ``proof_ref`` est une référence opaque dont seule
    l'empreinte peut être journalisée. La validité cryptographique est
    tranchée par le vérificateur injecté, jamais ici.
    """
    account_id: str
    proof_ref: str
    verified_at: datetime
    expires_at: datetime
    assurance: str = "session"  # ex. "session" | "step_up" (informatif)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str  # "allowed" ou code de refus stable


@dataclass
class _Consent:
    consent_id: str
    account_id: str
    voice_id: str
    usages: frozenset
    granted_at: datetime
    expires_at: datetime
    text_version: str
    text_hash: str
    revoked_at: Optional[datetime] = None


def _aware(dt: Any) -> bool:
    return (isinstance(dt, datetime) and dt.tzinfo is not None
            and dt.utcoffset() is not None)


# Vérificateur injecté : (preuve, compte attendu, maintenant) -> True si
# la preuve est authentique et fraîche. Tout autre retour = refus.
IdentityVerifier = Callable[[IdentityProof, str, datetime], bool]


class VoiceConsentGateSim:
    """Gate simulée : octroi, révocation immédiate, autorisation."""

    def __init__(self, verifier: Optional[IdentityVerifier],
                 text_registry: Optional[Mapping[str, str]] = None) -> None:
        self._verifier = verifier
        # Copie : muter le registre externe après coup ne change rien ;
        # muter *cette* copie (tests) simule un texte altéré côté serveur.
        self._texts = dict(text_registry or DEFAULT_TEXT_REGISTRY)
        self._consents: dict[str, _Consent] = {}
        self._journal: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    # -- interne ------------------------------------------------------
    def _log(self, event: str, now: datetime, consent_id: str,
             account_id: str, voice_id: str, usage: str, code: str,
             text_version: str = "", text_hash: str = "") -> None:
        # Scalaires uniquement : jamais d'audio, de texte, ni de preuve.
        # Un id hors format n'est pas recopié (il pourrait contenir
        # n'importe quoi, y compris un secret collé par erreur).
        consent_id = consent_id if _CONSENT_RE.match(consent_id) else "<malformed>"
        account_id = account_id if _ACCOUNT_RE.match(account_id) else "<malformed>"
        voice_id = voice_id if _VOICE_RE.match(voice_id) else "<malformed>"
        usage = usage if all(u in USAGES for u in usage.split(",") if u) \
            else "<malformed>"
        text_version = text_version if text_version in self._texts \
            else ("<malformed>" if text_version else "")
        text_hash = text_hash if _HASH_RE.match(text_hash) else ""
        self._journal.append({
            "event": event, "at": now.astimezone(timezone.utc).isoformat(),
            "consent_id": consent_id, "account_id": account_id,
            "voice_id": voice_id, "usage": usage, "code": code,
            "text_version": text_version, "text_hash": text_hash,
        })

    def _check_proof(self, proof: Any, account_id: str,
                     now: datetime) -> Optional[str]:
        """None si la preuve passe, sinon code de refus (fail-closed)."""
        if not isinstance(proof, IdentityProof):
            return "identity_proof_missing"
        if proof.account_id != account_id:
            return "identity_account_mismatch"
        if not _aware(proof.verified_at) or not _aware(proof.expires_at):
            return "identity_proof_malformed"
        if not proof.proof_ref or not isinstance(proof.proof_ref, str):
            return "identity_proof_malformed"
        if proof.verified_at > now:
            return "identity_proof_not_yet_valid"
        if now >= proof.expires_at:
            return "identity_proof_expired"
        if self._verifier is None:
            return "identity_verifier_missing"
        try:
            verdict = self._verifier(proof, account_id, now)
        except Exception:
            return "identity_verification_failed"
        if verdict is not True:  # ni truthy, ni None : True strict
            return "identity_verification_failed"
        return None

    def _check_text(self, version: Any, text_hash: Any) -> Optional[str]:
        if not isinstance(version, str) or version not in self._texts:
            return "consent_text_version_unknown"
        if not isinstance(text_hash, str) or not _HASH_RE.match(text_hash):
            return "consent_text_hash_malformed"
        if text_hash != consent_text_hash(version, self._texts[version]):
            return "consent_text_hash_mismatch"
        return None

    # -- octroi -------------------------------------------------------
    def grant(self, *, consent_id: str, account_id: str, voice_id: str,
              usages: Any, granted_at: datetime, expires_at: datetime,
              text_version: str, text_hash: str,
              identity_proof: IdentityProof, now: datetime) -> None:
        """Enregistre un consentement v3. Lève ``ConsentRefused`` codé."""
        with self._lock:
            def refuse(code: str) -> ConsentRefused:
                self._log("grant_denied", now if _aware(now)
                          else datetime.now(timezone.utc),
                          str(consent_id), str(account_id), str(voice_id),
                          "", code, str(text_version), "")
                return ConsentRefused(code)

            if not _aware(now) or not _aware(granted_at) \
                    or not _aware(expires_at):
                raise refuse("timestamp_naive_or_malformed")
            if not isinstance(consent_id, str) \
                    or not _CONSENT_RE.match(consent_id):
                raise refuse("consent_id_malformed")
            if consent_id in self._consents:
                raise refuse("consent_id_duplicate")
            if not isinstance(account_id, str) \
                    or not _ACCOUNT_RE.match(account_id):
                raise refuse("account_id_malformed")
            if not isinstance(voice_id, str) \
                    or not _VOICE_RE.match(voice_id):
                raise refuse("voice_id_malformed")
            if not isinstance(usages, (set, frozenset, list, tuple)) \
                    or not usages \
                    or not all(isinstance(u, str) for u in usages) \
                    or not set(usages) <= USAGES:
                raise refuse("usage_unknown_or_empty")
            if granted_at > now:
                raise refuse("consent_not_yet_valid")
            if expires_at <= granted_at or expires_at <= now:
                raise refuse("consent_already_expired")
            if expires_at - granted_at > MAX_VALIDITY:
                raise refuse("consent_validity_too_long")
            code = self._check_text(text_version, text_hash)
            if code:
                raise refuse(code)
            code = self._check_proof(identity_proof, account_id, now)
            if code:
                raise refuse(code)
            if COMMERCIAL_USAGE in usages \
                    and identity_proof.assurance != "step_up":
                raise refuse("commercial_requires_step_up")
            self._consents[consent_id] = _Consent(
                consent_id, account_id, voice_id, frozenset(usages),
                granted_at, expires_at, text_version, text_hash)
            self._log("granted", now, consent_id, account_id, voice_id,
                      ",".join(sorted(usages)), "granted",
                      text_version, text_hash)

    # -- révocation immédiate -----------------------------------------
    def revoke(self, *, consent_id: str, identity_proof: IdentityProof,
               now: datetime) -> None:
        """Révoque immédiatement : l'autorisation suivante refuse, y
        compris au milieu d'une génération (re-vérification par chunk)."""
        with self._lock:
            consent = self._consents.get(consent_id)
            if consent is None:
                raise ConsentRefused("consent_unknown")
            if not _aware(now):
                raise ConsentRefused("timestamp_naive_or_malformed")
            code = self._check_proof(identity_proof, consent.account_id, now)
            if code:
                self._log("revoke_denied", now, consent_id,
                          consent.account_id, consent.voice_id, "", code,
                          consent.text_version, consent.text_hash)
                raise ConsentRefused(code)
            if consent.revoked_at is not None:
                raise ConsentRefused("consent_already_revoked")
            consent.revoked_at = now
            self._log("revoked", now, consent_id, consent.account_id,
                      consent.voice_id, "", "revoked",
                      consent.text_version, consent.text_hash)

    # -- autorisation de génération ------------------------------------
    def authorize_generation(self, *, consent_id: str,
                             session_account_id: str, voice_id: str,
                             usage: str, identity_proof: IdentityProof,
                             now: datetime) -> Decision:
        """Décision fail-closed avant (chaque chunk de) génération.

        Ne reçoit ni audio ni texte à synthétiser : rien de sensible ne
        peut fuiter dans le journal par cette API.
        """
        with self._lock:
            consent = self._consents.get(consent_id)

            def deny(code: str) -> Decision:
                if _aware(now):
                    self._log("generation_denied", now, str(consent_id),
                              str(session_account_id), str(voice_id),
                              str(usage), code,
                              consent.text_version if consent else "",
                              consent.text_hash if consent else "")
                return Decision(False, code)

            if not _aware(now):
                return Decision(False, "timestamp_naive_or_malformed")
            if consent is None:
                return deny("consent_unknown")
            if consent.revoked_at is not None:
                return deny("consent_revoked")
            if now < consent.granted_at:
                return deny("consent_not_yet_valid")
            if now >= consent.expires_at:
                return deny("consent_expired")
            if session_account_id != consent.account_id:
                return deny("account_mismatch")
            if voice_id != consent.voice_id:
                return deny("voice_mismatch")
            if not isinstance(usage, str) or usage not in USAGES:
                return deny("usage_unknown")
            if usage not in consent.usages:
                return deny("usage_not_covered_commercial"
                            if usage == COMMERCIAL_USAGE
                            else "usage_not_covered")
            code = self._check_text(consent.text_version, consent.text_hash)
            if code:  # texte altéré/retiré du registre après l'octroi
                return deny(code)
            code = self._check_proof(identity_proof, consent.account_id, now)
            if code:
                return deny(code)
            self._log("generation_allowed", now, consent_id,
                      consent.account_id, voice_id, usage, "allowed",
                      consent.text_version, consent.text_hash)
            return Decision(True, "allowed")

    # -- journal --------------------------------------------------------
    def journal(self) -> list[dict[str, Any]]:
        """Copie du journal (scalaires, sans audio ni secret)."""
        with self._lock:
            return [dict(e) for e in self._journal]
