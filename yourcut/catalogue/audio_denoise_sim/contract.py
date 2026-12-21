"""Contrat réduction de bruit audio IA — types, bornes, validation (pur).

Prototype pour YourCut AI by Quantum, catalogue 1320 lignes 521
(``yourcut.audio.noise_reduce``) et 524
(``yourcut.audio.background_noise_remove``) : aucune E/S, aucun
échantillon, aucun processus, aucun chemin, aucune URL, aucun filtre
libre, aucun branchement moteur/UI/MCP (MCP en dernier). L'appelant
désigne l'audio par ``asset_id`` et fournit des mesures *déclarées*.

Fail-closed, jamais de clamp silencieux : hors bornes, NaN/infini,
booléen déguisé en nombre, champ inconnu/manquant, unité fausse,
licence modèle ou poids inconnue/non admise => ``AudioDenoiseError``
typée. La déclaration de licence n'est pas une preuve : sa
vérification réelle reste hors prototype (voir doc).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional

__all__ = [
    "ASSET_ID_RE", "ENGINE_KINDS", "LICENCES_PERMISSIVES",
    "MEASURE_FLOOR_DBFS", "MODES", "NOISE_TYPES",
    "AudioDenoiseError", "DeclaredMeasurements", "DenoiseParams",
    "DenoiseRequest", "ModelDescriptor", "validate_asset_id",
    "validate_measurements_dict", "validate_request_dict",
]

MEASURE_FLOOR_DBFS = -90.0
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MODES = frozenset({"stationnaire", "non_stationnaire", "voix_isolee"})
NOISE_TYPES = frozenset(
    {"stationnaire", "non_stationnaire", "ronflement", "vent", "inconnu"})
ENGINE_KINDS = frozenset({"modele_ia_local", "dsp_classique", "moteur_separe"})
LICENCES_PERMISSIVES = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0"})
_LICENCES_SEPAREES = frozenset(
    {"GPL-2.0-only", "GPL-3.0-only", "AGPL-3.0-only",
     "GPL-2.0-or-later", "GPL-3.0-or-later", "AGPL-3.0-or-later"})


class AudioDenoiseError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _num(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AudioDenoiseError(
            "type_invalide",
            f"{name} doit être un nombre ({unit}), reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v):
        raise AudioDenoiseError(
            "valeur_non_finie", f"{name}={value!r} refusé (NaN/infini, {unit})")
    if v < lo or v > hi:
        raise AudioDenoiseError(
            "hors_bornes",
            f"{name}={v} {unit} hors bornes [{lo}, {hi}] — aucun clamp")
    return v


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise AudioDenoiseError(
            "type_invalide", f"{name} doit être un booléen, reçu {type(value).__name__}")
    return value


def _int(name: str, value: Any, lo: int, hi: int, unit: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AudioDenoiseError(
            "type_invalide", f"{name} doit être un entier ({unit})")
    if value < lo or value > hi:
        raise AudioDenoiseError(
            "hors_bornes", f"{name}={value} {unit} hors bornes [{lo}, {hi}]")
    return value


def validate_asset_id(value: Any, champ: str = "asset_id") -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise AudioDenoiseError(
            "asset_id_invalide",
            f"{champ}={value!r} refusé : identifiant d'asset attendu "
            "(lettres/chiffres/._-, 128 max, jamais un chemin ni une URL)")
    return value


def _check_licence(champ: str, value: Any, engine_kind: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AudioDenoiseError(
            "licence_modele_inconnue",
            f"{champ} absente : refus (aucun défaut implicite)")
    licence = value.strip()
    if licence in _LICENCES_SEPAREES:
        if engine_kind != "moteur_separe":
            raise AudioDenoiseError(
                "licence_moteur_separe_requis",
                f"{champ} {licence} : moteur séparé requis, "
                "chargement en processus refusé")
        return licence
    if licence not in LICENCES_PERMISSIVES:
        raise AudioDenoiseError(
            "licence_modele_inconnue",
            f"{champ} {licence!r} inconnue/non admise : refus "
            f"(ex. NC/ND/propriétaire refusées). Admises : "
            f"{sorted(LICENCES_PERMISSIVES)} ou copyleft en moteur séparé")
    return licence


@dataclass(frozen=True)
class ModelDescriptor:
    """Modèle déclaré : licence du code ET des poids, toutes deux requises."""

    model_id: str
    licence_spdx: str
    poids_licence_spdx: str
    engine_kind: str = "modele_ia_local"

    def __post_init__(self) -> None:
        validate_asset_id(self.model_id, "model_id")
        if self.engine_kind not in ENGINE_KINDS:
            raise AudioDenoiseError(
                "type_invalide",
                f"engine_kind={self.engine_kind!r} refusé, attendu {sorted(ENGINE_KINDS)}")
        object.__setattr__(self, "licence_spdx", _check_licence(
            "licence_spdx", self.licence_spdx, self.engine_kind))
        object.__setattr__(self, "poids_licence_spdx", _check_licence(
            "poids_licence_spdx", self.poids_licence_spdx, self.engine_kind))

    @property
    def separate_engine_required(self) -> bool:
        return self.engine_kind == "moteur_separe"

    def to_dict(self) -> dict[str, Any]:
        return {"model_id": self.model_id, "licence_spdx": self.licence_spdx,
                "poids_licence_spdx": self.poids_licence_spdx,
                "engine_kind": self.engine_kind}

    @classmethod
    def from_dict(cls, data: Any) -> "ModelDescriptor":
        expected = {"model_id", "licence_spdx", "poids_licence_spdx", "engine_kind"}
        if not isinstance(data, dict) or set(data) != expected:
            raise AudioDenoiseError(
                "champs_invalides",
                f"model : champs exacts {sorted(expected)} requis "
                "(aucun chemin/URL/champ libre admis)")
        return cls(**data)


@dataclass(frozen=True)
class DenoiseParams:
    """Paramètres bornés. Aucune valeur n'est clampée : refus si hors bornes."""

    mode: str = "non_stationnaire"
    strength: float = 0.7              # force globale [0, 1]
    max_attenuation_db: float = 18.0   # atténuation max du bruit, dB
    wet_mix: float = 1.0               # part traitée [0, 1], 0 = sec
    sensitivity_db: float = 6.0        # marge au-dessus du plancher, dB
    low_cut_hz: float = 60.0           # sous cette fréquence, pas de voix visée
    high_cut_hz: float = 16000.0       # au-dessus, hors bande traitée
    preserve_voice: bool = True
    preserve_transients: bool = True

    _BOUNDS = {
        "strength": (0.0, 1.0, "ratio"),
        "max_attenuation_db": (0.0, 30.0, "dB"),
        "wet_mix": (0.0, 1.0, "ratio"),
        "sensitivity_db": (0.0, 24.0, "dB"),
        "low_cut_hz": (20.0, 500.0, "Hz"),
        "high_cut_hz": (1000.0, 24000.0, "Hz"),
    }
    UNITS = {"strength": "ratio", "max_attenuation_db": "dB",
             "wet_mix": "ratio", "sensitivity_db": "dB",
             "low_cut_hz": "Hz", "high_cut_hz": "Hz"}

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise AudioDenoiseError(
                "type_invalide", f"mode={self.mode!r} refusé, attendu {sorted(MODES)}")
        for name, (lo, hi, unit) in self._BOUNDS.items():
            object.__setattr__(self, name, _num(name, getattr(self, name), lo, hi, unit))
        if self.low_cut_hz >= self.high_cut_hz:
            raise AudioDenoiseError(
                "hors_bornes", "low_cut_hz doit être < high_cut_hz")
        _bool("preserve_voice", self.preserve_voice)
        _bool("preserve_transients", self.preserve_transients)

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "strength": self.strength,
                "max_attenuation_db": self.max_attenuation_db,
                "wet_mix": self.wet_mix, "sensitivity_db": self.sensitivity_db,
                "low_cut_hz": self.low_cut_hz, "high_cut_hz": self.high_cut_hz,
                "preserve_voice": self.preserve_voice,
                "preserve_transients": self.preserve_transients,
                "units": dict(self.UNITS)}

    @classmethod
    def from_dict(cls, data: Any) -> "DenoiseParams":
        if not isinstance(data, dict):
            raise AudioDenoiseError("type_invalide", "params doit être un objet")
        data = dict(data)
        if "units" in data:
            if data.pop("units") != cls.UNITS:
                raise AudioDenoiseError(
                    "champs_invalides", "params.units différent du contrat : refus")
        expected = {"mode", "strength", "max_attenuation_db", "wet_mix",
                    "sensitivity_db", "low_cut_hz", "high_cut_hz",
                    "preserve_voice", "preserve_transients"}
        if set(data) != expected:
            raise AudioDenoiseError(
                "champs_invalides",
                f"params : champs {sorted(data)} != {sorted(expected)}")
        return cls(**data)


