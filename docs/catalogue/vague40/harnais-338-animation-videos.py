#!/usr/bin/env python3
"""Vague 40, candidate 338 — animation de vidéos, voie IA complète.

Branchement honnête, delta dispatch nul : aucun nouvel outil. Les
keyframes combinées x + scale + opacity sont posées par l'outil déjà
branché ``yourcut.keyframe_set`` (plan approuvé, hash exact, via la
CLI locale = même serveur que le MCP) sur un clip **en mouvement**
(marqueur blanc qui descend seul, axe y), puis rendues par
``yourcut.render_create``. Mesures pixels à 5 instants : centroïde x,
aire (échelle), luminance cœur (opacité), centroïde y (mouvement
source toujours visible), courbe ``ease_out`` distinguée de la
droite linéaire, contrôle no-op sur le même clip sans keyframes,
négatifs hors bornes refusés dès ``plan_preview`` (avant
approbation). Aucun motif ``geq`` : chaîne scale/pad/crop +
sendcmd/colorchannelmixer de ``keyframe_render``.

Discriminant vs 337 (pan/zoom procédural sur image fixe, vague 39) :
ici l'objet animé est le clip vidéo lui-même, en mouvement propre
orthogonal, et la trajectoire vient de keyframes choisies par le
harnais, pas d'une fenêtre procédurée codée en dur.

Promotion/comptage matrice : bloqués par D1 + déploiement prouvé +
retest Claude (checkpoint cycle 10) — ce harnais produit la preuve
locale, il ne promeut rien.

Usage :
  python3 docs/catalogue/vague40/harnais-338-animation-videos.py \
      --out docs/catalogue/vague40/preuves-338.json \
      --storyboard /tmp/storyboard-338.png
"""
from __future__ import annotations

import argparse
import importlib.util
import json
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


