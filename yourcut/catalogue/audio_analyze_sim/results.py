"""Validation d'un résultat d'analyse *déclaré* (pur, aucune analyse).

Le futur moteur (séparé, hors prototype) rendra segments et métriques ;
ce module fixe dès maintenant la forme exacte acceptée et refuse tout
le reste, fail-closed : segment hors durée, chevauchement dans une
même analyse, silence chevauchant parole/musique/locuteur, confiance
sous le seuil demandé, métrique d'une analyse non demandée, étiquette
libre (un nom de locuteur est refusé : ``locuteur_1``..``locuteur_32``
seulement). Valider la forme ne prouve pas le contenu :
``provenance`` vaut toujours ``declaree_non_verifiee`` et
``analysis_performed_by_prototype`` toujours ``False``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from .contract import (
    LABELS_SEGMENTS, MEASURE_FLOOR_DBFS, SEGMENT_ANALYSES, TONALITES,
    AnalyzeRequest, AudioAnalyzeError, _bool, _int, _num,
    validate_asset_id,
)

__all__ = ["AnalysisResult", "ResultMetrics", "ResultSegment",
           "validate_result_dict"]

_LOCUTEUR_RE = re.compile(r"^locuteur_([1-9]|[12][0-9]|3[0-2])$")
_EPS = 1e-9

# Métrique -> analyse qui l'autorise (sinon elle doit rester None).
_METRIC_ANALYSIS = {
    "integrated_lufs": "loudness",
    "true_peak_dbtp": "cretes_clipping",
    "clipping_ratio": "cretes_clipping",
    "tempo_bpm": "tempo_battements",
    "tonalite": "tonalite",
    "noise_floor_dbfs": "bruit_fond",
    "nb_locuteurs": "locuteurs",
}


@dataclass(frozen=True)
class ResultSegment:
    analysis: str
    label: str
    start_s: float
    end_s: float
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {"analysis": self.analysis, "label": self.label,
                "start_s": self.start_s, "end_s": self.end_s,
                "confidence": self.confidence}


@dataclass(frozen=True)
class ResultMetrics:
    integrated_lufs: Optional[float] = None
    true_peak_dbtp: Optional[float] = None
    clipping_ratio: Optional[float] = None
    tempo_bpm: Optional[float] = None
    tonalite: Optional[str] = None
    noise_floor_dbfs: Optional[float] = None
    nb_locuteurs: Optional[int] = None

    UNITS = {"integrated_lufs": "LUFS", "true_peak_dbtp": "dBTP",
             "clipping_ratio": "ratio", "tempo_bpm": "bpm",
             "noise_floor_dbfs": "dBFS"}

    def __post_init__(self) -> None:
        bornes = {"integrated_lufs": (-70.0, 0.0, "LUFS"),
                  "true_peak_dbtp": (MEASURE_FLOOR_DBFS, 6.0, "dBTP"),
                  "clipping_ratio": (0.0, 1.0, "ratio"),
                  "tempo_bpm": (30.0, 300.0, "bpm"),
                  "noise_floor_dbfs": (MEASURE_FLOOR_DBFS, 0.0, "dBFS")}
        for name, (lo, hi, unit) in bornes.items():
            v = getattr(self, name)
            if v is not None:
                object.__setattr__(self, name, _num(name, v, lo, hi, unit))
        if self.tonalite is not None and (not isinstance(self.tonalite, str)
                                          or self.tonalite not in TONALITES):
            raise AudioAnalyzeError(
                "type_invalide",
                f"tonalite={self.tonalite!r} refusée, attendu ex. 'C_majeur'")
        if self.nb_locuteurs is not None:
            _int("nb_locuteurs", self.nb_locuteurs, 1, 32, "locuteurs")

    def to_dict(self) -> dict[str, Any]:
        data = {name: getattr(self, name) for name in _METRIC_ANALYSIS}
        data["units"] = dict(self.UNITS)
        return data

    @classmethod
    def from_dict(cls, data: Any) -> "ResultMetrics":
        if not isinstance(data, dict):
            raise AudioAnalyzeError("type_invalide", "metrics doit être un objet")
        data = dict(data)
        if "units" in data:
            if data.pop("units") != cls.UNITS:
                raise AudioAnalyzeError(
                    "champs_invalides", "metrics.units différent du contrat : refus")
        if set(data) != set(_METRIC_ANALYSIS):
            raise AudioAnalyzeError(
                "champs_invalides",
                f"metrics : champs {sorted(data)} != {sorted(_METRIC_ANALYSIS)}")
        return cls(**data)


@dataclass(frozen=True)
class AnalysisResult:
    """Résultat déclaré validé en forme seulement, jamais produit ici."""

    asset_id: str
    segments: Tuple[ResultSegment, ...]
    metrics: ResultMetrics
    provenance: str = "declaree_non_verifiee"
    analysis_performed_by_prototype: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id,
                "segments": [s.to_dict() for s in self.segments],
                "metrics": self.metrics.to_dict(),
                "provenance": self.provenance,
                "analysis_performed_by_prototype":
                    self.analysis_performed_by_prototype,
                "units": {"start_s": "s", "end_s": "s",
                          "confidence": "ratio"}}


def _segment_from(data: Any) -> ResultSegment:
    if not isinstance(data, dict) or set(data) != {
            "analysis", "label", "start_s", "end_s", "confidence"}:
        raise AudioAnalyzeError(
            "champs_invalides",
            "segment : champs exacts analysis/label/start_s/end_s/confidence")
    if not isinstance(data["analysis"], str) or \
            not isinstance(data["label"], str):
        raise AudioAnalyzeError(
            "type_invalide", "segment.analysis/label doivent être des chaînes")
    return ResultSegment(
        analysis=data["analysis"], label=data["label"],
        start_s=_num("start_s", data["start_s"], 0.0, 86400.0, "s"),
        end_s=_num("end_s", data["end_s"], 0.0, 86400.0, "s"),
        confidence=_num("confidence", data["confidence"], 0.0, 1.0, "ratio"))


def validate_result_dict(request: AnalyzeRequest, data: Any) -> AnalysisResult:
    """Refuse tout résultat déclaré incohérent avec la demande exacte."""
    if type(request) is not AnalyzeRequest:
        raise AudioAnalyzeError(
            "type_invalide", "request: AnalyzeRequest exact requis")
    if not isinstance(data, dict):
        raise AudioAnalyzeError("type_invalide", "result doit être un objet")
    data = dict(data)
    if "units" in data:
        if data.pop("units") != {"start_s": "s", "end_s": "s",
                                 "confidence": "ratio"}:
            raise AudioAnalyzeError(
                "champs_invalides", "result.units différent du contrat : refus")
    expected = {"asset_id", "segments", "metrics", "provenance",
                "analysis_performed_by_prototype"}
    if set(data) != expected:
        raise AudioAnalyzeError(
            "champs_invalides",
            f"result : champs {sorted(data)} != {sorted(expected)}")
    validate_asset_id(data["asset_id"])
    if data["asset_id"] != request.asset_id:
        raise AudioAnalyzeError(
            "resultat_incoherent", "result.asset_id != demande : autre asset")
    if data["provenance"] != "declaree_non_verifiee":
        raise AudioAnalyzeError(
            "resultat_incoherent",
            "provenance doit valoir 'declaree_non_verifiee' (forme validée, "
            "contenu jamais prouvé par ce prototype)")
    _bool("analysis_performed_by_prototype",
          data["analysis_performed_by_prototype"])
    if data["analysis_performed_by_prototype"] is not False:
        raise AudioAnalyzeError(
            "resultat_incoherent",
            "ce prototype n'effectue aucune analyse : True refusé")
    if not isinstance(data["segments"], list):
        raise AudioAnalyzeError("type_invalide", "segments doit être une liste")
    p, m = request.params, request.measurements
    if len(data["segments"]) > p.max_segments:
        raise AudioAnalyzeError(
            "resultat_incoherent",
            f"{len(data['segments'])} segments > "
            f"max_segments={p.max_segments} : refus avant parsing")
    segments = tuple(_segment_from(s) for s in data["segments"])
    metrics = ResultMetrics.from_dict(data["metrics"])
    for name, analyse in _METRIC_ANALYSIS.items():
        if getattr(metrics, name) is not None and analyse not in p.analyses:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"métrique {name} rendue sans analyse {analyse} demandée : refus")
    min_duree_s = p.min_segment_ms / 1000.0
    for seg in segments:
        if seg.analysis not in SEGMENT_ANALYSES:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"segments interdits pour {seg.analysis!r} (métriques seulement)")
        if seg.analysis not in p.analyses:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"segment {seg.analysis!r} non demandé : refus")
        if seg.analysis == "locuteurs":
            if not _LOCUTEUR_RE.match(seg.label):
                raise AudioAnalyzeError(
                    "resultat_incoherent",
                    f"label locuteur {seg.label!r} refusé : locuteur_1..32 "
                    "seulement, jamais un nom")
        elif seg.label not in LABELS_SEGMENTS[seg.analysis]:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"label {seg.label!r} hors {sorted(LABELS_SEGMENTS[seg.analysis])}")
        if seg.end_s <= seg.start_s or seg.end_s > m.duration_s + _EPS:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"segment [{seg.start_s}, {seg.end_s}] s hors durée "
                f"déclarée {m.duration_s} s ou vide : refus")
        if seg.end_s - seg.start_s < min_duree_s - _EPS:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"segment de {seg.end_s - seg.start_s} s < min_segment "
                f"{min_duree_s} s : refus")
        if seg.confidence < p.min_confidence:
            raise AudioAnalyzeError(
                "resultat_incoherent",
                f"confiance {seg.confidence} < seuil demandé "
                f"{p.min_confidence} : refus")
    for analyse in SEGMENT_ANALYSES:
        propres = sorted((s for s in segments if s.analysis == analyse),
                         key=lambda s: (s.start_s, s.end_s))
        for avant, apres in zip(propres, propres[1:]):
            if apres.start_s < avant.end_s - _EPS:
                raise AudioAnalyzeError(
                    "resultat_incoherent",
                    f"segments {analyse} chevauchants : refus")
    silences = [s for s in segments if s.analysis == "silences"]
    for seg in segments:
        if seg.analysis == "silences":
            continue
        for sil in silences:
            if seg.start_s < sil.end_s - _EPS and \
                    sil.start_s < seg.end_s - _EPS:
                raise AudioAnalyzeError(
                    "resultat_incoherent",
                    "segment parole/musique/locuteur chevauchant un silence "
                    "déclaré : refus")
    labels_locuteurs = {s.label for s in segments
                        if s.analysis == "locuteurs"}
    if bool(labels_locuteurs) != (metrics.nb_locuteurs is not None):
        raise AudioAnalyzeError(
            "resultat_incoherent",
            "nb_locuteurs et segments locuteurs doivent aller ensemble "
            "(ou être tous deux absents = indéterminé)")
    if labels_locuteurs and labels_locuteurs != {
            f"locuteur_{i}" for i in range(1, metrics.nb_locuteurs + 1)}:
        raise AudioAnalyzeError(
            "resultat_incoherent",
            f"étiquettes {sorted(labels_locuteurs)} != locuteur_1.."
            f"{metrics.nb_locuteurs} (numérotation sans trou requise)")
    return AnalysisResult(asset_id=data["asset_id"], segments=segments,
                          metrics=metrics)
