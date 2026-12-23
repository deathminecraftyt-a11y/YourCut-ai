#!/usr/bin/env python3
"""Vague 36 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 35 dans color_update (registre gelé 85
dispatch) : 267 rétro retro_strength, 270 visage
face_warp_strength, 276 réflexion mirror_reflection_strength,
277 profondeur depth_strength, 278 caméra camera_strength,
279 mouvement motion_effect_strength (tous 0..1, motifs déterministes bornés,
aucune détection de visage prétendue). Chaque assertion
exécute la fonctionnalité réelle via la CLI locale (même
serveur que le MCP, approbations hash exact, projets
jetables, médias synthétiques réels) et mesure les pixels
rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague36/harnais-promotions-matrice.py \
            --out docs/catalogue/vague36/preuves-promotions.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "harnais83", REPO / "docs/catalogue/vague2/"
    "agent-06-harnais-preuves-83.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
Harnais = mod.Harnais

RESULTATS: list[dict] = []
OUT_PATH = ""
W, H = 640, 360


def preuve(fid, ok, detail, outil):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "outil": outil,
                      "detail": " ".join(str(detail).split())[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} "
          f"{str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({
            "date": "2026-12-23", "vague": 35, "partiel": True,
            "prouvees": sorted({r["id"] for r in RESULTATS
                                if r["prouve"]}),
            "non_prouvees": sorted({r["id"] for r in RESULTATS
                                    if not r["prouve"]}),
            "resultats": RESULTATS}, ensure_ascii=False, indent=2)
            + "\n", encoding="utf-8")


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    global OUT_PATH
    OUT_PATH = opts.out
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague36-"))
    h = Harnais(root)

    def approve_robuste(ident):
        import re as _re
        show = h.cli("approve", "show", "--", ident)
        m = _re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})",
                       show.stdout)
        if show.returncode != 0 or not m:
            return False, (show.stdout + show.stderr)[:400]
        done = h.cli("approve", "approve", "--hash", m.group(1),
                     "--", ident)
        return done.returncode == 0, (done.stdout
                                      + done.stderr)[:400]
    h.approve = approve_robuste
    try:
        def creer_projet(nom):
            args = {"name": nom, "width": W, "height": H,
                    "fps_num": 30, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague36-{nom}"}
            code, payload = h.call("project_create", args)
            err = payload.get("error") or {}
            if code == 1 and err.get("code") == "approval_required":
                ok, detail = h.approve(err["approval_request_id"])
                assert ok, detail
                code, payload = h.call(
                    "project_create",
                    {**args,
                     "approval_request_id": err["approval_request_id"]})
            assert code == 0, payload
            return payload["project_id"]

        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague36 {tool}"})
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
                    "idempotency_key":
                    f"vague36-{tool}-{compteur_plan[0]}"}
            return h.call(tool, full)

        def action(tool, args, wait=0):
            return h.write_action(tool, args, wait=wait, counted=False)

        def render_fichier():
            code, payload = action("render_create", {
                "preset_id": "yourcut-shorts", "width": W,
                "height": H, "include_before_after": False},
                wait=300)
            assert code == 0, payload
            art = ((payload.get("result") or {}).get("artifact")
                   or payload.get("artifact") or {})
            rid = art.get("artifact_id") or art.get("render_id")
            for cand in sorted(
                    root.glob(f"*.yourcut/exports/{rid}.*")):
                if cand.suffix in (".mp4", ".mov", ".webm", ".mkv"):
                    return cand
            raise AssertionError(f"rendu introuvable {payload}")

        def frame(path, at=0.6):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(path),
                 "-ss", str(at), "-frames:v", "1", "-vf",
                 f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            return out.stdout

        def px(data, x, y):
            i = (y * W + x) * 3
            return data[i], data[i + 1], data[i + 2]

        def ink_bbox(data, bg=(70, 70, 70), seuil=45):
            xs, ys = [], []
            for y in range(60, 300):
                for x in range(W):
                    r, g, b = px(data, x, y)
                    if (abs(r - bg[0]) + abs(g - bg[1])
                            + abs(b - bg[2]) > seuil):
                        xs.append(x); ys.append(y)
            if not xs:
                return None
            return min(xs), max(xs), min(ys), max(ys), len(xs)

        def count_pred(data, pred):
            n = 0
            for y in range(60, 300):
                for x in range(W):
                    if pred(*px(data, x, y)):
                        n += 1
            return n




        def moy_zone(data, x0, x1, y0, y1, canal=0):
            vals = [px(data, x, y)[canal]
                    for y in range(y0, y1)
                    for x in range(x0, x1)]
            return sum(vals) / len(vals)

        # Scène uniforme 120, trois clips de 2 s (multi-clips).
        ppm = root / "scene.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n"
                        + bytes((120, 120, 120)) * (W * H))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague36 pile effets")
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": f"clip_{i}", "track_id": "V1",
            "asset_id": video_id, "start_ms": (i - 1) * 2000,
            "duration_ms": 2000}} for i in (1, 2, 3)]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        brut_path = render_fichier()
        brut = frame(brut_path, 0.6)
        centre_brut = moy_zone(brut, 300, 340, 160, 200)
        coin_brut = moy_zone(brut, 0, 40, 0, 40)
        print("brut centre/coin", round(centre_brut, 1),
              round(coin_brut, 1), flush=True)

        def appliquer(ops):
            code, payload = plan(
                "timeline_apply_operations",
                {"operations": ops}, ops)
            assert code == 0, payload

        def gradient_bord(data):
            # Frontière du cercle r=144 à y=180 : x ~464.
            return max(abs(px(data, x + 2, 180)[0]
                           - px(data, x, 180)[0])
                       for x in range(420, 510, 2))

        # 295 + ordre initial masque(10) puis flou(20).
        appliquer([
            {"op": "effect.add", "params": {
                "effect_id": "fx_mask", "clip_id": "clip_1",
                "effect_kind": "color", "intensity": 0.5,
                "mask_circle_radius": 0.8, "effect_order": 10}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_blur", "clip_id": "clip_1",
                "effect_kind": "blur", "intensity": 0.5,
                "radius": 20.0, "effect_order": 20}}])
        doux = frame(render_fichier(), 0.6)
        coin_doux = moy_zone(doux, 0, 40, 0, 40)
        centre_doux = moy_zone(doux, 300, 340, 160, 200)
        grad_doux = gradient_bord(doux)
        print("masque+flou coin/centre/grad", round(coin_doux, 1),
              round(centre_doux, 1), grad_doux, flush=True)
        preuve(295, coin_doux < 40
               and abs(centre_doux - centre_brut) < 25,
               f"masque circulaire mask_circle_radius=0.8 coin "
               f"{coin_doux:.0f} vs brut {coin_brut:.0f}, centre "
               f"{centre_doux:.0f} vs brut {centre_brut:.0f} "
               f"(extérieur noir geq, centre intact)",
               "yourcut.color_update")

        # 283 Réordonner : flou(5) avant masque(10) = bord franc.
        appliquer([{"op": "effect.reorder", "params": {
            "effect_id": "fx_blur", "clip_id": "clip_1",
            "effect_order": 5}}])
        franc = frame(render_fichier(), 0.6)
        grad_franc = gradient_bord(franc)
        coin_franc = moy_zone(franc, 0, 40, 0, 40)
        print("reorder grad doux/franc", grad_doux, grad_franc,
              flush=True)
        preuve(283, grad_franc > 3 * max(grad_doux, 1)
               and coin_franc < 40,
               f"ordre personnalisable effect.reorder flou "
               f"20->5 : gradient du bord {grad_franc} (flou "
               f"avant masque, franc) vs {grad_doux} (masque "
               f"avant flou, doux), coin {coin_franc:.0f}",
               "yourcut.timeline_apply_operations")

        # 284 Désactiver le masque seul : coin redevient brut,
        # le flou reste (scène uniforme, aucun autre écart).
        appliquer([{"op": "effect.set_enabled", "params": {
            "effect_id": "fx_mask", "clip_id": "clip_1",
            "effect_enabled": False}}])
        desactive = frame(render_fichier(), 0.6)
        coin_off = moy_zone(desactive, 0, 40, 0, 40)
        print("desactive coin", round(coin_off, 1), flush=True)
        preuve(284, abs(coin_off - coin_brut) < 25
               and coin_franc < 40,
               f"activation individuelle effect.set_enabled "
               f"false : coin {coin_off:.0f} vs brut "
               f"{coin_brut:.0f} (masque conservé mais non "
               f"rendu), réactivé ensuite",
               "yourcut.timeline_apply_operations")
        appliquer([
            {"op": "effect.set_enabled", "params": {
                "effect_id": "fx_mask", "clip_id": "clip_1",
                "effect_enabled": True}},
            {"op": "effect.remove", "params": {
                "effect_id": "fx_mask"}},
            {"op": "effect.remove", "params": {
                "effect_id": "fx_blur"}}])

        # 296 Ellipse rx=0.9 ry=0.4 : droite dedans, haut dehors.
        params = {"effect_id": "color-clip_1",
                  "clip_id": "clip_1", "intensity": 0.5,
                  "mask_ellipse_rx": 0.9,
                  "mask_ellipse_ry": 0.4}
        ops = [{"op": "effect.add", "params": {
            **params, "effect_kind": "color"}}]
        code, payload = plan("color_update", params, ops)
        assert code == 0, payload
        ell = frame(render_fichier(), 0.6)
        droite = moy_zone(ell, 480, 520, 160, 200)
        haut = moy_zone(ell, 300, 340, 10, 50)
        print("ellipse droite/haut", round(droite, 1),
              round(haut, 1), flush=True)
        preuve(296, abs(droite - centre_brut) < 25 and haut < 40,
               f"masque elliptique mask_ellipse_rx=0.9 "
               f"ry=0.4 : droite {droite:.0f} vs brut "
               f"{centre_brut:.0f}, haut {haut:.0f} (extérieur "
               f"noir geq)", "yourcut.color_update")
        appliquer([{"op": "effect.remove", "params": {
            "effect_id": "color-clip_1"}}])

        # 286/287 Préréglage sauvegardé, source retirée, puis
        # application atomique aux clips 2 et 3.
        appliquer([
            {"op": "effect.add", "params": {
                "effect_id": "fx_src", "clip_id": "clip_1",
                "effect_kind": "color", "intensity": 0.5,
                "brightness": 0.3}},
            {"op": "effect.preset_save", "params": {
                "preset_id": "preset_lumineux",
                "effect_id": "fx_src"}},
            {"op": "effect.remove", "params": {
                "effect_id": "fx_src"}}])
        appliquer([
            {"op": "effect.preset_apply", "params": {
                "preset_id": "preset_lumineux",
                "effect_id": "fx_c2", "clip_id": "clip_2"}},
            {"op": "effect.preset_apply", "params": {
                "preset_id": "preset_lumineux",
                "effect_id": "fx_c3", "clip_id": "clip_3"}}])
        final = render_fichier()
        m1 = moy_zone(frame(final, 0.6), 0, W, 0, H)
        m2 = moy_zone(frame(final, 2.6), 0, W, 0, H)
        m3 = moy_zone(frame(final, 4.6), 0, W, 0, H)
        print("preset clips moyennes", round(m1, 1), round(m2, 1),
              round(m3, 1), flush=True)
        preuve(286, m2 > m1 + 30,
               f"sauvegarde préréglage effect.preset_save "
               f"brightness=0.3 relu après retrait de la source : "
               f"clip appliqué {m2:.0f} vs clip source retiré "
               f"{m1:.0f}", "yourcut.timeline_apply_operations")
        preuve(287, m2 > m1 + 30 and m3 > m1 + 30
               and abs(m2 - m3) < 10,
               f"application multi-clips effect.preset_apply "
               f"x2 dans un lot atomique : clip2 {m2:.0f}, "
               f"clip3 {m3:.0f}, clip1 {m1:.0f}",
               "yourcut.timeline_apply_operations")

        # Négatifs fermés avant approbation.
        for nom, tool, extra in (
                ("ordre trop grand", "effect_add",
                 {"effect_kind": "blur", "effect_order": 1000}),
                ("enabled texte", "effect_add",
                 {"effect_kind": "blur",
                  "effect_enabled": "oui"}),
                ("masque cercle trop fort", "color_update",
                 {"mask_circle_radius": 2.0}),
                ("ellipse rx seul", "color_update",
                 {"mask_ellipse_rx": 0.5})):
            args = {"project_id": h.project_id,
                    "effect_id": "fx_neg", "clip_id": "clip_1",
                    "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague36-neg-{nom}",
                    **extra}
            code, payload = h.call(tool, args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)
        # Préréglage absent : plan_preview refuse le lot.
        code, payload = h.call("plan_preview", {
            "project_id": h.project_id,
            "expected_revision": h.rev(),
            "operations": [{"op": "effect.preset_apply",
                            "params": {
                                "preset_id": "absent",
                                "effect_id": "fx_neg2",
                                "clip_id": "clip_1"}}],
            "summary_fr": "vague36 negatif preset absent"})
        print("négatif preset absent", code,
              json.dumps(payload)[:220], flush=True)
        assert code != 0, payload

        bilan = {
            "date": "2026-12-23", "vague": 36,
            "duree_s": round(time.time() - debut, 1),
            "prouvees": sorted({r["id"] for r in RESULTATS
                                if r["prouve"]}),
            "non_prouvees": sorted({r["id"] for r in RESULTATS
                                    if not r["prouve"]}
                                   - {r["id"] for r in RESULTATS
                                      if r["prouve"]}),
            "resultats": RESULTATS,
        }
        print(json.dumps({k: bilan[k] for k in
                          ("duree_s", "prouvees", "non_prouvees")},
                         ensure_ascii=False))
        if opts.out:
            Path(opts.out).write_text(
                json.dumps(bilan, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
        return 0
    finally:
        h.close_session()
        if not opts.keep:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
