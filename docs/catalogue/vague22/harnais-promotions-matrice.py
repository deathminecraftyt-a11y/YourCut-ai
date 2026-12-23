#!/usr/bin/env python3
"""Vague 22 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 22 (476 réduction du bruit
temporel temporal_denoise via color_update, tmix 2..5 images ;
477 netteté sélective selective_sharpen + sharpen_range, masque
famille Cb/Cr + laplacien geq borné). Candidates tentées non
prouvées dites telles quelles : 604 génération de voix (Kokoro non
provisionné), 843 AAF (format fermé). Chaque assertion exécute la
fonctionnalité réelle via la CLI locale (même serveur que le MCP,
approbations hash exact, projets jetables, médias synthétiques
réels) et mesure la sortie. Aucune promotion n'est faite par ce
script.

Usage : python3 docs/catalogue/vague22/harnais-promotions-matrice.py \
            --out docs/catalogue/vague22/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 22, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague22-"))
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
                    "idempotency_key": f"vague22-{nom}"}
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

        # Damier rouge (gauche) / bleu (droite), cases 8 px.
        ppm = root / "damier.ppm"
        w_px, h_px = 320, 180
        body = bytearray()
        for y in range(h_px):
            for x in range(w_px):
                case = (x // 8 + y // 8) % 2
                if x < 160:
                    body += bytes((200, 30, 30) if case
                                  else (120, 20, 20))
                else:
                    body += bytes((30, 30, 200) if case
                                  else (20, 20, 120))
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
                "summary_fr": f"vague22 {tool}"})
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
                    f"vague22-{tool}-{compteur_plan[0]}"}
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

        def bandes_rgb(path):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            data = out.stdout
            result = []
            for bande in range(4):
                sr = sg = sb = n = 0
                for y in range(bande * 45 + 10, bande * 45 + 35):
                    for x in range(20, 300, 7):
                        i = (y * 320 + x) * 3
                        sr += data[i]; sg += data[i + 1]
                        sb += data[i + 2]; n += 1
                result.append((sr // n, sg // n, sb // n))
            return result

        def render_bandes():
            f_out, payload_r = render({
                "preset_id": "yourcut-shorts", "width": 320,
                "height": 180, "include_before_after": False})
            assert f_out is not None, payload_r
            return bandes_rgb(f_out)

        def energie_gradient(path):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "gray", "-"], check=True, capture_output=True,
                timeout=120)
            d = out.stdout
            energies = []
            for x0, x1 in ((8, 152), (168, 312)):
                total = n = 0
                for y in range(10, 170):
                    base = y * 320
                    for x in range(x0, x1):
                        total += abs(d[base + x + 1] - d[base + x])
                        n += 1
                energies.append(round(total / n, 2))
            return energies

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
        neutre = energie_gradient(render_fichier())
        print("énergie gradient neutre rouge/bleu:", neutre,
              flush=True)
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

        # 477 netteté sélective : sharpen_range=reds, le damier
        # rouge gagne en énergie de gradient, le bleu inchangé.
        code, _p = color_update({"selective_sharpen": 1.0,
                                 "sharpen_range": "reds"})
        net = energie_gradient(render_fichier())
        preuve(477, code == 0
               and net[0] > neutre[0] * 1.15
               and abs(net[1] - neutre[1]) < neutre[1] * 0.1 + 0.5,
               f"netteté sélective selective_sharpen=1 "
               f"sharpen_range=reds énergie gradient rendu rouge "
               f"{net[0]} vs neutre {neutre[0]}, bleu {net[1]} vs "
               f"{neutre[1]} (masque famille Cb/Cr, rouge seul "
               f"accentué)", "yourcut.color_update")

        # 476 bruit temporel : gris + bruit temporel fort,
        # temporal_denoise=1 écrase la différence image à image.
        bruit = root / "bruit.mp4"
        ff("-f", "lavfi", "-i",
           "color=c=0x808080:size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-vf", "noise=alls=50:allf=t",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(bruit))
        pid2 = creer_projet("Vague22 bruit", 320, 180)
        h.project_id = pid2
        bruit_id = h.import_asset(bruit)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": bruit_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload

        def diff_images(path):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "2", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "gray", "-"], check=True, capture_output=True,
                timeout=120)
            d = out.stdout
            taille = 320 * 180
            a, b = d[:taille], d[taille:2 * taille]
            return round(sum(abs(x - y) for x, y in zip(a, b))
                         / taille, 2)

        diff_neutre = diff_images(render_fichier())
        existe[0] = False
        code, _p = color_update({"temporal_denoise": 1.0})
        diff_denoise = diff_images(render_fichier())
        preuve(476, code == 0 and diff_neutre > 2
               and diff_denoise < diff_neutre * 0.6,
               f"réduction du bruit temporel temporal_denoise=1 "
               f"différence moyenne image à image rendu "
               f"{diff_denoise} vs neutre {diff_neutre} sur clip "
               f"bruit temporel synthétique (tmix frames=5, "
               f"moyenne temporelle)",
               "yourcut.color_update")
        h.project_id = pid
        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("temporel hors bornes", {"temporal_denoise": 1.5}),
                ("netteté hors bornes", {"selective_sharpen": 2.0}),
                ("famille libre", {"sharpen_range": "skin"}),
                ("expression libre",
                 {"sharpen_expression": "lum(X,Y)"})):
            code, payload = h.call("color_update", {
                "project_id": pid, "effect_id": "color-clip_1",
                "clip_id": "clip_1", "intensity": 0.5, **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague22-neg-{nom}"})
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non prouvées, dites telles quelles.
        code, payload = h.call("voice_generate", {
            "project_id": pid, "text": "Bonjour",
            "expected_revision": h.rev(),
            "idempotency_key": "vague22-voix"})
        preuve(604, False,
               f"génération de voix non prouvée : tentative "
               f"code={code} {json.dumps(payload)[:220]}",
               "yourcut.voice_generate")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague22-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé, tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")

        bilan = {
            "date": "2026-12-23", "vague": 22,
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
