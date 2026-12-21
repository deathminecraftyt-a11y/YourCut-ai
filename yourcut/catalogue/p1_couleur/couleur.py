"""Contrat P1 — couleur : ACES/OCIO, scopes, qualifier (logique pure).

Ce module ne rend rien, ne lit aucun fichier ``.ocio`` et n'appelle aucune
bibliothèque couleur. Il définit le contrat que le moteur (craft/, hors de
cette zone) et les outils IA devront respecter :

1. **Descripteur OCIO normalisé** — une config OCIO réelle est projetée dans
   :class:`OcioConfig` (rôles, espaces, displays/vues, looks, view
   transforms). Toute référence croisée est validée, les doublons (y compris
   à la casse près) sont refusés, et le descripteur est *hashé*
   (``config_hash``) : un projet épingle ce hash, un rendu dont la config a
   changé échoue au lieu de changer silencieusement de couleur.
2. **Plan de pipeline ACES** — :func:`plan_pipeline` produit la suite
   ordonnée et immuable des étapes (input transform → espace de travail
   scène-linéaire/ACEScg → look → view transform → encodage display), avec
   les règles dures : les données non-couleur (masques, normales) traversent
   en identité, l'interchange ACES2065-1 (AP0) n'applique ni look ni view
   transform, une sortie PQ exige un pic en nits déclaré.
3. **Scopes à point de mesure explicite** — histogramme, waveform, parade,
   vectorscope et contrôle de plage légale se calculent sur des pixels
   flottants, mais la requête déclare *où* elle mesure (avant/après view
   transform, espace, coefficients de luma). Un scope sans point de mesure
   est ambigu : il est refusé.
4. **Qualifier** — sélection HSL (teinte circulaire, saturation, luminance)
   et/ou par échantillons RGB 3D, à bords doux (smoothstep, alpha = 0,5
   exactement sur la frontière déclarée), inversable, avec statistiques de
   matte. Le qualifier travaille sur des pixels d'étalonnage dans [0, 1] ;
   le scène-linéaire HDR doit d'abord passer par l'espace d'étalonnage.

Aucune E/S, aucune horloge, aucun aléa : mêmes entrées → même plan, même
hash, mêmes chiffres. Les noms d'espaces du préréglage ACES sont les noms
*normalisés YourCut* ; leur correspondance avec les noms exacts d'une config
OCIO amont se fait à l'intégration moteur, pas ici.
"""

from __future__ import annotations

import colorsys
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "ACES_VERSIONS",
    "LUMA_COEFFS",
    "MEASUREMENT_POINTS",
    "PURPOSES",
    "TRANSFERS",
    "ColorSpaceDef",
    "CouleurError",
    "DisplayView",
    "LookDef",
    "MatteStats",
    "OcioConfig",
    "PipelinePlan",
    "PipelineStep",
    "Qualifier",
    "ScopeRequest",
    "ViewTransformDef",
    "aces_config",
    "canonical_json",
    "contract_hash",
    "histogram",
    "legal_range_check",
    "matte_stats",
    "parade_rgb",
    "plan_pipeline",
    "qualifier_matte",
    "vectorscope",
    "waveform",
]

TRANSFERS = ("linear", "gamma24", "srgb", "pq", "hlg", "log")
BIT_DEPTHS = ("8ui", "10ui", "12ui", "16ui", "16f", "32f")
ACES_VERSIONS = ("1.3", "2.0")
PURPOSES = ("display", "interchange", "data")
MEASUREMENT_POINTS = ("scene_linear", "grading", "post_view_transform", "display_encoded")
SCOPE_KINDS = ("histogram", "waveform", "parade_rgb", "vectorscope", "legal_range")

# Coefficients de luma (Kr, Kg, Kb) par espace de mesure déclaré.
LUMA_COEFFS: dict[str, tuple[float, float, float]] = {
    "rec709": (0.2126, 0.7152, 0.0722),
    "rec2020": (0.2627, 0.6780, 0.0593),
    "p3_d65": (0.2289746, 0.6917385, 0.0792869),
    "acescg": (0.2722287, 0.6740818, 0.0536895),  # AP1
    "aces2065_1": (0.0, 1.0, 0.0),  # AP0 : Y porté par le canal vert (approx. documentée)
}

# Rôles OCIO standards reconnus ; un rôle personnalisé doit être préfixé "yc_".
STANDARD_ROLES = frozenset({
    "default", "scene_linear", "compositing_log", "color_timing",
    "texture_paint", "matte_paint", "reference",
    "interchange_scene", "interchange_display",
})


