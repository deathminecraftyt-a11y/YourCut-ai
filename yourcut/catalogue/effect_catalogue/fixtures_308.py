"""Fixtures synthétiques — 308 effets inventés, aucun registre réel.

Miroir de forme seulement (integration-d §1 : 308 effets, 280 GPU,
1 partiel) pour éprouver parse/classification/pagination à l'échelle,
sans toucher ni recopier EffectCraft : noms « Synthetic Effect NNN »,
ids ``ec.<catégorie>.synth_NNN``, plus le partiel déclaré
``ec.sim.ccparticleworld`` (seul id repris du plan, avec des limites
synthétiques). Distribution déterministe, comptable à la main :

- 308 effets, 280 ``gpu=True`` (les 280 premiers), 14 catégories
  synthétiques + ``sim`` pour le partiel ;
- chaque effet : ``amount`` (number 0..100) + un second paramètre
  rotatif integer/boolean/enum/color/point ;
- tous les 17e effets (18) : + ``source_layer`` (layer_ref) → P2 ;
- tous les 29e effets (10, sans recouvrement avec les 17e) :
  + ``mystery`` (type inconnu) → P2 ;
- le 308e est partiel avec limites → P3, ses paramètres simples en P3 ;
- donc effets P1=279, P2=28, P3=1 ; paramètres 308*2+18+10=644.
"""
from __future__ import annotations

CATEGORIES = (
    "blur", "channel", "color", "distort", "generate", "keying",
    "matte", "noise", "perspective", "simulation", "stylize",
    "text", "time", "transition",
)

_SECOND_PARAMS = (
    {"id": "iterations", "type": "integer", "min": 1, "max": 10,
     "default": 3},
    {"id": "enabled_flag", "type": "boolean", "default": True},
    {"id": "mode", "type": "enum", "options": ["fast", "quality"],
     "default": "fast"},
    {"id": "tint", "type": "color", "default": [1.0, 0.5, 0.0]},
    {"id": "center", "type": "point", "min": 0.0, "max": 1.0,
     "default": [0.5, 0.5]},
)


def synthetic_registry():
    """Registre injectable de 308 effets synthétiques (dicts neufs)."""
    effects = []
    for n in range(1, 309):
        if n == 308:
            effects.append({
                "id": "ec.sim.ccparticleworld",
                "name": "Synthetic Partial Particles",
                "category": "Simulation",
                "gpu": False,
                "status": "partial",
                "limits": [
                    "rotation X/Y approchée (limite synthétique)",
                    "plafond Texture Time (limite synthétique)",
                ],
                "params": [
                    {"id": "amount", "type": "number", "min": 0.0,
                     "max": 100.0, "default": 10.0},
                    {"id": "mode", "type": "enum",
                     "options": ["fast", "quality"], "default": "fast"},
                ],
            })
            continue
        category = CATEGORIES[(n - 1) % len(CATEGORIES)]
        params = [
            {"id": "amount", "type": "number", "min": 0.0, "max": 100.0,
             "default": 10.0, "unit": "percent"},
            dict(_SECOND_PARAMS[(n - 1) % len(_SECOND_PARAMS)]),
        ]
        if n % 17 == 0:
            params.append({"id": "source_layer", "type": "layer_ref"})
        if n % 29 == 0:
            params.append({"id": "mystery", "type": "hologram"})
        effects.append({
            "id": f"ec.{category}.synth_{n:03d}",
            "name": f"Synthetic Effect {n:03d}",
            "category": category.title(),
            "gpu": n <= 280,
            "status": "complete",
            "params": params,
        })
    return {"version": "synthetic-308-v1", "effects": effects}


def small_registry():
    """Petit registre manuel : un P1 par type simple, un P2 par motif
    principal, un P3 avec limites, un partiel sans limites."""
    return {"version": "small-v1", "effects": [
        {"id": "ec.blur.soft", "name": "Soft Blur", "category": "Blur",
         "gpu": True, "status": "complete", "params": [
             {"id": "radius", "type": "number", "min": 0.0, "max": 50.0,
              "default": 5.0, "unit": "px"},
             {"id": "passes", "type": "integer", "min": 1, "max": 8,
              "default": 2},
             {"id": "repeat_edge", "type": "boolean", "default": False},
             {"id": "quality", "type": "enum",
              "options": ["draft", "final"], "default": "draft"},
             {"id": "tint", "type": "color", "default": [1.0, 1.0, 1.0]},
             {"id": "center", "type": "point", "min": 0.0, "max": 1.0,
              "default": [0.5, 0.5]},
         ]},
        {"id": "ec.keying.advanced", "name": "Advanced Key",
         "category": "Keying", "gpu": True, "status": "complete",
         "params": [
             {"id": "gain", "type": "number", "min": 0.0, "max": 2.0,
              "default": 1.0},
             {"id": "matte_layer", "type": "layer_ref"},
             {"id": "lut_file", "type": "file"},
             {"id": "script", "type": "expression"},
         ]},
        {"id": "ec.color.unbounded", "name": "Unbounded Grade",
         "category": "Color", "gpu": False, "status": "complete",
         "params": [
             {"id": "exposure", "type": "number", "default": 0.0},
             {"id": "curve", "type": "curve"},
         ]},
        {"id": "ec.sim.ccparticleworld", "name": "Partial Particles",
         "category": "Simulation", "gpu": False, "status": "partial",
         "limits": ["rotation X/Y approchée", "plafond Texture Time"],
         "params": [
             {"id": "amount", "type": "number", "min": 0.0, "max": 100.0,
              "default": 10.0},
         ]},
        {"id": "ec.sim.undocumented_partial", "name": "Undocumented Partial",
         "category": "Simulation", "gpu": False, "status": "partial",
         "params": [
             {"id": "amount", "type": "number", "min": 0.0, "max": 100.0,
              "default": 10.0},
         ]},
        {"id": "ec.generate.solid", "name": "Solid", "category": "Generate",
         "gpu": False, "status": "complete", "params": []},
    ]}
