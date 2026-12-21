"""Aperçu échantillons du contrat automation — évaluation exacte, aucun DSP.

``preview_samples`` évalue les lanes volume/pan aux positions
d'échantillon demandées (temps exact ``index / sample_rate_hz``,
interpolation linéaire ou hold en ``Fraction``) et rapporte les gains
effectifs gauche/droit selon la loi de balance linéaire explicite
ci-dessous. Aucun signal n'est lu, multiplié ni écrit :
``processing_performed`` vaut toujours ``False``.

Loi pan (balance linéaire, rationnelle) : pan <= 0 => gauche = 1,
droite = 1 + pan ; pan >= 0 => gauche = 1 - pan, droite = 1. Ce
n'est pas une loi à puissance constante (qui exigerait des racines
carrées, donc des irrationnels) : l'écart est signalé dans
``warnings`` et reste à trancher par le moteur réel.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Optional, Tuple

from .contract import (
    AutomationError, AutomationLane, MAX_PAN, MAX_VOLUME_GAIN, MIN_PAN,
    MIN_VOLUME_GAIN, MixAutomationPlan, parse_rational, plan_digest,
    rational_to_str,
)

__all__ = [
    "AutomationPreview", "SamplePreview", "balance_gains", "evaluate_lane",
    "preview_samples", "validate_preview_dict", "verify_preview",
]

MIN_SAMPLE_RATE_HZ, MAX_SAMPLE_RATE_HZ = 8_000, 192_000
MIN_PREVIEW_COUNT, MAX_PREVIEW_COUNT = 1, 10_000
MAX_STRIDE = 1_000_000
REGIONS = ("before_first", "within", "after_last", "absent")
PAN_LAW = "balance_linear"
# Les rationnels produits par interpolation peuvent avoir de plus gros
# dénominateurs que les entrées ; la relecture d'un aperçu les accepte
# dans une borne large mais finie (anti-DoS).
_PREVIEW_MAX_DENOMINATOR = 10 ** 18
_PREVIEW_MAX_NUMERATOR = 10 ** 18
_PREVIEW_MAX_DIGITS = 30
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

PREVIEW_UNITS = {
    "time_s": "s",
    "volume_gain": "linear_gain",
    "pan": "pan_-1_to_1",
    "left_gain": "linear_gain",
    "right_gain": "linear_gain",
    "sample_rate_hz": "Hz",
}

_ALLOWED_WARNINGS = frozenset({
    "volume_lane_absent_unity_gain",
    "pan_lane_absent_center",
    "hold_discontinuity_volume",
    "hold_discontinuity_pan",
    "endpoint_hold_before_first_point",
    "endpoint_hold_after_last_point",
    "balance_linear_pan_law_not_constant_power",
    "mono_left_right_mirror",
    "sampled_extrema_not_curve_extrema",
    "sampled_gain_above_unity_clipping_not_modeled",
})


def _strict_int(name: str, value: Any, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AutomationError(
            "type_invalide",
            f"{name}: entier strict requis, reçu {type(value).__name__}")
    if value < lo or value > hi:
        raise AutomationError("hors_bornes",
                              f"{name}={value} hors [{lo}, {hi}] (aucun clamp)")
    return value


def balance_gains(pan: Fraction) -> Tuple[Fraction, Fraction]:
    """Facteurs (gauche, droite) de balance linéaire pour un pan exact."""
    pan = parse_rational("pan", pan, MIN_PAN, MAX_PAN, "pan",
                         max_denominator=_PREVIEW_MAX_DENOMINATOR,
                         max_numerator=_PREVIEW_MAX_NUMERATOR,
                         max_digits=_PREVIEW_MAX_DIGITS)
    if pan <= 0:
        return Fraction(1), Fraction(1) + pan
    return Fraction(1) - pan, Fraction(1)


def evaluate_lane(lane: AutomationLane, time_s: Fraction) -> Tuple[Fraction, str]:
    """Valeur exacte de la lane à ``time_s`` + région d'évaluation.

    Avant le premier point / après le dernier : valeur d'extrémité
    maintenue (jamais d'extrapolation de pente), région rapportée.
    """
    if not isinstance(lane, AutomationLane):
        raise AutomationError("type_invalide", "lane: AutomationLane requise")
    t = parse_rational("time_s", time_s, Fraction(0), Fraction(86_400), "s",
                       max_denominator=_PREVIEW_MAX_DENOMINATOR,
                       max_numerator=_PREVIEW_MAX_NUMERATOR,
                       max_digits=_PREVIEW_MAX_DIGITS)
    return _evaluate(lane.points, [p.time_s for p in lane.points],
                     lane.interpolation, t)


def _evaluate(points, times, interpolation, t):
    if t < points[0].time_s:
        return points[0].value, "before_first"
    if t > points[-1].time_s:
        return points[-1].value, "after_last"
    idx = bisect.bisect_right(times, t) - 1
    if points[idx].time_s == t or idx == len(points) - 1:
        return points[idx].value, "within"
    a, b = points[idx], points[idx + 1]
    if interpolation == "hold":
        return a.value, "within"
    ratio = (t - a.time_s) / (b.time_s - a.time_s)
    return a.value + (b.value - a.value) * ratio, "within"


@dataclass(frozen=True)
class SamplePreview:
    """Gains effectifs exacts à une position d'échantillon (aperçu seul)."""

    sample_index: int
    time_s: Fraction
    volume_gain: Fraction
    pan: Fraction
    left_gain: Fraction
    right_gain: Fraction
    volume_region: str
    pan_region: str

    def __post_init__(self) -> None:
        _strict_int("sample_index", self.sample_index, 0, 10 ** 12)
        for name, value, lo, hi in (
                ("time_s", self.time_s, Fraction(0), Fraction(86_400)),
                ("volume_gain", self.volume_gain, MIN_VOLUME_GAIN, MAX_VOLUME_GAIN),
                ("pan", self.pan, MIN_PAN, MAX_PAN),
                ("left_gain", self.left_gain, Fraction(0), MAX_VOLUME_GAIN),
                ("right_gain", self.right_gain, Fraction(0), MAX_VOLUME_GAIN)):
            object.__setattr__(self, name, parse_rational(
                name, value, lo, hi, "rationnel",
                max_denominator=_PREVIEW_MAX_DENOMINATOR,
                max_numerator=_PREVIEW_MAX_NUMERATOR,
                max_digits=_PREVIEW_MAX_DIGITS))
        for name, region in (("volume_region", self.volume_region),
                             ("pan_region", self.pan_region)):
            if region not in REGIONS:
                raise AutomationError("region_invalide",
                                      f"{name} {region!r} hors {REGIONS}")
        left_factor, right_factor = balance_gains(self.pan)
        if self.left_gain != self.volume_gain * left_factor or \
                self.right_gain != self.volume_gain * right_factor:
            raise AutomationError(
                "apercu_incoherent",
                "left/right_gain incohérents avec volume_gain × balance(pan)")

    def to_dict(self) -> dict:
        return {
            "sample_index": self.sample_index,
            "time_s": rational_to_str(self.time_s),
            "volume_gain": rational_to_str(self.volume_gain),
            "pan": rational_to_str(self.pan),
            "left_gain": rational_to_str(self.left_gain),
            "right_gain": rational_to_str(self.right_gain),
            "volume_region": self.volume_region,
            "pan_region": self.pan_region,
        }


@dataclass(frozen=True)
class AutomationPreview:
    """Aperçu échantillonné lié au plan exact par ``plan_digest``."""

    plan_digest: str
    channels: int
    sample_rate_hz: int
    start_sample: int
    stride: int
    volume_lane_present: bool
    pan_lane_present: bool
    samples: Tuple[SamplePreview, ...]
    sampled_min_volume_gain: Fraction
    sampled_max_volume_gain: Fraction
    sampled_min_pan: Fraction
    sampled_max_pan: Fraction
    sampled_max_left_gain: Fraction
    sampled_max_right_gain: Fraction
    endpoint_hold_count: int
    warnings: Tuple[str, ...]
    pan_law: str = PAN_LAW
    processing_performed: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.plan_digest, str) or \
                not _DIGEST_RE.match(self.plan_digest):
            raise AutomationError("digest_invalide",
                                  "plan_digest: SHA-256 hexadécimal requis")
        if isinstance(self.channels, bool) or self.channels not in (1, 2):
            raise AutomationError("canaux_invalides",
                                  f"channels: (1, 2) requis, reçu {self.channels!r}")
        _strict_int("sample_rate_hz", self.sample_rate_hz,
                    MIN_SAMPLE_RATE_HZ, MAX_SAMPLE_RATE_HZ)
        _strict_int("start_sample", self.start_sample, 0, 10 ** 12)
        _strict_int("stride", self.stride, 1, MAX_STRIDE)
        for name, flag in (("volume_lane_present", self.volume_lane_present),
                           ("pan_lane_present", self.pan_lane_present)):
            if type(flag) is not bool:
                raise AutomationError("type_invalide",
                                      f"{name}: booléen strict requis")
        if not self.volume_lane_present and not self.pan_lane_present:
            raise AutomationError("aucune_automation",
                                  "aperçu sans lane volume ni pan refusé")
        if self.pan_lane_present and self.channels == 1:
            raise AutomationError("pan_mono_refuse",
                                  "aperçu pan sur mono refusé")
        if self.pan_law != PAN_LAW:
            raise AutomationError("loi_pan_invalide",
                                  f"pan_law {self.pan_law!r} != {PAN_LAW!r}")
        if self.processing_performed is not False:
            raise AutomationError(
                "traitement_interdit",
                "processing_performed doit valoir False (prototype pur, "
                "aucun traitement réel)")
        if isinstance(self.samples, (str, bytes, dict)) or \
                not isinstance(self.samples, (tuple, list)):
            raise AutomationError("type_invalide",
                                  "samples: tuple/liste de SamplePreview requis")
        samples = tuple(self.samples)
        if not MIN_PREVIEW_COUNT <= len(samples) <= MAX_PREVIEW_COUNT:
            raise AutomationError(
                "nombre_echantillons_invalide",
                f"samples: {len(samples)} hors "
                f"[{MIN_PREVIEW_COUNT}, {MAX_PREVIEW_COUNT}]")
        for i, sample in enumerate(samples):
            if not isinstance(sample, SamplePreview):
                raise AutomationError("type_invalide",
                                      "samples: SamplePreview requis")
            expected_index = self.start_sample + i * self.stride
            if sample.sample_index != expected_index:
                raise AutomationError(
                    "apercu_incoherent",
                    f"samples[{i}].sample_index={sample.sample_index} != "
                    f"{expected_index} (progression start/stride rompue)")
            if sample.time_s != Fraction(sample.sample_index,
                                          self.sample_rate_hz):
                raise AutomationError(
                    "apercu_incoherent",
                    f"samples[{i}].time_s != sample_index/sample_rate_hz")
            if (sample.volume_region == "absent") == self.volume_lane_present or \
                    (sample.pan_region == "absent") == self.pan_lane_present:
                raise AutomationError(
                    "apercu_incoherent",
                    f"samples[{i}]: régions incohérentes avec les lanes "
                    f"déclarées présentes/absentes")
            if not self.volume_lane_present and sample.volume_gain != 1:
                raise AutomationError("apercu_incoherent",
                                      "lane volume absente mais gain != 1")
            if not self.pan_lane_present and sample.pan != 0:
                raise AutomationError("apercu_incoherent",
                                      "lane pan absente mais pan != 0")
        object.__setattr__(self, "samples", samples)
        expected_stats = {
            "sampled_min_volume_gain": min(s.volume_gain for s in samples),
            "sampled_max_volume_gain": max(s.volume_gain for s in samples),
            "sampled_min_pan": min(s.pan for s in samples),
            "sampled_max_pan": max(s.pan for s in samples),
            "sampled_max_left_gain": max(s.left_gain for s in samples),
            "sampled_max_right_gain": max(s.right_gain for s in samples),
        }
        for name, expected in expected_stats.items():
            actual = parse_rational(
                name, getattr(self, name), Fraction(-1), MAX_VOLUME_GAIN,
                "rationnel", max_denominator=_PREVIEW_MAX_DENOMINATOR,
                max_numerator=_PREVIEW_MAX_NUMERATOR,
                max_digits=_PREVIEW_MAX_DIGITS)
            object.__setattr__(self, name, actual)
            if actual != expected:
                raise AutomationError(
                    "apercu_incoherent",
                    f"{name}={actual} != valeur recalculée {expected} "
                    f"(statistique forgée refusée)")
        expected_holds = sum(
            1 for s in samples
            if s.volume_region in ("before_first", "after_last")
            or s.pan_region in ("before_first", "after_last"))
        _strict_int("endpoint_hold_count", self.endpoint_hold_count,
                    0, MAX_PREVIEW_COUNT)
        if self.endpoint_hold_count != expected_holds:
            raise AutomationError(
                "apercu_incoherent",
                f"endpoint_hold_count={self.endpoint_hold_count} != "
                f"{expected_holds} recalculé")
        if isinstance(self.warnings, (str, bytes, dict)) or \
                not isinstance(self.warnings, (tuple, list)):
            raise AutomationError("type_invalide", "warnings: tuple requis")
        warnings = tuple(self.warnings)
        if len(set(warnings)) != len(warnings) or \
                not set(warnings) <= _ALLOWED_WARNINGS:
            raise AutomationError("warnings_invalides",
                                  f"warnings hors ensemble autorisé ou en "
                                  f"double : {warnings!r}")
        object.__setattr__(self, "warnings", warnings)

    def to_dict(self) -> dict:
        return {
            "plan_digest": self.plan_digest,
            "channels": self.channels,
            "sample_rate_hz": self.sample_rate_hz,
            "start_sample": self.start_sample,
            "stride": self.stride,
            "volume_lane_present": self.volume_lane_present,
            "pan_lane_present": self.pan_lane_present,
            "samples": [s.to_dict() for s in self.samples],
            "sampled_min_volume_gain": rational_to_str(self.sampled_min_volume_gain),
            "sampled_max_volume_gain": rational_to_str(self.sampled_max_volume_gain),
            "sampled_min_pan": rational_to_str(self.sampled_min_pan),
            "sampled_max_pan": rational_to_str(self.sampled_max_pan),
            "sampled_max_left_gain": rational_to_str(self.sampled_max_left_gain),
            "sampled_max_right_gain": rational_to_str(self.sampled_max_right_gain),
            "endpoint_hold_count": self.endpoint_hold_count,
            "warnings": list(self.warnings),
            "pan_law": self.pan_law,
            "processing_performed": self.processing_performed,
            "units": dict(PREVIEW_UNITS),
        }


