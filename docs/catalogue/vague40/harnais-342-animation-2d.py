#!/usr/bin/env python3
"""Vague 40, candidate 342 — animation 2D, trajectoire non monotone.

Branchement honnête, delta dispatch nul : aucun nouvel outil
(``yourcut.animation.2d`` / alias ``animation_2d`` du catalogue
agent 039 restent un planificateur non branché ; l'intégrateur
repointera la ligne vers ``yourcut.keyframe_set``, comme 337/338).
Un objet 2D en calque — barre rectangulaire blanche 128x24 sur fond
noir, asset image rasterisé importé comme clip, **pas** un shape
layer natif ni un path (cela reste la candidate 339) — est animé
par 11 keyframes posées par l'outil déjà branché
``yourcut.keyframe_set`` (plan approuvé, hash exact, CLI locale =
même serveur que le MCP), rendues par ``yourcut.render_create``
via ``keyframe_render`` (scale/pad/crop, rotate, sendcmd/
colorchannelmixer, aucun ``geq``, aucun disque procédural).

Preuve discriminante (agent-06 cycle 11, lot 6) : trajectoire y
**non monotone** choisie par le harnais (y +0,15 -> -0,18 -> +0,15,
l'objet monte puis redescend, 3 keyframes ease_in_out — jamais
linéaire, skill motion-design), x -0,10 -> +0,10, rotation
0 -> 60 deg, opacity 1 -> 0,45, scale 0,8 -> 1,2, mesurés au pixel
à 5 instants (centroïde, angle d'axe principal, aire, luminance).
Ordre du moteur : scale -> translation -> rotation autour du
centre du canvas, l'attendu centroïde compose donc translation et
rotation. Contrôle no-op (même objet sans keyframes : statique
mesuré), aucun plan figé >= 0,5 s pendant la phase animée (diff
frame-à-frame), négatifs hors bornes refusés dès ``plan_preview``
(avant approbation).

Promotion/comptage matrice : bloqués (D1 + déploiement prouvé +
retest Claude) — ce harnais produit la preuve locale, il ne
promeut rien et ne compte rien.

Usage :
  python3 docs/catalogue/vague40/harnais-342-animation-2d.py \
      --out docs/catalogue/vague40/preuves-342.json \
      --storyboard /tmp/storyboard-342.png
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import subprocess
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "harnais83", REPO / "docs/catalogue/vague2/agent-06-harnais-preuves-83.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
Harnais = mod.Harnais

W = H = 320
FPS = 10
INSTANTS = [(0, 0.0), (5, 0.5), (10, 1.0), (15, 1.5), (19, 1.9)]


def smooth(u: float) -> float:
    return u * u * (3.0 - 2.0 * u)


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def mesure(frame: bytes) -> dict:
    xs = ys = count = 0
    reds = []
    pts = []
    for i in range(0, len(frame), 3):
        if frame[i] > 50:
            px = i // 3
            x, y = px % W, px // W
            xs += x
            ys += y
            reds.append(frame[i])
            pts.append((x, y))
            count += 1
    assert count, "objet 2D introuvable"
    cx, cy = xs / count, ys / count
    sxx = sum((x - cx) ** 2 for x, _y in pts) / count
    syy = sum((y - cy) ** 2 for _x, y in pts) / count
    sxy = sum((x - cx) * (y - cy) for x, y in pts) / count
    angle = math.degrees(0.5 * math.atan2(2 * sxy, sxx - syy))
    if angle < 0:
        angle += 180.0
    reds.sort()
    return {"cx": round(cx, 1), "cy": round(cy, 1),
            "angle_deg": round(angle, 1), "aire": count,
            "luminance_p75": reds[3 * count // 4]}


def attendu(t: float) -> dict:
    p = smooth(t / 2.0)
    if t < 1.0:
        y = 0.15 - 0.33 * smooth(t)
    else:
        y = -0.18 + 0.33 * smooth(t - 1.0)
    x = -0.10 + 0.20 * p
    rotation = 60.0 * p
    opacity = 1.0 - 0.55 * p
    scale = 0.8 + 0.4 * p
    dx, dy = x * W, y * H
    th = math.radians(rotation)
    return {"t": t, "y_keyframe": round(y, 4),
            "cx": round(159.5 + dx * math.cos(th) - dy * math.sin(th), 1),
            "cy": round(159.5 + dx * math.sin(th) + dy * math.cos(th), 1),
            "angle_deg": round(rotation, 1),
            "aire": round(128 * 24 * scale ** 2),
            "luminance_p75": round(255 * opacity)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--storyboard", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague40-342-"))
    h = Harnais(root)

    def approve_robuste(ident):
        show = h.cli("approve", "show", "--", ident)
        m = re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})", show.stdout)
        if show.returncode != 0 or not m:
            return False, (show.stdout + show.stderr)[:400]
        done = h.cli("approve", "approve", "--hash", m.group(1), "--", ident)
        return done.returncode == 0, (done.stdout + done.stderr)[:400]

    h.approve = approve_robuste

    def creer_projet(nom):
        args = {"name": nom, "width": W, "height": H, "fps_num": FPS,
                "fps_den": 1, "language": "fr", "expected_revision": 0,
                "idempotency_key": f"vague40-342-{nom}"}
        code, payload = h.call("project_create", args)
        err = payload.get("error") or {}
        if code == 1 and err.get("code") == "approval_required":
            ok, detail = h.approve(err["approval_request_id"])
            assert ok, detail
            code, payload = h.call(
                "project_create",
                {**args, "approval_request_id": err["approval_request_id"]})
        assert code == 0, payload
        return payload["project_id"]

    compteur = [0]

    def plan(tool, args, ops):
        compteur[0] += 1
        revision = h.rev()
        code_p, preview = h.call("plan_preview", {
            "project_id": h.project_id, "expected_revision": revision,
            "operations": ops, "summary_fr": f"vague40 342 {tool}"})
        if code_p != 0 or not preview.get("plan_id"):
            return 1, preview
        ok, detail = h.approve(preview["plan_id"])
        if not ok:
            return 1, {"error": {"code": "approbation_echouee",
                                 "message": detail}}
        full = {**args, "project_id": h.project_id,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": revision,
                "idempotency_key": f"vague40-342-{tool}-{compteur[0]}"}
        return h.call(tool, full)

    # Objet 2D statique : barre blanche 128x24 centrée sur fond noir.
    clip = root / "objet-2d.mp4"
    ff("-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}:d=2",
       "-f", "lavfi", "-i", f"color=c=white:s=128x24:r={FPS}:d=2",
       "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
       "-filter_complex", "[0][1]overlay=x=96:y=148[v]",
       "-map", "[v]", "-map", "2:a", "-c:v", "libx264",
       "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip))

    h.project_id = creer_projet("Vague40 342 animation 2D")
    video_id = h.import_asset(clip)
    ops = [{"op": "clip.add", "params": {
                "clip_id": f"clip_{i}", "track_id": "V1",
                "asset_id": video_id, "start_ms": (i - 1) * 2000,
                "duration_ms": 2000}} for i in (1, 2)]
    code, payload = plan("timeline_apply_operations",
                         {"operations": ops}, ops)
    assert code == 0, payload
    ops = [{"op": "effect.add", "params": {
        "effect_id": "fx_342", "clip_id": "clip_2",
        "effect_kind": "zoom", "intensity": 0.0}}]
    code, payload = plan("timeline_apply_operations",
                         {"operations": ops}, ops)
    assert code == 0, payload

    # Négatifs : refusés dès plan_preview, avant toute approbation.
    negatifs = [
        {"property": "y", "at_ms": 0, "value": 2.5},
        {"property": "rotation", "at_ms": 0, "value": 400},
        {"property": "opacity", "at_ms": 0, "value": -0.1},
        {"property": "y", "at_ms": 3000, "value": 0.0},
        {"property": "y", "at_ms": 0, "value": 0.1,
         "interpolation": "spring"},
        {"property": "intensity", "at_ms": 0, "value": 0.5},
    ]
    refuses = 0
    for neg in negatifs:
        params = {"effect_id": "fx_342", "clip_id": "clip_2",
                  "interpolation": "ease_in_out", **neg}
        code_p, preview = h.call("plan_preview", {
            "project_id": h.project_id, "expected_revision": h.rev(),
            "operations": [{"op": "keyframe.set", "params": params}],
            "summary_fr": "vague40 342 negatif"})
        if code_p != 0 or not preview.get("plan_id"):
            refuses += 1
        print("negatif", neg, "code", code_p, flush=True)

    # Pose des 11 keyframes par l'outil IA yourcut.keyframe_set.
    poses = [("y", 0, 0.15), ("y", 1000, -0.18), ("y", 2000, 0.15),
             ("x", 0, -0.10), ("x", 2000, 0.10),
             ("rotation", 0, 0), ("rotation", 2000, 60),
             ("opacity", 0, 1.0), ("opacity", 2000, 0.45),
             ("scale", 0, 0.8), ("scale", 2000, 1.2)]
    for prop, at_ms, value in poses:
        args = {"effect_id": "fx_342", "clip_id": "clip_2",
                "property": prop, "at_ms": at_ms, "value": value,
                "interpolation": "ease_in_out"}
        code, payload = plan(
            "keyframe_set", args,
            [{"op": "keyframe.set", "params": args}])
        assert code == 0, (args, payload)
        print("keyframe_set", prop, at_ms, value, "ok", flush=True)

    code, payload = h.write_action("render_create", {
        "preset_id": "yourcut-apercu-rapide", "width": W, "height": H,
        "fps_num": FPS, "fps_den": 1, "include_before_after": False},
        wait=300, counted=False)
    assert code == 0, payload
    art = ((payload.get("result") or {}).get("artifact")
           or payload.get("artifact") or {})
    rid = art.get("artifact_id") or art.get("render_id")
    rendu = next((c for c in sorted(root.glob(f"*.yourcut/exports/{rid}.*"))
                  if c.suffix in (".mp4", ".mov", ".webm", ".mkv")), None)
    assert rendu is not None, payload

    if opts.storyboard:
        entrees = []
        for _i, t in INSTANTS:
            entrees += ["-ss", str(2 + t), "-i", str(rendu)]
        ff(*entrees, "-filter_complex",
           "".join(f"[{i}:v]scale=160:160[s{i}];" for i in range(5))
           + "".join(f"[s{i}]" for i in range(5))
           + "hstack=inputs=5", "-frames:v", "1", opts.storyboard)

    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(rendu),
         "-vf", f"scale={W}:{H},format=rgb24", "-f", "rawvideo", "-"],
        check=True, capture_output=True, timeout=120)
    size = W * H * 3
    frames = [proc.stdout[i * size:(i + 1) * size]
              for i in range(len(proc.stdout) // size)]
    assert len(frames) >= 39, len(frames)
    noop = [mesure(frames[i]) for i, _t in INSTANTS]
    anime = [mesure(frames[20 + i]) for i, _t in INSTANTS]
    attendus = [attendu(t) for _i, t in INSTANTS]

    # Densité de mouvement : diff moyenne frame-à-frame, phase animée.
    diffs = []
    for a, b in zip(frames[20:39], frames[21:40]):
        diffs.append(round(
            sum(abs(x - y) for x, y in zip(a, b)) / len(a), 3))
    plus_long_fige = courant = 0
    for d in diffs:
        courant = courant + 1 if d < 0.5 else 0
        plus_long_fige = max(plus_long_fige, courant)

    controles = {}
    controles["noop_objet_statique"] = all(
        abs(m["cx"] - 159.5) <= 2 and abs(m["cy"] - 159.5) <= 2
        and m["angle_deg"] <= 2 and abs(m["aire"] - 3072) <= 150
        and m["luminance_p75"] > 240 for m in noop)
    controles["trajectoire_y_non_monotone"] = bool(
        anime[0]["cy"] - anime[2]["cy"] > 60
        and anime[4]["cy"] - anime[2]["cy"] > 60
        and anime[1]["cy"] < anime[0]["cy"]
        and anime[3]["cy"] > anime[2]["cy"])
    controles["anime_5_instants_conforme"] = bool(all(
        abs(m["cx"] - a["cx"]) <= 6 and abs(m["cy"] - a["cy"]) <= 6
        and abs(m["angle_deg"] - a["angle_deg"]) <= 4
        and abs(m["aire"] - a["aire"]) <= 0.18 * a["aire"]
        and abs(m["luminance_p75"] - a["luminance_p75"]) <= 25
        for m, a in zip(anime, attendus)))
    controles["rotation_opacity_intermediaires"] = bool(
        20 < anime[2]["angle_deg"] < 40
        and 150 < anime[2]["luminance_p75"] < 220
        and anime[4]["angle_deg"] > 50
        and anime[4]["luminance_p75"] < 150)
    controles["aucun_plan_fige_0_5s"] = plus_long_fige < 5
    controles["negatifs_refuses_avant_approbation"] = \
        refuses == len(negatifs)

    resultat = {
        "date": "2026-12-23", "vague": 40, "candidate": 342,
        "ligne": "Animation 2D",
        "outil": "yourcut.keyframe_set",
        "delta_dispatch": 0,
        "branchement": "objet 2D barre rasterisée en calque clip, "
                       "11 keyframes y non monotone + x + rotation + "
                       "opacity + scale ease_in_out, rendu local "
                       "keyframe_render, sans geq ; shape layer "
                       "natif/path non prouvé (candidate 339)",
        "preuve_locale": all(controles.values()),
        "promotion_matrice": "bloquée D1 + déploiement + retest Claude",
        "controles": controles,
        "negatifs_refuses": f"{refuses}/{len(negatifs)}",
        "diffs_frame_a_frame_anime": diffs,
        "plus_long_fige_frames_diff_lt_0_5": plus_long_fige,
        "noop": noop, "anime": anime, "attendus": attendus,
        "duree_s": round(time.time() - debut, 1),
        "racine": str(root) if opts.keep else "temporaire supprimée",
    }
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    if opts.out:
        Path(opts.out).write_text(
            json.dumps(resultat, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    ok = resultat["preuve_locale"]
    print("VAGUE40-342", "OK" if ok else "ECHEC", controles)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
