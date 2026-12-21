import unittest
from .broadcast_media import (validate_media_tier, plan_tier_switch,
    plan_aaf_conform, build_archive_manifest, verify_archive,
    validate_support, validate_metadata)

SHA = "a" * 64; SHA2 = "b" * 64
ORIG = {"asset_id": "clip1", "tier": "original", "sha256": SHA, "width": 3840, "height": 2160}
PROXY = {"asset_id": "clip1_px", "tier": "proxy", "sha256": SHA2, "width": 960,
         "height": 540, "derived_from": "clip1"}
HIRES = {"asset_id": "clip1_hi", "tier": "hires", "sha256": "c" * 64, "width": 7680,
         "height": 4320, "derived_from": "clip1"}

class Tiers(unittest.TestCase):
    def test_proxy_and_export_never_proxy(self):
        a = [ORIG, PROXY, HIRES]
        self.assertEqual(plan_tier_switch(a, "proxy")["rows"][0]["effective_tier"], "proxy")
        self.assertEqual(plan_tier_switch(a, "export")["rows"][0]["effective_tier"], "hires")
        self.assertEqual(plan_tier_switch([ORIG, PROXY], "export")["rows"][0]["effective_tier"], "original")
    def test_missing_proxy_warns_and_bad_tier(self):
        self.assertIn("no_proxy_online:clip1", plan_tier_switch([ORIG], "proxy")["warnings"])
        with self.assertRaises(ValueError): validate_media_tier({**ORIG, "tier": "master"})
        with self.assertRaises(ValueError): validate_media_tier({**PROXY, "derived_from": None})
        with self.assertRaises(ValueError): validate_media_tier({**ORIG, "path": "/x"})

class Conform(unittest.TestCase):
    ORIGINALS = [{"asset_id": "o1", "sha256": SHA, "tape_name": "A001",
                  "start_tc": "01:00:00:00", "duration_frames": 2500, "name": "take1"}]
    def test_matched_with_handles(self):
        r = plan_aaf_conform([{"clip_id": "c1", "tape_name": "A001",
            "source_tc": "01:00:10:00", "duration_frames": 125}],
            self.ORIGINALS, fps=25, handles_frames=25)
        self.assertTrue(r["ready"]); self.assertEqual(r["rows"][0]["offset_frames"], 250)
    def test_missing_drift_ambiguous_distinct(self):
        clips = [{"clip_id": "m", "tape_name": "ZZZ", "source_tc": "01:00:00:00", "duration_frames": 25},
                 {"clip_id": "d", "tape_name": "A001", "source_tc": "02:00:00:00", "duration_frames": 25}]
        r = plan_aaf_conform(clips, self.ORIGINALS)
        self.assertEqual([x["status"] for x in r["rows"]], ["missing", "timecode_drift"])
        dup = self.ORIGINALS + [{**self.ORIGINALS[0], "asset_id": "o2", "sha256": SHA2}]
        r2 = plan_aaf_conform([{"clip_id": "a", "tape_name": "A001",
            "source_tc": "01:00:10:00", "duration_frames": 25}], dup)
        self.assertEqual(r2["rows"][0]["status"], "ambiguous"); self.assertFalse(r2["ready"])
    def test_bad_tc(self):
        with self.assertRaises(ValueError):
            plan_aaf_conform([{"clip_id": "x", "source_tc": "01:00:00:25",
                               "duration_frames": 1}], [], fps=25)

class ArchiveSupport(unittest.TestCase):
    def test_manifest_deterministic_and_verify(self):
        m1 = build_archive_manifest("proj1", [ORIG, PROXY])
        m2 = build_archive_manifest("proj1", [PROXY, ORIG])
        self.assertEqual(m1["manifest_sha256"], m2["manifest_sha256"])
        self.assertTrue(verify_archive(m1, {"clip1": SHA, "clip1_px": SHA2})["complete"])
        v = verify_archive(m1, {"clip1": SHA2})
        self.assertEqual(v["corrupt"], ["clip1"]); self.assertEqual(v["missing"], ["clip1_px"])
        self.assertFalse(v["complete"])
    def test_support(self):
        s = validate_support({"support_id": "lto_01", "kind": "lto_tape",
            "label": "Archive 2026", "location_code": "COFFRE_A3",
            "capacity_bytes": 18_000_000_000_000, "manifest_sha256": SHA})
        self.assertEqual(s["kind"], "lto_tape")
        with self.assertRaises(ValueError):
            validate_support({**s, "kind": "usb_stick_chez_moi"})

class Metadata(unittest.TestCase):
    def test_three_schemas(self):
        self.assertTrue(validate_metadata("production",
            {"production_title": "Doc", "client": "Client X"})["editable"])
        t = validate_metadata("technical", {"codec": "prores", "width": 3840,
            "sha256": SHA}, actor="probe")
        self.assertFalse(t["editable"])
        self.assertEqual(validate_metadata("editorial",
            {"scene": "12", "shot": "3", "rating": 5, "keywords": ["mer"]})["kind"], "editorial")
    def test_technical_readonly_and_unknown_keys(self):
        with self.assertRaises(ValueError):
            validate_metadata("technical", {"codec": "h264"}, actor="editor")
        with self.assertRaises(ValueError):
            validate_metadata("editorial", {"codec": "h264"})
        with self.assertRaises(ValueError):
            validate_metadata("production", {"path": "/secret"})

if __name__ == "__main__":
    unittest.main()
