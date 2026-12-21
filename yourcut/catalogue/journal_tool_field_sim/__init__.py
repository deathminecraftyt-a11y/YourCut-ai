"""Prototype champ ``tool`` journal ``timeline_apply`` (non câblé).

Voir ``docs/catalogue/journal-tool-field-sim.md``. Logique pure,
aucun import produit, aucun code produit n'importe ce package.
"""
from .sim import (
    MAX_OPERATIONS, PLAN_PREVIEW_TOOL, WRITE_TOOLS, JournalToolRefusal,
    RestoreView, build_timeline_apply_payload, derive_label,
    legacy_label, validate_for_restore,
)

__all__ = [
    "MAX_OPERATIONS", "PLAN_PREVIEW_TOOL", "WRITE_TOOLS",
    "JournalToolRefusal", "RestoreView",
    "build_timeline_apply_payload", "derive_label", "legacy_label",
    "validate_for_restore",
]
