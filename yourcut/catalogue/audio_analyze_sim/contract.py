"""Contrat analyse audio IA — types, bornes, validation (pur).

Prototype pour YourCut AI by Quantum, transversal au catalogue 1320 :
ligne 531 (clipping), 539/540 (rythme/battements), 553 (LUFS),
560 (locuteurs), 619 (silences). Aucune ligne « analyse audio IA »
unique n'existe dans la matrice : ce contrat fixe la demande commune
avant branchement, sans changer aucun statut.

Aucune E/S, aucun échantillon, aucun processus, aucun chemin, aucune
URL, aucun branchement moteur/UI/MCP (MCP en dernier). L'appelant
désigne l'audio par ``asset_id`` et fournit des mesures *déclarées* ;
**aucune analyse réelle n'est effectuée ici**. Hors périmètre refusé
par construction (analyses inconnues) : transcription, émotion,
identification nominative d'un locuteur (seule une diarisation
anonyme ``locuteur_N`` avec consentement voix est contractée).

Fail-closed, jamais de clamp silencieux : hors bornes, NaN/infini,
booléen déguisé en nombre, champ inconnu/manquant, unité fausse,
licence modèle ou poids inconnue/non admise, consentement voix
absent pour les locuteurs => ``AudioAnalyzeError`` typée. La
déclaration de licence n'est pas une preuve : sa vérification réelle
reste hors prototype (voir doc).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional, Tuple

__all__ = [
    "ANALYSES", "ASSET_ID_RE", "ENGINE_KINDS", "LABELS_SEGMENTS",
    "LICENCES_PERMISSIVES", "MEASURE_FLOOR_DBFS", "SEGMENT_ANALYSES",
    "TONALITES", "AnalyseParams", "AnalyzeRequest", "AudioAnalyzeError",
    "DeclaredMeasurements", "ModelDescriptor", "validate_asset_id",
    "validate_measurements_dict", "validate_request_dict",
]

MEASURE_FLOOR_DBFS = -90.0
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
# Ordre canonique : la demande est normalisée dans cet ordre.
ANALYSES = (
    "loudness", "cretes_clipping", "silences", "parole_musique",
    "tempo_battements", "tonalite", "bruit_fond", "locuteurs",
)
SEGMENT_ANALYSES = frozenset({"silences", "parole_musique", "locuteurs"})
LABELS_SEGMENTS = {
    "silences": frozenset({"silence"}),
    "parole_musique": frozenset({"parole", "musique", "bruit", "mixte"}),
    # locuteurs : locuteur_1..locuteur_32, jamais un nom (voir results.py)
}
TONALITES = frozenset(
    f"{note}_{mode}"
    for note in ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A",
                 "A#", "B")
    for mode in ("majeur", "mineur"))
ENGINE_KINDS = frozenset({"modele_ia_local", "dsp_classique", "moteur_separe"})
LICENCES_PERMISSIVES = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0"})
_LICENCES_SEPAREES = frozenset(
    {"GPL-2.0-only", "GPL-3.0-only", "AGPL-3.0-only",
     "GPL-2.0-or-later", "GPL-3.0-or-later", "AGPL-3.0-or-later"})


class AudioAnalyzeError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _num(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AudioAnalyzeError(
            "type_invalide",
            f"{name} doit être un nombre ({unit}), reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v):
        raise AudioAnalyzeError(
            "valeur_non_finie", f"{name}={value!r} refusé (NaN/infini, {unit})")
    if v < lo or v > hi:
        raise AudioAnalyzeError(
            "hors_bornes",
            f"{name}={v} {unit} hors bornes [{lo}, {hi}] — aucun clamp")
    return v


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise AudioAnalyzeError(
            "type_invalide", f"{name} doit être un booléen, reçu {type(value).__name__}")
    return value


def _int(name: str, value: Any, lo: int, hi: int, unit: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AudioAnalyzeError(
            "type_invalide", f"{name} doit être un entier ({unit})")
    if value < lo or value > hi:
        raise AudioAnalyzeError(
            "hors_bornes", f"{name}={value} {unit} hors bornes [{lo}, {hi}]")
    return value


def validate_asset_id(value: Any, champ: str = "asset_id") -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise AudioAnalyzeError(
            "asset_id_invalide",
            f"{champ}={value!r} refusé : identifiant d'asset attendu "
            "(lettres/chiffres/._-, 128 max, jamais un chemin ni une URL)")
    return value


def _check_licence(champ: str, value: Any, engine_kind: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AudioAnalyzeError(
            "licence_modele_inconnue",
            f"{champ} absente : refus (aucun défaut implicite)")
    licence = value.strip()
    if licence in _LICENCES_SEPAREES:
        if engine_kind != "moteur_separe":
            raise AudioAnalyzeError(
                "licence_moteur_separe_requis",
                f"{champ} {licence} : moteur séparé requis, "
                "chargement en processus refusé")
        return licence
    if licence not in LICENCES_PERMISSIVES:
        raise AudioAnalyzeError(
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
        if not isinstance(self.engine_kind, str) or \
                self.engine_kind not in ENGINE_KINDS:
            raise AudioAnalyzeError(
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
            raise AudioAnalyzeError(
                "champs_invalides",
                f"model : champs exacts {sorted(expected)} requis "
                "(aucun chemin/URL/champ libre admis)")
        return cls(**data)


@dataclass(frozen=True)
class AnalyseParams:
    """Paramètres bornés. Aucune valeur n'est clampée : refus si hors bornes."""

    analyses: Tuple[str, ...] = ("loudness", "silences")
    window_ms: int = 1000          # fenêtre d'analyse [50, 5000] ms
    hop_ms: int = 500              # pas entre fenêtres [10, window_ms] ms
    min_confidence: float = 0.5    # seuil de confiance des segments [0, 1]
    min_segment_ms: int = 500      # durée minimale d'un segment [100, 10000] ms
    max_segments: int = 1000       # plafond de segments rendus [1, 10000]
    consentement_voix: bool = False  # requis si et seulement si « locuteurs »

    UNITS = {"window_ms": "ms", "hop_ms": "ms", "min_confidence": "ratio",
             "min_segment_ms": "ms"}

    def __post_init__(self) -> None:
        if isinstance(self.analyses, str) or not isinstance(
                self.analyses, (tuple, list)):
            raise AudioAnalyzeError(
                "type_invalide", "analyses doit être une liste/tuple de noms")
        analyses = tuple(self.analyses)
        if len(analyses) > len(ANALYSES):
            raise AudioAnalyzeError(
                "analyses_dupliquees",
                f"{len(analyses)} analyses > {len(ANALYSES)} admises : refus")
        if not analyses:
            raise AudioAnalyzeError(
                "analyses_vides", "au moins une analyse requise : refus du vide")
        inconnues = [a for a in analyses if a not in ANALYSES]
        if inconnues:
            raise AudioAnalyzeError(
                "analyse_inconnue",
                f"analyses inconnues/hors périmètre {inconnues!r} : refus "
                f"(admises : {list(ANALYSES)} ; transcription, émotion et "
                "identification nominative hors contrat)")
        if len(set(analyses)) != len(analyses):
            raise AudioAnalyzeError(
                "analyses_dupliquees", "analyse en double : refus")
        object.__setattr__(
            self, "analyses",
            tuple(a for a in ANALYSES if a in set(analyses)))
        _int("window_ms", self.window_ms, 50, 5000, "ms")
        _int("hop_ms", self.hop_ms, 10, 5000, "ms")
        if self.hop_ms > self.window_ms:
            raise AudioAnalyzeError(
                "hors_bornes", "hop_ms doit être <= window_ms (trous refusés)")
        object.__setattr__(self, "min_confidence", _num(
            "min_confidence", self.min_confidence, 0.0, 1.0, "ratio"))
        _int("min_segment_ms", self.min_segment_ms, 100, 10000, "ms")
        _int("max_segments", self.max_segments, 1, 10000, "segments")
        _bool("consentement_voix", self.consentement_voix)
        if "locuteurs" in self.analyses and not self.consentement_voix:
            raise AudioAnalyzeError(
                "consentement_voix_requis",
                "analyse « locuteurs » sans consentement_voix=True : refus "
                "(diarisation anonyme seulement, jamais d'identification)")
        if "locuteurs" not in self.analyses and self.consentement_voix:
            raise AudioAnalyzeError(
                "consentement_superflu",
                "consentement_voix=True sans analyse « locuteurs » : refus "
                "(minimisation : pas de consentement collecté sans usage)")

    def to_dict(self) -> dict[str, Any]:
        return {"analyses": list(self.analyses), "window_ms": self.window_ms,
                "hop_ms": self.hop_ms, "min_confidence": self.min_confidence,
                "min_segment_ms": self.min_segment_ms,
                "max_segments": self.max_segments,
                "consentement_voix": self.consentement_voix,
                "units": dict(self.UNITS)}

    @classmethod
    def from_dict(cls, data: Any) -> "AnalyseParams":
        if not isinstance(data, dict):
            raise AudioAnalyzeError("type_invalide", "params doit être un objet")
        data = dict(data)
        if "units" in data:
            if data.pop("units") != cls.UNITS:
                raise AudioAnalyzeError(
                    "champs_invalides", "params.units différent du contrat : refus")
        expected = {"analyses", "window_ms", "hop_ms", "min_confidence",
                    "min_segment_ms", "max_segments", "consentement_voix"}
        if set(data) != expected:
            raise AudioAnalyzeError(
                "champs_invalides",
                f"params : champs {sorted(data)} != {sorted(expected)}")
        return cls(**data)


