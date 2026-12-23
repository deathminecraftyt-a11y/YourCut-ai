#!/usr/bin/env python3
"""Vague 20 — promotions matrice sur preuve exécutée, par ligne.

Candidates : branchements vague 20 (446 correction de peau
skin_strength/skin_warmth via color_update, masque tons chair
heuristique Cb/Cr ; 447 détection de tons chair
color_scope_list scopes=["skin"] ; 475 bruit chromatique
chroma_denoise via color_update, chromanr). Candidates tentées
non branchées étiquetées : 51 Illustrator, 843 AAF, 450 grading
par nœuds (aucun graphe de nœuds branché). Chaque assertion
exécute la fonctionnalité réelle via la CLI locale (même serveur
que le MCP, approbations hash exact, projets jetables, médias
synthétiques réels) et mesure la sortie. Aucune promotion n'est
faite par ce script.

Usage : python3 docs/catalogue/vague20/harnais-promotions-matrice.py \
            --out docs/catalogue/vague20/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 20, "partiel": True,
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
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague20-"))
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
                    "idempotency_key": f"vague20-{nom}"}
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

        # Clip à bandes : peau claire/peau foncée/bleu/gris.
        bandes = root / "bandes.png"
        ff("-f", "lavfi", "-i", "color=c=0xe8b88a:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x8d5524:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x203cc0:size=320x45",
           "-f", "lavfi", "-i", "color=c=0x808080:size=320x45",
           "-filter_complex", "[0][1][2][3]vstack=inputs=4",
           "-frames:v", "1", str(bandes))
        clip = root / "clip.mp4"
        ff("-loop", "1", "-i", str(bandes),
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(clip))

        pid = creer_projet("Vague19 principal", 320, 180)
        h.project_id = pid
        compteur_plan = [0]

        def plan(tool, args, ops):
            compteur_plan[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague20 {tool}"})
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
                    f"vague20-{tool}-{compteur_plan[0]}"}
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

        def ecart(rgb):
            return max(rgb) - min(rgb)

        # 447 détection tons chair : scope skin sur le clip bandes
        # (2 bandes peau sur 4 => ~50 % attendus).
        code, payload = h.call("color_scope_list", {
            "project_id": pid, "asset_id": video_id,
            "at_ms": 500, "scopes": ["skin"]})
        skin = (((payload.get("result") or payload).get("scopes")
                 or {}).get("skin") or {})
        preuve(447, code == 0
               and 40 <= skin.get("skin_percent", 0) <= 60
               and skin.get("mean_rgb"),
               f"détection de tons chair color_scope_list "
               f"scopes=[skin] skin_percent="
               f"{skin.get('skin_percent')} (2 bandes peau/4), "
               f"mean_rgb={skin.get('mean_rgb')}, "
               f"cb_mean={skin.get('cb_mean')}, "
               f"cr_mean={skin.get('cr_mean')} (masque heuristique "
               f"Cb/Cr, pas détection de visage)",
               "yourcut.color_scope_list")
        # 446 correction de peau : skin_strength=1 relève et
        # adoucit les deux bandes peau, bleu/gris inchangés.
        code, _p = color_update({"skin_strength": 1.0})
        bandes = render_bandes()
        preuve(446, code == 0
               and bandes[0][1] > neutre[0][1] + 5
               and bandes[1][2] > neutre[1][2] + 2
               and ecart(bandes[1]) < ecart(neutre[1]) - 5
               and abs(bandes[2][2] - neutre[2][2]) < 20
               and abs(bandes[3][0] - neutre[3][0]) < 20,
               f"correction de peau skin_strength=1 rendu peau "
               f"claire RGB {bandes[0]} vs neutre {neutre[0]}, peau "
               f"foncée {bandes[1]} vs {neutre[1]} (écart "
               f"{ecart(bandes[1])} vs {ecart(neutre[1])}), bleue "
               f"{bandes[2]} vs {neutre[2]}, grise {bandes[3]} vs "
               f"{neutre[3]} (masque Cb/Cr, peau seule corrigée)",
               "yourcut.color_update")
        # 475 bruit chromatique : clip gris + bruit chroma fort,
        # chroma_denoise=1 écrase l'écart-type R-B mesuré.
        import statistics as _stats
        bruit = root / "bruit.mp4"
        ff("-f", "lavfi", "-i",
           "color=c=0x808080:size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i",
           "sine=frequency=440:sample_rate=48000:duration=2",
           "-vf", "noise=c1s=80:c2s=80:allf=t",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
           "-t", "2", "-c:a", "aac", "-shortest", str(bruit))
        pid2 = creer_projet("Vague20 bruit", 320, 180)
        h.project_id = pid2
        bruit_id = h.import_asset(bruit)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "clip_1", "track_id": "V1",
            "asset_id": bruit_id, "start_ms": 0,
            "duration_ms": 2000}}]
        code, payload = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        assert code == 0, payload

        def ecart_type_rb(path):
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "0.5", "-i",
                 str(path), "-frames:v", "1", "-vf",
                 "scale=320:180", "-f", "rawvideo", "-pix_fmt",
                 "rgb24", "-"], check=True, capture_output=True,
                timeout=120)
            d = out.stdout
            rb = [d[i] - d[i + 2] for i in range(0, len(d), 3)]
            return round(_stats.pstdev(rb), 1)

        f_out, payload_r = render({
            "preset_id": "yourcut-shorts", "width": 320,
            "height": 180, "include_before_after": False})
        assert f_out is not None, payload_r
        std_neutre = ecart_type_rb(f_out)
        existe[0] = False
        code, _p = color_update({"chroma_denoise": 1.0})
        f_out, payload_r = render({
            "preset_id": "yourcut-shorts", "width": 320,
            "height": 180, "include_before_after": False})
        assert f_out is not None, payload_r
        std_denoise = ecart_type_rb(f_out)
        preuve(475, code == 0 and std_neutre > 25
               and std_denoise < std_neutre * 0.5,
               f"réduction du bruit chromatique chroma_denoise=1 "
               f"écart-type R-B rendu {std_denoise} vs neutre "
               f"{std_neutre} sur clip bruit chroma synthétique "
               f"(chromanr thres=200, luma intacte)",
               "yourcut.color_update")
        h.project_id = pid
        # Négatifs fermés avant approbation.
        for nom, extra in (
                ("skin hors bornes", {"skin_strength": 1.5}),
                ("warmth hors bornes", {"skin_warmth": 2.0}),
                ("denoise hors bornes", {"chroma_denoise": 2.0}),
                ("expression libre",
                 {"skin_expression": "cr(X,Y)"})):
            code, payload = h.call("color_update", {
                "project_id": pid, "effect_id": "color-clip_1",
                "clip_id": "clip_1", "intensity": 0.5, **extra,
                "expected_revision": h.rev(),
                "idempotency_key": f"vague20-neg-{nom}"})
            print("négatif", nom, code,
                  json.dumps(payload)[:220], flush=True)
            assert code != 0, (nom, payload)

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
            "idempotency_key": "vague20-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé, tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")
        preuve(450, False,
               "color grading par nœuds non exposé : aucun graphe "
               "de nœuds branché (pile d'effets color_update en "
               "série ne vaut pas graphe), non promu",
               "yourcut.color_update")

        bilan = {
            "date": "2026-12-23", "vague": 20,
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
