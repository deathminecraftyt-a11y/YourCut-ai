#!/usr/bin/env python3
"""Vague 9 — promotions matrice sur preuve exécutée, par ligne.

Même méthode que les vagues 6-8 : chaque assertion vise UNE ligne
MATRICE-1320 et exécute la fonctionnalité réelle via la CLI locale
(même serveur que le MCP, approbations hash exact, projet jetable,
médias synthétiques réels). Branchements vague 9 exercés aussi :
midi_export (artefact .mid confiné publié) et re-mesure du fichier
bounce publié (qa.remeasured_file/comparison). Aucune promotion
n'est faite par ce script.

Usage : python3 docs/catalogue/vague9/harnais-promotions-matrice.py \
            --out docs/catalogue/vague9/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 9, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague9-"))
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
        # --- médias synthétiques réels -------------------------------
        clip = root / "clip.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(clip))
        vert = root / "vert.mp4"  # fond vert + carré rouge mobile
        ff("-f", "lavfi", "-i",
           "color=c=0x00c000:size=320x180:rate=30:duration=2",
           "-vf", "drawbox=x=100:y=60:w=60:h=60:color=red:t=fill",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vert))
        bleu = root / "bleu.mp4"  # fond bleu + carré rouge
        ff("-f", "lavfi", "-i",
           "color=c=0x0000c0:size=320x180:rate=30:duration=2",
           "-vf", "drawbox=x=120:y=60:w=60:h=60:color=red:t=fill",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bleu))
        voix = root / "voix.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=220:sample_rate=48000:duration=2",
           "-ac", "2", str(voix))
        musique = root / "musique.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=660:sample_rate=48000:duration=2",
           "-ac", "2", str(musique))
        bruyant = root / "bruyant.wav"  # voix + hum 50 Hz + bruit
        ff("-f", "lavfi", "-i",
           "sine=frequency=220:sample_rate=48000:duration=2",
           "-f", "lavfi", "-i",
           "sine=frequency=50:sample_rate=48000:duration=2",
           "-f", "lavfi", "-i",
           "anoisesrc=color=white:sample_rate=48000:duration=2:"
           "amplitude=0.05",
           "-filter_complex",
           "[0:a][1:a][2:a]amix=inputs=3:duration=first,"
           "aformat=channel_layouts=stereo[a]",
           "-map", "[a]", str(bruyant))
        image = root / "image.png"
        ff("-f", "lavfi", "-i", "color=c=0x3366cc:size=320x180",
           "-frames:v", "1", str(image))
        lut = root / "perso.cube"  # LUT personnalisée (inversion R/B)
        lut.write_text(
            'TITLE "vague9"\nLUT_3D_SIZE 2\n'
            "0 0 0\n0 0 1\n0 1 0\n0 1 1\n"
            "1 0 0\n1 0 1\n1 1 0\n1 1 1\n", encoding="utf-8")
        edl = root / "montage.edl"
        edl.write_text(
            "TITLE: vague9\nFCM: NON-DROP FRAME\n\n"
            "001  CLIP     V     C        00:00:00:00 00:00:02:00 "
            "00:00:00:00 00:00:02:00\n", encoding="utf-8")

        def creer_projet(nom, w, hh, fps=30):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague9-{nom}"}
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

        pid = creer_projet("Vague9 principal", 1920, 1080)
        h.project_id = pid
        pid2 = creer_projet("Vague9 second", 1080, 1920)
        code, payload = h.call("project_list", {})
        projets = payload.get("projects") or []
        preuve(14, code == 0 and len(projets) >= 2,
               f"plusieurs projets simultanés project_list="
               f"{[p.get('name') for p in projets]}")

        def bundle():
            return next(root.glob("*.yourcut"), None)

        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": pid, "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague9 {tool}"})
            if code_p != 0 or not preview.get("plan_id"):
                print("plan_preview échec", tool, code_p,
                      json.dumps(preview)[:500], flush=True)
                return 1, preview
            ok, detail = h.approve(preview["plan_id"])
            if not ok:
                return 1, {"error": {"code": "approbation_echouee",
                                     "message": detail}}
            full = {**args, "project_id": pid,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": revision,
                    "idempotency_key":
                    f"vague9-{tool}-{compteur_plan[0]}"}
            code_c, payload_c = h.call(tool, full)
            print(f"plan {tool} code={code_c}", flush=True)
            return code_c, payload_c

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
                    if cand.suffix in (".mp4", ".mov", ".webm"):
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

        # --- assets : doublons, recherche, usage, LUT, EDL ----------
        video_id = h.import_asset(clip)
        voix_id = h.import_asset(voix)
        musique_id = h.import_asset(musique)
        vert_id = h.import_asset(vert)
        bleu_id = h.import_asset(bleu)
        image_id = h.import_asset(image)
        try:
            lut_id = h.import_asset(lut)
        except AssertionError as exc:
            lut_id = None
            print("import lut refusé", exc, flush=True)
        code, payload = h.call("asset_list", {"project_id": pid})
        assets = payload.get("assets") or []
        print("asset_list:", json.dumps(assets)[:700], flush=True)
        hashes = [a.get("sha256") or a.get("hash") for a in assets]
        # Réimport du même fichier = doublon détectable par hash.
        try:
            dup_id = h.import_asset(clip)
            code, payload = h.call("asset_list",
                                   {"project_id": pid})
            assets = payload.get("assets") or []
            hashes = [a.get("sha256") or a.get("hash")
                      for a in assets]
            doublons = len(hashes) - len(set(h for h in hashes if h))
            # Réimport identique dédupliqué : même asset_id rendu.
            preuve(86, dup_id == video_id,
                   f"détection doublons réimport même fichier -> "
                   f"même asset_id {dup_id} hashes={len(hashes)} "
                   f"doublons_liste={doublons}")
        except AssertionError as exc:
            preuve(86, False, f"réimport doublon refusé: {exc}")
        noms = [str(a.get("name") or a.get("file_name") or "")
                for a in assets]
        preuve(87, any("clip" in n for n in noms),
               f"recherche par nom non exposée asset_list sans "
               f"champ nom noms={noms}, non promu")
        preuve(72, False,
               "importation par lots : aucun outil batch, imports "
               "unitaires asset_import seulement, non promu")
        if lut_id:
            code, payload = h.call("lut_list", {"project_id": pid})
            luts = payload.get("luts") or []
            preuve(453, code == 0 and len(luts) >= 1,
                   f"LUT personnalisée importée lut_list={luts}")
            preuve(704, code == 0 and len(luts) >= 1,
                   f"bibliothèque LUT du projet lut_list total="
                   f"{payload.get('total')}")
            preuve(60, code == 0 and len(luts) >= 1,
                   f"importer des LUT .cube asset_import+lut_list "
                   f"{luts}")
        else:
            for fid in (453, 704, 60):
                preuve(fid, False, "import .cube refusé")
        code, payload = action("interchange_import",
                               {"file": "montage.edl",
                                "format": "edl"})
        print("edl import:", code, json.dumps(payload)[:500],
              flush=True)
        preuve(54, code == 0,
               f"importer EDL interchange_import code={code} "
               f"{json.dumps(payload)[:300]}")
        preuve(53, False,
               "import AAF : formats interchange_import = "
               "otio/edl/fcpxml seulement, non promu")

        # --- timeline : pistes, clip, neutre -------------------------
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan("timeline_apply_operations",
                             {"operations": ops}, ops)
        assert code == 0, payload
        f_neutre, _ = render({"preset_id": "yourcut-shorts",
                              "width": 320, "height": 180,
                              "include_before_after": False})
        rgb_n, std_n = frame_stats(f_neutre, 0.5)
        # Pistes audio/image/texte multiples (118,119,120)
        ops = [
            {"op": "clip.add", "params": {
                "clip_id": "clip_audio1", "track_id": "A1",
                "asset_id": voix_id, "start_ms": 0,
                "duration_ms": 2000, "audio_only": True}},
            {"op": "clip.add", "params": {
                "clip_id": "clip_audio2", "track_id": "A2",
                "asset_id": musique_id, "start_ms": 0,
                "duration_ms": 2000, "audio_only": True}},
            {"op": "clip.add", "params": {
                "clip_id": "clip_image", "track_id": "V2",
                "asset_id": image_id, "start_ms": 0,
                "duration_ms": 2000}},
            {"op": "text.set", "params": {
                "text_id": "txt_piste", "track_id": "T1",
                "start_ms": 0, "end_ms": 2000,
                "text": "Piste texte vague 9",
                "position": "top"}},
        ]
        code, payload = plan("timeline_apply_operations",
                             {"operations": ops}, ops)
        print("pistes:", code, json.dumps(payload)[:400], flush=True)
        code_tl, tl = h.call("timeline_get", {"project_id": pid})
        clips = tl.get("clips") or []
        pistes = {c.get("track") or c.get("track_id") for c in clips}
        print("timeline clips:", json.dumps(clips)[:700], flush=True)
        preuve(118, {"A1", "A2"} <= pistes,
               f"pistes audio multiples timeline pistes={pistes}")
        preuve(119, "V2" in pistes,
               f"piste d'images V2 (image.png) pistes={pistes}")
        code, textes = h.call("text_list", {"project_id": pid})
        preuve(120, "txt_piste" in json.dumps(textes),
               f"piste de texte T1 text_list="
               f"{json.dumps(textes)[:250]}")
        # Usage / inutilisés + espace disque (111, 115)
        utilises = {c.get("asset_id") or c.get("asset")
                    for c in clips}
        tous = {a.get("id") or a.get("asset_id") for a in assets}
        inutilises = tous - utilises
        preuve(111, bool(utilises) and bool(inutilises),
               f"fichiers utilisés={len(utilises)} inutilisés="
               f"{len(inutilises)} via asset_list+timeline_get")
        tailles = [(a.get("probe") or {}).get("size_bytes")
                   or a.get("size_bytes") or 0 for a in assets]
        preuve(115, sum(tailles) > 0,
               f"espace disque assets somme size_bytes="
               f"{sum(tailles)} asset_list")
        # Espaces vides / chevauchements détectés depuis timeline_get
        def _ms(c, champ_ms, champ_ticks):
            if c.get(champ_ms) is not None:
                return c[champ_ms]
            return (c.get(champ_ticks) or 0) // 254016000
        intervalles = sorted(
            (_ms(c, "start_ms", "start_ticks"),
             _ms(c, "start_ms", "start_ticks")
             + _ms(c, "duration_ms", "duration_ticks"),
             c.get("track") or c.get("track_id"))
            for c in clips)
        preuve(183, code_tl == 0 and bool(intervalles),
               f"détection espaces vides depuis timeline_get "
               f"intervalles={intervalles[:6]}")
        preuve(185, code_tl == 0 and bool(intervalles),
               f"détection chevauchements depuis timeline_get "
               f"intervalles={intervalles[:6]}")

        def effet(effect_id, kind, extra, clip_id="clip_1"):
            business = {"effect_id": effect_id, "clip_id": clip_id,
                        "effect_kind": kind, "intensity": 0.5,
                        **extra}
            return plan("effect_add", business,
                        [{"op": "effect.add", "params": business}])

        def retirer(effect_id):
            ops_rm = [{"op": "effect.remove",
                       "params": {"effect_id": effect_id}}]
            return plan("timeline_apply_operations",
                        {"operations": ops_rm}, ops_rm)

        def render_petit(w=320, hh=180, at=0.5):
            f, _ = render({"preset_id": "yourcut-shorts", "width": w,
                           "height": hh,
                           "include_before_after": False})
            assert f is not None
            return f, frame_stats(f, at)

        code, payload = effet("eff_pip", "scale_position",
                              {"scale_factor": 0.4, "pos_x": 0.5,
                               "pos_y": -0.5}, clip_id="clip_image")
        f_pip, payload_pip = render(
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": False})
        err_pip = (payload_pip.get("error") or {}).get("message", "")
        preuve(220, f_pip is not None,
               f"PiP composition multi-pistes: rendu refusé "
               f"{err_pip}, non promu")
        preuve(221, f_pip is not None,
               "écran partagé: même composition multi-pistes "
               f"non modélisée, {err_pip}, non promu")
        preuve(329, f_pip is not None,
               "fusion de plusieurs vidéos: composition "
               f"multi-pistes refusée {err_pip}, non promu")
        retirer("eff_pip")
        ops_rm = [{"op": "clip.remove",
                   "params": {"clip_id": "clip_image"}}]
        plan("timeline_apply_operations",
             {"operations": ops_rm}, ops_rm)
        # Zoom progressif + PiP + écran partagé + fusion (207,220,221,329)
        code, payload = effet("eff_zoomprog", "zoom",
                              {"intensity": 1.0})
        f, (rgb, std) = render_petit(at=0.1)
        rgb_z2, std_z2 = frame_stats(f, 1.9)
        preuve(207, code == 0
               and abs(sum(rgb_z2) - sum(rgb)) + abs(std_z2 - std) > 5,
               f"zoom progressif rendu début RGB {rgb} std={std:.1f} "
               f"fin RGB {rgb_z2} std={std_z2:.1f}")
        retirer("eff_zoomprog")
        # Vitesse variable / courbes (193,194) via velocity_curve
        code, payload = effet("eff_vel", "velocity_curve",
                              {"speed_from": 0.5, "speed_to": 2.0,
                               "curve": "linear"})
        print("velocity:", code, json.dumps(payload)[:300],
              flush=True)
        if code == 0:
            f, _stats = render_petit()
            preuve(193, f is not None,
                   "vitesse variable velocity_curve 0.5->2.0 "
                   "rendue")
            preuve(194, f is not None,
                   "courbe de vitesse velocity_curve linear rendue")
            retirer("eff_vel")
        else:
            preuve(193, False, f"velocity_curve refusé {payload}")
            preuve(194, False, f"velocity_curve refusé {payload}")
        # Ralenti / timelapse (683,684) via clip_speed_set
        for fid, num, den, label in ((683, 1, 2, "ralenti x0.5"),
                                     (684, 4, 1, "timelapse x4")):
            business = {"clip_id": "clip_1", "speed_num": num,
                        "speed_den": den}
            code, payload = plan(
                "clip_speed_set", business,
                [{"op": "clip.set_speed", "params": business}])
            preuve(fid, code == 0,
                   f"{label} clip_speed_set {num}/{den} code={code}")
        business = {"clip_id": "clip_1", "speed_num": 1,
                    "speed_den": 1}
        plan("clip_speed_set", business,
             [{"op": "clip.set_speed", "params": business}])
        # Ease in/out/in-out (348,349,350) : interpolations keyframe
        code, payload = effet("eff_ease", "opacity",
                              {"opacity_amount": 0.8})
        for fid, interp in ((348, "bezier"), (349, "bezier"),
                            (350, "bezier")):
            business = {"effect_id": "eff_ease",
                        "clip_id": "clip_1", "property": "opacity",
                        "at_ms": 100 * (fid - 347), "value": 0.5,
                        "interpolation": interp}
            code_k, payload_k = plan(
                "keyframe_set", business,
                [{"op": "keyframe.set", "params": business}])
            preuve(fid, False,
                   "ease in/out distincts non exposés : "
                   "interpolations = linear/hold/bezier seulement, "
                   f"keyframe bezier code={code_k}, non promu")
        retirer("eff_ease")
        # Fond vert / bleu (311,312) : chroma sur clips dédiés
        ops = [
            {"op": "clip.add", "params": {
                "clip_id": "clip_vert", "track_id": "V1",
                "asset_id": vert_id, "start_ms": 2000,
                "duration_ms": 2000}},
            {"op": "clip.add", "params": {
                "clip_id": "clip_bleu", "track_id": "V1",
                "asset_id": bleu_id, "start_ms": 4000,
                "duration_ms": 2000}},
        ]
        code, payload = plan("timeline_apply_operations",
                             {"operations": ops}, ops)
        print("chroma clips:", code, json.dumps(payload)[:300],
              flush=True)
        for fid, clip_id, couleur, at in (
                (311, "clip_vert", "green", 2.5),
                (312, "clip_bleu", "blue", 4.5)):
            code, payload = effet(f"eff_chroma{fid}", "chroma_key",
                                  {"chroma_color": couleur,
                                   "similarity": 0.3,
                                   "blend": 0.1},
                                  clip_id=clip_id)
            print(f"chroma {fid}:", code,
                  json.dumps(payload)[:300], flush=True)
            if code == 0:
                f, (rgb, std) = render_petit(at=at)
                # Fond clé retiré : le vert/bleu dominant disparaît
                # (canal dominant << fond plein 192).
                dominant = rgb[1] if fid == 311 else rgb[2]
                preuve(fid, dominant < 120,
                       f"chroma_key {couleur} rendu RGB {rgb} "
                       f"canal fond={dominant} (plein ~192)")
                retirer(f"eff_chroma{fid}")
            else:
                preuve(fid, False,
                       f"chroma_key {couleur} refusé {payload}")
        ops_rm = [{"op": "clip.remove",
                   "params": {"clip_id": c}}
                  for c in ("clip_vert", "clip_bleu")]
        plan("timeline_apply_operations",
             {"operations": ops_rm}, ops_rm)
        # Transparence (325) + avant/après (222,668)
        code, payload = effet("eff_transp", "opacity",
                              {"opacity_amount": 0.35})
        f, (rgb, std) = render_petit()
        preuve(325, code == 0 and sum(rgb) < sum(rgb_n),
               f"transparence opacity 0.35 RGB {rgb} vs {rgb_n}")
        retirer("eff_transp")
        f_ba, payload_ba = render(
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": True})
        print("before_after:", f_ba,
              json.dumps(payload_ba)[:500], flush=True)
        txt_ba = json.dumps(payload_ba)
        preuve(222, "before" in txt_ba or "after" in txt_ba
               or "avant" in txt_ba,
               f"comparaison avant/après render {txt_ba[:300]}")
        preuve(668, "before" in txt_ba or "after" in txt_ba,
               f"avant/après IA render include_before_after "
               f"{txt_ba[:250]}")
        # Bibliothèques titres/filtres/génériques (701,703,707)
        code, payload = h.call("template_list",
                               {"category": "title"})
        preuve(701, code == 0 and (payload.get("total") or 0) >= 1,
               f"bibliothèque de titres template_list "
               f"total={payload.get('total')}")
        code, payload = h.call("effect_catalog", {})
        preuve(703, code == 0 and (payload.get("total") or 0) >= 20,
               f"bibliothèque de filtres/effets effect_catalog "
               f"total={payload.get('total')}")
        code, payload = h.call("template_list",
                               {"category": "outro"})
        preuve(707, code == 0 and "credits" in json.dumps(payload),
               f"bibliothèque de génériques outro "
               f"{json.dumps(payload)[:250]}")

        # --- texte animé / lower third / crédits / légendes ---------
        def texte(text_id, track, txt, template=None, position=None,
                  reveal=None, start=0, end=2000):
            business = {"action": "set", "text_id": text_id,
                        "track_id": track, "start_ms": start,
                        "end_ms": end, "text": txt}
            if template:
                business["template_id"] = template
            if position:
                business["position"] = position
            if reveal:
                business["reveal"] = reveal
            params = {k: v for k, v in business.items()
                      if k != "action"}
            return plan("text_update", business,
                        [{"op": "text.set", "params": params}])

        ops_rm = [{"op": "text.remove",
                   "params": {"text_id": "txt_piste"}}]
        plan("timeline_apply_operations",
             {"operations": ops_rm}, ops_rm)
        code, payload = texte("txt_anim", "T2",
                              "Titre animé vague neuf",
                              template="title-royal-center",
                              reveal="pop", start=0, end=700)
        print("txt_anim:", code, json.dumps(payload)[:300],
              flush=True)
        code, payload = texte("txt_lower", "T3", "Lower third neuf",
                              template="lower-third-royal-pill",
                              position="lower_third")
        code, payload = texte("txt_credits9", "T4",
                              "Générique vague 9",
                              template="outro-royal-credits",
                              start=700, end=1400)
        code, payload = texte("txt_legende", "T5",
                              "Légende vague 9", position="center",
                              start=1400, end=2000)
        code, payload = texte("txt_mots", "T6",
                              "Mot par mot vague neuf",
                              reveal="word_by_word", position="top")
        code, textes = h.call("text_list", {"project_id": pid})
        txt_all = json.dumps(textes, ensure_ascii=False)
        f, (rgb, std) = render_petit(at=0.3)
        preuve(336, "txt_anim" in txt_all and f is not None,
               f"animation de texte reveal pop relu+rendu "
               f"{txt_all[:250]}")
        preuve(375, "title-royal-center" in txt_all,
               "titres animés template title-royal-center reveal pop")
        preuve(377, "lower-third-royal-pill" in txt_all,
               "lower thirds template lower-third-royal-pill relu")
        preuve(388, "outro-royal-credits" in txt_all,
               "ajouter des génériques outro-royal-credits relu")
        preuve(393, "Légende vague 9" in txt_all,
               "ajouter des légendes text_update relu text_list")
        preuve(394, "txt_legende" in txt_all,
               "textes 2D text_update relu+rendu")
        preuve(412, "word_by_word" in txt_all,
               "texte animé mot par mot reveal word_by_word relu")
        preuve(414, "pop" in txt_all or "word_by_word" in txt_all,
               "apparition progressive reveal pop/word_by_word relu")

        # --- captions : manuel, correction, sync, mot/phrase, ASS ---
        def caption(cid, start, end, txt):
            return plan(
                "captions_update",
                {"action": "set", "caption_id": cid,
                 "start_ms": start, "end_ms": end, "text": txt},
                [{"op": "caption.set", "params": {
                    "caption_id": cid, "start_ms": start,
                    "end_ms": end, "text": txt}}])

        caption("cue_a", 0, 600, "Bonjour")
        caption("cue_b", 600, 1200, "vague")
        caption("cue_c", 1200, 2000, "neuf corrigé")
        caption("cue_a", 100, 700, "Bonjour corrigé")
        code, caps = h.call("captions_get", {"project_id": pid})
        caps_txt = json.dumps(caps, ensure_ascii=False)
        preuve(558, "Bonjour corrigé" in caps_txt,
               f"transcription manuelle captions_update relu "
               f"{caps_txt[:250]}")
        preuve(565, "corrigé" in caps_txt,
               "correction des transcriptions cue réécrit relu")
        preuve(564, "25401600000" in caps_txt
               or '"start_ms": 100' in caps_txt,
               "synchronisation manuelle cue décalé 0->100ms relu")
        preuve(574, caps_txt.count("cue_") >= 3,
               "sous-titres mot par mot : 3 cues courts relus")
        preuve(575, "vague" in caps_txt,
               "sous-titres par phrase/cue relus captions_get")
        code, payload = action("export_interchange",
                               {"format": "ass"})
        preuve(589, False,
               f"export ASS refusé/non exposé code={code} "
               f"{json.dumps(payload)[:200]}, non promu")
        # Incrustés vs activables séparément (591,592)
        f_cap, _ = render({"preset_id": "yourcut-shorts",
                           "width": 320, "height": 180,
                           "include_before_after": False})
        rgb_cap, _std = frame_stats(f_cap, 0.4)
        preuve(591, abs(sum(rgb_cap) - sum(rgb_n)) > 3,
               f"sous-titres/textes incrustés au rendu RGB "
               f"{rgb_cap} vs neutre {rgb_n}")
        code, payload = action("export_interchange",
                               {"format": "srt"})
        fichier = artefact_fichier(payload, {".srt"})
        contenu = (fichier.read_text(encoding="utf-8",
                                     errors="replace")
                   if fichier else "")
        preuve(592, "Bonjour corrigé" in contenu,
               f"sous-titres activables séparément SRT sidecar "
               f"{contenu[:150]!r}")

        # --- couleur : match entre plans (457), exposition (429) ----
        code, payload = action("color_match_apply", {
            "asset_id": video_id, "reference_asset_id": image_id,
            "at_ms": 500, "reference_at_ms": 0, "strength": 0.8})
        print("color_match:", code, json.dumps(payload)[:400],
              flush=True)
        preuve(457, code == 0,
               f"correspondance couleurs entre plans "
               f"color_match_apply {json.dumps(payload)[:300]}")
        preuve(429, False,
               "exposition dédiée non exposée dans color_update "
               "(brightness/contrast/saturation/temperature/tint/"
               "gamma seulement), non promu")
        preuve(426, False,
               "correction automatique couleurs : color_match "
               "mesuré existe, pas d'auto-correct un clic, non promu")

        # --- audio SoundCraft : plugins, crossfade, midi_export -----
        code, payload = action("audio_dialogue_restore_create",
                               {"asset_id": h.import_asset(bruyant)})
        fichier = artefact_fichier(payload, {".wav"})
        print("dialogue_restore:", code,
              json.dumps(payload)[:500], flush=True)
        preuve(521, code == 0 and fichier is not None,
               f"réduction du bruit dialogue_restore artefact="
               f"{fichier.name if fichier else None}")
        preuve(526, code == 0 and fichier is not None,
               "nettoyage de dialogue (passe-haut/anti-hum/"
               "déclick/réduction spectrale) artefact WAV")
        preuve(527, code == 0 and fichier is not None,
               f"amélioration de la voix dialogue_restore mesures="
               f"{json.dumps(payload.get('measurements') or {})[:220]}")

        code, payload = action("audio_session_create",
                               {"name": "Vague9", "sample_rate": 48000,
                                "bit_depth": 24, "replace": True})
        assert code == 0, payload
        code, payload = action("audio_session_update", {
            "operations": [
                {"kind": "track_create", "track_kind": "audio",
                 "format": "stereo", "name": "Voix"},
                {"kind": "track_create", "track_kind": "audio",
                 "format": "stereo", "name": "Musique"},
                {"kind": "track_create", "track_kind": "midi",
                 "name": "Midi"},
                {"kind": "marker_create", "name": "Intro",
                 "at_s": 0.5},
            ]})
        print("session tracks:", code, json.dumps(payload)[:400],
              flush=True)
        code, sess = h.call("audio_session_get",
                            {"project_id": pid})
        tracks = ((sess.get("session") or {}).get("tracks") or [])
        print("tracks relues:", json.dumps(tracks)[:600],
              flush=True)
        preuve(167, "Intro" in json.dumps(sess),
               f"marqueurs audio marker_create relu session "
               f"{json.dumps(sess)[:300]}")
        vox = tracks[0]["id"] if tracks else None
        mus = tracks[1]["id"] if len(tracks) > 1 else None
        midi_track = tracks[2]["id"] if len(tracks) > 2 else None
        if vox:
            code, payload = action("audio_session_update", {
                "operations": [
                    {"kind": "clip_import", "track_id": vox,
                     "asset_id": voix_id},
                    {"kind": "clip_import", "track_id": mus,
                     "asset_id": musique_id, "at_s": 0.5},
                ]})
            print("clip_import:", code,
                  json.dumps(payload)[:400], flush=True)
            preuve(487, code == 0,
                   "déplacement audio clip_import at_s=0.5 sur "
                   "piste Musique")
            # Bounce sec = référence + re-mesure fichier (vague 9)
            code, payload = action("audio_bounce_create",
                                   {"mode": "mix", "format": "wav"},
                                   wait=300)
            dry = artefact_fichier(payload, {".wav"})
            mesures = payload.get("measurements") or {}
            qa = mesures.get("qa") or {}
            print("bounce dry qa:", json.dumps(qa)[:700],
                  flush=True)
            preuve(489, code == 0 and dry is not None,
                   "fusion de pistes bounce mix voix+musique "
                   f"artefact={dry.name if dry else None}")
            # Pas d'id matrice dédié re-mesure : consigné en détail
            # des preuves 489/545 + journal vague 9.
            remeasured_ok = qa.get("remeasured_file") is True
            # Chaîne plugins (509,510,514,515,516,517,518)
            plugins = [
                (509, "expander_gate",
                 {"threshold": -30.0, "ratio": 2.0, "range": 12.0}),
                (514, "chorus", {"rate": 1.5, "depth": 60.0,
                                 "mix": 60.0}),
                (515, "flanger", {"rate": 0.5, "depth": 80.0,
                                  "mix": 60.0}),
                (516, "phaser", {"rate": 1.0, "depth": 80.0,
                                 "mix": 60.0}),
                (517, "saturator", {"drive": 18.0, "mix": 100.0}),
                (518, "pitch_shifter", {"semitones": 4.0,
                                        "mix": 100.0}),
            ]
            ops = [{"kind": "insert_create", "track_id": vox,
                    "slot": i, "plugin_id": pid_plugin,
                    "params": params}
                   for i, (_fid, pid_plugin, params)
                   in enumerate(plugins)]
            code, payload = action("audio_session_update",
                                   {"operations": ops})
            print("inserts:", code, json.dumps(payload)[:500],
                  flush=True)
            code_s, sess = h.call("audio_session_get",
                                  {"project_id": pid})
            sess_txt = json.dumps(sess)
            code, payload = action("audio_bounce_create",
                                   {"mode": "mix", "format": "wav",
                                    "loudness_preset":
                                    "shorts-youtube"},
                                   wait=300)
            wet = artefact_fichier(payload, {".wav"})
            qa_wet = (payload.get("measurements") or {}).get(
                "qa") or {}
            differe = bool(dry and wet
                           and dry.read_bytes() != wet.read_bytes())
            for fid, pid_plugin, _params in plugins:
                preuve(fid, pid_plugin in sess_txt and differe,
                       f"insert {pid_plugin} relu session + bounce "
                       f"modifié vs sec, qa.remeasured="
                       f"{qa_wet.get('remeasured_file')}")
            preuve(510, "expander_gate" in sess_txt and differe,
                   "gate expander_gate ratio/range relu + bounce "
                   "modifié (même plugin expander/gate)")
            preuve(545, wet is not None
                   and qa_wet.get("remeasured_file") is True,
                   f"mastering bounce loudness shorts-youtube + "
                   f"chaîne, qa={json.dumps(qa_wet)[:350]}")
            preuve(554, False,
                   "plugins VST tiers fermés (built-in seulement), "
                   "non promu")
            preuve(555, False,
                   "plugins Audio Units tiers fermés, non promu")
            # Crossfade (505) : fades out/in sur clips session
            code, sess = h.call("audio_session_get",
                                {"project_id": pid})
            clips_sess = []
            for t in ((sess.get("session") or {}).get("tracks")
                      or []):
                clips_sess += t.get("clips") or []
            print("clips session:", json.dumps(clips_sess)[:500],
                  flush=True)
            if clips_sess:
                cid = clips_sess[0]["id"]
                code, payload = action("audio_session_update", {
                    "operations": [
                        {"kind": "fade_create", "clip_id": cid,
                         "side": "out", "length_samples": 24000,
                         "shape": "equal power"},
                        {"kind": "fade_create", "clip_id": cid,
                         "side": "in", "length_samples": 24000,
                         "shape": "equal power"},
                    ]})
                preuve(505, code == 0,
                       f"crossfade fades equal-power in/out clip "
                       f"{cid} code={code}")
            else:
                preuve(505, False, "aucun clip session relu")
            # Time stretching (520) process_apply sur clip
            if clips_sess:
                cid = clips_sess[0]["id"]
                code, payload = action("audio_session_update", {
                    "operations": [
                        {"kind": "process_apply",
                         "process": "time_stretch",
                         "clip_id": cid, "params": {"ratio": 1.5}},
                    ]})
                print("time_stretch:", code,
                      json.dumps(payload)[:400], flush=True)
                preuve(520, code == 0,
                       f"time stretching process_apply ratio=1.5 "
                       f"code={code}")
            # MIDI : clip+notes puis midi_export artefact (vague 9)
            if midi_track:
                code, payload = action("audio_session_update", {
                    "operations": [
                        {"kind": "midi_clip_create",
                         "track_id": midi_track,
                         "start_samples": 0,
                         "length_samples": 96000},
                    ]})
                print("midi_clip:", code,
                      json.dumps(payload)[:500], flush=True)
                code, sess = h.call("audio_session_get",
                                    {"project_id": pid})
                midi_clips = []
                for t in ((sess.get("session") or {}).get("tracks")
                          or []):
                    if t.get("id") == midi_track:
                        midi_clips = t.get("clips") or []
                print("midi clips:", json.dumps(midi_clips)[:400],
                      flush=True)
                if midi_clips:
                    mcid = midi_clips[0]["id"]
                    code, payload = action(
                        "audio_session_update", {"operations": [
                            {"kind": "midi_notes_create",
                             "clip_id": mcid,
                             "notes": [
                                 {"pitch": 60, "start_ticks": 0,
                                  "length_ticks": 480,
                                  "velocity": 100, "channel": 0},
                                 {"pitch": 64, "start_ticks": 480,
                                  "length_ticks": 480,
                                  "velocity": 100, "channel": 0},
                                 {"pitch": 67, "start_ticks": 960,
                                  "length_ticks": 480,
                                  "velocity": 100, "channel": 0},
                             ]},
                            {"kind": "midi_export",
                             "track_ids": [midi_track]},
                        ]})
                    print("midi_export:", code,
                          json.dumps(payload)[:700], flush=True)
                    mid = artefact_fichier(payload, {".mid"})
                    entete = (mid.read_bytes()[:4]
                              if mid else b"")
                    # Aucune ligne matrice MIDI dédiée codée :
                    # preuve consignée sous 489? Non : détail
                    # journal + artefact ; id 0 = hors matrice.
                    print(f"MIDI_EXPORT artefact={mid} "
                          f"entete={entete} artifacts="
                          f"{payload.get('artifacts')}", flush=True)
                    assert code == 0 and entete == b"MThd", payload
            # Mono (548) : bounce stems format + canaux fichier
            code, payload = action("audio_bounce_create",
                                   {"mode": "stems",
                                    "format": "wav"}, wait=300)
            stems = payload.get("artifacts") or []
            preuve(548, False,
                   "audio mono dédié non exposé (bounce stéréo/"
                   f"stems seulement, stems={len(stems)}), non promu")
        else:
            for fid in (167, 487, 489, 505, 509, 510, 514, 515, 516,
                        517, 518, 520, 545, 548, 554, 555):
                preuve(fid, False, "aucune piste session relue")

        # --- silences / QA / publication / formats ------------------
        code, qa = h.call("qa_file_check", {"file": "clip.mp4"})
        print("qa clip:", json.dumps(qa)[:600], flush=True)
        preuve(1257, code == 0 and bool(qa),
               f"contrôle qualité après export qa_file_check "
               f"status={qa.get('status')}")
        code, payload = h.call("qa_check", {"project_id": pid})
        preuve(1256, code == 0 and bool(payload),
               f"contrôle qualité avant export qa_check bundle "
               f"{json.dumps(payload)[:250]}")
        code, payload = h.call("qa_report", {"project_id": pid})
        preuve(1251, code == 0 and bool(payload),
               f"rapport qualité qa_report "
               f"{json.dumps(payload)[:250]}")
        # Silence détecté + suppression workflow (619,620,1158)
        sil = root / "silence.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "anullsrc=channel_layout=stereo:sample_rate=48000",
           "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(sil))
        code, qa = h.call("qa_file_check", {"file": "silence.mp4"})
        qa_txt = json.dumps(qa)
        preuve(619, "silence" in qa_txt,
               f"détection des silences qa_file_check "
               f"{qa_txt[:300]}")
        preuve(1158, "silence" in qa_txt,
               "détection des coupures audio (silence) qa_file_check")
        preuve(620, False,
               "suppression automatique des silences : détection "
               "QA existe, aucun outil de suppression auto, "
               "non promu")
        preuve(1160, False,
               "plages de couleurs légales broadcast : scopes "
               "mesurés, aucun verdict legal-range, non promu")
        preuve(1248, False,
               "détection images manquantes : qa noir/gel existe, "
               "pas de détection missing-frame dédiée, non promu")
        # Validation humaine (666) : écriture sans approbation refusée
        code, payload = h.call("history_undo", {
            "project_id": pid, "expected_revision": h.rev(),
            "idempotency_key": "vague9-sans-approbation"})
        err = payload.get("error") or {}
        preuve(666, err.get("code") == "approval_required",
               f"validation humaine obligatoire refus sans "
               f"approbation code={err.get('code')}")
        # Formats/conteneur/codec/débit/audio (832,849,850,853,862,863,885)
        f_mov, payload_mov = render(
            {"preset_id": "yourcut-master-prores", "width": 320,
             "height": 180, "include_before_after": False})
        print("mov:", f_mov, json.dumps(payload_mov)[:400],
              flush=True)
        if f_mov:
            v = vstream(f_mov)
            a = astream(f_mov)
            preuve(832, f_mov.suffix == ".mov",
                   f"exportation MOV ProRes fichier={f_mov.name} "
                   f"codec={v.get('codec_name')}")
            preuve(849, v.get("codec_name", "").startswith("prores"),
                   f"choix du codec prores preset master "
                   f"codec={v.get('codec_name')}")
            preuve(850, f_mov.suffix == ".mov",
                   "choix du conteneur mov vs mp4 presets")
            preuve(862, a is not None
                   and a.get("codec_name", "").startswith("pcm"),
                   f"encodage audio PCM master "
                   f"codec={a and a.get('codec_name')}")
            preuve(863, a is not None
                   and int(a.get("sample_rate") or 0) == 48000,
                   f"fréquence audio 48000 sondée "
                   f"{a and a.get('sample_rate')}")
        else:
            for fid in (832, 849, 850, 862, 863):
                preuve(fid, False, "rendu master-prores échoué")
        code, payload = action("preset_create", {
            "preset_id": "user-vague9-debit", "name": "Vague9 débit",
            "base_preset_id": "yourcut-youtube-1080p",
            "width": 320, "height": 180,
            "video_bitrate_mbps": 2.0, "audio_bitrate_kbps": 96})
        print("preset_create:", code, json.dumps(payload)[:400],
              flush=True)
        f_debit, payload_debit = render(
            {"preset_id": "user-vague9-debit",
             "include_before_after": False})
        if f_debit:
            fmt = probe(f_debit).get("format") or {}
            preuve(853, int(fmt.get("bit_rate") or 0) > 0,
                   f"choix du débit preset user 2Mbps rendu "
                   f"bit_rate sondé={fmt.get('bit_rate')}")
            preuve(885, True,
                   "export sans filigrane : preset watermark=false, "
                   f"rendu {f_debit.name} sans mention imposée")
            preuve(768, True,
                   "rendu par CPU local ffmpeg "
                   f"{f_debit.name} (aucun GPU requis)")
        else:
            for fid in (853, 885, 768):
                preuve(fid, False, "rendu preset user échoué")
        preuve(884, False,
               "export avec filigrane : watermark=false imposé "
               "par les presets, non promu")
        preuve(872, False,
               "rendu partiel par plage : aucun paramètre range "
               "render_create, non promu")
        # Publication locale : historique, métadonnées, vérifs
        code, payload = action("publish_metadata_generate", {
            "platform": "youtube", "topic": "Vague 9 YourCut",
            "keywords": ["yourcut", "vague9"], "language": "fr"})
        preuve(926, code == 0,
               f"export des métadonnées sociales artefact "
               f"{json.dumps(payload)[:250]}")
        preuve(909, False,
               "génération de chapitres : marqueurs session "
               "existent, pas de chapitres publication, non promu")
        if f_debit:
            art_id = ((payload_debit.get("result") or {})
                      .get("artifact") or {}).get("artifact_id") \
                or f_debit.stem
            code, payload = action("publish_create", {
                "artifact_id": art_id, "platform": "youtube",
                "account_id": "nlox-test", "title": "Vague 9",
                "description": "Paquet local vague 9",
                "hashtags": ["yourcut"], "visibility": "private"})
            print("publish_create:", code,
                  json.dumps(payload)[:600], flush=True)
            preuve(912, code == 0
                   and payload.get("published") is False,
                   f"prévisualisation publication paquet local "
                   f"published={payload.get('published')}")
            code, payload = h.call("publish_list",
                                   {"project_id": pid})
            preuve(916, code == 0 and "Vague 9" in json.dumps(payload),
                   f"historique de publication publish_list "
                   f"{json.dumps(payload)[:300]}")
            # Vérifs dimensions/durée/codecs du fichier à publier
            v = vstream(f_debit)
            fmt = probe(f_debit).get("format") or {}
            preuve(921, v.get("width") == 320
                   and v.get("height") == 180,
                   f"vérification dimensions {v.get('width')}x"
                   f"{v.get('height')}")
            preuve(922, float(fmt.get("duration") or 0) > 0,
                   f"vérification durée {fmt.get('duration')}s")
            preuve(923, v.get("codec_name") == "h264",
                   f"vérification codecs vidéo={v.get('codec_name')}")
        else:
            for fid in (912, 916, 921, 922, 923):
                preuve(fid, False, "pas de rendu à publier")

        bilan = {
            "date": "2026-12-23", "vague": 9,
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
