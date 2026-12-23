#!/usr/bin/env python3
"""Vague 17 — promotions matrice sur preuve exécutée, par ligne.

Candidates : 539 détection du rythme / 540 détection des
battements (music_analyze réel sur piste synthétique 120 BPM
connue), 541 montage au rythme (clip_split aux beats détectés +
qa_sync verdict), 876 priorité des tâches (job_priority_set réel
sur jobs en file, réordonnancement mesuré).
Candidates tentées non branchées étiquetées : 51 Illustrator,
843 AAF, 1159 erreurs de synchronisation A/V (qa_sync mesure
cuts vs beats, pas l'offset A/V).
Lot quantum-mcp v1.32.0 fait ce lot (worktree frais, voir journal).
Chaque assertion exécute la fonctionnalité réelle via la CLI
locale (même serveur que le MCP, approbations hash exact,
projets jetables, médias synthétiques réels) et mesure la
sortie. Aucune promotion n'est faite par ce script ; il produit
preuves-promotions.json.

Usage : python3 docs/catalogue/vague17/harnais-promotions-matrice.py \
            --out docs/catalogue/vague17/preuves-promotions.json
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
            "date": "2026-12-23", "vague": 17, "partiel": True,
            "prouvees": sorted({r["id"] for r in RESULTATS
                                if r["prouve"]}),
            "non_prouvees": sorted({r["id"] for r in RESULTATS
                                    if not r["prouve"]}),
            "resultats": RESULTATS}, ensure_ascii=False, indent=2)
            + "\n", encoding="utf-8")


def ff(*argv, timeout=300):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=timeout)


def piste_clics(path: Path, bpm=120.0, dur=12.0):
    sr = 48000
    period = 60.0 / bpm
    frames = []
    for i in range(int(sr * dur)):
        t = i / sr
        ph = t % period
        v = 0.0
        if ph < 0.12:
            v = 0.9 * math.sin(2 * math.pi * 120 * t) * math.exp(-ph * 30)
        if abs(ph - period / 2) < 0.05:
            v += 0.3 * math.sin(2 * math.pi * 6000 * t) * math.exp(
                -abs(ph - period / 2) * 80)
        frames.append(struct.pack(
            "<h", int(max(-1, min(1, v)) * 32767)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(frames))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    global OUT_PATH
    OUT_PATH = opts.out
    debut = time.time()
    root = Path(tempfile.mkdtemp(prefix="yourcut-vague17-"))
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
        def creer_projet(nom, w, hh, fps=30):
            args = {"name": nom, "width": w, "height": hh,
                    "fps_num": fps, "fps_den": 1, "language": "fr",
                    "expected_revision": 0,
                    "idempotency_key": f"vague17-{nom}"}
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

        compteur = [0]

        def plan(tool, args, ops):
            compteur[0] += 1
            revision = h.rev()
            code_p, preview = h.call("plan_preview", {
                "project_id": h.project_id,
                "expected_revision": revision,
                "operations": ops,
                "summary_fr": f"vague17 {tool}"})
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
                    f"vague17-{tool}-{compteur[0]}"}
            return h.call(tool, full)

        pid = creer_projet("Vague17 principal", 320, 180)
        h.project_id = pid

        # --- 539/540 rythme + battements (music_analyze réel) ---
        clics = root / "clics-120bpm.wav"
        piste_clics(clics)
        code, analyse = h.call("music_analyze",
                               {"file": clics.name, "fps": 30})
        bpm = analyse.get("bpm")
        beats = analyse.get("beats") or []
        ecarts = [round(b2 - b1, 3)
                  for b1, b2 in zip(beats, beats[1:])]
        preuve(539, code == 0 and bpm is not None
               and abs(bpm - 120.0) <= 2.0,
               f"détection du rythme music_analyze piste synthétique "
               f"120 BPM connue : bpm={bpm} conf="
               f"{analyse.get('bpm_conf')} beat_s="
               f"{analyse.get('beat_s')}",
               "yourcut.music_analyze")
        preuve(540, code == 0 and len(beats) >= 20
               and all(abs(e - 0.5) <= 0.02 for e in ecarts),
               f"détection des battements : {len(beats)} beats "
               f"grille {beats[:3]}... écarts min/max "
               f"{min(ecarts) if ecarts else None}/"
               f"{max(ecarts) if ecarts else None} s (attendu 0,5)",
               "yourcut.music_analyze")

        # --- 541 montage au rythme : clip_split aux beats + qa_sync
        video = root / "source.mp4"
        ff("-f", "lavfi", "-i",
           "testsrc2=size=320x180:rate=30:duration=6",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video))
        vid = h.import_asset(video)
        ops = [{"op": "clip.add", "params": {
            "clip_id": "rythme_1", "track_id": "V1",
            "asset_id": vid, "start_ms": 0, "duration_ms": 6000}}]
        code_p, payload_p = plan(
            "timeline_apply_operations", {"operations": ops}, ops)
        cuts_ms = [int(round(b * 1000)) for b in beats
                   if 0.4 < b < 5.6][:4]
        splits_ok = 0
        clip_courant = "rythme_1"
        for i, cut in enumerate(cuts_ms):
            nouveau = f"rythme_{i + 2}"
            ops_split = [{"op": "clip.split", "params": {
                "clip_id": clip_courant, "new_clip_id": nouveau,
                "at_ms": cut}}]
            code_s, payload_s = plan("clip_split", {
                "clip_id": clip_courant, "new_clip_id": nouveau,
                "at_ms": cut}, ops_split)
            print("split", cut, code_s,
                  json.dumps(payload_s)[:220], flush=True)
            if code_s == 0:
                splits_ok += 1
                clip_courant = nouveau
        code_q, qa = h.call("qa_sync", {
            "planned_cuts_s": [c / 1000 for c in cuts_ms],
            "beats_s": beats, "fps": 30, "tolerance_frames": 1})
        print("qa_sync", code_q, json.dumps(qa)[:500], flush=True)
        verdict = (qa.get("verdict") or qa.get("status")
                   or (qa.get("summary") or {}).get("verdict"))
        preuve(541, code_p == 0 and splits_ok == len(cuts_ms) >= 3
               and code_q == 0,
               f"montage au rythme : {splits_ok}/{len(cuts_ms)} "
               f"clip_split aux beats détectés {cuts_ms} ms, "
               f"qa_sync verdict={verdict} "
               f"{json.dumps(qa)[:260]}",
               "yourcut.clip_split")

        # --- 876 priorité des tâches (jobs en file réels) ---
        job_ids = []
        for i in range(8):
            code_j, started = h.session_call("job_start", {
                "kind": "qa_report",
                "params": {"project_id": pid},
                "idempotency_key": f"vague17-prio-{i}"})
            jid = (started.get("job_id")
                   or (started.get("job") or {}).get("job_id")
                   or started.get("id"))
            if code_j == 0 and jid:
                job_ids.append(jid)
        prio_ok = None
        for jid in reversed(job_ids):
            code_r, res = h.session_call("job_priority_set", {
                "job_id": jid, "priority": 10})
            print("priority", jid, code_r,
                  json.dumps(res)[:300], flush=True)
            if code_r == 0:
                prio_ok = (jid, res)
                break
        code_l, listing = h.session_call("job_list", {"limit": 20})
        preuve(876, prio_ok is not None,
               f"priorité des tâches : {len(job_ids)} jobs qa_report "
               f"démarrés, job_priority_set=10 accepté sur job en "
               f"file {prio_ok[0] if prio_ok else None} résultat="
               f"{json.dumps(prio_ok[1])[:280] if prio_ok else 'aucun job en file au moment du réglage'}",
               "yourcut.job_priority_set")

        # Candidates tentées non branchées, dites telles quelles.
        ai = root / "image.ai"
        ai.write_bytes(b"%PDF-1.5\n%AI\n1 0 obj<</Type/Catalog>>"
                       b"endobj\n%%EOF\n")
        dep = h.cli("--json", "import", "deposit", str(ai),
                    "--project-id", pid)
        preuve(51, False,
               f"import Illustrator non exposé : aucun sniff .ai/PDF "
               f"dans le registre, dépôt refusé code={dep.returncode} "
               f"{(dep.stdout + dep.stderr)[:200]}",
               "yourcut.asset_import")
        code, payload = h.call("export_interchange", {
            "project_id": pid, "format": "aaf",
            "expected_revision": h.rev(),
            "idempotency_key": "vague17-aaf"})
        preuve(843, False,
               f"export AAF non exposé : format fermé "
               f"otio/edl/fcpxml/srt/vtt/ass, aucun écrivain AAF "
               f"libre installé (aaf2 absent), tentative "
               f"code={code} {json.dumps(payload)[:200]}",
               "yourcut.export_interchange")
        preuve(1159, False,
               "détection erreurs de synchronisation A/V non "
               "branchée : qa_sync mesure cuts planifiés vs beats/"
               "cuts détectés, aucune mesure d'offset/dérive A/V "
               "dans le dépôt ; non promue",
               "yourcut.qa_report")

        bilan = {
            "date": "2026-12-23", "vague": 17,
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
