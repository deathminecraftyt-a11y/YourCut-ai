#!/usr/bin/env python3
"""Vague 34 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 34 dans color_update (registre gelé 85
dispatch) : 256 fumée smoke_strength, 257 feu fire_strength,
261 brouillard fog_strength, 262 éclairs lightning_strength,
263 ondulations ripples_strength, 264 déformation liquide
liquid_strength (tous 0..1, motifs déterministes bornés,
aucune simulation physique prétendue). Chaque assertion
exécute la fonctionnalité réelle via la CLI locale (même
serveur que le MCP, approbations hash exact, projets
jetables, médias synthétiques réels) et mesure les pixels
rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague34/harnais-promotions-matrice.py \
            --out docs/catalogue/vague34/preuves-promotions.json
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague34-"))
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
                    "idempotency_key": f"vague34-{nom}"}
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
                "summary_fr": f"vague34 {tool}"})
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
                    f"vague34-{tool}-{compteur_plan[0]}"}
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
        pid = creer_projet("Vague34 effets")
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

        # 256 Fumée : volutes grises neutres larges, moyenne
        # relevée, modulation colonnes, dérive temporelle.
        sm, sm2 = couleur_rendue({"smoke_strength": 1.0})
        moy_sm = moy_zone(sm, 0, W, 0, H)
        neutre_sm = abs(moy_zone(sm, 0, W, 0, H, 0)
                        - moy_zone(sm, 0, W, 0, H, 2))
        cols = [moy_zone(sm, x, x + 8, 0, H)
                for x in range(0, W, 8)]
        ecart_cols = max(cols) - min(cols)
        gris = lambda r, g, b: r > 60
        d_sm = diff_masque(sm, sm2, gris)
        print("fumee moy/neutre/cols/diff", round(moy_sm, 1),
              round(neutre_sm, 1), round(ecart_cols, 1), d_sm,
              flush=True)
        preuve(256, moy_sm > 40 and neutre_sm < 12
               and ecart_cols > 8 and d_sm > 300,
               f"fumée smoke_strength=1 moyenne {moy_sm:.0f} "
               f"(brut 24), neutre |R-B| {neutre_sm:.0f}, "
               f"modulation colonnes {ecart_cols:.0f}, dérive "
               f"masque {d_sm} px (volutes geq lentes, motif "
               f"déterministe sans simulation physique)",
               "yourcut.color_update")

        # 257 Feu : flammes orangées bas >> haut, R>>B en bas.
        fi, fi2 = couleur_rendue({"fire_strength": 1.0})
        bas_r = moy_zone(fi, 0, W, 300, 360, 0)
        haut_r = moy_zone(fi, 0, W, 0, 60, 0)
        chaud = bas_r - moy_zone(fi, 0, W, 300, 360, 2)
        orange = lambda r, g, b: r > 120 and r > b + 50
        d_fi = diff_masque(fi, fi2, orange)
        print("feu bas/haut/chaud/diff", round(bas_r, 1),
              round(haut_r, 1), round(chaud, 1), d_fi,
              flush=True)
        preuve(257, bas_r > haut_r + 60 and chaud > 40
               and d_fi > 200,
               f"feu fire_strength=1 bas R {bas_r:.0f} vs haut "
               f"{haut_r:.0f}, chaud R-B bas {chaud:.0f}, "
               f"vacillement masque {d_fi} px (flammes geq, "
               f"motif déterministe)",
               "yourcut.color_update")

        # 261 Brouillard : voile pâle neutre, bas > haut,
        # quasi uniforme horizontalement (≠ fumée modulée).
        fo, _ = couleur_rendue({"fog_strength": 1.0})
        moy_fo = moy_zone(fo, 0, W, 0, H)
        bas_fo = moy_zone(fo, 0, W, 300, 360)
        haut_fo = moy_zone(fo, 0, W, 0, 60)
        cols_fo = [moy_zone(fo, x, x + 8, 0, H)
                   for x in range(0, W, 8)]
        ecart_fo = max(cols_fo) - min(cols_fo)
        neutre_fo = abs(moy_zone(fo, 0, W, 0, H, 0)
                        - moy_zone(fo, 0, W, 0, H, 2))
        print("brouillard moy/bas/haut/cols/neutre",
              round(moy_fo, 1), round(bas_fo, 1),
              round(haut_fo, 1), round(ecart_fo, 1),
              round(neutre_fo, 1), flush=True)
        preuve(261, moy_fo > 70 and bas_fo > haut_fo + 20
               and ecart_fo < 12 and neutre_fo < 12,
               f"brouillard fog_strength=1 moyenne {moy_fo:.0f}, "
               f"bas {bas_fo:.0f} vs haut {haut_fo:.0f}, "
               f"uniformité colonnes {ecart_fo:.0f}, neutre "
               f"|R-B| {neutre_fo:.0f} (voile geq)",
               "yourcut.color_update")

        # 262 Éclairs : bolt étroit très clair clignotant
        # (présent à 0,6 s, éteint à 1,2 s par la porte N).
        li, li2 = couleur_rendue({"lightning_strength": 1.0})
        eclat = lambda r, g, b: r > 180
        n_li = compte(li, eclat)
        n_li2 = compte(li2, eclat)
        cols_li = len({x for y in range(H) for x in range(W)
                       if eclat(*px(li, x, y))})
        print("eclairs n/n2/cols", n_li, n_li2, cols_li,
              flush=True)
        preuve(262, 200 < n_li < 6000 and cols_li < 160
               and n_li2 < n_li // 4,
               f"éclairs lightning_strength=1 bolt {n_li} px "
               f"très clairs sur {cols_li} colonnes à 0,6 s, "
               f"{n_li2} px à 1,2 s (clignotement geq "
               f"déterministe)",
               "yourcut.color_update")

        # Scène damier pour les déplacements 263/264.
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
        pid2 = creer_projet("Vague34 damier")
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

        def fraction_diff(a, b, seuil=60):
            n = sum(1 for y in range(H) for x in range(W)
                    if abs(px(a, x, y)[0] - px(b, x, y)[0])
                    > seuil)
            return n, n / (W * H)

        # 263 Ondulations : déplacement radial sinusoïdal du
        # damier, différent du brut et mobile dans le temps.
        ri, ri2 = couleur_rendue({"ripples_strength": 1.0})
        n_ri, f_ri = fraction_diff(ri, brut2)
        n_ri_t, f_ri_t = fraction_diff(ri, ri2)
        print("ondulations diff/temps", n_ri, round(f_ri, 3),
              n_ri_t, round(f_ri_t, 3), flush=True)
        preuve(263, f_ri > 0.03 and f_ri_t > 0.01,
               f"ondulations ripples_strength=1 damier déplacé "
               f"{n_ri} px ({f_ri:.1%}) vs brut, évolution "
               f"{n_ri_t} px ({f_ri_t:.1%}) entre 0,6/1,2 s "
               f"(déplacement radial geq déterministe)",
               "yourcut.color_update")

        # 264 Déformation liquide : déplacement bi-axial plus
        # ample du damier, mobile dans le temps.
        lq, lq2 = couleur_rendue({"liquid_strength": 1.0})
        n_lq, f_lq = fraction_diff(lq, brut2)
        n_lq_t, f_lq_t = fraction_diff(lq, lq2)
        print("liquide diff/temps", n_lq, round(f_lq, 3),
              n_lq_t, round(f_lq_t, 3), flush=True)
        preuve(264, f_lq > 0.05 and f_lq_t > 0.01,
               f"déformation liquide liquid_strength=1 damier "
               f"déplacé {n_lq} px ({f_lq:.1%}) vs brut, "
               f"évolution {n_lq_t} px ({f_lq_t:.1%}) entre "
               f"0,6/1,2 s (déplacement geq bi-axial "
               f"déterministe, sans simulation physique)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("fumee trop forte", {"smoke_strength": 2.0}),
                ("feu negatif", {"fire_strength": -1.0}),
                ("brouillard trop fort", {"fog_strength": 5.0}),
                ("eclairs negatifs",
                 {"lightning_strength": -1.0}),
                ("ondulations trop fortes",
                 {"ripples_strength": 2.0}),
                ("liquide negatif", {"liquid_strength": -0.5})):
            args = {"project_id": h.project_id,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague34-neg-{nom}",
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
