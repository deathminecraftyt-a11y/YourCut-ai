"""Prototype pur : contrat de consentement voix v3 (aucun câblage,
aucun clonage, aucun secret). Voir docs/catalogue/voice-consent-v3-sim.md."""

from .sim import (COMMERCIAL_USAGE, DEFAULT_TEXT_REGISTRY, MAX_VALIDITY,
                  SCHEMA, USAGES, ConsentRefused, Decision, IdentityProof,
                  VoiceConsentGateSim, consent_text_hash)

__all__ = ["COMMERCIAL_USAGE", "DEFAULT_TEXT_REGISTRY", "MAX_VALIDITY",
           "SCHEMA", "USAGES", "ConsentRefused", "Decision",
           "IdentityProof", "VoiceConsentGateSim", "consent_text_hash"]
