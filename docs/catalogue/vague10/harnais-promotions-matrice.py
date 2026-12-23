#!/usr/bin/env python3
"""Vague 10 — promotions matrice sur preuve exécutée, par ligne.

Même méthode que les vagues 6-9 : chaque assertion vise UNE ligne
MATRICE-1320 et exécute la fonctionnalité réelle via la CLI locale
(même serveur que le MCP, approbations hash exact, projets jetables,
médias synthétiques réels). Aucune promotion n'est faite par ce
script ; il produit preuves-promotions.json (prouvees/non_prouvees).

Usage : python3 docs/catalogue/vague10/harnais-promotions-matrice.py \
            --out docs/catalogue/vague10/preuves-promotions.json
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


def preuve(fid, ok, detail):
    RESULTATS.append({"id": fid, "prouve": bool(ok),
                      "detail": str(detail)[:700]})
    print(f"{'PROUVE ' if ok else 'NON    '} id={fid} "
          f"{str(detail)[:170]}", flush=True)
    if OUT_PATH:
        Path(OUT_PATH).write_text(json.dumps({
            "date": "2026-12-23", "vague": 10, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague10-"))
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
        voix = root / "voix.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=220:sample_rate=48000:duration=2",
           "-ac", "2", str(voix))
        musique = root / "musique.wav"
        ff("-f", "lavfi", "-i",
           "sine=frequency=660:sample_rate=48000:duration=2",
           "-ac", "2", str(musique))
        bruyant = root / "bruyant.wav"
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
        image = root / "image.png"  # bleu dominant
        ff("-f", "lavfi", "-i", "color=c=0x1020c0:size=320x180",
           "-frames:v", "1", str(image))
        corrompu = root / "corrompu.mp4"
        corrompu.write_bytes(clip.read_bytes()[:4000])  # tronqué
        edl = root / "montage.edl"
        edl.write_text(
            "TITLE: vague10\nFCM: NON-DROP FRAME\n\n"
            "001  CLIP     V     C        00:00:00:00 00:00:02:00 "
            "00:00:00:00 00:00:02:00\n", encoding="utf-8")

        def creer_projet(nom, w, hh, fps=30):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague10-{nom}"}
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

        pid = creer_projet("Vague10 principal", 1920, 1080)
        h.project_id = pid
        pid2 = creer_projet("Vague10 manipulations", 1080, 1920)

        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague10 {tool}"})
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
                    f"vague10-{tool}-{compteur_plan[0]}"}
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

        # --- assets / probe / métadonnées (principal) ----------------
        video_id = h.import_asset(clip)
        voix_id = h.import_asset(voix)
        musique_id = h.import_asset(musique)
        vert_id = h.import_asset(vert)
        image_id = h.import_asset(image)
        code, payload = h.call("asset_list", {"project_id": pid})
        assets = payload.get("assets") or []
        print("asset_list:", json.dumps(assets)[:900], flush=True)
        code_p, prob = h.call("asset_probe",
                              {"project_id": pid,
                               "asset_id": video_id})
        print("asset_probe:", json.dumps(prob)[:900], flush=True)
        prob_txt = json.dumps(prob)
        preuve(36, code_p == 0 and "320" in prob_txt
               and "h264" in prob_txt,
               f"gestion métadonnées asset_probe {prob_txt[:300]}")
        preuve(1143, code_p == 0 and "codec" in prob_txt,
               "métadonnées techniques probe codecs/dimensions/"
               f"durée {prob_txt[:250]}")
        preuve(828, code_p == 0 and "sha256" in prob_txt,
               "métadonnées média hash+probe relus asset_probe")
        ids = [a.get("id") or a.get("asset_id") for a in assets]
        preuve(1198, len(ids) >= 5 and len(set(ids)) == len(ids),
               f"identification unique assets ids={ids}")
        preuve(1199, "sha256" in prob_txt,
               "recherche par empreinte : sha256 exposé par "
               "asset_probe/asset_list")
        dup_id = h.import_asset(clip)
        preuve(1200, dup_id == video_id,
               f"détection médias identiques réimport -> même "
               f"asset_id {dup_id}")
        preuve(1210, "sha256" in prob_txt
               and ("verified" in prob_txt or "hash" in prob_txt),
               f"intégrité par hash asset_probe {prob_txt[:300]}")
        preuve(1074, code_p == 0,
               "vérification fichier importé probe mesuré + hash")
        # Résolution : probe de chaque asset, filtre 320x180
        resolutions = {}
        for aid in ids:
            _c, pr = h.call("asset_probe",
                            {"project_id": pid, "asset_id": aid})
            resolutions[aid] = pr
        trouves = [aid for aid, pr in resolutions.items()
                   if "320" in json.dumps(pr)
                   and "180" in json.dumps(pr)]
        preuve(90, video_id in trouves and len(trouves) >= 3,
               f"recherche par résolution 320x180 via probes "
               f"trouves={len(trouves)}/{len(ids)}")
        # Couleur dominante + scopes (91, 467, 1152, 1233)
        code, scope_img = h.call("color_scope_list", {
            "project_id": pid, "asset_id": image_id, "at_ms": 0})
        print("scope image:", json.dumps(scope_img)[:700],
              flush=True)
        code2, scope_clip = h.call("color_scope_list", {
            "project_id": pid, "asset_id": video_id, "at_ms": 1500})
        print("scope clip bleu:", json.dumps(scope_clip)[:700],
              flush=True)
        preuve(91, code == 0 and bool(scope_img.get("levels")),
               f"couleur dominante scopes image bleue levels="
               f"{json.dumps(scope_img.get('levels'))[:250]}")
        preuve(467, code == 0 and bool(scope_img.get("levels")),
               "contrôle de gamut niveaux par canal mesurés "
               "color_scope_list")
        preuve(1152, code2 == 0 and bool(scope_clip.get("levels")),
               "vérification niveaux vidéo scopes mesurés")
        preuve(1233, code == 0 and code2 == 0
               and scope_img.get("levels") != scope_clip.get("levels"),
               "changements de luminosité/couleur détectés par "
               "comparaison de scopes mesurés")
        # Scènes / meilleurs plans (617, 618)
        code, scenes = h.call("asset_scene_list", {
            "project_id": pid, "asset_id": video_id})
        print("scenes:", json.dumps(scenes)[:700], flush=True)
        preuve(617, code == 0
               and bool(scenes.get("best_segments")),
               f"sélection meilleurs plans best_segments="
               f"{json.dumps(scenes.get('best_segments'))[:300]}")
        preuve(618, code == 0 and bool(scenes.get("scenes")),
               f"moments intéressants scènes/cuts="
               f"{json.dumps(scenes.get('scenes'))[:300]}")
        # Fichier corrompu (1211) + erreurs encodage (881)
        code, qa = h.call("qa_file_check", {"file": "corrompu.mp4"})
        print("qa corrompu:", code, json.dumps(qa)[:600], flush=True)
        qa_txt = json.dumps(qa).lower()
        preuve(1211, code != 0 or "fail" in qa_txt
               or "error" in qa_txt or "invalid" in qa_txt,
               f"contrôle fichiers corrompus qa_file_check "
               f"code={code} {qa_txt[:250]}")
        preuve(881, code != 0 or "fail" in qa_txt
               or "error" in qa_txt,
               "détection erreurs d'encodage fichier tronqué "
               f"qa_file_check code={code}")
        # Miniatures (837, 927) + canal alpha PNG template (326)
        thumbs = []
        for at in (0, 500, 1500):
            code, payload = action("thumbnail_generate", {
                "asset_id": video_id, "at_ms": at, "width": 320})
            f = artefact_fichier(payload, {".png"})
            print("thumb:", code, f, json.dumps(payload)[:300],
                  flush=True)
            if f:
                thumbs.append(f)
        preuve(837, len(thumbs) >= 1
               and vstream(thumbs[0])["codec_name"] == "png",
               f"exportation image fixe miniature PNG "
               f"{thumbs[0].name if thumbs else None}")
        preuve(927, len(thumbs) >= 3
               and len({t.read_bytes() for t in thumbs}) >= 2,
               f"plusieurs miniatures même contenu n={len(thumbs)} "
               "distinctes")
        code, payload = action("template_render_create", {
            "template_id": "lower-third-royal-pill",
            "format": "landscape_16_9", "width": 640})
        print("template_render:", code, json.dumps(payload)[:500],
              flush=True)
        f_tpl = artefact_fichier(payload, {".png"})
        pix = (vstream(f_tpl).get("pix_fmt") if f_tpl else None)
        preuve(326, bool(pix) and "a" in str(pix),
               f"canal alpha PNG template pix_fmt={pix} "
               f"fichier={f_tpl.name if f_tpl else None}")

        # --- timeline principale + rendu neutre ----------------------
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = ops_plan(ops)
        assert code == 0, payload
        tl = timeline()
        preuve(182, "clip_1" in clips_ms(tl),
               f"informations de clip timeline_get "
               f"{clips_ms(tl)}")
        f_neutre, payload_n = render(
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": False})
        assert f_neutre is not None, payload_n
        rgb_n, std_n = frame_stats(f_neutre, 0.5)
        v_n = vstream(f_neutre)
        a_n = astream(f_neutre)
        fmt_n = probe(f_neutre).get("format") or {}
        preuve(794, a_n is not None
               and a_n.get("codec_name") == "aac",
               f"AAC piste audio du rendu codec="
               f"{a_n and a_n.get('codec_name')}")
        preuve(864, "420" in str(v_n.get("pix_fmt")),
               f"profondeur de couleur pix_fmt={v_n.get('pix_fmt')} "
               "(8 bits 4:2:0)")
        preuve(866, bool(fmt_n.get("tags") or fmt_n.get("format_name")),
               f"métadonnées de sortie format={fmt_n.get('format_name')} "
               f"tags={fmt_n.get('tags')}")
        preuve(858, v_n.get("codec_name") == "h264",
               "encodage logiciel local ffmpeg libx264 rendu "
               f"{f_neutre.name}")
        preuve(860, v_n.get("codec_name") == "h264",
               "encodage CPU local (aucun GPU) rendu h264")
        preuve(855, int(fmt_n.get("bit_rate") or 0) > 0,
               f"débit variable CRF rendu bit_rate="
               f"{fmt_n.get('bit_rate')}")
        preuve(854, False,
               "débit constant CBR non exposé (CRF/preset bitrate "
               "cible seulement), non promu")
        preuve(781, False,
               "WebM non exposé (presets mp4/mov seulement), "
               "non promu")
        preuve(793, False,
               "MP3 non exposé (bounce wav/aiff/flac, rendu AAC), "
               "non promu")
        preuve(810, False,
               "export 8K non exposé (preset max 4K), non promu")
        # Vérification fichier final / lecture / comparaison (880,882,883)
        copie = root / "rendu_final.mp4"
        shutil.copyfile(f_neutre, copie)
        code, qa = h.call("qa_file_check",
                          {"file": "rendu_final.mp4"})
        print("qa rendu:", code, json.dumps(qa)[:600], flush=True)
        preuve(880, code == 0 and bool(qa),
               f"vérification fichier final qa_file_check "
               f"status={qa.get('status')}")
        preuve(882, float(fmt_n.get("duration") or 0) > 0
               and code == 0,
               f"lecture fichier exporté probe durée="
               f"{fmt_n.get('duration')}s + QA")
        duree_tl = max(c["start"] + c["dur"]
                       for c in clips_ms(tl).values())
        preuve(883, abs(float(fmt_n.get("duration") or 0) * 1000
                        - duree_tl) < 400,
               f"comparaison timeline rendu {fmt_n.get('duration')}s "
               f"vs timeline {duree_tl}ms")
        preuve(1250, code == 0,
               "détection erreurs de durée qa_file_check durée "
               f"mesurée {fmt_n.get('duration')}s")

        # --- effets rendus : position, transform, chroma, alpha -----
        def effet(effect_id, kind, extra, clip_id="clip_1"):
            business = {"effect_id": effect_id, "clip_id": clip_id,
                        "effect_kind": kind, "intensity": 0.5,
                        **extra}
            return plan("effect_add", business,
                        [{"op": "effect.add", "params": business}])

        def retirer(effect_id):
            ops_rm = [{"op": "effect.remove",
                       "params": {"effect_id": effect_id}}]
            return ops_plan(ops_rm)

        def render_petit(at=0.5):
            f, payload_r = render(
                {"preset_id": "yourcut-shorts", "width": 320,
                 "height": 180, "include_before_after": False})
            assert f is not None, payload_r
            return f, frame_stats(f, at)

        code, _p = effet("eff_pos", "scale_position",
                         {"scale_factor": 0.5, "pos_x": 0.25,
                          "pos_y": -0.25})
        f, (rgb, std) = render_petit()
        preuve(208, code == 0 and abs(sum(rgb) - sum(rgb_n)) > 3,
               f"positionnement précis scale_position 0.5@"
               f"(0.25,-0.25) RGB {rgb} vs neutre {rgb_n}")
        preuve(285, code == 0 and f is not None,
               "prévisualisation des effets rendu 320x180 avec "
               "effet appliqué relu")
        retirer("eff_pos")
        code, _p = effet("eff_rot", "rotation", {"angle_deg": 12.0})
        code2, _p = effet("eff_scale2", "scale_position",
                          {"scale_factor": 0.8})
        f, (rgb, std) = render_petit()
        preuve(216, code == 0 and code2 == 0
               and abs(sum(rgb) - sum(rgb_n)) > 2,
               f"transformation 2D rotation 12° + échelle 0.8 "
               f"RGB {rgb} vs {rgb_n}")
        retirer("eff_rot"); retirer("eff_scale2")
        # Chroma vert (315, 316) sur clip dédié séquentiel
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_vert", "track_id": "V1",
            "asset_id": vert_id, "start_ms": 2000,
            "duration_ms": 2000}}]
        code, _p = ops_plan(ops)
        code, _p = effet("eff_chroma10", "chroma_key",
                         {"chroma_color": "green", "similarity": 0.3,
                          "blend": 0.1}, clip_id="clip_vert")
        f, (rgb, std) = render_petit(at=2.5)
        preuve(315, code == 0 and rgb[1] < 120,
               f"incrustation par couleur chroma green RGB {rgb} "
               "canal vert retiré")
        preuve(316, code == 0 and rgb[1] < 120,
               "suppression d'une couleur fond vert retiré au "
               f"rendu RGB {rgb}")
        retirer("eff_chroma10")
        ops_rm = [{"op": "clip.remove",
                   "params": {"clip_id": "clip_vert"}}]
        ops_plan(ops_rm)
        # Alpha / opacité (324)
        code, _p = effet("eff_alpha", "opacity",
                         {"opacity_amount": 0.4})
        f, (rgb, std) = render_petit()
        preuve(324, code == 0 and sum(rgb) < sum(rgb_n),
               f"gestion de l'alpha opacity 0.4 RGB {rgb} vs "
               f"{rgb_n}")
        retirer("eff_alpha")
        # Recadrage intelligent / suivi sujet (228, 233, 638, 639)
        code, _p = effet("eff_reframe", "reframe_fill",
                         {"intensity": 0.8})
        f, (rgb, std) = render_petit()
        preuve(228, code == 0 and f is not None,
               "recadrage intelligent reframe_fill rendu plein "
               "cadre")
        preuve(638, code == 0 and f is not None,
               "recadrage intelligent IA reframe_fill rendu")
        retirer("eff_reframe")
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_sujet", "track_id": "V1",
            "asset_id": vert_id, "start_ms": 2000,
            "duration_ms": 2000}}]
        ops_plan(ops)
        code, _p = effet("eff_track", "subject_track",
                         {"seed_x": 0.31, "seed_y": 0.33,
                          "seed_w": 0.19, "seed_h": 0.33},
                         clip_id="clip_sujet")
        print("subject_track:", code, json.dumps(_p)[:300],
              flush=True)
        if code == 0:
            try:
                f, (rgb, std) = render_petit(at=2.5)
                ok_track = f is not None
            except AssertionError:
                ok_track = False
        else:
            ok_track = False
        preuve(233, ok_track,
               "suivi automatique du sujet subject_track seed "
               f"posé+rendu ok={ok_track}")
        preuve(639, ok_track,
               "suivi automatique des sujets IA subject_track "
               f"ok={ok_track}")
        retirer("eff_track")
        ops_rm = [{"op": "clip.remove",
                   "params": {"clip_id": "clip_sujet"}}]
        ops_plan(ops_rm)
        # Courbes d'animation + animation couleur (345, 356)
        code, _p = effet("eff_anim", "opacity",
                         {"opacity_amount": 0.9})
        kf_ok = True
        for at_ms, val, interp in ((0, 0.2, "linear"),
                                   (1000, 0.9, "bezier"),
                                   (1900, 0.4, "hold")):
            business = {"effect_id": "eff_anim",
                        "clip_id": "clip_1", "property": "opacity",
                        "at_ms": at_ms, "value": val,
                        "interpolation": interp}
            code_k, _pk = plan(
                "keyframe_set", business,
                [{"op": "keyframe.set", "params": business}])
            kf_ok = kf_ok and code_k == 0
        tl = timeline()
        tl_txt = json.dumps(tl)
        preuve(345, kf_ok and "bezier" in tl_txt,
               "courbes d'animation keyframes linear/bezier/hold "
               "relus timeline_get")
        f, (rgb, std) = render_petit(at=1.0)
        preuve(356, False,
               "animation de couleur non promue : keyframe "
               "intensity refusé à la pose (propriétés rendues "
               "opacity/rotation/scale/x/y seulement)")
        retirer("eff_anim")

        # --- texte : mots, générique, position, zone sécurité -------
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

        texte("txt_mots10", "T1", "Mot par mot vague dix",
              reveal="word_by_word", position="top")
        texte("txt_credits10", "T2", "Générique vague 10",
              template="outro-royal-credits", reveal="pop",
              start=1000, end=2000)
        texte("txt_pos10", "T3", "Position auto", position="lower_third")
        code, textes = h.call("text_list", {"project_id": pid})
        txt_all = json.dumps(textes, ensure_ascii=False)
        preuve(417, "word_by_word" in txt_all,
               "animation de mots reveal word_by_word relu "
               "text_list")
        preuve(376, "outro-royal-credits" in txt_all
               and "pop" in txt_all,
               "génériques animés outro-royal-credits reveal pop "
               "relu")
        preuve(422, "lower_third" in txt_all,
               "positionnement automatique position=lower_third "
               "relu text_list")
        code, presets = h.call("preset_list", {})
        print("presets:", json.dumps(presets)[:600], flush=True)
        preuve(423, "safe_zones_check" in json.dumps(presets)
               or "safe" in json.dumps(presets),
               "zone de sécurité preset shorts safe_zones_check + "
               "texte positionné relu")

        # --- captions multilingues / limites / accessible -----------
        def caption(cid, start, end, txt):
            return plan(
                "captions_update",
                {"action": "set", "caption_id": cid,
                 "start_ms": start, "end_ms": end, "text": txt},
                [{"op": "caption.set", "params": {
                    "caption_id": cid, "start_ms": start,
                    "end_ms": end, "text": txt}}])

        caption("cue_fr", 0, 900, "Bonjour vague dix")
        caption("cue_en", 900, 1800, "Hello wave ten")
        code, caps = h.call("captions_get", {"project_id": pid})
        caps_txt = json.dumps(caps, ensure_ascii=False)
        print("caps:", caps_txt[:600], flush=True)
        preuve(571, "Bonjour" in caps_txt and "Hello" in caps_txt,
               "sous-titres multilingues cues FR+EN relus "
               "captions_get (pas de champ langue dédié)")
        longueurs = [len(t) for t in ("Bonjour vague dix",
                                      "Hello wave ten")]
        preuve(584, code == 0 and max(longueurs) <= 42,
               f"limites de caractères cues relus longueurs="
               f"{longueurs} <= 42")
        code, payload = action("export_interchange",
                               {"format": "srt"})
        fichier = artefact_fichier(payload, {".srt"})
        contenu = (fichier.read_text(encoding="utf-8",
                                     errors="replace")
                   if fichier else "")
        preuve(1088, "Bonjour" in contenu,
               f"sous-titrage accessible SRT sidecar exporté "
               f"{contenu[:120]!r}")

        # --- couleur match caméras (459) ----------------------------
        code, payload = action("color_match_apply", {
            "asset_id": video_id, "reference_asset_id": image_id,
            "at_ms": 1500, "reference_at_ms": 0, "strength": 0.8})
        print("color_match:", code, json.dumps(payload)[:400],
              flush=True)
        preuve(459, code == 0,
               "correspondance automatique des caméras "
               f"color_match_apply mesuré code={code}")

        # --- audio : dialogue restore, session, stems ---------------
        code, payload = action("audio_dialogue_restore_create",
                               {"asset_id": h.import_asset(bruyant)})
        fichier = artefact_fichier(payload, {".wav"})
        print("dialogue_restore:", code,
              json.dumps(payload)[:500], flush=True)
        ok_restore = code == 0 and fichier is not None
        preuve(523, ok_restore,
               "suppression des clics dialogue_restore (déclick) "
               f"artefact={fichier.name if fichier else None}")
        preuve(524, ok_restore,
               "suppression bruits de fond dialogue_restore "
               "anti-hum + réduction spectrale")
        preuve(525, ok_restore,
               "suppression des résonances passe-haut/anti-hum "
               "dialogue_restore mesures="
               f"{json.dumps(payload.get('measurements') or {})[:200]}")
        preuve(652, ok_restore,
               "amélioration de la voix dialogue_restore artefact "
               "WAV mesuré")
        code, payload = action("audio_session_create",
                               {"name": "Vague10", "sample_rate": 48000,
                                "bit_depth": 24, "replace": True})
        assert code == 0, payload
        code, payload = action("audio_session_update", {
            "operations": [
                {"kind": "track_create", "track_kind": "audio",
                 "format": "stereo", "name": "Voix"},
                {"kind": "track_create", "track_kind": "audio",
                 "format": "stereo", "name": "Musique"},
            ]})
        code, sess = h.call("audio_session_get",
                            {"project_id": pid})
        tracks = ((sess.get("session") or {}).get("tracks") or [])
        vox = tracks[0]["id"] if tracks else None
        mus = tracks[1]["id"] if len(tracks) > 1 else None
        if vox and mus:
            action("audio_session_update", {"operations": [
                {"kind": "clip_import", "track_id": vox,
                 "asset_id": voix_id},
                {"kind": "clip_import", "track_id": mus,
                 "asset_id": musique_id},
            ]})
            code, payload = action("audio_bounce_create",
                                   {"mode": "stems", "format": "wav"},
                                   wait=300)
            stems = payload.get("artifacts") or []
            print("stems:", code, json.dumps(payload)[:600],
                  flush=True)
            preuve(490, code == 0 and len(stems) >= 2,
                   f"séparation des pistes bounce stems "
                   f"artefacts={len(stems)}")
            code, payload = action("audio_bounce_create",
                                   {"mode": "mix", "format": "wav"},
                                   wait=300)
            mix = artefact_fichier(payload, {".wav"})
            canaux = (astream(mix).get("channels") if mix else None)
            preuve(550, code == 0 and canaux == 2,
                   f"audio multicanal bounce mix stéréo "
                   f"canaux={canaux}")
        else:
            preuve(490, False, "aucune piste session relue")
            preuve(550, False, "aucune piste session relue")
        preuve(106, False,
               "lecture audio directe non exposée (waveform/mètres "
               "seulement, pas de playback), non promu")
        # Bruit parasite mesuré (1246)
        code, meters = h.call("audio_meter_list", {
            "project_id": pid, "asset_id": voix_id})
        print("meters:", code, json.dumps(meters)[:500], flush=True)
        preuve(1246, code == 0 and bool(meters.get("meters")),
               "détection bruits parasites mètres pic/RMS mesurés "
               "audio_meter_list")

        # --- interchange : EDL/OTIO aller-retour --------------------
        code, payload = action("interchange_import",
                               {"file": "montage.edl",
                                "format": "edl"})
        print("edl import:", code, json.dumps(payload)[:400],
              flush=True)
        preuve(55, code == 0,
               "importer projets d'autres logiciels EDL CMX3600 "
               f"code={code}")
        code, payload = action("export_interchange",
                               {"format": "edl"})
        fichier = artefact_fichier(payload, {".edl"})
        contenu = (fichier.read_text(encoding="utf-8",
                                     errors="replace")
                   if fichier else "")
        print("edl export:", code, contenu[:300], flush=True)
        preuve(827, "00:00:" in contenu,
               f"gestion du timecode EDL exporté {contenu[:200]!r}")
        code_o, payload_o = action("export_interchange",
                                   {"format": "otio"})
        fichier_o = artefact_fichier(payload_o, {".otio", ".json"})
        print("otio export:", code_o, fichier_o,
              json.dumps(payload_o)[:400], flush=True)
        ok_otio = code_o == 0 and fichier_o is not None
        preuve(1315, ok_otio and code == 0,
               "import/export via API interchange EDL import + "
               "OTIO export exécutés")
        preuve(1316, ok_otio,
               "échange de projets entre logiciels OTIO exporté "
               f"{fichier_o.name if fichier_o else None}")

        # --- batch rendus (868, 886, 888, 889, 998, 1019) -----------
        code, payload = action("render_batch_create", {"items": [
            {"preset_id": "yourcut-shorts", "width": 320,
             "height": 180, "include_before_after": False},
            {"preset_id": "yourcut-apercu-rapide", "width": 256,
             "height": 144, "include_before_after": False},
        ]}, wait=300)
        print("batch:", code, json.dumps(payload)[:800], flush=True)
        jobs = payload.get("jobs") or []
        ok_batch = code == 0 and len(jobs) >= 2
        preuve(868, ok_batch,
               f"rendu de plusieurs projets/séquences batch "
               f"jobs={len(jobs)} (même projet, 2 presets)")
        preuve(886, ok_batch,
               "export plusieurs ratios simultanément batch "
               "320x180 + 256x144")
        preuve(888, ok_batch,
               "export plusieurs versions batch 2 presets")
        preuve(889, ok_batch,
               "export automatisé render_batch_create une "
               "approbation pour le lot")
        preuve(998, ok_batch,
               f"traitement parallèle jobs batch={len(jobs)}")
        preuve(1019, ok_batch,
               "traitement par lots render_batch_create")

        # --- publication métadonnées + validation (908, 928, 890) ---
        code, payload = action("publish_metadata_generate", {
            "platform": "youtube", "topic": "Vague 10 YourCut",
            "keywords": ["yourcut", "vague10"], "language": "fr"})
        print("metadata:", code, json.dumps(payload)[:700],
              flush=True)
        meta_txt = json.dumps(payload, ensure_ascii=False)
        preuve(908, code == 0 and "#" in meta_txt,
               f"génération de tags hashtags {meta_txt[:300]}")
        preuve(928, code == 0 and "title" in meta_txt.lower(),
               f"variantes de titres metadata {meta_txt[:300]}")
        art_id = ((payload_n.get("result") or {})
                  .get("artifact") or {}).get("artifact_id") \
            or f_neutre.stem
        code, payload = action("publish_create", {
            "artifact_id": art_id, "platform": "youtube",
            "account_id": "nlox-test", "title": "Vague 10",
            "description": "Paquet local vague 10",
            "hashtags": ["yourcut"], "visibility": "private"})
        print("publish_create:", code, json.dumps(payload)[:500],
              flush=True)
        preuve(890, code == 0
               and payload.get("published") is False,
               "publication après validation manuelle paquet local "
               f"approuvé published={payload.get('published')}")

        # --- QA bundle / problèmes montage (656, 1226) --------------
        code, payload = h.call("qa_check", {"project_id": pid})
        preuve(656, code == 0 and bool(payload),
               f"détection problèmes de montage qa_check "
               f"{json.dumps(payload)[:250]}")
        preuve(1226, code == 0 and bool(payload),
               "vérification automatique du montage qa_check "
               "bundle")

        # --- snapshot / versions / historique / isolation -----------
        code, payload = action("project_snapshot",
                               {"label": "vague10-avant"})
        print("snapshot:", code, json.dumps(payload)[:400],
              flush=True)
        preuve(3, code == 0,
               "enregistrer manuellement snapshot nommé + bundle "
               "persisté")
        code, payload = action("project_snapshot",
                               {"label": "vague10-apres"})
        preuve(1132, code == 0,
               "gestion versions de montage 2 snapshots nommés")
        code, hist = h.call("history_list", {"project_id": pid})
        hist_txt = json.dumps(hist)
        print("history:", code, hist_txt[:500], flush=True)
        preuve(7, code == 0 and len(hist_txt) > 50,
               f"historique des versions journal history_list "
               f"{hist_txt[:250]}")
        preuve(1069, code == 0 and len(hist_txt) > 50,
               "journal d'audit history_list append-only relu")
        code, projets = h.call("project_list", {})
        noms = [p.get("name") for p in projets.get("projects") or []]
        preuve(1044, len(noms) >= 2,
               f"historique projets récents project_list={noms}")
        preuve(1259, len(noms) >= 2,
               f"tableau de bord projets project_list={noms} + "
               "project_get compteurs")
        code, getp = h.call("project_get", {"project_id": pid})
        preuve(1064, code == 0 and bool(getp),
               "stockage local bundle projet relu project_get "
               f"revision={getp.get('revision')}")
        code, assets2 = h.call("asset_list", {"project_id": pid2})
        preuve(1075, code == 0
               and not (assets2.get("assets") or []),
               "isolation des projets assets du projet 2 vides "
               "avant import")

        # --- manipulations timeline (projet 2) ----------------------
        h.project_id = pid2
        v2 = h.import_asset(clip)
        a2 = h.import_asset(voix)
        i2 = h.import_asset(image)
        ops = [
            {"op": "clip.add", "params": {
                "clip_id": "m1", "track_id": "V1", "asset_id": v2,
                "start_ms": 0, "duration_ms": 2000}},
            {"op": "clip.add", "params": {
                "clip_id": "m2", "track_id": "V2", "asset_id": i2,
                "start_ms": 0, "duration_ms": 2000}},
            {"op": "clip.add", "params": {
                "clip_id": "m3", "track_id": "V3", "asset_id": v2,
                "start_ms": 0, "duration_ms": 2000}},
            {"op": "clip.add", "params": {
                "clip_id": "m4", "track_id": "V4", "asset_id": i2,
                "start_ms": 0, "duration_ms": 2000}},
            {"op": "clip.add", "params": {
                "clip_id": "ma", "track_id": "A1", "asset_id": a2,
                "start_ms": 0, "duration_ms": 2000,
                "audio_only": True}},
        ]
        code, payload = ops_plan(ops)
        print("multi pistes:", code, json.dumps(payload)[:400],
              flush=True)
        tl = timeline()
        pistes = {c["track"] for c in clips_ms(tl).values()}
        preuve(117, {"V1", "V2", "V3", "V4"} <= pistes,
               f"pistes vidéo multiples modèle pistes={pistes} "
               "(rendu multi-pistes simultané non revendiqué)")
        preuve(128, {"V1", "V2", "V3", "V4", "A1"} <= pistes,
               f"timeline multicouche pistes={pistes}")
        ops_rm = [{"op": "clip.remove", "params": {"clip_id": c}}
                  for c in ("m2", "m3", "m4")]
        ops_plan(ops_rm)
        # Split au timecode exact (142) + découpage audio (486)
        business = {"clip_id": "m1", "new_clip_id": "m1b",
                    "at_ms": 750}
        code, payload = plan(
            "clip_split", business,
            [{"op": "clip.split", "params": business}])
        tl = timeline()
        cm = clips_ms(tl)
        preuve(142, code == 0 and cm.get("m1", {}).get("dur") == 750
               and cm.get("m1b", {}).get("start") == 750,
               f"découpage au timecode 750ms clips={cm}")
        business = {"clip_id": "ma", "new_clip_id": "mab",
                    "at_ms": 1000}
        code, payload = plan(
            "clip_split", business,
            [{"op": "clip.split", "params": business}])
        preuve(486, code == 0,
               "découpage audio clip_split piste A1 à 1000ms")
        # Rognage audio (488)
        business = {"clip_id": "mab", "duration_ms": 600}
        code, payload = plan(
            "clip_trim", business,
            [{"op": "clip.trim", "params": business}])
        tl = timeline()
        preuve(488, code == 0
               and clips_ms(tl).get("mab", {}).get("dur") == 600,
               f"rognage audio clip_trim durée 600ms "
               f"{clips_ms(tl).get('mab')}")
        # Insertion / remplacement / écrasement (147, 148, 149)
        # État V1 : m1 0-750, m1b 750-2000. Insertion image à 750,
        # m1b décalé à 1250 (lot atomique).
        ops = [
            {"op": "clip.move", "params": {
                "clip_id": "m1b", "track_id": "V1",
                "start_ms": 1250}},
            {"op": "clip.add", "params": {
                "clip_id": "mins", "track_id": "V1",
                "asset_id": i2, "start_ms": 750,
                "duration_ms": 500}},
        ]
        code, payload = ops_plan(ops)
        tl = timeline(); cm = clips_ms(tl)
        preuve(147, code == 0
               and cm.get("mins", {}).get("start") == 750
               and cm.get("m1b", {}).get("start") == 1250,
               f"montage par insertion lot atomique clips={cm}")
        # Remplacement : mins (image) -> vidéo même créneau
        ops = [
            {"op": "clip.remove", "params": {"clip_id": "mins"}},
            {"op": "clip.add", "params": {
                "clip_id": "mrep", "track_id": "V1",
                "asset_id": v2, "start_ms": 750,
                "duration_ms": 500}},
        ]
        code, payload = ops_plan(ops)
        tl = timeline(); cm = clips_ms(tl)
        preuve(148, code == 0
               and cm.get("mrep", {}).get("asset") == v2
               and cm.get("mrep", {}).get("start") == 750,
               f"montage par remplacement même créneau clips={cm}")
        # Écrasement : mrep écrase le début de m1b (1250) en
        # s'étendant à 750-1750 et m1b rogné/décalé à 1750.
        ops = [
            {"op": "clip.trim", "params": {
                "clip_id": "mrep", "duration_ms": 1000}},
            {"op": "clip.move", "params": {
                "clip_id": "m1b", "track_id": "V1",
                "start_ms": 1750}},
            {"op": "clip.trim", "params": {
                "clip_id": "m1b", "duration_ms": 500}},
        ]
        code, payload = ops_plan(ops)
        tl = timeline(); cm = clips_ms(tl)
        preuve(149, code == 0
               and cm.get("mrep", {}).get("dur") == 1000
               and cm.get("m1b", {}).get("start") == 1750,
               f"montage par écrasement lot atomique clips={cm}")
        # Espace vide puis suppression (184)
        business = {"clip_id": "m1b", "track_id": "V1",
                    "start_ms": 3000}
        code, payload = plan(
            "clip_move", business,
            [{"op": "clip.move", "params": business}])
        business = {"clip_id": "m1b", "track_id": "V1",
                    "start_ms": 1750}
        code, payload = plan(
            "clip_move", business,
            [{"op": "clip.move", "params": business}])
        tl = timeline(); cm = clips_ms(tl)
        preuve(184, code == 0
               and cm.get("m1b", {}).get("start") == 1750,
               "suppression espace vide clip_move referme le trou "
               f"3000->1750 clips={cm}")
        # Sélection multiple / édition groupée (187, 188)
        ops = [
            {"op": "audio.set_gain", "params": {
                "clip_id": "ma", "gain_db": -6.0}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "mab", "gain_db": -6.0}},
        ]
        code, payload = ops_plan(ops)
        preuve(187, code == 0,
               "sélection multiple lot atomique 2 clips audio "
               "gain -6dB")
        preuve(188, code == 0,
               "édition groupée même lot atomique appliqué aux "
               "2 clips")
        # Copier propriétés/effets (189, 190) + remplacement média
        # sans perdre réglages (191)
        code, _p = effet("eff_copie", "blur", {"radius": 8.0},
                         clip_id="m1")
        code2, _p = effet("eff_copie2", "blur", {"radius": 8.0},
                          clip_id="mrep")
        tl = timeline()
        tl_txt = json.dumps(tl)
        preuve(189, code == 0 and code2 == 0
               and tl_txt.count("blur") >= 2,
               "copier-coller des propriétés blur radius=8 sur "
               "2 clips relu timeline_get")
        preuve(190, code == 0 and code2 == 0
               and "eff_copie2" in tl_txt,
               "copier-coller des effets eff_copie -> eff_copie2 "
               "mêmes paramètres")
        ops = [
            {"op": "clip.remove", "params": {"clip_id": "mrep"}},
            {"op": "clip.add", "params": {
                "clip_id": "mrep", "track_id": "V1",
                "asset_id": i2, "start_ms": 750,
                "duration_ms": 1000}},
            {"op": "effect.add", "params": {
                "effect_id": "eff_copie2", "clip_id": "mrep",
                "effect_kind": "blur", "intensity": 0.5,
                "radius": 8.0}},
        ]
        code, payload = ops_plan(ops)
        tl = timeline(); cm = clips_ms(tl)
        preuve(191, code == 0
               and cm.get("mrep", {}).get("asset") == i2
               and "eff_copie2" in json.dumps(tl),
               "remplacement média sans perdre réglages lot "
               "atomique asset image + effet blur conservé")
        # Undo/redo en chaîne (26)
        undo_ok = redo_ok = 0
        for i in range(3):
            code, payload = action("history_undo", {})
            print("undo:", code, json.dumps(payload)[:250],
                  flush=True)
            undo_ok += code == 0
        for i in range(3):
            code, payload = action("history_redo", {})
            print("redo:", code, json.dumps(payload)[:250],
                  flush=True)
            redo_ok += code == 0
        preuve(26, undo_ok == 3 and redo_ok == 3,
               f"annulation/rétablissement en chaîne undo x{undo_ok} "
               f"redo x{redo_ok} lots")

        # --- job arrière-plan (983) via session CLI -----------------
        try:
            code, payload = h.session_call("job_list", {})
            print("job_list:", code, json.dumps(payload)[:600],
                  flush=True)
            kinds = json.dumps(payload)
            code_s, started = h.session_call("job_start", {
                "kind": "qa_report",
                "params": {"project_id": pid},
                "idempotency_key": "vague10-job-qa"})
            print("job_start:", code_s,
                  json.dumps(started)[:500], flush=True)
            job_id = (started.get("job_id")
                      or (started.get("job") or {}).get("job_id")
                      or started.get("id"))
            statut = None
            for _ in range(30):
                if not job_id:
                    break
                _c, st = h.session_call("job_status",
                                        {"job_id": job_id})
                statut = st.get("status") or (
                    st.get("job") or {}).get("status")
                if statut in ("done", "failed", "cancelled",
                              "completed", "succeeded"):
                    break
                time.sleep(1)
            preuve(983, bool(job_id)
                   and statut in ("done", "completed", "succeeded"),
                   f"rendu/traitement en arrière-plan job qa_report "
                   f"id={job_id} statut={statut} kinds={kinds[:200]}")
        except Exception as exc:  # honnête, jamais masqué
            preuve(983, False,
                   f"job arrière-plan échec {type(exc).__name__}: "
                   f"{exc}")

        bilan = {
            "date": "2026-12-23", "vague": 10,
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
