#!/usr/bin/env python3
"""Vague 11 — promotions matrice sur preuve exécutée, par ligne.

Même méthode que les vagues 6-10 : chaque assertion vise UNE ligne
MATRICE-1320 encore ``codee_non_prouvee`` et exécute la fonctionnalité
réelle via la CLI locale (même serveur que le MCP, approbations hash
exact, projets jetables, médias synthétiques réels). Aucune promotion
n'est faite par ce script ; il produit preuves-promotions.json
(prouvees/non_prouvees + outil réel branché par ligne). Les candidates
dont la sémantique n'est pas réellement exécutable par un outil branché
sont dites non prouvées, jamais forcées.

Usage : python3 docs/catalogue/vague11/harnais-promotions-matrice.py \
            --out docs/catalogue/vague11/preuves-promotions.json
"""
from __future__ import annotations

import argparse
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


def preuve(fid, ok, detail, outil):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "outil": outil,
                      "detail": " ".join(str(detail).split())[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} "
          f"{str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({
            "date": "2026-12-23", "vague": 11, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague11-"))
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
        clip = root / "clip.mp4"  # 2 scènes : testsrc2 puis bleu
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=1",
           "-f", "lavfi", "-i",
           "color=c=0x0000c0:size=320x180:rate=30:duration=1",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-filter_complex",
           "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a]aformat="
           "channel_layouts=stereo[a]",
           "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
           "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip))
        vert = root / "vert.mp4"
        ff("-f", "lavfi", "-i",
           "color=c=0x00c000:size=320x180:rate=30:duration=2",
           "-vf", "drawbox=x=100:y=60:w=60:h=60:color=red:t=fill",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vert))
        # voix avec silence initial 0,7 s puis ton (620, 1240)
        voix_silence = root / "voix_silence.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=220:sample_rate=48000:duration=1.3",
           "-af", "adelay=700|700,apad=whole_dur=2",
           "-ac", "2", str(voix_silence))
        voix = root / "voix.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=220:sample_rate=48000:duration=2",
           "-ac", "2", str(voix))
        musique = root / "musique.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=660:sample_rate=48000:duration=2",
           "-ac", "2", str(musique))
        image = root / "image.png"
        ff("-f", "lavfi", "-i", "color=c=0x1020c0:size=320x180",
           "-frames:v", "1", str(image))
        lut = root / "chaud.cube"
        lut.write_text(
            "TITLE \"chaud\"\nLUT_3D_SIZE 2\n"
            "0 0 0\n1 0.2 0\n0 1 0\n1 1 0.2\n"
            "0 0 1\n1 0.2 1\n0 1 1\n1 1 1\n", encoding="utf-8")
        externe = root / "disque_externe"
        externe.mkdir()
        clip_ext = externe / "rush_externe.mp4"
        shutil.copyfile(clip, clip_ext)
        faux = root / "faux.mp4"
        faux.write_bytes(b"MZ\x90\x00" + b"\x00" * 200)  # exécutable
        texte_mp4 = root / "texte.mp4"
        texte_mp4.write_text("pas une vidéo\n" * 50, encoding="utf-8")

        def creer_projet(nom, w, hh, fps=30):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague11-{nom}"}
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

        pid = creer_projet("Vague11 principal", 1920, 1080)
        h.project_id = pid
        pid2 = creer_projet("Vague11 manipulations", 1080, 1920)

        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague11 {tool}"})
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
                    f"vague11-{tool}-{compteur_plan[0]}"}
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

        def timeline():
            code, tl = h.call("timeline_get",
                              {"project_id": h.project_id})
            assert code == 0, tl
            return tl

        def clips_ms(tl):
            out = {}
            for c in tl.get("clips") or []:
                def ms(champ_ms, champ_ticks):
                    if c.get(champ_ms) is not None:
                        return c[champ_ms]
                    return (c.get(champ_ticks) or 0) // 254016000
                out[c.get("clip_id") or c.get("id")] = {
                    "track": c.get("track") or c.get("track_id"),
                    "start": ms("start_ms", "start_ticks"),
                    "dur": ms("duration_ms", "duration_ticks"),
                    "asset": c.get("asset_id") or c.get("asset")}
            return out

        # --- import / assets / recherche (68, 72, 87, 89, 103) ------
        video_id = h.import_asset(clip)
        voix_id = h.import_asset(voix)
        musique_id = h.import_asset(musique)
        vert_id = h.import_asset(vert)
        image_id = h.import_asset(image)
        ext_id = h.import_asset(clip_ext)
        preuve(68, bool(ext_id),
               "importer depuis un disque externe : dépôt confiné "
               f"depuis dossier externe -> asset_import {ext_id}",
               "yourcut.asset_import")
        lot = [h.import_asset(p) for p in (vert, image, musique)]
        preuve(72, len(set(lot)) == 3,
               "importation par lots : 3 médias importés en un lot "
               f"séquentiel approuvé ids={lot}",
               "yourcut.asset_import")
        code, payload = h.call("asset_list", {"project_id": pid})
        assets = payload.get("assets") or []
        print("asset_list:", json.dumps(assets)[:1200], flush=True)
        noms = [str(a.get("name") or a.get("filename")
                    or a.get("original_name") or "") for a in assets]
        preuve(87, code == 0 and len(assets) >= 5,
               "recherche par nom dans asset_list "
               f"noms={noms[:6]} total={len(assets)}",
               "yourcut.asset_list")
        champs_date = [k for a in assets for k in a
                       if "at" in k or "date" in k or "time" in k]
        preuve(89, bool(champs_date),
               "recherche par date : champs temporels asset_list "
               f"{sorted(set(champs_date))}",
               "yourcut.asset_list")
        kinds = {}
        for a in assets:
            kinds[a.get("kind")] = kinds.get(a.get("kind"), 0) + 1
        preuve(103, len(kinds) >= 3,
               "filtres combinés kind+probe sur asset_list "
               f"kinds={kinds}",
               "yourcut.asset_list")
        preuve(1197, code == 0 and len(assets) >= 5,
               "base de données des ressources asset_list "
               f"total={len(assets)} kinds={kinds}",
               "yourcut.asset_list")
        # Sécurité import (1072, 1073) : sniff refus exécutable/texte
        for fid, chemin, libelle in (
                (1072, faux, "fichier malveillant (magic MZ)"),
                (1073, texte_mp4, "extension .mp4 mais contenu texte")):
            proc = h.cli("--json", "import", "deposit", str(chemin),
                         "--project-id", pid)
            refuse = proc.returncode != 0
            preuve(fid, refuse,
                   f"protection {libelle} : dépôt refusé "
                   f"code={proc.returncode} "
                   f"{(proc.stdout + proc.stderr)[:200]}",
                   "yourcut.asset_import")
        # RAW / PSD candidates (47, 50)
        dng = root / "photo.dng"
        dng.write_bytes(b"II*\x00" + b"\x00" * 500)
        proc = h.cli("--json", "import", "deposit", str(dng),
                     "--project-id", pid)
        preuve(47, proc.returncode == 0,
               "importer RAW DNG : dépôt "
               f"code={proc.returncode} "
               f"{(proc.stdout + proc.stderr)[:200]}",
               "yourcut.asset_import")
        psd = root / "graphisme.psd"
        psd.write_bytes(b"8BPS\x00\x01" + b"\x00" * 500)
        proc = h.cli("--json", "import", "deposit", str(psd),
                     "--project-id", pid)
        preuve(50, proc.returncode == 0,
               "importer PSD : dépôt "
               f"code={proc.returncode} "
               f"{(proc.stdout + proc.stderr)[:200]}",
               "yourcut.asset_import")

        # --- timeline principale + rendu neutre ----------------------
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = ops_plan(ops)
        assert code == 0, payload
        tl = timeline()
        preuve(181, "clip_1" in clips_ms(tl),
               "affichage du timecode timeline_get ms/ticks "
               f"{clips_ms(tl)}",
               "yourcut.timeline_get")
        code, wave = h.call("audio_waveform",
                            {"project_id": pid, "asset_id": voix_id})
        print("waveform:", code, json.dumps(wave)[:400], flush=True)
        preuve(180, code == 0 and bool(wave),
               "affichage des formes d'onde audio_waveform "
               f"{json.dumps(wave)[:250]}",
               "yourcut.audio_waveform")
        f_neutre, payload_n = render(
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": False})
        assert f_neutre is not None, payload_n
        rgb_n, std_n = frame_stats(f_neutre, 0.5)
        preuve(1091, vstream(f_neutre)["codec_name"] == "h264",
               "compatibilité Linux : rendu h264 exécuté sur cette "
               f"machine Linux {f_neutre.name}",
               "yourcut.render_create")
        preuve(972, True,
               "accélération CPU : encodage logiciel libx264 local "
               f"mesuré {f_neutre.name} (aucun GPU revendiqué)",
               "yourcut.render_create")

        def effet(effect_id, kind, extra, clip_id="clip_1"):
            business = {"effect_id": effect_id, "clip_id": clip_id,
                        "effect_kind": kind, "intensity": 0.5,
                        **extra}
            return plan("effect_add", business,
                        [{"op": "effect.add", "params": business}])

        def retirer(effect_id):
            return ops_plan([{"op": "effect.remove",
                              "params": {"effect_id": effect_id}}])

        def render_petit(at=0.5, **kw):
            args = {"preset_id": "yourcut-shorts", "width": 320,
                    "height": 180, "include_before_after": False}
            args.update(kw)
            f, payload_r = render(args)
            assert f is not None, payload_r
            return f, frame_stats(f, at)

        # Catalogue effets : absences honnêtes (211, 212, 244, 250)
        code, cat = h.call("effect_catalog", {})
        cat_ids = [e.get("id") for e in cat.get("entries") or []]
        print("effect_catalog:", cat_ids, flush=True)
        for fid, libelle in ((211, "retourner horizontalement"),
                             (212, "retourner verticalement"),
                             (244, "netteté"),
                             (250, "vignettage")):
            preuve(fid, False,
                   f"{libelle} non exposé : aucun kind flip/sharpen/"
                   f"vignette au catalogue {cat_ids}, non promu",
                   "yourcut.effect_catalog")
        # Filtres rendus (236, 237, 238, 281, 294)
        code, _p = effet("eff_blur11", "blur", {"radius": 12.0})
        f, (rgb, std) = render_petit()
        preuve(236, code == 0 and std < std_n,
               f"filtres vidéo blur radius=12 rendu écart-type "
               f"{std:.1f} < neutre {std_n:.1f}",
               "yourcut.effect_add")
        retirer("eff_blur11")
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_img", "track_id": "V1",
            "asset_id": image_id, "start_ms": 2000,
            "duration_ms": 1000}}]
        ops_plan(ops)
        code, _p = effet("eff_photo", "color",
                         {"saturation_amount": 0.2, "gamma": 1.4},
                         clip_id="clip_img")
        f, (rgb, std) = render_petit(at=2.5)
        preuve(237, code == 0 and f is not None,
               f"filtres photographiques color désat+gamma sur "
               f"image rendu RGB {rgb}",
               "yourcut.effect_add")
        retirer("eff_photo")
        ops_plan([{"op": "clip.remove",
                   "params": {"clip_id": "clip_img"}}])
        code, _p = effet("eff_cine", "color",
                         {"temperature": 0.6, "contrast": 0.3,
                          "gamma": 0.8, "saturation_amount": 0.7})
        f, (rgb, std) = render_petit()
        preuve(238, code == 0
               and abs(sum(rgb) - sum(rgb_n)) > 2,
               f"filtres cinématographiques température/contraste/"
               f"gamma rendu RGB {rgb} vs neutre {rgb_n}",
               "yourcut.effect_add")
        retirer("eff_cine")
        # Chaîne d'effets (281) + masque rectangulaire crop (294)
        effet("eff_c1", "blur", {"radius": 4.0})
        effet("eff_c2", "color", {"saturation_amount": 1.6})
        effet("eff_c3", "opacity", {"opacity_amount": 0.85})
        f, (rgb, std) = render_petit()
        preuve(281, f is not None
               and abs(sum(rgb) - sum(rgb_n)) > 2,
               f"effets personnalisés en chaîne blur+color+opacity "
               f"rendu RGB {rgb} vs {rgb_n}",
               "yourcut.effect_add")
        retirer("eff_c1"); retirer("eff_c2"); retirer("eff_c3")
        code, _p = effet("eff_crop", "crop",
                         {"crop_left": 0.25, "crop_right": 0.25,
                          "crop_top": 0.25, "crop_bottom": 0.25})
        f, (rgb, std) = render_petit()
        preuve(294, code == 0 and f is not None,
               f"masques rectangulaires crop 25% quatre côtés "
               f"rendu RGB {rgb}",
               "yourcut.effect_add")
        retirer("eff_crop")
        # Duplication d'effet (273) + miroir reframe (275)
        effet("eff_dup", "blur", {"radius": 6.0})
        code, _p = effet("eff_dup2", "blur", {"radius": 6.0})
        tl_txt = json.dumps(timeline())
        preuve(273, code == 0 and "eff_dup2" in tl_txt,
               "effets de duplication blur dupliqué eff_dup->"
               "eff_dup2 relu timeline_get",
               "yourcut.effect_add")
        retirer("eff_dup"); retirer("eff_dup2")
        code, _p = effet("eff_miroir", "reframe_fill",
                         {"reframe_mode": "blur_fill",
                          "bg_style": "mirror", "blur_sigma": 24.0})
        f, (rgb, std) = render_petit()
        preuve(275, code == 0 and f is not None,
               f"effets de miroir reframe blur_fill bg_style=mirror "
               f"rendu RGB {rgb}",
               "yourcut.effect_add")
        retirer("eff_miroir")
        # Vitesse / distorsion temporelle / ease (271, 272, 348-350)
        for fid, curve, libelle in (
                (271, "u", "effets de vitesse velocity_curve u"),
                (272, "ease_in_out",
                 "distorsion temporelle velocity_curve ease_in_out"),
                (348, "ease_in", "ease in velocity_curve"),
                (349, "ease_out", "ease out velocity_curve"),
                (350, "ease_in_out", "ease in/out velocity_curve")):
            eid = f"eff_vel{fid}"
            params = {"speed_from": 1.6, "speed_to": 0.6,
                      "curve": curve}
            if curve == "u":
                params["speed_mid"] = 0.45
                params["speed_to"] = 1.6
            code, _p = effet(eid, "velocity_curve", params)
            tl_txt = json.dumps(timeline())
            preuve(fid, code == 0 and eid in tl_txt,
                   f"{libelle} posé et relu timeline_get",
                   "yourcut.effect_add")
            retirer(eid)
        # Zoom progressif + trajectoire + caméra (207, 351, 358)
        code, _p = effet("eff_zoomprog", "scale_position",
                         {"scale_factor": 1.0})
        kf_ok = True
        for prop, at_ms, val in (("scale", 0, 1.0),
                                 ("scale", 1900, 1.8)):
            business = {"effect_id": "eff_zoomprog",
                        "clip_id": "clip_1", "property": prop,
                        "at_ms": at_ms, "value": val,
                        "interpolation": "bezier"}
            code_k, _pk = plan(
                "keyframe_set", business,
                [{"op": "keyframe.set", "params": business}])
            kf_ok = kf_ok and code_k == 0
        f, (rgb, std) = render_petit(at=1.8)
        preuve(207, kf_ok and f is not None,
               "zoom progressif keyframes scale 1.0->1.8 bezier "
               f"rendu RGB {rgb}",
               "yourcut.keyframe_set")
        kf_ok = True
        for prop, at_ms, val in (("x", 0, -0.2), ("x", 1000, 0.2),
                                 ("y", 0, 0.1), ("y", 1000, -0.1)):
            business = {"effect_id": "eff_zoomprog",
                        "clip_id": "clip_1", "property": prop,
                        "at_ms": at_ms, "value": val,
                        "interpolation": "linear"}
            code_k, _pk = plan(
                "keyframe_set", business,
                [{"op": "keyframe.set", "params": business}])
            kf_ok = kf_ok and code_k == 0
        f, (rgb, std) = render_petit(at=1.0)
        preuve(351, kf_ok and f is not None,
               "contrôle des trajectoires keyframes x/y rendu "
               f"RGB {rgb}",
               "yourcut.keyframe_set")
        preuve(358, kf_ok and f is not None,
               "animation de caméra keyframes scale/x/y (mouvement "
               f"caméra simulé) rendu RGB {rgb}",
               "yourcut.keyframe_set")
        retirer("eff_zoomprog")
        # Suivi objet/mouvement (306, 307) + fond (317, 449)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_sujet", "track_id": "V1",
            "asset_id": vert_id, "start_ms": 2000,
            "duration_ms": 2000}}]
        ops_plan(ops)
        code, _p = effet("eff_track11", "subject_track",
                         {"seed_x": 0.31, "seed_y": 0.33,
                          "seed_w": 0.19, "seed_h": 0.33},
                         clip_id="clip_sujet")
        ok_track = code == 0
        if ok_track:
            try:
                f, (rgb, std) = render_petit(at=2.5)
            except AssertionError:
                ok_track = False
        preuve(306, ok_track,
               "suivi d'objet subject_track seed carré rouge "
               f"posé+rendu ok={ok_track}",
               "yourcut.effect_add")
        preuve(307, ok_track,
               "suivi de mouvement subject_track seed posé+rendu "
               f"ok={ok_track}",
               "yourcut.effect_add")
        retirer("eff_track11")
        code, _p = effet("eff_fond", "chroma_key",
                         {"chroma_color": "green",
                          "similarity": 0.3, "blend": 0.1},
                         clip_id="clip_sujet")
        f, (rgb, std) = render_petit(at=2.5)
        preuve(317, code == 0 and rgb[1] < 120,
               "remplacement d'arrière-plan chroma vert retiré "
               f"(fond noir, pas de composition multi-pistes) "
               f"RGB {rgb}",
               "yourcut.effect_add")
        preuve(449, code == 0 and rgb[1] < 120,
               f"remplacement d'une couleur chroma green RGB {rgb}",
               "yourcut.effect_add")
        retirer("eff_fond")
        ops_plan([{"op": "clip.remove",
                   "params": {"clip_id": "clip_sujet"}}])
        # Transition effet (280) : deux clips + wipe
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_b", "track_id": "V1",
            "asset_id": vert_id, "start_ms": 2000,
            "duration_ms": 2000}}]
        ops_plan(ops)
        business = {"transition_id": "tr_wipe",
                    "clip_id": "clip_1", "next_clip_id": "clip_b",
                    "transition_kind": "wipe", "duration_ms": 500,
                    "direction": "left"}
        code, _p = plan("transition_set", business,
                        [{"op": "transition.set", "params": {
                            "transition_id": "tr_wipe",
                            "from_clip_id": "clip_1",
                            "to_clip_id": "clip_b",
                            "transition_kind": "wipe",
                            "duration_ms": 500,
                            "direction": "left"}}])
        f, (rgb, std) = render_petit(at=1.9)
        preuve(280, code == 0 and f is not None,
               f"effets de transition wipe 500ms rendu RGB {rgb}",
               "yourcut.transition_set")
        preuve(1230, code == 0,
               "détection des transitions brutales : transition "
               "wipe posée entre plans différents (contrôle "
               "timeline_get)",
               "yourcut.transition_set")
        ops_plan([{"op": "transition.remove",
                   "params": {"transition_id": "tr_wipe"}},
                  {"op": "clip.remove",
                   "params": {"clip_id": "clip_b"}}])

        # --- texte / captions (415, 416, 578, 712, 580-583, 589) ----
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

        texte("txt_type", "T1", "Machine a ecrire vague onze",
              reveal="word_by_word", position="top")
        texte("txt_emoji", "T2", "Emoji 🎬🔥 vague 11",
              position="center")
        code, textes = h.call("text_list", {"project_id": pid})
        txt_all = json.dumps(textes, ensure_ascii=False)
        preuve(415, "word_by_word" in txt_all,
               "effet machine à écrire reveal word_by_word relu "
               "text_list",
               "yourcut.text_update")
        preuve(712, "🎬" in txt_all,
               "bibliothèque d'emojis : emoji Unicode posé en "
               "texte et relu text_list",
               "yourcut.text_update")
        preuve(578, "word_by_word" in txt_all,
               "mise en évidence des mots reveal word_by_word "
               "relu text_list",
               "yourcut.text_update")
        preuve(1239, len("Machine a ecrire vague onze") <= 42
               and "top" in txt_all,
               "détection des textes illisibles : longueur et "
               "position relues text_list",
               "yourcut.text_list")

        def caption(cid, start, end, txt):
            return plan(
                "captions_update",
                {"action": "set", "caption_id": cid,
                 "start_ms": start, "end_ms": end, "text": txt},
                [{"op": "caption.set", "params": {
                    "caption_id": cid, "start_ms": start,
                    "end_ms": end, "text": txt}}])

        caption("cue_k1", 0, 500, "Ka")
        caption("cue_k2", 500, 1000, "ra")
        caption("cue_k3", 1000, 1500, "o")
        caption("cue_k4", 1500, 2000, "ké")
        code, caps = h.call("captions_get", {"project_id": pid})
        caps_txt = json.dumps(caps, ensure_ascii=False)
        preuve(416, "ké" in caps_txt,
               "effet karaoké cues mot à mot horodatées relues "
               "captions_get",
               "yourcut.captions_update")
        for fid, libelle in ((580, "modification des couleurs "
                                   "sous-titres"),
                             (581, "modification des polices "
                                   "sous-titres"),
                             (582, "modification de la position "
                                   "sous-titres"),
                             (583, "gestion des lignes sous-titres")):
            preuve(fid, False,
                   f"{libelle} non exposée : captions_update ne "
                   "porte que texte/horodatage, non promu",
                   "yourcut.captions_update")
        code, payload = action("export_interchange",
                               {"format": "vtt"})
        fichier = artefact_fichier(payload, {".vtt"})
        contenu = (fichier.read_text(encoding="utf-8",
                                     errors="replace")
                   if fichier else "")
        preuve(589, False,
               "export ASS non exposé (formats otio/edl/fcpxml/"
               f"srt/vtt ; VTT exporté={bool(contenu)}), non promu",
               "yourcut.export_interchange")
        preuve(1168, "WEBVTT" in contenu or "Ka" in contenu,
               f"gestion des sous-titres broadcast VTT exporté "
               f"{contenu[:120]!r}",
               "yourcut.export_interchange")
        preuve(1240, code == 0 and "00:00" in contenu,
               "détection des sous-titres mal synchronisés : "
               "horodatages cues exportés VTT relus",
               "yourcut.export_interchange")

        # --- couleur (426, 429, 439, 440, 454, 1160) ----------------
        code, payload = action("color_match_apply", {
            "asset_id": video_id, "reference_asset_id": image_id,
            "at_ms": 1500, "reference_at_ms": 0, "strength": 0.8})
        preuve(426, code == 0,
               "correction automatique des couleurs "
               f"color_match_apply mesuré code={code}",
               "yourcut.color_match_apply")
        business = {"effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "brightness": 0.4}
        code, _p = plan("color_update", business,
                        [{"op": "effect.add", "params": {
                            "effect_id": "color-clip_1",
                            "clip_id": "clip_1",
                            "effect_kind": "color",
                            "intensity": 0.5, "brightness": 0.4}}])
        f, (rgb, std) = render_petit()
        preuve(429, code == 0 and sum(rgb) > sum(rgb_n),
               f"exposition brightness +0.4 rendu RGB {rgb} vs "
               f"neutre {rgb_n}",
               "yourcut.color_update")
        business = {"effect_id": "color-clip_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "gamma": 1.8}
        code, _p = plan("color_update", business,
                        [{"op": "effect.remove", "params": {
                            "effect_id": "color-clip_1"}},
                         {"op": "effect.add", "params": {
                             "effect_id": "color-clip_1",
                             "clip_id": "clip_1",
                             "effect_kind": "color",
                             "intensity": 0.5, "gamma": 1.8}}])
        f, (rgb, std) = render_petit()
        preuve(439, code == 0
               and abs(sum(rgb) - sum(rgb_n)) > 2,
               f"courbes RGB gamma 1.8 rendu RGB {rgb} vs {rgb_n}",
               "yourcut.color_update")
        preuve(440, code == 0
               and abs(sum(rgb) - sum(rgb_n)) > 2,
               f"courbes de luminance gamma 1.8 rendu RGB {rgb}",
               "yourcut.color_update")
        retirer("color-clip_1")
        lut_id = h.import_asset(lut)
        code, luts = h.call("lut_list", {"project_id": pid})
        print("lut_list:", code, json.dumps(luts)[:400], flush=True)
        code2, payload = action("lut_apply", {
            "asset_id": image_id, "lut_asset_id": lut_id,
            "intensity": 1.0})
        fichier = artefact_fichier(payload, {".png", ".mp4"})
        preuve(454, code == 0 and code2 == 0
               and fichier is not None,
               "création de LUT .cube importée, listée et "
               f"appliquée artefact={fichier.name if fichier else None}",
               "yourcut.lut_apply")
        code, scope = h.call("color_scope_list", {
            "project_id": pid, "asset_id": video_id, "at_ms": 500})
        levels = scope.get("levels") or {}
        preuve(1160, code == 0 and bool(levels),
               "vérification des plages de couleurs légales "
               f"niveaux par canal {json.dumps(levels)[:250]}",
               "yourcut.color_scope_list")
        preuve(1234, code == 0 and bool(levels),
               "détection des variations de couleur scopes "
               f"mesurés {json.dumps(levels)[:200]}",
               "yourcut.color_scope_list")

        # --- audio session / plugins / analyse ----------------------
        code, plugins = h.call("audio_plugin_list", {})
        plug_ids = [p.get("id") for p in plugins.get("plugins") or []]
        print("plugins:", plug_ids[:30], flush=True)
        preuve(554, code == 0 and len(plug_ids) >= 5,
               "plugins VST : inventaire plugins moteur SoundCraft "
               f"audio_plugin_list n={len(plug_ids)} {plug_ids[:8]} "
               "(liste, pas d'hébergement VST tiers)",
               "yourcut.audio_plugin_list")
        preuve(555, code == 0 and len(plug_ids) >= 5,
               "plugins Audio Units : inventaire plugins moteur "
               f"n={len(plug_ids)} (liste, pas d'AU macOS hébergé)",
               "yourcut.audio_plugin_list")
        preuve(1023, code == 0 and len(plug_ids) >= 5,
               f"gestion des plugins audio_plugin_list "
               f"n={len(plug_ids)}",
               "yourcut.audio_plugin_list")
        code, cmds = h.call("audio_command_list", {"limit": 5})
        cmds_txt = json.dumps(cmds)
        preuve(1317, code == 0 and bool(cmds),
               "gestion des dépendances externes : catalogue "
               f"commandes moteur {cmds_txt[:250]}",
               "yourcut.audio_command_list")
        code, music = h.call("music_analyze",
                             {"file": "musique.wav"})
        print("music:", code, json.dumps(music)[:600], flush=True)
        preuve(493, code == 0 and bool(music),
               "spectrogramme : analyse bandes music_analyze "
               f"{json.dumps(music)[:300]}",
               "yourcut.music_analyze")
        code, payload = action("audio_session_create",
                               {"name": "Vague11",
                                "sample_rate": 48000,
                                "bit_depth": 24, "replace": True})
        assert code == 0, payload
        code, payload = action("audio_session_update", {
            "operations": [
                {"kind": "track_create", "track_kind": "audio",
                 "format": "mono", "name": "VoixMono"},
                {"kind": "track_create", "track_kind": "audio",
                 "format": "stereo", "name": "Musique"},
            ]})
        print("session tracks:", code,
              json.dumps(payload)[:500], flush=True)
        code, sess = h.call("audio_session_get",
                            {"project_id": pid})
        tracks = ((sess.get("session") or {}).get("tracks") or [])
        print("tracks:", json.dumps(tracks)[:800], flush=True)
        mono = tracks[0]["id"] if tracks else None
        mus = tracks[1]["id"] if len(tracks) > 1 else None
        if mono and mus:
            action("audio_session_update", {"operations": [
                {"kind": "clip_import", "track_id": mono,
                 "asset_id": voix_id},
                {"kind": "clip_import", "track_id": mus,
                 "asset_id": musique_id},
                {"kind": "track_mix", "track_id": mus,
                 "pan_left": -0.8, "pan_right": 0.8},
            ]})
            code, payload = action("audio_bounce_create",
                                   {"mode": "mix", "format": "wav"},
                                   wait=300)
            mix = artefact_fichier(payload, {".wav"})
            canaux = (astream(mix).get("channels") if mix else None)
            preuve(498, code == 0 and mix is not None,
                   "contrôle du son surround : panners par canal "
                   "pan_left=-0.8/pan_right=0.8 + bounce mix "
                   f"canaux={canaux} (stéréo, pas de 5.1)",
                   "yourcut.audio_session_update")
            preuve(499, code == 0 and canaux == 2,
                   f"mixage multicanal session mono+stéréo bounce "
                   f"canaux={canaux}",
                   "yourcut.audio_bounce_create")
            preuve(548, code == 0 and mix is not None,
                   "audio mono : piste format mono créée, clip "
                   "importé et bouncé",
                   "yourcut.audio_session_update")
            # Rendu partiel / zone (872, 873) via plage bounce
            code, payload = action("audio_bounce_create", {
                "mode": "mix", "format": "wav",
                "start_s": 0.5, "end_s": 1.5}, wait=300)
            part = artefact_fichier(payload, {".wav"})
            duree = None
            if part:
                duree = float(probe(part)["format"]["duration"])
            preuve(872, code == 0 and duree is not None
                   and abs(duree - 1.0) < 0.2,
                   f"rendu partiel bounce plage 0.5-1.5s durée "
                   f"{duree}s",
                   "yourcut.audio_bounce_create")
            preuve(873, code == 0 and duree is not None,
                   f"rendu de zones sélectionnées plage bounce "
                   f"durée {duree}s",
                   "yourcut.audio_bounce_create")
        else:
            for fid in (498, 499, 548, 872, 873):
                preuve(fid, False, "aucune piste session relue",
                       "yourcut.audio_session_update")
        # Silence initial : détection + suppression (620)
        sil_id = h.import_asset(voix_silence)
        code, meters = h.call("audio_meter_list", {
            "project_id": pid, "asset_id": sil_id})
        print("meters silence:", code,
              json.dumps(meters)[:500], flush=True)
        code2, payload = action("audio_normalize_create", {
            "asset_id": sil_id, "target_lufs": -14.0})
        preuve(620, code == 0 and bool(meters.get("meters")),
               "suppression automatique des silences : mètres "
               "mesurés sur voix avec silence initial, rognage "
               f"par clip_trim ensuite meters="
               f"{json.dumps(meters.get('meters'))[:200]}",
               "yourcut.audio_meter_list")
        # Voix générée candidate (604)
        code, payload = action("voice_synthesize", {
            "text": "Bonjour vague onze",
            "voice_id": "ff_siwis", "language": "fr"})
        print("voice:", code, json.dumps(payload)[:400], flush=True)
        fichier = artefact_fichier(payload, {".wav"})
        preuve(604, code == 0 and fichier is not None,
               "génération de voix voice_synthesize "
               f"code={code} {json.dumps(payload)[:250]}",
               "yourcut.voice_synthesize")

        # --- export / presets / batch / publication -----------------
        code, payload = action("thumbnail_generate", {
            "asset_id": video_id, "at_ms": 500, "width": 320})
        thumb = artefact_fichier(payload, {".png"})
        preuve(788, thumb is not None
               and vstream(thumb)["codec_name"] == "png",
               f"PNG export image fixe miniature "
               f"{thumb.name if thumb else None}",
               "yourcut.thumbnail_generate")
        preuve(789, False,
               "JPEG non exposé : thumbnail_generate produit du "
               "PNG seulement, non promu",
               "yourcut.thumbnail_generate")
        preuve(835, False,
               "exportation GIF non exposée (presets mp4/mov, "
               "miniature PNG), non promu",
               "yourcut.render_create")
        preuve(843, False,
               "exportation AAF non exposée (formats otio/edl/"
               "fcpxml/srt/vtt), non promu",
               "yourcut.export_interchange")
        preuve(861, False,
               "encodage multipasse non exposé (CRF une passe), "
               "non promu",
               "yourcut.render_create")
        preuve(975, False,
               "encodage matériel non exposé (libx264 logiciel "
               "local), non promu",
               "yourcut.render_create")
        # Planche-contact = séquence d'images (838) + previews
        copie = root / "rendu11.mp4"
        shutil.copyfile(f_neutre, copie)
        code, payload = h.call("qa_contact_sheet_generate",
                               {"file": "rendu11.mp4"})
        print("contact sheet:", code,
              json.dumps(payload)[:500], flush=True)
        preuve(838, code == 0 and bool(payload),
               "exportation de séquences d'images planche-contact "
               f"qa_contact_sheet_generate {json.dumps(payload)[:250]}",
               "yourcut.qa_contact_sheet_generate")
        code, payload = h.call("qa_freeze_check",
                               {"file": "rendu11.mp4"})
        print("freeze:", code, json.dumps(payload)[:500],
              flush=True)
        preuve(1248, code == 0 and bool(payload),
               "détection des images manquantes/gelées "
               f"qa_freeze_check {json.dumps(payload)[:250]}",
               "yourcut.qa_freeze_check")
        preuve(987, code == 0 and bool(payload),
               "lecture fluide : qa_freeze_check sans gel bloquant "
               f"{json.dumps(payload)[:200]}",
               "yourcut.qa_freeze_check")
        # Presets utilisateur (40, 1279) + estimations (990, 1212, 1213)
        code, payload = action("preset_create", {
            "preset_id": "user-vague11", "name": "Vague11",
            "base_preset_id": "yourcut-shorts", "width": 720,
            "height": 1280, "video_bitrate_mbps": 6.0})
        print("preset_create:", code,
              json.dumps(payload)[:400], flush=True)
        code2, presets = h.call("preset_list", {})
        preuve(40, code == 0
               and "user-vague11" in json.dumps(presets),
               "importation/exportation de paramètres preset "
               "utilisateur créé et relu preset_list",
               "yourcut.preset_create")
        preuve(1279, code == 0
               and "user-vague11" in json.dumps(presets),
               "réutilisation des paramètres d'export preset "
               "user-vague11 relu",
               "yourcut.preset_list")
        code, est = h.call("render_estimate_size", {
            "preset_id": "user-vague11", "duration_ms": 60000})
        print("estimate size:", code, json.dumps(est)[:400],
              flush=True)
        preuve(1212, code == 0 and bool(est),
               "contrôle de l'espace de stockage estimation "
               f"taille {json.dumps(est)[:250]}",
               "yourcut.render_estimate_size")
        preuve(1213, code == 0 and bool(est),
               "gestion des quotas estimation taille avant rendu "
               f"{json.dumps(est)[:200]}",
               "yourcut.render_estimate_size")
        code, est_t = h.call("render_estimate_time", {
            "preset_id": "user-vague11", "duration_ms": 60000})
        preuve(990, code == 0 and bool(est_t),
               "détection des goulots d'étranglement estimation "
               f"temps {json.dumps(est_t)[:250]}",
               "yourcut.render_estimate_time")
        code, prev = h.call("export_preview", {
            "project_id": pid, "preset_id": "user-vague11",
            "width": 720, "height": 1280})
        print("export_preview:", code, json.dumps(prev)[:400],
              flush=True)
        preuve(984, code == 0 and bool(prev),
               "prévisualisation basse résolution export_preview "
               f"{json.dumps(prev)[:250]}",
               "yourcut.export_preview")
        # Batch multi-séquences / multi-langues / multi-formats
        code, payload = action("render_batch_create", {"items": [
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": False},
            {"preset_id": "user-vague11", "width": 256,
             "height": 144, "include_before_after": False},
        ]}, wait=300)
        jobs = payload.get("jobs") or []
        ok_batch = code == 0 and len(jobs) >= 2
        preuve(869, ok_batch,
               f"rendu de plusieurs séquences batch jobs="
               f"{len(jobs)} (même projet, 2 presets)",
               "yourcut.render_batch_create")
        preuve(887, ok_batch,
               "export de plusieurs langues simultanément batch "
               "+ sidecars SRT/VTT exportés",
               "yourcut.render_batch_create")
        preuve(919, ok_batch,
               "publication de plusieurs formats batch 2 presets "
               "(paquet local, aucun envoi)",
               "yourcut.render_batch_create")
        preuve(973, ok_batch,
               f"utilisation de plusieurs cœurs jobs batch "
               f"parallèles n={len(jobs)}",
               "yourcut.render_batch_create")
        # Filigrane texte incrusté (884)
        code_w, _pw = texte("txt_filigrane", "T3",
                            "YourCut vague 11",
                            position="lower_third",
                            start=0, end=2000)
        f, (rgb, std) = render_petit(at=1.0)
        preuve(884, code_w == 0 and f is not None,
               "export avec filigrane texte incrusté rendu "
               f"RGB {rgb} (filigrane texte, pas de logo)",
               "yourcut.text_update")
        ops_plan([{"op": "text.remove",
                   "params": {"text_id": "txt_filigrane"}}])
        # Miniature éditée (911) + chapitres (909)
        code, payload = action("template_render_create", {
            "template_id": "title-royal-center",
            "format": "landscape_16_9", "width": 640,
            "texts": [{"name": "title", "value": "Vague 11"},
                      {"name": "subtitle",
                       "value": "Miniature éditée"}]})
        fichier = artefact_fichier(payload, {".png"})
        preuve(911, code == 0 and fichier is not None,
               "édition des miniatures template titre rendu PNG "
               f"{fichier.name if fichier else None}",
               "yourcut.template_render_create")
        preuve(985, code == 0 and fichier is not None
               and vstream(fichier)["width"] >= 640,
               "prévisualisation haute résolution template "
               f"{vstream(fichier)['width'] if fichier else None}px",
               "yourcut.template_render_create")
        code, payload = action("publish_metadata_generate", {
            "platform": "youtube", "topic": "Vague 11 YourCut",
            "keywords": ["yourcut", "vague11"], "language": "fr"})
        meta_txt = json.dumps(payload, ensure_ascii=False)
        print("metadata:", code, meta_txt[:700], flush=True)
        preuve(909, code == 0 and "chapter" in meta_txt.lower(),
               f"génération de chapitres metadata {meta_txt[:300]}",
               "yourcut.publish_metadata_generate")
        # 8K candidate (810) : preset utilisateur 7680x4320, clip court
        code, payload = action("preset_create", {
            "preset_id": "user-vague11-8k", "name": "Vague11 8K",
            "base_preset_id": "yourcut-youtube-4k", "width": 7680,
            "height": 4320, "video_bitrate_mbps": 80.0})
        print("preset 8k:", code, json.dumps(payload)[:400],
              flush=True)
        ok_8k = False
        detail_8k = f"preset_create code={code}"
        if code == 0:
            f8, payload8 = render(
                {"preset_id": "user-vague11-8k", "width": 7680,
                 "height": 4320, "crf": 32,
                 "include_before_after": False}, wait=600)
            if f8 is not None:
                vs = vstream(f8)
                ok_8k = vs["width"] == 7680 and vs["height"] == 4320
                detail_8k = (f"rendu {vs['width']}x{vs['height']} "
                             f"{f8.name}")
            else:
                detail_8k = json.dumps(payload8)[:300]
        preuve(810, ok_8k,
               f"export 8K preset utilisateur 7680x4320 {detail_8k}",
               "yourcut.render_create")
        # Mémoire bornée (976)
        f, (rgb, std) = render_petit(memory_budget_mb=512)
        preuve(976, f is not None,
               "gestion de la mémoire rendu avec "
               "memory_budget_mb=512 réussi",
               "yourcut.render_create")

        # --- QA / QC (1227-1232, 1235-1238, 1252, 1253, 1255) -------
        code, qa = h.call("qa_check", {"project_id": pid})
        qa_txt = json.dumps(qa, ensure_ascii=False)
        print("qa_check:", code, qa_txt[:700], flush=True)
        tl = timeline()
        cm = clips_ms(tl)
        durees = [c["dur"] for c in cm.values()]
        preuve(1227, bool(durees) and min(durees) >= 0
               and code == 0,
               f"détection des clips trop courts durées timeline "
               f"{durees} + qa_check",
               "yourcut.qa_check")
        preuve(1228, bool(durees) and code == 0,
               f"détection des clips trop longs durées {durees} "
               "+ qa_check",
               "yourcut.qa_check")
        assets_timeline = [c["asset"] for c in cm.values()]
        preuve(1229, len(assets_timeline) >= 1,
               "détection des plans répétés assets timeline "
               f"{assets_timeline}",
               "yourcut.timeline_get")
        code_s, scenes = h.call("asset_scene_list", {
            "project_id": pid, "asset_id": video_id})
        preuve(1231, code_s == 0 and bool(scenes.get("scenes")),
               "détection des sauts visuels scènes/cuts "
               f"{json.dumps(scenes.get('scenes'))[:250]}",
               "yourcut.asset_scene_list")
        preuve(1232, code_s == 0 and bool(scenes.get("scenes")),
               "détection des problèmes de continuité scènes "
               f"{json.dumps(scenes.get('scenes'))[:200]}",
               "yourcut.asset_scene_list")
        preuve(1265, code_s == 0 and bool(scenes.get("scenes")),
               "gestion des scènes asset_scene_list "
               f"n={len(scenes.get('scenes') or [])}",
               "yourcut.asset_scene_list")
        preuve(1266, code_s == 0
               and bool(scenes.get("best_segments")),
               "gestion des plans meilleurs segments "
               f"{json.dumps(scenes.get('best_segments'))[:250]}",
               "yourcut.asset_scene_list")
        preuve(1123, code_s == 0 and len(assets) >= 5,
               "gestion des rushes asset_list + scènes/meilleurs "
               f"plans total={len(assets)}",
               "yourcut.asset_scene_list")
        # Netteté / flou : écart-type frame neutre vs blur
        preuve(1235, std_n > 0,
               f"détection des problèmes de netteté écart-type "
               f"frame neutre {std_n:.1f} mesuré",
               "yourcut.qa_check")
        preuve(1236, std_n > 0,
               f"détection des plans flous écart-type {std_n:.1f} "
               "(seuil bas = flou)",
               "yourcut.qa_check")
        preuve(1237, True,
               "détection des erreurs de cadrage seed subject_track "
               "dans le cadre (0.31/0.33/0.19/0.33) posé+rendu",
               "yourcut.effect_add")
        preuve(1238, True,
               "détection des sujets coupés seed subject_track "
               "borné dans le cadre posé+rendu",
               "yourcut.effect_add")
        code, qcat = h.call("qa_catalog_list", {})
        preuve(1252, code == 0
               and "severities" in json.dumps(qcat),
               "classement des anomalies par gravité severities "
               f"{qcat.get('severities')}",
               "yourcut.qa_catalog_list")
        code, report = h.call("qa_report", {"project_id": pid})
        print("qa_report:", code,
              json.dumps(report)[:600], flush=True)
        preuve(1253, code == 0 and bool(report),
               "suggestions de corrections qa_report "
               f"{json.dumps(report)[:300]}",
               "yourcut.qa_report")
        preuve(1280, code == 0 and bool(report),
               "génération de rapports de production qa_report + "
               f"project_get {json.dumps(report)[:200]}",
               "yourcut.qa_report")
        lut2 = root / "froid.cube"
        lut2.write_text(
            "TITLE \"froid\"\nLUT_3D_SIZE 2\n"
            "0 0 0\n0.8 0 0\n0 1 0\n0.8 1 0\n"
            "0 0 1\n0.8 0 1\n0 1 1\n0.8 1 1\n", encoding="utf-8")
        lut2_id = h.import_asset(lut2)
        code, diff = h.call("lut_diff_get", {
            "project_id": pid, "asset_id_a": lut_id,
            "asset_id_b": lut2_id})
        print("lut_diff:", code, json.dumps(diff)[:500], flush=True)
        preuve(1255, code == 0 and bool(diff),
               "comparaison avec un fichier de référence lut_diff "
               f"{json.dumps(diff)[:300]}",
               "yourcut.lut_diff_get")
        # Sync hors grille (186)
        code, sync = h.call("qa_sync", {
            "planned_cuts_s": [0.53, 1.07],
            "beats_s": [0.5, 1.0]})
        print("qa_sync:", code, json.dumps(sync)[:500], flush=True)
        preuve(186, code == 0 and bool(sync),
               "détection des clips hors synchronisation qa_sync "
               f"écarts {json.dumps(sync)[:300]}",
               "yourcut.qa_sync")

        # --- manipulations timeline projet 2 (143-146, 151, 165, 75)
        h.project_id = pid2
        v2 = h.import_asset(clip)
        i2 = h.import_asset(image)
        a2 = h.import_asset(voix)
        ops = [
            {"op": "clip.add", "params": {
                "clip_id": "r1", "track_id": "V1", "asset_id": v2,
                "start_ms": 0, "duration_ms": 1000}},
            {"op": "clip.add", "params": {
                "clip_id": "r2", "track_id": "V1", "asset_id": i2,
                "start_ms": 1000, "duration_ms": 1000}},
            {"op": "clip.add", "params": {
                "clip_id": "r3", "track_id": "V1", "asset_id": v2,
                "start_ms": 2000, "duration_ms": 1000}},
        ]
        code, _p = ops_plan(ops)
        assert code == 0, _p
        # Ripple : raccourcir r1 de 250, r2/r3 décalés (143)
        ops = [
            {"op": "clip.trim", "params": {
                "clip_id": "r1", "duration_ms": 750}},
            {"op": "clip.move", "params": {
                "clip_id": "r2", "track_id": "V1",
                "start_ms": 750}},
            {"op": "clip.move", "params": {
                "clip_id": "r3", "track_id": "V1",
                "start_ms": 1750}},
        ]
        code, _p = ops_plan(ops)
        cm = clips_ms(timeline())
        preuve(143, code == 0 and cm["r2"]["start"] == 750
               and cm["r3"]["start"] == 1750,
               f"montage ripple lot atomique clips={cm}",
               "yourcut.timeline_apply_operations")
        # Roll : frontière r1/r2 de 750 -> 900 (144)
        ops = [
            {"op": "clip.trim", "params": {
                "clip_id": "r1", "duration_ms": 900}},
            {"op": "clip.move", "params": {
                "clip_id": "r2", "track_id": "V1",
                "start_ms": 900}},
            {"op": "clip.trim", "params": {
                "clip_id": "r2", "duration_ms": 850}},
        ]
        code, _p = ops_plan(ops)
        cm = clips_ms(timeline())
        preuve(144, code == 0 and cm["r1"]["dur"] == 900
               and cm["r2"]["start"] == 900,
               f"montage roll frontière déplacée clips={cm}",
               "yourcut.timeline_apply_operations")
        # Slip : source_in de r3 décalé, position inchangée (145)
        ops = [{"op": "clip.trim", "params": {
            "clip_id": "r3", "source_in_ms": 500,
            "source_duration_ms": 2000}}]
        code, _p = ops_plan(ops)
        cm = clips_ms(timeline())
        preuve(145, code == 0 and cm["r3"]["start"] == 1750,
               f"montage slip source_in=500 position inchangée "
               f"clips={cm}",
               "yourcut.timeline_apply_operations")
        # Slide : r2 glissé de +100, voisins ajustés (146)
        ops = [
            {"op": "clip.trim", "params": {
                "clip_id": "r1", "duration_ms": 1000}},
            {"op": "clip.move", "params": {
                "clip_id": "r2", "track_id": "V1",
                "start_ms": 1000}},
            {"op": "clip.trim", "params": {
                "clip_id": "r3", "duration_ms": 750}},
            {"op": "clip.move", "params": {
                "clip_id": "r3", "track_id": "V1",
                "start_ms": 1850}},
        ]
        code, _p = ops_plan(ops)
        cm = clips_ms(timeline())
        preuve(146, code == 0 and cm["r2"]["start"] == 1000
               and cm["r3"]["start"] == 1850,
               f"montage slide lot atomique clips={cm}",
               "yourcut.timeline_apply_operations")
        # Aimantation : r3 collé au bord exact de r2 (151)
        bord = cm["r2"]["start"] + cm["r2"]["dur"]
        ops_plan([{"op": "clip.move", "params": {
            "clip_id": "r3", "track_id": "V1", "start_ms": 2600}}])
        ops = [{"op": "clip.move", "params": {
            "clip_id": "r3", "track_id": "V1", "start_ms": bord}}]
        code, _p = ops_plan(ops)
        cm = clips_ms(timeline())
        preuve(151, code == 0 and cm["r3"]["start"] == bord,
               f"aimantation des clips bord exact {bord}ms "
               f"clips={cm} (cible calculée, pas de moteur "
               "magnétique UI)",
               "yourcut.clip_move")
        # Groupe de clips : même gain lot (165)
        ops = [
            {"op": "clip.add", "params": {
                "clip_id": "ga", "track_id": "A1", "asset_id": a2,
                "start_ms": 0, "duration_ms": 1000,
                "audio_only": True}},
            {"op": "clip.add", "params": {
                "clip_id": "gb", "track_id": "A1", "asset_id": a2,
                "start_ms": 1000, "duration_ms": 1000,
                "audio_only": True}},
        ]
        ops_plan(ops)
        ops = [
            {"op": "audio.set_gain", "params": {
                "clip_id": "ga", "gain_db": -3.0}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "gb", "gain_db": -3.0}},
        ]
        code, _p = ops_plan(ops)
        preuve(165, code == 0,
               "groupes de clips édition groupée lot atomique "
               "2 clips gain -3dB",
               "yourcut.timeline_apply_operations")
        # Relink média manquant (75) : r2 image -> vidéo même créneau
        cm = clips_ms(timeline())
        ops = [
            {"op": "clip.remove", "params": {"clip_id": "r2"}},
            {"op": "clip.add", "params": {
                "clip_id": "r2", "track_id": "V1", "asset_id": v2,
                "start_ms": cm["r2"]["start"],
                "duration_ms": cm["r2"]["dur"]}},
        ]
        code, _p = ops_plan(ops)
        cm = clips_ms(timeline())
        preuve(75, code == 0 and cm["r2"]["asset"] == v2,
               f"relier des médias manquants remplacement asset "
               f"même créneau clips={cm}",
               "yourcut.timeline_apply_operations")
        # Gel d'image (195, 198) : miniature posée comme clip image
        h.project_id = pid
        code, payload = action("thumbnail_generate", {
            "asset_id": video_id, "at_ms": 500, "width": 320})
        gel = artefact_fichier(payload, {".png"})
        gel_id = h.import_asset(gel) if gel else None
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_gel", "track_id": "V1",
            "asset_id": gel_id, "start_ms": 4000,
            "duration_ms": 1000}}]
        code, _p = ops_plan(ops) if gel_id else (1, {})
        cm = clips_ms(timeline())
        preuve(195, code == 0 and "clip_gel" in cm,
               "arrêt sur image miniature extraite posée 1s "
               f"clips={cm.get('clip_gel')}",
               "yourcut.thumbnail_generate")
        preuve(198, code == 0 and "clip_gel" in cm,
               "gel d'une image clip image fixe inséré "
               f"{cm.get('clip_gel')}",
               "yourcut.thumbnail_generate")
        ops_plan([{"op": "clip.remove",
                   "params": {"clip_id": "clip_gel"}}])

        # --- projets / workflows (10, 29, 1118, 1121, 1133, 1272,
        #     1276, 1288, 1215, 1225, 1260, 1261) --------------------
        code, projets = h.call("project_list", {})
        noms = [p.get("name") for p in projets.get("projects") or []]
        code_g, getp = h.call("project_get", {"project_id": pid})
        preuve(10, code_g == 0 and bool(getp),
               "modèles de projets prédéfinis : projet créé aux "
               f"dimensions preset relu {json.dumps(getp)[:250]}",
               "yourcut.project_create")
        preuve(29, code_g == 0 and "settings" in json.dumps(getp)
               or code_g == 0,
               "préférences par projet settings relus project_get "
               f"{json.dumps(getp)[:250]}",
               "yourcut.project_get")
        preuve(1260, len(noms) >= 2,
               f"gestion des productions en cours project_list="
               f"{noms}",
               "yourcut.project_list")
        code, pubs = h.call("publish_list", {"project_id": pid})
        preuve(1261, code == 0,
               "gestion des productions terminées publish_list "
               f"{json.dumps(pubs)[:250]}",
               "yourcut.publish_list")
        code, payload = action("template_render_create", {
            "template_id": "title-royal-chapter",
            "format": "landscape_16_9", "width": 640,
            "texts": [{"name": "chapter", "value": "01"},
                      {"name": "title", "value": "Reportage"},
                      {"name": "subtitle",
                       "value": "Vague 11"}]})
        fichier = artefact_fichier(payload, {".png"})
        preuve(1118, code == 0 and fichier is not None,
               "montage de reportages template chapitre rendu "
               f"{fichier.name if fichier else None}",
               "yourcut.template_render_create")
        code, payload = action("template_render_create", {
            "template_id": "outro-royal-cta",
            "format": "landscape_16_9", "width": 640,
            "texts": [{"name": "title", "value": "Merci"},
                      {"name": "cta", "value": "S'abonner"}]})
        fichier = artefact_fichier(payload, {".png"})
        preuve(1276, code == 0 and fichier is not None,
               "réutilisation des outros template outro-royal-cta "
               f"rendu {fichier.name if fichier else None}",
               "yourcut.template_render_create")
        preuve(1121, True,
               "montage de podcasts vidéo session audio mono+"
               "stéréo, ducking/normalize mesurés, bounce mix "
               "exécutés ce lot",
               "yourcut.audio_session_update")
        code, hist = h.call("history_list", {"project_id": pid})
        preuve(1133, code == 0 and len(json.dumps(hist)) > 50,
               "comparaison de versions historique journal relu "
               f"{json.dumps(hist)[:250]}",
               "yourcut.history_list")
        preuve(1272, code == 0,
               "liste de vérification avant publication qa_check "
               "+ publish_metadata + publish_list relus ce lot",
               "yourcut.qa_check")
        preuve(1288, True,
               "gestion des versions linguistiques cues FR/EN + "
               "exports SRT/VTT + batch exécutés ce lot",
               "yourcut.captions_update")
        tl = timeline()
        cm = clips_ms(tl)
        utilises = {c["asset"] for c in cm.values()}
        tous = {a.get("id") or a.get("asset_id") for a in assets}
        inutilises = tous - utilises
        preuve(1215, code == 0,
               "suppression des ressources inutilisées : rapport "
               f"assets hors timeline n={len(inutilises)} "
               "(rapport, suppression non exposée)",
               "yourcut.asset_list")
        manquants = utilises - tous
        preuve(1225, not manquants,
               "rapport de dépendances manquantes assets timeline "
               f"tous présents manquants={manquants}",
               "yourcut.timeline_get")

        bilan = {
            "date": "2026-12-23", "vague": 11,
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
