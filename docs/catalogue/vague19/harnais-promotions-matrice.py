#!/usr/bin/env python3
"""Vague 19 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 19 (444 sélection par couleur HSL
hsl_range enum fermé + hsl_*_shift -1..1 via color_update ;
445 sélection par plage de luminance luma_min/max + luma_shift ;
448 isolation d'une couleur isolate_range). Candidates tentées
non branchées étiquetées : 51 Illustrator, 843 AAF, 446
correction de peau (aucun preset peau branché). Chaque assertion
exécute la fonctionnalité réelle via la CLI locale (même serveur
que le MCP, approbations hash exact, projets jetables, médias
synthétiques réels) et mesure la sortie. Aucune promotion n'est
faite par ce script.

Usage : python3 docs/catalogue/vague19/harnais-promotions-matrice.py \
            --out docs/catalogue/vague19/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 19, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague19-"))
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
                    "idempotency_key": f"vague19-{nom}"}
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

        # Clip à bandes mesurables : rouge/bleu/gris moyen/foncé.
        bandes = root / "bandes.png"
        ff("-f", "lavfi", "-i", "color=c=0xc02020:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x203cc0:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x808080:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x202020:size=320x45",
           "-filter_complex", "[0][1][2][3]vstack=inputs=4",
           "-frames:v", "1", str(bandes))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(bandes),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague19 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague19 {tool}"})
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
                    f"vague19-{tool}-{compteur_plan[0]}"}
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

        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre = render_bandes()
        print("bandes neutres:", neutre, flush=True)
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

        def ecart(rgb):
            return max(rgb) - min(rgb)

        # 444 sélection par couleur : hsl_range=reds saturation=-1
        # désature la bande rouge seule, bleue inchangée.
        code, _p = color_update({"hsl_range": "reds",
                                 "hsl_saturation_shift": -1.0})
        bandes = render_bandes()
        preuve(444, code == 0
               and ecart(bandes[0]) < 25
               and ecart(neutre[0]) > 100
               and abs(bandes[1][2] - neutre[1][2]) < 20,
               f"sélection par couleur HSL hsl_range=reds "
               f"hsl_saturation_shift=-1 rendu bande rouge RGB "
               f"{bandes[0]} vs neutre {neutre[0]} (écart "
               f"{ecart(bandes[0])} vs {ecart(neutre[0])}), bande "
               f"bleue {bandes[1]} vs {neutre[1]} (huesaturation, "
               f"enum fermé, sélection seule corrigée)",
               "yourcut.color_update")
        # 445 plage de luminance : luma 0,4..0,6 shift +0,25
        # éclaircit la bande grise (luma ~0,5) seule.
        code, _p = color_update({"luma_min": 0.4, "luma_max": 0.6,
                                 "luma_shift": 0.25})
        bandes = render_bandes()
        preuve(445, code == 0
               and bandes[2][0] > neutre[2][0] + 35
               and abs(bandes[0][0] - neutre[0][0]) < 20
               and abs(bandes[3][0] - neutre[3][0]) < 20,
               f"sélection par plage de luminance luma_min=0.4 "
               f"luma_max=0.6 luma_shift=+0.25 rendu bande grise "
               f"RGB {bandes[2]} vs neutre {neutre[2]}, bande rouge "
               f"{bandes[0]} vs {neutre[0]}, foncée {bandes[3]} vs "
               f"{neutre[3]} (geq borné moteur, plage seule)",
               "yourcut.color_update")
        # 448 isolation : isolate_range=reds garde le rouge,
        # désature le bleu.
        code, _p = color_update({"isolate_range": "reds"})
        bandes = render_bandes()
        preuve(448, code == 0
               and ecart(bandes[0]) > 100
               and ecart(bandes[1]) < 25
               and ecart(neutre[1]) > 100,
               f"isolation d'une couleur isolate_range=reds rendu "
               f"bande rouge RGB {bandes[0]} (écart "
               f"{ecart(bandes[0])}, conservée) vs neutre "
               f"{neutre[0]}, bande bleue {bandes[1]} (écart "
               f"{ecart(bandes[1])} vs {ecart(neutre[1])}, "
               f"désaturée)",
               "yourcut.color_update")
        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("hsl_range libre",
                 {"hsl_range": "../../etc",
                  "hsl_saturation_shift": 0.5}),
                ("hsl hors bornes", {"hsl_hue_shift": 2.0}),
                ("isolate libre", {"isolate_range": "psfile"}),
                ("luma hors bornes", {"luma_min": 1.5,
                                      "luma_shift": 0.5}),
                ("plage luma vide", {"luma_min": 0.8,
                                     "luma_max": 0.2,
                                     "luma_shift": 0.5})):
            code, payload = h.call("color_update", {
                "project_id": pid, "effect_id": "color-clip_1",
                "clip_id": "clip_1", "intensity": 0.5, **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague19-neg-{nom}"})
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non branchées, dites telles quelles.
        ai = root / "image.ai"
        ai.write_bytes(b"%PDF-1.5\n%AI\n1 0 obj<</Type/Catalog>>"
                       b"endobj\n%%EOF\n")
        dep = h.cli("--json", "import", "deposit", str(ai),
                    "--project-id", pid)
        preuve(51, False,
               f"import Illustrator non exposé : dépôt refusé "
               f"code={dep.returncode} "
               f"{(dep.stdout + dep.stderr)[:200]}",
               "yourcut.asset_import")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague19-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé, tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")
        preuve(446, False,
               "correction de peau non exposée : aucun preset peau "
               "branché ; la sélection HSL (444) ne vaut pas "
               "correction de peau dédiée, non promue",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 19,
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
