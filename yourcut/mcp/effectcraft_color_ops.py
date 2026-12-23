"""STATUT VAGUE 5 (2026-12-23) : branché partiellement et dit tel
quel — ``catalog()`` servi par ``effect_catalog`` (serveur/CLI),
``LutApplyRequest``/``ColorMatchRequest`` valident
``lut_apply``/``color_match_apply`` avant approbation. NON branchés :
grade Lumetri 18 paramètres (``ColorGradeRequest.to_craft_operation``,
aucun outil ne l'exécute), reframe autonome miroir/outpainting
(artefact seulement, aucun outil), ``parse_unified_request`` (pas de
surface MCP). La couleur timeline réelle = ``color_update`` avec
paramètres fins brightness/contrast/saturation_amount/temperature/
tint/gamma (vague 2 agent-09), pas le curseur intensity seul.

EffectCraft couleur / LUT / reframe — vague 2, agent 08 (module disjoint).

Contexte (rapport agent-13, 2026-12-23) : la couleur et le reframe vivent
en îlots non reliés —

1. timeline MCP : effet ``color`` = un seul curseur ``intensity``
   (saturation/contraste couplés, ``jobs_render``), effet
   ``reframe_fill`` (``fill``/``blur_fill``, focal, preset
   ``nlox_reframe_blur``) validé par ``yourcut.core.operations`` ;
2. FilmCraft/Craft : étalonnage Lumetri complet (18 paramètres bornés,
   ``craft_adapter_operations.ColorOperation``) — même nom d'outil
   ``yourcut.color_update`` que le curseur timeline, sémantique autre ;
3. LUT registre : ``yourcut.lut_apply`` / ``yourcut.color_match_apply``
   (``registry_tools``) produisent un artefact hors timeline, par
   ``asset_id`` du bundle uniquement ;
4. reframe autonome ``yourcut.reframe`` : fond miroir flou supérieur et
   outpainting MI-GAN, non branchés au MCP/CLI principal.

Ce module NE touche aucun fichier partagé (``registry*``, ``scopes``,
``server``, ``operations``, manifeste). Il fournit la couche de
validation/traduction manquante, prête à brancher par le coordinateur :

- requêtes typées fermées (aucune clé inconnue, aucun chemin libre :
  ``asset_id``/``lut_asset_id``/ids opaques seulement, refus explicite
  des clés ``path``/``file``/``url``/``model_path``… et des valeurs
  ressemblant à un chemin ou à un fichier média) ;
- paramètres bornés repris des sources réelles (``LUMETRI_PARAMS``,
  ``EFFECT_PARAM_SPECS`` via ``validate_effect_params``,
  ``plan_reframe``/``blur_filter_complex``, bornes du schéma registre
  LUT) — aucun clamp silencieux, aucun paramètre ignoré : un champ
  sans effet dans le mode choisi est refusé ;
- traduction vers les API réelles : ``ColorOperation`` (Craft),
  opérations ``effect.add`` timeline validées par le core, arguments
  registre ``lut_apply``/``color_match_apply``, ``ReframePlan`` +
  graphe FFmpeg du module autonome, graphe ``reframe_blur_graph``
  timeline ;
- honnêteté : ce qui n'est pas représentable en timeline ressort en
  ``gaps`` nommés (jamais jeté en silence) ; l'outpainting IA est
  pré-vérifié (``outpaint_status``) AVANT toute demande d'approbation
  et le statut public ne contient aucun chemin de modèle.

Style Quantum (skill quantum-royal-glass-style) : les tokens ci-dessous
concernent les panneaux couleur/reframe de l'UI (bleu royal
``#1D4ED8`` clair / ``#3B82F6`` sombre, verre dépoli, WCAG AA+,
aucune mascotte, aucun néon) — jamais les pixels vidéo par défaut :
un fond bleu royal de Short reste un choix explicite de l'utilisateur,
le défaut sûr est le fond miroir flou issu de la source.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Optional

from yourcut.core.operations import validate_effect_params
from yourcut.mcp.craft_adapter_operations import (
    LUMETRI_BOOLS,
    LUMETRI_CHOICES,
    LUMETRI_COLORS,
    LUMETRI_CURVES,
    LUMETRI_PARAMS,
    LUMETRI_SECTIONS,
    LUMETRI_WHEELS,
    ColorOperation,
    validate_lumetri_value,
)
from yourcut.mcp.effect_render import reframe_blur_graph
from yourcut.reframe.core import (
    BG_STYLES,
    blur_filter_complex,
    outpaint_status,
    plan_reframe,
)

__all__ = [
    "COLOR_PRESETS",
    "EffectcraftColorError",
    "ColorGradeRequest",
    "LutApplyRequest",
    "ColorMatchRequest",
    "ReframeRequest",
    "ROYAL_GLASS_TOKENS",
    "catalog",
    "legacy_color_intensity_factors",
    "parse_unified_request",
    "validate_asset_id",
]

# Tokens UI des panneaux couleur/reframe (skill quantum-royal-glass-style).
ROYAL_GLASS_TOKENS = MappingProxyType({
    "accent_light": "#1D4ED8",
    "accent_dark": "#3B82F6",
    "glass_blur_px": (12, 24),
    "glass_saturate_pct": (150, 170),
    "focus_ring_px": 2,
    "contrast": "WCAG AA+",
    "mascot": False,
    "neon": False,
    "applies_to": "ui_panels_only_never_video_pixels_by_default",
})

# Presets couleur sobres (rapport agent-13 §P1-6) : valeurs Lumetri
# modestes et documentées, pas de LUT « cinéma » inventée. Résolus en
# paramètres explicites, surchargeables champ par champ.
COLOR_PRESETS: Mapping[str, Mapping[str, float]] = MappingProxyType({
    "neutre_plus": MappingProxyType(
        {"contrast": 8.0, "saturation": 108.0, "vibrance": 6.0}),
    "chaud": MappingProxyType(
        {"temperature": 12.0, "tint": 3.0, "saturation": 105.0}),
    "froid": MappingProxyType(
        {"temperature": -12.0, "tint": -2.0, "saturation": 102.0}),
})

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_FORBIDDEN_KEYS = frozenset({
    "path", "file", "filepath", "file_path", "url", "uri", "model_path",
    "lut_path", "cube_path", "input", "output", "directory", "folder",
})
_MEDIA_SUFFIXES = (".cube", ".mp4", ".mov", ".mkv", ".png", ".jpg",
                   ".jpeg", ".webp", ".onnx", ".wav", ".mp3")
_MAX_AT_MS = 24 * 3600 * 1000  # borne du schéma registre color_match


class EffectcraftColorError(ValueError):
    """Refus typé : ``code`` stable pour l'IA appelante, message FR."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> EffectcraftColorError:
    return EffectcraftColorError(code, message)


