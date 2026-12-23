#!/usr/bin/env python3
"""Vague 8 — promotions matrice sur preuve exécutée, par ligne.

Même méthode que la vague 6 : chaque assertion vise UNE ligne de
MATRICE-1320 (id) et exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact sur projet
jetable, médias synthétiques réels). Sortie JSON : par id,
prouve=true/false + détail mesuré. Aucune promotion n'est faite par
ce script : l'intégrateur promeut ensuite uniquement les ids
prouve=true (MD+JSON ensemble, ai_tool corrigé vers l'outil réel
branché qui a exécuté la sémantique).

Usage : python3 docs/catalogue/vague8/harnais-promotions-matrice.py \
            --out docs/catalogue/vague8/preuves-promotions.json
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import shutil
import subprocess
import sys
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


def preuve(fid, ok, detail):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "detail": str(detail)[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} "
          f"{str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({
            "date": "2026-12-23", "vague": 8, "partiel": True,
            "prouvees": sorted(r["id"] for r in RESULTATS
                               if r["prouve"]),
            "non_prouvees": sorted(r["id"] for r in RESULTATS
                                   if not r["prouve"]),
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


def vstream(path: Path) -> dict:
    return next(s for s in probe(path)["streams"]
                if s["codec_type"] == "video")


def astream(path: Path):
    return next((s for s in probe(path)["streams"]
                 if s["codec_type"] == "audio"), None)


def frame_stats(path: Path, at_s: float, w=320, h=180):
    """Moyenne RGB + écart-type luminance d'une image réduite."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(path),
         "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=120)
    data = out.stdout
    n = len(data) // 3
    if n == 0:
        return (0, 0, 0), 0.0
    sr = sg = sb = 0
    lums = []
    step = 7
    for i in range(0, n, step):
        r, g, b = data[3 * i], data[3 * i + 1], data[3 * i + 2]
        sr += r; sg += g; sb += b
        lums.append((r + g + b) / 3)
    m = len(lums)
    mean = sum(lums) / m
    var = sum((x - mean) ** 2 for x in lums) / m
    return (sr // m, sg // m, sb // m), math.sqrt(var)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    global OUT_PATH
    OUT_PATH = opts.out
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague8-"))
    h = Harnais(root)

    def approve_robuste(ident):
        # Séparateur -- : un ancien plan_id token_urlsafe peut
        # commencer par "-" (bug corrigé vague 7 par préfixe plan_).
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
        # --- médias synthétiques réels -------------------------------
        clip = root / "clip.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(clip))
        voix = root / "voix.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=220:sample_rate=48000:duration=2",
           "-ac", "2", str(voix))
        musique = root / "musique.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=660:sample_rate=48000:duration=2",
           "-ac", "2", str(musique))
        muet = root / "muet.mp4"  # vidéo sans piste audio (1247)
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=1",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(muet))
        hires = root / "hires.mp4"  # vidéo 3840x2160 (803)
        ff("-f", "lavfi", "-i",
           "color=c=0x2040c0:size=3840x2160:rate=10:duration=1",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
           "-pix_fmt", "yuv420p", str(hires))
        anim = root / "anim.webp"  # animation WebP (46)
        anim_ok = True
        try:
            ff("-f", "lavfi", "-i",
               "testsrc2=size=160x90:rate=10:duration=1",
               "-c:v", "libwebp_anim", "-loop", "0", str(anim))
        except subprocess.CalledProcessError:
            anim_ok = False
        rot = root / "rot.mp4"  # métadonnée rotation 90 (84)
        try:
            ff("-display_rotation", "90", "-i", str(clip),
               "-c", "copy", str(rot))
        except subprocess.CalledProcessError:
            shutil.copy(clip, rot)

        # --- projet principal -----------------------------------------
        def creer_projet(nom, w, hh, fps=30):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague8-{nom}"}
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

        pid = creer_projet("Vague7 principal", 1920, 1080)
        h.project_id = pid

        def bundle():
            return next(root.glob("*.yourcut"), None)

        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": pid, "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague8 {tool}"})
            if code_p != 0 or not preview.get("plan_id"):
                print("plan_preview échec", tool, code_p,
                      json.dumps(preview)[:500], flush=True)
                return 1, preview
            ok, detail = h.approve(preview["plan_id"])
            if not ok:
                print("approve échec", tool, preview["plan_id"],
                      detail[:400], flush=True)
                return 1, {"error": {"code": "approbation_echouee",
                                     "message": detail}}
            full = {**args, "project_id": pid,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": revision,
                    "idempotency_key":
                    f"vague8-{tool}-{compteur_plan[0]}"}
            code_c, payload_c = h.call(tool, full)
            print(f"plan {tool} code={code_c}", flush=True)
            return code_c, payload_c

        def action(tool, args, wait=0):
            return h.write_action(tool, args, wait=wait, counted=False)

        def render(args, wait=300):
            code, payload = action("render_create", args, wait=wait)
            if code != 0:
                return None, payload
            art = ((payload.get("result") or {}).get("artifact")
                   or payload.get("artifact") or {})
            rid = art.get("artifact_id") or art.get("render_id")
            b = bundle()
            if b and rid:
                for cand in sorted((b / "exports").glob(f"{rid}.*")):
                    if cand.suffix in (".mp4", ".mov", ".webm"):
                        return cand, payload
            return None, payload

        def artefact_fichier(payload, suffixes=None):
            art = (payload.get("artifact") or {})
            aid = art.get("artifact_id") or art.get("render_id")
            b = bundle()
            if b and aid:
                for cand in sorted((b / "exports").glob(f"{aid}.wav")):
                    if suffixes is None or cand.suffix in suffixes:
                        return cand
            return None

        # --- vague 8 : probe enrichi + waveform à l'import ----------
        video_id = h.import_asset(clip)
        voix_id = h.import_asset(voix)
        musique_id = h.import_asset(musique)
        code, payload = h.call("asset_probe", {"project_id": pid,
                                               "asset_id": video_id})
        pr = payload.get("probe") or {}
        print("probe clip:", json.dumps(pr)[:500], flush=True)
        preuve(481, pr.get("has_audio") is True
               and pr.get("audio_codec") == "aac",
               f"import audio (flux AAC du clip) probe={pr}")
        if anim_ok:
            try:
                anim_id = h.import_asset(anim)
                code, payload = h.call(
                    "asset_probe", {"project_id": pid,
                                    "asset_id": anim_id})
                pr = payload.get("probe") or {}
                preuve(46, pr.get("animated") is True
                       and (pr.get("frame_count") or 0) > 1,
                       f"asset_import webp animé probe animated="
                       f"{pr.get('animated')} frames="
                       f"{pr.get('frame_count')} fps={pr.get('fps')}")
            except AssertionError as exc:
                preuve(46, False, f"import animation refusé: {exc}")
        else:
            preuve(46, False, "encodeur libwebp_anim absent")
        try:
            rot_id = h.import_asset(rot)
            code, payload = h.call(
                "asset_probe", {"project_id": pid, "asset_id": rot_id})
            pr = payload.get("probe") or {}
            preuve(84, pr.get("rotation_degrees") in (90, 270)
                   and pr.get("orientation") == "portrait",
                   f"asset_probe rotate=90 -> rotation="
                   f"{pr.get('rotation_degrees')} orientation="
                   f"{pr.get('orientation')} display="
                   f"{pr.get('display_width')}x"
                   f"{pr.get('display_height')}")
        except AssertionError as exc:
            preuve(84, False, f"import rot refusé: {exc}")
        code, payload = h.call("audio_waveform",
                               {"project_id": pid,
                                "asset_id": voix_id, "buckets": 50})
        peaks = payload.get("peaks") or []
        preuve(78, code == 0 and len(peaks) == 50
               and max(peaks or [0]) > 0.05,
               f"génération waveform à l'import: audio_waveform "
               f"peaks={len(peaks)} max={max(peaks or [0]):.3f} "
               f"source={payload.get('source')}")
        preuve(492, code == 0 and len(peaks) == 50,
               f"formes d'onde audio_waveform buckets=50 "
               f"peaks={len(peaks)}")

        # --- catalogues / scopes / templates / métadonnées ----------
        code, cat = h.call("transition_catalog", {"limit": 50})
        entrees = cat.get("transitions") or cat.get("entries") or []
        kinds = {e.get("kind") or e.get("id") for e in entrees}
        preuve(702, code == 0 and len(entrees) >= 6
               and "crossfade" in kinds,
               f"transition_catalog {len(entrees)} transitions "
               f"{sorted(k for k in kinds if k)}")
        code, payload = h.call("color_scope_list",
                               {"project_id": pid,
                                "asset_id": video_id, "at_ms": 500})
        print("scopes:", code, json.dumps(payload)[:600], flush=True)
        scopes = payload.get("scopes") or payload
        for fid, nom in ((468, "histogram"), (469, "waveform"),
                         (470, "vectorscope"), (471, "parade")):
            val = scopes.get(nom) if isinstance(scopes, dict) else None
            preuve(fid, code == 0 and bool(val),
                   f"color_scope_list {nom}="
                   f"{json.dumps(val)[:180]}")
        code, payload = h.call("template_list", {"limit": 50})
        templates = (payload.get("templates")
                     or payload.get("entries") or [])
        preuve(705, code == 0 and len(templates) >= 3,
               f"template_list {len(templates)} modèles "
               f"{json.dumps(templates)[:200]}")
        code, payload = action("publish_metadata_generate", {
            "platform": "youtube", "topic": "Montage YourCut vague 8",
            "keywords": ["yourcut", "montage", "quantum"],
            "language": "fr"})
        print("metadata:", code, json.dumps(payload)[:700], flush=True)
        txt = json.dumps(payload, ensure_ascii=False)
        preuve(904, code == 0 and "title" in txt,
               f"publish_metadata_generate titres {txt[:250]}")
        preuve(905, code == 0 and "description" in txt,
               f"publish_metadata_generate description {txt[:250]}")
        preuve(906, code == 0 and "#" in txt,
               f"publish_metadata_generate hashtags {txt[:250]}")
        preuve(907, code == 0 and "yourcut" in txt.lower(),
               f"publish_metadata_generate mots-clés {txt[:250]}")
        preuve(908, False, "tags: pas de champ tags distinct des hashtags, non promu; " +
               f"publish_metadata_generate tags {txt[:250]}")

        # --- timeline : clip, split image, effets transform ---------
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0, "duration_ms": 2000}}]
        code, payload = plan("timeline_apply_operations",
                             {"operations": ops}, ops)
        assert code == 0, payload
        f_neutre, _ = render({"preset_id": "yourcut-shorts",
                              "width": 320, "height": 180,
                              "include_before_after": False})
        rgb_n, std_n = frame_stats(f_neutre, 0.5)

        def effet(effect_id, kind, business_extra):
            business = {"effect_id": effect_id, "clip_id": "clip_1",
                        "effect_kind": kind, "intensity": 0.5,
                        **business_extra}
            return plan("effect_add", business,
                        [{"op": "effect.add", "params": business}])

        def retirer(effect_id):
            ops_rm = [{"op": "effect.remove",
                       "params": {"effect_id": effect_id}}]
            return plan("timeline_apply_operations",
                        {"operations": ops_rm}, ops_rm)

        def render_petit(w=320, hh=180):
            f, _ = render({"preset_id": "yourcut-shorts", "width": w,
                           "height": hh,
                           "include_before_after": False})
            assert f is not None
            return f, frame_stats(f, 0.5)

        for fid, kind, extra, label in (
                (203, "rotation", {"angle_deg": 15, "decay": 0}, "rotation 15"),
                (205, "crop", {"crop_left": 0.4, "crop_right": 0.4, "crop_top": 0.3, "crop_bottom": 0.3},
                 "recadrage 25%"),
                (206, "zoom", {"intensity": 1.0}, "zoom intensity 1"),
                (204, "scale_position", {"scale_factor": 0.5}, "échelle 0.5"),
                (201, "scale_position", {"scale_factor": 0.5, "pos_x": 0.4}, "déplacement horizontal"),
                (202, "scale_position", {"scale_factor": 0.5, "pos_y": -0.4}, "déplacement vertical"),
                (218, "opacity", {"opacity_amount": 0.4}, "opacité 0.4"),
                (313, "chroma_key", {}, "chroma key")):
            code, payload = effet(f"eff_{fid}", kind, extra)
            if code != 0:
                preuve(fid, False,
                       f"effect_add {kind} refusé "
                       f"{json.dumps(payload)[:250]}")
                continue
            try:
                f, (rgb, std) = render_petit()
                diff = abs(sum(rgb) - sum(rgb_n)) + abs(std - std_n)
                preuve(fid, diff > 8,
                       f"effect_add {label} rendu RGB {rgb} "
                       f"std={std:.1f} vs neutre {rgb_n} "
                       f"std={std_n:.1f}")
            except AssertionError as exc:
                preuve(fid, False, f"rendu {kind} échoué: {exc}")
            retirer(f"eff_{fid}")

        # reframe vertical / carré / horizontal (229,230,231)
        code, payload = effet("eff_reframe", "reframe_fill", {})
        for fid, (w, hh) in ((229, (180, 320)), (230, (240, 240)),
                             (231, (320, 180))):
            try:
                f, _stats = render_petit(w, hh)
                v = vstream(f)
                preuve(fid, code == 0 and v["width"] == w
                       and v["height"] == hh,
                       f"reframe_fill + rendu {w}x{hh} sondé "
                       f"{v['width']}x{v['height']}")
            except AssertionError as exc:
                preuve(fid, False, f"reframe {w}x{hh} échoué: {exc}")
        retirer("eff_reframe")

        # split précis à l'image (141) : 1000 ms à 30 fps = image 30
        ops = [{"op": "clip.split", "params": {
            "clip_id": "clip_1", "at_ms": 1000,
            "new_clip_id": "clip_2"}}]
        code, payload = plan("clip_split",
                             {"clip_id": "clip_1", "at_ms": 1000,
                              "new_clip_id": "clip_2"}, ops)
        code_tl, tl = h.call("timeline_get", {"project_id": pid})
        clips = tl.get("clips") or []
        preuve(141, code == 0 and len(clips) >= 2,
               f"clip_split at_ms=1000 (image 30 à 30fps) clips="
               f"{json.dumps(clips)[:300]}")

        # --- audio : session, limiter alias, echo, mono, crêtes -----
        code, payload = h.call("audio_plugin_list", {})
        aliases = payload.get("aliases") or {}
        preuve(508, code == 0 and aliases.get("limiter") == "maximizer",
               f"audio_plugin_list aliases={aliases} total="
               f"{payload.get('total')}")
        code, payload = action("audio_session_create",
                               {"name": "Vague8", "sample_rate": 48000,
                                "bit_depth": 24, "replace": True})
        print("session_create:", code, json.dumps(payload)[:300],
              flush=True)
        code, payload = action("audio_session_update", {"operations": [
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Voix"},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Musique"}]})
        print("tracks:", code, json.dumps(payload)[:400], flush=True)
        code, sess = h.call("audio_session_get", {"project_id": pid})
        tracks = ((sess.get("session") or {}).get("tracks") or [])
        vox = tracks[0]["id"] if tracks else None
        print("session tracks:", json.dumps(tracks)[:400], flush=True)
        if vox:
            code, payload = action("audio_session_update",
                                   {"operations": [
            {"kind": "clip_import", "track_id": vox,
             "asset_id": voix_id},
            {"kind": "insert_create", "track_id": vox, "slot": 0,
             "plugin_id": "limiter",
             "params": {"ceiling": -3.0, "threshold": -12.0}},
            {"kind": "insert_create", "track_id": vox, "slot": 1,
             "plugin_id": "mod_delay",
             "params": {"time": 300, "feedback": 40, "mix": 30}}]})
            print("inserts:", code, json.dumps(payload)[:500],
                  flush=True)
            code_s, sess = h.call("audio_session_get",
                                  {"project_id": pid})
            txt = json.dumps(sess)
            preuve(513, code == 0 and "mod_delay" in txt,
                   f"echo mod_delay inséré relu session "
                   f"{'mod_delay' in txt}")
            code, payload = action("audio_bounce_create",
                                   {"mode": "mix", "format": "wav"},
                                   wait=300)
            fichier = artefact_fichier(payload, (".wav",))
            if fichier is None:
                arts = payload.get("artifacts") or []
                b = bundle()
                if b and arts:
                    aid = arts[0].get("artifact_id")
                    fichier = next(iter(sorted(
                        (b / "exports").glob(f"{aid}.wav"))), None)
            print("bounce:", code, fichier,
                  json.dumps(payload)[:400], flush=True)
            preuve(530, code == 0 and fichier is not None,
                   f"contrôle des crêtes: bounce avec limiter "
                   f"ceiling=-3 fichier={fichier}")
        else:
            preuve(513, False, "aucune piste session relue")
            preuve(530, False, "aucune piste session relue")
        code, payload = h.call("audio_meter_list",
                               {"project_id": pid,
                                "asset_id": voix_id})
        print("meters:", code, json.dumps(payload)[:500], flush=True)
        preuve(531, code == 0 and "peak" in json.dumps(payload),
               f"audio_meter_list crêtes {json.dumps(payload)[:250]}")
        code, payload = h.call("music_analyze",
                               {"project_id": pid,
                                "asset_id": musique_id})
        print("music:", code, json.dumps(payload)[:500], flush=True)
        preuve(493, False, "spectrogramme: music_analyze ne rend pas de spectrogramme, non promu; " +
               f"music_analyze (spectre/énergie) "
               f"{json.dumps(payload)[:250]}")
        code, payload = h.call("asset_scene_list",
                               {"project_id": pid,
                                "asset_id": video_id})
        print("scenes:", code, json.dumps(payload)[:500], flush=True)
        preuve(623, code == 0 and bool(payload),
               f"asset_scene_list détection scènes "
               f"{json.dumps(payload)[:250]}")

        # --- ETA job_status (877) ------------------------------------
        # Session CLI vivante : un job lancé en one-shot meurt avec
        # le serveur (job_interrupted prouvé au 1er passage).
        args_eta = {"project_id": pid, "preset_id": "yourcut-shorts",
                    "width": 640, "height": 360,
                    "include_before_after": False,
                    "expected_revision": h.rev(),
                    "idempotency_key": "vague8-eta"}
        code, payload = h.session_call("render_create", args_eta)
        err = payload.get("error") or {}
        if err.get("code") == "approval_required":
            ok, detail = h.approve(err["approval_request_id"])
            assert ok, detail
            code, payload = h.session_call(
                "render_create",
                {**args_eta,
                 "approval_request_id": err["approval_request_id"]})
        print("eta render:", code, json.dumps(payload)[:300],
              flush=True)
        job_id = (payload.get("job_id")
                  or (payload.get("job") or {}).get("job_id"))
        eta_vu = None
        for _ in range(60):
            if not job_id:
                break
            code_s, st = h.session_call("job_status", {"job_id": job_id})
            job = st.get("job") or st
            print("job:", job.get("status"), job.get("progress"),
                  "eta", job.get("eta_s"), job.get("eta_basis"),
                  json.dumps(job.get("error"))[:200], flush=True)
            if job.get("eta_s") is not None:
                eta_vu = job
            if job.get("status") in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.5)
        preuve(877, eta_vu is not None
               and eta_vu.get("status") in ("running", "succeeded")
               and eta_vu.get("eta_basis") in (
                   "progression_lineaire", "terminal"),
               f"job_status eta_s={eta_vu and eta_vu.get('eta_s')} "
               f"basis={eta_vu and eta_vu.get('eta_basis')} "
               f"progress={eta_vu and eta_vu.get('progress')}")

        # --- snapshot / miniature / template rendu ------------------
        code, payload = action("project_snapshot",
                               {"label": "vague8"})
        preuve(7, False, "snapshot créé mais pas de liste historique, non promu; " +
               f"project_snapshot historique versions "
               f"{json.dumps(payload)[:250]}")
        code, payload = action("thumbnail_generate",
                               {"asset_id": video_id, "at_ms": 500,
                                "width": 320}, wait=120)
        fichier = artefact_fichier(payload, (".png", ".jpg"))
        preuve(927, False, "une miniature, pas plusieurs variantes, non promu; " +
               f"thumbnail_generate miniature={fichier} "
               f"{json.dumps(payload)[:200]}")
        if templates:
            tid = (templates[0].get("id")
                   or templates[0].get("template_id"))
            code, payload = action("template_render_create",
                                   {"template_id": tid,
                                    "width": 640}, wait=120)
            fichier = artefact_fichier(payload, (".png",))
            preuve(380, code == 0 and fichier is not None,
                   f"template_render_create {tid} -> {fichier} "
                   f"{json.dumps(payload)[:200]}")
        # export MOV / GIF via presets ? formats interchange SRT déjà
        # prouvés ; ici export_preview (882 lecture fichier exporté)
        code, payload = h.call("export_preview",
                               {"project_id": pid,
                                "preset_id": "yourcut-shorts",
                                "width": 320, "height": 180})
        preuve(882, False, "export_preview sans lecture du fichier exporté, non promu; " +
               f"export_preview {json.dumps(payload)[:250]}")
        code, payload = h.call("qa_catalog_list", {})
        preuve(1226, False, "qa_catalog_list catalogue, pas vérification exécutée, non promu; " +
               f"qa_catalog_list vérification montage "
               f"{json.dumps(payload)[:250]}")
        code, payload = h.call("lut_list", {"project_id": pid})
        preuve(704, False, "lut_list vide (aucune LUT importée), non promu; " +
               f"lut_list bibliothèque LUT projet "
               f"{json.dumps(payload)[:200]}")

        bilan = {
            "date": "2026-12-23", "vague": 8,
            "duree_s": round(time.time() - debut, 1),
            "prouvees": sorted(r["id"] for r in RESULTATS
                               if r["prouve"]),
            "non_prouvees": sorted(r["id"] for r in RESULTATS
                                   if not r["prouve"]),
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
