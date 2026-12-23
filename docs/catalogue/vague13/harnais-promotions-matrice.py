#!/usr/bin/env python3
"""Vague 13 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 13 (583 lignes captions
max_lines/rewrap, 781 WebM, 782 VP8, 783 VP9 via preset_create
conteneur/codecs fermés, 793 MP3 bounce transcodé déclaré) +
candidates tentées non branchées étiquetées (843 AAF, 854 CBR,
861 multipasse, 975 encodage matériel). Chaque assertion exécute
la fonctionnalité réelle via la CLI locale (même serveur que le
MCP, approbations hash exact, projets jetables, médias
synthétiques réels) et mesure la sortie (ffprobe, lignes export).
Aucune promotion n'est faite par ce script ; il produit
preuves-promotions.json (prouvees/non_prouvees + outil réel).

Usage : python3 docs/catalogue/vague13/harnais-promotions-matrice.py \
            --out docs/catalogue/vague13/preuves-promotions.json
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
LONG = "un deux trois quatre cinq six sept huit neuf dix onze douze"


def preuve(fid, ok, detail, outil):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "outil": outil,
                      "detail": " ".join(str(detail).split())[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} "
          f"{str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({
            "date": "2026-12-23", "vague": 13, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague13-"))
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
           "color=c=black:size=320x180:rate=30:duration=2,"
           "drawbox=x=20:y=20:w=60:h=60:color=white:t=fill",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-shortest", str(clip))
        voix = root / "voix.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=330:sample_rate=48000:duration=2",
           "-c:a", "pcm_s16le", str(voix))

        def creer_projet(nom, w, hh):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": 30, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague13-{nom}"}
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

        pid = creer_projet("Vague13 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague13 {tool}"})
            if code_p != 0 or not preview.get("plan_id"):
                print("plan_preview échec", tool, code_p,
                      json.dumps(preview)[:500], flush=True)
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
                    f"vague13-{tool}-{compteur_plan[0]}"}
            code_c, payload_c = h.call(tool, full)
            print(f"plan {tool} code={code_c}", flush=True)
            return code_c, payload_c

        def ops_plan(ops):
            return plan("timeline_apply_operations",
                        {"operations": ops}, ops)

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

        def artefact_fichier(payload, suffixes=None):
            arts = payload.get("artifacts") or []
            art = (payload.get("artifact") or
                   (arts[0] if arts else {}))
            aid = art.get("artifact_id") or art.get("render_id")
            if aid:
                for cand in sorted(
                        root.glob(f"*.yourcut/exports/{aid}.*")):
                    if suffixes is None or cand.suffix in suffixes:
                        return cand
            return None

        video_id = h.import_asset(clip)
        voix_id = h.import_asset(voix)
        code, payload = ops_plan([{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}])
        assert code == 0, payload

        # 583 gestion des lignes : max_lines/rewrap posés, relus,
        # export SRT redécoupé en 2 lignes équilibrées sans perte.
        business = {"action": "set", "caption_id": "cap_v13",
                    "start_ms": 0, "end_ms": 2000, "text": LONG,
                    "max_lines": 2, "rewrap": True}
        params = {k: v for k, v in business.items()
                  if k != "action"}
        code, payload = plan("captions_update", business,
                             [{"op": "caption.set",
                               "params": params}])
        assert code == 0, payload
        code, caps = h.call("captions_get", {"project_id": pid})
        cues = [c for t in caps.get("tracks") or []
                for c in t.get("cues") or []]
        style = (cues[0].get("style") or {}) if cues else {}
        code, payload = action("export_interchange",
                               {"format": "srt"})
        srt_file = artefact_fichier(payload, {".srt"})
        content = (srt_file.read_text(encoding="utf-8")
                   if srt_file else "")
        body = [line for line in content.splitlines()
                if line and "-->" not in line and not line.isdigit()]
        preuve(583, style.get("max_lines") == 2
               and style.get("rewrap") is True
               and len(body) == 2
               and " ".join(body) == LONG,
               f"gestion des lignes : style relu {style}, export "
               f"SRT {len(body)} lignes équilibrées sans perte "
               f"{body}",
               "yourcut.captions_update")

        # 781 WebM / 783 VP9 / 782 VP8 via preset_create surcharge
        # fermée + rendu réel mesuré ffprobe.
        for fid, codec, preset_id in (
                (783, "vp9", "user-vague13-webm-vp9"),
                (782, "vp8", "user-vague13-webm-vp8")):
            code, payload = action("preset_create", {
                "preset_id": preset_id, "name": f"WebM {codec}",
                "base_preset_id": "yourcut-apercu-rapide",
                "width": 320, "height": 180, "container": "webm",
                "video_codec": codec, "audio_codec": "opus"})
            print(f"preset_create {codec}:", code,
                  json.dumps(payload)[:300], flush=True)
            if code != 0:
                preuve(fid, False,
                       f"preset WebM {codec} refusé : "
                       f"{json.dumps(payload)[:300]}",
                       "yourcut.preset_create")
                continue
            f_webm, payload_r = render({
                "preset_id": preset_id, "width": 320,
                "height": 180, "include_before_after": False})
            streams = {}
            if f_webm is not None:
                streams = {s["codec_type"]: s["codec_name"]
                           for s in probe(f_webm)["streams"]}
            preuve(fid, f_webm is not None
                   and f_webm.suffix == ".webm"
                   and streams.get("video") == codec
                   and streams.get("audio") == "opus",
                   f"{codec.upper()} WebM rendu via preset "
                   f"utilisateur : "
                   f"{f_webm.name if f_webm else 'absent'} "
                   f"streams={streams} ffprobe",
                   "yourcut.render_create")
            if codec == "vp9":
                preuve(781, f_webm is not None
                       and f_webm.suffix == ".webm"
                       and streams.get("video") == "vp9",
                       f"WebM rendu : conteneur .webm, vidéo vp9, "
                       f"audio opus relus ffprobe {streams}",
                       "yourcut.render_create")
        # Combinaison incompatible refusée avant approbation.
        code, payload = h.call("preset_create", {
            "project_id": pid, "preset_id": "user-vague13-invalide",
            "name": "Invalide",
            "base_preset_id": "yourcut-apercu-rapide",
            "container": "webm", "video_codec": "h264",
            "audio_codec": "aac",
            "expected_revision": h.rev(),
            "idempotency_key": "vague13-invalide"})
        print("preset incompatible:", code,
              json.dumps(payload)[:300], flush=True)

        # 793 MP3 : session SoundCraft réelle + bounce mp3
        # (transcodage ffmpeg déclaré), codec/bitrate ffprobe.
        code, payload = action("audio_session_create",
                               {"name": "Vague13",
                                "sample_rate": 48000,
                                "bit_depth": 24, "replace": True})
        assert code == 0, payload
        code, payload = action("audio_session_update", {
            "operations": [
                {"kind": "track_create", "track_kind": "audio",
                 "format": "stereo", "name": "Voix"}]})
        code, sess = h.call("audio_session_get",
                            {"project_id": pid})
        tracks = ((sess.get("session") or {}).get("tracks") or [])
        if tracks:
            action("audio_session_update", {"operations": [
                {"kind": "clip_import",
                 "track_id": tracks[0]["id"],
                 "asset_id": voix_id}]})
            code, payload = action("audio_bounce_create", {
                "mode": "mix", "format": "mp3"}, wait=300)
            print("bounce mp3:", code,
                  json.dumps(payload)[:500], flush=True)
            mp3 = artefact_fichier(payload, {".mp3"})
            stream = {}
            if mp3 is not None:
                stream = probe(mp3)["streams"][0]
            measurements = payload.get("measurements") or {}
            preuve(793, code == 0 and mp3 is not None
                   and stream.get("codec_name") == "mp3"
                   and int(stream.get("bit_rate") or 0) >= 300_000
                   and measurements.get("mp3_bitrate_kbps") == 320,
                   f"MP3 bounce exporté "
                   f"{mp3.name if mp3 else 'absent'} "
                   f"codec={stream.get('codec_name')} "
                   f"bit_rate={stream.get('bit_rate')} ffprobe, "
                   f"transcodage déclaré "
                   f"{measurements.get('message_fr', '')[:120]}",
                   "yourcut.audio_bounce_create")
        else:
            preuve(793, False, "aucune piste session relue",
                   "yourcut.audio_bounce_create")

        # Candidates tentées non branchées, dites telles quelles.
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague13-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé "
               f"otio/edl/fcpxml/srt/vtt/ass, tentative code={code} "
               f"{json.dumps(payload)[:200]}",
               "yourcut.export_interchange")
        preuve(854, False,
               "débit constant CBR non exposé : render_create sans "
               "bitrate_mode (CRF + plafond VBV seulement), "
               "non promue",
               "yourcut.render_create")
        preuve(861, False,
               "encodage multipasse non exposé : rendu une passe "
               "(x264 medium / libvpx deadline good), aucun "
               "paramètre passes, non promue",
               "yourcut.render_create")
        preuve(975, False,
               "encodage matériel non exposé : aucun encodeur "
               "nvenc/qsv/videotoolbox branché ni prouvé sur "
               "appareil, non promue",
               "yourcut.render_create")

        bilan = {
            "date": "2026-12-23", "vague": 13,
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
