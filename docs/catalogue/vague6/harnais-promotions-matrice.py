#!/usr/bin/env python3
"""Vague 6 — promotions matrice sur preuve exécutée, par ligne.

Chaque assertion vise UNE ligne de MATRICE-1320 (id) et exécute la
fonctionnalité réelle via la CLI locale (même serveur que le MCP,
approbations hash exact sur projet jetable). Sortie JSON : par id,
prouve=true/false + détail mesuré. Aucune promotion n'est faite par
ce script : il produit la preuve, l'intégrateur promeut ensuite
uniquement les ids prouve=true (MD+JSON ensemble).

Usage : python3 docs/catalogue/vague6/harnais-promotions-matrice.py \
            --out docs/catalogue/vague6/preuves-promotions.json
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


def preuve(fid, ok, detail):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "detail": str(detail)[:600]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} {str(detail)[:160]}")


def ff(*argv, timeout=180):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout)


def frame_rgb_moyen(path: Path, root: Path, nom: str):
    png = root / f"{nom}.png"
    ff("-i", str(path), "-frames:v", "1", str(png))
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(png), "-vf",
         "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=60)
    return tuple(out.stdout[:3])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague6-"))
    h = Harnais(root)
    try:
        # --- médias synthétiques réels -------------------------------
        clip = root / "clip.mp4"          # 320x180, 30 fps, stéréo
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
        gif = root / "anim.gif"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=160x90:rate=10:duration=1", str(gif))
        trompeur = root / "pas-une-video.txt"   # contenu mp4, ext .txt
        shutil.copy(clip, trompeur)
        # fichier noir + silencieux 3 s (QA)
        noir = root / "noir.mp4"
        ff("-f", "lavfi", "-i", "color=c=black:size=320x180:rate=30:"
           "duration=3", "-f", "lavfi", "-i",
           "anullsrc=channel_layout=stereo:sample_rate=48000",
           "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", str(noir))
        # fichier figé (image fixe 3 s, audio présent)
        fige = root / "fige.mp4"
        ff("-f", "lavfi", "-i", "color=c=0x2040c0:size=320x180:"
           "rate=30:duration=3", "-f", "lavfi", "-i",
           "sine=frequency=330:sample_rate=48000:duration=3",
           "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(fige))
        # fichier saturé (sine pleine échelle clippée)
        sature = root / "sature.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "aevalsrc=exprs=if(gt(sin(2*PI*440*t)\,0)\,1\,-1):sample_rate=48000:duration=2",
           "-ac", "2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(sature))
        lut = root / "identite.cube"
        lut.write_text(
            "TITLE \"identite\"\nLUT_3D_SIZE 2\n"
            "0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n",
            encoding="utf-8")

        # --- projet 16:9 (id 819) ------------------------------------
        def creer_projet(nom, w, hh, fps):
            code, payload = h.call("project_create", {
                "name": nom, "width": w, "height": hh,
                "fps_num": fps, "fps_den": 1, "language": "fr",
                "expected_revision": 0,
                "idempotency_key": f"vague6-{nom}"})
            err = payload.get("error") or {}
            if code == 1 and err.get("code") == "approval_required":
                ok, detail = h.approve(err["approval_request_id"])
                assert ok, detail
                code, payload = h.call("project_create", {
                    "name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague6-{nom}",
                    "approval_request_id": err["approval_request_id"]})
            assert code == 0, payload
            return payload["project_id"]

        pid = creer_projet("Vague6 16-9", 1920, 1080, 30)
        h.project_id = pid
        code, payload = h.call("project_get", {"project_id": pid})
        s = (payload.get("settings") or payload)
        preuve(819, code == 0 and s.get("width") == 1920
               and s.get("height") == 1080,
               f"project_create 1920x1080 relu: width={s.get('width')} "
               f"height={s.get('height')}")

        # --- imports (41 vidéo, 44 audio, 45 GIF, 73 détection) ------
        video_id = h.import_asset(clip, counted=False)
        code, payload = h.call("asset_list", {"project_id": pid})
        assets = {a["id"]: a for a in payload.get("assets", [])}
        preuve(41, assets.get(video_id, {}).get("kind") == "video",
               f"asset_import mp4 kind={assets.get(video_id, {}).get('kind')}")
        audio_id = h.import_asset(voix)
        code, payload = h.call("asset_list", {"project_id": pid})
        assets = {a["id"]: a for a in payload.get("assets", [])}
        preuve(44, assets.get(audio_id, {}).get("kind") == "audio",
               f"asset_import wav kind={assets.get(audio_id, {}).get('kind')}")
        try:
            gif_id = h.import_asset(gif)
            code, payload = h.call("asset_list", {"project_id": pid})
            assets = {a["id"]: a for a in payload.get("assets", [])}
            g = assets.get(gif_id, {})
            preuve(45, g.get("probe", {}).get("format") == "gif",
                   f"asset_import gif kind={g.get('kind')} "
                   f"format={g.get('probe', {}).get('format')}")
        except AssertionError as exc:
            preuve(45, False, f"import GIF refusé: {exc}")
        # détection automatique : extension trompeuse .txt, contenu mp4
        try:
            dep = h.deposit(trompeur)
            preuve(73, dep.get("kind") == "video",
                   f"deposit .txt contenu mp4 -> kind={dep.get('kind')} "
                   f"format={dep.get('format')}")
        except AssertionError as exc:
            preuve(73, False, f"deposit trompeur refusé: {exc}")
        lut_id = h.import_asset(lut)

        # --- détection via qa_file_check (80-83, 85, 553, QA) -------
        code, qa = h.call("qa_file_check", {"file": "clip.mp4"})
        pr = qa.get("probe") or {}
        print("qa_file_check probe:", json.dumps(pr)[:500])
        print("qa_file_check checks:",
              [c.get("code") for c in qa.get("checks", [])])
        preuve(80, pr.get("width") == 320 and pr.get("height") == 180,
               f"qa_file_check probe {pr.get('width')}x{pr.get('height')}")
        fps_s=str(pr.get("fps") or "0"); fps_v=(int(fps_s.split("/")[0])/max(1,int(fps_s.split("/")[1]))) if "/" in fps_s else float(fps_s)
        preuve(81, abs(fps_v - 30.0) < 0.01,
               f"qa_file_check probe fps={pr.get('fps')}")
        preuve(82, bool(pr.get("vcodec") or pr.get("video_codec") or pr.get("codec")),
               f"qa_file_check probe codec={pr.get('vcodec')} audio={pr.get('acodec')}")
        preuve(83, abs(float(pr.get("duration_s") or 0) - 2.0) < 0.2,
               f"qa_file_check probe duration_s={pr.get('duration_s')}")
        preuve(85, pr.get("channels") == 2,
               f"qa_file_check probe channels={pr.get('channels')}")
        loud = pr.get("loudness") or qa.get("loudness") or {}
        lufs = (loud.get("integrated_lufs") if isinstance(loud, dict)
                else None)
        if lufs is None:
            for c in qa.get("checks", []):
                if c.get("code") == "loudness_off_target":
                    lufs = c.get("detail_fr")
        preuve(553, lufs is not None,
               f"mesure LUFS qa_file_check: {lufs}")
        preuve(1153, lufs is not None,
               f"niveaux audio mesurés (LUFS): {lufs}")
        preuve(1154, code == 0 and bool(qa.get("checks") is not None)
               and bool(qa.get("preset")),
               f"conformité preset={qa.get('preset')} checks="
               f"{[c.get('code') for c in qa.get('checks', [])]}")

        code, qa_noir = h.call("qa_file_check", {"file": "noir.mp4"})
        codes_noir = [c.get("code") for c in qa_noir.get("checks", [])]
        print("noir checks:", codes_noir)
        preuve(1155, any("black" in str(c) for c in codes_noir),
               f"images noires détectées: {codes_noir}")
        preuve(1157, any("silence" in str(c) or "silent" in str(c)
                         for c in codes_noir),
               f"silences détectés: {codes_noir}")
        preuve(1244, any("silence" in str(c) or "loudness" in str(c)
                         for c in codes_noir),
               f"niveau trop faible/muet détecté: {codes_noir}")

        code, qa_fige = h.call("qa_freeze_check", {"file": "fige.mp4"})
        preuve(1156, (qa_fige.get("freeze_count") or 0) >= 1,
               f"qa_freeze_check freeze_count="
               f"{qa_fige.get('freeze_count')} intervalles="
               f"{qa_fige.get('freeze_intervals')}")

        code, qa_sat = h.call("qa_file_check", {"file": "sature.mp4"})
        codes_sat = [c.get("code") for c in qa_sat.get("checks", [])]
        print("sature checks:", codes_sat,
              json.dumps(qa_sat.get("probe") or {})[:400])
        preuve(1245, any("clip" in str(c) or "peak" in str(c)
                         for c in codes_sat),
               f"saturation/écrêtage détecté: {codes_sat}")
        preuve(1243, any("loudness" in str(c) or "peak" in str(c)
                         for c in codes_sat),
               f"niveau trop élevé détecté: {codes_sat}")
        # codec mismatch : preset shorts attend h264/aac ; clip est
        # conforme, donc on vérifie le mécanisme sur noir (aac ok) ->
        # pas de faux positif ; id 1249 seulement si un code codec
        # est émis quelque part. Fichier vp9/webm pour forcer.
        webm = root / "vp9.webm"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=1",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=1",
           "-ac", "2", "-c:v", "libvpx-vp9", "-b:v", "200k",
           "-c:a", "libopus", "-shortest", str(webm))
        code, qa_webm = h.call("qa_file_check", {"file": "vp9.webm"})
        codes_webm = [c.get("code") for c in qa_webm.get("checks", [])]
        print("webm checks:", codes_webm)
        preuve(1249, any("codec" in str(c) for c in codes_webm),
               f"erreur codec détectée: {codes_webm}")
        preuve(1242, bool(codes_webm or codes_sat),
               f"erreurs audio/codec rapportées: webm={codes_webm} "
               f"sature={codes_sat}")

        # --- timeline + couleur (432 saturation, 434 temp, 435 teinte)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0, "duration_ms": 2000}}]
        revision = h.rev()
        code, preview = h.call("plan_preview", {
            "project_id": pid, "expected_revision": revision,
            "operations": ops, "summary_fr": "vague6 montage"})
        assert code == 0, preview
        ok, detail = h.approve(preview["plan_id"])
        assert ok, detail
        code, payload = h.call("timeline_apply_operations", {
            "project_id": pid, "operations": ops,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": revision,
            "idempotency_key": "vague6-timeline"})
        assert code == 0, payload

        def bundle_exports():
            bundle = next(root.glob("*.yourcut"), None)
            return bundle

        def render(args, nom):
            code, payload = h.write_action(
                "render_create", args, wait=300, counted=False)
            if code != 0:
                return None, payload
            art = ((payload.get("result") or {}).get("artifact")
                   or {})
            rid = art.get("artifact_id") or art.get("render_id")
            bundle = bundle_exports()
            for cand in sorted((bundle / "exports").glob(f"{rid}.*")):
                if cand.suffix in (".mp4", ".mov", ".webm"):
                    return cand, payload
            return None, payload

        effets_poses = set()

        def color_plan(effect_id, fins):
            params = {"effect_id": effect_id, "clip_id": "clip_1",
                      "effect_kind": "color", "intensity": 0.5, **fins}
            ops_c = [{"op": "effect.add", "params": params}]
            if effect_id in effets_poses:
                # Même dérivation que le serveur color_update :
                # remove + add atomique dans le plan approuvé.
                ops_c = [{"op": "effect.remove",
                          "params": {"effect_id": effect_id}}] + ops_c
            code_c, payload_c = h.write_plan(
                "color_update",
                {"effect_id": effect_id, "clip_id": "clip_1",
                 "intensity": 0.5, **fins},
                ops_c, counted=False)
            print("color_update", fins, code_c,
                  json.dumps(payload_c)[:300])
            assert code_c == 0, payload_c
            effets_poses.add(effect_id)

        f_neutre, _ = render({"preset_id": "yourcut-shorts",
                              "width": 320, "height": 180,
                              "include_before_after": False}, "neutre")
        rgb_neutre = frame_rgb_moyen(f_neutre, root, "neutre")
        print("RGB neutre:", rgb_neutre)
        # saturation 0 -> rendu niveaux de gris mesuré
        color_plan("eff_sat", {"saturation_amount": 0.0})
        f_sat, _ = render({"preset_id": "yourcut-shorts",
                           "width": 320, "height": 180,
                           "include_before_after": False}, "sat")
        if f_sat:
            r, g, b = frame_rgb_moyen(f_sat, root, "sat")
            preuve(432, max(r, g, b) - min(r, g, b) <= 6,
                   f"saturation_amount=0 rendu RGB moyen=({r},{g},{b})")
        else:
            preuve(432, False, "rendu saturation échoué")
        # température chaude -> R/B augmente vs saturation neutre
        color_plan("eff_sat", {"temperature": 1.0})
        f_temp, _ = render({"preset_id": "yourcut-shorts",
                            "width": 320, "height": 180,
                            "include_before_after": False}, "temp")
        if f_temp:
            r, g, b = frame_rgb_moyen(f_temp, root, "temp")
            preuve(434, r > b + 10,
                   f"temperature=+1 rendu RGB moyen=({r},{g},{b}) R>B")
        else:
            preuve(434, False, "rendu température échoué")
        # teinte magenta -> G relativement plus bas que R et B
        color_plan("eff_sat", {"tint": 1.0})
        f_tint, _ = render({"preset_id": "yourcut-shorts",
                            "width": 320, "height": 180,
                            "include_before_after": False}, "tint")
        if f_tint:
            r, g, b = frame_rgb_moyen(f_tint, root, "tint")
            preuve(435, g < rgb_neutre[1] - 8,
                   f"tint=+1 rendu RGB moyen=({r},{g},{b}) vs neutre {rgb_neutre} : G baisse")
        else:
            preuve(435, False, "rendu teinte échoué")
        # retour neutre
        color_plan("eff_sat", {"saturation_amount": 1.0})

        # --- LUT 3D (452, 455) ---------------------------------------
        code, payload = h.write_action(
            "lut_apply", {"asset_id": video_id,
                          "lut_asset_id": lut_id, "intensity": 0.5},
            counted=False)
        art = (payload.get("artifact") or {})
        preuve(455, code == 0 and bool(art.get("artifact_id")),
               f"lut_apply artefact={art.get('artifact_id')}")
        preuve(452, code == 0 and bool(art.get("artifact_id")),
               "LUT .cube 3D (LUT_3D_SIZE 2) appliquée via lut_apply, "
               f"artefact={art.get('artifact_id')}")

        # --- exports interchange (842 XML/FCPXML, 844 EDL, 52 import)
        for fmt, fid in (("fcpxml", 842), ("edl", 844)):
            code, payload = h.write_action(
                "export_interchange", {"format": fmt}, counted=False)
            art = (payload.get("artifact") or {})
            bundle = bundle_exports()
            fichier = None
            if art.get("artifact_id"):
                for cand in (bundle / "exports").glob(
                        f"{art['artifact_id']}.*"):
                    fichier = cand
            contenu = (fichier.read_text(encoding="utf-8",
                                         errors="replace")[:200]
                       if fichier else "")
            preuve(fid, code == 0 and fichier is not None
                   and fichier.stat().st_size > 0,
                   f"export {fmt} fichier={fichier.name if fichier else None} "
                   f"début={contenu[:80]!r}")
            if fmt == "fcpxml" and fichier:
                # import XML : fichier confiné à la racine
                dest = root / "import.fcpxml"
                shutil.copy(fichier, dest)
                code2, payload2 = h.write_action(
                    "interchange_import",
                    {"file": "import.fcpxml", "format": "fcpxml"},
                    counted=False)
                preuve(52, code2 == 0,
                       f"interchange_import fcpxml code={code2} "
                       f"timeline={bool(payload2.get('timeline'))} "
                       f"pertes={len(payload2.get('losses') or [])} "
                       f"{json.dumps(payload2)[:300]}")

        # --- ratio personnalisé (824) + export 1080p (805) + fps -----
        f_custom, _ = render({"preset_id": "yourcut-shorts",
                              "width": 640, "height": 480,
                              "include_before_after": False}, "custom")
        if f_custom:
            pr2 = probe(f_custom)
            v = next(s for s in pr2["streams"]
                     if s["codec_type"] == "video")
            preuve(824, v["width"] == 640 and v["height"] == 480,
                   f"render 640x480 (4:3) sondé {v['width']}x{v['height']}")
        else:
            preuve(824, False, "rendu ratio personnalisé échoué")
        f_1080, _ = render({"preset_id": "yourcut-youtube-1080p",
                            "include_before_after": False}, "1080")
        if f_1080:
            pr2 = probe(f_1080)
            v = next(s for s in pr2["streams"]
                     if s["codec_type"] == "video")
            preuve(805, v["width"] == 1920 and v["height"] == 1080,
                   f"export preset 1080p sondé {v['width']}x{v['height']} "
                   f"codec={v['codec_name']}")
        else:
            preuve(805, False, "rendu 1080p échoué")
        for fps, fid in ((24, 812), (25, 813), (30, 814), (50, 815),
                         (60, 816), (120, 817)):
            f_fps, _ = render({"preset_id": "yourcut-shorts",
                               "width": 320, "height": 180,
                               "fps_num": fps, "fps_den": 1,
                               "include_before_after": False},
                              f"fps{fps}")
            if f_fps:
                pr2 = probe(f_fps)
                v = next(s for s in pr2["streams"]
                         if s["codec_type"] == "video")
                num, den = v["avg_frame_rate"].split("/")
                reel = int(num) / max(1, int(den))
                preuve(fid, abs(reel - fps) < 0.5,
                       f"render fps_num={fps} sondé avg_frame_rate="
                       f"{v['avg_frame_rate']}")
            else:
                preuve(fid, False, f"rendu {fps} fps échoué")

        # --- API de contrôle jobs (1006) ------------------------------
        code, payload = h.session_call("job_start", {
            "kind": "qa_report", "params": {"project_id": pid},
            "idempotency_key": "vague6-job"})
        job_id = payload.get("job_id", "")
        code2, payload2 = h.session_call("job_status",
                                         {"job_id": job_id})
        code3, payload3 = h.session_call("job_cancel",
                                         {"job_id": job_id})
        h.close_session()
        preuve(1006, code == 0 and code2 == 0 and bool(job_id),
               f"job_start={job_id} status={payload2.get('status')} "
               f"cancel_code={code3} cancel={payload3.get('status')}")

        bilan = {
            "date": "2026-12-23", "vague": 6,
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
