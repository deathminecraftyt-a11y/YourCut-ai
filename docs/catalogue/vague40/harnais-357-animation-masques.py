#!/usr/bin/env python3
"""Harnais candidate 357 (vague 40) — Animation de masques.

Preuve exécutable du branchement isolé : masque circulaire animé
via ``yourcut.keyframe_set`` property="mask" (valeur objet bornée
posée par l'appelant), rendu FFmpeg réel, centroïde mesuré aux
instants intermédiaires (centre déplacé = discriminant contre le
300 à centre fixe), feather/opacity interpolés, no-op, négatifs
refusés avant approbation, parité CLI (schéma annoncé), temps de
rendu 540x960 mesuré (carte de gain réduite, pas de geq plein
format). Sortie JSON sur stdout ; ``VAGUE40-357 OK`` sur stderr
si tous les contrôles passent.

Aucun comptage matrice : la ligne 357 reste codee_non_prouvee
tant que déploiement prouvé + retest Claude indépendant manquent.
Path arbitraire EffectCraft : non branché, refusé à la pose.

Usage : python3 docs/catalogue/vague40/harnais-357-animation-masques.py
"""

import json
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

RACINE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RACINE))

from yourcut.core.operations import Operation, OperationsError  # noqa: E402
from yourcut.mcp.keyframe_render import (  # noqa: E402
    keyframe_filters, parse_effect_keyframes)

TICKS = 254_016_000_000
MASK_A = {"cx": 0.25, "cy": 0.5, "radius": 0.3,
          "feather": 0.05, "opacity": 1.0}
MASK_B = {"cx": 0.75, "cy": 0.5, "radius": 0.3,
          "feather": 0.2, "opacity": 0.6}


def bundle_params():
    def frame(ticks, value):
        return {"ticks": ticks, "mask_mode": "add",
                "interpolation": "ease_in_out",
                "mask_milli": {
                    "cx": round(value["cx"] * 1000),
                    "cy": round(value["cy"] * 1000),
                    "radius": round(value["radius"] * 1000),
                    "feather": round(value["feather"] * 1000),
                    "opacity": round(value["opacity"] * 1000),
                    "expansion": 0}}
    return {"mask": {"keyframes": [frame(0, MASK_A),
                                   frame(TICKS, MASK_B)]}}


def render_gray(keyframes, width, height, fps, frames):
    chain = keyframe_filters(keyframes, width, height, 1.0,
                             Fraction(fps), "kf0")
    graph = (f"[0:v]{','.join(chain)},format=gray[out]"
             if chain else "[0:v]format=gray[out]")
    start = time.monotonic()
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
         f"color=white:s={width}x{height}:r={fps}",
         "-frames:v", str(frames), "-filter_complex", graph,
         "-map", "[out]", "-f", "rawvideo", "-"],
        capture_output=True, check=True).stdout
    elapsed = time.monotonic() - start
    size = width * height
    assert len(out) == size * frames, len(out)
    return [out[i * size:(i + 1) * size]
            for i in range(frames)], elapsed


def centroid_x(frame, width):
    total = sum(frame)
    return sum((i % width) * v for i, v in enumerate(frame)) / total


def main() -> int:
    controles = {}
    parsed = parse_effect_keyframes(bundle_params(), "fx_1", TICKS)
    frames, elapsed_small = render_gray(parsed, 160, 90, 20, 21)
    mesures = {}
    for at_ms, cx in [(0, 0.25), (250, 0.328125), (500, 0.5),
                      (750, 0.671875), (1000, 0.75)]:
        got = centroid_x(frames[at_ms // 50], 160)
        mesures[str(at_ms)] = {
            "centroide_x": round(got, 2),
            "attendu_x": round(cx * 159, 2)}
    controles["centroide_suit_centre_pose"] = all(
        abs(m["centroide_x"] - m["attendu_x"]) <= 2.0
        for m in mesures.values())
    controles["easing_non_lineaire"] = (
        mesures["250"]["centroide_x"] < 59.6 - 5)
    px = lambda f, x, y: f[y * 160 + x]  # noqa: E731
    controles["ancien_centre_eteint_nouveau_allume"] = (
        px(frames[0], 40, 45) > 250 and px(frames[0], 119, 45) < 5
        and px(frames[20], 40, 45) < 5
        and abs(px(frames[20], 119, 45) - 153) <= 3)
    controles["opacity_feather_intermediaires"] = (
        abs(px(frames[10], 80, 45) - 204) <= 3
        and abs(px(frames[10], 107, 45) - 102) <= 12)
    noop, _ = render_gray({}, 160, 90, 20, 3)
    controles["noop_sans_keyframe"] = all(min(f) == 255 for f in noop)

    negatifs = 0
    for value in (1.0, {**MASK_A, "path": [[0, 0]]},
                  {**MASK_A, "cx": 1.1}, {**MASK_A, "radius": 0},
                  {**MASK_A, "mode": "invert"},
                  {**MASK_A, "cx": 0.1234}):
        try:
            Operation("keyframe.set", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "mask", "at_ms": 0, "value": value})
        except OperationsError:
            negatifs += 1
    controles["negatifs_refuses_avant_approbation"] = negatifs == 6

    proc = subprocess.run(
        [sys.executable, "-m", "yourcut.cli", "--json", "tools",
         "show", "yourcut.keyframe_set"],
        capture_output=True, text=True, encoding="utf-8",
        cwd=RACINE, timeout=60)
    spec = json.loads(proc.stdout) if proc.returncode == 0 else {}
    props = spec.get("inputSchema", {}).get("properties", {})
    controles["cli_schema_mask_annonce"] = (
        "mask" in props.get("property", {}).get("enum", [])
        and "anyOf" in props.get("value", {}))

    _frames, elapsed_vertical = render_gray(parsed, 540, 960, 30, 30)
    resultat = {
        "candidate": 357,
        "perimetre": "masque circulaire animé via keyframe_set "
                     "property=mask ; path arbitraire non branché",
        "mesures_centroide_160x90": mesures,
        "temps_rendu_s": {
            "160x90_21_images": round(elapsed_small, 2),
            "540x960_30_images": round(elapsed_vertical, 2)},
        "negatifs_refuses": negatifs,
        "controles": controles,
        "comptage_matrice": "aucun (codee_non_prouvee, déploiement "
                            "et retest Claude en attente)",
    }
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    ok = all(controles.values())
    print("VAGUE40-357 " + ("OK" if ok else "ECHEC"), file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
