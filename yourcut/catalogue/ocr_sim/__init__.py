"""Prototype pur « contrat analyse OCR IA » (non branché, aucun modèle)."""
from .contract import (
    LANGUAGES, ModelDescriptor, OcrError, OcrParams, OcrRequest, TextBlock,
    validate_block_dict, validate_request_dict,
)
from .preview import freeze_plan, preview_ocr, validate_preview_dict

__all__ = [
    "LANGUAGES", "ModelDescriptor", "OcrError", "OcrParams", "OcrRequest",
    "TextBlock", "validate_block_dict", "validate_request_dict",
    "freeze_plan", "preview_ocr", "validate_preview_dict",
]
