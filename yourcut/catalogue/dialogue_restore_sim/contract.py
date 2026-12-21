"""Contrat restauration dialogue audio — types, bornes, validation (pur).

Prototype de contrat pour YourCut AI by Quantum : aucune E/S, aucun
processus, aucun chemin, aucune URL, aucune chaîne de filtre libre,
aucun branchement moteur/UI/MCP (le MCP reste la dernière étape).
L'appelant désigne l'audio par ``asset_id`` seulement et fournit des
échantillons normalisés (1.0 = 0 dBFS) pour la simulation.

Règles fail-closed, sans exception silencieuse :

- paramètres typés et bornés : hors bornes, NaN, infini, booléen
  déguisé en nombre ou type faux => ``DialogueRestoreError`` typée,
  jamais de clamp silencieux (en particulier ``strength`` / force) ;
- modèle déclaré obligatoirement : licence inconnue, absente ou hors
  liste permissive => refus ; GPL/AGPL => refus en processus (moteur
  séparé requis, politique YourCut), jamais d'acceptation implicite ;
- source et sortie sont deux ``asset_id`` distincts : la restauration
  produit un asset dérivé, elle n'écrase jamais l'original ;
- un niveau sous le plancher de mesure vaut ``None`` + drapeau, pas un
  faux nombre clampé.
"""

from __future__ import annotations

import hashlib
import math
import re
import struct
from dataclasses import dataclass
from typing import Any, Optional, Sequence

__all__ = [
    "ASSET_ID_RE",
    "LICENCES_PERMISSIVES",
    "MAX_ABS_SAMPLE",
    "MAX_CHANNELS",
    "MAX_SAMPLES_PER_CHANNEL",
    "MAX_SAMPLE_RATE_HZ",
    "MEASURE_FLOOR_DB",
    "MIN_SAMPLES_PER_CHANNEL",
    "MIN_SAMPLE_RATE_HZ",
    "DialogueRestoreError",
    "DialogueRestoreParams",
    "MeasureWindow",
    "ModelDescriptor",
    "RestoreRequest",
    "canonical_samples_hash",
    "validate_asset_id",
    "validate_channels",
    "validate_sample_rate_hz",
]

MIN_SAMPLE_RATE_HZ = 8_000
MAX_SAMPLE_RATE_HZ = 192_000
MAX_CHANNELS = 2
MIN_SAMPLES_PER_CHANNEL = 256
# Prototype pur Python : l'appelant découpe les signaux plus longs.
MAX_SAMPLES_PER_CHANNEL = 480_000
MAX_ABS_SAMPLE = 4.0  # +12,04 dBFS ; au-delà, erreur d'appelant
MEASURE_FLOOR_DB = -90.0

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

# Licences acceptées pour un modèle chargé en processus. Toute autre
# valeur — inconnue, vide, propriétaire, ou copyleft fort (moteur
# séparé requis) — est refusée. La déclaration n'est pas une preuve :
# la vérification réelle de la licence du modèle reste à faire hors
# prototype (voir doc).
LICENCES_PERMISSIVES = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}
)
_LICENCES_MOTEUR_SEPARE = frozenset(
    {"GPL-2.0-only", "GPL-3.0-only", "AGPL-3.0-only",
     "GPL-2.0-or-later", "GPL-3.0-or-later", "AGPL-3.0-or-later"}
)
ENGINE_KINDS = frozenset({"dsp_classique", "modele_ia_local"})


