"""Prototype pur « contrat QC distorsion audio IA » (non branché).

Voir ``docs/catalogue/audio-distortion-qc-sim.md`` : QC déclaratif de
distorsion/écrêtage déjà mesurés par l'hôte (segments, crêtes, THD,
échantillons écrêtés), rationnels exacts, verdict calculé, proposition
de revue humaine seulement — jamais appliquée, aucune correction.
"""

from .contract import (
    SCHEMA,
    AudioDistortionQcError,
    DistortionReport,
    DistortionSegment,
    DistortionThresholds,
    format_rational,
    parse_rational,
    validate_report_dict,
)
from .qc import MAX_REVIEW_SEGMENTS, MAX_WARNINGS, evaluate_distortion_qc

__all__ = [
    "MAX_REVIEW_SEGMENTS",
    "MAX_WARNINGS",
    "SCHEMA",
    "AudioDistortionQcError",
    "DistortionReport",
    "DistortionSegment",
    "DistortionThresholds",
    "evaluate_distortion_qc",
    "format_rational",
    "parse_rational",
    "validate_report_dict",
]
