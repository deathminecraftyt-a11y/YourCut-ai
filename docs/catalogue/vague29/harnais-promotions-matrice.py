#!/usr/bin/env python3
"""Vague 29 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 29 dans color_update (registre gelé 85
dispatch) : 248 distorsion distortion_strength -1..1
(lenscorrection), 249 aberration chromatique
chromatic_aberration_strength 0..1 (rgbashift), 251 Glow
effect_glow_strength 0..1 (halo geq seuil 80), 268
pixelisation pixelate_strength 0..1 (geq par bloc), plus
revérification séparée 252 Bloom (bloom_strength, scène et
mesure propres à cette vague). Candidate tentée non promue
dite telle quelle : 269 Mosaïque (même capacité bloc que 268,
revérification séparée requise). Chaque assertion exécute la
fonctionnalité réelle via la CLI locale (même serveur que le
MCP, approbations hash exact, projets jetables, médias
synthétiques réels) et mesure les pixels rendus. Aucune
promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague29/harnais-promotions-matrice.py \
            --out docs/catalogue/vague29/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 29, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague29-"))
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
                    "idempotency_key": f"vague29-{nom}"}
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
                "summary_fr": f"vague29 {tool}"})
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
                    f"vague29-{tool}-{compteur_plan[0]}"}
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



        # Scène synthétique unique : fond sombre, carré blanc
        # central (glow/bloom), bande verticale blanche à gauche
        # (distorsion/aberration), damier 8 px en bas
        # (pixelisation).
        rows = []
        for yy in range(H):
            row = bytearray(bytes((32, 32, 32)) * W)
            def paint(x0, x1, rgb):
                for xx in range(x0, x1):
                    row[xx*3:xx*3+3] = bytes(rgb)
            paint(60, 72, (255, 255, 255))
            if 130 <= yy < 230:
                paint(270, 370, (255, 255, 255))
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
        pid = creer_projet("Vague29 effets")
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

        pres_brut, loin_brut = px(brut, 255, 180), px(brut, 200, 180)

        # 251 Glow : halo doux seuil 80, voisin du carré relevé,
        # lointain stable.
        glo = couleur_rendue({"effect_glow_strength": 1.0})
        pres, loin = px(glo, 255, 180), px(glo, 200, 180)
        print("glow brut/pres/loin", pres_brut, pres, loin,
              flush=True)
        preuve(251, pres[0] > pres_brut[0] + 20
               and abs(loin[0] - loin_brut[0]) < 8,
               f"Glow effect_glow_strength=1 pixel voisin du "
               f"carré blanc {pres_brut} -> {pres}, lointain "
               f"{loin} inchangé (halo geq seuil 80, distinct "
               f"du bloom seuil 150)",
               "yourcut.color_update")

        # 252 Bloom : revérification séparée (force 0,8, mesure
        # propre à cette vague, pas celle de 693 vague 28).
        blo = couleur_rendue({"bloom_strength": 0.8})
        pres, loin = px(blo, 255, 180), px(blo, 200, 180)
        print("bloom252 brut/pres/loin", pres_brut, pres, loin,
              flush=True)
        preuve(252, pres[0] > pres_brut[0] + 15
               and abs(pres[0] - pres[2]) < 12
               and abs(loin[0] - loin_brut[0]) < 8,
               f"Bloom bloom_strength=0.8 revérifié séparément "
               f"pixel voisin {pres_brut} -> {pres} (halo "
               f"neutre), lointain {loin} inchangé",
               "yourcut.color_update")

        # 249 Aberration chromatique : franges R/B opposées aux
        # bords de la bande verticale blanche (y=60).
        abe = couleur_rendue(
            {"chromatic_aberration_strength": 1.0})
        gauche, droite = px(abe, 52, 60), px(abe, 80, 60)
        gauche_b, droite_b = px(brut, 52, 60), px(brut, 80, 60)
        print("aberration gauche/droite", gauche_b, gauche,
              droite_b, droite, flush=True)
        preuve(249, abs(gauche[0] - gauche[2]) > 40
               and abs(droite[0] - droite[2]) > 40
               and (gauche[0] - gauche[2])
               * (droite[0] - droite[2]) < 0,
               f"aberration chromatique "
               f"chromatic_aberration_strength=1 frange gauche "
               f"{gauche} vs droite {droite} (R/B opposés, "
               f"rgbashift 12 px), brut {gauche_b}/{droite_b}",
               "yourcut.color_update")

        # 248 Distorsion : centroïde de la bande verticale
        # (y=60, x 20..140) déplacé vs brut.
        def centroide(data):
            pts = [x for x in range(20, 140)
                   if px(data, x, 60)[0] > 150]
            return (sum(pts) / len(pts), len(pts)) if pts else (0, 0)
        dis = couleur_rendue({"distortion_strength": 1.0})
        c_brut, c_dis = centroide(brut), centroide(dis)
        print("distorsion centroides", c_brut, c_dis, flush=True)
        preuve(248, abs(c_dis[0] - c_brut[0]) > 3,
               f"distorsion distortion_strength=1 centroïde "
               f"bande verticale x={c_brut[0]:.1f} -> "
               f"{c_dis[0]:.1f} px (lenscorrection k1 borné, "
               f"centre fixe)",
               "yourcut.color_update")

        # 268 Pixelisation : transitions du damier (y=324)
        # effondrées, blocs uniformes.
        def transitions(data, y=324):
            vals = [px(data, x, y)[0] > 128 for x in range(W)]
            return sum(1 for a, b in zip(vals, vals[1:]) if a != b)
        pix = couleur_rendue({"pixelate_strength": 1.0})
        t_brut, t_pix = transitions(brut), transitions(pix)
        print("pixelisation transitions", t_brut, t_pix,
              flush=True)
        preuve(268, t_pix < t_brut // 2 and t_pix > 0,
               f"pixelisation pixelate_strength=1 transitions "
               f"damier {t_brut} -> {t_pix} (blocs geq 24 px, "
               f"dimensions exactes)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("distorsion trop forte",
                 {"distortion_strength": 2.0}),
                ("aberration negative",
                 {"chromatic_aberration_strength": -1.0}),
                ("glow trop fort",
                 {"effect_glow_strength": 2.0}),
                ("pixelisation trop forte",
                 {"pixelate_strength": 5.0})):
            args = {"project_id": pid,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague29-neg-{nom}",
                    **extra}
            code, payload = h.call("color_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidate tentée non promue, dite telle quelle.
        preuve(269, False,
               "Mosaïque non promue ce lot : même capacité "
               "bloc que 268 (pixelate_strength color_update), "
               "revérification séparée requise avant promotion",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 29,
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
