"""Contrat séparation de stems audio IA — types, bornes, validation (pur).

Prototype pour YourCut AI by Quantum, catalogue 1320 lignes 532
(``yourcut.audio_separate_voice_music``), 533
(``yourcut.audio_separate_instruments``), 534
(``yourcut.audio_extract_voice``), 535 (``yourcut.audio_extract_music``)
et 653 (``yourcut.audio_separate_sources``), toutes ``moteur_separe`` :
aucune E/S, aucun échantillon, aucun modèle chargé, aucun processus,
aucun chemin, aucune URL, aucun branchement moteur/UI/MCP (MCP en
dernier). L'appelant désigne l'audio par ``asset_id`` et fournit des
mesures *déclarées*.

Stems fermés : trois jeux exacts seulement (2, 4 ou 6 stems). Tout stem
hors vocabulaire, tout jeu inventé, tout doublon => refus. Fail-closed,
jamais de clamp silencieux : hors bornes, NaN/infini, booléen déguisé,
champ inconnu/manquant, unité fausse, licence modèle ou poids
inconnue/non admise, droits source non confirmés =>
``StemsSeparateError`` typée. La déclaration de licence n'est pas une
preuve : sa vérification réelle reste hors prototype (voir doc).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional

__all__ = [
    "ASSET_ID_RE", "BIT_DEPTHS", "CLIP_MODES", "ENGINE_KINDS",
    "LICENCES_PERMISSIVES", "MEASURE_FLOOR_DBFS", "MODES", "STEM_ORDER",
    "STEM_SETS", "DeclaredMeasurements", "ModelDescriptor",
    "SeparateParams", "SeparateRequest", "StemsSeparateError",
    "validate_asset_id", "validate_measurements_dict",
    "validate_request_dict",
]

MEASURE_FLOOR_DBFS = -90.0
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")

# Ordre canonique fermé des stems (jamais d'autre nom accepté).
STEM_ORDER = ("vocals", "drums", "bass", "guitar", "piano", "other",
              "accompaniment")
STEM_SETS = {
    "deux_stems": frozenset({"vocals", "accompaniment"}),
    "quatre_stems": frozenset({"vocals", "drums", "bass", "other"}),
    "six_stems": frozenset(
        {"vocals", "drums", "bass", "guitar", "piano", "other"}),
}
MODES = frozenset(STEM_SETS)
CLIP_MODES = frozenset({"rescale", "clamp"})
BIT_DEPTHS = frozenset({16, 24, 32})
ENGINE_KINDS = frozenset({"modele_ia_local", "moteur_separe"})
LICENCES_PERMISSIVES = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0"})
_LICENCES_SEPAREES = frozenset(
    {"GPL-2.0-only", "GPL-3.0-only", "AGPL-3.0-only",
     "GPL-2.0-or-later", "GPL-3.0-or-later", "AGPL-3.0-or-later"})


class StemsSeparateError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _num(name: str, value: Any, lo: float, hi: float, unit: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StemsSeparateError(
            "type_invalide",
            f"{name} doit être un nombre ({unit}), reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v):
        raise StemsSeparateError(
            "valeur_non_finie", f"{name}={value!r} refusé (NaN/infini, {unit})")
    if v < lo or v > hi:
        raise StemsSeparateError(
            "hors_bornes",
            f"{name}={v} {unit} hors bornes [{lo}, {hi}] — aucun clamp")
    return v


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise StemsSeparateError(
            "type_invalide",
            f"{name} doit être un booléen, reçu {type(value).__name__}")
    return value


def _int(name: str, value: Any, lo: int, hi: int, unit: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StemsSeparateError(
            "type_invalide", f"{name} doit être un entier ({unit})")
    if value < lo or value > hi:
        raise StemsSeparateError(
            "hors_bornes", f"{name}={value} {unit} hors bornes [{lo}, {hi}]")
    return value


def validate_asset_id(value: Any, champ: str = "asset_id") -> str:
    if not isinstance(value, str) or not ASSET_ID_RE.match(value) or ".." in value:
        raise StemsSeparateError(
            "asset_id_invalide",
            f"{champ}={value!r} refusé : identifiant d'asset attendu "
            "(lettres/chiffres/._-, 128 max, jamais un chemin ni une URL)")
    return value


def _check_licence(champ: str, value: Any, engine_kind: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StemsSeparateError(
            "licence_modele_inconnue",
            f"{champ} absente : refus (aucun défaut implicite)")
    licence = value.strip()
    if licence in _LICENCES_SEPAREES:
        if engine_kind != "moteur_separe":
            raise StemsSeparateError(
                "licence_moteur_separe_requis",
                f"{champ} {licence} : moteur séparé requis, "
                "chargement en processus refusé")
        return licence
    if licence not in LICENCES_PERMISSIVES:
        raise StemsSeparateError(
            "licence_modele_inconnue",
            f"{champ} {licence!r} inconnue/non admise : refus "
            "(ex. NC/ND/propriétaire refusées). Admises : "
            f"{sorted(LICENCES_PERMISSIVES)} ou copyleft en moteur séparé")
    return licence


def _canonical_stems(stems: Any, champ: str) -> tuple:
    """Valide un ensemble de stems fermé, rend l'ordre canonique."""
    if isinstance(stems, (str, bytes)) or not isinstance(
            stems, (list, tuple, set, frozenset)):
        raise StemsSeparateError(
            "type_invalide", f"{champ} doit être une liste de stems fermés")
    items = list(stems)
    if not items:
        raise StemsSeparateError("stems_vides", f"{champ} vide : refus")
    for s in items:
        if not isinstance(s, str) or s not in STEM_ORDER:
            raise StemsSeparateError(
                "stem_inconnu",
                f"{champ} contient {s!r} : stems fermés admis "
                f"{list(STEM_ORDER)} — aucun stem libre")
    if len(set(items)) != len(items):
        raise StemsSeparateError(
            "stem_en_double", f"{champ} contient un doublon : refus")
    return tuple(s for s in STEM_ORDER if s in set(items))


