"""Agent 032 — logique pure (stdlib) de validation/planification d'effets visuels.

Aucune exécution, aucun shell : produit un plan typé (asset_id seulement)
à approuver avant mutation, rendu ensuite par EffectCraft.
Couvre duplication, écho, miroir, réflexion (à créer), profondeur,
caméra, mouvement, transition et chaînes personnalisées.
"""
from __future__ import annotations

TOOLS = {
    "yourcut.effect_duplicate", "yourcut.effect_visual_echo",
    "yourcut.effect_mirror", "yourcut.effect_reflection",
    "yourcut.effect_depth", "yourcut.effect_camera",
    "yourcut.effect_motion", "yourcut.effect_transition",
    "yourcut.effect_chain_apply",
}
# bornes numériques connues (param -> (min, max))
BOUNDS = {
    "columns": (1, 16), "rows": (1, 16), "count": (0, 30),
    "echo_time_s": (-5, 5), "decay": (0, 1), "opacity": (0, 1),
    "center_x": (0, 1), "center_y": (0, 1), "surface_y": (0, 1),
    "blur_px": (0, 50), "fade": (0, 1), "focus": (0, 1),
    "blur_radius": (0, 100), "intensity": (0, 1), "amount": (0, 1),
    "duration_s": (0.1, 5), "completion": (0, 1), "seed": (0, 999999),
}
ENUMS = {
    "axis": {"vertical", "horizontal", "both", "kaleidoscope"},
    "operator": {"composite_in_back", "composite_in_front", "minimum", "maximum"},
    "mode": {"tile", "repetile", "grid", "depth_of_field", "depth_matte",
             "camera_lens", "fog", "shake", "zoom_punch", "pan", "tracker",
             "shake_deblur", "motion_blur", "flo_motion", "speed_ramp"},
    "kind": {"wipe", "glass_wipe", "grid_wipe", "image_wipe", "jaws",
             "light_wipe", "scale_wipe"},
}


def validate_step(tool: str, asset_id: str, params: dict) -> dict:
    if tool not in TOOLS:
        raise ValueError(f"outil inconnu: {tool}")
    if not isinstance(asset_id, str) or not asset_id.strip():
        raise ValueError("asset_id requis (chaîne non vide)")
    if any(k in params for k in ("command", "shell", "command_run", "path")):
        raise ValueError("shell/chemin brut interdit: asset_id seulement")
    for k, v in params.items():
        if k in BOUNDS:
            lo, hi = BOUNDS[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                raise ValueError(f"{k} hors bornes [{lo},{hi}]: {v!r}")
        if k in ENUMS and v not in ENUMS[k]:
            raise ValueError(f"{k} valeur invalide: {v!r}")
    return {"tool": tool, "asset_id": asset_id, "params": dict(params),
            "approval": "required_before_mutation",
            "engine": "a_creer" if tool == "yourcut.effect_reflection" else "effectcraft"}


def echo_weights(count: int, decay: float, start: float = 1.0) -> list[float]:
    """Poids Starting Intensity × Decay^i (miroir de ec.time.echo)."""
    if not 0 <= count <= 30 or not 0 <= decay <= 1:
        raise ValueError("count/decay hors bornes")
    return [round(start * decay ** i, 6) for i in range(count + 1)]


def reflection_plan(asset_id: str, surface_y: float = 0.75, opacity: float = 0.4,
                    blur_px: float = 4, fade: float = 0.5) -> dict:
    """Plan pur de l'effet réflexion à créer : copie miroir vertical sous
    surface_y, opacité décroissante, flou — étapes typées, aucun rendu ici."""
    step = validate_step("yourcut.effect_reflection", asset_id,
                         {"surface_y": surface_y, "opacity": opacity,
                          "blur_px": blur_px, "fade": fade})
    step["steps"] = [
        {"op": "mirror_vertical", "around_y": surface_y},
        {"op": "crop_below", "y": surface_y},
        {"op": "opacity_gradient", "from": opacity, "to": round(opacity * (1 - fade), 6)},
        {"op": "blur", "radius_px": blur_px},
        {"op": "composite_over_source"},
    ]
    return step


def build_chain(asset_id: str, steps: list[dict], preset_name: str | None = None) -> dict:
    """Chaîne personnalisée : 1..16 étapes validées, ordre préservé."""
    if not 1 <= len(steps) <= 16:
        raise ValueError("chaîne: 1 à 16 étapes")
    if preset_name is not None and len(preset_name) > 64:
        raise ValueError("preset_name trop long")
    validated = [validate_step(s["tool"], asset_id, s.get("params", {})) for s in steps]
    return {"tool": "yourcut.effect_chain_apply", "asset_id": asset_id,
            "preset_name": preset_name, "steps": validated,
            "approval": "required_before_mutation"}
