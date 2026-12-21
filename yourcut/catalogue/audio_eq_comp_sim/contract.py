"""Contrat EQ + compresseur audio IA — types, bornes, validation (pur).

Prototype catalogue 1320 (lignes 506 Égaliseur / 507 Compression) :
aucune E/S, aucun échantillon audio, aucun traitement réel, aucun
branchement moteur/UI/MCP. L'appelant fournit des *mesures déclarées*
(pic/RMS/LUFS/niveaux par bande, déjà mesurés ailleurs) ; ce module
valide le contrat et ``preview.py`` en déduit un aperçu statique borné.

Fail-closed, sans exception silencieuse : hors bornes, NaN, infini,
booléen déguisé en nombre, texte, champ inconnu/manquant, unité fausse
=> ``EqCompError`` typée (code stable). Rien n'est clampé.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence, Tuple

__all__ = [
    "ASSET_ID_RE", "BAND_TYPES", "EqBand", "EqCompChain", "EqCompError",
    "CompressorParams", "DeclaredMeasurements",
    "validate_chain_dict", "validate_measurements_dict",
]

# --- Bornes (toute sortie = refus, jamais clamp) -----------------------
MIN_BANDS, MAX_BANDS = 1, 7          # aligné EQ 7-Band SoundCraft
MIN_FREQ_HZ, MAX_FREQ_HZ = 20.0, 20_000.0
MIN_GAIN_DB, MAX_GAIN_DB = -24.0, 24.0
MIN_Q, MAX_Q = 0.3, 18.0
MIN_FREQ_RATIO = 2 ** (1 / 6)        # >= 2 demi-tons entre bandes
MAX_TOTAL_POS_GAIN_DB = 36.0         # cumul positif toutes bandes
MAX_TOTAL_NEG_GAIN_DB = -36.0
BAND_TYPES = ("low_shelf", "peaking", "high_shelf")

MIN_THRESHOLD_DBFS, MAX_THRESHOLD_DBFS = -60.0, 0.0
MIN_RATIO, MAX_RATIO = 1.0, 20.0     # >20 = limiteur (ligne 508), refusé ici
MIN_ATTACK_MS, MAX_ATTACK_MS = 0.1, 1_000.0
MIN_RELEASE_MS, MAX_RELEASE_MS = 10.0, 5_000.0
MIN_KNEE_DB, MAX_KNEE_DB = 0.0, 24.0
MIN_MAKEUP_DB, MAX_MAKEUP_DB = 0.0, 24.0

MIN_SAMPLE_RATE_HZ, MAX_SAMPLE_RATE_HZ = 8_000, 192_000
MAX_CHANNELS = 2
MAX_DURATION_S = 86_400.0
LEVEL_FLOOR_DBFS = -70.0             # plancher déclaré pic/RMS/bandes
MAX_LUFS = 6.0                       # pondération K peut dépasser le pic

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class EqCompError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _num(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EqCompError("type_invalide", f"{name}: nombre {unit} requis, reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v):
        raise EqCompError("non_fini", f"{name}: valeur non finie refusée")
    if v < lo or v > hi:
        raise EqCompError("hors_bornes", f"{name}={v} {unit} hors [{lo}, {hi}] (aucun clamp)")
    return v


def _bool(name: str, value: Any) -> bool:
    if type(value) is not bool:
        raise EqCompError("type_invalide", f"{name}: booléen strict requis")
    return value


def _exact_keys(name: str, d: Any, expected: set) -> dict:
    if not isinstance(d, dict):
        raise EqCompError("type_invalide", f"{name}: objet dict requis")
    if set(d) != expected:
        raise EqCompError(
            "champs_invalides",
            f"{name}: champs {sorted(set(d) ^ expected)} en trop/manquant (fail-closed)")
    return d


def validate_asset_id(value: Any) -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise EqCompError("asset_id_invalide",
                          "asset_id: identifiant [A-Za-z0-9._-] requis, jamais un chemin")
    return value


@dataclass(frozen=True)
class EqBand:
    band_type: str
    frequency_hz: float
    gain_db: float
    q: float

    def __post_init__(self) -> None:
        if self.band_type not in BAND_TYPES:
            raise EqCompError("type_bande_invalide", f"band_type {self.band_type!r} hors {BAND_TYPES}")
        object.__setattr__(self, "frequency_hz",
                           _num("frequency_hz", self.frequency_hz, MIN_FREQ_HZ, MAX_FREQ_HZ, "Hz"))
        object.__setattr__(self, "gain_db", _num("gain_db", self.gain_db, MIN_GAIN_DB, MAX_GAIN_DB, "dB"))
        object.__setattr__(self, "q", _num("q", self.q, MIN_Q, MAX_Q, "Q"))

    def to_dict(self) -> dict:
        return {"band_type": self.band_type, "frequency_hz": self.frequency_hz,
                "gain_db": self.gain_db, "q": self.q}


@dataclass(frozen=True)
class CompressorParams:
    threshold_dbfs: float
    ratio: float
    attack_ms: float
    release_ms: float
    knee_db: float = 0.0
    makeup_gain_db: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "threshold_dbfs", _num(
            "threshold_dbfs", self.threshold_dbfs, MIN_THRESHOLD_DBFS, MAX_THRESHOLD_DBFS, "dBFS"))
        object.__setattr__(self, "ratio", _num("ratio", self.ratio, MIN_RATIO, MAX_RATIO, "ratio:1"))
        object.__setattr__(self, "attack_ms", _num("attack_ms", self.attack_ms, MIN_ATTACK_MS, MAX_ATTACK_MS, "ms"))
        object.__setattr__(self, "release_ms", _num("release_ms", self.release_ms, MIN_RELEASE_MS, MAX_RELEASE_MS, "ms"))
        object.__setattr__(self, "knee_db", _num("knee_db", self.knee_db, MIN_KNEE_DB, MAX_KNEE_DB, "dB"))
        object.__setattr__(self, "makeup_gain_db", _num(
            "makeup_gain_db", self.makeup_gain_db, MIN_MAKEUP_DB, MAX_MAKEUP_DB, "dB"))

    def to_dict(self) -> dict:
        return {"threshold_dbfs": self.threshold_dbfs, "ratio": self.ratio,
                "attack_ms": self.attack_ms, "release_ms": self.release_ms,
                "knee_db": self.knee_db, "makeup_gain_db": self.makeup_gain_db}


@dataclass(frozen=True)
class EqCompChain:
    """Chaîne EQ -> compresseur. Bandes triées, shelves aux extrémités."""

    bands: Tuple[EqBand, ...]
    compressor: CompressorParams
    eq_enabled: bool = True
    compressor_enabled: bool = True

    def __post_init__(self) -> None:
        if isinstance(self.bands, (str, bytes)) or not isinstance(self.bands, (list, tuple)):
            raise EqCompError("type_invalide", "bands: liste/tuple de EqBand requis")
        bands = tuple(self.bands)
        if not MIN_BANDS <= len(bands) <= MAX_BANDS:
            raise EqCompError("hors_bornes", f"bands: {len(bands)} bandes hors [{MIN_BANDS}, {MAX_BANDS}]")
        if any(type(b) is not EqBand for b in bands):
            raise EqCompError("type_invalide", "bands: chaque bande doit être un EqBand exact")
        for i, b in enumerate(bands):
            if b.band_type == "low_shelf" and i != 0:
                raise EqCompError("ordre_bandes", "low_shelf seulement en première bande")
            if b.band_type == "high_shelf" and i != len(bands) - 1:
                raise EqCompError("ordre_bandes", "high_shelf seulement en dernière bande")
            if i and b.frequency_hz < bands[i - 1].frequency_hz * MIN_FREQ_RATIO:
                raise EqCompError(
                    "ordre_bandes",
                    "fréquences strictement croissantes, écart >= 2 demi-tons (doublons refusés)")
        pos = sum(b.gain_db for b in bands if b.gain_db > 0)
        neg = sum(b.gain_db for b in bands if b.gain_db < 0)
        if pos > MAX_TOTAL_POS_GAIN_DB or neg < MAX_TOTAL_NEG_GAIN_DB:
            raise EqCompError("hors_bornes",
                              f"cumul EQ +{pos:.2f}/{neg:.2f} dB hors ±36 dB (aucun clamp)")
        if type(self.compressor) is not CompressorParams:
            raise EqCompError("type_invalide", "compressor: CompressorParams exact requis")
        _bool("eq_enabled", self.eq_enabled)
        _bool("compressor_enabled", self.compressor_enabled)
        object.__setattr__(self, "bands", bands)

    @property
    def total_positive_gain_db(self) -> float:
        return sum(b.gain_db for b in self.bands if b.gain_db > 0) if self.eq_enabled else 0.0

    @property
    def total_negative_gain_db(self) -> float:
        return sum(b.gain_db for b in self.bands if b.gain_db < 0) if self.eq_enabled else 0.0

    def to_dict(self) -> dict:
        return {"bands": [b.to_dict() for b in self.bands],
                "compressor": self.compressor.to_dict(),
                "eq_enabled": self.eq_enabled,
                "compressor_enabled": self.compressor_enabled,
                "units": {"frequency_hz": "Hz", "gain_db": "dB", "q": "Q",
                          "threshold_dbfs": "dBFS", "ratio": "ratio:1",
                          "attack_ms": "ms", "release_ms": "ms",
                          "knee_db": "dB", "makeup_gain_db": "dB"}}


@dataclass(frozen=True)
class DeclaredMeasurements:
    """Mesures déclarées par l'appelant — jamais calculées ici.

    Silence = aucun faux nombre : ``is_silent=True`` impose pic/RMS/LUFS/
    bandes à ``None`` ; sinon pic/RMS/bandes sont obligatoires et
    physiquement cohérents (RMS <= pic, LUFS <= pic + 6).
    """

    asset_id: str
    sample_rate_hz: int
    channels: int
    duration_s: float
    is_silent: bool
    sample_peak_dbfs: Optional[float]
    rms_dbfs: Optional[float]
    integrated_lufs: Optional[float]
    band_levels_dbfs: Optional[Tuple[float, ...]]

    def __post_init__(self) -> None:
        validate_asset_id(self.asset_id)
        if type(self.sample_rate_hz) is not int or not (
                MIN_SAMPLE_RATE_HZ <= self.sample_rate_hz <= MAX_SAMPLE_RATE_HZ):
            raise EqCompError("hors_bornes",
                              f"sample_rate_hz entier requis dans [{MIN_SAMPLE_RATE_HZ}, {MAX_SAMPLE_RATE_HZ}]")
        if type(self.channels) is not int or not 1 <= self.channels <= MAX_CHANNELS:
            raise EqCompError("hors_bornes", f"channels entier requis dans [1, {MAX_CHANNELS}]")
        object.__setattr__(self, "duration_s", _num("duration_s", self.duration_s, 1e-9, MAX_DURATION_S, "s"))
        _bool("is_silent", self.is_silent)
        if self.is_silent:
            if any(v is not None for v in (self.sample_peak_dbfs, self.rms_dbfs,
                                           self.integrated_lufs, self.band_levels_dbfs)):
                raise EqCompError("mesures_incoherentes",
                                  "silence déclaré: pic/RMS/LUFS/bandes doivent être None (pas de faux nombre)")
            return
        peak = _num("sample_peak_dbfs", self.sample_peak_dbfs, LEVEL_FLOOR_DBFS, 0.0, "dBFS")
        rms = _num("rms_dbfs", self.rms_dbfs, LEVEL_FLOOR_DBFS, 0.0, "dBFS")
        if rms > peak:
            raise EqCompError("mesures_incoherentes", f"rms_dbfs {rms} > sample_peak_dbfs {peak}")
        lufs = None
        if self.integrated_lufs is not None:
            lufs = _num("integrated_lufs", self.integrated_lufs, LEVEL_FLOOR_DBFS, MAX_LUFS, "LUFS")
            if lufs > peak + MAX_LUFS:
                raise EqCompError("mesures_incoherentes", "integrated_lufs > pic + 6 LU (implausible)")
        if isinstance(self.band_levels_dbfs, (str, bytes)) or not isinstance(
                self.band_levels_dbfs, (list, tuple)):
            raise EqCompError("type_invalide", "band_levels_dbfs: liste/tuple requis (non-silence)")
        levels = tuple(_num(f"band_levels_dbfs[{i}]", v, LEVEL_FLOOR_DBFS, 0.0, "dBFS")
                       for i, v in enumerate(self.band_levels_dbfs))
        if not MIN_BANDS <= len(levels) <= MAX_BANDS:
            raise EqCompError("hors_bornes", f"band_levels_dbfs: {len(levels)} niveaux hors [1, 7]")
        object.__setattr__(self, "sample_peak_dbfs", peak)
        object.__setattr__(self, "rms_dbfs", rms)
        object.__setattr__(self, "integrated_lufs", lufs)
        object.__setattr__(self, "band_levels_dbfs", levels)

    @property
    def crest_factor_db(self) -> Optional[float]:
        if self.is_silent:
            return None
        return self.sample_peak_dbfs - self.rms_dbfs  # type: ignore[operator]

    def to_dict(self) -> dict:
        return {"asset_id": self.asset_id, "sample_rate_hz": self.sample_rate_hz,
                "channels": self.channels, "duration_s": self.duration_s,
                "is_silent": self.is_silent,
                "sample_peak_dbfs": self.sample_peak_dbfs, "rms_dbfs": self.rms_dbfs,
                "integrated_lufs": self.integrated_lufs,
                "band_levels_dbfs": (list(self.band_levels_dbfs)
                                     if self.band_levels_dbfs is not None else None),
                "units": {"sample_rate_hz": "Hz", "duration_s": "s",
                          "sample_peak_dbfs": "dBFS", "rms_dbfs": "dBFS",
                          "integrated_lufs": "LUFS", "band_levels_dbfs": "dBFS"}}


_CHAIN_UNITS = {"frequency_hz": "Hz", "gain_db": "dB", "q": "Q", "threshold_dbfs": "dBFS",
                "ratio": "ratio:1", "attack_ms": "ms", "release_ms": "ms",
                "knee_db": "dB", "makeup_gain_db": "dB"}
_MEAS_UNITS = {"sample_rate_hz": "Hz", "duration_s": "s", "sample_peak_dbfs": "dBFS",
               "rms_dbfs": "dBFS", "integrated_lufs": "LUFS", "band_levels_dbfs": "dBFS"}


def validate_chain_dict(d: Any) -> EqCompChain:
    _exact_keys("chain", d, {"bands", "compressor", "eq_enabled", "compressor_enabled", "units"})
    if d["units"] != _CHAIN_UNITS:
        raise EqCompError("unites_invalides", "chain.units: unités exactes requises")
    if not isinstance(d["bands"], list):
        raise EqCompError("type_invalide", "chain.bands: liste requise")
    bands = []
    for b in d["bands"]:
        _exact_keys("band", b, {"band_type", "frequency_hz", "gain_db", "q"})
        bands.append(EqBand(b["band_type"], b["frequency_hz"], b["gain_db"], b["q"]))
    c = _exact_keys("compressor", d["compressor"],
                    {"threshold_dbfs", "ratio", "attack_ms", "release_ms", "knee_db", "makeup_gain_db"})
    return EqCompChain(tuple(bands), CompressorParams(
        c["threshold_dbfs"], c["ratio"], c["attack_ms"], c["release_ms"],
        c["knee_db"], c["makeup_gain_db"]), d["eq_enabled"], d["compressor_enabled"])


def validate_measurements_dict(d: Any) -> DeclaredMeasurements:
    _exact_keys("measurements", d, {"asset_id", "sample_rate_hz", "channels", "duration_s",
                                    "is_silent", "sample_peak_dbfs", "rms_dbfs",
                                    "integrated_lufs", "band_levels_dbfs", "units"})
    if d["units"] != _MEAS_UNITS:
        raise EqCompError("unites_invalides", "measurements.units: unités exactes requises")
    levels = d["band_levels_dbfs"]
    if levels is not None and not isinstance(levels, list):
        raise EqCompError("type_invalide", "band_levels_dbfs: liste ou None requis")
    return DeclaredMeasurements(
        d["asset_id"], d["sample_rate_hz"], d["channels"], d["duration_s"], d["is_silent"],
        d["sample_peak_dbfs"], d["rms_dbfs"], d["integrated_lufs"],
        tuple(levels) if levels is not None else None)