@dataclass(frozen=True)
class ModelDescriptor:
    """Modèle déclaré : licence du code ET des poids, toutes deux requises.

    ``supported_stems`` doit être exactement un des trois jeux fermés ;
    ``weights_sha256`` est une empreinte déclarée (non vérifiée ici :
    aucun poids n'est lu). La vitesse déclarée (× temps réel) est une
    déclaration de l'appelant, non calibrée, matériel non précisé.
    """

    model_id: str
    version: str
    engine_kind: str
    licence_code: str
    licence_poids: str
    weights_sha256: str
    supported_stems: Any
    vitesse_min_x_temps_reel: float
    vitesse_max_x_temps_reel: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "model_id",
                           validate_asset_id(self.model_id, "model_id"))
        if not isinstance(self.version, str) or not _VERSION_RE.match(
                self.version):
            raise StemsSeparateError(
                "version_invalide",
                f"version={self.version!r} refusée (1-64 car. [A-Za-z0-9._+-])")
        if self.engine_kind not in ENGINE_KINDS:
            raise StemsSeparateError(
                "moteur_inconnu",
                f"engine_kind={self.engine_kind!r} refusé, admis "
                f"{sorted(ENGINE_KINDS)}")
        object.__setattr__(self, "licence_code", _check_licence(
            "licence_code", self.licence_code, self.engine_kind))
        object.__setattr__(self, "licence_poids", _check_licence(
            "licence_poids", self.licence_poids, self.engine_kind))
        if not isinstance(self.weights_sha256, str) or not _SHA256_RE.match(
                self.weights_sha256):
            raise StemsSeparateError(
                "empreinte_poids_invalide",
                "weights_sha256 doit être 64 hexadécimaux minuscules "
                "(empreinte déclarée des poids, jamais un chemin/URL)")
        stems = _canonical_stems(self.supported_stems, "supported_stems")
        if frozenset(stems) not in STEM_SETS.values():
            raise StemsSeparateError(
                "jeu_stems_non_ferme",
                f"supported_stems={list(stems)} refusé : exactement un jeu "
                f"fermé requis {[sorted(s) for s in STEM_SETS.values()]}")
        object.__setattr__(self, "supported_stems", stems)
        lo = _num("vitesse_min_x_temps_reel", self.vitesse_min_x_temps_reel,
                  0.05, 50.0, "x temps réel")
        hi = _num("vitesse_max_x_temps_reel", self.vitesse_max_x_temps_reel,
                  0.05, 50.0, "x temps réel")
        if lo > hi:
            raise StemsSeparateError(
                "mesures_incoherentes",
                "vitesse_min_x_temps_reel > vitesse_max_x_temps_reel : refus")
        object.__setattr__(self, "vitesse_min_x_temps_reel", lo)
        object.__setattr__(self, "vitesse_max_x_temps_reel", hi)

    @property
    def copyleft(self) -> bool:
        return (self.licence_code in _LICENCES_SEPAREES
                or self.licence_poids in _LICENCES_SEPAREES)

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id, "version": self.version,
            "engine_kind": self.engine_kind,
            "licence_code": self.licence_code,
            "licence_poids": self.licence_poids,
            "weights_sha256": self.weights_sha256,
            "supported_stems": list(self.supported_stems),
            "vitesse_min_x_temps_reel": self.vitesse_min_x_temps_reel,
            "vitesse_max_x_temps_reel": self.vitesse_max_x_temps_reel,
            "unite_vitesse": "x_temps_reel",
        }


