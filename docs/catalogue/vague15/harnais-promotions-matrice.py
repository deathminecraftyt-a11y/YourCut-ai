#!/usr/bin/env python3
"""Vague 15 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 15 (433 vibrance, 436 tons
foncés, 437 tons moyens, 438 tons clairs via color_update
vibrance/shadows/midtones/highlights bornés -1..1, effet color
timeline locale pas Lumetri ; 50 import PSD composite aplati,
en-tête validé) + candidates tentées non branchées étiquetées
(441 roues chromatiques, 843 AAF). Chaque assertion exécute la
fonctionnalité réelle via la CLI locale (même serveur que le
MCP, approbations hash exact, projets jetables, médias
synthétiques réels) et mesure la sortie (pixels par bande,
asset relu). Aucune promotion n'est faite par ce script ; il
produit preuves-promotions.json.

Usage : python3 docs/catalogue/vague15/harnais-promotions-matrice.py \
            --out docs/catalogue/vague15/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 15, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague15-"))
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
                    "idempotency_key": f"vague15-{nom}"}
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

        # Clip à bandes mesurables : foncé/moyen/clair/peu saturé.
        bandes = root / "bandes.png"
        ff("-f", "lavfi", "-i", "color=c=0x404040:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x808080:size=320x45",
           "-f", "lavfi", "-i", "color=c=0xbfbfbf:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x8a6a5a:size=320x45",
           "-filter_complex", "[0][1][2][3]vstack=inputs=4",
           "-frames:v", "1", str(bandes))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(bandes),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague15 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague15 {tool}"})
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
                    f"vague15-{tool}-{compteur_plan[0]}"}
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
            """RGB moyen par bande (4 bandes de 45 px sur 180)."""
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

        # 436 tons foncés : shadows +1 relève la bande foncée.
        code, _p = color_update({"shadows": 1.0})
        bandes = render_bandes()
        preuve(436, code == 0
               and sum(bandes[0]) > sum(neutre[0]) + 60,
               f"tons foncés shadows=+1 rendu bande foncée RGB "
               f"{bandes[0]} vs neutre {neutre[0]} (effet color "
               f"timeline locale, courbe luminance, pas Lumetri)",
               "yourcut.color_update")
        # 437 tons moyens : midtones +1 relève la bande moyenne.
        code, _p = color_update({"midtones": 1.0})
        bandes = render_bandes()
        preuve(437, code == 0
               and sum(bandes[1]) > sum(neutre[1]) + 60,
               f"tons moyens midtones=+1 rendu bande moyenne RGB "
               f"{bandes[1]} vs neutre {neutre[1]}",
               "yourcut.color_update")
        # 438 tons clairs : highlights -1 abaisse la bande claire.
        code, _p = color_update({"highlights": -1.0})
        bandes = render_bandes()
        preuve(438, code == 0
               and sum(bandes[2]) < sum(neutre[2]) - 60,
               f"tons clairs highlights=-1 rendu bande claire RGB "
               f"{bandes[2]} vs neutre {neutre[2]}",
               "yourcut.color_update")
        # 433 vibrance : +1 écarte la bande peu saturée du gris.
        code, _p = color_update({"vibrance": 1.0})
        bandes = render_bandes()
        ecart_n = max(neutre[3]) - min(neutre[3])
        ecart_v = max(bandes[3]) - min(bandes[3])
        preuve(433, code == 0 and ecart_v > ecart_n + 6,
               f"vibrance=+1 rendu bande peu saturée RGB "
               f"{bandes[3]} écart max-min {ecart_v} vs neutre "
               f"{neutre[3]} écart {ecart_n} (filtre ffmpeg "
               f"vibrance, saturation sélective)",
               "yourcut.color_update")

        # Hors bornes refusé avant approbation.
        code, payload = h.call("color_update", {
            "project_id": pid, "effect_id": "color-clip_1",
            "clip_id": "clip_1", "intensity": 0.5, "vibrance": 2.0,
            "expected_revision": h.rev(),
            "idempotency_key": "vague15-vibrance-hors-bornes"})
        print("vibrance hors bornes:", code,
              json.dumps(payload)[:300], flush=True)

        # 50 import PSD réel (composite aplati, en-tête validé).
        import struct as _struct
        w, hh = 64, 48
        hdr = (b"8BPS" + _struct.pack(">H", 1) + b"\x00" * 6
               + _struct.pack(">HIIHH", 3, hh, w, 8, 3))
        psd_data = hdr + _struct.pack(">III", 0, 0, 0) \
            + _struct.pack(">H", 0)
        for value in (200, 30, 30):
            psd_data += bytes([value]) * (w * hh)
        psd = root / "image.psd"
        psd.write_bytes(psd_data)
        try:
            psd_id = h.import_asset(psd)
            code, listing = h.call("asset_list",
                                   {"project_id": pid})
            assets = {(a.get("id") or a.get("asset_id")): a
                      for a in listing.get("assets") or []}
            relu = assets.get(psd_id) or {}
            print("asset PSD relu:", code, relu, flush=True)
            probe_psd = relu.get("probe") or {}
            preuve(50, probe_psd.get("format") == "psd"
                   and relu.get("kind") == "image"
                   and probe_psd.get("width") == 64
                   and probe_psd.get("height") == 48,
                   f"import PSD réel asset {psd_id} relu "
                   f"format={probe_psd.get('format')} "
                   f"{probe_psd.get('width')}x"
                   f"{probe_psd.get('height')} "
                   f"kind={relu.get('kind')} (composite aplati "
                   f"64x48 décodable ffprobe codec psd, calques "
                   f"séparés non promis)",
                   "yourcut.asset_import")
        except AssertionError as exc:
            preuve(50, False, f"import PSD refusé : {exc}",
                   "yourcut.asset_import")

        # Candidates tentées non branchées, dites telles quelles.
        code, payload = h.call("color_update", {
            "project_id": pid, "effect_id": "color-clip_1",
            "clip_id": "clip_1", "intensity": 0.5,
            "wheels": {"shadows": [0.1, 0.0, 0.0]},
            "expected_revision": h.rev(),
            "idempotency_key": "vague15-wheels"})
        preuve(441, False,
               f"roues chromatiques non exposées : aucun paramètre "
               f"wheels dans color_update (shadows/midtones/"
               f"highlights = luminance par zone seulement), "
               f"tentative code={code} "
               f"{json.dumps(payload)[:200]}",
               "yourcut.color_update")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague15-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé "
               f"otio/edl/fcpxml/srt/vtt/ass, aucun écrivain AAF "
               f"libre installé (aaf2 absent), tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")

        bilan = {
            "date": "2026-12-23", "vague": 15,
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
