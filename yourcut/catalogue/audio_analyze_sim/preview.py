"""Aperçu d'analyse audio sur mesures déclarées (pur, aucune analyse).

Modèle *déclaré* du prototype, pas une mesure : sans signal, la
faisabilité réelle d'un modèle IA est inconnue. L'aperçu dit donc,
par analyse demandée, un statut (``faisable`` / ``degrade`` /
``indetermine``) et un **intervalle de plafond de confiance**, plus
un intervalle de coût de calcul déclaré — jamais un résultat
d'analyse inventé (aucun tempo, aucune tonalité, aucun segment).
``analysis_performed`` vaut toujours ``False``.

Règles déclarées (non calibrées sur un modèle réel) : voir
``_assess`` ; coûts par fenêtre en ms dans ``COST_MS_PER_WINDOW``,
intervalle de calcul [0,5 ×, 2 ×] le total déclaré.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from .contract import (
    SEGMENT_ANALYSES, AnalyzeRequest, AudioAnalyzeError,
    validate_request_dict,
)

__all__ = ["AnalyzePreview", "AnalysisAssessment", "FrozenPlan",
           "freeze_plan", "preview_analyze", "validate_preview_dict"]

# Coût déclaré par fenêtre (ms), modèle du prototype — pas mesuré.
COST_MS_PER_WINDOW = {
    "loudness": 0.2, "cretes_clipping": 0.2, "silences": 0.5,
    "parole_musique": 2.0, "tempo_battements": 3.0, "tonalite": 2.5,
    "bruit_fond": 0.5, "locuteurs": 4.0,
}


@dataclass(frozen=True)
class AnalysisAssessment:
    analysis: str
    status: str  # faisable | degrade | indetermine
    confidence_ceiling_interval: Tuple[float, float]

    def to_dict(self) -> dict[str, Any]:
        return {"analysis": self.analysis, "status": self.status,
                "confidence_ceiling_interval":
                    list(self.confidence_ceiling_interval)}


@dataclass(frozen=True)
class AnalyzePreview:
    preview_id: str
    request: AnalyzeRequest
    assessments: Tuple[AnalysisAssessment, ...]
    overall_status: str  # faisable | degrade | indetermine
    estimated_windows: int
    estimated_max_segments: int
    compute_interval_s: Tuple[float, float]
    separate_engine_required: bool
    analysis_performed: bool  # toujours False ici
    warnings: Tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "preview_id": self.preview_id,
            "request": self.request.to_dict(),
            "assessments": [a.to_dict() for a in self.assessments],
            "overall_status": self.overall_status,
            "estimated_windows": self.estimated_windows,
            "estimated_max_segments": self.estimated_max_segments,
            "compute_interval_s": list(self.compute_interval_s),
            "separate_engine_required": self.separate_engine_required,
            "analysis_performed": self.analysis_performed,
            "warnings": list(self.warnings),
            "units": {"confidence_ceiling_interval": "ratio",
                      "compute_interval_s": "s"},
        }


@dataclass(frozen=True)
class FrozenPlan:
    """Plan exact approuvable, figé par recalcul. N'analyse rien."""

    preview_id: str
    request: AnalyzeRequest
    analysis_performed: bool  # toujours False

    def to_dict(self) -> dict[str, Any]:
        return {"preview_id": self.preview_id,
                "request": self.request.to_dict(),
                "analysis_performed": self.analysis_performed}