@dataclass(frozen=True)
class SeparateParams:
    """Paramètres bornés de séparation (aucun clamp)."""

    mode: str
    requested_stems: Any
    shifts: int = 1
    overlap: float = 0.25
    normalize: bool = True
    clip_mode: str = "rescale"
    bit_depth: int = 16

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise StemsSeparateError(
                "mode_inconnu",
                f"mode={self.mode!r} refusé, admis {sorted(MODES)}")
        stems = _canonical_stems(self.requested_stems, "requested_stems")
        hors = [s for s in stems if s not in STEM_SETS[self.mode]]
        if hors:
            raise StemsSeparateError(
                "stem_hors_mode",
                f"stems {hors} hors du jeu fermé {self.mode} "
                f"{sorted(STEM_SETS[self.mode])} : refus")
        object.__setattr__(self, "requested_stems", stems)
        object.__setattr__(self, "shifts",
                           _int("shifts", self.shifts, 0, 10, "passes"))
        object.__setattr__(self, "overlap",
                           _num("overlap", self.overlap, 0.0, 0.75, "ratio"))
        object.__setattr__(self, "normalize",
                           _bool("normalize", self.normalize))
        if self.clip_mode not in CLIP_MODES:
            raise StemsSeparateError(
                "clip_mode_inconnu",
                f"clip_mode={self.clip_mode!r} refusé, admis "
                f"{sorted(CLIP_MODES)} (jamais 'none' : écrêtage non borné)")
        if isinstance(self.bit_depth, bool) or self.bit_depth not in BIT_DEPTHS:
            raise StemsSeparateError(
                "profondeur_invalide",
                f"bit_depth={self.bit_depth!r} refusée, admises "
                f"{sorted(BIT_DEPTHS)} bits")

    def to_dict(self) -> dict:
        return {
            "mode": self.mode,
            "requested_stems": list(self.requested_stems),
            "shifts": self.shifts, "overlap": self.overlap,
            "normalize": self.normalize, "clip_mode": self.clip_mode,
            "bit_depth": self.bit_depth,
            "unites": {"shifts": "passes", "overlap": "ratio",
                       "bit_depth": "bits"},
        }


