#!/usr/bin/env python3
"""Vague 23 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 23 (465 tone mapping tone_map
enum fermé reinhard/hable/mobius + tone_map_strength 0..1 via
color_update, filtre ffmpeg tonemap en linéaire float ; 478
masques colorimétriques color_mask_mode off/white_black/
color_gray + color_mask_range, masque Cb/Cr geq borné).
Candidates tentées non prouvées dites telles quelles : 474
corrections sélectives (sémantique déjà comptée ligne 443
correction secondaire + sélection HSL vague 19, pas de double
comptage), 843 AAF (format fermé). Chaque assertion exécute la
fonctionnalité réelle via la CLI locale (même serveur que le MCP,
approbations hash exact, projets jetables, médias synthétiques
réels) et mesure la sortie. Aucune promotion n'est faite par ce
script.

Usage : python3 docs/catalogue/vague24/harnais-promotions-matrice.py \
            --out docs/catalogue/vague24/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 24, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague24-"))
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
                    "idempotency_key": f"vague24-{nom}"}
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

        # Dégradé gris gauche sombre -> droite clair (tone mapping).
        ppm = root / "degrade.ppm"
        w_px, h_px = 320, 180
        body = bytearray()
        for y in range(h_px):
            for x in range(w_px):
                v = int(30 + 225 * x / (w_px - 1))
                body += bytes((v, v, v))
        ppm.write_bytes(f"P6\n{w_px} {h_px}\n255\n".encode()
                        + bytes(body))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(ppm),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague24 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague24 {tool}"})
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
                    f"vague24-{tool}-{compteur_plan[0]}"}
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

        def zones_rgb(path):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            data = out.stdout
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

        def render_fichier():
            f_out, payload_r = render({
                "preset_id": "yourcut-shorts", "width": 320,
                "height": 180, "include_before_after": False})
            assert f_out is not None, payload_r
            return f_out

        video_id = h.import_asset(clip)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": video_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre = zones_rgb(render_fichier())
        print("zones neutre sombre/clair:", neutre, flush=True)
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

        # 463 livraison HDR : PQ puis HLG assombrissent les
        # valeurs codées du dégradé (transfert PQ/HLG réel zscale).
        code, _p = color_update({"hdr_delivery": "pq"})
        pq = zones_rgb(render_fichier())
        code2, _p = color_update({"hdr_delivery": "hlg"})
        hlg = zones_rgb(render_fichier())
        preuve(463, code == 0 and code2 == 0
               and pq[1][0] < neutre[1][0] - 15
               and hlg[1][0] < neutre[1][0] - 15
               and pq[1][0] != hlg[1][0],
               f"livraison HDR hdr_delivery=pq zone claire rendu "
               f"{pq[1]} vs neutre {neutre[1]}, hlg {hlg[1]} "
               f"(zscale BT.2020 PQ ST2084 / HLG ARIB STD-B67, "
               f"rendu timeline 8 bits déclaré, pas master HDR "
               f"10 bits certifié)",
               "yourcut.color_update")

        # 464 livraison SDR : source déclarée HLG puis PQ BT.2020
        # convertie vers BT.709 (zscale inverse + tonemap hable) :
        # les hautes valeurs interprétées HDR sont ramenées.
        code, _p = color_update({"sdr_delivery": "from_hlg"})
        sdr_hlg = zones_rgb(render_fichier())
        code2, _p = color_update({"sdr_delivery": "from_pq"})
        sdr_pq = zones_rgb(render_fichier())
        preuve(464, code == 0 and code2 == 0
               and sdr_hlg[1][0] > neutre[1][0] + 10
               and sdr_pq[1][0] > neutre[1][0] + 10
               and sdr_hlg[0][0] != neutre[0][0],
               f"livraison SDR sdr_delivery=from_hlg zones "
               f"sombre/claire rendu {sdr_hlg} vs neutre {neutre}, "
               f"from_pq {sdr_pq} (source déclarée HDR BT.2020 "
               f"convertie zscale inverse + tonemap hable vers "
               f"BT.709 : les valeurs HDR sont remappées en SDR)",
               "yourcut.color_update")

        # Projet rouge/bleu : 461 conversion d'espace + 451 calques.
        ppm2 = root / "rouge-bleu.ppm"
        body = bytearray()
        for y in range(180):
            for x in range(320):
                body += bytes((200, 30, 30) if x < 160
                              else (30, 30, 200))
        ppm2.write_bytes(b"P6\n320 180\n255\n" + bytes(body))
        clip2 = root / "clip2.mp4"
        ff("-loop", "1", "-i", str(ppm2),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip2))
        pid2 = creer_projet("Vague24 espace", 320, 180)
        h.project_id = pid2
        clip2_id = h.import_asset(clip2)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": clip2_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload
        neutre2 = zones_rgb(render_fichier())
        existe[0] = False
        code, _p = color_update(
            {"color_space_convert": "bt709_to_bt2020"})
        conv = zones_rgb(render_fichier())
        code2, _p = color_update(
            {"color_space_convert": "bt2020_to_bt709"})
        conv2 = zones_rgb(render_fichier())
        preuve(461, code == 0 and code2 == 0
               and conv[0][1] > neutre2[0][1] + 12
               and conv2[0][0] > neutre2[0][0] + 12,
               f"gestion colorimétrique avancée "
               f"color_space_convert=bt709_to_bt2020 rouge rendu "
               f"{conv[0]} vs neutre {neutre2[0]}, "
               f"bt2020_to_bt709 {conv2[0]} (filtre colorspace "
               f"primaires+matrice, enum fermé)",
               "yourcut.color_update")

        # 451 grading par calques (candidate) : calque 1
        # brightness via color_update, calque 2 saturation=0 via
        # un second effet color empilé sur le même clip.
        code, _p = color_update({"brightness": 0.2})
        calque1 = zones_rgb(render_fichier())
        ops2 = [{"op": "effect.add", "params": {
            "effect_id": "color2-clip_1", "clip_id": "clip_1",
            "effect_kind": "color", "intensity": 0.5,
            "saturation_amount": 0.0}}]
        code2, payload2 = plan(
            "timeline_apply_operations", {"operations": ops2}, ops2)
        if code2 == 0:
            calques = zones_rgb(render_fichier())
            ok451 = (abs(calques[0][0] - calques[0][2]) < 25
                     and abs(calque1[0][0] - calque1[0][2]) > 60
                     and abs(calques[1][0] - calques[1][2]) < 25)
            detail451 = (
                f"grading par calques : calque1 brightness=0.2 "
                f"rendu {calque1[0]}, calque1+calque2 "
                f"saturation_amount=0 rendu {calques[0]} vs neutre "
                f"{neutre2[0]} (deux effets color empilés sur le "
                f"même clip, pas un calque d'ajustement multi-clips)")
        else:
            ok451 = False
            detail451 = (
                f"grading par calques non prouvé : second effet "
                f"color refusé code={code2} "
                f"{json.dumps(payload2)[:200]}")
        preuve(451, ok451, detail451, "yourcut.color_update")

        # 456 comparaison de LUT : lut_diff_get existant, deux
        # .cube réels importés (identité vs chaud), écart mesuré.
        lut_a = root / "identite.cube"
        lut_a.write_text(
            "TITLE \"identite\"\nLUT_3D_SIZE 2\n"
            "0 0 0\n1 0 0\n0 1 0\n1 1 0\n"
            "0 0 1\n1 0 1\n0 1 1\n1 1 1\n", encoding="utf-8")
        lut_b = root / "chaud.cube"
        lut_b.write_text(
            "TITLE \"chaud\"\nLUT_3D_SIZE 2\n"
            "0.1 0 0\n1 0.2 0\n0.1 1 0\n1 1 0.2\n"
            "0.1 0 1\n1 0.2 1\n0.1 1 1\n1 1 1\n",
            encoding="utf-8")
        id_a = h.import_asset(lut_a)
        id_b = h.import_asset(lut_b)
        code, payload = h.call("lut_diff_get", {
            "project_id": pid2, "asset_id_a": id_a,
            "asset_id_b": id_b})
        diff = payload.get("diff") or {}
        preuve(456, code == 0 and diff.get("comparable") is True
               and diff.get("entries_compared") == 8
               and diff.get("entries_identical", 8) < 8
               and max(diff.get("mean_abs_delta_rgb") or [0]) > 0,
               f"comparaison de LUT lut_diff_get identité vs chaud "
               f"diff={json.dumps(diff)[:300]} (écart moyen/max par "
               f"canal mesuré sur entrées communes, lecture seule)",
               "yourcut.lut_diff_get")
        h.project_id = pid
        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("espace libre", {"color_space_convert": "aces"}),
                ("hdr libre", {"hdr_delivery": "dolby_vision"}),
                ("sdr libre", {"sdr_delivery": "bt709"}),
                ("hdr+sdr simultanés",
                 {"hdr_delivery": "pq",
                  "sdr_delivery": "from_pq"}),
                ("primaires libres",
                 {"custom_primaries": "0.68,0.32"}),
                ("expression libre",
                 {"color_space_expression": "lum(X,Y)"})):
            code, payload = h.call("color_update", {
                "project_id": pid, "effect_id": "color-clip_1",
                "clip_id": "clip_1", "intensity": 0.5, **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague24-neg-{nom}"})
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

        # Candidates tentées non prouvées, dites telles quelles.
        preuve(460, False,
               "gestion ACES non promue : aucun pipeline ACES "
               "(IDT/ODT/RRT) branché, color_space_convert=aces "
               "refusé en négatif ci-dessus, pas de faux ACES",
               "yourcut.color_update")
        preuve(462, False,
               "espaces personnalisés non promus : aucun paramètre "
               "primaires libres accepté (custom_primaries refusé "
               "en négatif), enums fermés seulement",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 24,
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
