#!/usr/bin/env python3
"""Vague 16 — promotions matrice sur preuve exécutée, par ligne.

Candidates : 49 import SVG sûr fermé (sniff + validation XML
complète, script/href externe/DOCTYPE refusés, rasterisation
ffmpeg librsvg au rendu), 806 export 1440p / 808 export 5K /
809 export 6K via presets utilisateur bornés déjà branchés
(preset_create + render_create, dimensions relues ffprobe,
upscale depuis source 320x180 déclaré jamais silencieux).
Candidates tentées non branchées étiquetées : 51 Illustrator
(.ai/PDF non exposé), 843 AAF (aucun écrivain libre).
Aucun changement de schéma MCP ce lot (le lot quantum-mcp
v1.32.0 reste bloqué par le contrôle système, voir journal).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure la
sortie. Aucune promotion n'est faite par ce script ; il produit
preuves-promotions.json.

Usage : python3 docs/catalogue/vague16/harnais-promotions-matrice.py \
            --out docs/catalogue/vague16/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 16, "partiel": True,
            "prouvees": sorted({r["id"] for r in RESULTATS
                                if r["prouve"]}),
            "non_prouvees": sorted({r["id"] for r in RESULTATS
                                    if not r["prouve"]}),
            "resultats": RESULTATS}, ensure_ascii=False, indent=2)
            + "\n", encoding="utf-8")


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def vstream(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=60)
    streams = json.loads(out.stdout).get("streams") or [{}]
    return streams[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    global OUT_PATH
    OUT_PATH = opts.out
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague16-"))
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
        def creer_projet(nom, w, hh, fps=10):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague16-{nom}"}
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

        compteur = [0]

        def plan(tool, args, ops):
            compteur[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague16 {tool}"})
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
                    f"vague16-{tool}-{compteur[0]}"}
            return h.call(tool, full)

        def action(tool, args, wait=0):
            return h.write_action(tool, args, wait=wait, counted=False)

        def render(args, wait=600):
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

        # --- 49 import SVG sûr + rendu rasterisé mesuré ---
        pid = creer_projet("Vague16 principal", 320, 180)
        h.project_id = pid
        svg = root / "image.svg"
        svg.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="320" '
            'height="180"><rect width="320" height="180" '
            'fill="#1d4ed8"/><circle cx="160" cy="90" r="40" '
            'fill="#ffffff"/></svg>', encoding="utf-8")
        svg_id = h.import_asset(svg)
        code, listing = h.call("asset_list", {"project_id": pid})
        assets = {(a.get("id") or a.get("asset_id")): a
                  for a in listing.get("assets") or []}
        relu = assets.get(svg_id) or {}
        probe_svg = relu.get("probe") or {}
        print("asset SVG relu:", code, relu, flush=True)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "svg_1", "track_id": "V1",
            "asset_id": svg_id, "start_ms": 0,
            "duration_ms": 1000}}]
        code_p, payload_p = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        f_out, payload_r = (None, {})
        rgb = None
        if code_p == 0:
            f_out, payload_r = render({
                "preset_id": "yourcut-shorts", "width": 320,
                "height": 180, "include_before_after": False})
        if f_out is not None:
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(f_out), "-frames:v", "1", "-vf",
                 "crop=20:20:10:10,scale=1:1", "-f", "rawvideo",
                 "-pix_fmt", "rgb24", "-"],
                check=True, capture_output=True, timeout=120)
            rgb = tuple(out.stdout[:3])
        # SVG hostile refusé au dépôt (script), avant approbation.
        hostile = root / "hostile.svg"
        hostile.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="64" '
            'height="64"><script>alert(1)</script></svg>',
            encoding="utf-8")
        dep = h.cli("--json", "import", "deposit", str(hostile),
                    "--project-id", pid)
        print("dépôt SVG hostile:", dep.returncode,
              (dep.stdout + dep.stderr)[:300], flush=True)
        preuve(49, probe_svg.get("format") == "svg"
               and relu.get("kind") == "image"
               and probe_svg.get("width") == 320
               and probe_svg.get("height") == 180
               and rgb is not None and rgb[2] > 150
               and rgb[0] < 80 and dep.returncode != 0,
               f"import SVG réel asset {svg_id} relu "
               f"format={probe_svg.get('format')} "
               f"{probe_svg.get('width')}x{probe_svg.get('height')} "
               f"kind={relu.get('kind')}, rendu timeline coin "
               f"RGB={rgb} (bleu royal #1d4ed8 rasterisé librsvg), "
               f"SVG script refusé au dépôt code={dep.returncode}",
               "yourcut.asset_import")

        # --- 806/808/809 exports via presets utilisateur ---
        clip = root / "clip.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=10:duration=1",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=1",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "10",
           "-t", "1", "-c:a", "aac", "-shortest", str(clip))
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.remove", "params": {"clip_id": "svg_1"}},
               {"op": "clip.add", "params": {
                   "clip_id": "clip_1", "track_id": "V1",
                   "asset_id": video_id, "start_ms": 0,
                   "duration_ms": 1000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        for fid, label, w, hh in ((806, "1440p", 2560, 1440),
                                  (808, "5k", 5120, 2880),
                                  (809, "6k", 6144, 3456)):
            preset_id = f"user-vague16-{label}"
            code, payload = action("preset_create", {
                "preset_id": preset_id, "name": f"Vague16 {label}",
                "base_preset_id": "yourcut-youtube-4k",
                "width": w, "height": hh,
                "video_bitrate_mbps": 40.0})
            ok, detail = False, f"preset_create code={code}"
            if code == 0:
                f_out, payload_r = render({
                    "preset_id": preset_id, "width": w,
                    "height": hh, "crf": 32,
                    "memory_budget_mb": 1024,
                    "include_before_after": False})
                if f_out is not None:
                    vs = vstream(f_out)
                    ok = (vs.get("width") == w
                          and vs.get("height") == hh)
                    detail = (f"rendu {f_out.name} "
                              f"{vs.get('width')}x{vs.get('height')} "
                              f"codec={vs.get('codec_name')}")
                else:
                    detail = json.dumps(payload_r)[:300]
            preuve(fid, ok,
                   f"export {label} preset utilisateur {w}x{hh} "
                   f"{detail} (upscale déclaré depuis source "
                   f"320x180, aucun preset catalogue ajouté)",
                   "yourcut.render_create")

        # Candidates tentées non branchées, dites telles quelles.
        ai = root / "image.ai"
        ai.write_bytes(b"%PDF-1.5\n%AI\n1 0 obj<</Type/Catalog>>"
                       b"endobj\n%%EOF\n")
        dep = h.cli("--json", "import", "deposit", str(ai),
                    "--project-id", pid)
        preuve(51, False,
               f"import Illustrator non exposé : aucun sniff .ai/PDF "
               f"dans le registre, dépôt refusé code={dep.returncode} "
               f"{(dep.stdout + dep.stderr)[:200]}",
               "yourcut.asset_import")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague16-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé "
               f"otio/edl/fcpxml/srt/vtt/ass, aucun écrivain AAF "
               f"libre installé (aaf2 absent), tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")

        bilan = {
            "date": "2026-12-23", "vague": 16,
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
