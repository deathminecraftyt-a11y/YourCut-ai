#!/usr/bin/env python3
"""Harnais de preuve vague 2 (agent 6/15) — 83 outils dispatch yourcut.*.

Exécute UNE commande réelle par outil dispatch via la CLI locale
(``python3 -m yourcut.cli ... call yourcut.<outil>`` en one-shot, sauf
les 4 outils job_* qui exigent un serveur vivant : session CLI JSONL,
toujours la CLI locale) sur un projet temporaire jetable.

- Lectures : appel direct.
- Écritures à approbation d'action : premier appel refusé
  ``approval_required`` (consigné), approbation par processus CLI
  séparé ``yourcut approve`` avec hash exact, second appel compté.
- Écritures à plan : ``plan_preview`` (setup, sauf l'appel compté de
  plan_preview lui-même) + approbation hash exact + appel compté.
- Résultat par outil : ``ok`` (code 0), ``refus_structure`` (code 1
  avec code d'erreur typé honnête : connecteur absent, moteur non
  provisionné…), ``echec`` (tout le reste, à corriger, jamais masqué).

Aucun code produit touché, aucun secret, racine temporaire supprimée
sauf ``--keep``. Sortie JSON : ``--out <fichier>``.

Usage : python3 docs/catalogue/vague2/agent-06-harnais-preuves-83.py \
            --out docs/catalogue/vague2/agent-06-preuves-83-resultats.json
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
READ, WRITE = "quantum:yourcut:read", "quantum:yourcut:write"
REFUS_HONNETES = {
    "connector_unavailable", "approval_scope_closed",
    "job_kind_not_available", "not_provisioned",
    "engine_not_provisioned", "worker_not_provisioned",
    "model_not_provisioned", "voice_not_provisioned",
    "captions_not_provisioned", "unavailable", "not_available",
    "engine_unavailable", "write_not_available",
    "preview_unavailable", "waveform_unavailable",
}


class Harnais:
    def __init__(self, root: Path):
        self.root = root
        self.resultats: list[dict] = []
        self.setup: list[dict] = []
        self.project_id = ""
        self.session = None

    # -- CLI one-shot -------------------------------------------------
    def cli(self, *argv, timeout=300):
        return subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--root",
             str(self.root), *argv],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=timeout)

    def call(self, tool, args, wait=0):
        argv = ["--scope", READ, "--scope", WRITE, "--json"]
        if wait:
            argv += ["--wait", str(wait)]
        argv += ["call", f"yourcut.{tool}", "--args", json.dumps(args)]
        proc = self.cli(*argv)
        try:
            payload = json.loads(proc.stdout)
        except ValueError:
            payload = {"stdout": proc.stdout[:500],
                       "stderr": proc.stderr[:500]}
        return proc.returncode, payload

    # -- session CLI JSONL (jobs : serveur vivant requis) -------------
    def session_call(self, tool, args):
        if self.session is None:
            self.session = subprocess.Popen(
                [sys.executable, "-m", "yourcut.cli", "--root",
                 str(self.root), "--scope", READ, "--scope", WRITE,
                 "session"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8",
                cwd=REPO)
            ready = json.loads(self.session.stdout.readline())
            assert ready["payload"]["session"] == "ready", ready
        self.session.stdin.write(json.dumps(
            {"tool": f"yourcut.{tool}", "args": args}) + "\n")
        self.session.stdin.flush()
        resp = json.loads(self.session.stdout.readline())
        return resp["code"], resp["payload"]

    def close_session(self):
        if self.session is not None:
            try:
                self.session.stdin.write(
                    json.dumps({"command": "quit"}) + "\n")
                self.session.stdin.flush()
                self.session.wait(timeout=30)
            finally:
                if self.session.poll() is None:
                    self.session.kill()
                self.session = None

    # -- approbation humaine simulée sur projet jetable ---------------
    def approve(self, ident):
        show = self.cli("approve", "show", ident)
        m = re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})",
                      show.stdout)
        if show.returncode != 0 or not m:
            return False, (show.stdout + show.stderr)[:400]
        done = self.cli("approve", "approve", ident,
                        "--hash", m.group(1))
        return done.returncode == 0, (done.stdout + done.stderr)[:400]

    # -- consignation --------------------------------------------------
    def _resume(self, payload):
        texte = json.dumps(payload, ensure_ascii=False)
        texte = texte.replace(str(self.root), "<root>")
        return texte[:600]

    def record(self, tool, mode, args, code, payload, note=""):
        err = (payload.get("error") or {}) if isinstance(
            payload, dict) else {}
        if code == 0:
            statut = "ok"
        elif err.get("code") in REFUS_HONNETES or (
                isinstance(err.get("code"), str)
                and err["code"].endswith("_not_provisioned")):
            statut = "refus_structure"
        else:
            statut = "echec"
        self.resultats.append({
            "outil": f"yourcut.{tool}", "mode": mode,
            "args": args, "code_retour": code, "statut": statut,
            "erreur_code": err.get("code"),
            "erreur_message": (err.get("message") or "")[:300],
            "note": note, "sortie_resume": self._resume(payload)})
        print(f"{statut:16} {tool} (code {code})"
              + (f" [{err.get('code')}]" if err.get("code") else ""))
        return code, payload

    def read(self, tool, args=None, note=""):
        code, payload = self.call(tool, args or {})
        return self.record(tool, "lecture one-shot", args or {},
                           code, payload, note)

    def rev(self):
        code, payload = self.call(
            "project_get", {"project_id": self.project_id})
        assert code == 0, payload
        return payload["revision"]

    def write_action(self, tool, args, note="", wait=0,
                     counted=True):
        """Écriture à approbation d'action (refus puis approuvé)."""
        args = {"project_id": self.project_id,
                "expected_revision": self.rev(),
                "idempotency_key": f"preuve83-{tool}-{len(self.resultats)}-{len(self.setup)}", **args}
        code, payload = self.call(tool, args)
        err = payload.get("error") or {}
        refus = err.get("code")
        if code == 1 and refus == "approval_required":
            ok, detail = self.approve(err["approval_request_id"])
            if not ok:
                if counted:
                    return self.record(
                        tool, "action approuvée", args, 1,
                        {"error": {"code": "approbation_echouee",
                                   "message": detail}}, note)
                self.setup.append({"outil": tool, "statut": "echec",
                                   "detail": detail})
                return 1, payload
            code, payload = self.call(
                tool, {**args, "approval_request_id":
                       err["approval_request_id"]}, wait=wait)
            note = (note + " refus sans approbation vérifié"
                    " (approval_required), puis approuvé hash"
                    " exact").strip()
        if counted:
            return self.record(tool, "action approuvée", args, code,
                               payload, note)
        self.setup.append({"outil": f"yourcut.{tool} (setup)",
                           "code_retour": code,
                           "sortie_resume": self._resume(payload)})
        print(f"setup            {tool} (code {code})")
        return code, payload

    def write_plan(self, tool, args, operations, note="",
                   counted=True):
        """Écriture à plan approuvé (plan_preview setup + approve)."""
        revision = self.rev()
        code, preview = self.call("plan_preview", {
            "project_id": self.project_id,
            "expected_revision": revision,
            "operations": operations,
            "summary_fr": f"preuve83 {tool}"})
        if code != 0:
            return self.record(tool, "plan approuvé", args, code,
                               preview, "plan_preview setup en échec")
        ok, detail = self.approve(preview["plan_id"])
        if not ok:
            return self.record(
                tool, "plan approuvé", args, 1,
                {"error": {"code": "approbation_echouee",
                           "message": detail}}, note)
        full = {**args, "project_id": self.project_id,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": revision,
                "idempotency_key": f"preuve83-{tool}-{len(self.resultats)}-{len(self.setup)}"}
        code, payload = self.call(tool, full)
        if not counted:
            self.setup.append({"outil": f"yourcut.{tool} (setup)",
                               "code_retour": code,
                               "sortie_resume": self._resume(payload)})
            print(f"setup            {tool} (code {code})")
            return code, payload
        return self.record(tool, "plan approuvé", full, code,
                           payload,
                           (note + " plan approuvé hash exact").strip())

    def deposit(self, path: Path):
        proc = self.cli("--json", "import", "deposit", str(path),
                        "--project-id", self.project_id)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads(proc.stdout)

    def import_asset(self, path: Path, counted=False):
        dep = self.deposit(path)
        code, payload = self.write_action("asset_import", {
            "asset_id": dep["asset_id"], "kind": dep["kind"],
            "sha256": dep["sha256"]}, counted=counted)
        assert code == 0, payload
        return dep["asset_id"]


