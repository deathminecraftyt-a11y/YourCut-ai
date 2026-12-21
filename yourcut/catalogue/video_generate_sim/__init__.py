"""Prototype contrat génération vidéo IA (non câblé, aucune génération).

Voir ``docs/catalogue/video-generate-sim.md``. Logique pure, cinq modes
(texte/image/vidéo/complémentaire/extension) : prompt/durée/dimensions
bornés, source épinglée, licence + capacités modèle, divulgation IA
obligatoire, aperçu humain lié à l'empreinte, refus fail-closed.
Aucun média produit, aucun outil MCP exposé.
"""
from .contract import (
    MODES, Decision, Disclosure, Finding, GenerationSpec, ModelLicence,
    PreviewReceipt, RiskDeclaration, SourceMedia, VideoGenerateRequest,
    evaluate, make_preview_receipt, placeholder_manifest,
    request_fingerprint, request_from_dict,
)
from .fixtures import broken_request, valid_request

__all__ = [
    "MODES", "Decision", "Disclosure", "Finding", "GenerationSpec",
    "ModelLicence", "PreviewReceipt", "RiskDeclaration", "SourceMedia",
    "VideoGenerateRequest", "broken_request", "evaluate",
    "make_preview_receipt", "placeholder_manifest", "request_fingerprint",
    "request_from_dict", "valid_request",
]
