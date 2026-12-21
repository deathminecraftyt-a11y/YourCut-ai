"""Prototype pur — contrat vitesse/ramp exact, aperçu obligatoire.

Keyframes timeline/source/vitesse en rationnels exacts, vitesse
linéaire par segment, durée source recalculée par trapèzes et refusée
si incohérente (même à erreurs compensées), keyframes strictement
monotones, pitch audio déclaré (preserve/follow/mute, jamais deviné),
refus NaN/infini/float/vitesse ≤ 0, application interdite sans reçu
d'aperçu couvrant keyframes et milieux de segment. Aucun câblage
produit, aucun rendu, aucun transport MCP.
"""

from .contract import (
    CONTRACT_VERSION,
    MAX_KEYFRAMES,
    MAX_RATIONAL_PART,
    MAX_SPEED,
    MAX_TIME_SECONDS,
    MIN_SPEED,
    PITCH_MODES,
    ApplyReceipt,
    AudioPitch,
    Keyframe,
    PreviewReceipt,
    RampContract,
    VitesseRampRefusal,
    authorize_apply,
    build_contract,
    contract_from_dict,
    parse_exact_rational,
    preview_receipt_from_dict,
)

__all__ = [
    "CONTRACT_VERSION",
    "MAX_KEYFRAMES",
    "MAX_RATIONAL_PART",
    "MAX_SPEED",
    "MAX_TIME_SECONDS",
    "MIN_SPEED",
    "PITCH_MODES",
    "ApplyReceipt",
    "AudioPitch",
    "Keyframe",
    "PreviewReceipt",
    "RampContract",
    "VitesseRampRefusal",
    "authorize_apply",
    "build_contract",
    "contract_from_dict",
    "parse_exact_rational",
    "preview_receipt_from_dict",
]