@dataclass(frozen=True)
class DeclaredMeasurements:
    """Mesures déclarées par l'appelant — provenance non prouvée ici.

    ``silence=True`` impose pic/RMS/bruit/voix à ``None`` (aucun faux
    nombre). Sinon pic, RMS global et plancher de bruit sont requis ;
    la voix est optionnelle (``None`` = inconnue, jamais inventée).
    """

    asset_id: str
    sample_rate_hz: int
    channels: int
    duration_s: float
    noise_type: str
    silence: bool = False
    peak_dbfs: Optional[float] = None
    rms_dbfs: Optional[float] = None
    noise_floor_dbfs: Optional[float] = None
    voice_rms_dbfs: Optional[float] = None

    def __post_init__(self) -> None:
        validate_asset_id(self.asset_id)
        _int("sample_rate_hz", self.sample_rate_hz, 8000, 192000, "Hz")
        _int("channels", self.channels, 1, 2, "canaux")
        object.__setattr__(self, "duration_s",
                           _num("duration_s", self.duration_s, 0.01, 86400.0, "s"))
        if self.noise_type not in NOISE_TYPES:
            raise AudioDenoiseError(
                "type_invalide",
                f"noise_type={self.noise_type!r} refusé, attendu {sorted(NOISE_TYPES)}")
        _bool("silence", self.silence)
        levels = ("peak_dbfs", "rms_dbfs", "noise_floor_dbfs", "voice_rms_dbfs")
        if self.silence:
            if any(getattr(self, n) is not None for n in levels):
                raise AudioDenoiseError(
                    "mesures_incoherentes",
                    "silence déclaré : tous les niveaux doivent être None")
            return
        for name in ("peak_dbfs", "rms_dbfs", "noise_floor_dbfs"):
            if getattr(self, name) is None:
                raise AudioDenoiseError(
                    "mesures_incoherentes", f"{name} requis hors silence")
        for name in levels:
            v = getattr(self, name)
            if v is not None:
                object.__setattr__(
                    self, name, _num(name, v, MEASURE_FLOOR_DBFS, 0.0, "dBFS"))
        if self.rms_dbfs > self.peak_dbfs:
            raise AudioDenoiseError("mesures_incoherentes", "rms_dbfs > peak_dbfs")
        if self.noise_floor_dbfs > self.rms_dbfs:
            raise AudioDenoiseError(
                "mesures_incoherentes", "noise_floor_dbfs > rms_dbfs")
        if self.voice_rms_dbfs is not None and self.voice_rms_dbfs > self.peak_dbfs:
            raise AudioDenoiseError(
                "mesures_incoherentes", "voice_rms_dbfs > peak_dbfs")

    @property
    def declared_snr_db(self) -> Optional[float]:
        if self.voice_rms_dbfs is None or self.noise_floor_dbfs is None:
            return None
        return self.voice_rms_dbfs - self.noise_floor_dbfs

    def to_dict(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "sample_rate_hz": self.sample_rate_hz,
                "channels": self.channels, "duration_s": self.duration_s,
                "noise_type": self.noise_type, "silence": self.silence,
                "peak_dbfs": self.peak_dbfs, "rms_dbfs": self.rms_dbfs,
                "noise_floor_dbfs": self.noise_floor_dbfs,
                "voice_rms_dbfs": self.voice_rms_dbfs,
                "units": {"sample_rate_hz": "Hz", "duration_s": "s",
                          "peak_dbfs": "dBFS", "rms_dbfs": "dBFS",
                          "noise_floor_dbfs": "dBFS", "voice_rms_dbfs": "dBFS"}}

    @classmethod
    def from_dict(cls, data: Any) -> "DeclaredMeasurements":
        return validate_measurements_dict(data)


