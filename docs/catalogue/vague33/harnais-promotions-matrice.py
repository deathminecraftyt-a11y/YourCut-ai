#!/usr/bin/env python3
"""Vague 33 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 33 dans color_update (registre gelé 85
dispatch) : 254 effets de lumière light_effects_strength 0..1
(rayons geq verticaux chauds depuis le haut, distincts des
halos lens flare 253), 255 particules particles_strength 0..1
(poussière geq lente), 258 étincelles sparks_strength 0..1
(points orangés geq montants), 259 pluie rain_strength 0..1
(stries diagonales geq segmentées), 260 neige
snow_strength 0..1 (flocons blancs geq larges tombants).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure les
pixels rendus sur deux images (mouvement). Aucune promotion
n'est faite par ce script.

Usage : python3 docs/catalogue/vague33/harnais-promotions-matrice.py \
            --out docs/catalogue/vague33/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 33, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague33-"))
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
                    "idempotency_key": f"vague33-{nom}"}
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
                "summary_fr": f"vague33 {tool}"})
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
                    f"vague33-{tool}-{compteur_plan[0]}"}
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




        # Scène sombre uniforme (24) : tout pixel clair vient
        # de l'effet mesuré.
        ppm = root / "scene.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n"
                        + bytes((24, 24, 24)) * (W * H))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague33 effets")
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        brut_path = render_fichier()
        brut = frame(brut_path, 0.6)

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

        def compte(data, pred):
            return sum(1 for y in range(H) for x in range(W)
                       if pred(*px(data, x, y)))

        def diff_masque(a, b, pred):
            return sum(1 for y in range(H) for x in range(W)
                       if pred(*px(a, x, y))
                       != pred(*px(b, x, y)))

        clair = lambda r, g, b: r > 110
        brut_clair = compte(brut, clair)
        print("brut clair", brut_clair, flush=True)

        # 254 Effets de lumière : rayons chauds depuis le
        # haut, haut >> bas, colonnes modulées (variance des
        # moyennes de colonnes en haut), distinct du halo
        # lens flare (disques diagonaux).
        li, _ = couleur_rendue({"light_effects_strength": 1.0})
        haut = moy_zone(li, 0, W, 0, 60)
        bas = moy_zone(li, 0, W, 300, 360)
        cols = [moy_zone(li, x, x + 8, 0, 60)
                for x in range(0, W, 8)]
        ecart_cols = max(cols) - min(cols)
        chaud = moy_zone(li, 0, W, 0, 60, 0) \
            - moy_zone(li, 0, W, 0, 60, 2)
        print("lumiere haut/bas/cols/chaud", round(haut, 1),
              round(bas, 1), round(ecart_cols, 1),
              round(chaud, 1), flush=True)
        preuve(254, haut > bas + 25 and ecart_cols > 30
               and chaud > 5,
               f"effets de lumière light_effects_strength=1 "
               f"rayons haut {haut:.0f} vs bas {bas:.0f}, "
               f"modulation colonnes {ecart_cols:.0f}, "
               f"chaud R-B {chaud:.0f} (rayons geq verticaux, "
               f"distinct halos lens flare 253)",
               "yourcut.color_update")

        # 255 Particules : poussière claire éparse qui dérive
        # lentement (masque différent entre 0,6 s et 1,2 s).
        pa, pa2 = couleur_rendue({"particles_strength": 1.0})
        n_pa = compte(pa, clair)
        d_pa = diff_masque(pa, pa2, clair)
        print("particules n/diff", n_pa, d_pa, flush=True)
        preuve(255, 300 < n_pa < 20000 and d_pa > 100,
               f"particules particles_strength=1 poussière "
               f"{n_pa} px clairs épars, dérive masque "
               f"{d_pa} px entre 0,6 s et 1,2 s (geq lent)",
               "yourcut.color_update")

        # 258 Étincelles : points orangés (R fort, B faible)
        # montants rapides.
        sp, sp2 = couleur_rendue({"sparks_strength": 1.0})
        orange = lambda r, g, b: r > 140 and r > b + 60
        n_sp = compte(sp, orange)
        d_sp = diff_masque(sp, sp2, orange)
        print("etincelles n/diff", n_sp, d_sp, flush=True)
        preuve(258, n_sp > 150 and d_sp > 100,
               f"étincelles sparks_strength=1 {n_sp} px "
               f"orangés R>>B, montée masque {d_sp} px entre "
               f"0,6 s et 1,2 s (geq montant rapide)",
               "yourcut.color_update")

        # 259 Pluie : stries diagonales bleu-gris segmentées
        # tombantes (B >= R sur les stries, masque mobile).
        ra, ra2 = couleur_rendue({"rain_strength": 1.0})
        strie = lambda r, g, b: r > 110 and b >= r
        n_ra = compte(ra, strie)
        d_ra = diff_masque(ra, ra2, strie)
        print("pluie n/diff", n_ra, d_ra, flush=True)
        preuve(259, n_ra > 1000 and d_ra > 500,
               f"pluie rain_strength=1 {n_ra} px de stries "
               f"diagonales B>=R, chute masque {d_ra} px "
               f"entre 0,6 s et 1,2 s (geq segmenté)",
               "yourcut.color_update")

        # 260 Neige : flocons blancs neutres larges tombants
        # (plus de surface claire que les étincelles, neutre).
        sn, sn2 = couleur_rendue({"snow_strength": 1.0})
        blanc = lambda r, g, b: r > 150 and abs(r - b) < 25
        n_sn = compte(sn, blanc)
        d_sn = diff_masque(sn, sn2, blanc)
        print("neige n/diff", n_sn, d_sn, flush=True)
        preuve(260, n_sn > 1500 and d_sn > 300,
               f"neige snow_strength=1 {n_sn} px de flocons "
               f"blancs neutres larges, chute masque {d_sn} "
               f"px entre 0,6 s et 1,2 s (geq tombant)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("lumiere trop forte",
                 {"light_effects_strength": 2.0}),
                ("particules negatives",
                 {"particles_strength": -1.0}),
                ("etincelles trop fortes",
                 {"sparks_strength": 5.0}),
                ("pluie negative", {"rain_strength": -1.0}),
                ("neige trop forte", {"snow_strength": 2.0})):
            args = {"project_id": pid,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague33-neg-{nom}",
                    **extra}
            code, payload = h.call("color_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        bilan = {
            "date": "2026-12-23", "vague": 33,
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
