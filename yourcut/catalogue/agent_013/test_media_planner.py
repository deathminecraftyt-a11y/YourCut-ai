import unittest

from .media_planner import (classify_usage, plan_collect, plan_direct_audio,
                           plan_proxy_toggle, plan_temp_cleanup)

ASSETS = [
    {"asset_id": "clip1", "kind": "video", "size_bytes": 1000, "hash": "h1"},
    {"asset_id": "clip1_proxy", "kind": "video", "size_bytes": 100,
     "proxy_of": "clip1", "hash": "hp"},
    {"asset_id": "clip2", "kind": "video", "size_bytes": 1000, "hash": "h1"},
    {"asset_id": "voice1", "kind": "audio", "size_bytes": 50,
     "duration_s": 12.5},
    {"asset_id": "lost1", "kind": "video", "size_bytes": 10, "online": False},
    {"asset_id": "tmp_old", "kind": "other", "size_bytes": 300,
     "temporary": True, "age_days": 30},
    {"asset_id": "tmp_new", "kind": "other", "size_bytes": 20,
     "temporary": True, "age_days": 1},
    {"asset_id": "tmp_used", "kind": "other", "size_bytes": 40,
     "temporary": True, "age_days": 30},
]
REFS = ["clip1", "voice1", "lost1", "tmp_used", "ghost1"]


class PlannerTests(unittest.TestCase):
    def test_usage(self):
        r = classify_usage(ASSETS, REFS)
        self.assertEqual(r["used"], ["clip1", "lost1", "tmp_used", "voice1"])
        self.assertIn("clip2", r["unused"])
        self.assertEqual(r["offline_used"], ["lost1"])
        self.assertEqual(r["unknown_references"], ["ghost1"])

    def test_proxy_toggle_and_back_to_original(self):
        p = plan_proxy_toggle(ASSETS, "proxy")
        clip1 = [c for c in p["choices"] if c["asset_id"] == "clip1"][0]
        self.assertEqual(clip1["effective_asset_id"], "clip1_proxy")
        self.assertFalse(p["export_safe"])
        o = plan_proxy_toggle(ASSETS, "original")
        self.assertTrue(all(c["source"] == "original" for c in o["choices"]))
        self.assertTrue(o["export_safe"])
        self.assertIn("original_offline:lost1", o["warnings"])

    def test_temp_cleanup_dry_run_only(self):
        r = plan_temp_cleanup(ASSETS, REFS, min_age_days=7)
        self.assertTrue(r["dry_run"])
        self.assertEqual(r["candidates"], ["tmp_old"])
        self.assertEqual(r["reclaimable_bytes"], 300)
        reasons = {k["asset_id"]: k["reason"] for k in r["kept"]}
        self.assertEqual(reasons, {"tmp_new": "too_recent",
                                   "tmp_used": "referenced"})

    def test_collect_dedupes_and_blocks_offline(self):
        r = plan_collect(ASSETS, REFS, mode="collect")
        self.assertFalse(r["ready"])
        self.assertEqual(r["blockers_offline"], ["lost1"])
        ids = [m["asset_id"] for m in r["manifest"]]
        self.assertNotIn("clip2", ids)       # inutilisé exclu
        self.assertNotIn("clip1_proxy", ids)  # proxies exclus par défaut
        r2 = plan_collect(ASSETS, ["clip1", "clip2"], mode="consolidate",
                          handles_frames=12)
        self.assertEqual(r2["handles_frames"], 12)
        self.assertEqual(r2["duplicates"],
                         [{"asset_id": "clip2", "duplicate_of": "clip1"}])

    def test_direct_audio_plan(self):
        r = plan_direct_audio(ASSETS[3], start_s=2, end_s=5, loop=True)
        self.assertEqual((r["start_s"], r["end_s"], r["loop"]), (2.0, 5.0, True))
        with self.assertRaises(ValueError):
            plan_direct_audio(ASSETS[0])          # pas audio
        with self.assertRaises(ValueError):
            plan_direct_audio(ASSETS[3], end_s=99)  # hors durée

    def test_rejects_paths_and_bad_ids(self):
        with self.assertRaises(ValueError):
            classify_usage([{"asset_id": "x", "path": "/etc/passwd"}], [])
        with self.assertRaises(ValueError):
            classify_usage([{"asset_id": "../evil"}], [])


if __name__ == "__main__":
    unittest.main()
