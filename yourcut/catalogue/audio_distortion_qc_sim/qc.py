"""Calcul QC distorsion/écrêtage — verdict et proposition de revue seulement.

Logique pure et exacte : durées en ms entières, proportions en fractions
réduites sérialisées en chaînes, aucun flottant dans la sortie. La sortie
est une *proposition de revue humaine* : ``applied`` vaut toujours
``False``, aucune correction ni suppression n'est effectuée ni demandée.

Sémantique fail-closed du verdict :

- ``non_conforme`` : au moins un segment atteint un seuil d'échec ;
- ``a_revoir`` : au moins un seuil d'avertissement atteint, **ou**
  couverture mesurée incomplète (on ne déclare pas « conforme » ce qui
  n'a pas été mesuré) ;
- ``conforme`` : couverture complète et aucun seuil atteint ;
- ``indetermine`` : aucun segment déclaré.

Un seuil est atteint quand la mesure est ``>=`` au seuil. Les durées
« au-delà » sont des unions d'intervalles : left/right qui se recouvrent
ne sont jamais comptés deux fois.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Iterable, Optional

from .contract import (
    CHANNEL_RANK,
    SCHEMA,
    AudioDistortionQcError,
    DistortionReport,
    DistortionSegment,
    format_rational,
    validate_report_dict,
)

__all__ = ["MAX_REVIEW_SEGMENTS", "MAX_WARNINGS", "evaluate_distortion_qc"]

MAX_WARNINGS = 20
MAX_REVIEW_SEGMENTS = 50

# (métrique, attribut segment, attribut seuil avertissement, attribut échec)
_METRICS = (
    ("peak_dbfs", "peak_dbfs", "peak_warn_dbfs", "peak_fail_dbfs"),
    ("thd_ratio", "thd_ratio", "thd_warn_ratio", "thd_fail_ratio"),
    ("clipped_fraction", "clipped_fraction",
     "clipped_warn_fraction", "clipped_fail_fraction"),
)

_LEVELS = ("conforme", "a_revoir", "non_conforme")


def _union_duration_ms(intervals: Iterable) -> int:
    """Durée exacte de l'union d'intervalles [start, end) en ms entières."""
    total = 0
    cur_start: Optional[int] = None
    cur_end = 0
    for start, end in sorted(intervals):
        if cur_start is None:
            cur_start, cur_end = start, end
        elif start <= cur_end:  # recouvrement ou adjacence : fusion
            cur_end = max(cur_end, end)
        else:
            total += cur_end - cur_start
            cur_start, cur_end = start, end
    if cur_start is not None:
        total += cur_end - cur_start
    return total


def _segment_level(seg: DistortionSegment, thresholds) -> int:
    """0 conforme, 1 a_revoir, 2 non_conforme (seuil atteint si >=)."""
    level = 0
    for _metric, attr, warn_attr, fail_attr in _METRICS:
        value = getattr(seg, attr)
        if value >= getattr(thresholds, fail_attr):
            return 2
        if value >= getattr(thresholds, warn_attr):
            level = 1
    return level


def _proportion(part_ms: int, duration_ms: int) -> str:
    return format_rational(Fraction(part_ms, duration_ms))


def evaluate_distortion_qc(report: Any) -> dict:
    """Évalue un rapport déclaré (dict sérialisé ou DistortionReport).

    Ne mute jamais l'entrée ; deux appels sur la même entrée donnent un
    résultat identique (idempotence). Retourne une proposition de revue,
    jamais appliquée.
    """
    if isinstance(report, dict):
        validated = validate_report_dict(report)
    elif isinstance(report, DistortionReport):
        validated = report
    else:
        raise AudioDistortionQcError(
            "type_invalide",
            f"rapport dict ou DistortionReport attendu, reçu {type(report).__name__}",
        )
    thresholds = validated.thresholds
    segments = validated.segments
    duration_ms = validated.duration_ms
    levels = [_segment_level(seg, thresholds) for seg in segments]

    coverage_union_ms = _union_duration_ms((s.start_ms, s.end_ms) for s in segments)
    # Couverture effective fail-closed : si un canal stéréo est déclaré,
    # l'autre est attendu ; un canal non mesuré ne doit pas être masqué
    # par l'union. couverture_ms = minimum par canal attendu.
    present = {s.channel for s in segments}
    if present & {"left", "right"}:
        expected_channels = ("left", "right")
    elif present == {"mono"}:
        expected_channels = ("mono",)
    else:
        expected_channels = ()
    coverage_by_channel = {
        channel: _union_duration_ms(
            (s.start_ms, s.end_ms) for s in segments if s.channel == channel
        )
        for channel in expected_channels
    }
    coverage_ms = min(coverage_by_channel.values()) if coverage_by_channel else 0
    affected_ms = _union_duration_ms(
        (s.start_ms, s.end_ms) for s, lv in zip(segments, levels) if lv >= 1
    )
    failed_ms = _union_duration_ms(
        (s.start_ms, s.end_ms) for s, lv in zip(segments, levels) if lv == 2
    )

    par_metrique = {}
    for metric, attr, warn_attr, fail_attr in _METRICS:
        warn_ms = _union_duration_ms(
            (s.start_ms, s.end_ms)
            for s in segments
            if getattr(s, attr) >= getattr(thresholds, warn_attr)
        )
        fail_ms = _union_duration_ms(
            (s.start_ms, s.end_ms)
            for s in segments
            if getattr(s, attr) >= getattr(thresholds, fail_attr)
        )
        par_metrique[metric] = {
            "duree_au_dela_avertissement_ms": warn_ms,
            "proportion_au_dela_avertissement": _proportion(warn_ms, duration_ms),
            "duree_au_dela_echec_ms": fail_ms,
            "proportion_au_dela_echec": _proportion(fail_ms, duration_ms),
        }

    if not segments:
        verdict = "indetermine"
    elif any(lv == 2 for lv in levels):
        verdict = "non_conforme"
    elif any(lv == 1 for lv in levels) or coverage_ms < duration_ms:
        verdict = "a_revoir"
    else:
        verdict = "conforme"

    # Pire segment : niveau, puis fraction écrêtée, THD, crête
    # décroissants ; égalité tranchée par le plus tôt (début, canal, id).
    pire = None
    if segments:
        worst_index = min(
            range(len(segments)),
            key=lambda i: (
                -levels[i],
                -segments[i].clipped_fraction,
                -segments[i].thd_ratio,
                -segments[i].peak_dbfs,
                segments[i].start_ms,
                CHANNEL_RANK[segments[i].channel],
                segments[i].segment_id,
            ),
        )
        seg = segments[worst_index]
        pire = {
            "segment_id": seg.segment_id,
            "channel": seg.channel,
            "start_ms": seg.start_ms,
            "end_ms": seg.end_ms,
            "niveau": _LEVELS[levels[worst_index]],
            "peak_dbfs": format_rational(seg.peak_dbfs),
            "thd_ratio": format_rational(seg.thd_ratio),
            "clipped_fraction": format_rational(seg.clipped_fraction),
        }

    pire_par_metrique = {}
    for metric, attr, _warn_attr, _fail_attr in _METRICS:
        if not segments:
            pire_par_metrique[metric] = None
            continue
        seg = min(
            segments,
            key=lambda s: (
                -getattr(s, attr),
                s.start_ms,
                CHANNEL_RANK[s.channel],
                s.segment_id,
            ),
        )
        pire_par_metrique[metric] = {
            "segment_id": seg.segment_id,
            "valeur": format_rational(getattr(seg, attr)),
        }

    # Avertissements bornés : couverture d'abord, puis par segment dans
    # l'ordre déclaré et par métrique dans l'ordre du contrat.
    warnings = []
    if not segments:
        warnings.append({
            "code": "aucun_segment",
            "segment_id": None,
            "metrique": None,
            "valeur": None,
            "seuil": None,
            "niveau": "indetermine",
        })
    elif coverage_ms < duration_ms:
        warnings.append({
            "code": "couverture_partielle",
            "segment_id": None,
            "metrique": None,
            "valeur": _proportion(coverage_ms, duration_ms),
            "seuil": "1",
            "niveau": "a_revoir",
        })
    for seg, lv in zip(segments, levels):
        if lv == 0:
            continue
        for metric, attr, warn_attr, fail_attr in _METRICS:
            value = getattr(seg, attr)
            if value >= getattr(thresholds, fail_attr):
                warnings.append({
                    "code": "seuil_echec_atteint",
                    "segment_id": seg.segment_id,
                    "metrique": metric,
                    "valeur": format_rational(value),
                    "seuil": format_rational(getattr(thresholds, fail_attr)),
                    "niveau": "non_conforme",
                })
            elif value >= getattr(thresholds, warn_attr):
                warnings.append({
                    "code": "seuil_avertissement_atteint",
                    "segment_id": seg.segment_id,
                    "metrique": metric,
                    "valeur": format_rational(value),
                    "seuil": format_rational(getattr(thresholds, warn_attr)),
                    "niveau": "a_revoir",
                })
    # Priorité d'affichage sous troncature : l'avertissement de
    # couverture d'abord, puis les échecs, puis les avertissements —
    # un échec tardif ne doit jamais être noyé par 20 avertissements.
    # Tri stable : l'ordre déclaré est conservé à niveau égal.
    def _warning_rank(warning):
        if warning["code"] in ("aucun_segment", "couverture_partielle"):
            return 0
        return 1 if warning["niveau"] == "non_conforme" else 2

    warnings.sort(key=_warning_rank)
    warnings_total = len(warnings)
    warnings_shown = warnings[:MAX_WARNINGS]

    # Même priorité pour la revue bornée : échecs d'abord, ordre déclaré
    # conservé à niveau égal (tri stable).
    review_pairs = [
        (lv, s.segment_id) for s, lv in zip(segments, levels) if lv >= 1
    ]
    review_pairs.sort(key=lambda pair: -pair[0])
    review_ids = [segment_id for _lv, segment_id in review_pairs]
    review_shown = review_ids[:MAX_REVIEW_SEGMENTS]

    return {
        "schema": SCHEMA,
        "asset_id": validated.asset_id,
        "verdict": verdict,
        "duration_ms": duration_ms,
        "segment_count": len(segments),
        "counts": {
            "conforme": levels.count(0),
            "a_revoir": levels.count(1),
            "non_conforme": levels.count(2),
        },
        "couverture_ms": coverage_ms,
        "couverture_union_ms": coverage_union_ms,
        "couverture_par_canal_ms": coverage_by_channel,
        "proportion_couverture": _proportion(coverage_ms, duration_ms),
        "duree_affectee_ms": affected_ms,
        "proportion_affectee": _proportion(affected_ms, duration_ms),
        "duree_non_conforme_ms": failed_ms,
        "proportion_non_conforme": _proportion(failed_ms, duration_ms),
        "par_metrique": par_metrique,
        "pire_segment": pire,
        "pire_par_metrique": pire_par_metrique,
        "avertissements": warnings_shown,
        "avertissements_total": warnings_total,
        "avertissements_tronques": warnings_total > len(warnings_shown),
        "avertissements_omis": warnings_total - len(warnings_shown),
        "proposition_revue": {
            "type": "revue_humaine",
            "applied": False,
            "auto_correction": False,
            "suppression_automatique": False,
            "segment_ids": review_shown,
            "segment_ids_total": len(review_ids),
            "tronque": len(review_ids) > len(review_shown),
            "omis": len(review_ids) - len(review_shown),
        },
        "units": {
            "duration_ms": "ms",
            "couverture_ms": "ms",
            "duree_affectee_ms": "ms",
            "duree_non_conforme_ms": "ms",
            "peak_dbfs": "dBFS",
            "thd_ratio": "ratio",
            "clipped_fraction": "fraction",
            "proportion": "fraction de duration_ms",
        },
    }
