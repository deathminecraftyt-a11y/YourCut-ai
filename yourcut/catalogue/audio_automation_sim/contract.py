"""Contrat mélange audio automation IA — types, bornes, validation (pur).

Prototype catalogue 1320 (lignes 500 Automation du volume / 501
Automation du panoramique / 502 Keyframes audio) : aucune E/S, aucun
échantillon audio, aucun traitement réel, aucun branchement
moteur/UI/MCP. Il fixe le contrat que l'IA (comme l'humain) doit
respecter pour proposer des points d'automation volume/pan, et
``preview.py`` en déduit un aperçu exact aux positions d'échantillon
demandées, sans jamais appliquer le gain à un signal.

Rationnels exacts : temps (secondes), gain volume (linéaire) et pan
sont des ``fractions.Fraction`` bornés. Un ``float`` est refusé
(représentation binaire inexacte : 0.1 n'est pas 1/10) ; l'appelant
fournit un ``int``, une ``Fraction`` ou une chaîne exacte ``"p/q"`` /
décimale ``"0.1"``. Fail-closed, sans exception silencieuse : hors
bornes, booléen déguisé en nombre, texte libre, champ inconnu/manquant,
unité fausse, points non triés ou en double => ``AutomationError``
typée (code stable). Rien n'est clampé, trié ni corrigé en silence.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Optional, Tuple

__all__ = [
    "AutomationError", "AutomationLane", "AutomationPoint",
    "MixAutomationPlan", "canonical_plan_json", "parse_rational",
    "plan_digest", "rational_to_str", "validate_plan_dict",
    "validate_track_id",
]

# --- Bornes (toute sortie = refus, jamais clamp) -----------------------
MIN_VOLUME_GAIN, MAX_VOLUME_GAIN = Fraction(0), Fraction(4)   # linéaire
MIN_PAN, MAX_PAN = Fraction(-1), Fraction(1)                  # -1 G, +1 D
MAX_DURATION_S = Fraction(86_400)                             # 24 h
MIN_POINTS, MAX_POINTS = 1, 1_024                             # par lane
LANE_KINDS = ("volume", "pan")
INTERPOLATIONS = ("linear", "hold")
CHANNELS_ALLOWED = (1, 2)
# Complexité rationnelle d'entrée bornée (anti-DoS gros entiers) : après
# réduction, dénominateur et numérateur restent petits. Les rationnels
# *produits* par l'interpolation peuvent dépasser ces bornes ; ils ne
# sont jamais réacceptés comme points d'entrée.
MAX_INPUT_DENOMINATOR = 1_000_000
MAX_INPUT_NUMERATOR = 10 ** 12
MAX_INPUT_DIGITS = 12

TRACK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_RATIONAL_STR_RE = re.compile(r"^-?\d{1,12}(?:/\d{1,12})?$")
_DECIMAL_STR_RE = re.compile(r"^-?\d{1,9}(?:\.\d{1,9})?$")

PLAN_UNITS = {
    "duration_s": "s",
    "time_s": "s",
    "volume_value": "linear_gain",
    "pan_value": "pan_-1_to_1",
}


class AutomationError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_complexity(name: str, value: Fraction,
                      max_denominator: int, max_numerator: int) -> Fraction:
    if value.denominator > max_denominator or abs(value.numerator) > max_numerator:
        raise AutomationError(
            "rationnel_trop_complexe",
            f"{name}: rationnel trop complexe refusé "
            f"(dénominateur <= {max_denominator}, |numérateur| <= {max_numerator})")
    return value


def parse_rational(name: str, value: Any, lo: Fraction, hi: Fraction,
                   unit: str, *, max_denominator: int = MAX_INPUT_DENOMINATOR,
                   max_numerator: int = MAX_INPUT_NUMERATOR,
                   max_digits: int = MAX_INPUT_DIGITS) -> Fraction:
    """Convertit int/Fraction/chaîne exacte en Fraction bornée, ou refuse."""
    if isinstance(value, bool) or isinstance(value, float):
        raise AutomationError(
            "type_invalide",
            f"{name}: rationnel exact requis (int, Fraction ou chaîne "
            f"'p/q'), reçu {type(value).__name__} (float inexact refusé)")
    if isinstance(value, int):
        result = Fraction(value)
    elif isinstance(value, Fraction):
        result = value
    elif isinstance(value, str):
        pattern = re.compile(
            rf"^-?\d{{1,{max_digits}}}(?:/\d{{1,{max_digits}}})?$")
        decimal = re.compile(rf"^-?\d{{1,{max_digits}}}(?:\.\d{{1,{max_digits}}})?$")
        if pattern.match(value):
            num, _, den = value.partition("/")
            if den and int(den) == 0:
                raise AutomationError("rationnel_invalide",
                                      f"{name}: dénominateur nul refusé")
            result = Fraction(value)
        elif decimal.match(value):
            result = Fraction(value)  # décimal exact : "0.1" -> 1/10
        else:
            raise AutomationError(
                "rationnel_invalide",
                f"{name}: chaîne rationnelle exacte 'p/q' ou décimale "
                f"requise, reçu {value!r} (exposant/espaces refusés)")
    else:
        raise AutomationError(
            "type_invalide",
            f"{name}: rationnel exact requis, reçu {type(value).__name__}")
    _check_complexity(name, result, max_denominator, max_numerator)
    if result < lo or result > hi:
        raise AutomationError(
            "hors_bornes",
            f"{name}={result} {unit} hors [{lo}, {hi}] (aucun clamp)")
    return result


def rational_to_str(value: Fraction) -> str:
    """Forme canonique sérialisée : '3' ou '3/2' (toujours réduite)."""
    return str(value)


def validate_track_id(value: Any) -> str:
    if not isinstance(value, str) or not TRACK_ID_RE.match(value) or ".." in value:
        raise AutomationError(
            "track_id_invalide",
            "track_id: identifiant [A-Za-z0-9._-] requis, jamais un chemin")
    return value


def _exact_keys(name: str, d: Any, expected: set) -> dict:
    if not isinstance(d, dict):
        raise AutomationError("type_invalide", f"{name}: objet dict requis")
    if set(d) != expected:
        raise AutomationError(
            "champs_invalides",
            f"{name}: champs {sorted(set(d) ^ expected)} en trop/manquant "
            f"(fail-closed)")
    return d


@dataclass(frozen=True)
class AutomationPoint:
    """Point d'automation : temps et valeur rationnels exacts.

    Les bornes de *valeur* dépendent de la lane (volume/pan) et sont
    vérifiées par ``AutomationLane`` ; ici seuls le type exact, la
    complexité et le temps dans [0, 86400] s sont imposés.
    """

    time_s: Fraction
    value: Fraction

    def __post_init__(self) -> None:
        object.__setattr__(self, "time_s", parse_rational(
            "time_s", self.time_s, Fraction(0), MAX_DURATION_S, "s"))
        # Valeur : borne générique large, resserrée par la lane.
        object.__setattr__(self, "value", parse_rational(
            "value", self.value, MIN_PAN, MAX_VOLUME_GAIN, "rationnel"))

    def to_dict(self) -> dict:
        return {"time_s": rational_to_str(self.time_s),
                "value": rational_to_str(self.value)}


@dataclass(frozen=True)
class AutomationLane:
    """Lane volume ou pan : points strictement croissants, jamais triés."""

    kind: str
    interpolation: str
    points: Tuple[AutomationPoint, ...]

    def __post_init__(self) -> None:
        if self.kind not in LANE_KINDS:
            raise AutomationError("lane_invalide",
                                  f"kind {self.kind!r} hors {LANE_KINDS}")
        if self.interpolation not in INTERPOLATIONS:
            raise AutomationError(
                "interpolation_invalide",
                f"interpolation {self.interpolation!r} hors {INTERPOLATIONS}")
        if isinstance(self.points, (str, bytes, dict)) or \
                not isinstance(self.points, (tuple, list)):
            raise AutomationError("type_invalide",
                                  "points: tuple/liste de AutomationPoint requis")
        points = tuple(self.points)
        if not MIN_POINTS <= len(points) <= MAX_POINTS:
            raise AutomationError(
                "nombre_points_invalide",
                f"points: {len(points)} hors [{MIN_POINTS}, {MAX_POINTS}]")
        lo, hi, unit = ((MIN_VOLUME_GAIN, MAX_VOLUME_GAIN, "gain linéaire")
                        if self.kind == "volume"
                        else (MIN_PAN, MAX_PAN, "pan"))
        for point in points:
            if not isinstance(point, AutomationPoint):
                raise AutomationError(
                    "type_invalide",
                    f"points: AutomationPoint requis, reçu "
                    f"{type(point).__name__}")
            if point.value < lo or point.value > hi:
                raise AutomationError(
                    "hors_bornes",
                    f"{self.kind} value={point.value} {unit} hors "
                    f"[{lo}, {hi}] (aucun clamp)")
        for prev, cur in zip(points, points[1:]):
            if cur.time_s <= prev.time_s:
                raise AutomationError(
                    "points_non_croissants",
                    "points: temps strictement croissants requis "
                    "(doublon ou désordre refusé, aucun tri silencieux)")
        object.__setattr__(self, "points", points)

    @property
    def has_hold_discontinuity(self) -> bool:
        return self.interpolation == "hold" and any(
            a.value != b.value for a, b in zip(self.points, self.points[1:]))

    def to_dict(self) -> dict:
        return {"kind": self.kind, "interpolation": self.interpolation,
                "points": [p.to_dict() for p in self.points]}


@dataclass(frozen=True)
class MixAutomationPlan:
    """Plan de mélange automation d'une piste (volume et/ou pan)."""

    track_id: str
    duration_s: Fraction
    channels: int
    volume_lane: Optional[AutomationLane] = None
    pan_lane: Optional[AutomationLane] = None

    def __post_init__(self) -> None:
        validate_track_id(self.track_id)
        object.__setattr__(self, "duration_s", parse_rational(
            "duration_s", self.duration_s, Fraction(0), MAX_DURATION_S, "s"))
        if self.duration_s == 0:
            raise AutomationError("hors_bornes",
                                  "duration_s=0 s refusé (durée > 0 requise)")
        if isinstance(self.channels, bool) or \
                not isinstance(self.channels, int) or \
                self.channels not in CHANNELS_ALLOWED:
            raise AutomationError(
                "canaux_invalides",
                f"channels: {CHANNELS_ALLOWED} requis, reçu {self.channels!r}")
        if self.volume_lane is None and self.pan_lane is None:
            raise AutomationError(
                "aucune_automation",
                "plan sans lane volume ni pan refusé (rien à prévisualiser)")
        for slot, lane, kind in (("volume_lane", self.volume_lane, "volume"),
                                 ("pan_lane", self.pan_lane, "pan")):
            if lane is None:
                continue
            if not isinstance(lane, AutomationLane) or lane.kind != kind:
                raise AutomationError(
                    "lane_invalide",
                    f"{slot}: lane kind={kind!r} requise")
            if lane.points[-1].time_s > self.duration_s:
                raise AutomationError(
                    "point_hors_duree",
                    f"{slot}: point à {lane.points[-1].time_s} s au-delà "
                    f"de duration_s={self.duration_s} s (aucun clamp)")
        if self.pan_lane is not None and self.channels == 1:
            raise AutomationError(
                "pan_mono_refuse",
                "pan sur piste mono refusé (panoramique sans objet)")

    def to_dict(self) -> dict:
        return {
            "track_id": self.track_id,
            "duration_s": rational_to_str(self.duration_s),
            "channels": self.channels,
            "volume_lane": self.volume_lane.to_dict() if self.volume_lane else None,
            "pan_lane": self.pan_lane.to_dict() if self.pan_lane else None,
            "units": dict(PLAN_UNITS),
        }


