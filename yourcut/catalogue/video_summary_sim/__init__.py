"""Prototype pur « contrat résumé vidéo IA » (simulation, aucun modèle)."""

from .contract import (
    ApprovalReceipt,
    PreparedSummary,
    PreviewBinding,
    Segment,
    SummaryError,
    SummaryGate,
    SummaryPoint,
    SummaryRequest,
    TranscriptInput,
    attach_preview,
    prepare_summary,
    render_preview_fr,
    summary_from_dict,
    summary_to_dict,
)
from .fixtures import EXPECTED_POINT_IDS, fixture_request, fixture_transcript

__all__ = [
    "ApprovalReceipt",
    "PreparedSummary",
    "PreviewBinding",
    "Segment",
    "SummaryError",
    "SummaryGate",
    "SummaryPoint",
    "SummaryRequest",
    "TranscriptInput",
    "attach_preview",
    "prepare_summary",
    "render_preview_fr",
    "summary_from_dict",
    "summary_to_dict",
    "EXPECTED_POINT_IDS",
    "fixture_request",
    "fixture_transcript",
]