@dataclass(frozen=True)
class DeclaredMeasurements:
    """Mesures déclarées de la source (jamais mesurées par ce prototype).

    Silence déclaré : ``peak_dbfs`` et ``rms_dbfs`` valent ``None``
    ensemble. ``parts_energie`` (optionnel) : part d'énergie déclarée
    par stem demandé, clés exactement les stems demandés, chaque part
    dans (0, 1], somme <= 1. Sans parts, aucun niveau par stem n'est
    inventé dans l'aperçu.
    """

    asset_id: str
    sample_rate_hz: int
    channels: int
    duration_s: float
    peak_dbfs: Optional[float] = None
    rms_dbfs: Optional[float] = None
    parts_energie: Any = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "asset_id", validate_asset_id(self.asset_id))
        object.__setattr__(self, "sample_rate_hz", _int(
            "sample_rate_hz", self.sample_rate_hz, 8000, 192000, "Hz"))
        object.__setattr__(self, "channels",
                           _int("channels", self.channels, 1, 2, "canaux"))
        object.__setattr__(self, "duration_s", _num(
            "duration_s", self.duration_s, 0.01, 86400.0, "s"))
        if (self.peak_dbfs is None) != (self.rms_dbfs is None):
            raise StemsSeparateError(
                "mesures_incoherentes",
                "peak_dbfs et rms_dbfs : tous deux présents ou tous deux "
                "None (silence déclaré), jamais un seul")
        if self.peak_dbfs is not None:
            peak = _num("peak_dbfs", self.peak_dbfs,
                        MEASURE_FLOOR_DBFS, 0.0, "dBFS")
            rms = _num("rms_dbfs", self.rms_dbfs,
                       MEASURE_FLOOR_DBFS, 0.0, "dBFS")
            if rms > peak:
                raise StemsSeparateError(
                    "mesures_incoherentes",
                    f"rms_dbfs={rms} > peak_dbfs={peak} : refus")
            object.__setattr__(self, "peak_dbfs", peak)
            object.__setattr__(self, "rms_dbfs", rms)
        object.__setattr__(self, "parts_energie",
                           self._valider_parts(self.parts_energie))

    def _valider_parts(self, parts: Any) -> tuple:
        if parts in ((), [], {}, None):
            if parts is None:
                raise StemsSeparateError(
                    "type_invalide",
                    "parts_energie=None refusé : dict ou vide explicite")
            return ()
        if isinstance(parts, dict):
            items = list(parts.items())
        elif isinstance(parts, (list, tuple)):
            items = []
            for entree in parts:
                if not (isinstance(entree, (list, tuple))
                        and len(entree) == 2):
                    raise StemsSeparateError(
                        "type_invalide",
                        "parts_energie : paires (stem, part) attendues")
                items.append((entree[0], entree[1]))
        else:
            raise StemsSeparateError(
                "type_invalide", "parts_energie doit être un dict stem->part")
        stems = _canonical_stems([s for s, _ in items], "parts_energie")
        valeurs = {}
        for stem, part in items:
            valeurs[stem] = _num(f"parts_energie[{stem}]", part,
                                 0.0, 1.0, "ratio")
            if valeurs[stem] <= 0.0:
                raise StemsSeparateError(
                    "hors_bornes",
                    f"parts_energie[{stem}]=0 refusé : part dans (0, 1], "
                    "ou ne pas déclarer de parts")
        total = sum(valeurs.values())
        if total > 1.0 + 1e-9:
            raise StemsSeparateError(
                "parts_energie_incoherentes",
                f"somme des parts d'énergie {total} > 1 : refus "
                "(l'énergie des stems ne dépasse pas celle du mix déclaré)")
        return tuple((s, valeurs[s]) for s in stems)

    @property
    def silence(self) -> bool:
        return self.peak_dbfs is None

    @property
    def parts(self) -> dict:
        return dict(self.parts_energie)

    def to_dict(self) -> dict:
        return {
            "asset_id": self.asset_id,
            "sample_rate_hz": self.sample_rate_hz,
            "channels": self.channels, "duration_s": self.duration_s,
            "peak_dbfs": self.peak_dbfs, "rms_dbfs": self.rms_dbfs,
            "parts_energie": dict(self.parts_energie),
            "unites": {"sample_rate_hz": "Hz", "channels": "canaux",
                       "duration_s": "s", "peak_dbfs": "dBFS",
                       "rms_dbfs": "dBFS", "parts_energie": "ratio"},
        }


