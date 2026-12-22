"""Montage complet via la CLI seule, bout en bout (audit 2026-12-22).

Preuve : un vrai média FFmpeg, une session CLI persistante
(``python3 -m yourcut.cli session``, JSONL, un seul serveur),
l'approbation humaine en processus séparé (``yourcut approve``,
hash exact), création de projet, dépôt + import d'asset, plan de
montage approuvé (clip + sous-titre), coupe typée, transition /
titre / gain, rendu attendu dans la session (``wait``), QA et
exports OTIO/SRT. Aucun appel direct au serveur MCP ni au noyau :
seuls des processus CLI.

P1-6 prouvé aussi : le même plan en one-shot (preview, approve,
apply = trois processus séparés) s'applique — le plan déposé dans
``.yourcut-mcp/pending/`` est réhydraté avec hash recalculé. Détail
anti-rejeu/altération/symlink : ``test_plan_persistant_cli``.

Lancer : python3 -m unittest yourcut.cli.tests.test_cli_e2e -v
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"


def run_cli(root, *argv, timeout=180):
    return subprocess.run(
        [sys.executable, "-m", "yourcut.cli", "--root", str(root),
         *argv], capture_output=True, text=True, encoding="utf-8",
        cwd=REPO, timeout=timeout)


class Session:
    """Processus `yourcut session` piloté en JSONL."""

    def __init__(self, root):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "yourcut.cli", "--root", str(root),
             "--scope", READ, "--scope", WRITE, "session"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            cwd=REPO)
        ready = self._read()
        assert ready["code"] == 0, ready
        assert ready["payload"]["session"] == "ready", ready
        self.tools = ready["payload"]["tools"]

    def _read(self):
        line = self.proc.stdout.readline()
        if not line:
            raise AssertionError(
                "session CLI fermée, stderr="
                + self.proc.stderr.read()[:2000])
        return json.loads(line)

    def send_raw(self, line):
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        return self._read()

    def call(self, tool, args, wait=0):
        resp = self.send_raw(json.dumps(
            {"tool": tool, "args": args, "wait": wait}))
        return resp["code"], resp["payload"]

    def close(self):
        try:
            resp = self.send_raw(json.dumps({"command": "quit"}))
            assert resp["payload"]["session"] == "closed", resp
            self.proc.wait(timeout=30)
            assert self.proc.returncode == 0, self.proc.stderr.read()
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
            for stream in (self.proc.stdin, self.proc.stdout,
                           self.proc.stderr):
                if stream is not None:
                    stream.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class MontageCompletCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.media = self.root / "clip1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "testsrc2=size=180x320:rate=30:duration=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(self.media)],
            check=True, capture_output=True, timeout=120)
        self.session = Session(self.root)
        self.addCleanup(self.session.close)

    # -- approbation humaine : processus CLI séparé, hash exact ------
    def approve(self, ident):
        show = run_cli(self.root, "approve", "show", ident)
        self.assertEqual(show.returncode, 0, show.stderr)
        match = re.search(r"hash exact\s+:\s+(sha256:[0-9a-f]{64})",
                          show.stdout)
        self.assertIsNotNone(match, show.stdout)
        done = run_cli(self.root, "approve", "approve", ident,
                       "--hash", match.group(1))
        self.assertEqual(done.returncode, 0,
                         done.stdout + done.stderr)
        self.assertIn("Approuvé et signé", done.stdout)

    def approved_action(self, tool, args, wait=0):
        code, payload = self.session.call(tool, args)
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        self.approve(payload["error"]["approval_request_id"])
        code, payload = self.session.call(
            tool, {**args, "approval_request_id":
                   payload["error"]["approval_request_id"]},
            wait=wait)
        self.assertEqual(code, 0, payload)
        return payload

    def approved_plan(self, tool, args, operations, revision, key):
        code, preview = self.session.call("yourcut.plan_preview", {
            "project_id": self.project_id,
            "expected_revision": revision,
            "operations": operations,
            "summary_fr": "montage e2e CLI"})
        self.assertEqual(code, 0, preview)
        self.approve(preview["plan_id"])
        code, payload = self.session.call(tool, {
            **args, "project_id": self.project_id,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": revision,
            "idempotency_key": key})
        self.assertEqual(code, 0, payload)
        return payload

    def revision(self):
        code, payload = self.session.call(
            "yourcut.project_get",
            {"project_id": self.project_id})
        self.assertEqual(code, 0, payload)
        return payload["revision"]

    def test_montage_complet_session_cli(self):
        # Parité session/serveur : tous les outils du catalogue CLI
        # sont visibles en lecture+écriture (73 au 2026-12-22).
        from yourcut.cli.main import command_catalog
        self.assertEqual(self.session.tools, len(command_catalog()))
        # Ligne invalide : code 2, session vivante.
        resp = self.session.send_raw("{pas du json")
        self.assertEqual(resp["code"], 2)

        # 1. Création de projet (approbation renforcée).
        created = self.approved_action("yourcut.project_create", {
            "name": "E2E CLI", "width": 180, "height": 320,
            "fps_num": 30, "fps_den": 1, "language": "fr",
            "expected_revision": 0, "idempotency_key": "e2e-create"})
        self.project_id = created["project_id"]
        self.assertEqual(created["revision"], 1)

        # 2. Dépôt d'asset par l'utilisateur (CLI one-shot), puis
        #    import approuvé dans la session.
        deposit = run_cli(self.root, "--json", "import", "deposit",
                          str(self.media),
                          "--project-id", self.project_id)
        self.assertEqual(deposit.returncode, 0, deposit.stderr)
        deposited = json.loads(deposit.stdout)
        imported = self.approved_action("yourcut.asset_import", {
            "project_id": self.project_id,
            "asset_id": deposited["asset_id"],
            "kind": deposited["kind"],
            "sha256": deposited["sha256"],
            "expected_revision": 1,
            "idempotency_key": "e2e-import"})
        self.assertFalse(imported["already_imported"])

        # 3. Plan de montage : clip + sous-titre, approuvé, appliqué.
        operations = [
            {"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": deposited["asset_id"],
                "start_ms": 0, "duration_ms": 2000}},
            {"op": "caption.set", "params": {
                "caption_id": "cue_1", "start_ms": 200,
                "end_ms": 1000, "text": "Bonjour YourCut CLI"}}]
        self.approved_plan("yourcut.timeline_apply_operations",
                           {"operations": operations}, operations,
                           revision=1, key="e2e-montage")
        self.assertEqual(self.revision(), 2)

        # 4. Coupe typée clip_split (plan des mêmes opérations).
        split_ops = [{"op": "clip.split", "params": {
            "clip_id": "clip_1", "new_clip_id": "clip_2",
            "at_ms": 1000}}]
        self.approved_plan("yourcut.clip_split",
                           {"clip_id": "clip_1",
                            "new_clip_id": "clip_2", "at_ms": 1000},
                           split_ops, revision=2, key="e2e-split")
        self.assertEqual(self.revision(), 3)

        # 5. Transition + titre + gain audio en un lot approuvé.
        finish_ops = [
            {"op": "transition.set", "params": {
                "transition_id": "tr_1", "from_clip_id": "clip_1",
                "to_clip_id": "clip_2",
                "transition_kind": "crossfade",
                "duration_ms": 300}},
            {"op": "text.set", "params": {
                "text_id": "txt_1", "track_id": "T1",
                "start_ms": 0, "end_ms": 1500,
                "text": "Titre E2E",
                "template_id": "title-royal-center",
                "position": "center"}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "clip_1", "gain_db": -3}}]
        self.approved_plan("yourcut.timeline_apply_operations",
                           {"operations": finish_ops}, finish_ops,
                           revision=3, key="e2e-finition")
        self.assertEqual(self.revision(), 4)

        code, timeline = self.session.call(
            "yourcut.timeline_get",
            {"project_id": self.project_id})
        self.assertEqual(code, 0, timeline)
        self.assertNotIn(str(self.root), json.dumps(timeline))

        # 6. Rendu approuvé, attendu dans la session (wait).
        rendered = self.approved_action("yourcut.render_create", {
            "project_id": self.project_id,
            "preset_id": "yourcut-shorts",
            "width": 180, "height": 320,
            "expected_revision": 4,
            "idempotency_key": "e2e-render"}, wait=300)
        self.assertEqual(rendered["status"], "succeeded", rendered)
        result = rendered["result"]
        artifact = result["artifact"]
        bundle = next(self.root.glob("*.yourcut"))
        exported = bundle / "exports" / f"{artifact['render_id']}.mp4"
        self.assertTrue(exported.is_file())
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                exported.read_bytes()).hexdigest(),
            artifact["sha256"])
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_name,width,height:format=duration",
             "-of", "json", str(exported)],
            capture_output=True, text=True, check=True, timeout=60)
        probed = json.loads(probe.stdout)
        codecs = {s["codec_name"] for s in probed["streams"]}
        self.assertIn("h264", codecs)
        self.assertAlmostEqual(
            float(probed["format"]["duration"]), 2.0, delta=0.5)
        self.assertIn(result["qa"]["status"], ("pass", "warn"))

        # 7. QA relue + exports OTIO/SRT approuvés.
        code, qa = self.session.call("yourcut.qa_report", {
            "project_id": self.project_id,
            "render_id": artifact["render_id"]})
        self.assertEqual(code, 0, qa)
        self.assertEqual(qa["source"], "stored")
        for fmt in ("otio", "srt"):
            payload = self.approved_action(
                "yourcut.export_interchange", {
                    "project_id": self.project_id, "format": fmt,
                    "expected_revision": 4,
                    "idempotency_key": f"e2e-export-{fmt}"})
            self.assertEqual(payload["format"], fmt)
            path = (bundle / "exports"
                    / f"{payload['artifact']['artifact_id']}.{fmt}")
            self.assertTrue(path.is_file())
            if fmt == "srt":
                self.assertIn("Bonjour YourCut CLI",
                              path.read_text(encoding="utf-8"))

        # 8. Historique journalisé, lisible via la CLI.
        code, history = self.session.call(
            "yourcut.history_list",
            {"project_id": self.project_id})
        self.assertEqual(code, 0, history)
        self.assertGreaterEqual(
            len(history.get("operations", [])),
            1)

    def test_plan_one_shot_trois_processus(self):
        """P1-6 : preview/approve/apply one-shot, 3 processus séparés."""
        created = self.approved_action("yourcut.project_create", {
            "name": "One-shot", "width": 180, "height": 320,
            "expected_revision": 0,
            "idempotency_key": "oneshot-create"})
        self.project_id = created["project_id"]
        operations = [{"op": "caption.set", "params": {
            "caption_id": "cue_x", "start_ms": 0, "end_ms": 500,
            "text": "Persistant entre processus"}}]
        preview = run_cli(
            self.root, "--scope", WRITE, "--json", "call",
            "yourcut.plan_preview", "--args", json.dumps({
                "project_id": self.project_id,
                "expected_revision": 1, "operations": operations}))
        self.assertEqual(preview.returncode, 0, preview.stderr)
        plan = json.loads(preview.stdout)
        self.approve(plan["plan_id"])
        applied = run_cli(
            self.root, "--scope", WRITE, "--json", "call",
            "yourcut.timeline_apply_operations", "--args",
            json.dumps({
                "project_id": self.project_id,
                "operations": operations,
                "plan_id": plan["plan_id"],
                "plan_hash": plan["plan_hash"],
                "expected_revision": 1,
                "idempotency_key": "oneshot-apply"}))
        self.assertEqual(applied.returncode, 0,
                         applied.stdout + applied.stderr)
        result = json.loads(applied.stdout)
        self.assertEqual(result["result_revision"], 2, result)
        self.assertEqual(result["plan_hash"], plan["plan_hash"])


if __name__ == "__main__":
    unittest.main()