def preview_samples(plan: MixAutomationPlan, sample_rate_hz: int,
                    start_sample: int = 0, count: int = 1,
                    stride: int = 1) -> AutomationPreview:
    """Évalue le plan aux échantillons demandés, exactement, sans DSP.

    Le dernier échantillon demandé doit tomber dans la durée du plan ;
    au-delà, refus explicite (aucun clamp, aucune extension silencieuse).
    """
    if not isinstance(plan, MixAutomationPlan):
        raise AutomationError("type_invalide", "plan: MixAutomationPlan requis")
    rate = _strict_int("sample_rate_hz", sample_rate_hz,
                       MIN_SAMPLE_RATE_HZ, MAX_SAMPLE_RATE_HZ)
    start = _strict_int("start_sample", start_sample, 0, 10 ** 12)
    n = _strict_int("count", count, MIN_PREVIEW_COUNT, MAX_PREVIEW_COUNT)
    step = _strict_int("stride", stride, 1, MAX_STRIDE)
    last_index = start + (n - 1) * step
    if Fraction(last_index, rate) > plan.duration_s:
        raise AutomationError(
            "apercu_hors_duree",
            f"dernier échantillon {last_index} à {Fraction(last_index, rate)} s "
            f"au-delà de duration_s={plan.duration_s} s (aucun clamp)")

    vol_times = ([p.time_s for p in plan.volume_lane.points]
                 if plan.volume_lane is not None else None)
    pan_times = ([p.time_s for p in plan.pan_lane.points]
                 if plan.pan_lane is not None else None)
    samples = []
    for i in range(n):
        index = start + i * step
        t = Fraction(index, rate)
        if plan.volume_lane is not None:
            volume, volume_region = _evaluate(
                plan.volume_lane.points, vol_times,
                plan.volume_lane.interpolation, t)
        else:
            volume, volume_region = Fraction(1), "absent"
        if plan.pan_lane is not None:
            pan, pan_region = _evaluate(
                plan.pan_lane.points, pan_times,
                plan.pan_lane.interpolation, t)
        else:
            pan, pan_region = Fraction(0), "absent"
        left_factor, right_factor = balance_gains(pan)
        samples.append(SamplePreview(
            sample_index=index, time_s=t, volume_gain=volume, pan=pan,
            left_gain=volume * left_factor, right_gain=volume * right_factor,
            volume_region=volume_region, pan_region=pan_region))
    samples_t = tuple(samples)

    warnings = []
    if plan.volume_lane is None:
        warnings.append("volume_lane_absent_unity_gain")
    if plan.pan_lane is None:
        warnings.append("pan_lane_absent_center")
    if plan.volume_lane is not None and plan.volume_lane.has_hold_discontinuity:
        warnings.append("hold_discontinuity_volume")
    if plan.pan_lane is not None and plan.pan_lane.has_hold_discontinuity:
        warnings.append("hold_discontinuity_pan")
    if any(s.volume_region == "before_first" or s.pan_region == "before_first"
           for s in samples_t):
        warnings.append("endpoint_hold_before_first_point")
    if any(s.volume_region == "after_last" or s.pan_region == "after_last"
           for s in samples_t):
        warnings.append("endpoint_hold_after_last_point")
    if plan.pan_lane is not None:
        warnings.append("balance_linear_pan_law_not_constant_power")
    if plan.channels == 1:
        warnings.append("mono_left_right_mirror")
    if max(max(s.left_gain, s.right_gain) for s in samples_t) > 1:
        warnings.append("sampled_gain_above_unity_clipping_not_modeled")
    warnings.append("sampled_extrema_not_curve_extrema")

    return AutomationPreview(
        plan_digest=plan_digest(plan), channels=plan.channels,
        sample_rate_hz=rate, start_sample=start, stride=step,
        volume_lane_present=plan.volume_lane is not None,
        pan_lane_present=plan.pan_lane is not None,
        samples=samples_t,
        sampled_min_volume_gain=min(s.volume_gain for s in samples_t),
        sampled_max_volume_gain=max(s.volume_gain for s in samples_t),
        sampled_min_pan=min(s.pan for s in samples_t),
        sampled_max_pan=max(s.pan for s in samples_t),
        sampled_max_left_gain=max(s.left_gain for s in samples_t),
        sampled_max_right_gain=max(s.right_gain for s in samples_t),
        endpoint_hold_count=sum(
            1 for s in samples_t
            if s.volume_region in ("before_first", "after_last")
            or s.pan_region in ("before_first", "after_last")),
        warnings=tuple(warnings))