class DialogueRestoreError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_number(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DialogueRestoreError(
            "type_invalide",
            f"{name} doit être un nombre ({unit}), reçu {type(value).__name__}",
        )
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        raise DialogueRestoreError(
            "valeur_non_finie", f"{name}={value!r} refusé (NaN/infini, {unit})"
        )
    if v < lo or v > hi:
        raise DialogueRestoreError(
            "hors_bornes",
            f"{name}={v} {unit} hors bornes [{lo}, {hi}] — aucun clamp silencieux",
        )
    return v


def _check_bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise DialogueRestoreError(
            "type_invalide", f"{name} doit être un booléen, reçu {type(value).__name__}"
        )
    return value


def validate_sample_rate_hz(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DialogueRestoreError(
            "type_invalide", "sample_rate_hz doit être un entier (Hz)"
        )
    if value < MIN_SAMPLE_RATE_HZ or value > MAX_SAMPLE_RATE_HZ:
        raise DialogueRestoreError(
            "hors_bornes",
            f"sample_rate_hz={value} Hz hors bornes "
            f"[{MIN_SAMPLE_RATE_HZ}, {MAX_SAMPLE_RATE_HZ}]",
        )
    return value


def validate_asset_id(value: Any, champ: str = "asset_id") -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise DialogueRestoreError(
            "asset_id_invalide",
            f"{champ}={value!r} refusé : identifiant d'asset attendu "
            "(lettres/chiffres/._-, 128 max, jamais un chemin ni une URL)",
        )
    return value


def validate_channels(channels: Any, nom: str = "channels") -> tuple[tuple[float, ...], ...]:
    """Copie défensive validée : 1..2 canaux, même longueur, finis bornés."""
    if isinstance(channels, (str, bytes)) or not isinstance(channels, Sequence):
        raise DialogueRestoreError("type_invalide", f"{nom} doit être une séquence de canaux")
    if len(channels) == 0 or len(channels) > MAX_CHANNELS:
        raise DialogueRestoreError(
            "hors_bornes", f"{nom} : {len(channels)} canal(aux), bornes [1, {MAX_CHANNELS}]"
        )
    copied: list[tuple[float, ...]] = []
    length: Optional[int] = None
    for ch in channels:
        if isinstance(ch, (str, bytes)) or not isinstance(ch, Sequence):
            raise DialogueRestoreError("type_invalide", f"{nom} : canal non séquence")
        if length is None:
            length = len(ch)
            if length < MIN_SAMPLES_PER_CHANNEL or length > MAX_SAMPLES_PER_CHANNEL:
                raise DialogueRestoreError(
                    "hors_bornes",
                    f"{nom} : {length} échantillons/canal, bornes "
                    f"[{MIN_SAMPLES_PER_CHANNEL}, {MAX_SAMPLES_PER_CHANNEL}]",
                )
        elif len(ch) != length:
            raise DialogueRestoreError(
                "longueurs_differentes", f"{nom} : canaux de longueurs différentes"
            )
        row: list[float] = []
        for x in ch:
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                raise DialogueRestoreError(
                    "type_invalide", f"{nom} : échantillon non numérique {x!r}"
                )
            v = float(x)
            if math.isnan(v) or math.isinf(v):
                raise DialogueRestoreError(
                    "valeur_non_finie", f"{nom} : échantillon NaN/infini refusé"
                )
            if abs(v) > MAX_ABS_SAMPLE:
                raise DialogueRestoreError(
                    "hors_bornes",
                    f"{nom} : |échantillon|={abs(v)} > {MAX_ABS_SAMPLE} refusé",
                )
            row.append(v)
        copied.append(tuple(row))
    return tuple(copied)


def canonical_samples_hash(
    asset_id: str, sample_rate_hz: int, channels: Sequence[Sequence[float]]
) -> str:
    """SHA-256 canonique (asset, fréquence, canaux, float64 LE exacts)."""
    h = hashlib.sha256()
    h.update(b"yourcut-dialogue-restore-sim/v1\0")
    h.update(asset_id.encode("utf-8"))
    h.update(b"\0")
    h.update(struct.pack("<q", sample_rate_hz))
    h.update(struct.pack("<q", len(channels)))
    for ch in channels:
        h.update(struct.pack("<q", len(ch)))
        h.update(struct.pack(f"<{len(ch)}d", *ch))
    return h.hexdigest()


@dataclass(frozen=True)
class ModelDescriptor:
    """Modèle/moteur déclaré. Licence inconnue => refus, sans défaut."""

    model_id: str
    licence_spdx: str
    engine_kind: str = "modele_ia_local"

    def __post_init__(self) -> None:
        validate_asset_id(self.model_id, "model_id")
        if self.engine_kind not in ENGINE_KINDS:
            raise DialogueRestoreError(
                "type_invalide",
                f"engine_kind={self.engine_kind!r} refusé, attendu {sorted(ENGINE_KINDS)}",
            )
        if not isinstance(self.licence_spdx, str) or not self.licence_spdx.strip():
            raise DialogueRestoreError(
                "licence_modele_inconnue",
                "licence du modèle absente : refus (aucun défaut implicite)",
            )
        licence = self.licence_spdx.strip()
        if licence in _LICENCES_MOTEUR_SEPARE:
            raise DialogueRestoreError(
                "licence_moteur_separe_requis",
                f"licence {licence} : moteur séparé requis, "
                "chargement en processus refusé",
            )
        if licence not in LICENCES_PERMISSIVES:
            raise DialogueRestoreError(
                "licence_modele_inconnue",
                f"licence du modèle {licence!r} inconnue/non admise : refus. "
                f"Admises en processus : {sorted(LICENCES_PERMISSIVES)}",
            )
        object.__setattr__(self, "licence_spdx", licence)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "licence_spdx": self.licence_spdx,
            "engine_kind": self.engine_kind,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ModelDescriptor":
        if not isinstance(data, dict):
            raise DialogueRestoreError("type_invalide", "model doit être un objet")
        expected = {"model_id", "licence_spdx", "engine_kind"}
        if set(data) != expected:
            raise DialogueRestoreError(
                "champs_invalides",
                f"model : champs {sorted(data)} != {sorted(expected)} "
                "(aucun chemin/URL/champ libre admis)",
            )
        return cls(
            model_id=data["model_id"],
            licence_spdx=data["licence_spdx"],
            engine_kind=data["engine_kind"],
        )


@dataclass(frozen=True)
class DialogueRestoreParams:
    """Paramètres typés bornés. ``strength`` = force globale [0, 1]."""

    strength: float = 0.7           # force globale, sans unité
    denoise_db: float = 12.0        # atténuation max du bruit, dB
    declick_strength: float = 0.8   # [0, 1]
    highpass_hz: float = 70.0       # Hz
    hum_hz: int = 50                # 0 = off, 50 (EU), 60 (US)
    hum_harmonics: int = 3          # harmoniques impaires retirées
    dereverb_strength: float = 0.0  # [0, 1] (simulé, voir restore.py)
    ceiling_dbfs: float = -1.0      # plafond de crête, dBFS
    preserve_voice: bool = True     # garde-fou perte voix dans l'aperçu

    _BOUNDS = {
        "strength": (0.0, 1.0, "sans unité"),
        "denoise_db": (0.0, 24.0, "dB"),
        "declick_strength": (0.0, 1.0, "sans unité"),
        "highpass_hz": (20.0, 150.0, "Hz"),
        "dereverb_strength": (0.0, 1.0, "sans unité"),
        "ceiling_dbfs": (-12.0, 0.0, "dBFS"),
    }

    def __post_init__(self) -> None:
        for name, (lo, hi, unit) in self._BOUNDS.items():
            object.__setattr__(
                self, name, _check_number(name, getattr(self, name), lo, hi, unit)
            )
        if isinstance(self.hum_hz, bool) or not isinstance(self.hum_hz, int) \
                or self.hum_hz not in (0, 50, 60):
            raise DialogueRestoreError(
                "hors_bornes", f"hum_hz={self.hum_hz!r} refusé, attendu 0, 50 ou 60 (Hz)"
            )
        if isinstance(self.hum_harmonics, bool) \
                or not isinstance(self.hum_harmonics, int) \
                or not 1 <= self.hum_harmonics <= 5:
            raise DialogueRestoreError(
                "hors_bornes",
                f"hum_harmonics={self.hum_harmonics!r} hors bornes [1, 5]",
            )
        _check_bool("preserve_voice", self.preserve_voice)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strength": self.strength,
            "denoise_db": self.denoise_db,
            "declick_strength": self.declick_strength,
            "highpass_hz": self.highpass_hz,
            "hum_hz": self.hum_hz,
            "hum_harmonics": self.hum_harmonics,
            "dereverb_strength": self.dereverb_strength,
            "ceiling_dbfs": self.ceiling_dbfs,
            "preserve_voice": self.preserve_voice,
            "units": {
                "strength": "ratio", "denoise_db": "dB",
                "declick_strength": "ratio", "highpass_hz": "Hz",
                "hum_hz": "Hz", "dereverb_strength": "ratio",
                "ceiling_dbfs": "dBFS",
            },
        }

    @classmethod
    def from_dict(cls, data: Any) -> "DialogueRestoreParams":
        if not isinstance(data, dict):
            raise DialogueRestoreError("type_invalide", "params doit être un objet")
        expected = {
            "strength", "denoise_db", "declick_strength", "highpass_hz",
            "hum_hz", "hum_harmonics", "dereverb_strength",
            "ceiling_dbfs", "preserve_voice",
        }
        if set(data) != expected:
            raise DialogueRestoreError(
                "champs_invalides",
                f"params : champs {sorted(data)} != {sorted(expected)} "
                "(aucun champ libre, chemin ou filtre admis)",
            )
        return cls(**{k: data[k] for k in expected})


@dataclass(frozen=True)
class MeasureWindow:
    """Fenêtre de mesure (bruit seul ou voix), en secondes."""

    start_s: float
    duration_s: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "start_s", _check_number("start_s", self.start_s, 0.0, 3600.0, "s")
        )
        object.__setattr__(
            self, "duration_s",
            _check_number("duration_s", self.duration_s, 0.01, 60.0, "s"),
        )

    @property
    def end_s(self) -> float:
        return self.start_s + self.duration_s

    def to_dict(self) -> dict[str, Any]:
        return {"start_s": self.start_s, "duration_s": self.duration_s}

    @classmethod
    def from_dict(cls, data: Any) -> "MeasureWindow":
        if not isinstance(data, dict) or set(data) != {"start_s", "duration_s"}:
            raise DialogueRestoreError(
                "champs_invalides", "fenêtre : {start_s, duration_s} exacts requis"
            )
        return cls(start_s=data["start_s"], duration_s=data["duration_s"])