@dataclass(frozen=True)
class DeclaredMeasurements:
    """Mesures déclarées par l'appelant — provenance non prouvée ici.

    ``silence=True`` impose niveaux/LUFS/crête vraie à ``None`` (aucun
    faux nombre), ratios parole/musique à ``None`` ou 0, ratio silence
    à ``None`` ou 1. Hors silence, pic/RMS/plancher sont requis ;
    LUFS, crête vraie, ratios et voix sont optionnels (``None`` =
    inconnu, jamais inventé).
    """

    asset_id: str
    sample_rate_hz: int
    channels: int
    duration_s: float
    silence: bool = False
    peak_dbfs: Optional[float] = None
    rms_dbfs: Optional[float] = None
    noise_floor_dbfs: Optional[float] = None
    voice_rms_dbfs: Optional[float] = None
    integrated_lufs: Optional[float] = None
    true_peak_dbtp: Optional[float] = None
    clipping_ratio: Optional[float] = None
    silence_ratio: Optional[float] = None
    speech_ratio: Optional[float] = None
    music_ratio: Optional[float] = None

    UNITS = {"sample_rate_hz": "Hz", "duration_s": "s",
             "peak_dbfs": "dBFS", "rms_dbfs": "dBFS",
             "noise_floor_dbfs": "dBFS", "voice_rms_dbfs": "dBFS",
             "integrated_lufs": "LUFS", "true_peak_dbtp": "dBTP",
             "clipping_ratio": "ratio", "silence_ratio": "ratio",
             "speech_ratio": "ratio", "music_ratio": "ratio"}

    def __post_init__(self) -> None:
        validate_asset_id(self.asset_id)
        _int("sample_rate_hz", self.sample_rate_hz, 8000, 192000, "Hz")
        _int("channels", self.channels, 1, 8, "canaux")
        object.__setattr__(self, "duration_s",
                           _num("duration_s", self.duration_s, 0.01, 86400.0, "s"))
        _bool("silence", self.silence)
        bornes = {
            "peak_dbfs": (MEASURE_FLOOR_DBFS, 0.0, "dBFS"),
            "rms_dbfs": (MEASURE_FLOOR_DBFS, 0.0, "dBFS"),
            "noise_floor_dbfs": (MEASURE_FLOOR_DBFS, 0.0, "dBFS"),
            "voice_rms_dbfs": (MEASURE_FLOOR_DBFS, 0.0, "dBFS"),
            "integrated_lufs": (-70.0, 0.0, "LUFS"),
            "true_peak_dbtp": (MEASURE_FLOOR_DBFS, 6.0, "dBTP"),
            "clipping_ratio": (0.0, 1.0, "ratio"),
            "silence_ratio": (0.0, 1.0, "ratio"),
            "speech_ratio": (0.0, 1.0, "ratio"),
            "music_ratio": (0.0, 1.0, "ratio"),
        }
        for name, (lo, hi, unit) in bornes.items():
            v = getattr(self, name)
            if v is not None:
                object.__setattr__(self, name, _num(name, v, lo, hi, unit))
        if self.silence:
            niveaux = ("peak_dbfs", "rms_dbfs", "noise_floor_dbfs",
                       "voice_rms_dbfs", "integrated_lufs", "true_peak_dbtp")
            if any(getattr(self, n) is not None for n in niveaux):
                raise AudioAnalyzeError(
                    "mesures_incoherentes",
                    "silence déclaré : niveaux/LUFS/crête vraie doivent être None")
            if self.clipping_ratio not in (None, 0.0):
                raise AudioAnalyzeError(
                    "mesures_incoherentes", "silence déclaré : clipping_ratio > 0")
            if self.silence_ratio not in (None, 1.0):
                raise AudioAnalyzeError(
                    "mesures_incoherentes", "silence déclaré : silence_ratio != 1")
            if self.speech_ratio not in (None, 0.0) or \
                    self.music_ratio not in (None, 0.0):
                raise AudioAnalyzeError(
                    "mesures_incoherentes",
                    "silence déclaré : parole/musique doivent être None ou 0")
            return
        for name in ("peak_dbfs", "rms_dbfs", "noise_floor_dbfs"):
            if getattr(self, name) is None:
                raise AudioAnalyzeError(
                    "mesures_incoherentes", f"{name} requis hors silence")
        if self.rms_dbfs > self.peak_dbfs:
            raise AudioAnalyzeError("mesures_incoherentes", "rms_dbfs > peak_dbfs")
        if self.noise_floor_dbfs > self.rms_dbfs:
            raise AudioAnalyzeError(
                "mesures_incoherentes", "noise_floor_dbfs > rms_dbfs")
        if self.voice_rms_dbfs is not None and self.voice_rms_dbfs > self.peak_dbfs:
            raise AudioAnalyzeError(
                "mesures_incoherentes", "voice_rms_dbfs > peak_dbfs")
        if self.true_peak_dbtp is not None and \
                self.true_peak_dbtp < self.peak_dbfs:
            raise AudioAnalyzeError(
                "mesures_incoherentes",
                "true_peak_dbtp < peak_dbfs : crête vraie incohérente")
        if self.clipping_ratio not in (None, 0.0) and self.peak_dbfs < -0.3:
            raise AudioAnalyzeError(
                "mesures_incoherentes",
                "clipping_ratio > 0 mais peak_dbfs < -0,3 dBFS : incohérent")
        if self.silence_ratio == 1.0:
            raise AudioAnalyzeError(
                "mesures_incoherentes",
                "silence_ratio=1 hors silence déclaré : incohérent")
        # Ratios de durée disjoints par définition du contrat.
        ratios = [r for r in (self.silence_ratio, self.speech_ratio,
                              self.music_ratio) if r is not None]
        if sum(ratios) > 1.0 + 1e-9:
            raise AudioAnalyzeError(
                "mesures_incoherentes",
                "silence_ratio + speech_ratio + music_ratio > 1 "
                "(ratios disjoints)")

    @property
    def declared_snr_db(self) -> Optional[float]:
        """SNR voix déclaré (voix − plancher), None si voix inconnue."""
        if self.voice_rms_dbfs is None or self.noise_floor_dbfs is None:
            return None
        return self.voice_rms_dbfs - self.noise_floor_dbfs

    @property
    def global_snr_db(self) -> Optional[float]:
        """Écart RMS global − plancher déclaré, None en silence."""
        if self.rms_dbfs is None or self.noise_floor_dbfs is None:
            return None
        return self.rms_dbfs - self.noise_floor_dbfs

    def to_dict(self) -> dict[str, Any]:
        data = {name: getattr(self, name) for name in (
            "asset_id", "sample_rate_hz", "channels", "duration_s", "silence",
            "peak_dbfs", "rms_dbfs", "noise_floor_dbfs", "voice_rms_dbfs",
            "integrated_lufs", "true_peak_dbtp", "clipping_ratio",
            "silence_ratio", "speech_ratio", "music_ratio")}
        data["units"] = dict(self.UNITS)
        return data

    @classmethod
    def from_dict(cls, data: Any) -> "DeclaredMeasurements":
        return validate_measurements_dict(data)