def validate_asset_id(value: Any, name: str = "asset_id") -> str:
    """Id opaque du bundle uniquement — jamais un chemin ni un fichier."""
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or ".." in value or value.lower().endswith(_MEDIA_SUFFIXES):
        raise _fail(
            "invalid_id",
            f"{name}: identifiant opaque requis (aucun chemin, aucune "
            f"extension de fichier), reçu {value!r}")
    return value


def _check_no_free_path_keys(payload: Mapping, where: str) -> None:
    for key in payload:
        if not isinstance(key, str) or key.lower() in _FORBIDDEN_KEYS:
            raise _fail(
                "free_path_forbidden",
                f"{where}: clé {key!r} interdite — asset_id seulement, "
                "aucun chemin libre")


def _closed_keys(payload: Mapping, allowed: frozenset, where: str) -> None:
    _check_no_free_path_keys(payload, where)
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise _fail(
            "unknown_field",
            f"{where}: champs hors catalogue fermé {unknown} "
            f"(autorisés: {sorted(allowed)})")


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= float(value) <= hi:
        raise _fail(
            "out_of_bounds",
            f"{name}: nombre fini dans [{lo:g}, {hi:g}] requis "
            f"(aucun clamp silencieux), reçu {value!r}")
    return float(value)


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise _fail(
            "out_of_bounds",
            f"{name}: entier dans [{lo}, {hi}] requis, reçu {value!r}")
    return value


