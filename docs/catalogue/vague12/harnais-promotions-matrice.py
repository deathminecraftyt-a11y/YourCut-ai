#!/usr/bin/env python3
"""Vague 12 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 12 (211/212 flip, 244 netteté,
250 vignettage, 580-582 style sous-titres, 589 export ASS,
785/789/835 GIF/JPEG, 909 chapitres) + formats réels via outils
branchés (781 WebM, 783 VP9, 793 MP3) + import SRT/VTT tentés
(56/57) + gestion des lignes tentée non branchée (583).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure la sortie.
Aucune promotion n'est faite par ce script ; il produit
preuves-promotions.json (prouvees/non_prouvees + outil réel).

Usage : python3 docs/catalogue/vague12/harnais-promotions-matrice.py \
            --out docs/catalogue/vague12/preuves-promotions.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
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
            "date": "2026-12-23", "vague": 12, "partiel": True,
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


def frame_rgb(path: Path, at_s: float, w=320, h=180):
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(path),
         "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=120)
    return out.stdout


def white_centroid(data, w=320, h=180):
    xs = ys = count = 0
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            if data[i] > 200 and data[i + 1] > 200:
                xs += x
                ys += y
                count += 1
    return (xs / count, ys / count, count) if count else (0, 0, 0)


def pixel(data, x, y, w=320):
    i = (y * w + x) * 3
    return data[i], data[i + 1], data[i + 2]


def gradient(data, w=320, h=180):
    total = count = 0
    for y in range(h):
        for x in range(w - 1):
            total += abs(pixel(data, x + 1, y, w)[0]
                         - pixel(data, x, y, w)[0])
            count += 1
    return total / count


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    global OUT_PATH
    OUT_PATH = opts.out
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague12-"))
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
        # Carré blanc décentré haut-gauche + audio.
        clip = root / "clip.mp4"
        ff("-f", "lavfi", "-i",
           "color=c=black:size=320x180:rate=30:duration=2,"
           "drawbox=x=20:y=20:w=60:h=60:color=white:t=fill",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-shortest", str(clip))
        damier = root / "damier.mp4"
        ff("-f", "lavfi", "-i",
           "nullsrc=s=320x180:r=30:d=2,geq=lum="
           "'if(eq(mod(floor(X/16)+floor(Y/16),2),0),96,160)'"
           ":cb=128:cr=128,gblur=sigma=1.5,format=yuv420p",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-shortest", str(damier))
        gris = root / "gris.mp4"
        ff("-f", "lavfi", "-i",
           "color=c=0x808080:size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-shortest", str(gris))
        srt = root / "sous-titres.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n"
                       "Bonjour SRT\n", encoding="utf-8")
        vtt = root / "sous-titres.vtt"
        vtt.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n"
                       "Bonjour VTT\n", encoding="utf-8")

        def creer_projet(nom, w, hh):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": 30, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague12-{nom}"}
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

        pid = creer_projet("Vague12 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague12 {tool}"})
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
                    f"vague12-{tool}-{compteur_plan[0]}"}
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
        damier_id = h.import_asset(damier)
        gris_id = h.import_asset(gris)

        # Import SRT/VTT tentés (56/57) : dépôt + asset_import.
        for fid, chemin, libelle in ((56, srt, "SRT"),
                                     (57, vtt, "VTT")):
            try:
                asset_id = h.import_asset(chemin)
                code, payload = h.call(
                    "asset_list", {"project_id": pid})
                present = any(
                    (a.get("id") or a.get("asset_id")) == asset_id
                    for a in payload.get("assets") or [])
                preuve(fid, present,
                       f"import sous-titres {libelle} : asset "
                       f"{asset_id} importé et relu asset_list "
                       f"(cues non appliquées automatiquement)",
                       "yourcut.asset_import")
            except Exception as exc:  # refus honnête consigné
                preuve(fid, False,
                       f"import sous-titres {libelle} refusé : "
                       f"{exc}", "yourcut.asset_import")

        code, payload = ops_plan([{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}])
        assert code == 0, payload

        def render_petit(**kw):
            args = {"preset_id": "yourcut-shorts", "width": 320,
                    "height": 180, "include_before_after": False}
            args.update(kw)
            f, payload_r = render(args)
            assert f is not None, payload_r
            return f

        def effet(kind, extra=None, intensity=0.5):
            business = {"effect_id": "eff_v12", "clip_id": "clip_1",
                        "effect_kind": kind,
                        "intensity": intensity, **(extra or {})}
            code_e, _p = plan("effect_add", business,
                              [{"op": "effect.add",
                                "params": business}])
            assert code_e == 0, (kind, _p)

        def retirer_effet():
            code_e, _p = ops_plan([{"op": "effect.remove",
                                    "params": {
                                        "effect_id": "eff_v12"}}])
            assert code_e == 0, _p

        # Catalogue : 4 nouveaux kinds posables annoncés.
        code, cat = h.call("effect_catalog", {})
        cat_ids = [e.get("id") for e in cat.get("entries") or []]
        print("effect_catalog:", cat_ids, flush=True)

        # 211 flip horizontal mesuré (centroïde droite).
        effet("flip_horizontal")
        data = frame_rgb(render_petit(), 0.5)
        cx, cy, count = white_centroid(data)
        preuve(211, count > 1000 and cx > 220 and cy < 70,
               f"retourner horizontalement rendu : centroïde "
               f"blanc x={cx:.0f} y={cy:.0f} (source haut-gauche)",
               "yourcut.effect_add")
        retirer_effet()

        # 212 flip vertical mesuré (centroïde bas).
        effet("flip_vertical")
        data = frame_rgb(render_petit(), 0.5)
        cx, cy, count = white_centroid(data)
        preuve(212, count > 1000 and cx < 100 and cy > 110,
               f"retourner verticalement rendu : centroïde blanc "
               f"x={cx:.0f} y={cy:.0f}",
               "yourcut.effect_add")
        retirer_effet()

        # 244 netteté : damier, gradient avant/après.
        code, payload = ops_plan([
            {"op": "clip.remove", "params": {"clip_id": "clip_1"}},
            {"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": damier_id, "start_ms": 0,
                "duration_ms": 2000}}])
        assert code == 0, payload
        grad_plain = gradient(frame_rgb(render_petit(), 0.5))
        effet("sharpen", {"sharpen_amount": 2.0}, intensity=1.0)
        grad_sharp = gradient(frame_rgb(render_petit(), 0.5))
        preuve(244, grad_sharp > grad_plain * 1.10,
               f"netteté rendue : gradient moyen {grad_plain:.2f} "
               f"-> {grad_sharp:.2f} (unsharp amount 2)",
               "yourcut.effect_add")
        retirer_effet()

        # 250 vignettage : coins assombris vs centre.
        code, payload = ops_plan([
            {"op": "clip.remove", "params": {"clip_id": "clip_1"}},
            {"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": gris_id, "start_ms": 0,
                "duration_ms": 2000}}])
        assert code == 0, payload
        effet("vignette", {"vignette_strength": 1.0}, intensity=1.0)
        data = frame_rgb(render_petit(), 0.5)
        center = pixel(data, 160, 90)[0]
        corner = pixel(data, 2, 2)[0]
        preuve(250, center > 100 and corner < center - 40,
               f"vignettage rendu : centre={center} coin={corner}",
               "yourcut.effect_add")
        retirer_effet()

        # Style sous-titres 580-582 + export ASS 589 + 583 tentée.
        business = {"action": "set", "caption_id": "cap_v12",
                    "start_ms": 0, "end_ms": 2000,
                    "text": "BONJOUR VAGUE 12",
                    "font_family": "mono", "font_size_px": 64,
                    "text_color": "yellow",
                    "background_color": "black",
                    "position": "top"}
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
        preuve(580, style.get("text_color") == "yellow"
               and style.get("background_color") == "black",
               f"couleurs sous-titres posées et relues "
               f"captions_get style={style}",
               "yourcut.captions_update")
        preuve(581, style.get("font_family") == "mono"
               and style.get("font_size_px") == 64,
               f"police/taille sous-titres posées et relues "
               f"style={style}",
               "yourcut.captions_update")
        preuve(582, style.get("position") == "top",
               f"position sous-titres posée et relue style={style}",
               "yourcut.captions_update")
        # Burn-in mesuré : jaune en haut de l'image.
        data = frame_rgb(render_petit(), 0.5)
        yellow_top = sum(
            1 for y in range(60) for x in range(320)
            if (lambda p: p[0] > 180 and p[1] > 180
                and p[2] < 100)(pixel(data, x, y)))
        preuve(580, yellow_top > 100,
               f"couleurs sous-titres brûlées mesurées : "
               f"{yellow_top} px jaunes en haut (position top)",
               "yourcut.render_create")
        # Export ASS.
        code, payload = action("export_interchange",
                               {"format": "ass"})
        ass_file = artefact_fichier(payload, {".ass"})
        content = (ass_file.read_text(encoding="utf-8")
                   if ass_file else "")
        preuve(589, code == 0 and "[V4+ Styles]" in content
               and "DejaVu Sans Mono,64" in content
               and "&H0000FFFF" in content
               and "BONJOUR VAGUE 12" in content,
               f"export ASS style transporté : "
               f"{ass_file.name if ass_file else 'absent'} "
               f"mono 64 jaune BGR relu",
               "yourcut.export_interchange")
        preuve(583, False,
               "gestion des lignes non branchée : aucun champ "
               "max_lines/rewrap dans captions_update (style "
               "couleur/police/position seulement), non promue",
               "yourcut.captions_update")

        # JPEG 789 / GIF 785+835 via thumbnail_generate.
        code, payload = action("thumbnail_generate", {
            "asset_id": video_id, "at_ms": 200, "width": 320,
            "format": "jpeg"})
        jpg = artefact_fichier(payload, {".jpg", ".jpeg"})
        preuve(789, code == 0 and jpg is not None
               and jpg.read_bytes()[:3] == b"\xff\xd8\xff",
               f"JPEG exporté : {jpg.name if jpg else 'absent'} "
               f"magic FFD8FF, {jpg.stat().st_size if jpg else 0} o",
               "yourcut.thumbnail_generate")
        code, payload = action("thumbnail_generate", {
            "asset_id": video_id, "at_ms": 0, "width": 320,
            "format": "gif", "duration_ms": 1000, "fps": 10})
        gif = artefact_fichier(payload, {".gif"})
        gif_ok = code == 0 and gif is not None and \
            gif.read_bytes()[:6] in (b"GIF87a", b"GIF89a")
        frames = 0
        if gif_ok:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-count_frames",
                 "-select_streams", "v:0", "-show_entries",
                 "stream=nb_read_frames,codec_name", "-of", "json",
                 str(gif)], check=True, capture_output=True,
                text=True)
            stream = json.loads(out.stdout)["streams"][0]
            frames = int(stream["nb_read_frames"])
            gif_ok = stream["codec_name"] == "gif" and frames >= 5
        preuve(835, gif_ok,
               f"exportation GIF animé : "
               f"{gif.name if gif else 'absent'} {frames} frames "
               f"relues ffprobe",
               "yourcut.thumbnail_generate")
        preuve(785, gif_ok,
               f"format GIF : même artefact animé {frames} frames",
               "yourcut.thumbnail_generate")

        # Chapitres 909 via publish_metadata_generate.
        code, payload = action("publish_metadata_generate", {
            "platform": "youtube", "topic": "Vague 12",
            "keywords": ["yourcut"], "language": "fr"})
        metadata = payload.get("metadata") or {}
        chapters = metadata.get("chapters") or []
        preuve(909, code == 0 and len(chapters) >= 1
               and "00:00" in metadata.get("description", ""),
               f"chapitres générés depuis clips timeline : "
               f"{chapters} + description MM:SS",
               "yourcut.publish_metadata_generate")

        # WebM 781 / VP9 783 via preset utilisateur réel.
        code, payload = action("preset_create", {
            "preset_id": "user-vague12-webm", "name": "WebM VP9",
            "width": 320, "height": 180, "container": "webm",
            "video_codec": "vp9", "audio_codec": "opus"})
        print("preset_create webm:", code,
              json.dumps(payload)[:400], flush=True)
        if code == 0:
            f_webm, payload_r = render({
                "preset_id": "user-vague12-webm", "width": 320,
                "height": 180, "include_before_after": False})
            codec = ""
            if f_webm is not None:
                streams = probe(f_webm)["streams"]
                codec = next((s["codec_name"] for s in streams
                              if s["codec_type"] == "video"), "")
            preuve(781, f_webm is not None
                   and f_webm.suffix == ".webm",
                   f"WebM rendu via preset utilisateur : "
                   f"{f_webm.name if f_webm else 'absent'} "
                   f"codec={codec}",
                   "yourcut.render_create")
            preuve(783, codec == "vp9",
                   f"VP9 rendu et relu ffprobe codec={codec}",
                   "yourcut.render_create")
        else:
            preuve(781, False,
                   f"preset WebM refusé : "
                   f"{json.dumps(payload)[:300]}",
                   "yourcut.preset_create")
            preuve(783, False, "VP9 non tenté (preset refusé)",
                   "yourcut.preset_create")

        # MP3 793 via bounce SoundCraft ou preset audio mp3.
        code, payload = action("audio_bounce_create", {
            "mode": "mix", "format": "mp3"})
        print("bounce mp3:", code, json.dumps(payload)[:400],
              flush=True)
        mp3 = artefact_fichier(payload, {".mp3"})
        if code == 0 and mp3 is not None:
            streams = probe(mp3)["streams"]
            codec = streams[0]["codec_name"] if streams else ""
            preuve(793, codec == "mp3",
                   f"MP3 bounce exporté {mp3.name} codec={codec}",
                   "yourcut.audio_bounce_create")
        else:
            preuve(793, False,
                   f"bounce MP3 non prouvé code={code} "
                   f"{json.dumps(payload)[:300]}",
                   "yourcut.audio_bounce_create")

        bilan = {
            "date": "2026-12-23", "vague": 12,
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
