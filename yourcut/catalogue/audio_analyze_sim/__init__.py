"""Prototype pur « contrat analyse audio IA » (non branché).

Voir ``docs/catalogue/audio-analyze-sim.md`` : analyses bornées,
mesures déclarées, licence modèle + poids, consentement voix pour la
diarisation anonyme, aperçu de faisabilité en intervalles, validation
de forme d'un résultat déclaré, refus fail-closed, aucune analyse
audio réelle.
"""

from .contract import (
    ANALYSES, AnalyseParams, AnalyzeRequest, AudioAnalyzeError,
    DeclaredMeasurements, ModelDescriptor, validate_measurements_dict,
    validate_request_dict,
)
from .preview import (
    AnalyzePreview, AnalysisAssessment, FrozenPlan, freeze_plan,
    preview_analyze, validate_preview_dict,
)
from .results import (
    AnalysisResult, ResultMetrics, ResultSegment, validate_result_dict,
)

__all__ = [
    "ANALYSES", "AnalyseParams", "AnalyzePreview", "AnalyzeRequest",
    "AnalysisAssessment", "AnalysisResult", "AudioAnalyzeError",
    "DeclaredMeasurements", "FrozenPlan", "ModelDescriptor",
    "ResultMetrics", "ResultSegment", "freeze_plan", "preview_analyze",
    "validate_measurements_dict", "validate_preview_dict",
    "validate_request_dict", "validate_result_dict",
]