def ease_out(u: float) -> float:
    return 1.0 - (1.0 - u) * (1.0 - u)


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def mesure(frame: bytes) -> dict:
    xs = ys = count = 0
    reds = []
    for i in range(0, len(frame), 3):
        if frame[i] > 50:
            px = i // 3
            xs += px % W
            ys += px // W
            reds.append(frame[i])
            count += 1
    assert count, "marqueur introuvable"
    reds.sort()
    return {"cx": round(xs / count, 1), "cy": round(ys / count, 1),
            "aire": count, "luminance_p75": reds[3 * count // 4]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--storyboard", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague40-338-"))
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
                "idempotency_key": f"vague40-338-{nom}"}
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
            "operations": ops, "summary_fr": f"vague40 338 {tool}"})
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
                "idempotency_key": f"vague40-338-{tool}-{compteur[0]}"}
        return h.call(tool, full)

    # Clip source EN MOUVEMENT : marqueur blanc 64x64, centre x=160
    # fixe, centre y 140 -> 204 en 2 s (mouvement propre, axe y).
    clip = root / "clip-mouvement.mp4"
    ff("-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}:d=2",
       "-f", "lavfi", "-i", f"color=c=white:s=64x64:r={FPS}:d=2",
       "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
       "-filter_complex", "[0][1]overlay=x=128:y='108+32*t'[v]",
       "-map", "[v]", "-map", "2:a", "-c:v", "libx264",
       "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip))

    h.project_id = creer_projet("Vague40 338 animation videos")
    video_id = h.import_asset(clip)
    ops = [{"op": "clip.add", "params": {
                "clip_id": f"clip_{i}", "track_id": "V1",
                "asset_id": video_id, "start_ms": (i - 1) * 2000,
                "duration_ms": 2000}} for i in (1, 2)]
    code, payload = plan("timeline_apply_operations",
                         {"operations": ops}, ops)
    assert code == 0, payload
    ops = [{"op": "effect.add", "params": {
        "effect_id": "fx_338", "clip_id": "clip_2",
        "effect_kind": "zoom", "intensity": 0.0}}]
    code, payload = plan("timeline_apply_operations",
                         {"operations": ops}, ops)
    assert code == 0, payload

    # Négatifs : refusés dès plan_preview, avant toute approbation.
    negatifs = [
        {"property": "opacity", "value": 1.5},
        {"property": "x", "value": 2.5},
        {"property": "scale", "value": 0},
        {"property": "x", "value": 0.1, "interpolation": "spring"},
        {"property": "intensity", "value": 0.5},
    ]
    refuses = 0
    for neg in negatifs:
        params = {"effect_id": "fx_338", "clip_id": "clip_2",
                  "at_ms": 0, "interpolation": "ease_out", **neg}
        code_p, preview = h.call("plan_preview", {
            "project_id": h.project_id, "expected_revision": h.rev(),
            "operations": [{"op": "keyframe.set", "params": params}],
            "summary_fr": "vague40 338 negatif"})
        if code_p != 0 or not preview.get("plan_id"):
            refuses += 1
        print("negatif", neg, "code", code_p, flush=True)

    # Pose des 6 keyframes par l'outil IA yourcut.keyframe_set.
    poses = [("x", 0, -0.15), ("x", 2000, 0.15),
             ("scale", 0, 0.6), ("scale", 2000, 1.4),
             ("opacity", 0, 1.0), ("opacity", 2000, 0.4)]
    for prop, at_ms, value in poses:
        args = {"effect_id": "fx_338", "clip_id": "clip_2",
                "property": prop, "at_ms": at_ms, "value": value,
                "interpolation": "ease_out"}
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
        # Planche des 5 instants animés (clip 2 : t local + 2 s).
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

    controles = {}
    controles["noop_x_aire_luminance_constants"] = all(
        abs(m["cx"] - 159.5) <= 3 and abs(m["aire"] - 4096) <= 200
        and m["luminance_p75"] > 240 for m in noop)
    controles["clip_source_en_mouvement_noop"] = \
        noop[-1]["cy"] - noop[0]["cy"] > 50
    attendus = []
    ok_anime = True
    for m, (_i, t) in zip(anime, INSTANTS):
        p = ease_out(t / 2.0)
        scale = 0.6 + 0.8 * p
        attendu = {"t": t, "progression_ease_out": round(p, 4),
                   "cx": round(112 + 96 * p, 1),
                   "cy": round(160 + (140 + 32 * t - 160) * scale, 1),
                   "aire": round((64 * scale) ** 2),
                   "luminance_p75": round(255 * (1 - 0.6 * p))}
        attendus.append(attendu)
        ok_anime &= (abs(m["cx"] - attendu["cx"]) <= 6
                     and abs(m["cy"] - attendu["cy"]) <= 8
                     and abs(m["aire"] - attendu["aire"])
                     <= 0.18 * attendu["aire"]
                     and abs(m["luminance_p75"] - attendu["luminance_p75"])
                     <= 25)
    controles["anime_x_scale_opacity_5_instants"] = bool(ok_anime)
    p_infere = (anime[1]["cx"] - 112) / 96
    controles["easing_ease_out_pas_lineaire"] = 0.35 < p_infere < 0.53
    pas = [b["cx"] - a["cx"] for a, b in zip(anime, anime[1:])]
    controles["increments_decroissants_sans_overshoot"] = bool(
        all(s > 0 for s in pas) and pas[0] > pas[-1] * 3
        and anime[-1]["cx"] <= 208 + 6)
    controles["negatifs_refuses_avant_approbation"] = \
        refuses == len(negatifs)

    resultat = {
        "date": "2026-12-23", "vague": 40, "candidate": 338,
        "ligne": "Animation de vidéos",
        "outil": "yourcut.keyframe_set",
        "delta_dispatch": 0,
        "branchement": "keyframes x+scale+opacity ease_out sur clip en "
                       "mouvement, rendu local keyframe_render, sans geq",
        "preuve_locale": all(controles.values()),
        "promotion_matrice": "bloquée D1 + déploiement + retest Claude",
        "controles": controles,
        "negatifs_refuses": f"{refuses}/{len(negatifs)}",
        "progression_inferee_u_0_25": round(p_infere, 3),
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
    print("VAGUE40-338", "OK" if ok else "ECHEC", controles)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
