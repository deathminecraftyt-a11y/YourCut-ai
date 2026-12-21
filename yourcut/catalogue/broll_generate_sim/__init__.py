"""Prototype contrat génération B-roll IA (non câblé, aucune génération).

Voir ``docs/catalogue/broll-generate-sim.md``. Logique pure : prompt
borné, licence modèle épinglée, divulgation IA obligatoire, aperçu
humain lié à l'empreinte, refus fail-closed. Aucun média produit,
aucun code produit n'importe ce package, aucun outil MCP exposé.
"""
from .contract import (
    BrollRequest, Decision, Disclosure, Finding, ModelLicence,
    PreviewReceipt, PromptSpec, RiskDeclaration, evaluate,
    make_preview_receipt, placeholder_manifest, request_fingerprint,
    request_from_dict,
)
from .fixtures import broken_request, valid_request

__all__ = [
    "BrollRequest", "Decision", "Disclosure", "Finding", "ModelLicence",
    "PreviewReceipt", "PromptSpec", "RiskDeclaration", "broken_request",
    "evaluate", "make_preview_receipt", "placeholder_manifest",
    "request_fingerprint", "request_from_dict", "valid_request",
]
