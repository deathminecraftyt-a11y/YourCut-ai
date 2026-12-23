"""STATUT VAGUE 5 (2026-12-23) : branché — ``TYPED_OPS_CATALOG`` +
presets typés servis par ``effect_catalog`` (serveur, donc CLI aussi),
``typed_preset`` (6 presets validés, hors shake_gros) accepté par
``effect_add``/``effect_update`` et expansé en paramètres explicites
dans l'opération du plan approuvé. ``shake_gros`` reste paramètres
explicites seulement, non validé par Nlox.

EffectCraft typé — vague 2, agent 07 (module disjoint, nouveau).

Contexte (rapport agent-06, 2026-12-23 ; skill motion-design-premium) :
shake / punch_zoom / velocity_curve / reframe_fill fond flou sont les
4 effets « caméra vivante » déjà posables par une IA et prouvés pixel
(``test_effets_types_p0``), avec bornes et presets recette Nlox dans
``yourcut.core.operations`` (``EFFECT_PARAM_SPECS`` / ``EFFECT_PRESETS``)
et rendu FFmpeg déterministe dans ``yourcut.mcp.effect_render``.

Ce module ajoute, SANS toucher aux fichiers partagés (registry*,
scopes, server, manifeste, PROGRESS, core/*, jobs_render), la couche
typée qui manquait côté appelant :

1. Des paramètres **complets et explicites** (dataclasses gelées) :
   aucun défaut legacy deviné depuis ``intensity`` (shake 8+28×i,
   punch +45×i %…) — chaque champ rendu est nommé par l'appelant ou
   par un preset. ``velocity_curve`` en ``u`` exige ``speed_mid``
   (le core le devinerait), hors ``u`` il est refusé (paramètre ignoré
   = refus, jamais no-op silencieux).
2. **Refus hors bornes** : la validation délègue à
   ``validate_effect_params`` (source unique des bornes, aucun
   clamp, aucun doublon de constantes ici) et relève
   ``EffectTypedError`` avec le message du core. Booléens, chaînes,
   NaN/inf, seed flottant : refusés par le core, vérifiés par tests.
3. **Presets méthode Nlox** : shake petit / moyen (presets core
   existants ``nlox_shake_small`` / ``nlox_shake_medium``, recette
   validée : petit sur accents forts, moyen seulement drop/downbeats,
   aucun ailleurs — le choix reste à l'IA qui pose, jamais
   automatique) et shake **gros** (nouveau, extrapolation bornée
   ~1,8× le moyen pour les drops les plus forts ; PAS encore validé
   par Nlox, et pas enregistré dans ``EFFECT_PRESETS`` core : il est
   donc traduit en paramètres explicites sans clé ``preset``, sinon
   le core refuserait un preset inconnu). Punch drop/petit, velocity
   U et reframe fond flou reprennent les presets core tels quels.
4. **Traduction vers les effets existants vérifiés** :
   ``to_operation()`` produit l'opération ``effect.add`` du chemin
   plan approuvé (validée par ``Operation`` dès la construction) et
   ``to_filters()`` / ``to_graph()`` délèguent à ``effect_render``
   (shake overscan, punch pic, velocity setpts, reframe split fond
   flou) — aucun nouveau rendu, aucune fausse promesse EffectCraft
   Rust (les 308 effets restent hors MCP, cf. agent-06).

Branchement serveur/registry/scopes = coordinateur (zones partagées
interdites à cet agent) ; ``TYPED_OPS_CATALOG`` ci-dessous lui donne
le descriptif généré depuis les specs core, prêt à exposer.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal, Mapping

from yourcut.core.operations import (
    EFFECT_PARAM_SPECS, EFFECT_PRESETS, Operation,
    OperationValidationError, validate_effect_params,
)
from yourcut.mcp.effect_render import (
    punch_filters, reframe_blur_graph, shake_filters,
    velocity_audio_graph, velocity_setpts, velocity_source_duration,
)

__all__ = [
    "EffectTypedError", "ShakeParams", "PunchParams",
    "VelocityParams", "ReframeBlurParams",
    "shake_petit", "shake_moyen", "shake_gros",
    "punch_drop", "punch_petit", "velocity_u", "reframe_fond_flou",
    "PRESET_FACTORIES", "preset", "TYPED_OPS_CATALOG",
]


class EffectTypedError(ValueError):
    """Paramètres typés refusés (hors bornes, incomplets, ambigus)."""


def _validate(kind: str, params: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return validate_effect_params(kind, dict(params))
    except ValueError as exc:
        raise EffectTypedError(str(exc)) from exc


def _check_canvas(width: Any, height: Any) -> tuple[int, int]:
    for name, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < 2:
            raise EffectTypedError(
                f"{name}={value!r} : entier >= 2 requis")
    return width, height


class _TypedEffect:
    """Base commune : traduction opération + paramètres explicites."""

    kind: ClassVar[str]
    # Nom de preset core si les valeurs en viennent (traçabilité dans
    # l'état approuvé) ; None = paramètres explicites seuls.
    preset_name: ClassVar[str | None] = None
    label: ClassVar[str] = ""

    def _raw_params(self) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def to_params(self) -> dict[str, Any]:
        """Paramètres explicites validés par le core (bornes incluses)."""
        raw = self._raw_params()
        if self.preset_name:
            raw = {"preset": self.preset_name, **raw}
        return _validate(self.kind, raw)

    def to_operation(self, effect_id: str, clip_id: str,
                     intensity: float = 0.5) -> Operation:
        """Opération ``effect.add`` du chemin plan approuvé existant.

        ``intensity`` reste requise par l'opération core (bornée
        [0, 1], refusée hors bornes par ``Operation``) mais ne pilote
        plus rien ici : tous les champs fins sont explicites, donc
        ``resolve_effect_params`` n'a aucun défaut à deviner.
        """
        params = self.to_params()
        fine = {k: v for k, v in params.items()}
        try:
            return Operation("effect.add", {
                "effect_id": effect_id, "clip_id": clip_id,
                "effect_kind": self.kind, "intensity": intensity,
                **fine})
        except OperationValidationError as exc:
            raise EffectTypedError(str(exc)) from exc


@dataclass(frozen=True)
class ShakeParams(_TypedEffect):
    """Shake déterministe : amplitude px, fréquence Hz, decay exp, seed.

    Bornes core : amplitude 0,5–120, fréquence 1–30, decay 0–30
    (0 = shake constant, à réserver aux cas voulus), seed entier
    0–999999. Le rendu refuse en plus un overscan > 1,60× pour le
    canvas visé (bord révélé) : voir ``to_filters``.
    """

    amplitude_px: float
    frequency_hz: float
    decay: float
    seed: int = 0
    preset_name: str | None = field(default=None, compare=False)
    label: str = field(default="", compare=False)

    kind: ClassVar[str] = "shake"

    def __post_init__(self) -> None:
        resolved = self.to_params()
        for name in ("amplitude_px", "frequency_hz", "decay"):
            object.__setattr__(self, name, resolved[name])
        object.__setattr__(self, "seed", resolved["seed"])

    def _raw_params(self) -> dict[str, Any]:
        return {"amplitude_px": self.amplitude_px,
                "frequency_hz": self.frequency_hz,
                "decay": self.decay, "seed": self.seed}

    def to_filters(self, width: int, height: int) -> list[str]:
        width, height = _check_canvas(width, height)
        try:
            return shake_filters(self.to_params(), width, height)
        except ValueError as exc:
            raise EffectTypedError(str(exc)) from exc


@dataclass(frozen=True)
class PunchParams(_TypedEffect):
    """Punch zoom au cut : pic en % puis retour exp(-decay·t).

    Bornes core : peak_pct 0,5–150, decay 0,5–30. Décroissance
    monotone (pas d'overshoot/rebond type ressort du skill motion :
    limite connue agent-06, pas masquée ici).
    """

    peak_pct: float
    decay: float
    preset_name: str | None = field(default=None, compare=False)
    label: str = field(default="", compare=False)

    kind: ClassVar[str] = "punch_zoom"

    def __post_init__(self) -> None:
        resolved = self.to_params()
        object.__setattr__(self, "peak_pct", resolved["peak_pct"])
        object.__setattr__(self, "decay", resolved["decay"])

    def _raw_params(self) -> dict[str, Any]:
        return {"peak_pct": self.peak_pct, "decay": self.decay}

    def to_filters(self, width: int, height: int) -> list[str]:
        width, height = _check_canvas(width, height)
        return punch_filters(self.to_params(), width, height)


@dataclass(frozen=True)
class VelocityParams(_TypedEffect):
    """Courbe de vitesse : from → (mid si ``u``) → to, bornes 0,125–4.

    ``curve='u'`` (rapide, lent au centre, rapide : recette Short)
    exige ``speed_mid`` explicite ; toute autre courbe le refuse.
    Pas d'interpolation d'images au rendu (ralenti = frames
    répétées, limite agent-06).
    """

    speed_from: float
    speed_to: float
    curve: Literal["linear", "u", "ease_in", "ease_out",
                   "ease_in_out"] = "u"
    speed_mid: float | None = None
    preset_name: str | None = field(default=None, compare=False)
    label: str = field(default="", compare=False)

    kind: ClassVar[str] = "velocity_curve"

    def __post_init__(self) -> None:
        if self.curve == "u" and self.speed_mid is None:
            raise EffectTypedError(
                "velocity_curve curve='u' exige speed_mid explicite "
                "(aucun défaut deviné dans la couche typée)")
        resolved = self.to_params()
        object.__setattr__(self, "speed_from", resolved["speed_from"])
        object.__setattr__(self, "speed_to", resolved["speed_to"])
        if "speed_mid" in resolved:
            object.__setattr__(self, "speed_mid", resolved["speed_mid"])

    def _raw_params(self) -> dict[str, Any]:
        raw: dict[str, Any] = {"speed_from": self.speed_from,
                               "speed_to": self.speed_to,
                               "curve": self.curve}
        if self.speed_mid is not None:
            raw["speed_mid"] = self.speed_mid
        return raw

    def _check_duration(self, duration_s: Any) -> float:
        if isinstance(duration_s, bool) \
                or not isinstance(duration_s, (int, float)) \
                or not math.isfinite(duration_s) or duration_s <= 0:
            raise EffectTypedError(
                f"duration_s={duration_s!r} : nombre fini > 0 requis")
        return float(duration_s)

    def source_duration_s(self, duration_s: float) -> float:
        """Durée source consommée pour ``duration_s`` de sortie."""
        return velocity_source_duration(
            self.to_params(), self._check_duration(duration_s))

    def to_setpts_filter(self, duration_s: float) -> str:
        return velocity_setpts(
            self.to_params(), self._check_duration(duration_s))

    def to_audio_graph(self, duration_s: float, label_in: str,
                       label_out: str,
                       tail: list[str] | None = None) -> list[str]:
        return velocity_audio_graph(
            self.to_params(), self._check_duration(duration_s),
            label_in, label_out, list(tail or []))


@dataclass(frozen=True)
class ReframeBlurParams(_TypedEffect):
    """Reframe fond flou plein cadre (jamais letterbox, sujet fit).

    Mode figé ``blur_fill`` : cette classe ne pose pas le ``fill``
    crop-zoom (autre intention, autre outil). Bornes core :
    blur_sigma 1–100, focal_x/y 0–1 (point focal du fond ; le sujet
    reste centré, pas de suivi animé — limite agent-06).
    """

    blur_sigma: float = 24.0
    focal_x: float = 0.5
    focal_y: float = 0.5
    preset_name: str | None = field(default=None, compare=False)
    label: str = field(default="", compare=False)

    kind: ClassVar[str] = "reframe_fill"

    def __post_init__(self) -> None:
        resolved = self.to_params()
        for name in ("blur_sigma", "focal_x", "focal_y"):
            object.__setattr__(self, name, resolved[name])

    def _raw_params(self) -> dict[str, Any]:
        return {"reframe_mode": "blur_fill",
                "blur_sigma": self.blur_sigma,
                "focal_x": self.focal_x, "focal_y": self.focal_y}

    def to_graph(self, width: int, height: int, label_in: str,
                 label_out: str) -> list[str]:
        width, height = _check_canvas(width, height)
        return reframe_blur_graph(
            self.to_params(), width, height, label_in, label_out)


# ------------------------------------------------------------------
# Presets méthode Nlox. Petit/moyen/punch/velocity/reframe reprennent
# EFFECT_PRESETS core (valeurs lues, jamais recopiées : si le core
# ajuste la recette, ces factories suivent). Gros est nouveau.
# ------------------------------------------------------------------

def _from_core_preset(name: str, cls: type, **overrides: Any):
    kind, params = EFFECT_PRESETS[name]
    if kind != cls.kind:  # pragma: no cover - garde interne
        raise EffectTypedError(f"preset {name} pour {kind}, pas {cls.kind}")
    merged = {**dict(params), **overrides}
    if cls is ReframeBlurParams:
        merged.pop("reframe_mode", None)  # figé blur_fill par la classe
    return cls(**merged, preset_name=name, label=name)


def shake_petit(**overrides: Any) -> ShakeParams:
    """Accents forts (preset core ``nlox_shake_small``, 5 px)."""
    return _from_core_preset("nlox_shake_small", ShakeParams, **overrides)


def shake_moyen(**overrides: Any) -> ShakeParams:
    """Drop/downbeats seulement (``nlox_shake_medium``, 10 px)."""
    return _from_core_preset("nlox_shake_medium", ShakeParams, **overrides)


def shake_gros(**overrides: Any) -> ShakeParams:
    """Drops les plus forts — NOUVEAU, non validé par Nlox à ce jour.

    18 px (≈1,8× le moyen), 15 Hz, decay 7 (reste ~10 % après
    ~10 frames à 30 fps : visible mais retombé avant l'accent
    suivant, esprit méthode Nlox « shake dimensionné à la musique »).
    Overscan 1080×1920 : ~1,05×, loin du refus 1,60×. Pas de clé
    ``preset`` envoyée au core (inconnu là-bas = refus) : paramètres
    explicites seuls, ``label`` garde la trace côté appelant.
    """
    values: dict[str, Any] = {"amplitude_px": 18.0,
                              "frequency_hz": 15.0,
                              "decay": 7.0, "seed": 0}
    values.update(overrides)
    return ShakeParams(**values, label="nlox_shake_large (local)")


def punch_drop(**overrides: Any) -> PunchParams:
    """Punch au drop (preset core ``nlox_punch_drop``, +6,5 %)."""
    return _from_core_preset("nlox_punch_drop", PunchParams, **overrides)


def punch_petit(**overrides: Any) -> PunchParams:
    """Punch discret (preset core ``nlox_punch_small``, +4 %)."""
    return _from_core_preset("nlox_punch_small", PunchParams, **overrides)


def velocity_u(**overrides: Any) -> VelocityParams:
    """Graph U recette (``nlox_velocity_u`` : 1,6 → 0,45 → 1,6)."""
    return _from_core_preset("nlox_velocity_u", VelocityParams,
                             **overrides)


def reframe_fond_flou(**overrides: Any) -> ReframeBlurParams:
    """Fond flou plein cadre (``nlox_reframe_blur``, sigma 24)."""
    return _from_core_preset("nlox_reframe_blur", ReframeBlurParams,
                             **overrides)


PRESET_FACTORIES = {
    "shake_petit": shake_petit,
    "shake_moyen": shake_moyen,
    "shake_gros": shake_gros,
    "punch_drop": punch_drop,
    "punch_petit": punch_petit,
    "velocity_u": velocity_u,
    "reframe_fond_flou": reframe_fond_flou,
}


def preset(name: str, **overrides: Any) -> _TypedEffect:
    """Preset par nom ; inconnu ou override hors champ = refus clair."""
    factory = PRESET_FACTORIES.get(name)
    if factory is None:
        raise EffectTypedError(
            f"preset typé inconnu: {name!r}, "
            f"autorisés: {sorted(PRESET_FACTORIES)}")
    try:
        return factory(**overrides)
    except TypeError as exc:
        raise EffectTypedError(
            f"preset {name}: paramètre non valide ({exc})") from exc


def _catalog_entry(cls: type) -> dict[str, Any]:
    spec = EFFECT_PARAM_SPECS[cls.kind]
    fields: dict[str, Any] = {}
    for name, bound in spec.items():
        if isinstance(bound, frozenset):
            fields[name] = {"enum": sorted(bound)}
        else:
            fields[name] = {"min": bound[0], "max": bound[1]}
    return {"effect_kind": cls.kind, "fields": fields}


# Descriptif prêt à exposer par le coordinateur (registry/server =
# zones partagées, non touchées ici). Bornes générées depuis les
# specs core : impossible de dériver du validateur réel.
TYPED_OPS_CATALOG: dict[str, Any] = {
    "shake": _catalog_entry(ShakeParams),
    "punch_zoom": _catalog_entry(PunchParams),
    "velocity_curve": _catalog_entry(VelocityParams),
    "reframe_fill_blur": _catalog_entry(ReframeBlurParams),
    "presets": sorted(PRESET_FACTORIES),
    "note": ("reframe_fill_blur = reframe_fill reframe_mode=blur_fill "
             "figé ; shake_gros = paramètres explicites (pas de preset "
             "core), non validé par Nlox à ce jour"),
}
