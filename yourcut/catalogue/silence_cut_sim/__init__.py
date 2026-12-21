"""Prototype pur « contrat suppression silences IA » (non branché).

Segments de silence déclarés, marges rationnelles exactes, aperçu des
coupes, application sur approbation + empreinte exacte, undo par jeton.
Aucune analyse audio réelle, aucune E/S, aucun branchement moteur/UI/MCP.
"""

from .contract import (
    SilenceCutError,
    SilenceCutParams,
    SilenceSegment,
)
from .planner import (
    AppliedResult,
    Cut,
    KeepSegment,
    RestoredTimeline,
    SilenceCutPreview,
    SilenceCutSession,
    SkippedSegment,
    preview_silence_cut,
    validate_preview_dict,
)

__all__ = [
    "AppliedResult",
    "Cut",
    "KeepSegment",
    "RestoredTimeline",
    "SilenceCutError",
    "SilenceCutParams",
    "SilenceCutPreview",
    "SilenceCutSession",
    "SilenceSegment",
    "SkippedSegment",
    "preview_silence_cut",
    "validate_preview_dict",
]
