import unittest
from yourcut.catalogue.agent_099.export_plan import (
    RenderQueue, plan_batch, validate_export_settings)

class Settings(unittest.TestCase):
    def test_defaults_sdr_48k_8bit_sidecar(self):
        s = validate_export_settings(metadata={"title": "Demo", "language": "fr-BE"})
        self.assertEqual((s["sample_rate_hz"], s["pix_fmt"]), (48000, "yuv420p"))
        self.assertFalse(s["subtitle_burned"]); self.assertTrue(s["engine_wired"])
        self.assertIn("title=Demo", s["ffmpeg_args"])
    def test_audio_freq_and_depth(self):
        s = validate_export_settings(sample_rate_hz=96000, color_depth_bits=10)
        self.assertEqual(s["ffmpeg_args"][:4], ["-ar", "96000", "-pix_fmt", "yuv420p10le"])
        with self.assertRaises(ValueError): validate_export_settings(sample_rate_hz=12345)
        with self.assertRaises(ValueError): validate_export_settings(color_depth_bits=9)
    def test_hdr_requires_10bit_and_codec(self):
        with self.assertRaises(ValueError):
            validate_export_settings(hdr_mode="hdr10", color_depth_bits=8, video_codec="hevc")
        with self.assertRaises(ValueError):
            validate_export_settings(hdr_mode="hdr10", color_depth_bits=10, video_codec="h264")
        s = validate_export_settings(hdr_mode="hlg", color_depth_bits=10, video_codec="hevc")
        self.assertIn("arib-std-b67", s["ffmpeg_args"]); self.assertFalse(s["engine_wired"])
        with self.assertRaises(ValueError): validate_export_settings(hdr_mode="dolby_vision")
    def test_metadata_allowlist(self):
        for bad in ({"path": "/etc/passwd"}, {"title": "a\nb"}, {"language": "francais"},
                    {"title": "x" * 501}):
            with self.assertRaises(ValueError): validate_export_settings(metadata=bad)

class BatchQueue(unittest.TestCase):
    def test_multi_project_sequence_batch_dedup(self):
        p = plan_batch([{"project_id": "proj-a", "sequence_ids": ["seq-1", "seq-1", "seq-2"]},
                        {"project_id": "proj-b", "sequence_ids": ["seq-1"]}],
                       ["preset-yt", "preset-yt"], background=True)
        self.assertEqual((p["job_count"], p["project_count"], p["sequence_count"]), (3, 2, 3))
        self.assertTrue(all(j["background"] and j["approval_required"] for j in p["jobs"]))
        self.assertEqual(p, plan_batch([{"project_id": "proj-a", "sequence_ids": ["seq-1", "seq-2"]},
                                        {"project_id": "proj-b", "sequence_ids": ["seq-1"]}],
                                       ["preset-yt"], background=True))  # deterministe
    def test_batch_guards(self):
        with self.assertRaises(ValueError): plan_batch([], ["preset-yt"])
        with self.assertRaises(ValueError):
            plan_batch([{"project_id": "../evil", "sequence_ids": ["seq-1"]}], ["preset-yt"])
        with self.assertRaises(ValueError):
            plan_batch([{"project_id": "proj-a", "sequence_ids": [f"seq-{i}" for i in range(65)]}],
                       ["preset-yt"])
    def test_queue_priority_fifo_idempotent_transitions(self):
        lo = plan_batch([{"project_id": "proj-a", "sequence_ids": ["seq-1"]}], ["preset-yt"], priority=0)["jobs"]
        hi = plan_batch([{"project_id": "proj-b", "sequence_ids": ["seq-1"]}], ["preset-yt"], priority=5, background=True)["jobs"]
        q = RenderQueue(); q.enqueue(lo); q.enqueue(hi); q.enqueue(hi)
        self.assertEqual(len(q.ordered()), 2)
        self.assertEqual(q.next_queued()["project_id"], "proj-b")  # priorite d'abord
        jid = hi[0]["job_id"]
        q.transition(jid, "running"); q.transition(jid, "succeeded")
        with self.assertRaises(ValueError): q.transition(jid, "queued")
        with self.assertRaises(ValueError): q.transition(lo[0]["job_id"], "succeeded")
        q.transition(lo[0]["job_id"], "cancelled"); q.transition(lo[0]["job_id"], "queued")
        self.assertEqual(q.next_queued()["project_id"], "proj-a")

if __name__ == "__main__":
    unittest.main()
