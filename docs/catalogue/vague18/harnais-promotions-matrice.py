#!/usr/bin/env python3
"""Vague 18 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 18 (441 roues chromatiques
wheel_* -1..1 par canal, 443 correction secondaire sélective
selective_range enum fermé + CMYK -1..1 via color_update ;
1159 détection des erreurs de synchronisation A/V via
qa_sync av_sync : offset médian + dérive mesurés sur rendu
synthétique à offset/dérive connus, fichier aligné = pass).
Candidates tentées non branchées étiquetées : 51 Illustrator,
843 AAF, 444 sélection par couleur (pas de masque HSL exposé,
la correction secondaire 443 ne vaut pas sélection).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure la
sortie. Aucune promotion n'est faite par ce script.

Usage : python3 docs/catalogue/vague18/harnais-promotions-matrice.py \
            --out docs/catalogue/vague18/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 18, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague18-"))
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
                    "idempotency_key": f"vague18-{nom}"}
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

        # Clip à bandes mesurables : foncé/moyen/clair/peu saturé.
        bandes = root / "bandes.png"
        ff("-f", "lavfi", "-i", "color=c=0x202020:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x808080:size=320x45",
           "-f", "lavfi", "-i", "color=c=0xbfbfbf:size=320x45",
           "-f", "lavfi", "-i", "color=c=0xc02020:size=320x45",
           "-filter_complex", "[0][1][2][3]vstack=inputs=4",
           "-frames:v", "1", str(bandes))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(bandes),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague15 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague18 {tool}"})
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
                    f"vague18-{tool}-{compteur_plan[0]}"}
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

        def bandes_rgb(path):
            """RGB moyen par bande (4 bandes de 45 px sur 180)."""
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            data = out.stdout
            result = []
            for bande in range(4):
                sr = sg = sb = n = 0
                for y in range(bande * 45 + 10, bande * 45 + 35):
                    for x in range(20, 300, 7):
                        i = (y * 320 + x) * 3
                        sr += data[i]; sg += data[i + 1]
                        sb += data[i + 2]; n += 1
                result.append((sr // n, sg // n, sb // n))
            return result

        def render_bandes():
            f_out, payload_r = render({
                "preset_id": "yourcut-shorts", "width": 320,
                "height": 180, "include_before_after": False})
            assert f_out is not None, payload_r
            return bandes_rgb(f_out)

        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre = render_bandes()
        print("bandes neutres:", neutre, flush=True)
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
            if code == 0:
                existe[0] = True
            return code, payload

        # 441 roues : wheel_shadows_red=+1 rougit la bande foncée
        # (R monte, G/B quasi inchangés), highlights bleu sur claire.
        code, _p = color_update({"wheel_shadows_red": 1.0,
                                "wheel_highlights_blue": 1.0})
        bandes = render_bandes()
        preuve(441, code == 0
               and bandes[0][0] > neutre[0][0] + 25
               and abs(bandes[0][1] - neutre[0][1]) < 25
               and bandes[2][2] > neutre[2][2] + 15,
               f"roues chromatiques wheel_shadows_red=+1 rendu bande "
               f"foncée RGB {bandes[0]} vs neutre {neutre[0]}, "
               f"wheel_highlights_blue=+1 bande claire RGB "
               f"{bandes[2]} vs neutre {neutre[2]} (colorbalance "
               f"lift/gain par canal, bornés -1..1)",
               "yourcut.color_update")
        # 443 secondaire : selective reds cyan=+1 retire du rouge
        # de la bande rouge saturée, bande grise quasi inchangée.
        code, _p = color_update({"selective_range": "reds",
                                "selective_cyan": 1.0})
        bandes = render_bandes()
        preuve(443, code == 0
               and bandes[3][0] < neutre[3][0] - 25
               and abs(bandes[1][0] - neutre[1][0]) < 20,
               f"correction secondaire selective_range=reds "
               f"selective_cyan=+1 rendu bande rouge RGB {bandes[3]} "
               f"vs neutre {neutre[3]}, bande grise {bandes[1]} vs "
               f"{neutre[1]} (selectivecolor, enum fermé, aucun "
               f"psfile libre)",
               "yourcut.color_update")
        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("wheel hors bornes", {"wheel_shadows_red": 2.0}),
                ("selective_range libre",
                 {"selective_range": "../../etc", "selective_cyan": 0.5}),
                ("selective hors bornes", {"selective_cyan": -2.0})):
            code, payload = h.call("color_update", {
                "project_id": pid, "effect_id": "color-clip_1",
                "clip_id": "clip_1", "intensity": 0.5, **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague18-neg-{nom}"})
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # 1159 sync A/V : flashs vidéo à 1/2/3/4 s, bips décalés
        # +120/+130/+140/+150 ms (offset + dérive connus), puis
        # fichier aligné (bips aux flashs) = pass.
        import math as _math
        import struct as _struct
        import wave as _wave

        def fichier_av(nom, offsets_ms):
            sr = 48000
            frames = [0.0] * (sr * 5)
            for cut, off in zip((1, 2, 3, 4), offsets_ms):
                start = int((cut + off / 1000.0) * sr)
                for i in range(int(0.15 * sr)):
                    frames[start + i] += 0.8 * _math.sin(
                        2 * _math.pi * 1000 * i / sr)
            wav = root / f"{nom}.wav"
            with _wave.open(str(wav), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(b"".join(_struct.pack(
                    "<h", int(max(-1, min(1, v)) * 32767))
                    for v in frames))
            out = root / f"{nom}.mp4"
            inputs, filt = [], []
            for i, c in enumerate(
                    ("black", "white", "red", "blue", "black")):
                inputs += ["-f", "lavfi", "-i",
                           f"color={c}:s=160x90:r=30:d=1"]
                filt.append(f"[{i}:v]")
            ff(*inputs, "-i", str(wav), "-filter_complex",
               "".join(filt) + "concat=n=5:v=1:a=0[v]",
               "-map", "[v]", "-map", "5:a", "-c:v", "libx264",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
               str(out))
            return out

        decale = fichier_av("av-decale", (120, 130, 140, 150))
        code, qa = h.call("qa_sync", {
            "planned_cuts_s": [1, 2, 3, 4], "fps": 30,
            "render_file": decale.name, "av_sync": True,
            "av_tolerance_ms": 80})
        print("qa_sync av décalé", code, json.dumps(qa)[:700],
              flush=True)
        av = qa.get("av_sync") or {}
        aligne = fichier_av("av-aligne", (0, 0, 0, 0))
        code2, qa2 = h.call("qa_sync", {
            "planned_cuts_s": [1, 2, 3, 4], "fps": 30,
            "render_file": aligne.name, "av_sync": True,
            "av_tolerance_ms": 80})
        av2 = qa2.get("av_sync") or {}
        print("qa_sync av aligné", code2, json.dumps(av2)[:400],
              flush=True)
        print("1159 conditions", code, av.get("matched"),
              av.get("median_offset_ms"), av.get("drift_ms_per_min"),
              av.get("verdict"), code2, av2.get("verdict"),
              av2.get("median_offset_ms"), flush=True)
        preuve(1159, code == 0 and av.get("matched", 0) >= 4
               and av.get("median_offset_ms") is not None
               and 100 <= av["median_offset_ms"] <= 170
               and (av.get("drift_ms_per_min") or 0) > 100
               and av.get("verdict") in ("warn", "fail")
               and code2 == 0 and av2.get("verdict") == "pass"
               and av2.get("median_offset_ms") is not None
               and abs(av2["median_offset_ms"]) <= 80,
               f"détection erreurs sync A/V qa_sync av_sync : fichier "
               f"décalé connu +120..+150 ms -> offset médian mesuré "
               f"{av.get('median_offset_ms')} ms, dérive "
               f"{av.get('drift_ms_per_min')} ms/min, verdict "
               f"{av.get('verdict')} ; fichier aligné -> offset "
               f"{av2.get('median_offset_ms')} ms verdict "
               f"{av2.get('verdict')} (cuts vidéo vs débuts de sons)",
               "yourcut.qa_sync")
        # Négatif : av_sync sans render_file refusé.
        code, payload = h.call("qa_sync", {
            "planned_cuts_s": [1, 2], "beats_s": [1, 2],
            "av_sync": True})
        print("négatif av sans rendu", code,
              json.dumps(payload)[:220], flush=True)
        assert code != 0, payload

        # Candidates tentées non branchées, dites telles quelles.
        ai = root / "image.ai"
        ai.write_bytes(b"%PDF-1.5\n%AI\n1 0 obj<</Type/Catalog>>"
                       b"endobj\n%%EOF\n")
        dep = h.cli("--json", "import", "deposit", str(ai),
                    "--project-id", pid)
        preuve(51, False,
               f"import Illustrator non exposé : dépôt refusé "
               f"code={dep.returncode} "
               f"{(dep.stdout + dep.stderr)[:200]}",
               "yourcut.asset_import")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague18-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé, tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")
        preuve(444, False,
               "sélection par couleur non exposée : aucun masque "
               "HSL/plage de teinte branché ; la correction "
               "secondaire selectivecolor (443) ne vaut pas "
               "sélection, non promue",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 18,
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