class CouleurError(Exception):
    """Erreur typée du contrat couleur (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _err(code: str, message: str) -> CouleurError:
    return CouleurError(code, message)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def contract_hash(obj: Any) -> str:
    """``sha256:<hex>`` du JSON canonique — lie approbation et réglages exacts."""
    return "sha256:" + hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def _check_name(name: Any, what: str) -> str:
    if not isinstance(name, str) or not name.strip() or len(name) > 128:
        raise _err("invalid_name", f"{what} : nom invalide {name!r}")
    if any(ord(c) < 0x20 for c in name):
        raise _err("invalid_name", f"{what} : caractère de contrôle dans {name!r}")
    return name


def _reject_unknown(d: Mapping[str, Any], allowed: set[str], what: str) -> None:
    unknown = set(d) - allowed
    if unknown:
        raise _err("unknown_field", f"{what} : champs inconnus {sorted(unknown)}")


# --------------------------------------------------------------------------
# 1. Descripteur OCIO normalisé
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ColorSpaceDef:
    name: str
    transfer: str = "linear"
    bit_depth: str = "32f"
    is_data: bool = False          # masques/normales : aucune transform couleur
    family: str = ""

    def __post_init__(self) -> None:
        _check_name(self.name, "espace colorimétrique")
        if self.transfer not in TRANSFERS:
            raise _err("invalid_transfer", f"{self.name} : transfert {self.transfer!r} hors {TRANSFERS}")
        if self.bit_depth not in BIT_DEPTHS:
            raise _err("invalid_bit_depth", f"{self.name} : bit_depth {self.bit_depth!r} hors {BIT_DEPTHS}")
        if self.is_data and self.transfer != "linear":
            raise _err("data_not_linear", f"{self.name} : un espace data est linéaire par définition")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "transfer": self.transfer, "bit_depth": self.bit_depth,
                "is_data": self.is_data, "family": self.family}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "ColorSpaceDef":
        _reject_unknown(d, {"name", "transfer", "bit_depth", "is_data", "family"}, "ColorSpaceDef")
        return cls(name=d["name"], transfer=d.get("transfer", "linear"),
                   bit_depth=d.get("bit_depth", "32f"), is_data=bool(d.get("is_data", False)),
                   family=d.get("family", ""))


@dataclass(frozen=True)
class LookDef:
    name: str
    process_space: str             # espace dans lequel le look s'applique

    def __post_init__(self) -> None:
        _check_name(self.name, "look")
        _check_name(self.process_space, "look.process_space")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "process_space": self.process_space}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "LookDef":
        _reject_unknown(d, {"name", "process_space"}, "LookDef")
        return cls(name=d["name"], process_space=d["process_space"])


@dataclass(frozen=True)
class ViewTransformDef:
    name: str
    from_reference: str = "scene"      # OCIO v2 : "scene" | "display"
    to_reference: str = "display"

    def __post_init__(self) -> None:
        _check_name(self.name, "view transform")
        if self.from_reference not in ("scene", "display") or self.to_reference not in ("scene", "display"):
            raise _err("invalid_reference", f"{self.name} : références scene|display uniquement")
        if self.from_reference == self.to_reference:
            raise _err("invalid_reference", f"{self.name} : un view transform change de référence")

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "from_reference": self.from_reference,
                "to_reference": self.to_reference}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "ViewTransformDef":
        _reject_unknown(d, {"name", "from_reference", "to_reference"}, "ViewTransformDef")
        return cls(name=d["name"], from_reference=d.get("from_reference", "scene"),
                   to_reference=d.get("to_reference", "display"))


@dataclass(frozen=True)
class DisplayView:
    """Une vue d'un display : soit view transform (+ look optionnel), soit
    un espace display direct (vue « raw »/utilitaire), jamais les deux."""
    view: str
    view_transform: Optional[str] = None
    display_space: Optional[str] = None
    look: Optional[str] = None

    def __post_init__(self) -> None:
        _check_name(self.view, "vue")
        if bool(self.view_transform) == bool(self.display_space):
            raise _err("invalid_view",
                       f"vue {self.view!r} : exactement un de view_transform / display_space")
        if self.look and not self.view_transform:
            raise _err("invalid_view", f"vue {self.view!r} : un look exige un view transform")

    def to_dict(self) -> dict[str, Any]:
        return {"view": self.view, "view_transform": self.view_transform,
                "display_space": self.display_space, "look": self.look}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "DisplayView":
        _reject_unknown(d, {"view", "view_transform", "display_space", "look"}, "DisplayView")
        return cls(view=d["view"], view_transform=d.get("view_transform"),
                   display_space=d.get("display_space"), look=d.get("look"))


@dataclass(frozen=True)
class OcioConfig:
    name: str
    ocio_version: str                       # "2.x" (view transforms = OCIO v2)
    colorspaces: tuple[ColorSpaceDef, ...]
    roles: Mapping[str, str] = field(default_factory=dict)
    displays: Mapping[str, tuple[DisplayView, ...]] = field(default_factory=dict)
    looks: tuple[LookDef, ...] = ()
    view_transforms: tuple[ViewTransformDef, ...] = ()
    active_displays: tuple[str, ...] = ()
    active_views: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_name(self.name, "config OCIO")
        parts = str(self.ocio_version).split(".")
        if len(parts) < 2 or not all(p.isdigit() for p in parts[:2]) or int(parts[0]) != 2:
            raise _err("unsupported_ocio_version",
                       f"ocio_version {self.ocio_version!r} : le contrat exige OCIO 2.x")
        if not self.colorspaces:
            raise _err("empty_config", "config sans espace colorimétrique")
        seen: dict[str, str] = {}
        for cs in self.colorspaces:
            key = cs.name.casefold()
            if key in seen:
                raise _err("duplicate_colorspace",
                           f"espace {cs.name!r} en double (conflit avec {seen[key]!r})")
            seen[key] = cs.name
        for group, names in (("look", [l.name for l in self.looks]),
                             ("view transform", [v.name for v in self.view_transforms])):
            folded = [n.casefold() for n in names]
            if len(set(folded)) != len(folded):
                raise _err("duplicate_name", f"{group} en double dans la config")
        # Rôles : scene_linear obligatoire, références existantes, pas de data.
        if "scene_linear" not in self.roles:
            raise _err("missing_role", "rôle scene_linear obligatoire")
        for role, space in self.roles.items():
            if role not in STANDARD_ROLES and not role.startswith("yc_"):
                raise _err("unknown_role", f"rôle {role!r} : standard ou préfixé yc_ uniquement")
            target = self.space(space)  # lève si inconnu
            if target.is_data:
                raise _err("role_is_data", f"rôle {role} -> {space!r} : un espace data ne peut porter un rôle couleur")
        if self.space(self.roles["scene_linear"]).transfer != "linear":
            raise _err("scene_linear_not_linear", "scene_linear doit être un espace linéaire")
        for look in self.looks:
            if self.space(look.process_space).is_data:
                raise _err("look_on_data", f"look {look.name!r} : process_space data interdit")
        vt_names = {v.name for v in self.view_transforms}
        look_names = {l.name for l in self.looks}
        for display, views in self.displays.items():
            _check_name(display, "display")
            if not views:
                raise _err("empty_display", f"display {display!r} sans vue")
            vnames = [v.view.casefold() for v in views]
            if len(set(vnames)) != len(vnames):
                raise _err("duplicate_view", f"display {display!r} : vue en double")
            for v in views:
                if v.view_transform and v.view_transform not in vt_names:
                    raise _err("unknown_view_transform",
                               f"{display}/{v.view} : view transform {v.view_transform!r} inconnu")
                if v.display_space:
                    self.space(v.display_space)
                if v.look and v.look not in look_names:
                    raise _err("unknown_look", f"{display}/{v.view} : look {v.look!r} inconnu")
        for d in self.active_displays:
            if d not in self.displays:
                raise _err("unknown_display", f"active_displays : {d!r} inconnu")
        all_views = {v.view for views in self.displays.values() for v in views}
        for v in self.active_views:
            if v not in all_views:
                raise _err("unknown_view", f"active_views : {v!r} inconnue sur tous les displays")

    # -- accès --------------------------------------------------------------
    def space(self, name: str) -> ColorSpaceDef:
        for cs in self.colorspaces:
            if cs.name == name:
                return cs
        raise _err("unknown_colorspace", f"espace colorimétrique inconnu : {name!r}")

    def role_space(self, role: str) -> ColorSpaceDef:
        if role not in self.roles:
            raise _err("missing_role", f"rôle absent de la config : {role}")
        return self.space(self.roles[role])

    def find_view(self, display: str, view: str) -> DisplayView:
        if display not in self.displays:
            raise _err("unknown_display", f"display inconnu : {display!r}")
        for v in self.displays[display]:
            if v.view == view:
                return v
        raise _err("unknown_view", f"vue {view!r} inconnue sur le display {display!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "ocio_version": self.ocio_version,
            "colorspaces": [c.to_dict() for c in self.colorspaces],
            "roles": dict(sorted(self.roles.items())),
            "displays": {d: [v.to_dict() for v in views]
                         for d, views in sorted(self.displays.items())},
            "looks": [l.to_dict() for l in self.looks],
            "view_transforms": [v.to_dict() for v in self.view_transforms],
            "active_displays": list(self.active_displays),
            "active_views": list(self.active_views),
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "OcioConfig":
        _reject_unknown(d, {"name", "ocio_version", "colorspaces", "roles", "displays",
                            "looks", "view_transforms", "active_displays", "active_views"},
                        "OcioConfig")
        return cls(
            name=d["name"], ocio_version=d["ocio_version"],
            colorspaces=tuple(ColorSpaceDef.from_dict(c) for c in d["colorspaces"]),
            roles=dict(d.get("roles", {})),
            displays={k: tuple(DisplayView.from_dict(v) for v in vs)
                      for k, vs in d.get("displays", {}).items()},
            looks=tuple(LookDef.from_dict(l) for l in d.get("looks", ())),
            view_transforms=tuple(ViewTransformDef.from_dict(v)
                                  for v in d.get("view_transforms", ())),
            active_displays=tuple(d.get("active_displays", ())),
            active_views=tuple(d.get("active_views", ())),
        )

    @property
    def config_hash(self) -> str:
        return contract_hash(self.to_dict())


def aces_config(aces_version: str = "1.3", ocio_version: str = "2.3") -> OcioConfig:
    """Préréglage ACES normalisé YourCut (noms à mapper à l'intégration).

    AP0 (ACES2065-1) = interchange/archive ; AP1 (ACEScg) = travail ;
    ACEScc/ACEScct = étalonnage log. La version ACES de l'output transform
    fait partie du nom de vue : 1.3 et 2.0 ne rendent pas la même image,
    le hash de config les distingue donc.
    """
    if aces_version not in ACES_VERSIONS:
        raise _err("unsupported_aces_version", f"ACES {aces_version!r} hors {ACES_VERSIONS}")
    vt = f"ACES {aces_version} Output Transform"
    spaces = (
        ColorSpaceDef("ACES2065-1", "linear", "16f", family="ACES"),
        ColorSpaceDef("ACEScg", "linear", "32f", family="ACES"),
        ColorSpaceDef("ACEScc", "log", "32f", family="ACES"),
        ColorSpaceDef("ACEScct", "log", "32f", family="ACES"),
        ColorSpaceDef("Linear Rec.709", "linear", "32f", family="Rec.709"),
        ColorSpaceDef("Rec.709 Display", "gamma24", "10ui", family="Display"),
        ColorSpaceDef("sRGB Display", "srgb", "8ui", family="Display"),
        ColorSpaceDef("Rec.2020 PQ Display", "pq", "10ui", family="Display"),
        ColorSpaceDef("Rec.2020 HLG Display", "hlg", "10ui", family="Display"),
        ColorSpaceDef("Raw Data", "linear", "32f", is_data=True, family="Data"),
    )
    def views(display_space: str) -> tuple[DisplayView, ...]:
        return (
            DisplayView(f"ACES {aces_version}", view_transform=vt),
            DisplayView("Raw", display_space=display_space),
            DisplayView("Log", display_space="ACEScct"),
        )
    return OcioConfig(
        name=f"YourCut ACES {aces_version}",
        ocio_version=ocio_version,
        colorspaces=spaces,
        roles={"scene_linear": "ACEScg", "interchange_scene": "ACES2065-1",
               "color_timing": "ACEScct", "default": "ACEScg",
               "texture_paint": "sRGB Display", "matte_paint": "ACEScct"},
        displays={"Rec.709": views("Rec.709 Display"),
                  "sRGB": views("sRGB Display"),
                  "Rec.2020 PQ": views("Rec.2020 PQ Display")},
        view_transforms=(ViewTransformDef(vt),),
        active_displays=("Rec.709", "sRGB", "Rec.2020 PQ"),
        active_views=(f"ACES {aces_version}", "Raw", "Log"),
    )


# --------------------------------------------------------------------------
# 2. Plan de pipeline
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class PipelineStep:
    kind: str        # identity|input_transform|working_conversion|look|
                     # view_transform|display_encoding|interchange_conversion
    from_space: str
    to_space: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "from_space": self.from_space,
                "to_space": self.to_space, "detail": self.detail}


@dataclass(frozen=True)
class PipelinePlan:
    config_hash: str
    purpose: str
    source_space: str
    working_space: Optional[str]
    display: Optional[str]
    view: Optional[str]
    output_space: str
    peak_nits: Optional[float]
    steps: tuple[PipelineStep, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"config_hash": self.config_hash, "purpose": self.purpose,
                "source_space": self.source_space, "working_space": self.working_space,
                "display": self.display, "view": self.view,
                "output_space": self.output_space, "peak_nits": self.peak_nits,
                "steps": [s.to_dict() for s in self.steps]}

    @property
    def plan_hash(self) -> str:
        return contract_hash(self.to_dict())


def plan_pipeline(
    config: OcioConfig,
    source_space: str,
    *,
    purpose: str = "display",
    working_space: Optional[str] = None,
    display: Optional[str] = None,
    view: Optional[str] = None,
    output_space: Optional[str] = None,
    look: Optional[str] = None,
    peak_nits: Optional[float] = None,
    allow_log_grading: bool = False,
) -> PipelinePlan:
    """Plan ordonné source → travail → (look) → view transform → sortie.

    Règles dures (refus typés, jamais de correction silencieuse) : data en
    identité stricte ; interchange = espace ``interchange_scene`` sans look
    ni view transform ; display = display+vue existants, look *avant* le
    view transform et dans son ``process_space`` ; sortie PQ ⇒ ``peak_nits``
    déclaré dans [100, 10000] ; espace de travail linéaire (log d'étalonnage
    type ACEScct seulement si ``allow_log_grading`` explicite).
    """
    if purpose not in PURPOSES:
        raise _err("invalid_purpose", f"purpose {purpose!r} hors {PURPOSES}")
    src = config.space(source_space)

    if purpose == "data" or src.is_data:
        if purpose != "data" or not src.is_data:
            raise _err("data_mismatch",
                       "purpose=data exige un espace is_data, et réciproquement")
        out = output_space or source_space
        if out != source_space or look or display or view:
            raise _err("data_not_identity",
                       "les données non-couleur traversent en identité : ni conversion, ni look, ni vue")
        step = PipelineStep("identity", source_space, source_space, "data bypass")
        return PipelinePlan(config.config_hash, purpose, source_space, None,
                            None, None, out, None, (step,))

    working = working_space or config.roles["scene_linear"]
    work = config.space(working)
    if work.is_data:
        raise _err("working_is_data", f"espace de travail data interdit : {working!r}")
    if work.transfer != "linear" and not (allow_log_grading and work.transfer == "log"):
        raise _err("working_not_linear",
                   f"espace de travail {working!r} ({work.transfer}) : linéaire requis "
                   "(log d'étalonnage seulement avec allow_log_grading=True)")

    steps: list[PipelineStep] = []
    if source_space != working:
        steps.append(PipelineStep("input_transform", source_space, working,
                                  "IDT / conversion vers l'espace de travail"))

    if purpose == "interchange":
        if look or display or view:
            raise _err("interchange_has_view",
                       "interchange ACES : ni look, ni display, ni view transform")
        target = output_space or config.role_space("interchange_scene").name
        if target != config.roles.get("interchange_scene"):
            raise _err("interchange_not_ap0",
                       f"interchange doit viser le rôle interchange_scene "
                       f"({config.roles.get('interchange_scene')!r}), pas {target!r}")
        if working != target:
            steps.append(PipelineStep("interchange_conversion", working, target,
                                      "AP1 -> AP0, scène-référencé, sans tone mapping"))
        return PipelinePlan(config.config_hash, purpose, source_space, working,
                            None, None, target, None, tuple(steps))

    # purpose == "display"
    if not display or not view:
        raise _err("missing_display_view", "purpose=display exige display et view explicites")
    dv = config.find_view(display, view)
    chosen_look = look or dv.look
    if chosen_look:
        match = [l for l in config.looks if l.name == chosen_look]
        if not match:
            raise _err("unknown_look", f"look inconnu : {chosen_look!r}")
        if match[0].process_space != working:
            raise _err("look_process_space",
                       f"look {chosen_look!r} défini dans {match[0].process_space!r}, "
                       f"espace de travail {working!r} : conversion explicite requise")
        steps.append(PipelineStep("look", working, working, chosen_look))

    if dv.view_transform:
        out = output_space
        if not out:
            raise _err("missing_output_space",
                       "vue à view transform : output_space (encodage display) explicite requis")
        out_def = config.space(out)
        if out_def.is_data or out_def.transfer == "linear":
            raise _err("output_not_display",
                       f"sortie display {out!r} : encodage display non linéaire requis")
        steps.append(PipelineStep("view_transform", working, out, dv.view_transform))
        steps.append(PipelineStep("display_encoding", out, out,
                                  f"{display} / {view}"))
    else:
        out = output_space or dv.display_space
        if out != dv.display_space:
            raise _err("raw_view_output_mismatch",
                       f"vue raw {view!r} : sortie {dv.display_space!r} imposée, pas {out!r}")
        out_def = config.space(out)  # type: ignore[arg-type]
        if working != out:
            steps.append(PipelineStep("working_conversion", working, out,  # type: ignore[arg-type]
                                      "vue raw : conversion directe, aucun tone mapping"))

    if out_def.transfer == "pq":
        if peak_nits is None or not 100.0 <= float(peak_nits) <= 10000.0:
            raise _err("pq_needs_peak_nits",
                       "sortie PQ : peak_nits déclaré dans [100, 10000] obligatoire")
    elif peak_nits is not None:
        raise _err("peak_nits_on_sdr",
                   f"peak_nits sans objet pour une sortie {out_def.transfer} (PQ uniquement)")
    return PipelinePlan(config.config_hash, purpose, source_space, working,
                        display, view, out,  # type: ignore[arg-type]
                        float(peak_nits) if peak_nits is not None else None,
                        tuple(steps))


# --------------------------------------------------------------------------
# 3. Scopes (point de mesure explicite)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ScopeRequest:
    kind: str
    measurement_point: str
    luma_space: str = "rec709"
    bins: int = 256
    width: Optional[int] = None        # waveform/parade : largeur image
    range: str = "full"                # full | legal (plage légale visée)

    def __post_init__(self) -> None:
        if self.kind not in SCOPE_KINDS:
            raise _err("invalid_scope_kind", f"scope {self.kind!r} hors {SCOPE_KINDS}")
        if self.measurement_point not in MEASUREMENT_POINTS:
            raise _err("invalid_measurement_point",
                       f"point de mesure {self.measurement_point!r} hors {MEASUREMENT_POINTS} : "
                       "un scope sans point de mesure est ambigu")
        if self.luma_space not in LUMA_COEFFS:
            raise _err("unknown_luma_space", f"luma_space {self.luma_space!r} hors {sorted(LUMA_COEFFS)}")
        if not 16 <= self.bins <= 1024:
            raise _err("invalid_bins", "bins dans [16, 1024]")
        if self.kind in ("waveform", "parade_rgb") and (not self.width or self.width <= 0):
            raise _err("missing_width", f"{self.kind} exige width > 0")
        if self.range not in ("full", "legal"):
            raise _err("invalid_range", "range : full | legal")

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "measurement_point": self.measurement_point,
                "luma_space": self.luma_space, "bins": self.bins,
                "width": self.width, "range": self.range}


Pixel = tuple[float, float, float]


def _pixels(pixels: Sequence[Sequence[float]]) -> list[Pixel]:
    px = [tuple(float(v) for v in p) for p in pixels]
    if not px:
        raise _err("empty_pixels", "aucun pixel à mesurer")
    for p in px:
        if len(p) != 3 or not all(math.isfinite(v) for v in p):
            raise _err("invalid_pixel", f"pixel invalide : {p!r}")
    return px  # type: ignore[return-value]


def _luma(p: Pixel, coeffs: tuple[float, float, float]) -> float:
    return coeffs[0] * p[0] + coeffs[1] * p[1] + coeffs[2] * p[2]


def _percentile(sorted_vals: list[float], q: float) -> float:
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def histogram(pixels: Sequence[Sequence[float]], request: ScopeRequest) -> dict[str, Any]:
    """Histogramme RGB+luma sur [0,1] ; hors-plage comptés à part (jamais écrêtés)."""
    if request.kind != "histogram":
        raise _err("scope_kind_mismatch", "histogram() exige une requête kind=histogram")
    px = _pixels(pixels)
    coeffs = LUMA_COEFFS[request.luma_space]
    out: dict[str, Any] = {"request": request.to_dict(), "total": len(px)}
    series = {"r": [p[0] for p in px], "g": [p[1] for p in px], "b": [p[2] for p in px],
              "y": [_luma(p, coeffs) for p in px]}
    for name, vals in series.items():
        bins = [0] * request.bins
        under = over = 0
        for v in vals:
            if v < 0.0:
                under += 1
            elif v > 1.0:
                over += 1
            else:
                bins[min(request.bins - 1, int(v * request.bins))] += 1
        out[name] = {"bins": bins, "under": under, "over": over}
    ys = sorted(series["y"])
    out["luma_percentiles"] = {f"p{int(q*100)}": round(_percentile(ys, q), 6)
                               for q in (0.01, 0.05, 0.5, 0.95, 0.99)}
    return out


def _columns(px: list[Pixel], width: int, fn) -> list[dict[str, float]]:
    if len(px) % width:
        raise _err("width_mismatch", "width doit diviser le nombre de pixels")
    height = len(px) // width
    cols = []
    for x in range(width):
        vals = [fn(px[y * width + x]) for y in range(height)]
        cols.append({"min": round(min(vals), 6), "max": round(max(vals), 6),
                     "mean": round(sum(vals) / len(vals), 6)})
    return cols


def waveform(pixels: Sequence[Sequence[float]], request: ScopeRequest) -> dict[str, Any]:
    if request.kind != "waveform":
        raise _err("scope_kind_mismatch", "waveform() exige une requête kind=waveform")
    px = _pixels(pixels)
    coeffs = LUMA_COEFFS[request.luma_space]
    return {"request": request.to_dict(), "total": len(px),
            "columns": _columns(px, request.width, lambda p: _luma(p, coeffs))}  # type: ignore[arg-type]


def parade_rgb(pixels: Sequence[Sequence[float]], request: ScopeRequest) -> dict[str, Any]:
    if request.kind != "parade_rgb":
        raise _err("scope_kind_mismatch", "parade_rgb() exige une requête kind=parade_rgb")
    px = _pixels(pixels)
    return {"request": request.to_dict(), "total": len(px),
            "channels": {c: _columns(px, request.width, lambda p, i=i: p[i])  # type: ignore[arg-type]
                         for i, c in enumerate("rgb")}}


def vectorscope(pixels: Sequence[Sequence[float]], request: ScopeRequest) -> dict[str, Any]:
    """Grille Cb/Cr (axes : Cb horizontal, Cr vertical), chroma max et
    écart moyen à la ligne des tons chair (~123° depuis l'axe +Cb) pour les
    pixels assez saturés pour que l'angle ait un sens (chroma >= 0,02)."""
    if request.kind != "vectorscope":
        raise _err("scope_kind_mismatch", "vectorscope() exige une requête kind=vectorscope")
    px = _pixels(pixels)
    kr, kg, kb = LUMA_COEFFS[request.luma_space]
    bins = request.bins if request.bins <= 128 else 128
    grid = [[0] * bins for _ in range(bins)]
    max_chroma = 0.0
    skin_devs: list[float] = []
    for p in px:
        y = _luma(p, (kr, kg, kb))
        cb = (p[2] - y) / (2.0 * (1.0 - kb)) if kb < 1.0 else 0.0
        cr = (p[0] - y) / (2.0 * (1.0 - kr)) if kr < 1.0 else 0.0
        chroma = math.hypot(cb, cr)
        max_chroma = max(max_chroma, chroma)
        if chroma >= 0.02:
            angle = math.degrees(math.atan2(cr, cb)) % 360.0
            dev = abs(angle - 123.0)
            skin_devs.append(min(dev, 360.0 - dev))
        i = min(bins - 1, max(0, int((cb + 0.5) * bins)))
        j = min(bins - 1, max(0, int((cr + 0.5) * bins)))
        grid[j][i] += 1
    return {"request": request.to_dict(), "total": len(px), "grid_bins": bins,
            "grid": grid, "max_chroma": round(max_chroma, 6),
            "skin_tone_mean_deviation_deg": (round(sum(skin_devs) / len(skin_devs), 4)
                                             if skin_devs else None),
            "skin_tone_samples": len(skin_devs)}


def legal_range_check(pixels: Sequence[Sequence[float]], request: ScopeRequest,
                      bit_depth: int = 10) -> dict[str, Any]:
    """Plage légale broadcast : codes Y'CbCr limités (16–235 / 16–240 en
    8 bit, mis à l'échelle). Entrée = RGB encodé display dans [0,1] nominal ;
    les valeurs hors [0,1] sont comptées illégales, pas écrêtées."""
    if request.kind != "legal_range":
        raise _err("scope_kind_mismatch", "legal_range_check() exige kind=legal_range")
    if request.measurement_point != "display_encoded":
        raise _err("legal_needs_display",
                   "la plage légale ne se mesure que sur le signal display encodé")
    if bit_depth not in (8, 10, 12):
        raise _err("invalid_bit_depth", "bit_depth : 8 | 10 | 12")
    px = _pixels(pixels)
    kr, kg, kb = LUMA_COEFFS[request.luma_space]
    scale = 2 ** (bit_depth - 8)
    y_lo, y_hi, c_lo, c_hi = 16 * scale, 235 * scale, 16 * scale, 240 * scale
    illegal = 0
    worst = 0.0
    for p in px:
        y = _luma(p, (kr, kg, kb))
        cb = (p[2] - y) / (2.0 * (1.0 - kb)) if kb < 1.0 else 0.0
        cr = (p[0] - y) / (2.0 * (1.0 - kr)) if kr < 1.0 else 0.0
        codes = (16 * scale + 219 * scale * y,
                 128 * scale + 224 * scale * cb,
                 128 * scale + 224 * scale * cr)
        margins = (y_lo - codes[0], codes[0] - y_hi,
                   c_lo - codes[1], codes[1] - c_hi,
                   c_lo - codes[2], codes[2] - c_hi)
        if max(margins) > 0:
            illegal += 1
            worst = max(worst, max(margins))
    return {"request": request.to_dict(), "total": len(px), "bit_depth": bit_depth,
            "illegal": illegal, "illegal_ratio": round(illegal / len(px), 6),
            "worst_excursion_codes": round(worst, 3)}


# --------------------------------------------------------------------------
# 4. Qualifier HSL / échantillons RGB
# --------------------------------------------------------------------------

def _smoothstep(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def _band(x: float, lo: float, hi: float, soft: float) -> float:
    """Trapèze doux : alpha = 0,5 exactement sur lo et hi, plateau à 1
    seulement si soft <= (hi-lo)/2 (sinon pic < 1, assumé), 0 à soft
    au-delà des frontières."""
    if soft == 0.0:
        return 1.0 if lo <= x <= hi else 0.0
    rise = _smoothstep((x - (lo - soft)) / (2.0 * soft))
    fall = 1.0 - _smoothstep((x - (hi - soft)) / (2.0 * soft))
    return rise * fall


@dataclass(frozen=True)
class Qualifier:
    """Sélection secondaire. Au moins un critère actif : teinte, saturation,
    luminance (bandes HSL) ou échantillons RGB 3D. Les critères actifs se
    multiplient (ET doux). ``invert`` inverse la matte finale."""
    hue_center_deg: Optional[float] = None
    hue_width_deg: float = 60.0
    hue_softness_deg: float = 10.0
    sat_lo: Optional[float] = None
    sat_hi: Optional[float] = None
    sat_softness: float = 0.1
    luma_lo: Optional[float] = None
    luma_hi: Optional[float] = None
    luma_softness: float = 0.1
    samples_rgb: tuple[Pixel, ...] = ()
    sample_radius: float = 0.25
    sample_softness: float = 0.1
    invert: bool = False
    clean_black: float = 0.0       # matte < seuil -> 0 (plan, appliqué ici)
    clean_white: float = 1.0       # matte > seuil -> 1

    def __post_init__(self) -> None:
        active = (self.hue_center_deg is not None or self.sat_lo is not None
                  or self.luma_lo is not None or bool(self.samples_rgb))
        if not active:
            raise _err("qualifier_empty", "qualifier sans critère actif : sélection indéfinie")
        if self.hue_center_deg is not None:
            if not 0.0 <= self.hue_center_deg < 360.0:
                raise _err("invalid_hue", "hue_center_deg dans [0, 360)")
            if not 0.0 < self.hue_width_deg <= 360.0:
                raise _err("invalid_hue", "hue_width_deg dans (0, 360]")
            if not 0.0 <= self.hue_softness_deg <= self.hue_width_deg:
                raise _err("invalid_softness", "hue_softness_deg dans [0, hue_width_deg]")
        for name, lo, hi, soft in (("sat", self.sat_lo, self.sat_hi, self.sat_softness),
                                   ("luma", self.luma_lo, self.luma_hi, self.luma_softness)):
            if (lo is None) != (hi is None):
                raise _err("invalid_band", f"{name} : lo et hi ensemble ou aucun")
            if lo is not None and not 0.0 <= lo <= hi <= 1.0:  # type: ignore[operator]
                raise _err("invalid_band", f"{name} : 0 <= lo <= hi <= 1 requis")
            if not 0.0 <= soft <= 1.0:
                raise _err("invalid_softness", f"{name}_softness dans [0, 1]")
        for s in self.samples_rgb:
            if len(s) != 3 or not all(0.0 <= v <= 1.0 for v in s):
                raise _err("invalid_sample", f"échantillon RGB hors [0,1]^3 : {s!r}")
        if self.samples_rgb and not (0.0 < self.sample_radius <= math.sqrt(3.0)
                                     and 0.0 <= self.sample_softness <= self.sample_radius):
            raise _err("invalid_sample", "sample_radius/softness incohérents")
        if not 0.0 <= self.clean_black < self.clean_white <= 1.0:
            raise _err("invalid_clean", "0 <= clean_black < clean_white <= 1 requis")

    def to_dict(self) -> dict[str, Any]:
        return {"hue_center_deg": self.hue_center_deg, "hue_width_deg": self.hue_width_deg,
                "hue_softness_deg": self.hue_softness_deg,
                "sat_lo": self.sat_lo, "sat_hi": self.sat_hi, "sat_softness": self.sat_softness,
                "luma_lo": self.luma_lo, "luma_hi": self.luma_hi,
                "luma_softness": self.luma_softness,
                "samples_rgb": [list(s) for s in self.samples_rgb],
                "sample_radius": self.sample_radius, "sample_softness": self.sample_softness,
                "invert": self.invert, "clean_black": self.clean_black,
                "clean_white": self.clean_white}

    @property
    def qualifier_hash(self) -> str:
        return contract_hash(self.to_dict())


def qualifier_matte(pixels: Sequence[Sequence[float]], qualifier: Qualifier,
                    luma_space: str = "rec709") -> list[float]:
    """Alpha de sélection par pixel, dans [0,1].

    Pixels d'étalonnage dans [0,1]^3 uniquement : un pixel scène-linéaire
    > 1 ou négatif est refusé (le qualifier ne doit pas deviner l'espace).
    Un pixel gris (saturation ~0) n'a pas de teinte : le critère teinte le
    rejette, sauf si aucun critère teinte n'est actif.
    """
    if luma_space not in LUMA_COEFFS:
        raise _err("unknown_luma_space", f"luma_space {luma_space!r} inconnu")
    coeffs = LUMA_COEFFS[luma_space]
    px = _pixels(pixels)
    for p in px:
        if not all(0.0 <= v <= 1.0 for v in p):
            raise _err("qualifier_pixel_out_of_range",
                       f"pixel hors [0,1]^3 pour le qualifier : {p!r} "
                       "(convertir d'abord vers l'espace d'étalonnage)")
    q = qualifier
    matte: list[float] = []
    for r, g, b in px:
        alpha = 1.0
        h, _lightness, s = colorsys.rgb_to_hls(r, g, b)
        if q.hue_center_deg is not None:
            if s < 1e-6:
                alpha = 0.0
            else:
                dist = abs(h * 360.0 - q.hue_center_deg)
                dist = min(dist, 360.0 - dist)
                half, soft = q.hue_width_deg / 2.0, q.hue_softness_deg
                if soft == 0.0:
                    alpha *= 1.0 if dist <= half else 0.0
                else:
                    alpha *= 1.0 - _smoothstep((dist - (half - soft)) / (2.0 * soft))
        if q.sat_lo is not None:
            alpha *= _band(s, q.sat_lo, q.sat_hi, q.sat_softness)  # type: ignore[arg-type]
        if q.luma_lo is not None:
            alpha *= _band(_luma((r, g, b), coeffs), q.luma_lo, q.luma_hi,  # type: ignore[arg-type]
                           q.luma_softness)
        if q.samples_rgb:
            dist = min(math.dist((r, g, b), sample) for sample in q.samples_rgb)
            if q.sample_softness == 0.0:
                alpha *= 1.0 if dist <= q.sample_radius else 0.0
            else:
                alpha *= 1.0 - _smoothstep(
                    (dist - (q.sample_radius - q.sample_softness)) / (2.0 * q.sample_softness))
        if q.invert:
            alpha = 1.0 - alpha
        if alpha < q.clean_black:
            alpha = 0.0
        elif alpha > q.clean_white:
            alpha = 1.0
        matte.append(round(min(1.0, max(0.0, alpha)), 6))
    return matte


@dataclass(frozen=True)
class MatteStats:
    total: int
    coverage: float          # moyenne alpha (part effective sélectionnée)
    fully_in: int            # alpha == 1
    fully_out: int           # alpha == 0
    partial: int             # 0 < alpha < 1 (bords doux)

    def to_dict(self) -> dict[str, Any]:
        return {"total": self.total, "coverage": self.coverage,
                "fully_in": self.fully_in, "fully_out": self.fully_out,
                "partial": self.partial}


def matte_stats(matte: Sequence[float]) -> MatteStats:
    vals = [float(v) for v in matte]
    if not vals or not all(0.0 <= v <= 1.0 for v in vals):
        raise _err("invalid_matte", "matte vide ou alpha hors [0,1]")
    return MatteStats(
        total=len(vals),
        coverage=round(sum(vals) / len(vals), 6),
        fully_in=sum(1 for v in vals if v == 1.0),
        fully_out=sum(1 for v in vals if v == 0.0),
        partial=sum(1 for v in vals if 0.0 < v < 1.0),
    )
