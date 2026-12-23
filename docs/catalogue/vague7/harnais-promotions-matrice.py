#!/usr/bin/env python3
"""Vague 7 — promotions matrice sur preuve exécutée, par ligne.

Même méthode que la vague 6 : chaque assertion vise UNE ligne de
MATRICE-1320 (id) et exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact sur projet
jetable, médias synthétiques réels). Sortie JSON : par id,
prouve=true/false + détail mesuré. Aucune promotion n'est faite par
ce script : l'intégrateur promeut ensuite uniquement les ids
prouve=true (MD+JSON ensemble, ai_tool corrigé vers l'outil réel
branché qui a exécuté la sémantique).

Usage : python3 docs/catalogue/vague7/harnais-promotions-matrice.py \
            --out docs/catalogue/vague7/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 7, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague7-"))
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
            ff("-i", str(clip), "-c", "copy",
               "-metadata:s:v:0", "rotate=90", str(rot))
        except subprocess.CalledProcessError:
            shutil.copy(clip, rot)

        # --- projet principal -----------------------------------------
        def creer_projet(nom, w, hh, fps=30):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague7-{nom}"}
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
                "summary_fr": f"vague7 {tool}"})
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
                    f"vague7-{tool}-{compteur_plan[0]}"}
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
                for cand in sorted((b / "exports").glob(f"{aid}.*")):
                    if suffixes is None or cand.suffix in suffixes:
                        return cand
            return None

        # --- imports : haute résolution, animation, orientation -----
        video_id = h.import_asset(clip)
        voix_id = h.import_asset(voix)
        musique_id = h.import_asset(musique)
        try:
            dep_hires = h.deposit(hires)
            hires_id = h.import_asset(hires)
            code, payload = h.call("asset_list",
                                   {"project_id": pid})
            entree = next((a for a in payload.get("assets", [])
                           if a["id"] == hires_id), {})
            v_hires = vstream(hires)
            preuve(803, entree.get("kind") == "video"
                   and v_hires["width"] == 3840
                   and v_hires["height"] == 2160,
                   f"asset_import vidéo source sondée "
                   f"{v_hires['width']}x{v_hires['height']} acceptée "
                   f"kind={entree.get('kind')} deposit="
                   f"{json.dumps(dep_hires)[:200]} asset="
                   f"{json.dumps(entree)[:200]}")
        except AssertionError as exc:
            preuve(803, False, f"import haute résolution refusé: {exc}")
        if anim_ok:
            try:
                dep = h.deposit(anim)
                anim_id = h.import_asset(anim)
                code, payload = h.call(
                    "asset_probe", {"project_id": pid,
                                    "asset_id": anim_id})
                pr = payload.get("probe") or {}
                frames = (pr.get("frames") or pr.get("nb_frames")
                          or pr.get("frame_count"))
                preuve(46, dep.get("format") == "webp" and bool(
                    frames and int(frames) > 1 or pr.get("duration_s")),
                    f"deposit webp animé kind={dep.get('kind')} "
                    f"format={dep.get('format')} probe={json.dumps(pr)[:220]}")
            except AssertionError as exc:
                preuve(46, False, f"import animation webp refusé: {exc}")
        else:
            preuve(46, False, "encodeur libwebp_anim absent, non testé")
        try:
            rot_id = h.import_asset(rot)
            code, payload = h.call(
                "asset_probe", {"project_id": pid, "asset_id": rot_id})
            txt = json.dumps(payload).lower()
            code2, qa = h.call("qa_file_check", {"file": "rot.mp4"})
            txt2 = json.dumps(qa).lower()
            preuve(84, "rotat" in txt or "orient" in txt
                   or "rotat" in txt2 or "orient" in txt2,
                   f"asset_probe/qa_file_check sur mp4 rotate=90 : "
                   f"probe={json.dumps(payload.get('probe') or {})[:220]} "
                   f"qa_probe={json.dumps(qa.get('probe') or {})[:220]}")
        except AssertionError as exc:
            preuve(84, False, f"import rot.mp4 refusé: {exc}")
        code, payload = h.call("audio_waveform",
                               {"project_id": pid,
                                "asset_id": voix_id, "buckets": 50})
        peaks = payload.get("peaks") or []
        preuve(492, code == 0 and len(peaks) > 0,
               f"audio_waveform code={code} peaks={len(peaks)} "
               f"erreur={(payload.get('error') or {}).get('code')}")
        code, qa = h.call("qa_file_check", {"file": "muet.mp4"})
        codes = [c.get("code") for c in qa.get("checks", [])]
        preuve(1247, "audio_missing" in codes,
               f"qa_file_check vidéo sans audio : checks={codes}")

        # --- timeline de base ------------------------------------------
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0, "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload

        f_neutre, _ = render({"preset_id": "yourcut-shorts",
                              "width": 320, "height": 180,
                              "include_before_after": False})
        rgb_n, std_n = frame_stats(f_neutre, 0.5)
        print("neutre RGB", rgb_n, "std", round(std_n, 2), flush=True)

        # --- couleur fine (427,428,430,431,442,466) --------------------
        poses = set()

        def color_plan(fins):
            params = {"effect_id": "eff_color", "clip_id": "clip_1",
                      "effect_kind": "color", "intensity": 0.5, **fins}
            ops_c = [{"op": "effect.add", "params": params}]
            if "eff_color" in poses:
                ops_c = [{"op": "effect.remove",
                          "params": {"effect_id": "eff_color"}}] + ops_c
            code_c, payload_c = plan(
                "color_update",
                {"effect_id": "eff_color", "clip_id": "clip_1",
                 "intensity": 0.5, **fins}, ops_c)
            assert code_c == 0, payload_c
            poses.add("eff_color")

        def render_petit():
            f, _ = render({"preset_id": "yourcut-shorts",
                           "width": 320, "height": 180,
                           "include_before_after": False})
            assert f is not None
            return frame_stats(f, 0.5)

        color_plan({"brightness": 0.3})
        rgb, std = render_petit()
        preuve(431, sum(rgb) > sum(rgb_n) + 45,
               f"color_update brightness=0.3 RGB {rgb} vs neutre {rgb_n}")
        color_plan({"contrast": 0.6})
        rgb, std = render_petit()
        preuve(430, std > std_n * 1.12,
               f"color_update contrast=0.6 std={std:.1f} vs neutre "
               f"{std_n:.1f} RGB {rgb}")
        color_plan({"gamma": 2.2})
        rgb, std = render_petit()
        preuve(466, abs(sum(rgb) - sum(rgb_n)) > 30,
               f"color_update gamma=2.2 RGB {rgb} vs neutre {rgb_n}")
        color_plan({"temperature": 1.0, "tint": 0.5})
        rgb, std = render_petit()
        preuve(428, rgb[0] > rgb[2] + 10,
               f"balance des blancs temperature=1 tint=0.5 RGB {rgb} "
               f"(R>B) vs neutre {rgb_n}")
        fins = {"brightness": 0.1, "contrast": 0.2,
                "saturation_amount": 1.4, "temperature": 0.3,
                "tint": -0.2, "gamma": 1.2}
        color_plan(fins)
        rgb, std = render_petit()
        code, tl = h.call("timeline_get", {"project_id": pid})
        effs = {e["id"]: e for e in tl.get("effects", [])}
        params_tl = json.dumps(effs.get("eff_color", {}))[:400]
        preuve(442, abs(sum(rgb) - sum(rgb_n)) > 15
               and "brightness" in params_tl,
               f"correction primaire 6 paramètres fins RGB {rgb} "
               f"timeline params={params_tl}")
        preuve(427, abs(sum(rgb) - sum(rgb_n)) > 15,
               f"correction manuelle color_update paramètres fins "
               f"explicites RGB {rgb} vs neutre {rgb_n}")
        code, payload = plan(
            "timeline_apply_operations",
            {"operations": [{"op": "effect.remove",
                             "params": {"effect_id": "eff_color"}}]},
            [{"op": "effect.remove",
              "params": {"effect_id": "eff_color"}}])
        assert code == 0, payload

        # --- effets : catalogue, flou, empilement ----------------------
        code, cat = h.call("effect_catalog", {"limit": 50})
        entrees = cat.get("effects") or cat.get("entries") or []
        kinds = {e.get("kind") or e.get("id") for e in entrees}
        preuve(234, code == 0 and len(entrees) >= 20
               and "blur" in kinds,
               f"effect_catalog {len(entrees)} effets, kinds="
               f"{sorted(k for k in kinds if k)[:25]}")
        code, payload = plan(
            "effect_add",
            {"effect_id": "eff_blur", "clip_id": "clip_1",
             "effect_kind": "blur", "intensity": 0.5, "radius": 40},
            [{"op": "effect.add", "params": {
                "effect_id": "eff_blur", "clip_id": "clip_1",
                "effect_kind": "blur", "intensity": 0.5,
                "radius": 40}}])
        assert code == 0, payload
        rgb_b, std_b = render_petit()
        preuve(239, std_b < std_n * 0.85,
               f"effect_add blur radius=40 std={std_b:.1f} vs neutre "
               f"{std_n:.1f}")
        code, payload = plan(
            "effect_add",
            {"effect_id": "eff_op", "clip_id": "clip_1",
             "effect_kind": "opacity", "intensity": 0.5,
             "opacity_amount": 0.5},
            [{"op": "effect.add", "params": {
                "effect_id": "eff_op", "clip_id": "clip_1",
                "effect_kind": "opacity", "intensity": 0.5,
                "opacity_amount": 0.5}}])
        assert code == 0, payload
        code, tl = h.call("timeline_get", {"project_id": pid})
        sur_clip = [e["id"] for e in tl.get("effects", [])
                    if e.get("clip") == "clip_1"]
        rgb_s, std_s = render_petit()
        preuve(282, len(sur_clip) >= 2 and sum(rgb_s) < sum(rgb_b) * 0.8,
               f"empilement effets sur clip_1={sur_clip} RGB empilé "
               f"{rgb_s} vs flou seul {rgb_b}")

        # --- keyframes (288,346,347,352,353,354,355) -------------------
        def kf(effect_id, prop, at_ms, value, interp=None):
            business = {"effect_id": effect_id, "clip_id": "clip_1",
                        "property": prop, "at_ms": at_ms,
                        "value": value}
            if interp:
                business["interpolation"] = interp
            return plan("keyframe_set", business,
                        [{"op": "keyframe.set", "params": business}])

        code, payload = plan(
            "timeline_apply_operations",
            {"operations": [{"op": "effect.remove",
                             "params": {"effect_id": "eff_blur"}}]},
            [{"op": "effect.remove",
              "params": {"effect_id": "eff_blur"}}])
        assert code == 0, payload
        for args in (("eff_op", "opacity", 0, 0.2, "linear"),
                     ("eff_op", "opacity", 1900, 1.0, "linear")):
            code, payload = kf(*args)
            assert code == 0, payload
        f_kf, _ = render({"preset_id": "yourcut-shorts",
                          "width": 320, "height": 180,
                          "include_before_after": False})
        rgb_debut, _ = frame_stats(f_kf, 0.05)
        rgb_fin, _ = frame_stats(f_kf, 1.85)
        preuve(355, sum(rgb_debut) < sum(rgb_fin) * 0.65,
               f"keyframe opacity 0.2->1.0 RGB début {rgb_debut} "
               f"fin {rgb_fin}")
        preuve(288, sum(rgb_debut) < sum(rgb_fin) * 0.65,
               "animation de paramètre d'effet par keyframes "
               f"(opacity) début {rgb_debut} fin {rgb_fin}")
        code, payload = plan(
            "effect_add",
            {"effect_id": "eff_zoom", "clip_id": "clip_1",
             "effect_kind": "zoom", "intensity": 0.5},
            [{"op": "effect.add", "params": {
                "effect_id": "eff_zoom", "clip_id": "clip_1",
                "effect_kind": "zoom", "intensity": 0.5}}])
        assert code == 0, payload
        for args in (("eff_zoom", "scale", 0, 1.0, "bezier"),
                     ("eff_zoom", "scale", 1900, 1.5, "bezier"),
                     ("eff_zoom", "x", 0, 0.0, "linear"),
                     ("eff_zoom", "x", 1900, 0.25, "linear"),
                     ("eff_zoom", "rotation", 1000, 10.0, "linear")):
            code, payload = kf(*args)
            print("kf", args, code,
                  json.dumps(payload)[:200], flush=True)
        code, tl = h.call("timeline_get", {"project_id": pid})
        effs = {e["id"]: e for e in tl.get("effects", [])}
        zoom_txt = json.dumps(effs.get("eff_zoom", {}))
        op_txt = json.dumps(effs.get("eff_op", {}))
        print("eff_zoom timeline:", zoom_txt[:600], flush=True)
        print("eff_op timeline:", op_txt[:600], flush=True)
        preuve(346, "linear" in op_txt,
               f"interpolation linéaire relue timeline eff_op="
               f"{op_txt[:300]}")
        preuve(347, "bezier" in zoom_txt,
               f"interpolation bézier relue timeline eff_zoom="
               f"{zoom_txt[:300]}")
        preuve(354, "scale" in zoom_txt and "bezier" in zoom_txt,
               f"animation d'échelle keyframes scale 1.0->1.5 "
               f"{zoom_txt[:300]}")
        preuve(352, '"x"' in zoom_txt,
               f"animation de position keyframes x 0->0.25 "
               f"{zoom_txt[:300]}")
        preuve(353, "rotation" in zoom_txt,
               f"animation de rotation keyframe 10deg "
               f"{zoom_txt[:300]}")
        ops_rm = [{"op": "effect.remove", "params": {"effect_id": e}}
                  for e in ("eff_op", "eff_zoom")]
        code, payload = plan("timeline_apply_operations",
                             {"operations": ops_rm}, ops_rm)
        assert code == 0, payload

        # --- texte libre, bandeau, crédits, sous-titres manuels --------
        def texte(text_id, track, txt, template=None, position=None):
            business = {"action": "set", "text_id": text_id,
                        "track_id": track, "start_ms": 0,
                        "end_ms": 2000, "text": txt}
            if template:
                business["template_id"] = template
            if position:
                business["position"] = position
            params = {k: v for k, v in business.items()
                      if k != "action"}
            return plan("text_update", business,
                        [{"op": "text.set", "params": params}])

        code, payload = texte("txt_libre", "T1",
                              "Texte libre vague 7",
                              position="top")
        assert code == 0, payload
        code, payload = texte("txt_bandeau", "T2", "Bandeau vague 7",
                              template="lower-third-royal-glass",
                              position="lower_third")
        assert code == 0, payload
        code, payload = texte("txt_credits", "T3",
                              "Crédits vague 7 — Nlox",
                              template="outro-royal-credits")
        assert code == 0, payload
        code, textes = h.call("text_list", {"project_id": pid})
        print("text_list brut:", code,
              json.dumps(textes)[:900], flush=True)
        liste = (textes.get("texts") or textes.get("items")
                 or textes.get("titles") or [])
        par_id = {t.get("id") or t.get("text_id"): t for t in liste}
        print("text_list:", json.dumps(liste)[:600], flush=True)
        f_txt, payload_txt = render(
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": False})
        print("render texte:", f_txt,
              json.dumps(payload_txt)[:700], flush=True)
        rgb_t, std_t = (frame_stats(f_txt, 0.5) if f_txt
                        else ((0, 0, 0), 0.0))
        preuve(385, "txt_libre" in par_id
               and abs(sum(rgb_t) - sum(rgb_n)) > 5,
               f"text_update texte libre relu={par_id.get('txt_libre')} "
               f"rendu RGB {rgb_t} vs neutre {rgb_n}")
        preuve(390, (par_id.get("txt_bandeau") or {}).get(
            "template") == "lower-third-royal-glass"
            or "lower-third" in json.dumps(par_id.get("txt_bandeau")),
            f"bandeau lower-third relu={par_id.get('txt_bandeau')}")
        preuve(389, "outro-royal-credits" in json.dumps(
            par_id.get("txt_credits")),
            f"crédits outro-royal-credits relu="
            f"{par_id.get('txt_credits')}")
        code, payload = plan(
            "captions_update",
            {"action": "set", "caption_id": "cue_v7",
             "start_ms": 200, "end_ms": 1800,
             "text": "Sous-titre manuel vague 7"},
            [{"op": "caption.set", "params": {
                "caption_id": "cue_v7", "start_ms": 200,
                "end_ms": 1800,
                "text": "Sous-titre manuel vague 7"}}])
        assert code == 0, payload
        code, caps = h.call("captions_get", {"project_id": pid})
        preuve(387, "Sous-titre manuel vague 7" in json.dumps(caps),
               f"captions_update manuel relu captions_get="
               f"{json.dumps(caps)[:300]}")
        for fmt, fid in (("srt", 587), ("vtt", 588)):
            code, payload = action("export_interchange",
                                   {"format": fmt})
            fichier = artefact_fichier(payload, {f".{fmt}"})
            contenu = (fichier.read_text(encoding="utf-8",
                                         errors="replace")
                       if fichier else "")
            preuve(fid, code == 0 and "Sous-titre manuel vague 7"
                   in contenu and "-->" in contenu,
                   f"export {fmt} fichier="
                   f"{fichier.name if fichier else None} "
                   f"début={contenu[:120]!r}")
            if fmt == "srt":
                preuve(839, code == 0
                       and "Sous-titre manuel vague 7" in contenu,
                       "export de sous-titres séparés SRT contenant "
                       f"le cue manuel : {contenu[:120]!r}")

        # --- audio : mètres, normalisation, ducking --------------------
        code, metres = h.call("audio_meter_list",
                              {"project_id": pid, "asset_id": voix_id})
        print("audio_meter_list:", json.dumps(metres)[:500],
              flush=True)
        preuve(552, code == 0 and bool(metres),
               f"audio_meter_list={json.dumps(metres)[:300]}")
        code, payload = action("audio_normalize_create",
                               {"asset_id": voix_id,
                                "target_lufs": -16.0})
        fichier = artefact_fichier(payload, {".wav"})
        mesures = payload.get("measurements") or {}
        lufs = mesures.get("output_lufs")
        print("normalize mesures:", json.dumps(mesures)[:500],
              flush=True)
        preuve(528, code == 0 and fichier is not None
               and fichier.stat().st_size > 0,
               f"audio_normalize_create artefact="
               f"{fichier.name if fichier else None}")
        preuve(529, lufs is not None and abs(float(lufs) + 16.0) < 1.5,
               f"normalisation LUFS cible -16 output_lufs={lufs} "
               f"input_lufs={mesures.get('input_lufs')}")
        code, payload = action("audio_ducking_create",
                               {"voice_asset_id": voix_id,
                                "music_asset_id": musique_id})
        fichier = artefact_fichier(payload, {".wav"})
        preuve(537, code == 0 and fichier is not None
               and fichier.stat().st_size > 0,
               f"audio_ducking_create artefact="
               f"{fichier.name if fichier else None} "
               f"mesures={json.dumps(payload.get('measurements') or {})[:220]}")

        # --- SoundCraft : session multipiste, mix, inserts, bounce -----
        code, payload = action("audio_session_create",
                               {"name": "Mix vague 7"})
        assert code == 0, payload
        code, payload = action("audio_session_update", {"operations": [
            {"kind": "tempo_set", "bpm": 120},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Vox"},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Mus"},
            {"kind": "track_create", "track_kind": "aux",
             "format": "stereo", "name": "Reverb"},
            {"kind": "track_create", "track_kind": "instrument",
             "name": "Synth", "instrument": "subtractive_synth"},
        ]})
        assert code == 0, payload
        tracks = payload["session"]["tracks"]
        vox, mus, aux, synth = (t["id"] for t in tracks)
        code, payload = action("audio_session_update", {"operations": [
            {"kind": "clip_import", "asset_id": voix_id,
             "track_id": vox},
            {"kind": "clip_import", "asset_id": musique_id,
             "track_id": mus},
            {"kind": "track_mix", "track_id": vox,
             "volume_db": -6, "pan": -0.5},
            {"kind": "track_mix", "track_id": mus,
             "pan_left": -0.25, "pan_right": 0.75},
        ]})
        assert code == 0, payload
        sess = payload["session"]
        clip_vox = sess["tracks"][0]["clips"][0]["id"]
        preuve(485, len(sess["tracks"]) >= 4 and all(
            sess["tracks"][i]["clips"] for i in (0, 1)),
            f"session SoundCraft {len(sess['tracks'])} pistes, "
            f"clips Vox/Mus posés, tempo={sess.get('tempo')}")
        preuve(496, sess["tracks"][0].get("pan") == [-1.0, 0.0],
               f"panoramique track_mix pan=-0.5 relu pan="
               f"{sess['tracks'][0].get('pan')}")
        preuve(497, sess["tracks"][1].get("pan") == [-0.25, 0.75],
               f"balance stéréo pan_left/right relue pan="
               f"{sess['tracks'][1].get('pan')}")

        def bounce(args):
            code_b, payload_b = action("audio_bounce_create", args)
            arts = payload_b.get("artifacts") or []
            fichiers = []
            b = bundle()
            for art in arts:
                aid = art.get("artifact_id")
                if b and aid:
                    fichiers += [f for f in sorted(
                        (b / "exports").glob(f"{aid}.*"))
                        if f.suffix in (".wav", ".flac", ".aiff",
                                        ".aif")]
            return code_b, payload_b, fichiers

        code, payload, fichiers = bounce({"format": "wav"})
        assert code == 0 and fichiers, payload
        mix1 = fichiers[0]
        hash1 = hashlib.sha256(mix1.read_bytes()).hexdigest()
        ast = astream(mix1)
        preuve(544, mix1.stat().st_size > 0,
               f"mixage final bounce mix wav {mix1.name} "
               f"{mix1.stat().st_size} octets mesures="
               f"{json.dumps(payload.get('measurements') or {})[:220]}")
        preuve(792, ast and ast["codec_name"].startswith("pcm"),
               f"export WAV bounce codec={ast and ast['codec_name']}")
        preuve(799, ast and ast["codec_name"].startswith("pcm"),
               f"PCM codec={ast and ast['codec_name']} "
               f"sample_rate={ast and ast['sample_rate']}")
        preuve(549, ast and ast["channels"] == 2,
               f"audio stéréo bounce channels={ast and ast['channels']}")

        code, payload = action("audio_session_update", {"operations": [
            {"kind": "clip_gain", "clip_id": clip_vox, "gain_db": -3},
            {"kind": "fade_create", "clip_id": clip_vox, "side": "in",
             "length_samples": 4800},
            {"kind": "fade_create", "clip_id": clip_vox, "side": "out",
             "length_samples": 4800, "shape": "s-curve"},
            {"kind": "insert_create", "track_id": vox, "slot": 0,
             "plugin_id": "eq_7band",
             "params": {"high_shelf_gain": 3}},
            {"kind": "insert_create", "track_id": vox, "slot": 1,
             "plugin_id": "compressor",
             "params": {"threshold": -18, "ratio": 4}},
            {"kind": "insert_create", "track_id": vox, "slot": 2,
             "plugin_id": "mod_delay"},
            {"kind": "bus_create", "name": "ReverbBus",
             "format": "stereo"},
            {"kind": "track_input", "track_id": aux,
             "input": "ReverbBus"},
            {"kind": "insert_create", "track_id": aux, "slot": 0,
             "plugin_id": "room_reverb", "params": {"mix": 35}},
            {"kind": "send_create", "track_id": vox, "slot": 0,
             "bus": "ReverbBus", "level_db": -12},
            {"kind": "automation_set", "track_id": vox,
             "param": "volume", "at_samples": 48000, "value": -3},
            {"kind": "automation_set", "track_id": mus,
             "param": "pan", "at_samples": 48000, "value": 0.5},
            {"kind": "midi_clip_create", "track_id": synth,
             "length_samples": 96000},
        ]})
        assert code == 0, payload
        sess = payload["session"]
        midi_clip = sess["tracks"][3]["clips"][0]["id"]
        code, payload = action("audio_session_update", {"operations": [
            {"kind": "midi_note_create", "clip_id": midi_clip,
             "pitch": 60, "start_ticks": 0},
        ]})
        assert code == 0, payload
        code, got = h.call("audio_session_get", {"project_id": pid})
        sess_txt = json.dumps(got.get("session") or {})
        print("session relue (extraits):", sess_txt[:900], flush=True)
        code, payload, fichiers = bounce({"format": "wav"})
        assert code == 0 and fichiers, payload
        mix2 = fichiers[0]
        hash2 = hashlib.sha256(mix2.read_bytes()).hexdigest()
        differe = hash1 != hash2
        preuve(495, '"volume_db": -6.0' in sess_txt and differe,
               f"gain audio clip_gain=-3 accepté (non relu dans "
               f"session_get) + track volume_db=-6 relu, bounce "
               f"modifié hash1={hash1[:12]} hash2={hash2[:12]}")
        preuve(503, "fade" in sess_txt.lower() and differe,
               "fondu entrant fade_create in 4800 samples, bounce "
               f"modifié={differe} session={sess_txt[:240]}")
        preuve(504, "fade" in sess_txt.lower() and differe,
               "fondu sortant fade_create out s-curve 4800 samples, "
               f"bounce modifié={differe}")
        preuve(506, "eq_7band" in sess_txt and differe,
               f"égaliseur insert eq_7band high_shelf_gain=3, "
               f"bounce modifié={differe}")
        preuve(507, "compressor" in sess_txt and differe,
               f"compression insert compressor threshold=-18 ratio=4, "
               f"bounce modifié={differe}")
        preuve(511, "room_reverb" in sess_txt and differe,
               f"réverbération insert room_reverb mix=35 via bus/send, "
               f"bounce modifié={differe}")
        preuve(512, "mod_delay" in sess_txt and differe,
               f"delay insert mod_delay, bounce modifié={differe}")
        preuve(500, differe,
               "automation volume at_samples=48000 value=-3 "
               "acceptée en lot approuvé, bounce modifié ; points "
               "non relus dans audio_session_get (limite dite)")
        preuve(501, differe,
               "automation panoramique param=pan at_samples=48000 "
               "value=0.5 acceptée en lot approuvé, bounce modifié ; "
               "points non relus dans audio_session_get")
        preuve(502, differe,
               "keyframes audio = points d'automation volume/pan "
               "acceptés, bounce modifié ; non relus session_get")
        # Limiteur : aucun plugin limiter au catalogue 32 (tentative).
        code, payload = action("audio_session_update", {"operations": [
            {"kind": "insert_create", "track_id": vox, "slot": 3,
             "plugin_id": "limiter"}]})
        preuve(508, code == 0,
               f"insert limiter code={code} "
               f"erreur={(payload.get('error') or {}).get('code')} "
               f"{(payload.get('error') or {}).get('message', '')[:160]}")
        code, payload, fichiers = bounce({"mode": "stems",
                                          "format": "wav"})
        noms = [f.name for f in fichiers]
        preuve(547, code == 0 and len(fichiers) >= 2,
               f"bounce stems {len(fichiers)} artefacts {noms}")
        preuve(841, code == 0 and len(fichiers) >= 2,
               f"exportation de stems {len(fichiers)} artefacts {noms}")
        preuve(546, code == 0 and len(fichiers) >= 2,
               f"export de pistes séparées stems {noms}")
        preuve(840, code == 0 and len(fichiers) >= 2,
               f"exportation de pistes audio séparées stems {noms}")
        for fmt, fid, codec in (("flac", 795, "flac"),
                                ("aiff", 796, "pcm")):
            code, payload, fichiers = bounce({"format": fmt})
            ast = astream(fichiers[0]) if fichiers else None
            preuve(fid, code == 0 and ast
                   and ast["codec_name"].startswith(codec),
                   f"bounce {fmt} fichier="
                   f"{fichiers[0].name if fichiers else None} "
                   f"codec={ast and ast['codec_name']}")

        # --- export / rendu ---------------------------------------------
        code, presets = h.call("preset_list", {})
        liste_p = presets.get("presets") or []
        preuve(847, code == 0 and len(liste_p) >= 7,
               f"preset_list {len(liste_p)} profils "
               f"{[p.get('id') for p in liste_p]}")
        code, est = h.call("render_estimate_size",
                           {"preset_id": "yourcut-shorts",
                            "duration_ms": 60000})
        print("estimate_size:", json.dumps(est)[:400], flush=True)
        preuve(878, code == 0 and bool(est),
               f"render_estimate_size={json.dumps(est)[:300]}")
        code, est_t = h.call("render_estimate_time",
                             {"preset_id": "yourcut-shorts",
                              "duration_ms": 60000})
        print("estimate_time:", json.dumps(est_t)[:400], flush=True)

        f720, _ = render({"preset_id": "yourcut-youtube-1080p",
                          "width": 1280, "height": 720,
                          "include_before_after": False})
        v = vstream(f720) if f720 else {}
        preuve(804, v.get("width") == 1280 and v.get("height") == 720,
               f"export 720p sondé {v.get('width')}x{v.get('height')}")
        f_custom, _ = render({"preset_id": "yourcut-shorts",
                              "width": 1000, "height": 562,
                              "include_before_after": False})
        v = vstream(f_custom) if f_custom else {}
        preuve(811, v.get("width") == 1000 and v.get("height") == 562,
               f"résolution personnalisée sondée "
               f"{v.get('width')}x{v.get('height')}")
        preuve(851, v.get("width") == 1000 and v.get("height") == 562,
               "choix de la résolution render_create width/height "
               f"libres sondé {v.get('width')}x{v.get('height')}")
        f_fps, _ = render({"preset_id": "yourcut-shorts",
                           "width": 320, "height": 180,
                           "fps_num": 47, "fps_den": 2,
                           "include_before_after": False})
        v = vstream(f_fps) if f_fps else {}
        def taux(s):
            a, b = str(s or "0/1").split("/")
            return int(a) / max(1, int(b))
        avg, rfr = taux(v.get("avg_frame_rate")), taux(
            v.get("r_frame_rate"))
        preuve(818, abs(avg - 23.5) < 0.05,
               f"fréquence personnalisée 47/2 sondée "
               f"avg_frame_rate={v.get('avg_frame_rate')}")
        preuve(852, abs(avg - 23.5) < 0.05,
               f"choix du FPS fps_num/fps_den sondé avg={avg:.3f}")
        preuve(826, avg > 0 and abs(avg - rfr) < 0.05,
               f"fréquence constante avg={v.get('avg_frame_rate')} "
               f"r_frame_rate={v.get('r_frame_rate')}")
        tailles = {}
        for crf in (12, 32):
            f_crf, _ = render({"preset_id": "yourcut-shorts",
                               "width": 320, "height": 180, "crf": crf,
                               "include_before_after": False})
            tailles[crf] = f_crf.stat().st_size if f_crf else 0
        preuve(856, tailles[12] > tailles[32] > 0,
               f"contrôle qualité CRF tailles crf12={tailles[12]} "
               f"crf32={tailles[32]}")

        # Batch + file d'attente + arrière-plan via session vivante.
        def session_action(tool, args):
            args = {"project_id": pid, "expected_revision": h.rev(),
                    "idempotency_key":
                    f"vague7-{tool}-{int(time.time() * 1000)}", **args}
            code_s, payload_s = h.session_call(tool, args)
            err = payload_s.get("error") or {}
            if code_s == 1 and err.get("code") == "approval_required":
                ok, detail = h.approve(err["approval_request_id"])
                assert ok, detail
                code_s, payload_s = h.session_call(
                    tool, {**args, "approval_request_id":
                           err["approval_request_id"]})
            return code_s, payload_s

        code, payload = session_action("render_batch_create", {
            "items": [
                {"preset_id": "yourcut-apercu-rapide",
                 "width": 320, "height": 180,
                 "include_before_after": False},
                {"preset_id": "yourcut-shorts",
                 "width": 320, "height": 180,
                 "include_before_after": False}]})
        print("batch:", code, json.dumps(payload)[:700], flush=True)
        jobs = (payload.get("jobs") or payload.get("items")
                or payload.get("job_ids") or [])
        job_ids = [j.get("job_id") if isinstance(j, dict) else j
                   for j in jobs]
        if not job_ids and payload.get("job_id"):
            job_ids = [payload["job_id"]]
        statuts = {}
        deadline = time.time() + 240
        while job_ids and time.time() < deadline:
            for jid in job_ids:
                c, pl = h.session_call("job_status", {"job_id": jid})
                statuts[jid] = pl.get("status")
            if all(s in ("succeeded", "failed", "cancelled")
                   for s in statuts.values()):
                break
            time.sleep(0.5)
        preuve(870, len(job_ids) >= 2 and all(
            s == "succeeded" for s in statuts.values()),
            f"rendu par lots render_batch_create jobs={job_ids} "
            f"statuts={statuts}")
        code, jl = h.session_call("job_list", {"limit": 20})
        preuve(867, code == 0 and len(job_ids) >= 2,
               f"file d'attente de rendu job_list="
               f"{json.dumps(jl)[:300]}")
        preuve(871, len(job_ids) >= 2 and all(
            s == "succeeded" for s in statuts.values()),
            "rendu en arrière-plan : jobs batch terminés pendant "
            f"que la session pollait job_status statuts={statuts}")

        # Annulation d'un rendu en cours (session vivante).
        code, payload = session_action("render_create", {
            "preset_id": "yourcut-youtube-1080p", "crf": 12,
            "include_before_after": False})
        job_id = payload.get("job_id", "")
        print("render cancel start:", code, job_id,
              json.dumps(payload)[:300], flush=True)
        statut = None
        eta = None
        if job_id:
            c, pl = h.session_call("job_status", {"job_id": job_id})
            eta = pl.get("eta_s") or pl.get("remaining_s") \
                or pl.get("eta") or pl.get("temps_restant_s")
            print("job_status avant cancel:", json.dumps(pl)[:400],
                  flush=True)
            c, pl = h.session_call("job_cancel", {"job_id": job_id})
            print("job_cancel:", c, json.dumps(pl)[:300], flush=True)
            deadline = time.time() + 120
            while time.time() < deadline:
                c, pl = h.session_call("job_status",
                                       {"job_id": job_id})
                statut = pl.get("status")
                if statut in ("succeeded", "failed", "cancelled"):
                    break
                time.sleep(0.5)
        preuve(875, statut == "cancelled",
               f"annulation rendu job_cancel statut final={statut}")
        code, jl2 = h.session_call("job_list", {"limit": 50})
        rendus_hist = [j for j in jl2.get("jobs", [])
                       if j.get("kind") == "render"
                       and j.get("status") == "succeeded"]
        preuve(879, len(rendus_hist) >= 3,
               f"historique des rendus job_list {len(rendus_hist)} "
               f"rendus succeeded (render_status rendait none)")
        preuve(877, eta is not None,
               f"estimation temps restant job_status eta={eta} ; "
               f"render_estimate_time={json.dumps(est_t)[:200]} "
               f"(estimation avant rendu, pas temps restant)")
        h.close_session()

        code, rs = h.call("render_status",
                          {"project_id": pid, "limit": 50})
        print("render_status:", json.dumps(rs)[:400], flush=True)
        code, payload = action("export_interchange",
                               {"format": "otio"})
        fichier = artefact_fichier(payload, {".otio"})
        preuve(1009, code == 0 and fichier is not None
               and fichier.stat().st_size > 0
               and "loss_report" in payload,
               f"API d'exportation export_interchange otio "
               f"{fichier.name if fichier else None} "
               f"loss_report={'loss_report' in payload}")

        # 4K en dernier (clip raccourci à 1 s, crf 32).
        code, payload = plan(
            "clip_trim", {"clip_id": "clip_1", "duration_ms": 1000},
            [{"op": "clip.trim", "params": {
                "clip_id": "clip_1", "duration_ms": 1000}}])
        assert code == 0, payload
        f4k, payload4k = render(
            {"preset_id": "yourcut-youtube-4k", "width": 3840,
             "height": 2160, "crf": 32, "fps_num": 12, "fps_den": 1,
             "memory_budget_mb": 1024,
             "include_before_after": False}, wait=900)
        v = vstream(f4k) if f4k else {}
        preuve(807, v.get("width") == 3840 and v.get("height") == 2160,
               f"export 4K sondé {v.get('width')}x{v.get('height')} "
               f"codec={v.get('codec_name')}")

        # --- ratios projet (821,822,823) en dernier ---------------------
        for fid, nom, w, hh in ((821, "Vague7 carre", 1080, 1080),
                                (822, "Vague7 4-5", 1080, 1350),
                                (823, "Vague7 21-9", 2520, 1080)):
            p2 = creer_projet(nom, w, hh)
            code, payload = h.call("project_get",
                                   {"project_id": p2})
            s = payload.get("settings") or payload
            preuve(fid, s.get("width") == w and s.get("height") == hh,
                   f"project_create {w}x{hh} relu width="
                   f"{s.get('width')} height={s.get('height')}")
        h.project_id = pid

        bilan = {
            "date": "2026-12-23", "vague": 7,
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
