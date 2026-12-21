import unittest
from yourcut.catalogue.agent_102.publish_plan import (
    PLATFORMS, gate_publication, plan_automated_export, validate_publish_target)


class TestAgent102(unittest.TestCase):
    def test_plan_never_auto_publishes(self):
        r = plan_automated_export("proj-1", ["youtube", "tiktok", "youtube"],
                                  trigger="scheduled")
        self.assertEqual(r["job_count"], 2)
        for j in r["jobs"]:
            self.assertFalse(j["auto_publish"])
            self.assertTrue(j["manual_validation_required"] and j["qa_required"])
            self.assertEqual(j["steps"], ["render", "qa", "publish_preview"])

    def test_plan_missing_preset_blocked_and_bad_input(self):
        r = plan_automated_export("proj-1", ["facebook_reels"])
        self.assertEqual(r["jobs"][0]["blocked_reason"], "preset_manquant")
        for bad in (lambda: plan_automated_export("../x", ["youtube"]),
                    lambda: plan_automated_export("proj-1", ["myspace"]),
                    lambda: plan_automated_export("proj-1", ["youtube"], "always")):
            with self.assertRaises(ValueError):
                bad()

    def test_validate_ok_and_aspect(self):
        ok = validate_publish_target("youtube_shorts", width=1080, height=1920,
                                     duration_s=30, title="T", account="Nlox")
        self.assertTrue(ok["ok"] and ok["preset_id"] == "yourcut-shorts")
        bad = validate_publish_target("tiktok", width=1920, height=1080,
                                      duration_s=30, title="T", account="Nlox")
        self.assertFalse(bad["ok"])

    def test_validate_missing_preset_and_secret_rejected(self):
        r = validate_publish_target("instagram", width=1080, height=1350,
                                    duration_s=30, title="T", account="Nlox")
        self.assertFalse(r["ok"])
        self.assertTrue(any("preset_manquant" in e for e in r["errors"]))
        with self.assertRaises(ValueError):
            validate_publish_target("youtube", width=1920, height=1080,
                                    duration_s=30, title="T", account="Nlox",
                                    extra={"access_token": "x"})

    def test_gate_requires_qa_and_exact_approved_hash(self):
        self.assertTrue(gate_publication(plan_hash="h", approved_hash="h",
                                         qa_ok=True)["ready_to_publish"])
        for kw in (dict(plan_hash="h", approved_hash=None, qa_ok=True),
                   dict(plan_hash="h", approved_hash="autre", qa_ok=True),
                   dict(plan_hash="h", approved_hash="h", qa_ok=False),
                   dict(plan_hash="h", approved_hash="h", qa_ok=True,
                        already_published=True)):
            self.assertFalse(gate_publication(**kw)["ready_to_publish"])

    def test_platforms_cover_slice(self):
        self.assertEqual(set(PLATFORMS), {"youtube", "youtube_shorts", "tiktok",
                         "instagram", "instagram_reels", "facebook",
                         "facebook_reels"})


if __name__ == "__main__":
    unittest.main()