def _measurements_from(data: dict) -> DeclaredMeasurements:
    expected = {"asset_id", "sample_rate_hz", "channels", "duration_s",
                "noise_type", "silence", "peak_dbfs", "rms_dbfs",
                "noise_floor_dbfs", "voice_rms_dbfs"}
    if set(data) != expected:
        raise AudioDenoiseError(
            "champs_invalides",
            f"measurements : champs {sorted(data)} != {sorted(expected)}")
    return DeclaredMeasurements(**data)


def validate_measurements_dict(data: Any) -> DeclaredMeasurements:
    if not isinstance(data, dict):
        raise AudioDenoiseError("type_invalide", "measurements doit être un objet")
    data = dict(data)
    if "units" in data:
        expected_units = DeclaredMeasurements(
            asset_id="x", sample_rate_hz=48000, channels=1, duration_s=1.0,
            noise_type="inconnu", silence=True).to_dict()["units"]
        if data.pop("units") != expected_units:
            raise AudioDenoiseError(
                "champs_invalides", "measurements.units différent du contrat : refus")
    return _measurements_from(data)


@dataclass(frozen=True)
class DenoiseRequest:
    """Demande complète, jamais destructrice : sortie = asset dérivé distinct."""

    source_asset_id: str
    output_asset_id: str
    model: ModelDescriptor
    params: DenoiseParams
    measurements: DeclaredMeasurements

    def __post_init__(self) -> None:
        validate_asset_id(self.source_asset_id, "source_asset_id")
        validate_asset_id(self.output_asset_id, "output_asset_id")
        if self.source_asset_id == self.output_asset_id:
            raise AudioDenoiseError(
                "ecrasement_original_refuse",
                "output == source : écrasement de l'original refusé")
        for name, typ in (("model", ModelDescriptor), ("params", DenoiseParams),
                          ("measurements", DeclaredMeasurements)):
            if type(getattr(self, name)) is not typ:
                raise AudioDenoiseError(
                    "type_invalide", f"{name} doit être un {typ.__name__} exact")
        if self.measurements.asset_id != self.source_asset_id:
            raise AudioDenoiseError(
                "mesures_incoherentes",
                "measurements.asset_id != source_asset_id : mesures d'un autre asset")
        nyquist = self.measurements.sample_rate_hz / 2
        if self.params.high_cut_hz >= nyquist:
            raise AudioDenoiseError(
                "hors_bornes",
                f"high_cut_hz={self.params.high_cut_hz} >= Nyquist {nyquist} Hz "
                "de la fréquence déclarée")

    def to_dict(self) -> dict[str, Any]:
        return {"source_asset_id": self.source_asset_id,
                "output_asset_id": self.output_asset_id,
                "model": self.model.to_dict(), "params": self.params.to_dict(),
                "measurements": self.measurements.to_dict()}


def validate_request_dict(data: Any) -> DenoiseRequest:
    if not isinstance(data, dict):
        raise AudioDenoiseError("type_invalide", "request doit être un objet")
    expected = {"source_asset_id", "output_asset_id", "model", "params",
                "measurements"}
    if set(data) != expected:
        raise AudioDenoiseError(
            "champs_invalides",
            f"request : champs {sorted(data)} != {sorted(expected)} "
            "(asset_id seulement : aucun path/url/filter admis)")
    return DenoiseRequest(
        source_asset_id=data["source_asset_id"],
        output_asset_id=data["output_asset_id"],
        model=ModelDescriptor.from_dict(data["model"]),
        params=DenoiseParams.from_dict(data["params"]),
        measurements=validate_measurements_dict(data["measurements"]))