def _lane_from_dict(name: str, d: Any) -> Optional[AutomationLane]:
    if d is None:
        return None
    _exact_keys(name, d, {"kind", "interpolation", "points"})
    if not isinstance(d["points"], list):
        raise AutomationError("type_invalide", f"{name}.points: liste requise")
    points = []
    for i, raw in enumerate(d["points"]):
        _exact_keys(f"{name}.points[{i}]", raw, {"time_s", "value"})
        points.append(AutomationPoint(raw["time_s"], raw["value"]))
    return AutomationLane(d["kind"], d["interpolation"], tuple(points))


def validate_plan_dict(d: Any) -> MixAutomationPlan:
    """Relit un plan sérialisé : champs/unités exacts, forme canonique."""
    _exact_keys("plan", d, {"track_id", "duration_s", "channels",
                            "volume_lane", "pan_lane", "units"})
    if d["units"] != PLAN_UNITS:
        raise AutomationError("unites_invalides",
                              f"units: {PLAN_UNITS} requis, reçu {d['units']!r}")
    plan = MixAutomationPlan(
        track_id=d["track_id"], duration_s=d["duration_s"],
        channels=d["channels"],
        volume_lane=_lane_from_dict("volume_lane", d["volume_lane"]),
        pan_lane=_lane_from_dict("pan_lane", d["pan_lane"]))
    if plan.to_dict() != d:
        raise AutomationError(
            "plan_non_canonique",
            "plan: sérialisation non canonique refusée (rationnels réduits "
            "'p/q' requis, ex. '2/4' refusé)")
    return plan


def canonical_plan_json(plan: MixAutomationPlan) -> str:
    if not isinstance(plan, MixAutomationPlan):
        raise AutomationError("type_invalide", "plan: MixAutomationPlan requis")
    return json.dumps(plan.to_dict(), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=True)


def plan_digest(plan: MixAutomationPlan) -> str:
    """SHA-256 du plan canonique : lie un aperçu au plan exact approuvé."""
    return hashlib.sha256(canonical_plan_json(plan).encode("utf-8")).hexdigest()