def verify_preview(plan: MixAutomationPlan,
                   preview: AutomationPreview) -> AutomationPreview:
    """Refuse tout aperçu qui n'est pas exactement celui du plan fourni.

    Recalcule l'aperçu depuis le plan (mêmes rate/start/count/stride) et
    compare la sérialisation complète : un aperçu retouché, forgé ou
    issu d'un autre plan est refusé, jamais accepté sur son seul digest.
    """
    if not isinstance(preview, AutomationPreview):
        raise AutomationError("type_invalide",
                              "preview: AutomationPreview requis")
    recomputed = preview_samples(plan, preview.sample_rate_hz,
                                 preview.start_sample, len(preview.samples),
                                 preview.stride)
    if recomputed.to_dict() != preview.to_dict():
        raise AutomationError(
            "apercu_non_conforme",
            "aperçu différent de celui recalculé depuis le plan exact "
            "(retouche, forge ou autre plan refusés)")
    return preview


def validate_preview_dict(d: Any) -> AutomationPreview:
    """Relit un aperçu sérialisé : champs/unités exacts, cohérences revérifiées."""
    if not isinstance(d, dict):
        raise AutomationError("type_invalide", "preview: objet dict requis")
    expected = {
        "plan_digest", "channels", "sample_rate_hz", "start_sample", "stride",
        "volume_lane_present", "pan_lane_present", "samples",
        "sampled_min_volume_gain", "sampled_max_volume_gain",
        "sampled_min_pan", "sampled_max_pan", "sampled_max_left_gain",
        "sampled_max_right_gain", "endpoint_hold_count", "warnings",
        "pan_law", "processing_performed", "units",
    }
    if set(d) != expected:
        raise AutomationError(
            "champs_invalides",
            f"preview: champs {sorted(set(d) ^ expected)} en trop/manquant "
            f"(fail-closed)")
    if d["units"] != PREVIEW_UNITS:
        raise AutomationError("unites_invalides",
                              f"units: {PREVIEW_UNITS} requis, reçu {d['units']!r}")
    if not isinstance(d["samples"], list) or not isinstance(d["warnings"], list):
        raise AutomationError("type_invalide",
                              "samples/warnings: listes requises")
    samples = []
    for i, raw in enumerate(d["samples"]):
        if not isinstance(raw, dict) or set(raw) != {
                "sample_index", "time_s", "volume_gain", "pan", "left_gain",
                "right_gain", "volume_region", "pan_region"}:
            raise AutomationError("champs_invalides",
                                  f"samples[{i}]: champs exacts requis")
        samples.append(SamplePreview(
            sample_index=raw["sample_index"], time_s=raw["time_s"],
            volume_gain=raw["volume_gain"], pan=raw["pan"],
            left_gain=raw["left_gain"], right_gain=raw["right_gain"],
            volume_region=raw["volume_region"], pan_region=raw["pan_region"]))
    preview = AutomationPreview(
        plan_digest=d["plan_digest"], channels=d["channels"],
        sample_rate_hz=d["sample_rate_hz"], start_sample=d["start_sample"],
        stride=d["stride"], volume_lane_present=d["volume_lane_present"],
        pan_lane_present=d["pan_lane_present"], samples=tuple(samples),
        sampled_min_volume_gain=d["sampled_min_volume_gain"],
        sampled_max_volume_gain=d["sampled_max_volume_gain"],
        sampled_min_pan=d["sampled_min_pan"],
        sampled_max_pan=d["sampled_max_pan"],
        sampled_max_left_gain=d["sampled_max_left_gain"],
        sampled_max_right_gain=d["sampled_max_right_gain"],
        endpoint_hold_count=d["endpoint_hold_count"],
        warnings=tuple(d["warnings"]), pan_law=d["pan_law"],
        processing_performed=d["processing_performed"])
    if preview.to_dict() != d:
        raise AutomationError(
            "apercu_non_canonique",
            "aperçu: sérialisation non canonique refusée (rationnels "
            "réduits 'p/q' requis)")
    return preview