# ------------------------------------------------------------------ couleur
@dataclass(frozen=True)
class ColorGradeRequest:
    """Étalonnage fin d'un clip : preset sobre et/ou paramètres Lumetri.

    Traductions réelles : :meth:`to_craft_operation` (Lumetri complet,
    précondition effet lumetri sur le clip) et
    :meth:`to_timeline_effects` (sous-ensemble représentable par les
    effets timeline ``saturation``/``brightness_contrast``, le reste en
    ``gaps`` nommés — jamais perdu en silence).
    """

    clip_id: str
    values: Mapping = field(default_factory=dict)
    preset: Optional[str] = None
    section: str = "basic"

    def __post_init__(self) -> None:
        object.__setattr__(self, "clip_id",
                           validate_asset_id(self.clip_id, "clip_id"))
        if self.section not in LUMETRI_SECTIONS:
            raise _fail("unknown_section",
                        f"section {self.section!r} hors "
                        f"{list(LUMETRI_SECTIONS)}")
        if not isinstance(self.values, Mapping):
            raise _fail("invalid_values", "values: objet requis")
        _check_no_free_path_keys(self.values, "color_grade.values")
        resolved: dict = {}
        if self.preset is not None:
            if self.preset not in COLOR_PRESETS:
                raise _fail("unknown_preset",
                            f"preset couleur {self.preset!r} hors "
                            f"{sorted(COLOR_PRESETS)}")
            resolved.update(COLOR_PRESETS[self.preset])
        for name, value in self.values.items():
            try:
                resolved[name] = validate_lumetri_value(name, value)
            except Exception as exc:  # OperationError -> code stable
                raise _fail("unknown_param", str(exc)) from exc
        if (resolved.get("hsl_luma_min", 0) > resolved.get("hsl_luma_max", 100)
                and "hsl_luma_min" in resolved and "hsl_luma_max" in resolved):
            raise _fail("invalid_values", "hsl_luma_min > hsl_luma_max")
        if not resolved:
            raise _fail("empty_grade",
                        "étalonnage vide : preset ou au moins un "
                        "paramètre requis (pas de no-op silencieux)")
        object.__setattr__(self, "values", MappingProxyType(resolved))

    def to_craft_operation(self) -> ColorOperation:
        """API réelle Craft/FilmCraft (outil ``yourcut.color_update``)."""
        return ColorOperation(clip_id=self.clip_id,
                              values=dict(self.values),
                              section=self.section)

    def to_timeline_effects(self, effect_id: str) -> dict:
        """Opérations ``effect.add`` timeline + écarts explicites.

        Représentable exactement au sens des formules ``jobs_render`` :
        ``saturation`` 0..200 → ``saturation_amount`` = v/100 (eq
        saturation) ; ``contrast`` -100..100 → paramètre timeline
        v/100 (eq contrast = 1 + paramètre). Tout autre paramètre
        Lumetri (température, exposition, roues…) n'a pas d'équivalent
        timeline : il ressort dans ``gaps``, à appliquer via Craft.
        """
        effect_id = validate_asset_id(effect_id, "effect_id")
        ops: list[dict] = []
        gaps: list[str] = []
        for name in sorted(self.values):
            value = self.values[name]
            if name == "saturation":
                params = validate_effect_params(
                    "saturation", {"saturation_amount": value / 100.0})
                ops.append({"op": "effect.add", "params": {
                    "effect_id": f"{effect_id}_saturation",
                    "clip_id": self.clip_id,
                    "effect_kind": "saturation", "intensity": 0.5,
                    **params}})
            elif name == "contrast":
                params = validate_effect_params(
                    "brightness_contrast",
                    {"brightness": 0.0, "contrast": value / 100.0})
                ops.append({"op": "effect.add", "params": {
                    "effect_id": f"{effect_id}_contrast",
                    "clip_id": self.clip_id,
                    "effect_kind": "brightness_contrast",
                    "intensity": 0.5, **params}})
            else:
                gaps.append(
                    f"{name}={value!r} : aucun équivalent timeline "
                    "exact (color_update = brightness/contrast/"
                    "saturation_amount/temperature/tint/gamma, "
                    "échelles différentes) — Lumetri Craft non "
                    "branché à un outil MCP/CLI à ce jour")
        return {"operations": ops, "gaps": gaps,
                "fully_representable_in_timeline": not gaps}