@dataclass(frozen=True)
class RestoreRequest:
    """Demande complète : asset_id seulement, jamais destructrice."""

    source_asset_id: str
    output_asset_id: str
    model: ModelDescriptor
    params: DialogueRestoreParams = DialogueRestoreParams()
    noise_window: MeasureWindow = MeasureWindow(0.0, 0.5)
    voice_window: Optional[MeasureWindow] = None

    def __post_init__(self) -> None:
        validate_asset_id(self.source_asset_id, "source_asset_id")
        validate_asset_id(self.output_asset_id, "output_asset_id")
        if self.source_asset_id == self.output_asset_id:
            raise DialogueRestoreError(
                "ecrasement_original_refuse",
                "output_asset_id == source_asset_id : écrasement de "
                "l'original refusé, un asset dérivé distinct est requis",
            )
        if not isinstance(self.model, ModelDescriptor):
            raise DialogueRestoreError(
                "type_invalide", "model doit être un ModelDescriptor déclaré"
            )
        if not isinstance(self.params, DialogueRestoreParams):
            raise DialogueRestoreError(
                "type_invalide", "params doit être un DialogueRestoreParams"
            )
        if not isinstance(self.noise_window, MeasureWindow):
            raise DialogueRestoreError(
                "type_invalide", "noise_window doit être une MeasureWindow"
            )
        if self.voice_window is not None:
            if not isinstance(self.voice_window, MeasureWindow):
                raise DialogueRestoreError(
                    "type_invalide", "voice_window doit être une MeasureWindow ou None"
                )
            a, b = self.noise_window, self.voice_window
            if a.start_s < b.end_s and b.start_s < a.end_s:
                raise DialogueRestoreError(
                    "fenetres_chevauchantes",
                    "noise_window et voice_window se chevauchent : "
                    "mesure bruit/voix non séparable, refus",
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_asset_id": self.source_asset_id,
            "output_asset_id": self.output_asset_id,
            "model": self.model.to_dict(),
            "params": self.params.to_dict(),
            "noise_window": self.noise_window.to_dict(),
            "voice_window": self.voice_window.to_dict() if self.voice_window else None,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "RestoreRequest":
        if not isinstance(data, dict):
            raise DialogueRestoreError("type_invalide", "request doit être un objet")
        expected = {
            "source_asset_id", "output_asset_id", "model", "params",
            "noise_window", "voice_window",
        }
        if set(data) != expected:
            raise DialogueRestoreError(
                "champs_invalides",
                f"request : champs {sorted(data)} != {sorted(expected)} "
                "(asset_id seulement : aucun path/url/filter admis)",
            )
        params_data = dict(data["params"]) if isinstance(data["params"], dict) else data["params"]
        if isinstance(params_data, dict) and "units" in params_data:
            # Bloc émis par to_dict : accepté seulement s'il est exact.
            units = params_data.pop("units")
            if units != DialogueRestoreParams().to_dict()["units"]:
                raise DialogueRestoreError(
                    "champs_invalides", "params.units différent du contrat : refus"
                )
        return cls(
            source_asset_id=data["source_asset_id"],
            output_asset_id=data["output_asset_id"],
            model=ModelDescriptor.from_dict(data["model"]),
            params=DialogueRestoreParams.from_dict(params_data),
            noise_window=MeasureWindow.from_dict(data["noise_window"]),
            voice_window=(
                MeasureWindow.from_dict(data["voice_window"])
                if data["voice_window"] is not None else None
            ),
        )
