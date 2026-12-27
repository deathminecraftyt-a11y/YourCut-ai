"""Lot wave50-48 (2026-12-27) — moteur séparé rendu, MCP réel.

864 profondeur de couleur / 866 métadonnées de sortie / 872 rendu
partiel / 873 zones : paramètres des outils existants
render_create / render_batch_create (aucun nouvel outil).
867 file / 868 plusieurs projets / 869 plusieurs séquences /
870 lots / 871 arrière-plan / 875 annulation / 876 priorité :
render_batch_create multi-projets + job_list/job_priority_set/
job_cancel, prouvés par appels MCP réels et fichiers rendus.
Combinaison codec/profondeur non rendable = refus typé
color_depth_unsupported avant approbation, non promouvable.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
TICKS = 254_016_000_000


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv], check=True,
                   capture_output=True, timeout=120)


def _probe(path):
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout)


def _make_bundle(root, name, project_id, revision, color):
    bundle = Path(root) / name
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "rush.mp4"
    # Source porte des métadonnées sensibles : elles ne doivent
    # jamais ressortir dans le rendu (866).
    _ff("-f", "lavfi", "-i",
        f"color=c={color}:size=320x180:rate=10:duration=6",
        "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=6",
        "-metadata", "title=Titre source",
        "-metadata", "comment=SECRET-SOURCE-48",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(src))
    sha = hashlib.sha256(src.read_bytes()).hexdigest()

    def clip(clip_id, seconds):
        return {"id": clip_id, "track": "V1", "asset": "asset_rush",
                "start_ticks": 0, "source_in_ticks": 0,
                "duration_ticks": int(seconds * TICKS), "speed": 1,
                "effects": [], "gain_db": 0}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": project_id, "name": project_id,
        "revision": revision,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "assets": [{"id": "asset_rush", "kind": "video",
                    "sha256": sha, "paths": ["media/rush.mp4"]}],
        "timelines": [
            {"id": "tl_1", "name": "Principale",
             "clips": [clip("clip_1", 6)]},
            {"id": "tl_2", "name": "Courte",
             "clips": [clip("clip_2", 2)]}],
        "effects": [], "captions": [], "ai_generations": [],
        "history": {"head": None, "operations": []},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe requis")
class LotWave48Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave48-")
        self.bundle_a = _make_bundle(
            self.root, "a.yourcut", "yc_a", 3, "blue")
        self.bundle_b = _make_bundle(
            self.root, "b.yourcut", "yc_b", 5, "red")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def approved(self, name, args):
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def wait_job(self, job_id, timeout=180):
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = self.call("yourcut.job_status",
                               {"job_id": job_id})
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                return status
            time.sleep(0.05)
        self.fail(f"job {job_id} non terminé")

    def test_864_866_872_873_rendu_10bits_metadata_zones(self):
        started = self.approved("yourcut.render_create", {
            "project_id": "yc_a", "expected_revision": 3,
            "idempotency_key": "w48-render",
            "preset_id": "yourcut-apercu-rapide",
            "timeline_id": "tl_1", "width": 320, "height": 180,
            "include_before_after": False,
            "color_depth": 10,
            "output_metadata": {"title": "Sortie wave48",
                                "comment": "Zones 872 873",
                                "copyright": "YourCut test"},
            "ranges": [{"start_s": 0.5, "end_s": 1.5},
                       {"start_s": 3.0, "end_s": 4.0}]})
        done = self.wait_job(started["job_id"])
        self.assertEqual(done["status"], "succeeded", done)
        result = done["result"]
        self.assertEqual(result["color_depth"], 10)
        self.assertEqual(result["pix_fmt"], "yuv420p10le")
        self.assertAlmostEqual(result["output_duration_s"], 2.0,
                               delta=0.01)
        self.assertAlmostEqual(result["timeline_duration_s"], 6.0,
                               delta=0.01)
        artifact = result["artifact"]
        path = (self.bundle_a / "exports"
                / f"{artifact['render_id']}.mp4")
        self.assertTrue(path.is_file(), path)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            artifact["sha256"].removeprefix("sha256:"))
        probe = _probe(path)
        video = next(s for s in probe["streams"]
                     if s["codec_type"] == "video")
        self.assertEqual(video["pix_fmt"], "yuv420p10le")
        self.assertAlmostEqual(
            float(probe["format"]["duration"]), 2.0, delta=0.25)
        tags = {k.lower(): v for k, v in
                (probe["format"].get("tags") or {}).items()}
        self.assertEqual(tags.get("title"), "Sortie wave48")
        self.assertEqual(tags.get("comment"), "Zones 872 873")
        self.assertEqual(tags.get("copyright"), "YourCut test")
        self.assertNotIn("SECRET-SOURCE-48", json.dumps(tags))
        self.assertNotIn("Titre source", json.dumps(tags))

    def test_867_868_869_870_871_875_876_batch_file(self):
        def item(project, revision, timeline, width=320):
            return {"project_id": project,
                    "expected_revision": revision,
                    "preset_id": "yourcut-apercu-rapide",
                    "timeline_id": timeline,
                    "width": width,
                    "height": 180 if width == 320 else 198,
                    "include_before_after": False}

        started = self.approved("yourcut.render_batch_create", {
            "project_id": "yc_a", "expected_revision": 3,
            "idempotency_key": "w48-batch",
            "items": [
                item("yc_a", 3, "tl_1"),
                item("yc_a", 3, "tl_2"),
                item("yc_b", 5, "tl_1"),
                item("yc_b", 5, "tl_2"),
                item("yc_a", 3, "tl_1", width=352),
                item("yc_b", 5, "tl_2", width=352),
            ]})
        self.assertEqual(started["total"], 6)
        self.assertEqual(started["project_ids"], ["yc_a", "yc_b"])
        jobs = started["jobs"]
        self.assertEqual(
            {(j["project_id"],) for j in jobs},
            {("yc_a",), ("yc_b",)})
        # 867 file d'attente visible pendant le lot (arrière-plan).
        listing = self.call("yourcut.job_list", {"limit": 20})
        listed = {j["job_id"] for j in listing["jobs"]}
        self.assertTrue({j["job_id"] for j in jobs} <= listed)
        # 876 priorité sur un job encore en file (2 workers, 6 jobs).
        queued = [j for j in jobs
                  if self.call("yourcut.job_status",
                               {"job_id": j["job_id"]})["status"]
                  == "queued"]
        self.assertTrue(queued, jobs)
        # Annuler un item "fodder" (index >= 4) pour garder une
        # preuve réussie par projet et par séquence.
        fodder = [j for j in queued if jobs.index(j) >= 4]
        cancel_job = fodder[0] if fodder else queued[0]
        target = next((j for j in queued
                       if j["job_id"] != cancel_job["job_id"]),
                      cancel_job)
        prio = self.call("yourcut.job_priority_set", {
            "job_id": target["job_id"], "priority": 10})
        self.assertFalse(prio.get("error"), prio)
        self.assertEqual(prio["priority"], 10)
        # 875 annulation coopérative, aucun artefact publié.
        cancelled = self.call("yourcut.job_cancel",
                              {"job_id": cancel_job["job_id"]})
        self.assertFalse(cancelled.get("error"), cancelled)
        results = {}
        for job in jobs:
            results[job["job_id"]] = self.wait_job(job["job_id"])
        self.assertEqual(
            results[cancel_job["job_id"]]["status"], "cancelled",
            results[cancel_job["job_id"]])
        succeeded = [r for jid, r in results.items()
                     if jid != cancel_job["job_id"]]
        for done in succeeded:
            self.assertEqual(done["status"], "succeeded", done)
        # 868/869 : artefacts réels dans les deux bundles,
        # séquences tl_1 (6 s) et tl_2 (2 s) distinguées.
        durations = {}
        for done in succeeded:
            result = done["result"]
            bundle = (self.bundle_a
                      if result["project_id"] == "yc_a"
                      else self.bundle_b)
            path = (bundle / "exports"
                    / f"{result['artifact']['render_id']}.mp4")
            self.assertTrue(path.is_file(), path)
            durations.setdefault(
                (result["project_id"], result["timeline_id"]),
                []).append(result["artifact"]["duration_s"])
        self.assertIn(("yc_a", "tl_1"), durations)
        self.assertIn(("yc_b", "tl_1"), durations)
        self.assertTrue(
            any(abs(d - 2.0) < 0.3
                for ds in durations.values() for d in ds),
            durations)
        self.assertTrue(
            any(abs(d - 6.0) < 0.3
                for ds in durations.values() for d in ds),
            durations)

    def test_refus_types_non_promouvables(self):
        # 864 : ProRes 422 HQ est 10 bits natif, 8 bits refusé
        # avant approbation.
        got = self.call("yourcut.render_create", {
            "project_id": "yc_a", "expected_revision": 3,
            "idempotency_key": "w48-prores8",
            "preset_id": "yourcut-master-prores",
            "color_depth": 8})
        self.assertEqual(got["error"]["code"],
                         "color_depth_unsupported", got)
        self.assertNotIn("approval_request_id", got["error"])
        # 866 : clé hors allowlist refusée.
        got = self.call("yourcut.render_create", {
            "project_id": "yc_a", "expected_revision": 3,
            "idempotency_key": "w48-meta",
            "preset_id": "yourcut-apercu-rapide",
            "output_metadata": {"gps": "48.8,2.3"}})
        self.assertIn(got["error"]["code"],
                      ("invalid_argument", "validation_error"), got)
        self.assertNotIn("approval_request_id", got["error"])
        # 872/873 : zones qui se chevauchent refusées.
        got = self.call("yourcut.render_create", {
            "project_id": "yc_a", "expected_revision": 3,
            "idempotency_key": "w48-ranges",
            "preset_id": "yourcut-apercu-rapide",
            "ranges": [{"start_s": 1.0, "end_s": 3.0},
                       {"start_s": 2.0, "end_s": 4.0}]})
        self.assertEqual(got["error"]["code"],
                         "invalid_argument", got)
        self.assertNotIn("approval_request_id", got["error"])
        # 868 : révision d'un autre projet fausse = lot refusé
        # avant approbation, tout-ou-rien.
        got = self.call("yourcut.render_batch_create", {
            "project_id": "yc_a", "expected_revision": 3,
            "idempotency_key": "w48-batch-bad",
            "items": [
                {"preset_id": "yourcut-apercu-rapide",
                 "timeline_id": "tl_2", "width": 320,
                 "height": 180},
                {"project_id": "yc_b", "expected_revision": 99,
                 "preset_id": "yourcut-apercu-rapide",
                 "timeline_id": "tl_2", "width": 320,
                 "height": 180}]})
        self.assertIn("error", got)
        self.assertNotIn("approval_request_id", got["error"])


if __name__ == "__main__":
    unittest.main()