def legacy_color_intensity_factors(intensity: Any) -> dict:
    """Ce que fait réellement l'effet timeline ``color`` (jobs_render).

    ``eq=saturation=1+intensity:contrast=1+0.2*intensity`` : impossible
    de désaturer/éclaircir/refroidir par ce curseur — dit, pas caché.
    """
    value = _num(intensity, "intensity", 0.0, 1.0)
    return {"saturation_factor": 1.0 + value,
            "contrast_factor": 1.0 + 0.2 * value,
            "can_desaturate": False, "can_brighten": False,
            "can_cool": False}


# ---------------------------------------------------------------------- LUT
@dataclass(frozen=True)
class LutApplyRequest:
    """``yourcut.lut_apply`` : LUT du bundle sur asset du bundle.

    Artefact séparé hors timeline (lien clip↔LUT non conservé : écart
    connu du rapport agent-13, rappelé dans :func:`catalog`).
    """

    project_id: str
    asset_id: str
    lut_asset_id: str
    intensity: float = 1.0

    def __post_init__(self) -> None:
        for name in ("project_id", "asset_id", "lut_asset_id"):
            object.__setattr__(self, name,
                               validate_asset_id(getattr(self, name), name))
        if self.asset_id == self.lut_asset_id:
            raise _fail("same_asset",
                        "asset_id et lut_asset_id identiques : refus")
        object.__setattr__(self, "intensity",
                           _num(self.intensity, "intensity", 0.0, 1.0))

    def to_registry_args(self) -> dict:
        return {"tool": "yourcut.lut_apply", "args": {
            "project_id": self.project_id, "asset_id": self.asset_id,
            "lut_asset_id": self.lut_asset_id,
            "intensity": self.intensity}}


@dataclass(frozen=True)
class ColorMatchRequest:
    """``yourcut.color_match_apply`` : correspondance mesurée, bornée."""

    project_id: str
    asset_id: str
    reference_asset_id: str
    at_ms: int = 0
    reference_at_ms: int = 0
    strength: float = 1.0

    def __post_init__(self) -> None:
        for name in ("project_id", "asset_id", "reference_asset_id"):
            object.__setattr__(self, name,
                               validate_asset_id(getattr(self, name), name))
        if self.asset_id == self.reference_asset_id:
            raise _fail("same_asset",
                        "asset et référence identiques : correspondance "
                        "triviale refusée plutôt que faux succès")
        object.__setattr__(self, "at_ms",
                           _int(self.at_ms, "at_ms", 0, _MAX_AT_MS))
        object.__setattr__(
            self, "reference_at_ms",
            _int(self.reference_at_ms, "reference_at_ms", 0, _MAX_AT_MS))
        object.__setattr__(self, "strength",
                           _num(self.strength, "strength", 0.0, 1.0))

    def to_registry_args(self) -> dict:
        return {"tool": "yourcut.color_match_apply", "args": {
            "project_id": self.project_id, "asset_id": self.asset_id,
            "reference_asset_id": self.reference_asset_id,
            "at_ms": self.at_ms,
            "reference_at_ms": self.reference_at_ms,
            "strength": self.strength}}


# ------------------------------------------------------------------ reframe
REFRAME_MODES = ("timeline_fill", "timeline_blur_fill",
                 "blur_mirror", "blur_cover", "ai_outpaint")
_TIMELINE_MODES = ("timeline_fill", "timeline_blur_fill")