def medias(root: Path):
    def ff(*argv):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                       check=True, capture_output=True, timeout=120)
    clip = root / "clip.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=2",
       "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:"
       "duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-shortest", str(clip))
    voice = root / "voice.wav"
    ff("-f", "lavfi", "-i",
       "sine=frequency=220:sample_rate=48000:duration=2",
       "-ac", "2", str(voice))
    music = root / "music.wav"
    ff("-f", "lavfi", "-i",
       "sine=frequency=660:sample_rate=48000:duration=2",
       "-ac", "2", str(music))
    image = root / "image.png"
    ff("-f", "lavfi", "-i", "color=c=0x2040c0:size=180x320",
       "-frames:v", "1", str(image))
    lut = root / "identite.cube"
    lut.write_text(
        "TITLE \"identite\"\nLUT_3D_SIZE 2\n"
        "0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n",
        encoding="utf-8")
    return clip, voice, music, image, lut


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    debut = time.time()
    tmp = tempfile.mkdtemp(prefix="yourcut-preuve83-")
    root = Path(tmp)
    h = Harnais(root)
    try:
        clip, voice, music, image, lut = medias(root)
        # Surface dispatch réelle (setup, pas compté dans les 83).
        proc = h.cli("--scope", READ, "--scope", WRITE, "--json",
                     "tools", "list")
        dispatch = [t["name"] for t in json.loads(proc.stdout)]
        print(f"dispatch tools list : {len(dispatch)} outils")

        # --- lectures sans projet -----------------------------------
        h.read("effect_catalog", {"limit": 5})
        h.read("transition_catalog", {"limit": 5})
        h.read("template_list", {})
        h.read("preset_list", {})
        h.read("qa_catalog_list", {})
        h.read("audio_plugin_list", {})
        h.read("audio_command_list", {"query": "mix.", "limit": 5})
        h.read("render_estimate_size",
               {"preset_id": "yourcut-shorts", "duration_ms": 60000})
        h.read("render_estimate_time",
               {"preset_id": "yourcut-shorts", "duration_ms": 60000})
        h.read("qa_sync", {"planned_cuts_s": [0.5, 1.0],
                           "beats_s": [0.5, 1.0]})
        h.read("job_list", {"limit": 5})
        h.read("qa_file_check", {"file": "clip.mp4"})
        h.read("qa_freeze_check", {"file": "clip.mp4"})
        h.read("qa_contact_sheet_generate", {"file": "clip.mp4"})
        h.read("music_analyze", {"file": "music.wav"})
        h.read("asset_scene_list", {"file": "clip.mp4"})

        # --- projet + assets -----------------------------------------
        code, payload = h.call("project_create", {
            "name": "Preuve 83", "width": 180, "height": 320,
            "fps_num": 30, "fps_den": 1, "language": "fr",
            "expected_revision": 0,
            "idempotency_key": "preuve83-project_create"})
        err = payload.get("error") or {}
        if code == 1 and err.get("code") == "approval_required":
            ok, detail = h.approve(err["approval_request_id"])
            assert ok, detail
            code, payload = h.call("project_create", {
                "name": "Preuve 83", "width": 180, "height": 320,
                "fps_num": 30, "fps_den": 1, "language": "fr",
                "expected_revision": 0,
                "idempotency_key": "preuve83-project_create",
                "approval_request_id": err["approval_request_id"]})
        h.record("project_create", "action approuvée",
                 {"name": "Preuve 83", "width": 180, "height": 320},
                 code, payload,
                 "refus sans approbation puis approuvé hash exact")
        h.project_id = payload["project_id"]
        pid = h.project_id

        video_id = h.import_asset(clip, counted=True)
        voice_id = h.import_asset(voice)
        music_id = h.import_asset(music)
        image_id = h.import_asset(image)
        lut_id = h.import_asset(lut)

        # --- lectures projet ------------------------------------------
        h.read("project_list", {"limit": 10},
               note="avant création : refus yourcut_not_linked"
                    " observé au 1er passage")
        h.read("project_get", {"project_id": pid})
        h.read("asset_list", {"project_id": pid})
        h.read("asset_probe", {"project_id": pid,
                               "asset_id": video_id})
        h.read("history_list", {"project_id": pid})
        h.read("render_status", {"project_id": pid})
        h.read("qa_report", {"project_id": pid})
        h.read("lut_list", {"project_id": pid})
        h.read("lut_diff_get", {"project_id": pid,
                                "asset_id_a": lut_id,
                                "asset_id_b": lut_id})
        h.read("color_scope_list", {"project_id": pid,
                                    "asset_id": video_id})
        h.read("audio_meter_list", {"project_id": pid,
                                    "asset_id": voice_id})
        h.read("publish_list", {"project_id": pid})
        h.read("publish_metric_get",
               {"project_id": pid, "platform": "youtube",
                "account_id": "preuve", "remote_id": "preuve"},
               note="connecteur distant absent attendu")
        h.read("qa_check", {"project_id": pid})

        # --- plan compté + montage ------------------------------------
        operations = [
            {"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": video_id, "start_ms": 0,
                "duration_ms": 2000}},
            {"op": "caption.set", "params": {
                "caption_id": "cue_1", "start_ms": 200,
                "end_ms": 1000, "text": "Bonjour preuve 83"}}]
        revision = h.rev()
        code, preview = h.call("plan_preview", {
            "project_id": pid, "expected_revision": revision,
            "operations": operations,
            "summary_fr": "preuve83 montage"})
        h.record("plan_preview", "plan (création)",
                 {"operations": operations}, code, preview)
        ok, detail = h.approve(preview["plan_id"])
        assert ok, detail
        code, payload = h.call("timeline_apply_operations", {
            "project_id": pid, "operations": operations,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": revision,
            "idempotency_key": "preuve83-timeline_apply_operations"})
        h.record("timeline_apply_operations", "plan approuvé",
                 {"operations": operations}, code, payload)
        h.read("timeline_get", {"project_id": pid})
        h.read("captions_get", {"project_id": pid})
        h.read("export_preview", {"project_id": pid,
                                  "preset_id": "yourcut-shorts"})
        h.read("preview_frame", {"project_id": pid},
               note="aperçu stocké ou refus structuré honnête"
                    " (la lecture ne rend pas d'image)")
        h.read("preview_contact_sheet", {"project_id": pid},
               note="planche stockée ou refus structuré honnête")
        h.read("audio_waveform", {"project_id": pid,
                                  "asset_id": voice_id},
               note="forme d'onde stockée ou refus structuré"
                    " honnête (la lecture ne décode pas)")

        # --- écritures à plan ------------------------------------------
        h.write_plan("clip_split",
                     {"clip_id": "clip_1", "new_clip_id": "clip_2",
                      "at_ms": 1000},
                     [{"op": "clip.split", "params": {
                         "clip_id": "clip_1", "new_clip_id": "clip_2",
                         "at_ms": 1000}}])
        h.write_plan("clip_trim",
                     {"clip_id": "clip_2", "duration_ms": 900},
                     [{"op": "clip.trim", "params": {
                         "clip_id": "clip_2", "duration_ms": 900}}])
        h.write_plan("clip_move",
                     {"clip_id": "clip_2", "track_id": "V1",
                      "start_ms": 1050},
                     [{"op": "clip.move", "params": {
                         "clip_id": "clip_2", "track_id": "V1",
                         "start_ms": 1050}}],
                     note="déplacement réel avant pose de la"
                          " transition (après, batch_failed"
                          " adjacence observé au 1er passage)")
        h.write_plan("timeline_apply_operations",
                     {"operations": [{"op": "clip.trim", "params": {
                         "clip_id": "clip_1",
                         "duration_ms": 1050}}]},
                     [{"op": "clip.trim", "params": {
                         "clip_id": "clip_1", "duration_ms": 1050}}],
                     counted=False)
        h.write_plan("transition_set",
                     {"transition_id": "tr_1", "clip_id": "clip_1",
                      "next_clip_id": "clip_2",
                      "transition_kind": "crossfade",
                      "duration_ms": 300},
                     [{"op": "transition.set", "params": {
                         "transition_id": "tr_1",
                         "from_clip_id": "clip_1",
                         "to_clip_id": "clip_2",
                         "transition_kind": "crossfade",
                         "duration_ms": 300}}])
        h.write_plan("effect_add",
                     {"effect_id": "eff_1", "clip_id": "clip_1",
                      "effect_kind": "blur", "intensity": 0.5},
                     [{"op": "effect.add", "params": {
                         "effect_id": "eff_1", "clip_id": "clip_1",
                         "effect_kind": "blur", "intensity": 0.5}}])
        h.write_plan("effect_update",
                     {"effect_id": "eff_1", "clip_id": "clip_1",
                      "effect_kind": "blur", "intensity": 0.7},
                     [{"op": "effect.remove", "params": {
                         "effect_id": "eff_1"}},
                      {"op": "effect.add", "params": {
                          "effect_id": "eff_1", "clip_id": "clip_1",
                          "effect_kind": "blur", "intensity": 0.7}}])
        h.write_plan("keyframe_set",
                     {"effect_id": "eff_1", "clip_id": "clip_1",
                      "property": "opacity", "at_ms": 0,
                      "value": 0.5},
                     [{"op": "keyframe.set", "params": {
                         "effect_id": "eff_1", "clip_id": "clip_1",
                         "property": "opacity", "at_ms": 0,
                         "value": 0.5}}])
        h.write_plan("color_update",
                     {"effect_id": "eff_color", "clip_id": "clip_1",
                      "intensity": 0.5},
                     [{"op": "effect.add", "params": {
                         "effect_id": "eff_color",
                         "clip_id": "clip_1",
                         "effect_kind": "color", "intensity": 0.5}}])
        h.write_plan("audio_mix_update",
                     {"clip_id": "clip_1", "gain_db": -3},
                     [{"op": "audio.set_gain", "params": {
                         "clip_id": "clip_1", "gain_db": -3}}])
        h.write_plan("captions_update",
                     {"action": "set", "caption_id": "cue_2",
                      "start_ms": 1100, "end_ms": 1800,
                      "text": "Deuxième sous-titre"},
                     [{"op": "caption.set", "params": {
                         "caption_id": "cue_2", "start_ms": 1100,
                         "end_ms": 1800,
                         "text": "Deuxième sous-titre"}}])
        h.write_plan("text_update",
                     {"action": "set", "text_id": "txt_1",
                      "track_id": "T1", "start_ms": 0,
                      "end_ms": 1500, "text": "Titre preuve 83",
                      "template_id": "title-royal-center",
                      "position": "center"},
                     [{"op": "text.set", "params": {
                         "text_id": "txt_1", "track_id": "T1",
                         "start_ms": 0, "end_ms": 1500,
                         "text": "Titre preuve 83",
                         "template_id": "title-royal-center",
                         "position": "center"}}])
        h.write_plan("clip_speed_set",
                     {"clip_id": "clip_2", "speed_num": 1,
                      "speed_den": 2},
                     [{"op": "clip.set_speed", "params": {
                         "clip_id": "clip_2", "speed_num": 1,
                         "speed_den": 2}}])

        # --- écritures à approbation d'action --------------------------
        h.write_action("audio_normalize_create",
                       {"asset_id": voice_id})
        h.write_action("audio_dialogue_restore_create",
                       {"asset_id": voice_id, "hum_hz": 50})
        h.write_action("audio_ducking_create",
                       {"voice_asset_id": voice_id,
                        "music_asset_id": music_id})
        h.write_action("thumbnail_generate",
                       {"asset_id": video_id, "at_ms": 500,
                        "width": 180})
        code, payload = h.write_action(
            "lut_apply",
            {"asset_id": video_id, "lut_asset_id": lut_id,
             "intensity": 0.5})
        art_mp4 = ((payload.get("artifact") or {})
                   .get("artifact_id", ""))
        h.write_action("color_match_apply",
                       {"asset_id": video_id,
                        "reference_asset_id": image_id})
        h.write_action("template_render_create",
                       {"template_id": "title-royal-center",
                        "format": "portrait_9_16", "width": 360,
                        "texts": [{"name": "title",
                                   "value": "Preuve 83"}]})
        h.write_action("preset_create",
                       {"preset_id": "user-preuve83",
                        "name": "Preuve 83",
                        "base_preset_id": "yourcut-shorts"})
        h.write_action("preset_delete",
                       {"preset_id": "user-preuve83"})
        h.write_action("publish_metadata_generate",
                       {"platform": "youtube", "topic": "preuve 83",
                        "language": "fr"})
        h.write_action("captions_generate", {"asset_id": video_id},
                       note="moteur whisper provisionné ou refus"
                            " structuré honnête")
        h.write_action("voice_synthesize",
                       {"text": "Bonjour preuve", "voice_id":
                        "ff_siwis", "language": "fr"},
                       note="moteur voix provisionné ou refus"
                            " structuré honnête")
        h.write_action("voice_generate",
                       {"text": "Bonjour preuve", "voice_id":
                        "ff_siwis", "language": "fr"},
                       note="moteur voix provisionné ou refus"
                            " structuré honnête")
        h.write_action("audio_session_create",
                       {"name": "Mix preuve 83"})
        h.read("audio_session_get", {"project_id": pid})
        h.write_action("audio_session_update", {"operations": [
            {"kind": "tempo_set", "bpm": 120},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Vox"}]})
        h.write_action("audio_bounce_create",
                       {"loudness_preset": "shorts-youtube"})
        code, payload = h.write_action(
            "export_interchange", {"format": "otio"})
        otio_rel = ""
        if code == 0:
            art = (payload.get("artifact") or {}).get("artifact_id")
            bundle = next(root.glob("*.yourcut"), None)
            if bundle and art:
                src = bundle / "exports" / f"{art}.otio"
                if src.is_file():
                    shutil.copyfile(src, root / "preuve83.otio")
                    otio_rel = "preuve83.otio"
        h.write_action("interchange_import",
                       {"file": otio_rel or "preuve83.otio",
                        "format": "otio"})
        code, payload = h.write_action(
            "render_create",
            {"preset_id": "yourcut-shorts", "width": 180,
             "height": 320}, wait=300,
            note="rendu ffmpeg réel attendu (wait session one-shot)")
        render_id = ""
        if code == 0:
            render_id = ((payload.get("result") or {})
                         .get("artifact") or {}).get("render_id", "")
        h.write_action("render_batch_create",
                       {"items": [{"preset_id":
                                   "yourcut-apercu-rapide"}]},
                       note="jobs de lot lancés en one-shot (meurent"
                            " avec le processus, documenté CLI)")
        h.write_action("publish_create",
                       {"artifact_id": art_mp4 or "preuve",
                        "platform": "youtube",
                        "account_id": "preuve",
                        "title": "Preuve 83"},
                       note="paquet local seulement (artefact art_*"
                            " mp4 de lut_apply ; render_* refusé"
                            " format invalide au 1er passage),"
                            " aucune publication réelle")
        h.write_action("publish_update",
                       {"platform": "youtube", "account_id": "preuve",
                        "remote_id": "preuve", "title": "Preuve 83"},
                       note="connecteur distant absent attendu")
        h.write_action("publish_cancel",
                       {"platform": "youtube", "account_id": "preuve",
                        "remote_id": "preuve"},
                       note="connecteur distant absent attendu")
        h.write_action("history_undo", {})
        h.write_action("history_redo", {})
        h.write_action("project_snapshot", {"label": "preuve83"})

        # --- jobs via session CLI (serveur vivant) ---------------------
        for i in range(40):
            c, pl = h.session_call("job_start", {
                "kind": "qa_report", "params": {"project_id": pid},
                "idempotency_key": f"preuve83-setup-job-{i}"})
            h.setup.append({"outil": "yourcut.job_start (setup)",
                            "code_retour": c,
                            "sortie_resume": h._resume(pl)})
        code, payload = h.session_call("job_start", {
            "kind": "qa_report", "params": {"project_id": pid},
            "idempotency_key": "preuve83-job"})
        h.record("job_start", "session CLI JSONL",
                 {"kind": "qa_report"}, code, payload)
        job_id = payload.get("job_id", "")
        code, payload = h.session_call(
            "job_priority_set", {"job_id": job_id, "priority": 5})
        h.record("job_priority_set", "session CLI JSONL",
                 {"job_id": job_id, "priority": 5}, code, payload)
        for _ in range(100):
            code, payload = h.session_call(
                "job_status", {"job_id": job_id})
            if payload.get("status") in ("succeeded", "failed",
                                         "cancelled"):
                break
            time.sleep(0.1)
        h.record("job_status", "session CLI JSONL",
                 {"job_id": job_id}, code, payload)
        code, payload = h.session_call(
            "job_cancel", {"job_id": job_id})
        h.record("job_cancel", "session CLI JSONL",
                 {"job_id": job_id}, code, payload,
                 note="job déjà terminé : annulation idempotente ou"
                      " refus structuré")
        h.close_session()

        # --- bilan ------------------------------------------------------
        vus = [r["outil"] for r in h.resultats]
        bilan = {
            "dispatch_total": len(dispatch),
            "executes": len(vus),
            "manquants": sorted(set(dispatch) - set(vus)),
            "en_trop": sorted(set(vus) - set(dispatch)),
            "doublons_comptes": sorted(
                {v for v in vus if vus.count(v) > 1}),
            "ok": sum(r["statut"] == "ok" for r in h.resultats),
            "refus_structure": sum(
                r["statut"] == "refus_structure"
                for r in h.resultats),
            "echec": sum(r["statut"] == "echec"
                         for r in h.resultats),
            "duree_s": round(time.time() - debut, 1),
        }
        print(json.dumps(bilan, ensure_ascii=False, indent=2))
        if opts.out:
            Path(opts.out).write_text(json.dumps(
                {"bilan": bilan, "resultats": h.resultats,
                 "setup": h.setup}, ensure_ascii=False, indent=2),
                encoding="utf-8")
        return 0 if (bilan["manquants"] == []
                     and bilan["doublons_comptes"] == []
                     and bilan["echec"] == 0) else 1
    finally:
        h.close_session()
        if opts.keep:
            print(f"racine conservée : {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
