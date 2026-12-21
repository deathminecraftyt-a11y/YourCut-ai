"""Aperçu OCR sur blocs déclarés — aucun traitement réel.

Filtre par confiance, trie en ordre de lecture, mesure couverture et
chevauchements, assemble un aperçu de texte borné. N'exécute rien :
`freeze_plan` produit un plan exact approuvable, pas un résultat OCR.
"""
from __future__ import annotations

from .contract import OcrError, OcrRequest, TextBlock, validate_block_dict

PREVIEW_TEXT_MAX = 1000
OVERLAP_IOU_WARN = 0.5


def _iou(a: TextBlock, b: TextBlock) -> float:
    ix = max(0.0, min(a.x_max, b.x_max) - max(a.x_min, b.x_min))
    iy = max(0.0, min(a.y_max, b.y_max) - max(a.y_min, b.y_min))
    inter = ix * iy
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def _sort_key(order):
    if order == "gauche_droite_haut_bas":
        return lambda b: (b.x_min, b.y_min, b.block_id)
    return lambda b: (b.y_min, b.x_min, b.block_id)


def preview_ocr(request: OcrRequest, blocks) -> dict:
    """Aperçu déterministe. Refus fail-closed, jamais de clamp."""
    if not isinstance(request, OcrRequest):
        raise OcrError("requete_invalide", "request doit être OcrRequest")
    if not isinstance(blocks, (tuple, list)):
        raise OcrError("blocs_invalides", "blocks: tuple/liste de TextBlock attendu")
    if len(blocks) > request.params.max_blocks:
        raise OcrError("trop_de_blocs",
                       f"{len(blocks)} blocs > max_blocks={request.params.max_blocks}")
    seen = set()
    for b in blocks:
        if not isinstance(b, TextBlock):
            raise OcrError("bloc_invalide", "chaque bloc doit être TextBlock")
        if b.block_id in seen:
            raise OcrError("bloc_id_duplique", f"block_id dupliqué: {b.block_id}")
        seen.add(b.block_id)
        if b.language != request.params.language and not request.params.allow_mixed_languages:
            raise OcrError("langue_bloc_differente",
                           f"bloc {b.block_id} en {b.language!r}, "
                           f"requête en {request.params.language!r} "
                           "(allow_mixed_languages=False)")

    kept = sorted((b for b in blocks
                   if b.confidence >= request.params.min_confidence),
                  key=_sort_key(request.params.reading_order))
    rejected = [b for b in blocks if b.confidence < request.params.min_confidence]

    warnings = []
    if request.model.copyleft:
        warnings.append("modele_copyleft_moteur_separe")
    if rejected:
        warnings.append("blocs_sous_seuil_confiance")
    if not kept:
        warnings.append("aucun_bloc_retenu")
    if any(b.language != request.params.language for b in kept):
        warnings.append("langues_mixtes")
    overlap_pairs = sum(1 for i, a in enumerate(kept) for b in kept[i + 1:]
                        if _iou(a, b) > OVERLAP_IOU_WARN)
    if overlap_pairs:
        warnings.append("chevauchements_forts")

    full_text = "\n".join(b.text for b in kept)
    truncated = len(full_text) > PREVIEW_TEXT_MAX
    confidences = [b.confidence for b in kept]
    return {
        "asset_id": request.asset_id,
        "language": request.params.language,
        "reading_order": request.params.reading_order,
        "blocks_declared": len(blocks),
        "blocks_kept": len(kept),
        "blocks_rejected_low_confidence": len(rejected),
        "kept_block_ids": [b.block_id for b in kept],
        "total_chars": sum(len(b.text) for b in kept),
        "total_words": sum(len(b.text.split()) for b in kept),
        # None quand aucun bloc retenu : jamais une confiance inventée.
        "mean_confidence": (sum(confidences) / len(confidences)) if confidences else None,
        "min_confidence_kept": min(confidences) if confidences else None,
        "coverage_ratio": sum(b.area for b in kept),
        "overlap_pairs_strong": overlap_pairs,
        "preview_text": full_text[:PREVIEW_TEXT_MAX],
        "preview_text_truncated": truncated,
        "warnings": sorted(warnings),
        "processing_performed": False,
    }


def validate_preview_dict(request: OcrRequest, block_dicts, preview) -> dict:
    """Recalcul exact : un aperçu forgé ou périmé est refusé."""
    if not isinstance(block_dicts, list):
        raise OcrError("blocs_invalides", "block_dicts: liste attendue")
    blocks = [validate_block_dict(d) for d in block_dicts]
    expected = preview_ocr(request, blocks)
    if preview != expected:
        raise OcrError("apercu_non_conforme",
                       "aperçu différent du recalcul exact (forgé ou périmé)")
    return expected


def freeze_plan(request: OcrRequest, blocks) -> dict:
    """Plan exact approuvable par l'humain. N'exécute aucun OCR."""
    preview = preview_ocr(request, blocks)
    return {
        "kind": "ocr_plan",
        "request": request.to_dict(),
        "declared_blocks": [b.to_dict() for b in blocks],
        "preview": preview,
        "approval_required": True,
        "processing_performed": False,
    }