@dataclass(frozen=True)
class ReframeRequest:
    """Reframe unifié reliant timeline MCP et module autonome.

    - ``timeline_fill`` / ``timeline_blur_fill`` : effet timeline
      ``reframe_fill`` (focal 0..1, ``blur_sigma`` 1..100 seulement en
      blur, preset ``nlox_reframe_blur``) — fond cover, pas miroir ;
    - ``blur_mirror`` / ``blur_cover`` : module ``yourcut.reframe``
      (cible 9:16 paire, géométrie ``plan_reframe``, graphe miroir) ;
    - ``ai_outpaint`` : même géométrie, génération MI-GAN — préflight
      obligatoire avant approbation (:meth:`check_outpaint_available`).

    Un champ sans effet dans le mode (focal hors timeline, cible en
    timeline, sigma en fill…) est refusé, jamais ignoré.
    """

    mode: str
    blur_sigma: Optional[float] = None
    focal_x: Optional[float] = None
    focal_y: Optional[float] = None
    preset: Optional[str] = None
    target_w: Optional[int] = None
    target_h: Optional[int] = None

    def __post_init__(self) -> None:
        if self.mode not in REFRAME_MODES:
            raise _fail("unknown_mode",
                        f"mode reframe {self.mode!r} hors "
                        f"{list(REFRAME_MODES)}")
        timeline = self.mode in _TIMELINE_MODES
        if self.blur_sigma is not None:
            object.__setattr__(
                self, "blur_sigma",
                _num(self.blur_sigma, "blur_sigma", 1.0, 100.0))
            if self.mode == "timeline_fill":
                raise _fail("param_without_effect",
                            "blur_sigma sans effet en timeline_fill "
                            "(exige un mode blur) : refus")
        for name in ("focal_x", "focal_y"):
            value = getattr(self, name)
            if value is not None:
                if not timeline:
                    raise _fail(
                        "param_without_effect",
                        f"{name} : le reframe autonome centre "
                        "l'avant-plan, focal sans effet dans ce mode "
                        "— refus plutôt que paramètre ignoré")
                object.__setattr__(self, name,
                                   _num(value, name, 0.0, 1.0))
        if self.preset is not None:
            if self.preset != "nlox_reframe_blur" \
                    or self.mode != "timeline_blur_fill":
                raise _fail(
                    "unknown_preset",
                    "seul preset reframe : nlox_reframe_blur en "
                    "timeline_blur_fill")
        if (self.target_w is None) != (self.target_h is None):
            raise _fail("incomplete_target",
                        "target_w et target_h vont ensemble")
        if self.target_w is not None:
            if timeline:
                raise _fail(
                    "param_without_effect",
                    "cible sans effet en timeline (canvas du projet "
                    "décide) : refus")
            object.__setattr__(self, "target_w",
                               _int(self.target_w, "target_w", 16, 7680))
            object.__setattr__(self, "target_h",
                               _int(self.target_h, "target_h", 16, 7680))
            if self.target_w % 2 or self.target_h % 2 \
                    or abs(self.target_w * 16 - self.target_h * 9) > 16:
                raise _fail("invalid_target",
                            "cible reframe autonome : 9:16 paire "
                            "requise (plan_reframe)")

    # -- traduction timeline (API réelle core) --
    def to_timeline_effect(self, clip_id: str, effect_id: str) -> dict:
        if self.mode not in _TIMELINE_MODES:
            raise _fail(
                "not_timeline_mode",
                f"mode {self.mode} non posable en timeline (fond "
                "miroir/outpainting = artefact autonome, pas un effet "
                "reframe_fill) — utiliser to_reframe_plan()")
        params: dict[str, Any] = {
            "reframe_mode": "fill" if self.mode == "timeline_fill"
            else "blur_fill"}
        if self.preset:
            params["preset"] = self.preset
        for name in ("blur_sigma", "focal_x", "focal_y"):
            if getattr(self, name) is not None:
                params[name] = getattr(self, name)
        resolved = validate_effect_params("reframe_fill", params)
        return {"op": "effect.add", "params": {
            "effect_id": validate_asset_id(effect_id, "effect_id"),
            "clip_id": validate_asset_id(clip_id, "clip_id"),
            "effect_kind": "reframe_fill", "intensity": 0.5,
            **resolved}}

    def timeline_filter_graph(self, width: int, height: int,
                              label_in: str = "0:v",
                              label_out: str = "vout") -> list:
        """Graphe FFmpeg réel du rendu timeline (fond cover flou)."""
        if self.mode != "timeline_blur_fill":
            raise _fail("not_timeline_mode",
                        "graphe timeline réservé à timeline_blur_fill")
        width = _int(width, "width", 16, 7680)
        height = _int(height, "height", 16, 7680)
        params = validate_effect_params("reframe_fill", {
            "reframe_mode": "blur_fill",
            **({"preset": self.preset} if self.preset else {}),
            **{n: getattr(self, n)
               for n in ("blur_sigma", "focal_x", "focal_y")
               if getattr(self, n) is not None}})
        params.setdefault("blur_sigma", 24.0)
        return reframe_blur_graph(params, width, height,
                                  label_in, label_out)

    # -- traduction autonome (API réelle yourcut.reframe) --
    def to_reframe_plan(self, source_w: int, source_h: int):
        if self.mode in _TIMELINE_MODES:
            raise _fail(
                "not_autonomous_mode",
                f"mode {self.mode} = effet timeline, pas de plan "
                "autonome — utiliser to_timeline_effect()")
        bg_style = "cover" if self.mode == "blur_cover" else "mirror"
        return plan_reframe(
            source_w, source_h,
            target=(self.target_w or 1080, self.target_h or 1920),
            mode="ai_outpaint" if self.mode == "ai_outpaint" else "blur",
            blur_sigma=self.blur_sigma if self.blur_sigma is not None
            else 28.0,
            bg_style=bg_style)

    def autonomous_filter_complex(self, source_w: int, source_h: int,
                                  label_in: str = "0:v",
                                  label_out: str = "vout") -> str:
        """Graphe fond flou autonome (miroir par défaut, supérieur)."""
        if self.mode == "ai_outpaint":
            raise _fail(
                "ai_no_filter_graph",
                "ai_outpaint n'est pas un graphe FFmpeg : génération "
                "frame par frame après check_outpaint_available(), "
                "jamais un fond flou étiqueté IA")
        plan = self.to_reframe_plan(source_w, source_h)
        return blur_filter_complex(plan, label_in, label_out)

    def check_outpaint_available(self, status: Optional[Mapping] = None
                                 ) -> dict:
        """Préflight AVANT approbation ; statut public sans chemin."""
        if self.mode != "ai_outpaint":
            raise _fail("not_outpaint_mode",
                        "préflight réservé au mode ai_outpaint")
        raw = dict(status) if status is not None else outpaint_status()
        public = {
            "available": bool(raw.get("available")),
            "kind": raw.get("kind"),
            "model_present": bool(raw.get("model_present")),
            "runtime": dict(raw.get("runtime") or {}),
            "reasons": [str(r) for r in raw.get("reasons") or []],
            "fallback": "blur_mirror",
            "ai_rendered_if_executed": bool(raw.get("available")),
            "temporal_coherence_guaranteed": False,
        }
        if not public["available"]:
            raise _fail(
                "outpaint_unavailable",
                "outpainting IA indisponible avant approbation : "
                + ("; ".join(public["reasons"]) or "modèle/runtime "
                   "absent")
                + " (repli honnête : blur_mirror, jamais étiqueté IA)")
        return public


