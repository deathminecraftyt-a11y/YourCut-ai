#!/usr/bin/env python3
"""Vague 23 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 23 (465 tone mapping tone_map
enum fermé reinhard/hable/mobius + tone_map_strength 0..1 via
color_update, filtre ffmpeg tonemap en linéaire float ; 478
masques colorimétriques color_mask_mode off/white_black/
color_gray + color_mask_range, masque Cb/Cr geq borné).
Candidates tentées non prouvées dites telles quelles : 474
corrections sélectives (sémantique déjà comptée ligne 443
correction secondaire + sélection HSL vague 19, pas de double
comptage), 843 AAF (format fermé). Chaque assertion exécute la
fonctionnalité réelle via la CLI locale (même serveur que le MCP,
approbations hash exact, projets jetables, médias synthétiques
réels) et mesure la sortie. Aucune promotion n'est faite par ce
script.

Usage : python3 docs/catalogue/vague23/harnais-promotions-matrice.py \
            --out docs/catalogue/vague23/preuves-promotions.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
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


def preuve(fid, ok, detail, outil):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "outil": outil,
                      "detail": " ".join(str(detail).split())[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} "
          f"{str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({
            "date": "2026-12-23", "vague": 23, "partiel": True,
            "prouvees": sorted({r["id"] for r in RESULTATS
                                if r["prouve"]}),
            "non_prouvees": sorted({r["id"] for r in RESULTATS
                                    if not r["prouve"]}),
            "resultats": RESULTATS}, ensure_ascii=False, indent=2)
            + "\n", encoding="utf-8")


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    global OUT_PATH
    OUT_PATH = opts.out
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague23-"))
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
        def creer_projet(nom, w, hh):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": 30, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague23-{nom}"}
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

        # Dégradé gris gauche sombre -> droite clair (tone mapping).
        ppm = root / "degrade.ppm"
        w_px, h_px = 320, 180
        body = bytearray()
        for y in range(h_px):
            for x in range(w_px):
                v = int(30 + 225 * x / (w_px - 1))
                body += bytes((v, v, v))
        ppm.write_bytes(f"P6\n{w_px} {h_px}\n255\n".encode()
                        + bytes(body))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague22 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague23 {tool}"})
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
                    f"vague23-{tool}-{compteur_plan[0]}"}
            return h.call(tool, full)

        def action(tool, args, wait=0):
            return h.write_action(tool, args, wait=wait, counted=False)

        def render(args, wait=300):
            code, payload = action("render_create", args, wait=wait)
            if code != 0:
                print("render échec", json.dumps(payload)[:800],
                      flush=True)
                return None, payload
            art = ((payload.get("result") or {}).get("artifact")
                   or payload.get("artifact") or {})
            rid = art.get("artifact_id") or art.get("render_id")
            if rid:
                for cand in sorted(
                        root.glob(f"*.yourcut/exports/{rid}.*")):
                    if cand.suffix in (".mp4", ".mov", ".webm",
                                       ".mkv"):
                        return cand, payload
            return None, payload

        def zones_rgb(path):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            data = out.stdout
            zones = []
            for x0, x1 in ((10, 40), (280, 310)):
                sr = sg = sb = n = 0
                for y in range(20, 160, 5):
                    for x in range(x0, x1):
                        i = (y * 320 + x) * 3
                        sr += data[i]; sg += data[i + 1]
                        sb += data[i + 2]; n += 1
                zones.append((round(sr / n, 1), round(sg / n, 1),
                              round(sb / n, 1)))
            return zones

        def render_fichier():
            f_out, payload_r = render({
                "preset_id": "yourcut-shorts", "width": 320,
                "height": 180, "include_before_after": False})
            assert f_out is not None, payload_r
            return f_out

        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre = zones_rgb(render_fichier())
        print("zones neutre sombre/clair:", neutre, flush=True)
        existe = [False]

        def color_update(extra):
            business = {"effect_id": "color-clip_1",
                        "clip_id": "clip_1", "intensity": 0.5,
                        **extra}
            add = {"op": "effect.add", "params": {
                "effect_id": "color-clip_1", "clip_id": "clip_1",
                "effect_kind": "color", "intensity": 0.5, **extra}}
            ops = ([{"op": "effect.remove", "params": {
                "effect_id": "color-clip_1"}}, add]
                if existe[0] else [add])
            code, payload = plan("color_update", business, ops)
            if code == 0:
                existe[0] = True
            return code, payload

        # 465 tone mapping : reinhard strength=1 comprime les
        # hautes lumières du dégradé, les ombres restent proches.
        code, _p = color_update({"tone_map": "reinhard",
                                 "tone_map_strength": 1.0})
        tm = zones_rgb(render_fichier())
        preuve(465, code == 0
               and tm[1][0] < neutre[1][0] * 0.8
               and abs(tm[0][0] - neutre[0][0]) < 25,
               f"tone mapping tone_map=reinhard "
               f"tone_map_strength=1 zone claire rendu {tm[1]} vs "
               f"neutre {neutre[1]}, zone sombre {tm[0]} vs neutre "
               f"{neutre[0]} (filtre tonemap linéaire, hautes "
               f"lumières compressées)",
               "yourcut.color_update")

        # 478 masque colorimétrique : moitié rouge / moitié bleue,
        # white_black sur reds -> gauche blanche, droite noire ;
        # color_gray sur reds -> rouge conservé, bleu désaturé.
        ppm2 = root / "rouge-bleu.ppm"
        body = bytearray()
        for y in range(180):
            for x in range(320):
                body += bytes((200, 30, 30) if x < 160
                              else (30, 30, 200))
        ppm2.write_bytes(b"P6\n320 180\n255\n" + bytes(body))
        clip2 = root / "clip2.mp4"
        ff("-loop", "1", "-i", str(ppm2),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip2))
        pid2 = creer_projet("Vague23 masque", 320, 180)
        h.project_id = pid2
        clip2_id = h.import_asset(clip2)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": clip2_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre2 = zones_rgb(render_fichier())
        existe[0] = False
        code, _p = color_update({"color_mask_mode": "white_black",
                                 "color_mask_range": "reds"})
        masque = zones_rgb(render_fichier())
        code2, _p = color_update({"color_mask_mode": "color_gray",
                                  "color_mask_range": "reds"})
        gris = zones_rgb(render_fichier())
        preuve(478, code == 0 and code2 == 0
               and masque[0][0] > 230 and masque[1][0] < 25
               and gris[0][0] > gris[0][2] + 60
               and abs(gris[1][0] - gris[1][2]) < 25,
               f"masque colorimétrique white_black reds rendu "
               f"gauche {masque[0]} droite {masque[1]} (neutre "
               f"{neutre2}); color_gray reds gauche {gris[0]} "
               f"droite {gris[1]} (rouge conservé, bleu désaturé, "
               f"masque Cb/Cr geq)",
               "yourcut.color_update")
        h.project_id = pid
        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("force hors bornes", {"tone_map_strength": 1.5}),
                ("algorithme libre", {"tone_map": "aces"}),
                ("mode libre", {"color_mask_mode": "invert"}),
                ("famille libre", {"color_mask_range": "skin"}),
                ("expression libre",
                 {"tone_map_expression": "lum(X,Y)"})):
            code, payload = h.call("color_update", {
                "project_id": pid, "effect_id": "color-clip_1",
                "clip_id": "clip_1", "intensity": 0.5, **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague23-neg-{nom}"})
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non prouvées, dites telles quelles.
        preuve(474, False,
               "corrections sélectives non promue : sémantique "
               "déjà comptée ligne 443 (correction secondaire) et "
               "sélection HSL vague 19, pas de double comptage",
               "yourcut.color_update")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague23-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé, tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")

        bilan = {
            "date": "2026-12-23", "vague": 23,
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
