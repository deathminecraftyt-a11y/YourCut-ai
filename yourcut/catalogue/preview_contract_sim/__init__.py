"""Prototype pur — contrat d'aperçu avant/après IA (gate fail-closed).

Références image bornées adressées par ``asset_id`` seulement, paire
avant/après même timecode/résolution/format liée au ``plan_hash`` par
``preview_hash``, expiration, refus si aperçu absent/périmé/hash
divergent : l'IA n'approuve jamais sans image présentée. Aucun câblage
produit, aucun rendu Craft, aucun transport MCP.
"""

from .contract import (
    ALLOWED_FPS,
    ALLOWED_FORMATS,
    CONTRACT_VERSION,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_DIMENSION,
    MAX_IMAGE_PIXELS,
    MAX_TTL_SECONDS,
    MIN_LONG_SIDE,
    ApprovalReceipt,
    ImageRef,
    PreviewContract,
    PreviewGate,
    PreviewRefusal,
    build_contract,
    contract_from_dict,
)

__all__ = [
    "ALLOWED_FPS",
    "ALLOWED_FORMATS",
    "CONTRACT_VERSION",
    "MAX_IMAGE_BYTES",
    "MAX_IMAGE_DIMENSION",
    "MAX_IMAGE_PIXELS",
    "MAX_TTL_SECONDS",
    "MIN_LONG_SIDE",
    "ApprovalReceipt",
    "ImageRef",
    "PreviewContract",
    "PreviewGate",
    "PreviewRefusal",
    "build_contract",
    "contract_from_dict",
]
