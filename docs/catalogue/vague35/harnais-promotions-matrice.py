#!/usr/bin/env python3
"""Vague 35 — promotions matrice sur preuve exécutée, par ligne.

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

Usage : python3 docs/catalogue/vague35/harnais-promotions-matrice.py \
            --out docs/catalogue/vague35/preuves-promotions.json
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague35-"))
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
                    "idempotency_key": f"vague35-{nom}"}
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
                "summary_fr": f"vague35 {tool}"})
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
                    f"vague35-{tool}-{compteur_plan[0]}"}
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




        # Scène dégradé vertical (haut 220, bas 30) pour
        # rétro et réflexion miroir.
        rows = bytearray()
        for y in range(H):
            v = int(220 - 190 * y / (H - 1))
            rows += bytes((v, v, v)) * W
        ppm = root / "scene.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n" + bytes(rows))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague35 degrade")
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        brut = frame(render_fichier(), 0.6)

        def couleur_rendue(extra):
            params = {"effect_id": "color-clip_1",
                      "clip_id": "clip_1", "intensity": 0.5,
                      **extra}
            ops = [{"op": "effect.add", "params": {
                **params, "effect_kind": "color"}}]
            code, payload = plan("color_update", params, ops)
            assert code == 0, payload
            path = render_fichier()
            data = (frame(path, 0.6), frame(path, 1.2))
            ops = [{"op": "effect.remove", "params": {
                "effect_id": "color-clip_1"}}]
            code, payload = plan(
                "timeline_apply_operations",
                {"operations": ops}, ops)
            assert code == 0, payload
            return data

        def moy_zone(data, x0, x1, y0, y1, canal=0):
            vals = [px(data, x, y)[canal]
                    for y in range(y0, y1)
                    for x in range(x0, x1)]
            return sum(vals) / len(vals)

        def niveaux(data):
            return len({px(data, W // 2, y)[0] // 8
                        for y in range(H)})

        # 267 Rétro : postérisation (niveaux réduits),
        # palette chaude R-B relevée, vignette coins sombres.
        rt, _ = couleur_rendue({"retro_strength": 1.0})
        niv_brut, niv_rt = niveaux(brut), niveaux(rt)
        chaud_rt = (moy_zone(rt, 0, W, 0, H, 0)
                    - moy_zone(rt, 0, W, 0, H, 2))
        chaud_brut = (moy_zone(brut, 0, W, 0, H, 0)
                      - moy_zone(brut, 0, W, 0, H, 2))
        coin = moy_zone(rt, 0, 60, 0, 60)
        centre_haut = moy_zone(rt, 290, 350, 0, 60)
        print("retro niveaux/chaud/coin", niv_brut, niv_rt,
              round(chaud_rt, 1), round(chaud_brut, 1),
              round(coin, 1), round(centre_haut, 1),
              flush=True)
        preuve(267, niv_rt < niv_brut and chaud_rt > chaud_brut + 8
               and coin < centre_haut - 10,
               f"rétro retro_strength=1 niveaux {niv_rt} vs "
               f"brut {niv_brut}, chaud R-B {chaud_rt:.0f} vs "
               f"{chaud_brut:.0f}, coin {coin:.0f} vs centre "
               f"haut {centre_haut:.0f} (postérisation+grain+"
               f"vignette geq déterministes)",
               "yourcut.color_update")

        # 276 Réflexion : le bas sombre reçoit le miroir du
        # haut clair, le haut reste quasi inchangé.
        mi, _ = couleur_rendue(
            {"mirror_reflection_strength": 1.0})
        bas_brut = moy_zone(brut, 0, W, 320, 360)
        bas_mi = moy_zone(mi, 0, W, 320, 360)
        haut_brut = moy_zone(brut, 0, W, 0, 40)
        haut_mi = moy_zone(mi, 0, W, 0, 40)
        print("reflexion bas/haut", round(bas_brut, 1),
              round(bas_mi, 1), round(haut_brut, 1),
              round(haut_mi, 1), flush=True)
        preuve(276, bas_mi > bas_brut + 60
               and abs(haut_mi - haut_brut) < 15,
               f"réflexion mirror_reflection_strength=1 bas "
               f"{bas_mi:.0f} vs brut {bas_brut:.0f}, haut "
               f"{haut_mi:.0f} vs {haut_brut:.0f} (miroir geq "
               f"du haut dans le bas)",
               "yourcut.color_update")

        # Scène damier pour visage/profondeur/caméra/mouvement.
        ppm2 = root / "damier.ppm"
        rows = bytearray()
        for y in range(H):
            for x in range(W):
                v = 220 if ((x // 32) + (y // 32)) % 2 else 30
                rows += bytes((v, v, v))
        ppm2.write_bytes(b"P6\n640 360\n255\n" + bytes(rows))
        clip2 = root / "clip2.mp4"
        ff("-loop", "1", "-i", str(ppm2),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip2))
        pid2 = creer_projet("Vague35 damier")
        h.project_id = pid2
        video2 = h.import_asset(clip2)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video2, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        brut2 = frame(render_fichier(), 0.6)

        def fraction_diff(a, b, seuil=60, x0=0, x1=W,
                          y0=0, y1=H):
            n = sum(1 for y in range(y0, y1)
                    for x in range(x0, x1)
                    if abs(px(a, x, y)[0] - px(b, x, y)[0])
                    > seuil)
            return n, n / max(1, (x1 - x0) * (y1 - y0))

        def contraste_h(data, y0, y1):
            vals = [abs(px(data, x, y)[0]
                        - px(data, x + 4, y)[0])
                    for y in range(y0, y1, 4)
                    for x in range(0, W - 4, 4)]
            return sum(vals) / len(vals)

        # 270 Déformation de visage : renflement central,
        # diff concentrée au centre, bords quasi intacts.
        # Aucune détection de visage prétendue.
        fw, _ = couleur_rendue({"face_warp_strength": 1.0})
        _, f_centre = fraction_diff(fw, brut2, x0=220, x1=420,
                                    y0=80, y1=280)
        _, f_bord = fraction_diff(fw, brut2, x0=0, x1=80,
                                  y0=0, y1=H)
        print("visage centre/bord", round(f_centre, 3),
              round(f_bord, 3), flush=True)
        preuve(270, f_centre > 0.05
               and f_centre > 3 * max(f_bord, 0.001),
               f"déformation de visage face_warp_strength=1 "
               f"diff centre {f_centre:.1%} vs bord "
               f"{f_bord:.1%} (renflement central geq, aucune "
               f"détection de visage prétendue)",
               "yourcut.color_update")

        # 277 Profondeur : flou hors bande centrale, contraste
        # haut/bas réduit bien plus qu'au centre.
        dp, _ = couleur_rendue({"depth_strength": 1.0})
        c_haut_brut = contraste_h(brut2, 0, 60)
        c_haut_dp = contraste_h(dp, 0, 60)
        c_centre_brut = contraste_h(brut2, 150, 210)
        c_centre_dp = contraste_h(dp, 150, 210)
        print("profondeur contraste haut/centre",
              round(c_haut_brut, 1), round(c_haut_dp, 1),
              round(c_centre_brut, 1), round(c_centre_dp, 1),
              flush=True)
        preuve(277, c_haut_dp < 0.75 * c_haut_brut
               and c_centre_dp > 0.8 * c_centre_brut,
               f"profondeur depth_strength=1 contraste haut "
               f"{c_haut_dp:.0f} vs brut {c_haut_brut:.0f}, "
               f"centre {c_centre_dp:.0f} vs "
               f"{c_centre_brut:.0f} (profondeur de champ geq "
               f"simulée déclarée)",
               "yourcut.color_update")

        # 278 Caméra : déplacement global déterministe,
        # différent du brut et mobile dans le temps.
        cm, cm2 = couleur_rendue({"camera_strength": 1.0})
        n_cm, f_cm = fraction_diff(cm, brut2)
        n_cm_t, f_cm_t = fraction_diff(cm, cm2)
        print("camera diff/temps", n_cm, round(f_cm, 3),
              n_cm_t, round(f_cm_t, 3), flush=True)
        preuve(278, f_cm > 0.03 and f_cm_t > 0.01,
               f"caméra camera_strength=1 damier déplacé "
               f"{n_cm} px ({f_cm:.1%}) vs brut, évolution "
               f"{n_cm_t} px ({f_cm_t:.1%}) entre 0,6/1,2 s "
               f"(panoramique/tremblement geq déterministe)",
               "yourcut.color_update")

        # 279 Mouvement : traînées horizontales, contraste
        # horizontal réduit sur toute la hauteur.
        mv, _ = couleur_rendue(
            {"motion_effect_strength": 1.0})
        c_brut = contraste_h(brut2, 0, H)
        c_mv = contraste_h(mv, 0, H)
        n_mv, f_mv = fraction_diff(mv, brut2)
        print("mouvement contraste/diff", round(c_brut, 1),
              round(c_mv, 1), n_mv, round(f_mv, 3),
              flush=True)
        preuve(279, c_mv < 0.8 * c_brut and f_mv > 0.03,
               f"mouvement motion_effect_strength=1 contraste "
               f"horizontal {c_mv:.0f} vs brut {c_brut:.0f}, "
               f"diff {n_mv} px ({f_mv:.1%}) (traînées "
               f"horizontales geq déterministes)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("retro trop fort", {"retro_strength": 2.0}),
                ("visage negatif",
                 {"face_warp_strength": -1.0}),
                ("reflexion trop forte",
                 {"mirror_reflection_strength": 5.0}),
                ("profondeur negative",
                 {"depth_strength": -1.0}),
                ("camera trop forte",
                 {"camera_strength": 2.0}),
                ("mouvement negatif",
                 {"motion_effect_strength": -0.5})):
            args = {"project_id": h.project_id,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague35-neg-{nom}",
                    **extra}
            code, payload = h.call("color_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        bilan = {
            "date": "2026-12-23", "vague": 35,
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