@dataclass(frozen=True)
class SeparateRequest:
    """Demande complète : source, sorties par stem, modèle, paramètres.

    ``output_asset_ids`` : exactement un asset de sortie par stem
    demandé, tous distincts et distincts de la source (jamais
    d'écrasement de l'original). ``droits_source_confirmes`` doit être
    ``True`` : séparer un mix sans droits confirmés est refusé.
    """

    source_asset_id: str
    output_asset_ids: Any
    params: SeparateParams
    model: ModelDescriptor
    measurements: DeclaredMeasurements
    droits_source_confirmes: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_asset_id",
                           validate_asset_id(self.source_asset_id,
                                             "source_asset_id"))
        if not isinstance(self.params, SeparateParams):
            raise StemsSeparateError(
                "type_invalide", "params doit être SeparateParams")
        if not isinstance(self.model, ModelDescriptor):
            raise StemsSeparateError(
                "type_invalide", "model doit être ModelDescriptor")
        if not isinstance(self.measurements, DeclaredMeasurements):
            raise StemsSeparateError(
                "type_invalide", "measurements doit être DeclaredMeasurements")
        if _bool("droits_source_confirmes",
                 self.droits_source_confirmes) is not True:
            raise StemsSeparateError(
                "droits_non_confirmes",
                "droits sur la source non confirmés : séparation refusée "
                "(aucun défaut implicite)")
        if frozenset(self.model.supported_stems) != STEM_SETS[self.params.mode]:
            raise StemsSeparateError(
                "mode_non_supporte_par_modele",
                f"mode {self.params.mode} != jeu déclaré du modèle "
                f"{list(self.model.supported_stems)} : refus (choisir le "
                "mode exact du modèle, puis un sous-ensemble de stems)")
        if self.measurements.asset_id != self.source_asset_id:
            raise StemsSeparateError(
                "mesures_autre_asset",
                "mesures déclarées d'un autre asset que la source : refus")
        object.__setattr__(self, "output_asset_ids",
                           self._valider_sorties(self.output_asset_ids))
        parts = self.measurements.parts
        if parts:
            if set(parts) != set(self.params.requested_stems):
                raise StemsSeparateError(
                    "parts_energie_incoherentes",
                    "parts_energie : clés exactement les stems demandés "
                    f"{list(self.params.requested_stems)}, reçu "
                    f"{sorted(parts)}")
            if self.measurements.silence:
                raise StemsSeparateError(
                    "parts_energie_incoherentes",
                    "silence déclaré avec parts d'énergie : refus "
                    "(énergie nulle, aucune part inventée)")

    def _valider_sorties(self, sorties: Any) -> tuple:
        if isinstance(sorties, dict):
            items = list(sorties.items())
        elif isinstance(sorties, (list, tuple)):
            items = []
            for entree in sorties:
                if not (isinstance(entree, (list, tuple))
                        and len(entree) == 2):
                    raise StemsSeparateError(
                        "type_invalide",
                        "output_asset_ids : paires (stem, asset_id)")
                items.append((entree[0], entree[1]))
        else:
            raise StemsSeparateError(
                "type_invalide",
                "output_asset_ids doit être un dict stem->asset_id")
        stems = _canonical_stems([s for s, _ in items], "output_asset_ids")
        if set(stems) != set(self.params.requested_stems):
            raise StemsSeparateError(
                "sorties_incoherentes",
                "output_asset_ids : exactement un asset par stem demandé "
                f"{list(self.params.requested_stems)}, reçu {list(stems)}")
        valeurs = {}
        for stem, asset in items:
            valeurs[stem] = validate_asset_id(
                asset, f"output_asset_ids[{stem}]")
        ids = list(valeurs.values())
        if len(set(ids)) != len(ids):
            raise StemsSeparateError(
                "sorties_incoherentes",
                "deux stems partagent le même asset de sortie : refus")
        if self.source_asset_id in ids:
            raise StemsSeparateError(
                "ecrasement_original",
                "un asset de sortie égale la source : écrasement refusé")
        return tuple((s, valeurs[s]) for s in stems)

    @property
    def outputs(self) -> dict:
        return dict(self.output_asset_ids)

    def to_dict(self) -> dict:
        return {
            "source_asset_id": self.source_asset_id,
            "output_asset_ids": dict(self.output_asset_ids),
            "params": self.params.to_dict(),
            "model": self.model.to_dict(),
            "measurements": self.measurements.to_dict(),
            "droits_source_confirmes": self.droits_source_confirmes,
        }


