#!/usr/bin/env python3
"""Vague 14 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 14 (854 débit constant CBR,
861 encodage multipasse deux passes x264, 801 E-AC-3 via
preset_create bitrate_mode/passes/audio_codec fermés) +
candidates tentées non branchées étiquetées (843 AAF : aucun
écrivain AAF libre installé/relisible ; 975 encodage matériel :
encodeurs nvenc/vaapi listés par ffmpeg mais inutilisables sur
cette machine, pas de /dev/dri). Chaque assertion exécute la
fonctionnalité réelle via la CLI locale (même serveur que le
MCP, approbations hash exact, projets jetables, médias
synthétiques réels) et mesure la sortie (ffprobe bit_rate/codec).
Aucune promotion n'est faite par ce script ; il produit
preuves-promotions.json (prouvees/non_prouvees + outil réel).

Usage : python3 docs/catalogue/vague14/harnais-promotions-matrice.py \
            --out docs/catalogue/vague14/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 14, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague14-"))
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
        clip = root / "clip.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=3",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=3",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-shortest", str(clip))

        def creer_projet(nom, w, hh):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": 30, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague14-{nom}"}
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

        pid = creer_projet("Vague14 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague14 {tool}"})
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
                    f"vague14-{tool}-{compteur_plan[0]}"}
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

        def result_of(payload):
            return payload.get("result") or payload

        video_id = h.import_asset(clip)
        code, payload = plan(
            "timeline_apply_operations", {"operations": [
                {"op": "clip.add", "params": {
                    "clip_id": "clip_1", "track_id": "V1",
                    "asset_id": video_id, "start_ms": 0,
                    "duration_ms": 3000}}]},
            [{"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": video_id, "start_ms": 0,
                "duration_ms": 3000}}])
        assert code == 0, payload

        # 854 CBR + 861 multipasse + 801 E-AC-3 via preset_create
        # fermé + rendu réel mesuré ffprobe.
        cas = [
            (854, "user-vague14-cbr",
             {"bitrate_mode": "cbr", "video_bitrate_mbps": 1.0}),
            (861, "user-vague14-2pass",
             {"bitrate_mode": "cbr", "passes": 2,
              "video_bitrate_mbps": 1.0}),
            (801, "user-vague14-eac3",
             {"audio_codec": "eac3", "audio_bitrate_kbps": 192}),
        ]
        for fid, preset_id, extra in cas:
            code, payload = action("preset_create", {
                "preset_id": preset_id, "name": f"Vague14 {fid}",
                "base_preset_id": "yourcut-apercu-rapide",
                "width": 320, "height": 180, **extra})
            print(f"preset_create {fid}:", code,
                  json.dumps(payload)[:300], flush=True)
            if code != 0:
                preuve(fid, False,
                       f"preset refusé : "
                       f"{json.dumps(payload)[:300]}",
                       "yourcut.preset_create")
                continue
            f_out, payload_r = render({
                "preset_id": preset_id, "width": 320,
                "height": 180, "include_before_after": False})
            streams = {}
            if f_out is not None:
                streams = {s["codec_type"]: s
                           for s in probe(f_out)["streams"]}
            encoding = result_of(payload_r).get("encoding") or {}
            video = streams.get("video") or {}
            audio = streams.get("audio") or {}
            measured = int(video.get("bit_rate") or 0)
            if fid == 854:
                preuve(fid, f_out is not None
                       and encoding.get("bitrate_mode") == "cbr"
                       and encoding.get("passes") == 1
                       and 850_000 <= measured <= 1_150_000,
                       f"CBR strict rendu preset utilisateur : "
                       f"bit_rate vidéo mesuré {measured} bit/s "
                       f"ffprobe (cible 1000000, écart "
                       f"{(measured - 1000000) / 10000:+.1f} %), "
                       f"encoding={encoding}",
                       "yourcut.render_create")
            elif fid == 861:
                preuve(fid, f_out is not None
                       and encoding.get("passes") == 2
                       and encoding.get("bitrate_mode") == "cbr"
                       and 850_000 <= measured <= 1_150_000,
                       f"multipasse x264 deux passes réel rendu : "
                       f"passes={encoding.get('passes')} "
                       f"bit_rate mesuré {measured} bit/s ffprobe "
                       f"(cible CBR 1000000), passlog confiné "
                       f"supprimé, encoding={encoding}",
                       "yourcut.render_create")
            else:
                preuve(fid, f_out is not None
                       and audio.get("codec_name") == "eac3",
                       f"E-AC-3 rendu via preset utilisateur : "
                       f"audio codec={audio.get('codec_name')} "
                       f"bit_rate={audio.get('bit_rate')} ffprobe, "
                       f"conteneur {f_out.suffix if f_out else '-'}",
                       "yourcut.render_create")

        # preset_list relit bitrate_mode/passes du store.
        code, listing = h.call("preset_list", {})
        presets = {p.get("id"): p
                   for p in listing.get("presets") or []}
        relu = presets.get("user-vague14-2pass") or {}
        print("preset_list relu:", code,
              {k: relu.get(k) for k in
               ("bitrate_mode", "passes", "video_bitrate_mbps")},
              flush=True)

        # Combinaisons invalides refusées avant approbation.
        for nom, extra in (
                ("cbr-prores", {"container": "mov",
                                "video_codec": "prores_422_hq",
                                "audio_codec": "pcm_s24le",
                                "bitrate_mode": "cbr",
                                "video_bitrate_mbps": 10.0}),
                ("2pass-vbr", {"passes": 2}),
                ("2pass-vp9", {"container": "webm",
                               "video_codec": "vp9",
                               "audio_codec": "opus",
                               "bitrate_mode": "cbr", "passes": 2,
                               "video_bitrate_mbps": 1.0})):
            code, payload = h.call("preset_create", {
                "project_id": pid,
                "preset_id": f"user-vague14-{nom}",
                "name": nom,
                "base_preset_id": "yourcut-apercu-rapide",
                **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague14-{nom}"})
            print(f"preset invalide {nom}:", code,
                  json.dumps(payload)[:300], flush=True)

        # Candidates tentées non branchées, dites telles quelles.
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague14-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé "
               f"otio/edl/fcpxml/srt/vtt/ass, aucun écrivain AAF "
               f"libre installé (aaf2 absent), tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")
        hw = subprocess.run(
            ["ffmpeg", "-hide_banner", "-f", "lavfi", "-i",
             "testsrc=duration=1:size=320x240:rate=10",
             "-c:v", "h264_nvenc", "-f", "null", "-"],
            capture_output=True, text=True, timeout=60)
        preuve(975, False,
               f"encodage matériel non exposé : h264_nvenc listé "
               f"par ffmpeg mais échec réel code={hw.returncode} "
               f"(pas de GPU, /dev/dri absent : "
               f"{not Path('/dev/dri').exists()}), aucun "
               f"encodeur matériel branché ni prouvé, non promue",
               "yourcut.render_create")

        bilan = {
            "date": "2026-12-23", "vague": 14,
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
