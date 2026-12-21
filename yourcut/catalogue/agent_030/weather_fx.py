"""Presets d'effets météo/éléments (agent 030, ids 256-264).

Logique pure stdlib : valide des paramètres typés et produit une pile
d'effets EffectCraft (ids ec.* réels du registre craft/effectcraft/docs/effects.md)
à appliquer par le moteur. Aucun rendu ici, aucun shell, asset_id seulement.
Fumée/feu/étincelles n'ont pas d'effet dédié dans le registre : ce sont des
recettes composées (émetteur de particules + bruit fractal/turbulent).
"""
from __future__ import annotations

# kind -> (effect_id principal, effets de support, recette_composee)
_RECIPES = {
    "smoke": ("ec.sim.ccparticlesystems2", ["ec.noise.turbulent"], True),
    "fire": ("ec.sim.ccparticlesystems2", ["ec.noise.fractal", "ec.distort.turbulentdisplace"], True),
    "sparks": ("ec.sim.ccparticlesystems2", ["ec.generate.vegas"], True),
    "rain": ("ec.sim.ccrainfall", [], False),
    "snow": ("ec.sim.ccsnowfall", [], False),
    "fog": ("ec.3d.fog3d", ["ec.noise.fractal"], False),
    "lightning": ("ec.generate.advancedlightning", [], False),
    "ripples": ("ec.sim.ccdrizzle", ["ec.distort.ripple"], False),
    "liquid": ("ec.sim.ccmrmercury", ["ec.distort.ccblobbylize", "ec.distort.turbulentdisplace"], False),
}
BLEND_MODES = ("normal", "screen", "add", "overlay", "multiply")


def build_preset(kind, *, asset_id, start_frame=0, duration_frames=48,
                 intensity=0.5, seed=1, blend_mode="screen"):
    """Retourne un preset typé prêt pour le moteur ; ValueError si invalide."""
    if kind not in _RECIPES:
        raise ValueError(f"kind inconnu: {kind!r} (attendu: {sorted(_RECIPES)})")
    if not isinstance(asset_id, str) or not asset_id.strip():
        raise ValueError("asset_id requis (chaîne non vide, jamais un chemin)")
    if "/" in asset_id or "\\" in asset_id or ".." in asset_id:
        raise ValueError("asset_id ne doit pas être un chemin")
    for name, val in (("start_frame", start_frame), ("duration_frames", duration_frames), ("seed", seed)):
        if not isinstance(val, int) or isinstance(val, bool):
            raise ValueError(f"{name} doit être un entier")
    if start_frame < 0 or duration_frames <= 0 or seed < 0:
        raise ValueError("start_frame>=0, duration_frames>0, seed>=0 requis")
    if not isinstance(intensity, (int, float)) or isinstance(intensity, bool) or not 0.0 <= intensity <= 1.0:
        raise ValueError("intensity doit être un nombre dans [0,1]")
    if blend_mode not in BLEND_MODES:
        raise ValueError(f"blend_mode inconnu: {blend_mode!r}")
    main, support, composed = _RECIPES[kind]
    stack = [{"effect_id": main, "role": "principal",
              "params": {"intensity": round(float(intensity), 4), "seed": seed}}]
    stack += [{"effect_id": e, "role": "support",
               "params": {"intensity": round(float(intensity) * 0.6, 4), "seed": seed}}
              for e in support]
    return {
        "kind": kind, "asset_id": asset_id, "start_frame": start_frame,
        "duration_frames": duration_frames, "blend_mode": blend_mode,
        "engine": "effectcraft", "composed_recipe": composed,
        "effect_stack": stack, "requires_approval": True,
    }