def validate_measurements_dict(data: Any) -> DeclaredMeasurements:
    if not isinstance(data, dict):
        raise AudioAnalyzeError("type_invalide", "measurements doit être un objet")
    data = dict(data)
    if "units" in data:
        if data.pop("units") != DeclaredMeasurements.UNITS:
            raise AudioAnalyzeError(
                "champs_invalides", "measurements.units différent du contrat : refus")
    expected = {"asset_id", "sample_rate_hz", "channels", "duration_s",
                "silence", "peak_dbfs", "rms_dbfs", "noise_floor_dbfs",
                "voice_rms_dbfs", "integrated_lufs", "true_peak_dbtp",
                "clipping_ratio", "silence_ratio", "speech_ratio", "music_ratio"}
    if set(data) != expected:
        raise AudioAnalyzeError(
            "champs_invalides",
            f"measurements : champs {sorted(data)} != {sorted(expected)}")
    return DeclaredMeasurements(**data)


@dataclass(frozen=True)
class AnalyzeRequest:
    """Demande complète, lecture seule : aucun asset de sortie (analyse)."""

    asset_id: str
    model: ModelDescriptor
    params: AnalyseParams
    measurements: DeclaredMeasurements

    def __post_init__(self) -> None:
        validate_asset_id(self.asset_id)
        for name, typ in (("model", ModelDescriptor), ("params", AnalyseParams),
                          ("measurements", DeclaredMeasurements)):
            if type(getattr(self, name)) is not typ:
                raise AudioAnalyzeError(
                    "type_invalide", f"{name} doit être un {typ.__name__} exact")
        if self.measurements.asset_id != self.asset_id:
            raise AudioAnalyzeError(
                "mesures_incoherentes",
                "measurements.asset_id != asset_id : mesures d'un autre asset")
        if SEGMENT_ANALYSES & set(self.params.analyses) and \
                self.params.min_segment_ms > self.measurements.duration_s * 1000.0:
            raise AudioAnalyzeError(
                "hors_bornes",
                "min_segment_ms > durée déclarée : aucun segment possible, refus")

    def to_dict(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "model": self.model.to_dict(),
                "params": self.params.to_dict(),
                "measurements": self.measurements.to_dict()}


def validate_request_dict(data: Any) -> AnalyzeRequest:
    if not isinstance(data, dict):
        raise AudioAnalyzeError("type_invalide", "request doit être un objet")
    expected = {"asset_id", "model", "params", "measurements"}
    if set(data) != expected:
        raise AudioAnalyzeError(
            "champs_invalides",
            f"request : champs {sorted(data)} != {sorted(expected)} "
            "(asset_id seulement : aucun path/url/filter admis)")
    return AnalyzeRequest(
        asset_id=data["asset_id"],
        model=ModelDescriptor.from_dict(data["model"]),
        params=AnalyseParams.from_dict(data["params"]),
        measurements=validate_measurements_dict(data["measurements"]))
