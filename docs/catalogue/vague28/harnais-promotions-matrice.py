#!/usr/bin/env python3
"""Vague 28 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 28 : espacement des lignes/dégradés/reflets
bornés dans text_update (401 line_spacing_px 0..80, 404
text_gradient enum fermé, 407 reflection_strength 0..1 ; rendu
ASS), halation et bloom cinématographique bornés dans
color_update (692 halation_strength, 693 bloom_strength 0..1 ;
geq voisin construit par le moteur). Candidate tentée non
promue dite telle quelle : 252 Bloom (ligne EffectCraft
distincte, même capacité que 693, à revérifier séparément).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure les
pixels rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague28/harnais-promotions-matrice.py \
            --out docs/catalogue/vague28/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 28, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague28-"))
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
                    "idempotency_key": f"vague28-{nom}"}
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
                "summary_fr": f"vague28 {tool}"})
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
                    f"vague28-{tool}-{compteur_plan[0]}"}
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


        # Fond gris moyen uni + titre centre.
        ppm = root / "fond.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n"
                        + bytes((70, 70, 70)) * (W * H))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague28 principal")
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload

        def poser_titre(extra, texte="BONJOUR"):
            params = {"text_id": "titre_1", "track_id": "V1",
                      "start_ms": 0, "end_ms": 2000,
                      "text": texte, "position": "center",
                      **extra}
            business = {"action": "set", **params}
            return plan("text_update", business,
                        [{"op": "text.set", "params": params}])

        def titre_rendu(extra, texte="BONJOUR"):
            code, payload = poser_titre(extra, texte)
            assert code == 0, (extra, payload)
            return frame(render_fichier())

        # 401 espacement des lignes : 10 vs 60 px, hauteur d'encre
        # d'un titre deux lignes à taille 48.
        serre = ink_bbox(titre_rendu(
            {"font_size_px": 48, "line_spacing_px": 10},
            "BONJOUR\nMONDE"))
        large = ink_bbox(titre_rendu(
            {"font_size_px": 48, "line_spacing_px": 60},
            "BONJOUR\nMONDE"))
        print("bbox lignes serre/large", serre, large, flush=True)
        preuve(401, serre and large
               and (large[3] - large[2])
               > (serre[3] - serre[2]) + 30,
               f"espacement des lignes line_spacing_px=60 hauteur "
               f"d'encre {large[3] - large[2]} px vs 10 px "
               f"{serre[3] - serre[2]} px (titre 2 lignes taille "
               f"48, événements ASS par ligne, 0..80)",
               "yourcut.text_update")

        # 404 dégradés de texte : encre gauche bleue, droite
        # violette (royal_violet), mesurées sur tiers d'encre.
        data = titre_rendu({"font_size_px": 64,
                            "text_gradient": "royal_violet"})
        bbox = ink_bbox(data)
        tiers = (bbox[1] - bbox[0]) // 3
        def encre_moyenne(x0, x1):
            pts = [px(data, x, y) for y in range(60, 300)
                   for x in range(x0, x1)
                   if sum(abs(a - 70) for a in px(data, x, y)) > 45]
            return tuple(round(sum(p[i] for p in pts) / len(pts))
                         for i in range(3)), len(pts)
        gauche, ng = encre_moyenne(bbox[0], bbox[0] + tiers)
        droite, nd = encre_moyenne(bbox[1] - tiers, bbox[1] + 1)
        print("degrade gauche/droite", gauche, ng, droite, nd,
              flush=True)
        preuve(404, gauche[2] > gauche[0] + 60
               and droite[0] > gauche[0] + 40
               and droite[2] > droite[1] + 40,
               f"dégradés de texte text_gradient=royal_violet "
               f"encre gauche {gauche} vs droite {droite} "
               f"(couleur ASS par caractère, enum fermé "
               f"off/royal_violet/sunset/gold)",
               "yourcut.text_update")

        # 407 reflets : encre sous le titre (y > 235) avec reflet
        # 0,9 vs sans reflet.
        sans = titre_rendu({"font_size_px": 64})
        avec = titre_rendu({"font_size_px": 64,
                            "reflection_strength": 0.9})
        def encre_basse(d):
            return sum(1 for y in range(235, 340) for x in range(W)
                       if sum(abs(a - 70) for a in px(d, x, y)) > 30)
        bas_sans, bas_avec = encre_basse(sans), encre_basse(avec)
        print("reflet encre basse sans/avec", bas_sans, bas_avec,
              flush=True)
        preuve(407, bas_avec > bas_sans + 400,
               f"reflets reflection_strength=0.9 encre sous le "
               f"titre {bas_avec} px vs sans reflet {bas_sans} px "
               f"(copie retournée frx180 ASS, alpha+flou bornés)",
               "yourcut.text_update")

        # Relecture text_list des champs posés.
        code, payload = h.call("text_list", {"project_id": pid})
        textes = (payload.get("texts") or
                  (payload.get("result") or {}).get("texts") or [])
        print("text_list", code, json.dumps(textes)[:300],
              flush=True)

        # 692 halation / 693 bloom : carré blanc sur fond sombre,
        # pixel voisin du carré (15 px) vs pixel lointain.
        ppm2 = root / "carre.ppm"
        rows = []
        for yy in range(H):
            if 130 <= yy < 230:
                rows.append(bytes((32, 32, 32)) * 270
                            + bytes((255, 255, 255)) * 100
                            + bytes((32, 32, 32)) * 270)
            else:
                rows.append(bytes((32, 32, 32)) * W)
        ppm2.write_bytes(b"P6\n640 360\n255\n" + b"".join(rows))
        clip2 = root / "clip2.mp4"
        ff("-loop", "1", "-i", str(ppm2),
           "-f", "lavfi", "-i",
           "sine=frequency=330:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip2))
        pid2 = creer_projet("Vague28 halation bloom")
        h.project_id = pid2
        video2 = h.import_asset(clip2)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video2, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        brut = frame(render_fichier())
        pres_brut, loin_brut = px(brut, 255, 180), px(brut, 200, 180)

        def couleur_rendue(extra):
            params = {"effect_id": "color-clip_1",
                      "clip_id": "clip_1", "intensity": 0.5,
                      **extra}
            ops = [{"op": "effect.add", "params": {
                **params, "effect_kind": "color"}}]
            code, payload = plan("color_update", params, ops)
            assert code == 0, payload
            return frame(render_fichier())

        hal = couleur_rendue({"halation_strength": 1.0})
        pres_hal, loin_hal = px(hal, 255, 180), px(hal, 200, 180)
        print("halation brut/pres/loin", pres_brut, pres_hal,
              loin_hal, flush=True)
        preuve(692, pres_hal[0] > pres_brut[0] + 20
               and pres_hal[0] > pres_hal[2] + 15
               and abs(loin_hal[0] - loin_brut[0]) < 8,
               f"halation halation_strength=1 pixel voisin du "
               f"carré blanc {pres_brut} -> {pres_hal} (halo "
               f"chaud R>B), lointain {loin_hal} inchangé "
               f"(geq voisin seuil hautes lumières)",
               "yourcut.color_update")

        # Retirer l'effet halation avant le bloom (color_update
        # pose effect.add : même effect_id = refus honnête).
        ops = [{"op": "effect.remove", "params": {
            "effect_id": "color-clip_1"}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        blo = couleur_rendue({"bloom_strength": 1.0})
        pres_blo, loin_blo = px(blo, 255, 180), px(blo, 200, 180)
        print("bloom pres/loin", pres_blo, loin_blo, flush=True)
        preuve(693, pres_blo[0] > pres_brut[0] + 20
               and abs(pres_blo[0] - pres_blo[2]) < 12
               and abs(loin_blo[0] - loin_brut[0]) < 8,
               f"bloom cinématographique bloom_strength=1 pixel "
               f"voisin {pres_brut} -> {pres_blo} (halo neutre), "
               f"lointain {loin_blo} inchangé (geq voisin)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        h.project_id = pid
        for nom, extra in (
                ("espacement negatif", {"line_spacing_px": -5}),
                ("espacement trop grand", {"line_spacing_px": 200}),
                ("degrade libre", {"text_gradient": "rainbow"}),
                ("couleur degrade libre",
                 {"text_gradient": "#FF0000"}),
                ("reflet trop fort", {"reflection_strength": 2.0})):
            args = {"project_id": pid, "action": "set",
                    "text_id": "titre_1", "track_id": "V1",
                    "start_ms": 0, "end_ms": 2000,
                    "text": "BONJOUR",
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague28-neg-{nom}",
                    **extra}
            code, payload = h.call("text_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)
        h.project_id = pid2
        for nom, extra in (
                ("halation trop forte", {"halation_strength": 2.0}),
                ("bloom negatif", {"bloom_strength": -1.0})):
            args = {"project_id": pid2,
                    "effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague28-neg-{nom}",
                    **extra}
            code, payload = h.call("color_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidate tentée non promue, dite telle quelle.
        preuve(252, False,
               "Bloom ligne EffectCraft non promue ce lot : même "
               "capacité que 693 (bloom_strength color_update), "
               "revérification séparée requise avant promotion",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 28,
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
