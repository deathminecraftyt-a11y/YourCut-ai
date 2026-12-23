#!/usr/bin/env python3
"""Vague 27 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 27 : police/taille/graisse bornées dans
text_update (396 font_family sans/serif/mono, 398 font_size_px
12..160, 399 font_weight normal/bold ; rendu ASS par titre,
aucune police/chemin libre). Promotion sur outil existant : 474
corrections sélectives (selective_range reds + selective_cyan
color_update, selectivecolor FFmpeg). Candidates tentées non
prouvées dites telles quelles : 420 préréglages texte
personnalisés, 491 synchronisation audio-vidéo automatique.
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure les
pixels rendus. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague27/harnais-promotions-matrice.py \
            --out docs/catalogue/vague27/preuves-promotions.json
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague27-"))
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
                    "idempotency_key": f"vague27-{nom}"}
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
                "summary_fr": f"vague27 {tool}"})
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
                    f"vague27-{tool}-{compteur_plan[0]}"}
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
        pid = creer_projet("Vague27 principal")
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

        # 396 polices : serif vs mono, encre mesurée différente.
        serif = ink_bbox(titre_rendu({"font_family": "serif",
                                      "font_size_px": 64}))
        mono = ink_bbox(titre_rendu({"font_family": "mono",
                                     "font_size_px": 64}))
        print("bbox serif/mono", serif, mono, flush=True)
        preuve(396, serif and mono
               and abs((mono[1] - mono[0])
                       - (serif[1] - serif[0])) > 40,
               f"choisir les polices font_family=serif largeur "
               f"d'encre {serif[1] - serif[0]} px vs mono "
               f"{mono[1] - mono[0]} px à taille 64 (enum fermé "
               f"sans/serif/mono, familles réelles DejaVu)",
               "yourcut.text_update")

        # 398 taille : 24 vs 96 px, hauteur d'encre.
        petit = ink_bbox(titre_rendu({"font_size_px": 24}))
        grand = ink_bbox(titre_rendu({"font_size_px": 96}))
        print("bbox petit/grand", petit, grand, flush=True)
        preuve(398, petit and grand
               and (grand[3] - grand[2])
               > (petit[3] - petit[2]) + 30,
               f"modifier la taille font_size_px=96 hauteur "
               f"d'encre {grand[3] - grand[2]} px vs 24 px "
               f"{petit[3] - petit[2]} px (ASS Fontsize 12..160)",
               "yourcut.text_update")

        # 399 graisse : normal vs bold, quantité d'encre.
        normal = ink_bbox(titre_rendu({"font_size_px": 64,
                                       "font_weight": "normal"}))
        gras = ink_bbox(titre_rendu({"font_size_px": 64,
                                     "font_weight": "bold"}))
        print("encre normal/gras", normal, gras, flush=True)
        preuve(399, normal and gras and gras[4] > normal[4] * 1.15,
               f"modifier la graisse font_weight=bold encre "
               f"{gras[4]} px vs normal {normal[4]} px à taille "
               f"64 (champ Bold ASS -1/0, enum normal/bold)",
               "yourcut.text_update")

        # Relecture text_list police/taille/graisse posées.
        code, payload = h.call("text_list", {"project_id": pid})
        textes = (payload.get("texts") or
                  (payload.get("result") or {}).get("texts") or [])
        print("text_list", code, json.dumps(textes)[:300],
              flush=True)

        # 474 corrections sélectives : moitié rouge / moitié verte,
        # selective reds + cyan fort : rouge chute, vert stable.
        ppm2 = root / "rouge-vert.ppm"
        row = bytes((200, 40, 40)) * (W // 2) \
            + bytes((40, 180, 40)) * (W - W // 2)
        ppm2.write_bytes(b"P6\n640 360\n255\n" + row * H)
        clip2 = root / "clip2.mp4"
        ff("-loop", "1", "-i", str(ppm2),
           "-f", "lavfi", "-i",
           "sine=frequency=330:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip2))
        pid2 = creer_projet("Vague27 selectif")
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
        r_brut, g_brut = px(brut, 160, 180), px(brut, 480, 180)
        params = {"effect_id": "color-clip_1",
                  "clip_id": "clip_1", "intensity": 0.5,
                  "selective_range": "reds",
                  "selective_cyan": 1.0}
        ops = [{"op": "effect.add", "params": {
            **params, "effect_kind": "color"}}]
        code, payload = plan("color_update", params, ops)
        assert code == 0, payload
        corrige = frame(render_fichier())
        r_corr, g_corr = px(corrige, 160, 180), px(corrige, 480, 180)
        print("selectif brut/corrige", r_brut, g_brut, r_corr,
              g_corr, flush=True)
        preuve(474, r_corr[0] < r_brut[0] - 40
               and abs(g_corr[1] - g_brut[1]) < 25,
               f"corrections sélectives selective_range=reds "
               f"selective_cyan=1 : rouge rendu {r_brut} -> "
               f"{r_corr}, vert {g_brut} -> {g_corr} "
               f"(selectivecolor, famille en enum fermé)",
               "yourcut.color_update")

        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("police libre", {"font_family": "Comic Sans"}),
                ("chemin police", {"font_family": "/tmp/x.ttf"}),
                ("taille trop petite", {"font_size_px": 8}),
                ("taille trop grande", {"font_size_px": 200}),
                ("graisse libre", {"font_weight": "black"})):
            args = {"project_id": pid, "action": "set",
                    "text_id": "titre_1", "track_id": "V1",
                    "start_ms": 0, "end_ms": 2000,
                    "text": "BONJOUR",
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague27-neg-{nom}",
                    **extra}
            code, payload = h.call("text_update", args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non prouvées, dites telles quelles.
        preuve(420, False,
               "préréglages texte personnalisés non promus : "
               "preset_create couvre les presets d'export, aucun "
               "store de style texte branché",
               "yourcut.text_update")
        preuve(491, False,
               "synchronisation audio-vidéo automatique non "
               "promue : aucune corrélation d'enveloppes branchée "
               "à un outil (qa_sync mesure, ne recale pas)",
               "yourcut.qa_sync")

        bilan = {
            "date": "2026-12-23", "vague": 27,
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
