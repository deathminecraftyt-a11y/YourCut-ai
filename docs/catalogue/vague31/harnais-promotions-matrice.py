#!/usr/bin/env python3
"""Vague 31 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 31 dans color_update (registre gelé 85
dispatch) : 242 flou de mouvement motion_blur_strength 0..1
(tblend), 253 lens flare lens_flare_strength 0..1 (halos geq
chauds axe fixe), 265 glitch glitch_strength 0..1 (tranches
geq + rgbashift), 266 VHS vhs_strength 0..1 (rgbashift +
noise + lignes de balayage), 274 écho visuel
visual_echo_strength 0..1 (lagfun). Candidate tentée non
promue dite telle quelle : 254 effets de lumière (même
capacité halo que 253, revérification séparée requise).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure les
pixels rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague31/harnais-promotions-matrice.py \
            --out docs/catalogue/vague31/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 31, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague31-"))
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
                    "idempotency_key": f"vague31-{nom}"}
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
                "summary_fr": f"vague31 {tool}"})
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
                    f"vague31-{tool}-{compteur_plan[0]}"}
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




        # Scène : haut gauche sombre (lens flare), haut droite
        # gris plat (VHS lignes), couloir sombre milieu avec
        # carré blanc mobile (mouvement/écho), rayures
        # verticales bas (glitch tranches).
        rows = []
        for yy in range(H):
            row = bytearray(bytes((24, 24, 24)) * W)
            def paint(x0, x1, rgb):
                for xx in range(x0, x1):
                    row[xx*3:xx*3+3] = bytes(rgb)
            if yy < 130:
                paint(340, 620, (128, 128, 128))
            if yy >= 280:
                for xx in range(W):
                    v = 255 if (xx // 24) % 2 else 0
                    row[xx*3:xx*3+3] = bytes((v, v, v))
            rows.append(bytes(row))
        ppm = root / "scene.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n" + b"".join(rows))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-filter_complex",
           "[0:v]format=yuv444p,geq="
           "lum='if(between(X,40+240*T,80+240*T)*"
           "between(Y,160,200),255,lum(X,Y))'"
           ":cb='cb(X,Y)':cr='cr(X,Y)',format=yuv420p[v]",
           "-map", "[v]", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague31 effets")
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

        def moy_zone(data, x0, x1, y0, y1, canal=0):
            vals = [px(data, x, y)[canal]
                    for y in range(y0, y1)
                    for x in range(x0, x1)]
            return sum(vals) / len(vals)

        # Carré à t=0,6 : x=184..224, y=160..200. Derrière :
        # x=120..170 (traînée), devant x=260..310 (stable).
        der_b = moy_zone(brut, 130, 182, 165, 195)
        dev_b = moy_zone(brut, 260, 310, 165, 195)
        print("brut derriere/devant", round(der_b,1),
              round(dev_b,1), flush=True)

        # 242 Flou de mouvement : traînée derrière relevée.
        # tblend mélange images successives : étalement
        # mesuré juste devant le bord d'attaque du carré
        # (x 228..258), loin devant/derrière stables.
        mb = couleur_rendue({"motion_blur_strength": 1.0})
        etal_b = moy_zone(brut, 228, 258, 165, 195)
        etal_m = moy_zone(mb, 228, 258, 165, 195)
        loin_m = moy_zone(mb, 300, 340, 165, 195)
        print("motion etalement/loin", round(etal_b,1),
              round(etal_m,1), round(loin_m,1), flush=True)
        preuve(242, etal_m > etal_b + 15 and loin_m < 40
               and moy_zone(mb, 60, 120, 165, 195) < 40,
               f"flou de mouvement motion_blur_strength=1 "
               f"étalement bord d'attaque carré mobile "
               f"{etal_b:.0f} -> {etal_m:.0f} (tblend chaîné "
               f"4 passes), loin devant {loin_m:.0f} stable",
               "yourcut.color_update")

        # 274 Écho visuel : traînée lagfun plus longue/forte.
        ec = couleur_rendue({"visual_echo_strength": 1.0})
        der_e = moy_zone(ec, 60, 170, 165, 195)
        der_eb = moy_zone(brut, 60, 170, 165, 195)
        dev_e = moy_zone(ec, 260, 310, 165, 195)
        print("echo derriere large/devant", round(der_eb,1),
              round(der_e,1), round(dev_e,1), flush=True)
        preuve(274, der_e > der_eb + 20
               and abs(dev_e - dev_b) < 12,
               f"écho visuel visual_echo_strength=1 zone "
               f"derrière large {der_eb:.0f} -> {der_e:.0f} "
               f"(traînée lagfun decay 0.990), devant "
               f"{dev_e:.0f} stable",
               "yourcut.color_update")

        # 253 Lens flare : centre halo (192,126) relevé chaud,
        # coin bas-gauche stable.
        fl = couleur_rendue({"lens_flare_strength": 1.0})
        c_b, c_f = px(brut, 192, 126), px(fl, 192, 126)
        coin_b, coin_f = px(brut, 8, 268), px(fl, 8, 268)
        print("flare centre/coin", c_b, c_f, coin_b, coin_f,
              flush=True)
        preuve(253, c_f[0] > c_b[0] + 40
               and c_f[0] > c_f[2] + 15
               and abs(coin_f[0] - coin_b[0]) < 25,
               f"lens flare lens_flare_strength=1 centre halo "
               f"{c_b} -> {c_f} (chaud R>B, halos geq axe "
               f"diagonal fixe), coin {coin_f} quasi stable",
               "yourcut.color_update")

        # 265 Glitch : dans les rayures bas, une bande de
        # 36 px décalée : écart moyen vs brut relevé, et au
        # moins une bande quasi inchangée.
        gl = couleur_rendue({"glitch_strength": 1.0})
        ecarts = []
        for bande in range(280, 360, 12):
            vals = [abs(px(gl, x, bande + 6)[1]
                        - px(brut, x, bande + 6)[1])
                    for x in range(20, 620)]
            ecarts.append(sum(vals) / len(vals))
        print("glitch ecarts bandes",
              [round(e,1) for e in ecarts], flush=True)
        preuve(265, max(ecarts) > 35 and min(ecarts) < 20,
               f"glitch glitch_strength=1 écarts bandes "
               f"rayures {[round(e) for e in ecarts]} "
               f"(tranches geq décalées + rgbashift, bande "
               f"inchangée présente)",
               "yourcut.color_update")

        # 266 VHS : lignes de balayage (moyenne lignes
        # mod3=0 << autres) + écart R/B zone grise.
        vh = couleur_rendue({"vhs_strength": 1.0})
        def moy_lignes(data, reste):
            vals = [px(data, x, y)[0]
                    for y in range(20, 120) if y % 3 == reste
                    for x in range(360, 600, 2)]
            return sum(vals) / len(vals)
        scan = moy_lignes(vh, 0)
        autres = (moy_lignes(vh, 1) + moy_lignes(vh, 2)) / 2
        rb = [abs(px(vh, x, y)[0] - px(vh, x, y)[2])
              for y in range(290, 350, 2)
              for x in range(20, 620, 2)]
        rb_moy = sum(rb) / len(rb)
        print("vhs scan/autres/rb", round(scan,1),
              round(autres,1), round(rb_moy,1), flush=True)
        preuve(266, scan < 0.82 * autres and rb_moy > 3,
               f"VHS vhs_strength=1 lignes balayage "
               f"{scan:.0f} vs autres {autres:.0f}, écart R/B "
               f"{rb_moy:.1f} (rgbashift + noise + scanlines "
               f"geq)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("mouvement trop fort",
                 {"motion_blur_strength": 2.0}),
                ("flare negatif",
                 {"lens_flare_strength": -1.0}),
                ("glitch trop fort", {"glitch_strength": 5.0}),
                ("vhs negatif", {"vhs_strength": -1.0}),
                ("echo trop fort",
                 {"visual_echo_strength": 2.0})):
            args = {"project_id": pid,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague31-neg-{nom}",
                    **extra}
            code, payload = h.call("color_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        preuve(254, False,
               "Effets de lumière non promu ce lot : même "
               "capacité halo que lens flare 253, "
               "revérification séparée requise avant promotion",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 31,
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
