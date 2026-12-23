#!/usr/bin/env python3
"""Vague 25 — promotions matrice sur preuve exécutée, par ligne.

Branchements vague 25 : pellicule dans color_update (688
film_look enum fermé off/warm_stock/cool_stock/noir_stock
simulation déclarée, 691 film_grain_strength 0..1 +
film_grain_mode mono/color, 695 film_flicker_strength 0..1,
694 light_leak_strength 0..1 + light_leak_side left/right/top)
et 522 suppression du souffle debreath_strength 0..1 (gate
borné) dans audio_dialogue_restore_create. Promotions sur
outil existant : 458 harmonisation de plans (deux plans sources
différents harmonisés vers la même référence via
color_match_apply, distances mesurées), 774 ProRes (rendu
preset yourcut-master-prores, codec sondé). Candidates tentées
non prouvées dites telles quelles : 692 halation, 693 bloom
(split-blend absent de la chaîne couleur), 519 correction de
tonalité note à note (pitch_shift déjà compté ligne 518).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure la
sortie. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague25/harnais-promotions-matrice.py \
            --out docs/catalogue/vague25/preuves-promotions.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import shutil
import struct
import subprocess
import tempfile
import time
import wave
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
            "date": "2026-12-23", "vague": 25, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague25-"))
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
                    "idempotency_key": f"vague25-{nom}"}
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

        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague25 {tool}"})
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
                    f"vague25-{tool}-{compteur_plan[0]}"}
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

        def frame_rgb(path, at=0.5):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(path),
                 "-ss", str(at), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            return out.stdout

        def zones_rgb(path, at=0.5):
            data = frame_rgb(path, at)
            zones = []
            for x0, x1 in ((10, 40), (280, 310)):
                sr = sg = sb = n = 0
                for y in range(20, 160, 5):
                    for x in range(x0, x1):
                        i = (y * 320 + x) * 3
                        sr += data[i]; sg += data[i + 1]
                        sb += data[i + 2]; n += 1
                zones.append((round(sr / n, 1), round(sg / n, 1),
                              round(sb / n, 1)))
            return zones

        def frame_std(path, at=0.5):
            data = frame_rgb(path, at)
            vals = bytes(data[(y * 320 + x) * 3]
                         for y in range(20, 160)
                         for x in range(10, 150))
            mean = sum(vals) / len(vals)
            var = sum((v - mean) ** 2 for v in vals) / len(vals)
            return round(mean, 1), round(math.sqrt(var), 2)

        def render_fichier():
            f_out, payload_r = render({
                "preset_id": "yourcut-shorts", "width": 320,
                "height": 180, "include_before_after": False})
            assert f_out is not None, payload_r
            return f_out

        # Clip couleur : gauche rouge, droite bleu (look/fuite).
        ppm = root / "rouge-bleu.ppm"
        body = bytearray()
        for y in range(180):
            for x in range(320):
                body += bytes((200, 90, 60) if x < 160
                              else (60, 90, 200))
        ppm.write_bytes(b"P6\n320 180\n255\n" + bytes(body))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague25 principal", 320, 180)
        h.project_id = pid
        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre = zones_rgb(render_fichier())
        print("zones neutre rouge/bleu:", neutre, flush=True)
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
            print("color_update", extra, code,
                  json.dumps(payload)[:300], flush=True)
            if code == 0:
                existe[0] = True
            return code, payload

        # 688 simulation pellicule : warm/cool/noir mesurés.
        code, _p = color_update({"film_look": "warm_stock"})
        warm = zones_rgb(render_fichier())
        code2, _p = color_update({"film_look": "cool_stock"})
        cool = zones_rgb(render_fichier())
        code3, _p = color_update({"film_look": "noir_stock"})
        noir = zones_rgb(render_fichier())
        preuve(688, code == 0 and code2 == 0 and code3 == 0
               and (warm[0][0] - warm[0][2])
               > (neutre[0][0] - neutre[0][2]) + 8
               and cool[0][2] > neutre[0][2] + 8
               and cool[0][0] < neutre[0][0]
               and abs(noir[0][0] - noir[0][2]) < 12,
               f"simulation pellicule film_look=warm_stock rouge "
               f"rendu {warm[0]} vs neutre {neutre[0]}, cool_stock "
               f"bleu {cool[1]} vs neutre {neutre[1]}, noir_stock "
               f"{noir[0]} désaturé (simulation déclarée courbes+eq, "
               f"pas une émulation de stock certifiée)",
               "yourcut.color_update")

        # 694 fuite de lumière depuis la gauche.
        code, _p = color_update({"light_leak_strength": 1.0,
                                 "light_leak_side": "left"})
        leak = zones_rgb(render_fichier())
        preuve(694, code == 0
               and leak[0][0] > neutre[0][0] + 25
               and (leak[0][0] - neutre[0][0])
               > (leak[1][0] - neutre[1][0]) + 20,
               f"fuite de lumière light_leak_strength=1 side=left "
               f"zone gauche rendu {leak[0]} vs neutre {neutre[0]}, "
               f"droite {leak[1]} vs neutre {neutre[1]} (gradient "
               f"chaud geq borné construit par le moteur)",
               "yourcut.color_update")

        # 691 grain personnalisable mono puis color (écart-type).
        _m, std_neutre = frame_std(render_fichier())
        code, _p = color_update({"film_grain_strength": 1.0,
                                 "film_grain_mode": "mono"})
        _m, std_mono = frame_std(render_fichier())
        code2, _p = color_update({"film_grain_strength": 0.5,
                                  "film_grain_mode": "color"})
        _m, std_color = frame_std(render_fichier())
        preuve(691, code == 0 and code2 == 0
               and std_mono > std_neutre + 3
               and std_color > std_neutre + 1,
               f"grain de pellicule personnalisable "
               f"film_grain_strength=1 mono écart-type luma rendu "
               f"{std_mono} vs sans grain {std_neutre}, 0.5 color "
               f"{std_color} (filtre noise temporel, force et mode "
               f"bornés)",
               "yourcut.color_update")

        # 695 scintillement : luminosité moyenne oscille à 8 Hz.
        code, _p = color_update({"film_flicker_strength": 1.0})
        f_flick = render_fichier()
        mean_max, _s = frame_std(f_flick, at=0.04)
        mean_min, _s = frame_std(f_flick, at=0.11)
        preuve(695, code == 0 and abs(mean_max - mean_min) > 4,
               f"scintillement de pellicule "
               f"film_flicker_strength=1 luminosité moyenne rendu "
               f"{mean_max} (t=40ms) vs {mean_min} "
               f"(t=110ms), sinusoïde 8 Hz d'amplitude bornée "
               f"construite par le moteur",
               "yourcut.color_update")

        # 774 ProRes : rendu preset master, codec sondé.
        f_mov, payload_mov = render({
            "preset_id": "yourcut-master-prores", "width": 320,
            "height": 180, "include_before_after": False})
        if f_mov:
            v = next((s for s in probe(f_mov)["streams"]
                      if s["codec_type"] == "video"), {})
            preuve(774, f_mov.suffix == ".mov"
                   and v.get("codec_name", "").startswith("prores"),
                   f"ProRes rendu preset yourcut-master-prores "
                   f"fichier={f_mov.name} codec sondé "
                   f"{v.get('codec_name')} profil "
                   f"{v.get('profile')} (prores_ks 422 HQ, pas "
                   f"ProRes RAW)",
                   "yourcut.render_create")
        else:
            preuve(774, False,
                   f"rendu ProRes échoué "
                   f"{json.dumps(payload_mov)[:200]}",
                   "yourcut.render_create")

        # 458 harmonisation de plans : deux plans sources
        # différents harmonisés vers la même référence.
        def image_unie(nom, rgb):
            ppm_p = root / (nom + ".ppm")
            ppm_p.write_bytes(b"P6\n320 180\n255\n"
                              + bytes(rgb) * (320 * 180))
            png_p = root / (nom + ".png")
            ff("-i", str(ppm_p), str(png_p))
            return png_p
        ref_id = h.import_asset(image_unie("ref", (150, 140, 130)))
        src_ids = [h.import_asset(image_unie("plan-a",
                                             (60, 70, 160))),
                   h.import_asset(image_unie("plan-b",
                                             (220, 180, 60)))]
        dists = []
        codes = []
        for sid in src_ids:
            code, payload = action("color_match_apply", {
                "asset_id": sid, "reference_asset_id": ref_id,
                "at_ms": 0, "reference_at_ms": 0, "strength": 1.0})
            codes.append(code)
            meas = payload.get("measurements") or {}
            before = meas.get("before", {}).get("mean_rgb") or [0, 0, 0]
            reference = meas.get("reference", {}).get(
                "mean_rgb") or [0, 0, 0]
            after = meas.get("after", {}).get("mean_rgb") or [0, 0, 0]
            d_before = sum(abs(a - b) for a, b in
                           zip(before, reference))
            d_after = sum(abs(a - b) for a, b in
                          zip(after, reference))
            dists.append((round(d_before, 1), round(d_after, 1)))
        preuve(458, codes == [0, 0]
               and all(a < b for b, a in dists),
               f"harmonisation de plans : deux plans sources "
               f"différents harmonisés vers la même référence via "
               f"color_match_apply, distances moyennes RGB à la "
               f"référence avant/après {dists} (statistique globale "
               f"par plan, pas un étalonnage perceptuel)",
               "yourcut.color_match_apply")

        # 522 suppression du souffle : voix forte / souffle bas /
        # voix forte, debreath=1 vs 0 (autres stages neutralisés).
        wav_path = root / "voix-souffle.wav"
        sr = 48000
        frames = []
        for i in range(sr * 3):
            t = i / sr
            if t < 1.0 or t >= 2.0:
                v = 0.5 * math.sin(2 * math.pi * 220 * t)
            else:
                v = 0.03 * math.sin(2 * math.pi * 3000 * t) \
                    + 0.02 * math.sin(2 * math.pi * 1700 * t)
            frames.append(struct.pack("<h", int(32767 * v)))
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(b"".join(frames))
        voix_id = h.import_asset(wav_path)

        def rms_db(path, start, dur):
            out = subprocess.run(
                ["ffmpeg", "-v", "info", "-ss", str(start), "-t",
                 str(dur), "-i", str(path), "-af",
                 "astats=metadata=1:reset=0,ametadata=print:key="
                 "lavfi.astats.Overall.RMS_level", "-f", "null", "-"],
                capture_output=True, text=True, timeout=60)
            import re as _re
            vals = _re.findall(r"RMS_level=(-?[\d.]+|-inf)",
                               out.stderr)
            return float(vals[-1]) if vals else None

        def artefact_wav(payload):
            art = ((payload.get("result") or {}).get("artifact")
                   or payload.get("artifact") or {})
            rid = art.get("artifact_id") or art.get("render_id")
            if rid:
                for cand in sorted(
                        root.glob(f"*.yourcut/exports/{rid}.*")):
                    if cand.suffix == ".wav":
                        return cand
            return None

        resultats_debreath = {}
        for force in (0.0, 1.0):
            code, payload = action(
                "audio_dialogue_restore_create", {
                    "asset_id": voix_id, "highpass_hz": 20,
                    "hum_hz": 0, "declick": False,
                    "noise_reduction_db": 0, "leveler": False,
                    "debreath_strength": force})
            f_wav = artefact_wav(payload)
            assert code == 0 and f_wav is not None, payload
            resultats_debreath[force] = (
                rms_db(f_wav, 1.2, 0.6), rms_db(f_wav, 0.2, 0.6))
        souffle0, voix0 = resultats_debreath[0.0]
        souffle1, voix1 = resultats_debreath[1.0]
        preuve(522, souffle1 < souffle0 - 6
               and abs(voix1 - voix0) < 3,
               f"suppression du souffle debreath_strength=1 RMS "
               f"souffle rendu {souffle1} dB vs sans debreath "
               f"{souffle0} dB, voix {voix1} dB vs {voix0} dB "
               f"préservée (gate borné entre phrases, pas une "
               f"détection de souffle par modèle)",
               "yourcut.audio_dialogue_restore_create")

        # Négatifs fermés avant approbation.
        for nom, tool, extra in (
                ("look libre", "color_update",
                 {"film_look": "kodak_2383"}),
                ("grain >1", "color_update",
                 {"film_grain_strength": 1.5}),
                ("grain mode libre", "color_update",
                 {"film_grain_mode": "argentique"}),
                ("scintillement >1", "color_update",
                 {"film_flicker_strength": 2}),
                ("fuite côté libre", "color_update",
                 {"light_leak_side": "diagonale"}),
                ("expression libre", "color_update",
                 {"film_expression": "noise(X,Y)"}),
                ("debreath >1", "audio_dialogue_restore_create",
                 {"asset_id": voix_id, "debreath_strength": 1.5})):
            args = {"project_id": pid,
                    "expected_revision": h.rev(),
                    "idempotency_key": f"vague25-neg-{nom}"}
            if tool == "color_update":
                args.update({"effect_id": "color-clip_1",
                             "clip_id": "clip_1", "intensity": 0.5})
            args.update(extra)
            code, payload = h.call(tool, args)
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non prouvées, dites telles quelles.
        preuve(692, False,
               "halation non promue : aucun split-blend (flou des "
               "hautes lumières recomposé) dans la chaîne couleur "
               "linéaire, pas de fausse halation",
               "yourcut.color_update")
        preuve(693, False,
               "bloom cinématographique non promu : même limite "
               "split-blend que l'halation, non branché",
               "yourcut.color_update")
        preuve(519, False,
               "correction de tonalité non promue : pas de "
               "correction note à note (détection + recalage sur "
               "gamme) branchée, pitch_shift déjà compté ligne 518",
               "yourcut.audio_dialogue_restore_create")

        bilan = {
            "date": "2026-12-23", "vague": 25,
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
