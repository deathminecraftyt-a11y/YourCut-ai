"""Contrat restauration image IA — types, bornes, validation (pur).

Prototype pour YourCut AI by Quantum, catalogue 1320 : proche de la
ligne 647 « Restauration de vidéos anciennes »
(``yourcut.ai.old_video_restore``, ``moteur_separe``), mais limité à
**une image fixe** (photo ancienne / image dégradée). Distinct de
l'upscale (ligne 645, ``upscale_sim``) : la géométrie de sortie est
**identique** à l'entrée — aucun redimensionnement, recadrage ni
bourrage déguisé en restauration. Distinct aussi de la génération
d'images (ligne 600) : on ne crée pas une image, on propose de
réduire des dégradations déclarées d'un asset existant.

Aucune E/S, aucun pixel, aucun processus, aucun chemin, aucune URL,
aucun prompt libre, aucun branchement moteur/UI/MCP (MCP en
dernier). L'appelant désigne l'image par ``asset_id`` et fournit des
mesures *déclarées* (dimensions, dégradations) dont la provenance
n'est pas prouvée ici.

Fail-closed, jamais de clamp silencieux : hors bornes, NaN/infini,
booléen déguisé en nombre, champ inconnu/manquant, unité fausse,
licence modèle ou poids inconnue/non admise, droits sur la source
non confirmés, amélioration de visages sans consentement =>
``ImageRestoreError`` typée. La déclaration de licence n'est pas une
preuve : sa vérification réelle reste hors prototype (voir doc).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional, Tuple

__all__ = [
    "ASSET_ID_RE", "COLOR_SPACES", "ENGINE_KINDS", "LICENCES_PERMISSIVES",
    "MAX_PIXELS", "OPERATIONS", "TILE_SIZES",
    "DeclaredImage", "ImageRestoreError", "ModelDescriptor",
    "RestoreParams", "RestoreRequest",
    "validate_asset_id", "validate_image_dict", "validate_request_dict",
]

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_PIXELS = 64_000_000  # plafond dur : 64 Mpx, au-delà autre contrat
OPERATIONS = frozenset({
    "debruitage", "accentuation_nette", "suppression_rayures",
    "restauration_couleur", "reduction_artefacts_jpeg",
    "amelioration_visages",
})
ENGINE_KINDS = frozenset({"modele_ia_local", "moteur_separe"})
COLOR_SPACES = frozenset({"srgb", "display_p3", "grayscale", "inconnu"})
TILE_SIZES = frozenset({128, 256, 512, 1024})
LICENCES_PERMISSIVES = frozenset({
    "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC",
    "CC0-1.0", "CC-BY-4.0",
})
_LICENCES_SEPAREES = frozenset({
    "GPL-2.0-only", "GPL-3.0-only", "AGPL-3.0-only",
    "GPL-2.0-or-later", "GPL-3.0-or-later", "AGPL-3.0-or-later",
})


class ImageRestoreError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _num(name: str, value: Any, lo: float, hi: float, unit: str,
         lo_exclusive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ImageRestoreError(
            "type_invalide",
            f"{name} doit être un nombre ({unit}), reçu {type(value).__name__}")
    v = float(value)
    if not math.isfinite(v):
        raise ImageRestoreError(
            "valeur_non_finie", f"{name}={value!r} refusé (NaN/infini, {unit})")
    if v < lo or v > hi or (lo_exclusive and v == lo):
        borne = f"({lo}, {hi}]" if lo_exclusive else f"[{lo}, {hi}]"
        raise ImageRestoreError(
            "hors_bornes",
            f"{name}={v} {unit} hors bornes {borne} — aucun clamp")
    return v


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ImageRestoreError(
            "type_invalide",
            f"{name} doit être un booléen, reçu {type(value).__name__}")
    return value


def _int(name: str, value: Any, lo: int, hi: int, unit: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ImageRestoreError(
            "type_invalide", f"{name} doit être un entier ({unit})")
    if value < lo or value > hi:
        raise ImageRestoreError(
            "hors_bornes", f"{name}={value} {unit} hors bornes [{lo}, {hi}]")
    return value


def validate_asset_id(value: Any, champ: str = "asset_id") -> str:
    # fullmatch, pas match+$ : "$" accepterait un "\n" final.
    if not isinstance(value, str) or not ASSET_ID_RE.fullmatch(value) \
            or ".." in value:
        raise ImageRestoreError(
            "asset_id_invalide",
            f"{champ}={value!r} refusé : identifiant d'asset attendu "
            "(lettres/chiffres/._-, 128 max, jamais un chemin ni une URL)")
    return value


def _check_licence(champ: str, value: Any, engine_kind: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ImageRestoreError(
            "licence_modele_inconnue",
            f"{champ} absente : refus (aucun défaut implicite)")
    licence = value.strip()
    if licence in _LICENCES_SEPAREES:
        if engine_kind != "moteur_separe":
            raise ImageRestoreError(
                "licence_moteur_separe_requis",
                f"{champ} {licence} : moteur séparé requis, "
                "chargement en processus refusé")
        return licence
    if licence not in LICENCES_PERMISSIVES:
        raise ImageRestoreError(
            "licence_modele_inconnue",
            f"{champ} {licence!r} inconnue/non admise : refus "
            f"(ex. NC/ND/SA/propriétaire refusées). Admises : "
            f"{sorted(LICENCES_PERMISSIVES)} ou copyleft en moteur séparé")
    return licence


@dataclass(frozen=True)
class ModelDescriptor:
    """Modèle déclaré : licence du code ET des poids, toutes deux requises.

    Un code MIT ne blanchit pas des poids non commerciaux : les deux
    maillons sont contrôlés séparément. ``licence_declaration_verified``
    n'existe pas dans le schéma — la vérification ne se revendique pas,
    la déclarer est un champ inconnu refusé.
    """

    model_id: str
    licence_spdx: str
    poids_licence_spdx: str
    engine_kind: str = "modele_ia_local"

    def __post_init__(self) -> None:
        validate_asset_id(self.model_id, "model_id")
        if not isinstance(self.engine_kind, str) \
                or self.engine_kind not in ENGINE_KINDS:
            raise ImageRestoreError(
                "type_invalide",
                f"engine_kind={self.engine_kind!r} refusé, "
                f"attendu {sorted(ENGINE_KINDS)}")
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
                "engine_kind": self.engine_kind,
                "licence_declaration_verified": False}

    @classmethod
    def from_dict(cls, data: Any) -> "ModelDescriptor":
        if not isinstance(data, dict):
            raise ImageRestoreError("type_invalide", "model doit être un objet")
        data = dict(data)
        if "licence_declaration_verified" in data:
            if data.pop("licence_declaration_verified") is not False:
                raise ImageRestoreError(
                    "champs_invalides",
                    "licence_declaration_verified doit valoir False : "
                    "la vérification ne se revendique pas")
        expected = {"model_id", "licence_spdx", "poids_licence_spdx",
                    "engine_kind"}
        if set(data) != expected:
            raise ImageRestoreError(
                "champs_invalides",
                f"model : champs exacts {sorted(expected)} requis "
                "(aucun chemin/URL/champ libre admis)")
        return cls(**data)


@dataclass(frozen=True)
class RestoreParams:
    """Paramètres bornés. Aucune valeur n'est clampée : refus si hors bornes.

    ``strength`` et ``wet_mix`` sont dans (0, 1] : zéro serait un
    no-op déguisé en restauration, refusé plutôt que planifié.
    ``colorize`` (inventer des couleurs sur une image monochrome) est
    distinct de ``restauration_couleur`` (corriger une décoloration) :
    les deux ensemble sont refusés comme intention contradictoire.
    ``preserve_faces`` signifie « ne pas modifier les visages » : il
    est donc incompatible avec ``amelioration_visages``.
    """

    operations: Tuple[str, ...] = ("debruitage",)
    strength: float = 0.6        # force globale (0, 1]
    wet_mix: float = 1.0         # part traitée (0, 1]
    tile_size_px: int = 512      # tuile modèle, puissance de deux bornée
    overlap_px: int = 64         # recouvrement entre tuiles, < tuile/2
    seed: int = 0                # graine déclarée, reproductibilité du plan
    colorize: bool = False
    preserve_faces: bool = True
    preserve_text: bool = True
    preserve_grain: bool = False

    UNITS = {"strength": "ratio", "wet_mix": "ratio",
             "tile_size_px": "px", "overlap_px": "px"}

    def __post_init__(self) -> None:
        ops = self.operations
        if isinstance(ops, (str, bytes)) or not isinstance(ops, (tuple, list)):
            raise ImageRestoreError(
                "type_invalide", "operations doit être une liste d'opérations")
        if not ops:
            raise ImageRestoreError(
                "operations_vides",
                "operations vide : aucune restauration à proposer")
        if any(not isinstance(o, str) for o in ops):
            raise ImageRestoreError(
                "type_invalide", "operations : chaînes attendues")
        if len(set(ops)) != len(ops):
            raise ImageRestoreError(
                "operations_en_double",
                f"operations en double refusées : {sorted(ops)}")
        inconnues = sorted(set(ops) - OPERATIONS)
        if inconnues:
            raise ImageRestoreError(
                "operation_inconnue",
                f"opérations inconnues {inconnues} : refus "
                f"(ensemble fermé {sorted(OPERATIONS)})")
        # Ordre canonique : même ensemble => même aperçu, même preview_id.
        object.__setattr__(self, "operations", tuple(sorted(ops)))
        object.__setattr__(self, "strength", _num(
            "strength", self.strength, 0.0, 1.0, "ratio", lo_exclusive=True))
        object.__setattr__(self, "wet_mix", _num(
            "wet_mix", self.wet_mix, 0.0, 1.0, "ratio", lo_exclusive=True))
        if isinstance(self.tile_size_px, bool) \
                or not isinstance(self.tile_size_px, int) \
                or self.tile_size_px not in TILE_SIZES:
            raise ImageRestoreError(
                "hors_bornes",
                f"tile_size_px={self.tile_size_px!r} refusé, "
                f"attendu {sorted(TILE_SIZES)} px")
        _int("overlap_px", self.overlap_px, 0, 128, "px")
        if self.overlap_px * 2 >= self.tile_size_px:
            raise ImageRestoreError(
                "hors_bornes",
                "overlap_px doit être < tile_size_px/2 "
                "(sinon les tuiles n'avancent plus)")
        _int("seed", self.seed, 0, 2_147_483_647, "graine")
        for name in ("colorize", "preserve_faces", "preserve_text",
                     "preserve_grain"):
            _bool(name, getattr(self, name))
        if self.colorize and "restauration_couleur" in self.operations:
            raise ImageRestoreError(
                "parametres_contradictoires",
                "colorize + restauration_couleur : coloriser (inventer) "
                "et corriger une décoloration sont deux intentions "
                "distinctes, refusées ensemble")
        if self.preserve_faces and "amelioration_visages" in self.operations:
            raise ImageRestoreError(
                "parametres_contradictoires",
                "preserve_faces (ne pas modifier les visages) + "
                "amelioration_visages : contradiction refusée")

    def to_dict(self) -> dict[str, Any]:
        return {"operations": list(self.operations),
                "strength": self.strength, "wet_mix": self.wet_mix,
                "tile_size_px": self.tile_size_px,
                "overlap_px": self.overlap_px, "seed": self.seed,
                "colorize": self.colorize,
                "preserve_faces": self.preserve_faces,
                "preserve_text": self.preserve_text,
                "preserve_grain": self.preserve_grain,
                "units": dict(self.UNITS)}

    @classmethod
    def from_dict(cls, data: Any) -> "RestoreParams":
        if not isinstance(data, dict):
            raise ImageRestoreError("type_invalide", "params doit être un objet")
        data = dict(data)
        if "units" in data:
            if data.pop("units") != cls.UNITS:
                raise ImageRestoreError(
                    "champs_invalides", "params.units différent du contrat : refus")
        expected = {"operations", "strength", "wet_mix", "tile_size_px",
                    "overlap_px", "seed", "colorize", "preserve_faces",
                    "preserve_text", "preserve_grain"}
        if set(data) != expected:
            raise ImageRestoreError(
                "champs_invalides",
                f"params : champs {sorted(data)} != {sorted(expected)}")
        return cls(**data)


@dataclass(frozen=True)
class DeclaredImage:
    """Image et dégradations déclarées — provenance non prouvée ici.

    Chaque dégradation vaut ``None`` quand elle est inconnue : jamais
    remplacée par un zéro inventé. Cohérences dures : espace
    ``grayscale`` <=> 1 canal ; ``srgb``/``display_p3`` <=> 3 ou 4
    canaux ; ``inconnu`` n'impose rien mais sera signalé en aperçu.
    """

    asset_id: str
    width_px: int
    height_px: int
    channels: int
    bit_depth: int
    color_space: str
    noise_level: Optional[float] = None        # ratio [0, 1]
    blur_level: Optional[float] = None         # ratio [0, 1]
    scratch_coverage: Optional[float] = None   # part de surface [0, 1]
    color_fade: Optional[float] = None         # ratio [0, 1]
    jpeg_quality: Optional[int] = None         # [1, 100], None = inconnu
    face_count: Optional[int] = None           # [0, 100], None = inconnu

    UNITS = {"width_px": "px", "height_px": "px", "noise_level": "ratio",
             "blur_level": "ratio", "scratch_coverage": "ratio",
             "color_fade": "ratio", "jpeg_quality": "qualite_jpeg"}

    def __post_init__(self) -> None:
        validate_asset_id(self.asset_id)
        _int("width_px", self.width_px, 16, 16384, "px")
        _int("height_px", self.height_px, 16, 16384, "px")
        if self.width_px * self.height_px > MAX_PIXELS:
            raise ImageRestoreError(
                "hors_bornes",
                f"{self.width_px}x{self.height_px} = "
                f"{self.width_px * self.height_px} px > plafond "
                f"{MAX_PIXELS} px : refus, pas de découpage silencieux")
        if isinstance(self.channels, bool) \
                or not isinstance(self.channels, int) \
                or self.channels not in (1, 3, 4):
            raise ImageRestoreError(
                "hors_bornes",
                f"channels={self.channels!r} refusé, attendu 1, 3 ou 4")
        if isinstance(self.bit_depth, bool) \
                or not isinstance(self.bit_depth, int) \
                or self.bit_depth not in (8, 16):
            raise ImageRestoreError(
                "hors_bornes",
                f"bit_depth={self.bit_depth!r} refusé, attendu 8 ou 16")
        if not isinstance(self.color_space, str) \
                or self.color_space not in COLOR_SPACES:
            raise ImageRestoreError(
                "type_invalide",
                f"color_space={self.color_space!r} refusé, "
                f"attendu {sorted(COLOR_SPACES)}")
        if self.color_space == "grayscale" and self.channels != 1:
            raise ImageRestoreError(
                "mesures_incoherentes",
                "color_space=grayscale impose channels=1")
        if self.color_space in ("srgb", "display_p3") \
                and self.channels not in (3, 4):
            raise ImageRestoreError(
                "mesures_incoherentes",
                f"color_space={self.color_space} impose channels 3 ou 4")
        for name in ("noise_level", "blur_level", "scratch_coverage",
                     "color_fade"):
            v = getattr(self, name)
            if v is not None:
                object.__setattr__(
                    self, name, _num(name, v, 0.0, 1.0, "ratio"))
        if self.jpeg_quality is not None:
            _int("jpeg_quality", self.jpeg_quality, 1, 100, "qualite_jpeg")
        if self.face_count is not None:
            _int("face_count", self.face_count, 0, 100, "visages")

    @property
    def pixels(self) -> int:
        return self.width_px * self.height_px

    @property
    def raw_bytes(self) -> int:
        """Taille brute non compressée exacte (pas une taille de fichier)."""
        return self.pixels * self.channels * (self.bit_depth // 8)

    def to_dict(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "width_px": self.width_px,
                "height_px": self.height_px, "channels": self.channels,
                "bit_depth": self.bit_depth, "color_space": self.color_space,
                "noise_level": self.noise_level, "blur_level": self.blur_level,
                "scratch_coverage": self.scratch_coverage,
                "color_fade": self.color_fade,
                "jpeg_quality": self.jpeg_quality,
                "face_count": self.face_count,
                "units": dict(self.UNITS)}

    @classmethod
    def from_dict(cls, data: Any) -> "DeclaredImage":
        return validate_image_dict(data)


def validate_image_dict(data: Any) -> DeclaredImage:
    if not isinstance(data, dict):
        raise ImageRestoreError("type_invalide", "image doit être un objet")
    data = dict(data)
    if "units" in data:
        if data.pop("units") != DeclaredImage.UNITS:
            raise ImageRestoreError(
                "champs_invalides", "image.units différent du contrat : refus")
    expected = {"asset_id", "width_px", "height_px", "channels",
                "bit_depth", "color_space", "noise_level", "blur_level",
                "scratch_coverage", "color_fade", "jpeg_quality",
                "face_count"}
    if set(data) != expected:
        raise ImageRestoreError(
            "champs_invalides",
            f"image : champs {sorted(data)} != {sorted(expected)}")
    return DeclaredImage(**data)


@dataclass(frozen=True)
class RestoreRequest:
    """Demande complète, jamais destructrice : sortie = asset dérivé distinct.

    ``source_rights_confirmed`` et ``face_consent`` sont des portes,
    pas des cases décoratives : droits non confirmés => refus ;
    ``amelioration_visages`` sans consentement => refus ; visages
    déclarés à zéro + amélioration demandée => refus (rien à
    améliorer, risque d'inventer un visage). ``colorize`` exige une
    source monochrome déclarée. ``budget_cost_units`` (optionnel,
    unités abstraites de l'aperçu) est appliqué au gel du plan.
    """

    source_asset_id: str
    output_asset_id: str
    model: ModelDescriptor
    params: RestoreParams
    image: DeclaredImage
    source_rights_confirmed: bool
    face_consent: bool = False
    budget_cost_units: Optional[int] = None

    def __post_init__(self) -> None:
        validate_asset_id(self.source_asset_id, "source_asset_id")
        validate_asset_id(self.output_asset_id, "output_asset_id")
        if self.source_asset_id == self.output_asset_id:
            raise ImageRestoreError(
                "ecrasement_original_refuse",
                "output == source : écrasement de l'original refusé")
        for name, typ in (("model", ModelDescriptor),
                          ("params", RestoreParams),
                          ("image", DeclaredImage)):
            if type(getattr(self, name)) is not typ:
                raise ImageRestoreError(
                    "type_invalide", f"{name} doit être un {typ.__name__} exact")
        _bool("source_rights_confirmed", self.source_rights_confirmed)
        _bool("face_consent", self.face_consent)
        if not self.source_rights_confirmed:
            raise ImageRestoreError(
                "droits_source_non_confirmes",
                "droits sur l'image source non confirmés : refus "
                "(la restauration produit une œuvre dérivée)")
        if self.budget_cost_units is not None:
            _int("budget_cost_units", self.budget_cost_units,
                 1, 1_000_000_000, "unites_cout")
        if self.image.asset_id != self.source_asset_id:
            raise ImageRestoreError(
                "mesures_incoherentes",
                "image.asset_id != source_asset_id : mesures d'un autre asset")
        ops = self.params.operations
        if "amelioration_visages" in ops:
            if not self.face_consent:
                raise ImageRestoreError(
                    "consentement_visages_manquant",
                    "amelioration_visages sans consentement des personnes "
                    "concernées : refus")
            if self.image.face_count == 0:
                raise ImageRestoreError(
                    "mesures_incoherentes",
                    "face_count=0 déclaré mais amelioration_visages "
                    "demandée : rien à améliorer, refus")
        if self.params.colorize and self.image.color_space != "grayscale":
            raise ImageRestoreError(
                "mesures_incoherentes",
                "colorize exige color_space=grayscale déclaré "
                f"(reçu {self.image.color_space!r}) : refus")

    def to_dict(self) -> dict[str, Any]:
        return {"source_asset_id": self.source_asset_id,
                "output_asset_id": self.output_asset_id,
                "model": self.model.to_dict(),
                "params": self.params.to_dict(),
                "image": self.image.to_dict(),
                "source_rights_confirmed": self.source_rights_confirmed,
                "face_consent": self.face_consent,
                "budget_cost_units": self.budget_cost_units}


def validate_request_dict(data: Any) -> RestoreRequest:
    if not isinstance(data, dict):
        raise ImageRestoreError("type_invalide", "request doit être un objet")
    expected = {"source_asset_id", "output_asset_id", "model", "params",
                "image", "source_rights_confirmed", "face_consent",
                "budget_cost_units"}
    if set(data) != expected:
        raise ImageRestoreError(
            "champs_invalides",
            f"request : champs {sorted(data)} != {sorted(expected)} "
            "(asset_id seulement : aucun path/url/prompt admis)")
    return RestoreRequest(
        source_asset_id=data["source_asset_id"],
        output_asset_id=data["output_asset_id"],
        model=ModelDescriptor.from_dict(data["model"]),
        params=RestoreParams.from_dict(data["params"]),
        image=validate_image_dict(data["image"]),
        source_rights_confirmed=data["source_rights_confirmed"],
        face_consent=data["face_consent"],
        budget_cost_units=data["budget_cost_units"])
