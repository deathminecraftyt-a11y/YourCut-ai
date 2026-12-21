"""Contrat suppression de silences IA — types et validation (logique pure).

Prototype de contrat pour YourCut AI by Quantum : aucune E/S, aucun
processus, aucune analyse audio réelle, aucun chemin de fichier, aucun
branchement moteur/UI/MCP. Les segments de silence sont *déclarés* par
l'appelant (détecteur amont, IA ou humain) ; ce module ne les détecte pas.

Règles du contrat, sans exception silencieuse (fail-closed) :

- tous les temps et marges sont des rationnels exacts
  (``fractions.Fraction``) : ``int``, ``Fraction`` ou chaîne ``"3/20"`` /
  ``"0.15"`` acceptés ; les ``float`` sont refusés (inexacts), de même que
  les booléens déguisés en nombres, NaN et les infinis ;
- aucune valeur n'est clampée : hors bornes, type faux, segment invalide
  (chevauchement, désordre, hors durée) => ``SilenceCutError`` typée ;
- la source est désignée par ``asset_id`` (jamais un chemin) ;
- un segment non coupé n'est jamais passé sous silence : l'aperçu le liste
  dans ``skipped`` avec une raison stable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

__all__ = [
    "ASSET_ID_RE",
    "MAX_DURATION_S",
    "MAX_MARGIN_S",
    "MAX_SEGMENTS",
    "SOURCES",
    "SilenceCutError",
    "SilenceCutParams",
    "SilenceSegment",
    "fraction_str",
    "parse_rational",
    "validate_asset_id",
]

# --- Bornes du contrat (toute sortie de borne = refus, jamais clamp) ---
MAX_DURATION_S = Fraction(86_400)  # 24 h
MAX_SEGMENTS = 10_000
MAX_MARGIN_S = Fraction(5)
MAX_MIN_SILENCE_S = Fraction(60)
MAX_MIN_CUT_S = Fraction(60)
MAX_MIN_KEEP_S = Fraction(10)

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_RATIONAL_RE = re.compile(r"^-?\d+(?:/\d+|\.\d+)?$")
SOURCES = ("declared", "detector", "manual")


class SilenceCutError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


MAX_RATIONAL_PART = 10 ** 9  # numérateur/dénominateur bornés (anti-DoS)


def parse_rational(name: str, value: Any) -> Fraction:
    """Convertit une valeur admise en Fraction exacte, sinon refuse."""
    if isinstance(value, bool):
        raise SilenceCutError(
            "type_invalide", f"{name} : booléen refusé, rationnel exact requis"
        )
    result: Fraction | None = None
    if isinstance(value, Fraction):
        result = value
    elif isinstance(value, int):
        result = Fraction(value)
    elif isinstance(value, str) and len(value) <= 32 and _RATIONAL_RE.match(value):
        try:
            result = Fraction(value)
        except (ValueError, ZeroDivisionError):
            result = None
    if result is not None:
        if (abs(result.numerator) > MAX_RATIONAL_PART
                or result.denominator > MAX_RATIONAL_PART):
            raise SilenceCutError(
                "hors_bornes",
                f"{name} : numérateur/dénominateur > {MAX_RATIONAL_PART} refusés",
            )
        return result
    raise SilenceCutError(
        "type_invalide",
        f"{name} : rationnel exact requis (int, Fraction, 'a/b' ou '0.15'), "
        f"reçu {type(value).__name__} (les float sont refusés : inexacts)",
    )


def fraction_str(value: Fraction) -> str:
    """Forme canonique sérialisée : toujours ``num/den``."""
    return f"{value.numerator}/{value.denominator}"


def _bounded(name: str, value: Any, lo: Fraction, hi: Fraction,
             *, lo_exclusive: bool = False) -> Fraction:
    result = parse_rational(name, value)
    if result < lo or (lo_exclusive and result == lo) or result > hi:
        raise SilenceCutError(
            "hors_bornes",
            f"{name}={fraction_str(result)} hors bornes "
            f"{'(' if lo_exclusive else '['}{fraction_str(lo)}, "
            f"{fraction_str(hi)}] (aucun clamp)",
        )
    return result


def validate_asset_id(value: Any) -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value):
        raise SilenceCutError(
            "asset_id_invalide",
            "asset_id invalide (identifiant opaque requis, jamais un chemin)",
        )
    return value


@dataclass(frozen=True)
class SilenceSegment:
    """Segment de silence déclaré par l'appelant, en secondes rationnelles."""

    start_s: Fraction
    end_s: Fraction
    confidence: Fraction = Fraction(1)
    source: str = "declared"

    def __post_init__(self) -> None:
        start = parse_rational("start_s", self.start_s)
        end = parse_rational("end_s", self.end_s)
        confidence = _bounded("confidence", self.confidence,
                              Fraction(0), Fraction(1))
        if start < 0:
            raise SilenceCutError("hors_bornes", "start_s < 0 refusé")
        if end <= start:
            raise SilenceCutError(
                "segment_invalide", "end_s doit être strictement > start_s"
            )
        if end > MAX_DURATION_S:
            raise SilenceCutError("hors_bornes", "end_s > 24 h refusé")
        if self.source not in SOURCES:
            raise SilenceCutError(
                "source_invalide",
                f"source doit être l'une de {SOURCES}, reçu {self.source!r}",
            )
        object.__setattr__(self, "start_s", start)
        object.__setattr__(self, "end_s", end)
        object.__setattr__(self, "confidence", confidence)

    @property
    def duration_s(self) -> Fraction:
        return self.end_s - self.start_s

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_s": fraction_str(self.start_s),
            "end_s": fraction_str(self.end_s),
            "confidence": fraction_str(self.confidence),
            "source": self.source,
        }


