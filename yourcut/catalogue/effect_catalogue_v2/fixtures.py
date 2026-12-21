"""Fixtures synthétiques v2 — 308 effets inventés, aucun registre réel.

Même forme/comptes que les fixtures v1 (miroir de forme seulement :
308 effets, 280 GPU, 1 partiel ``ec.sim.ccparticleworld``), avec deux
corrections : ``version: "1"`` (contrat v2) et **copie profonde** —
chaque appel rend des dicts/list(es) entièrement neufs, aucun modèle
partagé mutable (le défaut v1 : muter les ``options`` d'un appel
contaminait les appels suivants).

Distribution déterministe : 14 catégories + ``sim`` ; chaque effet
``amount`` + un second paramètre rotatif ; tous les 17e (18) un
``layer_ref`` P2, tous les 29e (10) un type inconnu P2, le 308e
partiel avec limites P3 → effets P1=279, P2=28, P3=1 ; 644 paramètres.
Catégories : slug ``simulation`` = 22 effets, affichage
``Simulation`` = 23 (22 + le partiel slug ``sim``), slug ``sim`` = 1.
"""
from __future__ import annotations

import copy

CATEGORIES = (
    "blur", "channel", "color", "distort", "generate", "keying",
    "matte", "noise", "perspective", "simulation", "stylize",
    "text", "time", "transition",
)

_SECOND_PARAM_TEMPLATES = (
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
    """Registre injectable de 308 effets synthétiques (copie profonde)."""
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
            copy.deepcopy(
                _SECOND_PARAM_TEMPLATES[(n - 1) % len(_SECOND_PARAM_TEMPLATES)]),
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
    return {"version": "1", "effects": effects}


def small_registry():
    """Petit registre manuel (copie profonde à chaque appel)."""
    return copy.deepcopy({"version": "1", "effects": [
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
        {"id": "ec.sim.undocumented_partial",
         "name": "Undocumented Partial",
         "category": "Simulation", "gpu": False, "status": "partial",
         "params": [
             {"id": "amount", "type": "number", "min": 0.0, "max": 100.0,
              "default": 10.0},
         ]},
        {"id": "ec.generate.solid", "name": "Solid", "category": "Generate",
         "gpu": False, "status": "complete", "params": []},
    ]})