# ------------------------------------------------------------------ parsing
def parse_unified_request(payload: Any):
    """Point d'entrée fermé pour une IA : ``{"kind": ..., ...}``.

    Kinds : ``color_grade``, ``lut_apply``, ``color_match``,
    ``reframe``. Toute clé inconnue ou de chemin est refusée.
    """
    if not isinstance(payload, Mapping):
        raise _fail("invalid_request", "requête: objet requis")
    _check_no_free_path_keys(payload, "requête")
    kind = payload.get("kind")
    body = {k: v for k, v in payload.items() if k != "kind"}
    if kind == "color_grade":
        _closed_keys(body, frozenset(
            {"clip_id", "values", "preset", "section"}), kind)
        if "clip_id" not in body:
            raise _fail("missing_field", "color_grade: clip_id requis")
        return ColorGradeRequest(
            clip_id=body["clip_id"], values=body.get("values") or {},
            preset=body.get("preset"),
            section=body.get("section", "basic"))
    if kind == "lut_apply":
        _closed_keys(body, frozenset(
            {"project_id", "asset_id", "lut_asset_id", "intensity"}),
            kind)
        for required in ("project_id", "asset_id", "lut_asset_id"):
            if required not in body:
                raise _fail("missing_field",
                            f"lut_apply: {required} requis")
        return LutApplyRequest(
            body["project_id"], body["asset_id"], body["lut_asset_id"],
            body.get("intensity", 1.0))
    if kind == "color_match":
        _closed_keys(body, frozenset(
            {"project_id", "asset_id", "reference_asset_id", "at_ms",
             "reference_at_ms", "strength"}), kind)
        for required in ("project_id", "asset_id", "reference_asset_id"):
            if required not in body:
                raise _fail("missing_field",
                            f"color_match: {required} requis")
        return ColorMatchRequest(
            body["project_id"], body["asset_id"],
            body["reference_asset_id"], body.get("at_ms", 0),
            body.get("reference_at_ms", 0), body.get("strength", 1.0))
    if kind == "reframe":
        _closed_keys(body, frozenset(
            {"mode", "blur_sigma", "focal_x", "focal_y", "preset",
             "target_w", "target_h"}), kind)
        if "mode" not in body:
            raise _fail("missing_field", "reframe: mode requis")
        return ReframeRequest(
            mode=body["mode"], blur_sigma=body.get("blur_sigma"),
            focal_x=body.get("focal_x"), focal_y=body.get("focal_y"),
            preset=body.get("preset"), target_w=body.get("target_w"),
            target_h=body.get("target_h"))
    raise _fail("unknown_kind",
                f"kind {kind!r} hors catalogue fermé "
                "[color_grade, color_match, lut_apply, reframe]")


