"""Contrat meter + ducking IA — types, bornes et validation (logique pure).

Prototype de contrat pour SoundCraft : aucune E/S, aucun processus, aucun
chemin de fichier, aucun branchement moteur/UI/MCP. Les échantillons sont
des flottants normalisés (1.0 = 0 dBFS) fournis par l'appelant.

Règles du contrat, sans exception silencieuse :

- toute valeur numérique porte son unité dans son nom (``_lufs``,
  ``_dbtp``, ``_dbfs``, ``_ms``, ``_hz``, ``_s``) et ``to_dict()`` émet
  un bloc ``units`` explicite ;
- aucune valeur n'est clampée en silence : hors bornes, NaN, infini,
  booléen déguisé en nombre ou type faux => ``MeterDuckingError`` typée ;
- un niveau sous le plancher de mesure n'est pas un faux nombre : le
  champ vaut ``None`` et un drapeau explicite dit pourquoi (silence,
  sous la porte absolue, sous le plancher) ;
- la source sidechain est désignée par ``asset_id`` (jamais un chemin),
  et l'auto-sidechain (source == cible) est refusé.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence

__all__ = [
    "ASSET_ID_RE",
    "MAX_ABS_SAMPLE",
    "MAX_CHANNELS",
    "MAX_LUFS",
    "MAX_SAMPLES_PER_CHANNEL",
    "MAX_SAMPLE_PEAK_DBFS",
    "MAX_SAMPLE_RATE_HZ",
    "MAX_TRUE_PEAK_DBTP",
    "METER_FLOOR_DB",
    "MIN_LUFS",
    "MIN_SAMPLE_RATE_HZ",
    "DuckingParams",
    "MeterDuckingError",
    "MeterReading",
    "SidechainSource",
    "validate_asset_id",
    "validate_channels",
    "validate_meter_reading_dict",
    "validate_sample_rate_hz",
]

# --- Bornes du contrat (toute sortie de borne = refus, jamais clamp) ---
MIN_SAMPLE_RATE_HZ = 8_000
MAX_SAMPLE_RATE_HZ = 192_000
MAX_CHANNELS = 2  # mono/stéréo ; poids BS.1770 L/R = 1.0
# Prototype pur Python : l'appelant découpe les signaux plus longs.
MAX_SAMPLES_PER_CHANNEL = 480_000
# Au-delà, ce n'est plus de l'audio normalisé mais une erreur d'appelant.
MAX_ABS_SAMPLE = 4.0  # +12,04 dBFS
METER_FLOOR_DB = -70.0  # plancher explicite LUFS/dBTP/dBFS du meter
MIN_LUFS = METER_FLOOR_DB
# Plage du meter : au-delà, refus explicite (jamais clamp). Les maxima
# couvrent toute entrée admise (|x| <= 4) : sinus stéréo amplitude 4
# = +12,05 LUFS ; true-peak pire cas = 4 * norme L1 du noyau (2,05)
# = +18,3 dBTP ; pic échantillon/RMS <= 20*log10(4) = +12,04 dBFS.
MAX_LUFS = 40.0
MAX_TRUE_PEAK_DBTP = 19.0
MAX_SAMPLE_PEAK_DBFS = 12.05

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class MeterDuckingError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_number(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MeterDuckingError(
            "type_invalide", f"{name} doit être un nombre ({unit}), reçu {type(value).__name__}"
        )
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        raise MeterDuckingError("valeur_non_finie", f"{name}={value!r} refusé (NaN/infini, {unit})")
    if v < lo or v > hi:
        raise MeterDuckingError(
            "hors_bornes", f"{name}={v} {unit} hors bornes [{lo}, {hi}] — aucun clamp silencieux"
        )
    return v


def validate_sample_rate_hz(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise MeterDuckingError("type_invalide", "sample_rate_hz doit être un entier (Hz)")
    if value < MIN_SAMPLE_RATE_HZ or value > MAX_SAMPLE_RATE_HZ:
        raise MeterDuckingError(
            "hors_bornes",
            f"sample_rate_hz={value} Hz hors bornes [{MIN_SAMPLE_RATE_HZ}, {MAX_SAMPLE_RATE_HZ}]",
        )
    return value


def validate_asset_id(value: Any, champ: str = "asset_id") -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise MeterDuckingError(
            "asset_id_invalide",
            f"{champ}={value!r} refusé : identifiant d'asset attendu "
            "(lettres/chiffres/._-, 128 max, jamais un chemin)",
        )
    return value


def validate_channels(channels: Any, nom: str) -> tuple[tuple[float, ...], ...]:
    """Valide 1..2 canaux de même longueur, échantillons finis bornés."""
    if isinstance(channels, (str, bytes)) or not isinstance(channels, Sequence):
        raise MeterDuckingError("type_invalide", f"{nom} doit être une séquence de canaux")
    if len(channels) == 0 or len(channels) > MAX_CHANNELS:
        raise MeterDuckingError(
            "canaux_invalides", f"{nom} : {len(channels)} canal(aux), attendu 1..{MAX_CHANNELS}"
        )
    out: list[tuple[float, ...]] = []
    longueur: Optional[int] = None
    for i, canal in enumerate(channels):
        if isinstance(canal, (str, bytes)) or not isinstance(canal, Sequence):
            raise MeterDuckingError("type_invalide", f"{nom}[{i}] doit être une séquence d'échantillons")
        if len(canal) == 0:
            raise MeterDuckingError("signal_vide", f"{nom}[{i}] est vide")
        if len(canal) > MAX_SAMPLES_PER_CHANNEL:
            raise MeterDuckingError(
                "signal_trop_long",
                f"{nom}[{i}] : {len(canal)} échantillons > {MAX_SAMPLES_PER_CHANNEL} "
                "(prototype pur : découper côté appelant)",
            )
        if longueur is None:
            longueur = len(canal)
        elif len(canal) != longueur:
            raise MeterDuckingError(
                "longueurs_differentes", f"{nom} : canaux de longueurs différentes"
            )
        vals = []
        for x in canal:
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                raise MeterDuckingError("type_invalide", f"{nom}[{i}] contient un non-nombre")
            v = float(x)
            if math.isnan(v) or math.isinf(v):
                raise MeterDuckingError("valeur_non_finie", f"{nom}[{i}] contient NaN/infini")
            if abs(v) > MAX_ABS_SAMPLE:
                raise MeterDuckingError(
                    "hors_bornes",
                    f"{nom}[{i}] échantillon {v} hors [-{MAX_ABS_SAMPLE}, {MAX_ABS_SAMPLE}] (linéaire)",
                )
            vals.append(v)
        out.append(tuple(vals))
    return tuple(out)


@dataclass(frozen=True)
class DuckingParams:
    """Paramètres typés du ducking sidechain. Aucun clamp silencieux."""

    threshold_dbfs: float  # seuil de la clé, dBFS
    ratio: float  # ratio:1 (4.0 = 4:1)
    attack_ms: float  # constante de temps d'attaque, ms
    release_ms: float  # constante de temps de relâchement, ms
    max_reduction_db: float = 12.0  # plafond explicite de réduction, dB (>= 0)
    knee_db: float = 0.0  # genou doux, dB (0 = genou dur)

    def __post_init__(self) -> None:
        object.__setattr__(self, "threshold_dbfs",
                           _check_number("threshold_dbfs", self.threshold_dbfs, -60.0, 0.0, "dBFS"))
        object.__setattr__(self, "ratio",
                           _check_number("ratio", self.ratio, 1.0, 20.0, "ratio:1"))
        object.__setattr__(self, "attack_ms",
                           _check_number("attack_ms", self.attack_ms, 0.1, 1000.0, "ms"))
        object.__setattr__(self, "release_ms",
                           _check_number("release_ms", self.release_ms, 10.0, 5000.0, "ms"))
        object.__setattr__(self, "max_reduction_db",
                           _check_number("max_reduction_db", self.max_reduction_db, 0.0, 24.0, "dB"))
        object.__setattr__(self, "knee_db",
                           _check_number("knee_db", self.knee_db, 0.0, 24.0, "dB"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "threshold_dbfs": self.threshold_dbfs,
            "ratio": self.ratio,
            "attack_ms": self.attack_ms,
            "release_ms": self.release_ms,
            "max_reduction_db": self.max_reduction_db,
            "knee_db": self.knee_db,
            "units": {
                "threshold_dbfs": "dBFS",
                "ratio": "ratio:1",
                "attack_ms": "ms",
                "release_ms": "ms",
                "max_reduction_db": "dB",
                "knee_db": "dB",
            },
        }


@dataclass(frozen=True)
class SidechainSource:
    """Routage sidechain par asset_id : la clé pilote la cible, jamais elle-même."""

    source_asset_id: str  # asset clé (ex. voix)
    target_asset_id: str  # asset atténué (ex. musique)

    def __post_init__(self) -> None:
        validate_asset_id(self.source_asset_id, "source_asset_id")
        validate_asset_id(self.target_asset_id, "target_asset_id")
        if self.source_asset_id == self.target_asset_id:
            raise MeterDuckingError(
                "auto_sidechain", "source_asset_id == target_asset_id : auto-sidechain refusé"
            )


@dataclass(frozen=True)
class MeterReading:
    """Mesure bornée à unités explicites. None = sous le plancher (drapeau dit pourquoi)."""

    integrated_lufs: Optional[float]  # LUFS, porte BS.1770 (absolue+relative)
    momentary_max_lufs: Optional[float]  # LUFS, fenêtre 400 ms
    short_term_max_lufs: Optional[float]  # LUFS, fenêtre 3 s (ou signal entier si plus court)
    true_peak_dbtp: Optional[float]  # dBTP, suréchantillonnage 4x sinc fenêtré
    sample_peak_dbfs: Optional[float]  # dBFS
    rms_dbfs: Optional[float]  # dBFS, tous canaux confondus
    duration_s: float
    sample_rate_hz: int
    channels: int
    is_silent: bool
    below_absolute_gate: bool  # intégré sous la porte absolue -70 LUFS
    gating: str  # "bs1770_gated" | "single_block_short_signal"
    method: str = "k_weighted_bs1770_prototype_v1"

    def __post_init__(self) -> None:
        for nom, v, lo, hi, unit in (
            ("integrated_lufs", self.integrated_lufs, MIN_LUFS, MAX_LUFS, "LUFS"),
            ("momentary_max_lufs", self.momentary_max_lufs, MIN_LUFS, MAX_LUFS, "LUFS"),
            ("short_term_max_lufs", self.short_term_max_lufs, MIN_LUFS, MAX_LUFS, "LUFS"),
            ("true_peak_dbtp", self.true_peak_dbtp, METER_FLOOR_DB, MAX_TRUE_PEAK_DBTP, "dBTP"),
            ("sample_peak_dbfs", self.sample_peak_dbfs, METER_FLOOR_DB, MAX_SAMPLE_PEAK_DBFS, "dBFS"),
            ("rms_dbfs", self.rms_dbfs, METER_FLOOR_DB, MAX_SAMPLE_PEAK_DBFS, "dBFS"),
        ):
            if v is not None:
                _check_number(nom, v, lo, hi, unit)
        _check_number("duration_s", self.duration_s, 0.0, MAX_SAMPLES_PER_CHANNEL / MIN_SAMPLE_RATE_HZ, "s")
        if self.duration_s <= 0:
            raise MeterDuckingError("hors_bornes", "duration_s doit être > 0 s")
        validate_sample_rate_hz(self.sample_rate_hz)
        if isinstance(self.channels, bool) or self.channels not in (1, 2):
            raise MeterDuckingError("canaux_invalides", "channels doit valoir 1 ou 2")
        if self.gating not in ("bs1770_gated", "single_block_short_signal"):
            raise MeterDuckingError("gating_invalide", f"gating={self.gating!r} inconnu")
        if self.is_silent and (self.integrated_lufs is not None or self.true_peak_dbtp is not None):
            raise MeterDuckingError("lecture_incoherente", "silence déclaré mais niveaux non-None")
        if self.duration_s > MAX_SAMPLES_PER_CHANNEL / self.sample_rate_hz + 1e-9:
            raise MeterDuckingError(
                "lecture_incoherente", "duration_s incompatible avec sample_rate_hz et la borne prototype")
        # Cohérences physiques : une lecture trafiquée ne passe pas.
        if (self.integrated_lufs is not None and self.momentary_max_lufs is not None
                and self.integrated_lufs > self.momentary_max_lufs + 1e-9):
            raise MeterDuckingError("lecture_incoherente", "intégré > momentary max : impossible")
        if (self.true_peak_dbtp is not None and self.sample_peak_dbfs is not None
                and self.true_peak_dbtp < self.sample_peak_dbfs - 0.01):
            raise MeterDuckingError("lecture_incoherente", "true-peak < pic échantillon : impossible")
        if (self.rms_dbfs is not None and self.sample_peak_dbfs is not None
                and self.rms_dbfs > self.sample_peak_dbfs + 1e-9):
            raise MeterDuckingError("lecture_incoherente", "RMS > pic échantillon : impossible")

    def to_dict(self) -> dict[str, Any]:
        return {
            "integrated_lufs": self.integrated_lufs,
            "momentary_max_lufs": self.momentary_max_lufs,
            "short_term_max_lufs": self.short_term_max_lufs,
            "true_peak_dbtp": self.true_peak_dbtp,
            "sample_peak_dbfs": self.sample_peak_dbfs,
            "rms_dbfs": self.rms_dbfs,
            "duration_s": self.duration_s,
            "sample_rate_hz": self.sample_rate_hz,
            "channels": self.channels,
            "is_silent": self.is_silent,
            "below_absolute_gate": self.below_absolute_gate,
            "gating": self.gating,
            "method": self.method,
            "units": {
                "integrated_lufs": "LUFS",
                "momentary_max_lufs": "LUFS",
                "short_term_max_lufs": "LUFS",
                "true_peak_dbtp": "dBTP",
                "sample_peak_dbfs": "dBFS",
                "rms_dbfs": "dBFS",
                "duration_s": "s",
                "sample_rate_hz": "Hz",
            },
        }


_EXPECTED_UNITS = MeterReading(
    integrated_lufs=None, momentary_max_lufs=None, short_term_max_lufs=None,
    true_peak_dbtp=None, sample_peak_dbfs=None, rms_dbfs=None,
    duration_s=1.0, sample_rate_hz=48_000, channels=1,
    is_silent=True, below_absolute_gate=True, gating="bs1770_gated",
).to_dict()["units"]


def validate_meter_reading_dict(d: Any) -> MeterReading:
    """Relit une mesure sérialisée : unités exactes et bornes revérifiées."""
    if not isinstance(d, dict):
        raise MeterDuckingError("type_invalide", "lecture meter : dict attendu")
    if d.get("units") != _EXPECTED_UNITS:
        raise MeterDuckingError(
            "unites_invalides", "bloc units absent ou différent du contrat (LUFS/dBTP/dBFS/s/Hz)"
        )
    champs = {
        "integrated_lufs", "momentary_max_lufs", "short_term_max_lufs",
        "true_peak_dbtp", "sample_peak_dbfs", "rms_dbfs", "duration_s",
        "sample_rate_hz", "channels", "is_silent", "below_absolute_gate",
        "gating", "method", "units",
    }
    if set(d) != champs:
        raise MeterDuckingError(
            "champs_invalides", f"champs {sorted(set(d) ^ champs)} en trop ou manquants"
        )
    for nom in ("is_silent", "below_absolute_gate"):
        if not isinstance(d[nom], bool):
            raise MeterDuckingError("type_invalide", f"{nom} doit être un booléen")
    if not isinstance(d["method"], str) or not d["method"]:
        raise MeterDuckingError("type_invalide", "method doit être une chaîne non vide")
    return MeterReading(
        integrated_lufs=d["integrated_lufs"],
        momentary_max_lufs=d["momentary_max_lufs"],
        short_term_max_lufs=d["short_term_max_lufs"],
        true_peak_dbtp=d["true_peak_dbtp"],
        sample_peak_dbfs=d["sample_peak_dbfs"],
        rms_dbfs=d["rms_dbfs"],
        duration_s=d["duration_s"],
        sample_rate_hz=d["sample_rate_hz"],
        channels=d["channels"],
        is_silent=d["is_silent"],
        below_absolute_gate=d["below_absolute_gate"],
        gating=d["gating"],
        method=d["method"],
    )
