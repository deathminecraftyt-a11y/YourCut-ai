#!/usr/bin/env python3
"""Vague 30 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 30 dans color_update (registre gelé 85
dispatch) : 269 mosaïque mosaic_strength 0..1 (tuiles geq +
joints sombres), 240 flou directionnel
directional_blur_strength 0..1 + angle 0..90 (avgblur
anisotrope), 241 flou radial radial_blur_strength 0..1 (geq
le long du rayon), 245 réduction du bruit vidéo
video_denoise_strength 0..1 (hqdn3d), 247 bruit numérique
digital_noise_strength 0..1 (noise RGB temporel), plus
revérification séparée 246 grain cinématographique
(film_grain_strength mono, scène et mesure propres à cette
vague). Candidate tentée non promue dite telle quelle : 242
flou de mouvement (pas de branchement ce lot). Chaque
assertion exécute la fonctionnalité réelle via la CLI locale
(même serveur que le MCP, approbations hash exact, projets
jetables, médias synthétiques réels) et mesure les pixels
rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague30/harnais-promotions-matrice.py \
            --out docs/catalogue/vague30/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 30, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague30-"))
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
                    "idempotency_key": f"vague30-{nom}"}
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
                "summary_fr": f"vague30 {tool}"})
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
                    f"vague30-{tool}-{compteur_plan[0]}"}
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



        # Scène synthétique unique : rayures verticales haut
        # gauche (flou directionnel), zone plate grise haut
        # droite (bruit numérique/grain), zone bruitée
        # déterministe milieu gauche (débruitage), carré blanc
        # décentré à droite (flou radial), damier bas
        # (mosaïque).
        rows = []
        for yy in range(H):
            row = bytearray(bytes((32, 32, 32)) * W)
            def paint(x0, x1, rgb):
                for xx in range(x0, x1):
                    row[xx*3:xx*3+3] = bytes(rgb)
            if yy < 110:
                for xx in range(0, 260):
                    v = 255 if (xx // 6) % 2 else 0
                    row[xx*3:xx*3+3] = bytes((v, v, v))
                paint(300, 620, (128, 128, 128))
            if 130 <= yy < 250:
                for xx in range(0, 260):
                    n = ((xx * 73856093) ^ (yy * 19349663)) % 81 - 40
                    v = 128 + n
                    row[xx*3:xx*3+3] = bytes((v, v, v))
            if 150 <= yy < 190:
                paint(450, 490, (255, 255, 255))
            if yy >= 300:
                for xx in range(W):
                    v = 255 if ((xx // 8) + (yy // 8)) % 2 else 0
                    row[xx*3:xx*3+3] = bytes((v, v, v))
            rows.append(bytes(row))
        ppm = root / "scene.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n" + b"".join(rows))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague30 effets")
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        brut = frame(render_fichier())

        def couleur_rendue(extra):
            params = {"effect_id": "color-clip_1",
                      "clip_id": "clip_1", "intensity": 0.5,
                      **extra}
            ops = [{"op": "effect.add", "params": {
                **params, "effect_kind": "color"}}]
            code, payload = plan("color_update", params, ops)
            assert code == 0, payload
            data = frame(render_fichier())
            ops = [{"op": "effect.remove", "params": {
                "effect_id": "color-clip_1"}}]
            code, payload = plan(
                "timeline_apply_operations",
                {"operations": ops}, ops)
            assert code == 0, payload
            return data

        def std_zone(data, x0, x1, y0, y1, canal=0):
            vals = [px(data, x, y)[canal]
                    for y in range(y0, y1, 2)
                    for x in range(x0, x1, 2)]
            moy = sum(vals) / len(vals)
            return math.sqrt(
                sum((v - moy) ** 2 for v in vals) / len(vals))

        def rb_zone(data, x0, x1, y0, y1):
            vals = [abs(px(data, x, y)[0] - px(data, x, y)[2])
                    for y in range(y0, y1, 2)
                    for x in range(x0, x1, 2)]
            return sum(vals) / len(vals)

        def grad_x(data):
            vals = [abs(px(data, x + 1, 55)[0] - px(data, x, 55)[0])
                    for x in range(10, 250)]
            return sum(vals) / len(vals)

        # 240 Flou directionnel : angle 0 écrase le gradient
        # horizontal des rayures, angle 90 le préserve.
        g_brut = grad_x(brut)
        dh = couleur_rendue({"directional_blur_strength": 1.0,
                             "directional_blur_angle_deg": 0})
        dv = couleur_rendue({"directional_blur_strength": 1.0,
                             "directional_blur_angle_deg": 90})
        g_h, g_v = grad_x(dh), grad_x(dv)
        print("directionnel gradients", g_brut, g_h, g_v,
              flush=True)
        preuve(240, g_h < 0.45 * g_brut and g_v > 0.7 * g_brut,
               f"flou directionnel directional_blur_strength=1 "
               f"gradient rayures brut {g_brut:.1f} -> angle0 "
               f"{g_h:.1f} (écrasé) vs angle90 {g_v:.1f} "
               f"(préservé, avgblur anisotrope)",
               "yourcut.color_update")

        # 241 Flou radial : point radial (+x du carré) relevé,
        # point tangentiel (au-dessus) stable.
        rad = couleur_rendue({"radial_blur_strength": 1.0})
        pr, pt = px(rad, 510, 170), px(rad, 470, 130)
        pr_b, pt_b = px(brut, 510, 170), px(brut, 470, 130)
        print("radial radial/tangentiel", pr_b, pr, pt_b, pt,
              flush=True)
        preuve(241, pr[0] > pr_b[0] + 25
               and abs(pt[0] - pt_b[0]) < 12,
               f"flou radial radial_blur_strength=1 point radial "
               f"{pr_b} -> {pr} (traînée le long du rayon), "
               f"point tangentiel {pt} stable (geq 7 "
               f"échantillons, centre fixe)",
               "yourcut.color_update")

        # 269 Mosaïque : transitions damier effondrées et
        # joints de tuiles sombres (distinct pixelisation).
        def transitions(data, y=324):
            vals = [px(data, x, y)[0] > 128 for x in range(W)]
            return sum(1 for a, b in zip(vals, vals[1:]) if a != b)
        mos = couleur_rendue({"mosaic_strength": 1.0})
        t_brut, t_mos = transitions(brut), transitions(mos)
        joints = [px(mos, x, 324)[0] for x in range(W)
                  if x % 24 < 2]
        centres = [px(mos, x, 324)[0] for x in range(W)
                   if 10 <= x % 24 < 14]
        j_moy = sum(joints) / len(joints)
        c_moy = sum(centres) / len(centres)
        print("mosaique transitions/joints/centres", t_brut,
              t_mos, round(j_moy, 1), round(c_moy, 1), flush=True)
        preuve(269, t_mos < t_brut // 2 and t_mos > 0
               and j_moy < 0.65 * c_moy,
               f"mosaïque mosaic_strength=1 transitions damier "
               f"{t_brut} -> {t_mos}, joints tuiles moyenne "
               f"{j_moy:.0f} vs centres {c_moy:.0f} (tuiles geq "
               f"24 px + joints sombres, distincte de la "
               f"pixelisation 268)",
               "yourcut.color_update")

        # 245 Réduction du bruit vidéo : écart-type zone
        # bruitée effondré par hqdn3d.
        s_brut = std_zone(brut, 10, 250, 140, 240)
        den = couleur_rendue({"video_denoise_strength": 1.0})
        s_den = std_zone(den, 10, 250, 140, 240)
        print("denoise std", round(s_brut, 1), round(s_den, 1),
              flush=True)
        preuve(245, s_den < 0.55 * s_brut,
               f"réduction du bruit vidéo "
               f"video_denoise_strength=1 écart-type zone "
               f"bruitée {s_brut:.1f} -> {s_den:.1f} (hqdn3d "
               f"spatial+temporel borné)",
               "yourcut.color_update")

        # 247 Bruit numérique : écart-type + écart R/B zone
        # plate relevés (noise RGB temporel).
        f_brut = std_zone(brut, 320, 600, 20, 100)
        rb_brut = rb_zone(brut, 320, 600, 20, 100)
        noi = couleur_rendue({"digital_noise_strength": 1.0})
        f_noi = std_zone(noi, 320, 600, 20, 100)
        rb_noi = rb_zone(noi, 320, 600, 20, 100)
        print("bruit numerique std/rb", round(f_brut, 1),
              round(f_noi, 1), round(rb_brut, 1),
              round(rb_noi, 1), flush=True)
        preuve(247, f_noi > f_brut + 8 and rb_noi > rb_brut + 4,
               f"bruit numérique digital_noise_strength=1 "
               f"écart-type zone plate {f_brut:.1f} -> "
               f"{f_noi:.1f}, écart R/B {rb_brut:.1f} -> "
               f"{rb_noi:.1f} (noise RGB temporel, distinct du "
               f"grain pellicule mono)",
               "yourcut.color_update")

        # 246 Grain cinématographique : revérification séparée
        # (mono, mesure propre à cette vague, pas celle de 691
        # vague 25) : écart-type relevé, R/B quasi stable.
        gra = couleur_rendue({"film_grain_strength": 0.8,
                              "film_grain_mode": "mono"})
        f_gra = std_zone(gra, 320, 600, 20, 100)
        rb_gra = rb_zone(gra, 320, 600, 20, 100)
        print("grain std/rb", round(f_gra, 1), round(rb_gra, 1),
              flush=True)
        preuve(246, f_gra > f_brut + 8 and rb_gra < rb_noi,
               f"grain cinématographique film_grain_strength="
               f"0.8 mono revérifié séparément écart-type zone "
               f"plate {f_brut:.1f} -> {f_gra:.1f}, écart R/B "
               f"{rb_gra:.1f} < bruit numérique {rb_noi:.1f} "
               f"(grain luma seul)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("mosaique trop forte",
                 {"mosaic_strength": 2.0}),
                ("directionnel negatif",
                 {"directional_blur_strength": -1.0}),
                ("angle trop grand",
                 {"directional_blur_strength": 0.5,
                  "directional_blur_angle_deg": 120}),
                ("radial trop fort",
                 {"radial_blur_strength": 2.0}),
                ("denoise negatif",
                 {"video_denoise_strength": -1.0}),
                ("bruit trop fort",
                 {"digital_noise_strength": 5.0})):
            args = {"project_id": pid,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague30-neg-{nom}",
                    **extra}
            code, payload = h.call("color_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidate tentée non promue, dite telle quelle.
        preuve(242, False,
               "Flou de mouvement non promu ce lot : aucun "
               "branchement pixel-motion ce lot, "
               "revérification séparée requise avant promotion",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 30,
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
