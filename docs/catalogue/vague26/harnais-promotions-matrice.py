#!/usr/bin/env python3
"""Vague 26 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 26 : style de texte borné dans text_update
(400 letter_spacing_px 0..40, 402 text_align left/center/right,
403 text_color palette fermée white/royal_blue/yellow/red/black,
405 stroke_width_px 0..12, 406 shadow_depth_px 0..12, 408
glow_strength 0..1 ; rendu ASS par titre BorderStyle 1, aucune
couleur/style libre). Promotions sur outils existants : 646
amélioration de la netteté (effet sharpen unsharp, pas une IA),
651 réduction du bruit (temporal_denoise + chroma_denoise,
filtres classiques déclarés, pas un modèle IA). Candidates
tentées non prouvées dites telles quelles : 401 espacement des
lignes (ASS sans line-height par titre), 404 dégradés de texte,
407 reflets. Chaque assertion exécute la fonctionnalité réelle
via la CLI locale (même serveur que le MCP, approbations hash
exact, projets jetables, médias synthétiques réels) et mesure
les pixels rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague26/harnais-promotions-matrice.py \
            --out docs/catalogue/vague26/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 26, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague26-"))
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
                    "idempotency_key": f"vague26-{nom}"}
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
                "summary_fr": f"vague26 {tool}"})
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
                    f"vague26-{tool}-{compteur_plan[0]}"}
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

        # Fond gris moyen uni + titre BONJOUR centre.
        ppm = root / "fond.ppm"
        ppm.write_bytes(b"P6\n640 360\n255\n"
                        + bytes((70, 70, 70)) * (W * H))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))
        pid = creer_projet("Vague26 principal")
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload

        def poser_titre(extra):
            params = {"text_id": "titre_1", "track_id": "V1",
                      "start_ms": 0, "end_ms": 2000,
                      "text": "BONJOUR", "position": "center",
                      **extra}
            business = {"action": "set", **params}
            return plan("text_update", business,
                        [{"op": "text.set", "params": params}])

        def titre_rendu(extra):
            code, payload = poser_titre(extra)
            assert code == 0, (extra, payload)
            return frame(render_fichier())

        # Référence stylée neutre (couleur blanche explicite).
        ref = titre_rendu({"text_color": "white"})
        bbox_ref = ink_bbox(ref)
        print("bbox ref", bbox_ref, flush=True)
        assert bbox_ref

        # 400 espacement des lettres.
        data = titre_rendu({"letter_spacing_px": 30})
        bbox = ink_bbox(data)
        preuve(400, bbox and (bbox[1] - bbox[0])
               > (bbox_ref[1] - bbox_ref[0]) + 80,
               f"espacement des lettres letter_spacing_px=30 "
               f"largeur d'encre rendue {bbox[1] - bbox[0]} px vs "
               f"sans espacement {bbox_ref[1] - bbox_ref[0]} px "
               f"(ASS Spacing par titre, 0..40 borné)",
               "yourcut.text_update")

        # 402 alignement gauche/droite.
        gauche = ink_bbox(titre_rendu({"text_align": "left"}))
        droite = ink_bbox(titre_rendu({"text_align": "right"}))
        preuve(402, gauche and droite and gauche[0] < 90
               and droite[1] > W - 90
               and bbox_ref[0] > 150,
               f"alignement text_align=left encre x_min={gauche[0]}, "
               f"right x_max={droite[1]}, centre x_min="
               f"{bbox_ref[0]} sur {W} px (ancre ASS 4/5/6)",
               "yourcut.text_update")

        # 403 couleur jaune vs blanc.
        jaune = titre_rendu({"text_color": "yellow"})
        n_jaune = count_pred(
            jaune, lambda r, g, b: r > 170 and g > 140 and b < 110)
        n_jaune_ref = count_pred(
            ref, lambda r, g, b: r > 170 and g > 140 and b < 110)
        preuve(403, n_jaune > 400 and n_jaune_ref < 50,
               f"couleur du texte text_color=yellow pixels jaunes "
               f"rendus {n_jaune} vs blanc {n_jaune_ref} (palette "
               f"fermée white/royal_blue/yellow/red/black)",
               "yourcut.text_update")

        # 405 contours : contour noir épais autour du blanc.
        contour = titre_rendu({"stroke_width_px": 10})
        n_noir = count_pred(contour,
                            lambda r, g, b: r < 35 and g < 35
                            and b < 35)
        n_noir_ref = count_pred(ref,
                                lambda r, g, b: r < 35 and g < 35
                                and b < 35)
        preuve(405, n_noir > n_noir_ref + 800,
               f"contours stroke_width_px=10 pixels noirs rendus "
               f"{n_noir} vs sans contour {n_noir_ref} (ASS Outline "
               f"BorderStyle 1, 0..12 borné)",
               "yourcut.text_update")

        # 406 ombres portées.
        ombre = titre_rendu({"shadow_depth_px": 12})
        n_ombre = count_pred(ombre,
                             lambda r, g, b: r < 40 and g < 40
                             and b < 40)
        preuve(406, n_ombre > n_noir_ref + 300,
               f"ombres portées shadow_depth_px=12 pixels sombres "
               f"rendus {n_ombre} vs sans ombre {n_noir_ref} (ASS "
               f"Shadow, 0..12 borné)",
               "yourcut.text_update")

        # 408 effets lumineux (halo jaune flouté).
        halo = titre_rendu({"text_color": "yellow",
                            "glow_strength": 1.0})
        n_halo = count_pred(
            halo, lambda r, g, b: r > 110 and g > 90 and b < 90)
        preuve(408, n_halo > n_jaune + 300,
               f"effets lumineux glow_strength=1 jaune pixels "
               f"lumineux rendus {n_halo} vs jaune sans halo "
               f"{n_jaune} (contour coloré + flou ASS bornés)",
               "yourcut.text_update")

        # Relecture text_list du style posé.
        code, payload = h.call("text_list",
                               {"project_id": pid})
        textes = (payload.get("texts") or
                  (payload.get("result") or {}).get("texts") or [])
        print("text_list", code, json.dumps(textes)[:300],
              flush=True)

        # 646 netteté + 651 débruitage sur clip bruité à damier.
        ppm2 = root / "damier.ppm"
        body = bytearray()
        import random
        rng = random.Random(26)
        for y in range(H):
            for x in range(W):
                # Gauche damier (netteté), droite plat bruité
                # (débruitage mesuré sans contraste de motif).
                base = ((200 if (x // 16 + y // 16) % 2 else 60)
                        if x < W // 2 else 128)
                n = rng.randint(-45, 45)
                body += bytes((max(0, min(255, base + n)),
                               max(0, min(255, base - n)),
                               max(0, min(255, base + n // 2))))
        ppm2.write_bytes(b"P6\n640 360\n255\n" + bytes(body))
        clip2 = root / "clip2.mp4"
        ff("-loop", "1", "-i", str(ppm2),
           "-f", "lavfi", "-i",
           "sine=frequency=330:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip2))
        pid2 = creer_projet("Vague26 bruit")
        h.project_id = pid2
        video2 = h.import_asset(clip2)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video2, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload

        def energie(data):
            total = 0
            for y in range(20, H - 20, 2):
                for x in range(20, W - 20, 2):
                    total += abs(px(data, x, y)[0]
                                 - px(data, x + 1, y)[0])
            return total

        def std_zone(data):
            vals = [px(data, x, y)[0]
                    for y in range(40, 320)
                    for x in range(360, 600)]
            mean = sum(vals) / len(vals)
            return round(math.sqrt(
                sum((v - mean) ** 2 for v in vals) / len(vals)), 2)

        brut = frame(render_fichier())
        e_brut, s_brut = energie(brut), std_zone(brut)

        def effet(kind, extra, outil="effect_add"):
            params = {"effect_id": f"fx-{kind}",
                      "clip_id": "clip_1",
                      "effect_kind": kind, "intensity": 0.8,
                      **extra}
            business = dict(params)
            ops = [{"op": "effect.add", "params": params}]
            return plan(outil, business, ops)

        code, payload = effet("sharpen",
                              {"sharpen_amount": 2.0})
        assert code == 0, payload
        net = frame(render_fichier())
        preuve(646, energie(net) > e_brut * 1.15,
               f"amélioration de la netteté effet sharpen "
               f"sharpen_amount=2 énergie de gradient rendue "
               f"{energie(net)} vs brut {e_brut} (unsharp "
               f"classique, pas une IA)",
               "yourcut.effect_add")
        # Retirer sharpen, poser débruitage couleur.
        ops = [{"op": "effect.remove",
                "params": {"effect_id": "fx-sharpen"}}]
        code, payload = plan("timeline_apply_operations",
                             {"operations": ops}, ops)
        assert code == 0, payload
        params = {"effect_id": "color-clip_1",
                  "clip_id": "clip_1", "intensity": 0.5,
                  "temporal_denoise": 1.0, "chroma_denoise": 1.0}
        ops = [{"op": "effect.add", "params": {
            **params, "effect_kind": "color"}}]
        code, payload = plan("color_update", params, ops)
        assert code == 0, payload
        propre = frame(render_fichier())
        preuve(651, std_zone(propre) < s_brut - 2,
               f"réduction du bruit temporal_denoise=1 + "
               f"chroma_denoise=1 écart-type zone rendue "
               f"{std_zone(propre)} vs brut bruité {s_brut} "
               f"(filtres classiques tmix/chromanr déclarés, pas "
               f"un modèle IA)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("espacement >40", {"letter_spacing_px": 99}),
                ("alignement libre", {"text_align": "justifie"}),
                ("couleur libre", {"text_color": "#FF00FF"}),
                ("contour >12", {"stroke_width_px": 50}),
                ("ombre >12", {"shadow_depth_px": 50}),
                ("halo >1", {"glow_strength": 2}),
                ("style libre", {"text_style": "gras-rouge"})):
            args = {"project_id": pid, "action": "set",
                    "text_id": "titre_1", "track_id": "V1",
                    "start_ms": 0, "end_ms": 2000,
                    "text": "BONJOUR",
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague26-neg-{nom}",
                    **extra}
            code, payload = h.call("text_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non prouvées, dites telles quelles.
        preuve(401, False,
               "espacement des lignes non promu : ASS/libass sans "
               "line-height par titre branché, pas de faux "
               "espacement",
               "yourcut.text_update")
        preuve(404, False,
               "dégradés de texte non promus : aucun remplissage "
               "dégradé ASS branché (couleur unie palette fermée "
               "seulement)",
               "yourcut.text_update")
        preuve(407, False,
               "reflets de texte non promus : aucune réflexion "
               "miroir du titre branchée au rendu",
               "yourcut.text_update")

        bilan = {
            "date": "2026-12-23", "vague": 26,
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