"""Prototype contrat floutage visages/plaques vie privée (non câblé).

Voir ``docs/catalogue/face-privacy-sim.md``. Logique pure : régions
bornées déclarées, suivi par keyframes déclarés, consentement, aperçu
obligatoire lié à l'empreinte du plan, refus fail-closed. Aucune
détection réelle, aucune reconnaissance faciale, aucun code produit
n'importe ce package.
"""
from .contract import (
    Box, Consent, Decision, Effect, Finding, Keyframe, Plan,
    PreviewReceipt, Region, evaluate, make_preview_receipt,
    plan_fingerprint, plan_from_dict, region_box_at,
)
from .fixtures import broken_plan, valid_plan

__all__ = [
    "Box", "Consent", "Decision", "Effect", "Finding", "Keyframe",
    "Plan", "PreviewReceipt", "Region", "broken_plan", "evaluate",
    "make_preview_receipt", "plan_fingerprint", "plan_from_dict",
    "region_box_at", "valid_plan",
]