def catalog() -> dict:
    """Découvrabilité honnête des îlots reliés et de leurs écarts."""
    return {
        "kinds": ["color_grade", "lut_apply", "color_match", "reframe"],
        "color_grade": {
            "params": {name: list(bounds)
                       for name, bounds in sorted(LUMETRI_PARAMS.items())},
            "wheels": list(LUMETRI_WHEELS),
            "curves": list(LUMETRI_CURVES),
            "choices": {k: list(v) for k, v in LUMETRI_CHOICES.items()},
            "bools": list(LUMETRI_BOOLS),
            "colors": list(LUMETRI_COLORS),
            "excluded_text_params": ["input_lut", "look_lut"],
            "aces_wired": False,
            "node_graph_wired": False,
            "sections": list(LUMETRI_SECTIONS),
            "presets": sorted(COLOR_PRESETS),
            "craft_tool": None,
            "lumetri_wired": False,
            "lumetri_gap": "grade Lumetri typé complet (61/63, hors LUT texte) traduit "
                           "(ColorGradeRequest) mais exécuté par "
                           "aucun outil MCP/CLI : ne pas le promettre",
            "timeline_tool": "yourcut.color_update",
            "timeline_params": ["brightness", "contrast",
                                "saturation_amount", "temperature",
                                "tint", "gamma"],
            "timeline_subset": ["saturation", "contrast"],
        },
        "lut_apply": {
            "tool": "yourcut.lut_apply", "asset_id_only": True,
            "intensity": [0.0, 1.0],
            "gap": "artefact hors timeline, pas d'effet LUT attaché "
                   "au clip (lien clip↔LUT perdu au réimport)",
        },
        "color_match": {
            "tool": "yourcut.color_match_apply", "asset_id_only": True,
            "strength": [0.0, 1.0], "at_ms": [0, _MAX_AT_MS],
            "method": "statistique moyenne/écart-type, pas perceptuelle",
        },
        "reframe": {
            "modes": list(REFRAME_MODES),
            "bg_styles_autonomous": list(BG_STYLES),
            "timeline_preset": "nlox_reframe_blur",
            "gap": "fond miroir timeline posable via effect_add "
                   "reframe_fill bg_style=mirror ; reframe autonome "
                   "et outpainting = aucun outil MCP/CLI branché, "
                   "préflight modèle avant toute approbation future",
        },
        "ui_style": dict(ROYAL_GLASS_TOKENS),
    }