@dataclass(frozen=True)
class SilenceCutParams:
    """Paramètres de coupe, validés à la construction.

    ``margin_before_s`` : silence conservé au début du segment (après la
    parole précédente) ; ``margin_after_s`` : silence conservé à la fin du
    segment (avant la parole suivante). La coupe est donc
    ``[start + margin_before, end - margin_after)``.
    """

    margin_before_s: Fraction = Fraction(3, 20)
    margin_after_s: Fraction = Fraction(3, 20)
    min_silence_s: Fraction = Fraction(1, 2)
    min_cut_s: Fraction = Fraction(1, 10)
    min_keep_s: Fraction = Fraction(1, 10)
    min_confidence: Fraction = Fraction(4, 5)
    max_removed_ratio: Fraction = Fraction(9, 10)
    trim_edges: bool = False

    def __post_init__(self) -> None:
        bounds = {
            "margin_before_s": (Fraction(0), MAX_MARGIN_S, False),
            "margin_after_s": (Fraction(0), MAX_MARGIN_S, False),
            "min_silence_s": (Fraction(0), MAX_MIN_SILENCE_S, False),
            "min_cut_s": (Fraction(0), MAX_MIN_CUT_S, False),
            "min_keep_s": (Fraction(0), MAX_MIN_KEEP_S, False),
            "min_confidence": (Fraction(0), Fraction(1), False),
            "max_removed_ratio": (Fraction(0), Fraction(1), True),
        }
        for name, (lo, hi, exclusive) in bounds.items():
            object.__setattr__(
                self, name,
                _bounded(name, getattr(self, name), lo, hi,
                         lo_exclusive=exclusive),
            )
        if not isinstance(self.trim_edges, bool):
            raise SilenceCutError(
                "type_invalide", "trim_edges doit être un booléen"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "margin_before_s": fraction_str(self.margin_before_s),
            "margin_after_s": fraction_str(self.margin_after_s),
            "min_silence_s": fraction_str(self.min_silence_s),
            "min_cut_s": fraction_str(self.min_cut_s),
            "min_keep_s": fraction_str(self.min_keep_s),
            "min_confidence": fraction_str(self.min_confidence),
            "max_removed_ratio": fraction_str(self.max_removed_ratio),
            "trim_edges": self.trim_edges,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "SilenceCutParams":
        if not isinstance(data, dict):
            raise SilenceCutError("type_invalide", "params doit être un objet")
        expected = {
            "margin_before_s", "margin_after_s", "min_silence_s",
            "min_cut_s", "min_keep_s", "min_confidence",
            "max_removed_ratio", "trim_edges",
        }
        if set(data) != expected:
            raise SilenceCutError(
                "champs_invalides",
                f"params : champs exacts requis {sorted(expected)}, "
                f"reçu {sorted(data)}",
            )
        return cls(**data)
