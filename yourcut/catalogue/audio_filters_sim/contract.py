"""Contrat filtres audio IA — types fermés, bornes, validation (pur).

Prototype catalogue 1320, section 10 (montage/traitement audio) :
filtres fréquentiels correctifs ``high_pass`` / ``low_pass`` /
``band_pass`` / ``notch``. Distinct de l'EQ/compresseur (lignes
506/507, ``audio_eq_comp_sim``) : aucun gain de bande, aucune
dynamique ici. Aucune E/S, aucun échantillon audio, aucun traitement
réel, aucun branchement moteur/UI/MCP. L'appelant fournit des
*mesures déclarées* (pic/RMS/LUFS et niveaux aux fréquences sondes,
déjà mesurés ailleurs) ; ce module valide le contrat et
``preview.py`` en déduit un aperçu analytique borné.

Fail-closed, sans exception silencieuse : type inconnu, paramètre
inapplicable au type (ex. ``q`` sur un passe-haut), hors bornes,
NaN, infini, booléen déguisé en nombre, texte, champ
inconnu/manquant, unité fausse => ``AudioFilterError`` typée (code
stable). Rien n'est clampé, rien n'est ignoré en silence.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional, Tuple

__all__ = [
    "ASSET_ID_RE", "FILTER_TYPES", "FILTER_ORDERS", "AudioFilter",
    "AudioFilterError", "DeclaredMeasurements", "FilterChain",
    "SpectralProbe", "validate_chain_dict", "validate_measurements_dict",
]

# --- Bornes (toute sortie = refus, jamais clamp) -----------------------
FILTER_TYPES = ("high_pass", "low_pass", "band_pass", "notch")
FILTER_ORDERS = (1, 2, 4)            # pentes 6/12/24 dB par octave
MIN_FILTERS, MAX_FILTERS = 1, 8
MIN_CUTOFF_HZ, MAX_CUTOFF_HZ = 20.0, 20_000.0
MIN_Q, MAX_Q = 0.3, 30.0            # band_pass / notch uniquement
MIN_NOTCH_DEPTH_DB, MAX_NOTCH_DEPTH_DB = -60.0, -6.0

MIN_SAMPLE_RATE_HZ, MAX_SAMPLE_RATE_HZ = 8_000, 192_000
MAX_CHANNELS = 2
MAX_DURATION_S = 86_400.0
LEVEL_FLOOR_DBFS = -70.0             # plancher déclaré pic/RMS/sondes
MAX_LUFS = 6.0                       # pondération K peut dépasser le pic
MIN_PROBES, MAX_PROBES = 1, 32
MIN_PROBE_HZ, MAX_PROBE_HZ = 20.0, 20_000.0

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class AudioFilterError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _num(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AudioFilterError(
            "type_invalide", f"{name}: nombre {unit} requis, reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v):
        raise AudioFilterError("non_fini", f"{name}: valeur non finie refusée")
    if v < lo or v > hi:
        raise AudioFilterError(
            "hors_bornes", f"{name}={v} {unit} hors [{lo}, {hi}] (aucun clamp)")
    return v


def _bool(name: str, value: Any) -> bool:
    if type(value) is not bool:
        raise AudioFilterError("type_invalide", f"{name}: booléen strict requis")
    return value


def _exact_keys(name: str, d: Any, expected: set) -> dict:
    if not isinstance(d, dict):
        raise AudioFilterError("type_invalide", f"{name}: objet dict requis")
    if set(d) != expected:
        raise AudioFilterError(
            "champs_invalides",
            f"{name}: champs {sorted(set(d) ^ expected)} en trop/manquant (fail-closed)")
    return d


def validate_asset_id(value: Any) -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise AudioFilterError(
            "asset_id_invalide",
            "asset_id: identifiant [A-Za-z0-9._-] requis, jamais un chemin")
    return value


@dataclass(frozen=True)
class AudioFilter:
    """Un filtre correctif. Paramètres inapplicables = ``None`` exigé.

    - ``high_pass`` / ``low_pass`` : ``order`` dans {1, 2, 4},
      ``q`` et ``depth_db`` obligatoirement ``None``.
    - ``band_pass`` : ``q`` requis, ``order``/``depth_db`` = ``None``.
    - ``notch`` : ``q`` et ``depth_db`` (profondeur déclarée du
      modèle, [-60, -6] dB) requis, ``order`` = ``None``.
    """

    filter_type: str
    cutoff_hz: float
    order: Optional[int] = None
    q: Optional[float] = None
    depth_db: Optional[float] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.filter_type not in FILTER_TYPES:
            raise AudioFilterError(
                "type_filtre_invalide",
                f"filter_type {self.filter_type!r} hors {FILTER_TYPES}")
        object.__setattr__(self, "cutoff_hz", _num(
            "cutoff_hz", self.cutoff_hz, MIN_CUTOFF_HZ, MAX_CUTOFF_HZ, "Hz"))
        _bool("enabled", self.enabled)
        if self.filter_type in ("high_pass", "low_pass"):
            if type(self.order) is not int or self.order not in FILTER_ORDERS:
                raise AudioFilterError(
                    "ordre_invalide",
                    f"order entier requis dans {FILTER_ORDERS} pour {self.filter_type}")
            if self.q is not None or self.depth_db is not None:
                raise AudioFilterError(
                    "parametre_inapplicable",
                    f"q/depth_db inapplicables à {self.filter_type}: None exigé")
        elif self.filter_type == "band_pass":
            if self.order is not None or self.depth_db is not None:
                raise AudioFilterError(
                    "parametre_inapplicable",
                    "order/depth_db inapplicables à band_pass: None exigé")
            object.__setattr__(self, "q", _num("q", self.q, MIN_Q, MAX_Q, "Q"))
        else:  # notch
            if self.order is not None:
                raise AudioFilterError(
                    "parametre_inapplicable",
                    "order inapplicable à notch: None exigé")
            object.__setattr__(self, "q", _num("q", self.q, MIN_Q, MAX_Q, "Q"))
            object.__setattr__(self, "depth_db", _num(
                "depth_db", self.depth_db,
                MIN_NOTCH_DEPTH_DB, MAX_NOTCH_DEPTH_DB, "dB"))

    @property
    def slope_db_per_octave(self) -> Optional[int]:
        return 6 * self.order if self.order is not None else None

    def to_dict(self) -> dict:
        return {"filter_type": self.filter_type, "cutoff_hz": self.cutoff_hz,
                "order": self.order, "q": self.q, "depth_db": self.depth_db,
                "enabled": self.enabled}


@dataclass(frozen=True)
class FilterChain:
    """Chaîne de 1 à 8 filtres, cohérence fréquentielle fail-closed.

    Doublon (type, cutoff) refusé même désactivé ; parmi les filtres
    *activés* : tout passe-haut doit rester sous tout passe-bas
    (sinon bande vide), et un ``band_pass`` et un ``notch`` activés
    ne partagent pas la même fréquence centrale (contradiction).
    """

    filters: Tuple[AudioFilter, ...]

    def __post_init__(self) -> None:
        if isinstance(self.filters, (str, bytes)) or not isinstance(
                self.filters, (list, tuple)):
            raise AudioFilterError(
                "type_invalide", "filters: liste/tuple de AudioFilter requis")
        filters = tuple(self.filters)
        if not MIN_FILTERS <= len(filters) <= MAX_FILTERS:
            raise AudioFilterError(
                "hors_bornes",
                f"filters: {len(filters)} filtres hors [{MIN_FILTERS}, {MAX_FILTERS}]")
        if any(type(f) is not AudioFilter for f in filters):
            raise AudioFilterError(
                "type_invalide", "filters: chaque filtre doit être un AudioFilter exact")
        seen = set()
        for f in filters:
            key = (f.filter_type, f.cutoff_hz)
            if key in seen:
                raise AudioFilterError(
                    "filtre_duplique", f"doublon {key} refusé (même désactivé)")
            seen.add(key)
        enabled = [f for f in filters if f.enabled]
        hp = [f.cutoff_hz for f in enabled if f.filter_type == "high_pass"]
        lp = [f.cutoff_hz for f in enabled if f.filter_type == "low_pass"]
        if hp and lp and max(hp) >= min(lp):
            raise AudioFilterError(
                "bande_vide",
                f"passe-haut activé à {max(hp)} Hz >= passe-bas activé à "
                f"{min(lp)} Hz: bande passante vide refusée")
        bp = {f.cutoff_hz for f in enabled if f.filter_type == "band_pass"}
        notch = {f.cutoff_hz for f in enabled if f.filter_type == "notch"}
        if bp & notch:
            raise AudioFilterError(
                "filtres_contradictoires",
                f"band_pass et notch activés à la même fréquence {sorted(bp & notch)} Hz")
        object.__setattr__(self, "filters", filters)

    @property
    def enabled_filters(self) -> Tuple[AudioFilter, ...]:
        return tuple(f for f in self.filters if f.enabled)

    def to_dict(self) -> dict:
        return {"filters": [f.to_dict() for f in self.filters],
                "units": {"cutoff_hz": "Hz", "order": "order", "q": "Q",
                          "depth_db": "dB"}}


@dataclass(frozen=True)
class SpectralProbe:
    """Niveau déclaré à une fréquence sonde — jamais mesuré ici."""

    frequency_hz: float
    level_dbfs: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "frequency_hz", _num(
            "frequency_hz", self.frequency_hz, MIN_PROBE_HZ, MAX_PROBE_HZ, "Hz"))
        object.__setattr__(self, "level_dbfs", _num(
            "level_dbfs", self.level_dbfs, LEVEL_FLOOR_DBFS, 0.0, "dBFS"))

    def to_dict(self) -> dict:
        return {"frequency_hz": self.frequency_hz, "level_dbfs": self.level_dbfs}


@dataclass(frozen=True)
class DeclaredMeasurements:
    """Mesures déclarées par l'appelant — jamais calculées ici.

    Silence = aucun faux nombre : ``is_silent=True`` impose
    pic/RMS/LUFS/sondes à ``None`` ; sinon pic/RMS/sondes sont
    obligatoires et physiquement cohérents (RMS <= pic,
    LUFS <= pic + 6, sondes strictement croissantes).
    """

    asset_id: str
    sample_rate_hz: int
    channels: int
    duration_s: float
    is_silent: bool
    sample_peak_dbfs: Optional[float]
    rms_dbfs: Optional[float]
    integrated_lufs: Optional[float]
    probes: Optional[Tuple[SpectralProbe, ...]]

    def __post_init__(self) -> None:
        validate_asset_id(self.asset_id)
        if type(self.sample_rate_hz) is not int or not (
                MIN_SAMPLE_RATE_HZ <= self.sample_rate_hz <= MAX_SAMPLE_RATE_HZ):
            raise AudioFilterError(
                "hors_bornes",
                f"sample_rate_hz entier requis dans "
                f"[{MIN_SAMPLE_RATE_HZ}, {MAX_SAMPLE_RATE_HZ}]")
        if type(self.channels) is not int or not 1 <= self.channels <= MAX_CHANNELS:
            raise AudioFilterError(
                "hors_bornes", f"channels entier requis dans [1, {MAX_CHANNELS}]")
        object.__setattr__(self, "duration_s", _num(
            "duration_s", self.duration_s, 1e-9, MAX_DURATION_S, "s"))
        _bool("is_silent", self.is_silent)
        if self.is_silent:
            if any(v is not None for v in (self.sample_peak_dbfs, self.rms_dbfs,
                                           self.integrated_lufs, self.probes)):
                raise AudioFilterError(
                    "mesures_incoherentes",
                    "silence déclaré: pic/RMS/LUFS/sondes doivent être None "
                    "(pas de faux nombre)")
            return
        peak = _num("sample_peak_dbfs", self.sample_peak_dbfs,
                    LEVEL_FLOOR_DBFS, 0.0, "dBFS")
        rms = _num("rms_dbfs", self.rms_dbfs, LEVEL_FLOOR_DBFS, 0.0, "dBFS")
        if rms > peak:
            raise AudioFilterError(
                "mesures_incoherentes", f"rms_dbfs {rms} > sample_peak_dbfs {peak}")
        lufs = None
        if self.integrated_lufs is not None:
            lufs = _num("integrated_lufs", self.integrated_lufs,
                        LEVEL_FLOOR_DBFS, MAX_LUFS, "LUFS")
            if lufs > peak + MAX_LUFS:
                raise AudioFilterError(
                    "mesures_incoherentes",
                    "integrated_lufs > pic + 6 LU (implausible)")
        if isinstance(self.probes, (str, bytes)) or not isinstance(
                self.probes, (list, tuple)):
            raise AudioFilterError(
                "type_invalide", "probes: liste/tuple de SpectralProbe requis "
                "(non-silence)")
        probes = tuple(self.probes)
        if not MIN_PROBES <= len(probes) <= MAX_PROBES:
            raise AudioFilterError(
                "hors_bornes",
                f"probes: {len(probes)} sondes hors [{MIN_PROBES}, {MAX_PROBES}]")
        if any(type(p) is not SpectralProbe for p in probes):
            raise AudioFilterError(
                "type_invalide", "probes: chaque sonde doit être un SpectralProbe exact")
        for i in range(1, len(probes)):
            if probes[i].frequency_hz <= probes[i - 1].frequency_hz:
                raise AudioFilterError(
                    "mesures_incoherentes",
                    "sondes: fréquences strictement croissantes requises "
                    "(doublons refusés)")
        object.__setattr__(self, "sample_peak_dbfs", peak)
        object.__setattr__(self, "rms_dbfs", rms)
        object.__setattr__(self, "integrated_lufs", lufs)
        object.__setattr__(self, "probes", probes)

    def to_dict(self) -> dict:
        return {"asset_id": self.asset_id, "sample_rate_hz": self.sample_rate_hz,
                "channels": self.channels, "duration_s": self.duration_s,
                "is_silent": self.is_silent,
                "sample_peak_dbfs": self.sample_peak_dbfs, "rms_dbfs": self.rms_dbfs,
                "integrated_lufs": self.integrated_lufs,
                "probes": ([p.to_dict() for p in self.probes]
                           if self.probes is not None else None),
                "units": {"sample_rate_hz": "Hz", "duration_s": "s",
                          "sample_peak_dbfs": "dBFS", "rms_dbfs": "dBFS",
                          "integrated_lufs": "LUFS", "frequency_hz": "Hz",
                          "level_dbfs": "dBFS"}}


_CHAIN_UNITS = {"cutoff_hz": "Hz", "order": "order", "q": "Q", "depth_db": "dB"}
_MEAS_UNITS = {"sample_rate_hz": "Hz", "duration_s": "s",
               "sample_peak_dbfs": "dBFS", "rms_dbfs": "dBFS",
               "integrated_lufs": "LUFS", "frequency_hz": "Hz",
               "level_dbfs": "dBFS"}


def validate_chain_dict(d: Any) -> FilterChain:
    _exact_keys("chain", d, {"filters", "units"})
    if d["units"] != _CHAIN_UNITS:
        raise AudioFilterError("unites_invalides", "chain.units: unités exactes requises")
    if not isinstance(d["filters"], list):
        raise AudioFilterError("type_invalide", "chain.filters: liste requise")
    filters = []
    for f in d["filters"]:
        _exact_keys("filter", f, {"filter_type", "cutoff_hz", "order", "q",
                                  "depth_db", "enabled"})
        filters.append(AudioFilter(f["filter_type"], f["cutoff_hz"], f["order"],
                                   f["q"], f["depth_db"], f["enabled"]))
    return FilterChain(tuple(filters))


def validate_measurements_dict(d: Any) -> DeclaredMeasurements:
    _exact_keys("measurements", d,
                {"asset_id", "sample_rate_hz", "channels", "duration_s",
                 "is_silent", "sample_peak_dbfs", "rms_dbfs",
                 "integrated_lufs", "probes", "units"})
    if d["units"] != _MEAS_UNITS:
        raise AudioFilterError(
            "unites_invalides", "measurements.units: unités exactes requises")
    raw = d["probes"]
    if raw is not None and not isinstance(raw, list):
        raise AudioFilterError("type_invalide", "probes: liste ou None requis")
    probes = None
    if raw is not None:
        probes = []
        for p in raw:
            _exact_keys("probe", p, {"frequency_hz", "level_dbfs"})
            probes.append(SpectralProbe(p["frequency_hz"], p["level_dbfs"]))
        probes = tuple(probes)
    return DeclaredMeasurements(
        d["asset_id"], d["sample_rate_hz"], d["channels"], d["duration_s"],
        d["is_silent"], d["sample_peak_dbfs"], d["rms_dbfs"],
        d["integrated_lufs"], probes)
