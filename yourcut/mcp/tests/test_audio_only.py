"""Tests P1-7 audio_only : son seul depuis un mp4, image interdite.

Cas Gojo (2026-12-22) : 1re vidéo = son uniquement, ses photos
aléatoires jamais à l'écran (A1 seul) ; 2e vidéo = images V1.
Ici la « 1re vidéo » est un mp4 généré (image rouge + sinusoïde) :
import explicite audio_only, verrou de piste (plan, bundle, rendu)
et garde QA prouvant la séparation V1/A1 (video_placements=0).
Rien n'est publié.
"""

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from yourcut.core.audio_only import audit_document, track_role
from yourcut.core.bundle import (
    TICKS_PER_SECOND, ValidationError, new_project, validate_document)
from yourcut.core.operations import AtomicHistory, BatchFailed, Operation
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_asset_import import make_bundle

MS = TICKS_PER_SECOND // 1000


def make_mp4(path, *, audio=True):
    """mp4 image rouge (« photos ») + son, comme la 1re vidéo Gojo."""
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "lavfi", "-i", "color=c=red:s=64x64:d=1:r=10"]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=1"]
    cmd += ["-shortest", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=60)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class AudioOnlyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.music = pathlib.Path(self.tmp.name) / "1re-video-son.mp4"
        make_mp4(self.music)
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ, {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-audio-only"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_import_audio_only(self):
        deposited = deposit(self.root, "yc_demo", self.music,
                            audio_only=True)
        self.assertEqual(deposited["kind"], "audio")
        self.assertEqual(deposited["format"], "mp4")
        self.assertTrue(deposited["audio_only"])
        self.assertTrue(deposited["probe"]["audio_stream"])
        self.assertTrue(deposited["probe"]["video_stream_ignored"])
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "import-audio-only",
                "asset_id": deposited["asset_id"], "kind": "audio",
                "sha256": deposited["sha256"], "audio_only": True}
        payload, is_error = self.call("yourcut.asset_import", args)
        self.assertTrue(is_error, payload)
        request_id = payload["error"]["approval_request_id"]
        from yourcut.mcp.agent_loop import ApprovalInbox
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            "yourcut.asset_import",
            {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        self.assertTrue(payload["audio_only"])
        return deposited

    # -- import explicite --------------------------------------------------

    def test_import_audio_only_depuis_mp4_et_flag_bundle(self):
        deposited = self.approved_import_audio_only()
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        entry = doc["assets"][0]
        self.assertEqual(entry["id"], deposited["asset_id"])
        self.assertEqual(entry["kind"], "audio")
        self.assertTrue(entry["audio_only"])
        self.assertTrue(entry["probe"]["video_forbidden"])
        listed, is_error = self.call(
            "yourcut.asset_list", {"project_id": "yc_demo"})
        self.assertFalse(is_error, listed)
        self.assertTrue(listed["assets"][0]["audio_only"])

    def test_import_audio_only_sans_flux_audio_refuse(self):
        muet = pathlib.Path(self.tmp.name) / "muet.mp4"
        make_mp4(muet, audio=False)
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", muet, audio_only=True)

    def test_flag_non_declarable_a_l_enregistrement(self):
        # Déposé normal (video) puis déclaré audio_only : refusé,
        # le flag se pose au dépôt, pas après coup.
        deposited = deposit(self.root, "yc_demo", self.music)
        self.assertEqual(deposited["kind"], "video")
        payload, is_error = self.call("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "flag-apres-coup",
            "asset_id": deposited["asset_id"], "kind": "audio",
            "sha256": deposited["sha256"], "audio_only": True})
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "asset_kind_mismatch")

    # -- verrou de piste : plan ---------------------------------------------

    def test_plan_v1_refuse_a1_accepte(self):
        deposited = self.approved_import_audio_only()
        for track, ok in (("V1", False), ("X9", False), ("A1", True)):
            payload, is_error = self.call("yourcut.plan_preview", {
                "project_id": "yc_demo", "expected_revision": 3,
                "operations": [{"op": "clip.add", "params": {
                    "clip_id": f"clip_{track}", "track_id": track,
                    "asset_id": deposited["asset_id"],
                    "start_ms": 0, "duration_ms": 1000,
                    "audio_only": True}}]})
            self.assertEqual(not is_error, ok, (track, payload))
            if not ok:
                self.assertEqual(payload["error"]["code"],
                                 "audio_only_track_locked")

    def test_operations_move_vers_v1_refuse(self):
        hist = AtomicHistory()
        hist.apply_batch("ajout A1", [Operation("clip.add", {
            "clip_id": "clip_son", "track_id": "A1",
            "asset_id": "asset_son", "start_ms": 0,
            "duration_ms": 1000, "audio_only": True})])
        with self.assertRaises(BatchFailed):
            hist.apply_batch("move V1", [Operation("clip.move", {
                "clip_id": "clip_son", "track_id": "V1",
                "start_ms": 0})])
        self.assertEqual(
            hist.state["clips"]["clip_son"]["track_id"], "A1")

    # -- verrou bundle + garde QA séparation V1/A1 --------------------------

    def gojo_doc(self, music_track="A1"):
        """Document type Gojo : V1 = images, A1 = son seul."""
        doc = new_project("Gojo test", project_id="yc_gojo0000000000000000000")
        doc["assets"] = [
            {"id": "asset_images", "kind": "video",
             "sha256": "a" * 64, "paths": []},
            {"id": "asset_son", "kind": "audio", "audio_only": True,
             "sha256": "b" * 64, "paths": []},
        ]
        doc["documents"] = [{
            "id": "doc_film", "engine": "filmcraft",
            "path": "documents/main.fcproj", "schema_version": 1,
            "sha256": "c" * 64, "role": "timeline"}]
        doc["timelines"] = [{
            "id": "tl_main", "name": "Timeline", "sequence_id": 1,
            "document": "doc_film",
            "clips": [
                {"id": "clip_v1", "track": "V1", "asset": "asset_images",
                 "start_ticks": 0, "duration_ticks": 1000 * MS,
                 "source_in_ticks": 0, "speed": 1, "effects": []},
                {"id": "clip_a1", "track": music_track,
                 "asset": "asset_son",
                 "start_ticks": 0, "duration_ticks": 1000 * MS,
                 "source_in_ticks": 0, "speed": 1, "effects": []},
            ]}]
        return doc

    def test_cas_gojo_separation_prouvee(self):
        doc = self.gojo_doc()
        validate_document(doc)  # A1 : document valide
        audit = audit_document(doc)
        self.assertTrue(audit["ok"], audit)
        asset = audit["audio_only_assets"][0]
        self.assertEqual(asset["asset_id"], "asset_son")
        self.assertEqual(asset["video_placements"], 0)
        self.assertEqual(asset["frames_on_screen"], 0)
        tracks = {t["track"]: t for t in audit["tracks"]}
        self.assertEqual(
            [c["asset_id"] for c in tracks["V1"]["clips"]],
            ["asset_images"])  # aucune photo de la 1re vidéo en V1
        self.assertEqual(
            [c["asset_id"] for c in tracks["A1"]["clips"]],
            ["asset_son"])

    def test_cas_gojo_v1_invalide_et_qa_fail(self):
        doc = self.gojo_doc(music_track="V1")
        with self.assertRaises(ValidationError):
            validate_document(doc)
        audit = audit_document(doc)
        self.assertFalse(audit["ok"])
        self.assertEqual(
            audit["audio_only_assets"][0]["video_placements"], 1)

    def test_qa_report_outil_expose_la_preuve(self):
        deposited = self.approved_import_audio_only()
        # Pose le clip son en A1 directement dans le bundle (état
        # après plan approuvé) + un clip images V1 fictif absent des
        # assets : la garde QA ne juge que l'audio-only.
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        doc["documents"] = [{
            "id": "doc_film", "engine": "filmcraft",
            "path": "documents/main.fcproj", "schema_version": 1,
            "sha256": "c" * 64, "role": "timeline"}]
        doc["timelines"] = [{
            "id": "tl_main", "name": "Timeline", "sequence_id": 1,
            "document": "doc_film",
            "clips": [{
                "id": "clip_a1", "track": "A1",
                "asset": deposited["asset_id"],
                "start_ticks": 0, "duration_ticks": 1000 * MS,
                "source_in_ticks": 0, "speed": 1, "effects": []}]}]
        (self.bundle / "yourcut.json").write_text(json.dumps(doc))
        payload, is_error = self.call(
            "yourcut.qa_report", {"project_id": "yc_demo"})
        self.assertFalse(is_error, payload)
        audit = payload["report"]["audio_only"]
        self.assertTrue(audit["ok"], audit)
        self.assertEqual(
            audit["audio_only_assets"][0]["video_placements"], 0)
        self.assertEqual(
            audit["audio_only_assets"][0]["frames_on_screen"], 0)

    # -- garde rendu ---------------------------------------------------------

    def test_rendu_refuse_audio_only_en_v1(self):
        from yourcut.mcp.jobs import JobError
        from yourcut.mcp.jobs_render import RenderEngine
        engine = RenderEngine(self.root)
        doc = self.gojo_doc(music_track="V1")
        clips = doc["timelines"][0]["clips"]
        with self.assertRaises(JobError) as ctx:
            engine._plan_segments(self.bundle, doc, clips, [])
        self.assertEqual(ctx.exception.code,
                         "audio_only_track_locked")

    def test_track_role(self):
        self.assertEqual(track_role("A1"), "audio")
        self.assertEqual(track_role("V12"), "video")
        self.assertEqual(track_role("spine"), "unknown")


if __name__ == "__main__":
    unittest.main()
