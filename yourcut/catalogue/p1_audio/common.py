"""Socle commun P1 audio — erreurs typées et validation d'échantillons.

Logique pure, bibliothèque standard uniquement : aucune E/S, aucun
processus, aucun chemin de fichier. Les échantillons sont des flottants
normalisés (1.0 = 0 dBFS) fournis par l'appelant (moteur SoundCraft,
job séparé ou test).
"""

from __future__ import annotations

import math
from typing import Any, Sequence

__all__ = [
    "AudioContractError",
    "check_channels",
    "check_id",
    "check_range",
    "check_sample_rate",
    "db_to_linear",
    "linear_to_db",
    "peak",
    "rms",
]

MIN_SAMPLE_RATE = 8_000
MAX_SAMPLE_RATE = 192_000
MAX_CHANNELS = 8
# Au-delà, ce n'est plus de l'audio normalisé mais une erreur d'appelant.
MAX_ABS_SAMPLE = 4.0


class AudioContractError(Exception):
    """Erreur typée du contrat audio P1 (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(message: str) -> AudioContractError:
    return AudioContractError("invalid_audio", message)


def check_sample_rate(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not MIN_SAMPLE_RATE <= value <= MAX_SAMPLE_RATE:
        raise _err(
            f"sample_rate : entier {MIN_SAMPLE_RATE}..{MAX_SAMPLE_RATE} requis.")
    return value


def check_id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value \
            or len(value) > 128 \
            or any(not (c.isalnum() or c in "_-.") for c in value):
        raise _err(f"{name} : identifiant [A-Za-z0-9_.-] (1..128) requis.")
    return value


def check_range(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise _err(f"{name} : nombre fini {lo}..{hi} requis, reçu {value!r}.")
    return float(value)


def check_channels(channels: Any, name: str = "channels") -> list[list[float]]:
    """Valide et copie des canaux d'égale longueur, échantillons finis."""
    if not isinstance(channels, (list, tuple)) or not channels \
            or len(channels) > MAX_CHANNELS:
        raise _err(f"{name} : 1..{MAX_CHANNELS} canaux requis.")
    out: list[list[float]] = []
    length: int | None = None
    for ch in channels:
        if not isinstance(ch, (list, tuple)) or not ch:
            raise _err(f"{name} : chaque canal doit être non vide.")
        if length is None:
            length = len(ch)
        elif len(ch) != length:
            raise _err(f"{name} : canaux de longueurs différentes.")
        copied: list[float] = []
        for sample in ch:
            if isinstance(sample, bool) \
                    or not isinstance(sample, (int, float)) \
                    or not math.isfinite(sample) \
                    or abs(sample) > MAX_ABS_SAMPLE:
                raise _err(
                    f"{name} : échantillon non fini ou hors "
                    f"±{MAX_ABS_SAMPLE} : {sample!r}.")
            copied.append(float(sample))
        out.append(copied)
    return out


def db_to_linear(db: float) -> float:
    return 10.0 ** (db / 20.0)


def linear_to_db(value: float, floor_db: float = -120.0) -> float:
    if value <= 0.0:
        return floor_db
    return max(floor_db, 20.0 * math.log10(value))


def peak(samples: Sequence[float]) -> float:
    return max((abs(s) for s in samples), default=0.0)


def rms(samples: Sequence[float]) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))
