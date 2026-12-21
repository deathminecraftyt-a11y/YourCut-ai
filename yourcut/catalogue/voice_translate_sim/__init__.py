"""Prototype pur : contrat voix traduction / doublage IA (aucun câblage,
aucune synthèse, aucun audio). Voir docs/catalogue/voice-translate-sim.md."""

from .contract import (ALLOWED_LICENCES, CONSENT_SCHEMA, LANGUAGES,
                       PREVIEW_SCHEMA, SCHEMA, USAGES, VOICE_MODES,
                       apply_preview, build_preview, validate_request)

__all__ = ["ALLOWED_LICENCES", "CONSENT_SCHEMA", "LANGUAGES",
           "PREVIEW_SCHEMA", "SCHEMA", "USAGES", "VOICE_MODES",
           "apply_preview", "build_preview", "validate_request"]
