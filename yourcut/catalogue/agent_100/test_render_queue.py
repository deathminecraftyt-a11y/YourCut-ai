import unittest

from yourcut.catalogue.agent_100.render_queue import (
    cancel_transition, estimate_eta, estimate_space, plan_partial_render,
    resume_plan, sort_queue, summarize_history, verify_final)


class TestAgent100(unittest.TestCase):
    def test_partial_zones_merge_and_align(self):
        p = plan_partial_render(60, [{"start_s": 10.01, "end_s": 20},
                                     {"start_s": 19, "end_s": 30}], fps=30)
        self.assertTrue(p["is_partial"])
        self.assertEqual(len(p["segments"]), 1)  # chevauchement fusionne
        self.assertAlmostEqual(p["render_duration_s"], 20.0, places=2)
        full = plan_partial_render(60)
        self.assertFalse(full["is_partial"])
        with self.assertRaises(ValueError):
            plan_partial_render(60, [{"start_s": 50, "end_s": 40}])
        with self.assertRaises(ValueError):
            plan_partial_render(60, [{"start_s": 0, "end_s": 61}])

    def test_resume_fingerprint_guard(self):
        plan = plan_partial_render(60, [{"start_s": 0, "end_s": 10},
                                        {"start_s": 20, "end_s": 30}])
        ok = resume_plan({"fingerprint": "abc", "completed_segments": 1},
                         plan, "abc")
        self.assertTrue(ok["can_resume"])
        self.assertEqual(len(ok["remaining_segments"]), 1)
        ko = resume_plan({"fingerprint": "xyz", "completed_segments": 1},
                         plan, "abc")
        self.assertFalse(ko["can_resume"])

    def test_cancel_transitions(self):
        self.assertEqual(cancel_transition("queued")["action"], "cancel_now")
        r = cancel_transition("running")
        self.assertEqual(r["action"], "request_cooperative_cancel")
        self.assertFalse(r["publish_partial"])
        self.assertEqual(cancel_transition("succeeded")["action"],
                         "none_terminal")
        with self.assertRaises(ValueError):
            cancel_transition("paused")

    def test_priority_aging_fifo(self):
        jobs = [{"job_id": "a", "priority": "basse", "queued_at_s": 0},
                {"job_id": "b", "priority": "haute", "queued_at_s": 100},
                {"job_id": "c", "priority": "haute", "queued_at_s": 50},
                {"job_id": "d", "priority": "urgente", "status": "running"}]
        out = sort_queue(jobs, now_s=1300)  # a vieillit: basse+2 = haute
        self.assertEqual([j["job_id"] for j in out], ["c", "b", "a"])
        self.assertEqual(out[-1]["effective_priority"], 2)

    def test_eta(self):
        self.assertIsNone(estimate_eta(0, 0)["eta_s"])
        self.assertEqual(estimate_eta(0.5, 60)["eta_s"], 60.0)
        self.assertEqual(estimate_eta(1, 60)["eta_s"], 0.0)
        self.assertEqual(estimate_eta(0.5, 999, recent_rate=0.01)["eta_s"], 50.0)

    def test_space_with_audio_and_free_check(self):
        s = estimate_space(60, video_bitrate_mbps=16, audio_bitrate_kbps=320,
                           free_bytes=10**9)
        self.assertGreater(s["estimated_bytes"], 16e6 / 8 * 60)
        self.assertTrue(s["enough_space"])
        intra = estimate_space(10, width=1920, height=1080, fps=30,
                               free_bytes=1)
        self.assertEqual(intra["basis"], "estimation_intra_pixels")
        self.assertFalse(intra["enough_space"])

    def test_history(self):
        h = summarize_history([
            {"status": "succeeded", "finished_at": "2026-12-21T10:00:00",
             "duration_s": 30},
            {"status": "failed", "finished_at": "2026-12-21T11:00:00"}])
        self.assertEqual(h["entries"][0]["status"], "failed")
        self.assertEqual(h["success_rate"], 0.5)
        self.assertEqual(h["avg_duration_s"], 30.0)

    def test_verify_final(self):
        ok = verify_final({"file_sha256": "x", "checks": [],
                           "probe": {"duration_s": 60.1}},
                          expected_duration_s=60)
        self.assertEqual(ok["verdict"], "pass")
        self.assertTrue(ok["publishable"])
        bad = verify_final({"checks": [{"code": "decode_error",
                                        "severity": "fail"}]})
        self.assertEqual(bad["verdict"], "fail")
        self.assertIn("hash_absent", bad["failures"])
        self.assertFalse(bad["publishable"])


if __name__ == "__main__":
    unittest.main()