def _preview_id(request: AnalyzeRequest) -> str:
    canon = json.dumps(request.to_dict(), sort_keys=True,
                       separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(
        ("yourcut-audio-analyze-sim/v1\0" + canon).encode("utf-8")).hexdigest()


def _assess(analysis: str, request: AnalyzeRequest,
            warnings: list) -> AnalysisAssessment:
    """Statut + plafond de confiance déclarés pour une analyse."""
    m = request.measurements

    def done(status: str, ceiling: float) -> AnalysisAssessment:
        ceiling = min(max(ceiling, 0.0), 0.99)
        return AnalysisAssessment(
            analysis=analysis, status=status,
            confidence_ceiling_interval=(max(0.0, ceiling - 0.25), ceiling))

    if m.silence:
        if analysis == "silences":
            return done("faisable", 0.99)
        return done("indetermine", 0.20)
    snr = m.global_snr_db
    if analysis == "loudness":
        if m.integrated_lufs is not None:
            return done("faisable", 0.98)
        warnings.append("loudness_sans_mesure_lufs_declaree")
        return done("degrade", 0.70)
    if analysis == "cretes_clipping":
        if (m.clipping_ratio or 0.0) > 0.0 or m.peak_dbfs >= -0.3:
            warnings.append("risque_clipping_declare")
        if m.true_peak_dbtp is not None:
            return done("faisable", 0.98)
        warnings.append("crete_vraie_non_declaree")
        return done("degrade", 0.75)
    if analysis == "silences":
        if m.silence_ratio is not None:
            return done("faisable", 0.95)
        warnings.append("ratio_silence_non_declare")
        return done("degrade", 0.80)
    if analysis == "parole_musique":
        declares = [r is not None for r in (m.speech_ratio, m.music_ratio)]
        if not any(declares):
            warnings.append("ratios_parole_musique_non_declares")
            return done("indetermine", 0.40)
        if snr is not None and snr < 10.0:
            warnings.append("snr_global_faible")
            return done("degrade", 0.65)
        if all(declares):
            return done("faisable", 0.90)
        warnings.append("ratio_parole_ou_musique_non_declare")
        return done("degrade", 0.75)
    if analysis in ("tempo_battements", "tonalite"):
        duree_min = 5.0 if analysis == "tempo_battements" else 3.0
        if m.duration_s < duree_min:
            warnings.append("duree_trop_courte_pour_analyse_musicale")
            return done("indetermine", 0.35)
        if m.music_ratio == 0.0:
            warnings.append("musique_absente_declaree")
            return done("indetermine", 0.30)
        if m.music_ratio is None:
            warnings.append("ratio_musique_non_declare")
            return done("degrade", 0.65)
        if m.music_ratio >= 0.5:
            return done("faisable", 0.85)
        return done("degrade", 0.70)
    if analysis == "bruit_fond":
        if snr is not None and snr < 3.0:
            warnings.append("bruit_proche_du_signal_declare")
            return done("degrade", 0.60)
        return done("faisable", 0.90)
    if analysis == "locuteurs":
        if m.speech_ratio is None:
            warnings.append("ratio_parole_non_declare")
            return done("indetermine", 0.40)
        if m.speech_ratio == 0.0:
            warnings.append("parole_absente_declaree")
            return done("indetermine", 0.20)
        if m.speech_ratio < 0.1:
            warnings.append("parole_rare_declaree")
            return done("degrade", 0.55)
        if snr is not None and snr < 10.0:
            warnings.append("snr_global_faible")
            return done("degrade", 0.60)
        return done("faisable", 0.80)
    raise AudioAnalyzeError(  # inatteignable : analyses validées au contrat
        "analyse_inconnue", f"analyse {analysis!r} hors contrat")


def preview_analyze(request: AnalyzeRequest) -> AnalyzePreview:
    if type(request) is not AnalyzeRequest:
        raise AudioAnalyzeError(
            "type_invalide", "request: AnalyzeRequest exact requis")
    p, m = request.params, request.measurements
    warnings: list[str] = []
    if request.model.separate_engine_required:
        warnings.append("moteur_separe_requis")
    if m.silence:
        warnings.append("silence_declare_analyses_sans_signal")
    assessments = tuple(_assess(a, request, warnings) for a in p.analyses)
    if any(a.confidence_ceiling_interval[1] < p.min_confidence
           for a in assessments):
        warnings.append("plafond_confiance_sous_seuil_demande")
    statuts = {a.status for a in assessments}
    overall = ("indetermine" if "indetermine" in statuts
               else "degrade" if "degrade" in statuts else "faisable")
    duration_ms = m.duration_s * 1000.0
    if duration_ms < p.window_ms:
        warnings.append("fenetre_plus_longue_que_duree_declaree")
        windows = 1
    else:
        windows = int(math.floor((duration_ms - p.window_ms) / p.hop_ms)) + 1
    nb_segment_analyses = len(SEGMENT_ANALYSES & set(p.analyses))
    brut = nb_segment_analyses * windows
    estimated_max_segments = min(p.max_segments, brut)
    if brut > p.max_segments:
        warnings.append("plafond_segments_atteignable")
    total_ms = windows * sum(COST_MS_PER_WINDOW[a] for a in p.analyses)
    compute = (0.5 * total_ms / 1000.0, 2.0 * total_ms / 1000.0)
    # Déduplication en préservant l'ordre (warnings déterministes).
    warnings = list(dict.fromkeys(warnings))
    return AnalyzePreview(
        preview_id=_preview_id(request), request=request,
        assessments=assessments, overall_status=overall,
        estimated_windows=windows,
        estimated_max_segments=estimated_max_segments,
        compute_interval_s=compute,
        separate_engine_required=request.model.separate_engine_required,
        analysis_performed=False, warnings=tuple(warnings))


def validate_preview_dict(data: Any) -> AnalyzePreview:
    """Relecture sérialisée : recalcul exact, aperçu forgé refusé."""
    if not isinstance(data, dict):
        raise AudioAnalyzeError("type_invalide", "preview doit être un objet")
    if "request" not in data:
        raise AudioAnalyzeError("apercu_manquant", "preview.request manquant")
    recomputed = preview_analyze(validate_request_dict(data["request"]))
    if data != recomputed.to_dict():
        raise AudioAnalyzeError(
            "apercu_incoherent",
            "aperçu différent du recalcul exact (forgé ou retouché) : refus")
    return recomputed


def freeze_plan(request: AnalyzeRequest,
                preview: Optional[AnalyzePreview]) -> FrozenPlan:
    """Fige le plan exact approuvable ; n'effectue aucune analyse."""
    if type(request) is not AnalyzeRequest:
        raise AudioAnalyzeError(
            "type_invalide", "request: AnalyzeRequest exact requis")
    if preview is None:
        raise AudioAnalyzeError("apercu_manquant", "aperçu requis avant plan figé")
    if type(preview) is not AnalyzePreview:
        raise AudioAnalyzeError(
            "type_invalide", "preview: AnalyzePreview exact requis")
    recomputed = preview_analyze(request)
    if preview != recomputed:
        raise AudioAnalyzeError(
            "apercu_incoherent",
            "aperçu différent du recalcul (paramètre/mesure retouché ou forgé)")
    return FrozenPlan(preview_id=recomputed.preview_id, request=request,
                      analysis_performed=False)