def _exact_keys(champ: str, data: Any, attendues: set) -> dict:
    if not isinstance(data, dict):
        raise StemsSeparateError("type_invalide", f"{champ} doit être un dict")
    if set(data) != attendues:
        raise StemsSeparateError(
            "champs_invalides",
            f"{champ} : champs exacts {sorted(attendues)}, reçu "
            f"{sorted(data)} (inconnu/manquant refusé)")
    return data


def _check_unites(champ: str, unites: Any, attendues: dict) -> None:
    if unites != attendues:
        raise StemsSeparateError(
            "unites_invalides",
            f"{champ}.unites={unites!r} refusées, attendues {attendues}")


def validate_measurements_dict(data: Any) -> DeclaredMeasurements:
    d = _exact_keys("measurements", data, {
        "asset_id", "sample_rate_hz", "channels", "duration_s",
        "peak_dbfs", "rms_dbfs", "parts_energie", "unites"})
    _check_unites("measurements", d["unites"], {
        "sample_rate_hz": "Hz", "channels": "canaux", "duration_s": "s",
        "peak_dbfs": "dBFS", "rms_dbfs": "dBFS", "parts_energie": "ratio"})
    return DeclaredMeasurements(
        asset_id=d["asset_id"], sample_rate_hz=d["sample_rate_hz"],
        channels=d["channels"], duration_s=d["duration_s"],
        peak_dbfs=d["peak_dbfs"], rms_dbfs=d["rms_dbfs"],
        parts_energie=d["parts_energie"])


def validate_request_dict(data: Any) -> SeparateRequest:
    """Relecture sérialisée stricte : champs et unités exacts, tout revalidé."""
    d = _exact_keys("request", data, {
        "source_asset_id", "output_asset_ids", "params", "model",
        "measurements", "droits_source_confirmes"})
    p = _exact_keys("params", d["params"], {
        "mode", "requested_stems", "shifts", "overlap", "normalize",
        "clip_mode", "bit_depth", "unites"})
    _check_unites("params", p["unites"], {
        "shifts": "passes", "overlap": "ratio", "bit_depth": "bits"})
    m = _exact_keys("model", d["model"], {
        "model_id", "version", "engine_kind", "licence_code",
        "licence_poids", "weights_sha256", "supported_stems",
        "vitesse_min_x_temps_reel", "vitesse_max_x_temps_reel",
        "unite_vitesse"})
    if m["unite_vitesse"] != "x_temps_reel":
        raise StemsSeparateError(
            "unites_invalides",
            f"model.unite_vitesse={m['unite_vitesse']!r} refusée")
    return SeparateRequest(
        source_asset_id=d["source_asset_id"],
        output_asset_ids=d["output_asset_ids"],
        params=SeparateParams(
            mode=p["mode"], requested_stems=p["requested_stems"],
            shifts=p["shifts"], overlap=p["overlap"],
            normalize=p["normalize"], clip_mode=p["clip_mode"],
            bit_depth=p["bit_depth"]),
        model=ModelDescriptor(
            model_id=m["model_id"], version=m["version"],
            engine_kind=m["engine_kind"], licence_code=m["licence_code"],
            licence_poids=m["licence_poids"],
            weights_sha256=m["weights_sha256"],
            supported_stems=m["supported_stems"],
            vitesse_min_x_temps_reel=m["vitesse_min_x_temps_reel"],
            vitesse_max_x_temps_reel=m["vitesse_max_x_temps_reel"]),
        measurements=validate_measurements_dict(d["measurements"]),
        droits_source_confirmes=d["droits_source_confirmes"])
