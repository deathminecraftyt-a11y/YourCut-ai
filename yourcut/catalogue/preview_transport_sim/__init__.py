"""Prototype pur — transport d'aperçu avant/après IA (gate fail-closed).

Octets réels inspectés (PNG/JPEG/WebP, bornes octets/dimensions),
références et chunks adressés par contenu, manifeste lié au plan avec
expiration, approbation seulement si la livraison des deux images a été
déclarée pour la session avec les octets exacts re-présentés. Aucune
image inventée, aucun câblage produit, aucun transport MCP.
"""

from .transport import (
    ALLOWED_FORMATS,
    ALLOWED_FPS,
    CHUNK_BYTES,
    MAX_CHUNKS_PER_IMAGE,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_DIMENSION,
    MAX_IMAGE_PIXELS,
    MAX_SKEW_SECONDS,
    MAX_TTL_SECONDS,
    MIN_LONG_SIDE,
    TRANSPORT_VERSION,
    ApprovalReceipt,
    ChunkSpec,
    DeliveryReceipt,
    ImageRef,
    PreviewManifest,
    PreviewTransportGate,
    TransportRefusal,
    build_manifest,
    chunk_plan,
    inspect_image,
    manifest_from_dict,
    manifest_to_dict,
    reassemble_image,
    split_image,
    validate_manifest,
    verify_chunk,
)

__all__ = [
    "ALLOWED_FORMATS",
    "ALLOWED_FPS",
    "CHUNK_BYTES",
    "MAX_CHUNKS_PER_IMAGE",
    "MAX_IMAGE_BYTES",
    "MAX_IMAGE_DIMENSION",
    "MAX_IMAGE_PIXELS",
    "MAX_SKEW_SECONDS",
    "MAX_TTL_SECONDS",
    "MIN_LONG_SIDE",
    "TRANSPORT_VERSION",
    "ApprovalReceipt",
    "ChunkSpec",
    "DeliveryReceipt",
    "ImageRef",
    "PreviewManifest",
    "PreviewTransportGate",
    "TransportRefusal",
    "build_manifest",
    "chunk_plan",
    "inspect_image",
    "manifest_from_dict",
    "manifest_to_dict",
    "reassemble_image",
    "split_image",
    "validate_manifest",
    "verify_chunk",
]
