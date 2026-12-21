import unittest

from yourcut.catalogue.agent_009.media_import_logic import (
    classify_drop, compatibility, detect_missing, metadata_summary,
    plan_batch_import, propose_relink, thumbnail_timestamps, waveform_peaks)

H1, H2 = "a" * 64, "b" * 64


class TestMediaImportLogic(unittest.TestCase):
    def test_drop_rejects_paths_and_dupes(self):
        r = classify_drop([
            {"id": "deposit_12345678", "kind": "video", "size_bytes": 10},
            {"id": "/home/x/rush.mp4", "kind": "video", "size_bytes": 10},
            {"id": "deposit_12345678", "kind": "video", "size_bytes": 10},
            {"id": "deposit_87654321", "kind": "exe", "size_bytes": 10}])
        self.assertEqual(len(r["accepted"]), 1)
        self.assertEqual(r["total_bytes"], 10)
        self.assertEqual(len(r["rejected"]), 3)

    def test_batch_dedupe_quota_cap(self):
        r = plan_batch_import([
            {"id": "deposit_11111111", "sha256": H1, "size_bytes": 60},
            {"id": "deposit_22222222", "sha256": H1, "size_bytes": 60},
            {"id": "deposit_33333333", "sha256": H2, "size_bytes": 60}],
            quota_bytes=100)
        self.assertEqual([d["decision"] for d in r["decisions"]],
                         ["import", "dedupe", "reject"])
        self.assertEqual(r["import_count"], 1)

    def test_missing_offline(self):
        r = detect_missing(["asset_11111111", "asset_22222222", "asset_33333333"],
                           {"asset_11111111": "online",
                            "asset_22222222": "offline"})
        self.assertEqual(r["missing"], ["asset_33333333"])
        self.assertEqual(r["offline"], ["asset_22222222"])
        self.assertFalse(r["healthy"])

    def test_relink_hash_auto_ambiguous_never(self):
        cands = [{"id": "deposit_11111111", "sha256": H1,
                  "display_name": "a.mp4", "size_bytes": 5},
                 {"id": "deposit_22222222", "sha256": H2,
                  "display_name": "b.mp4", "size_bytes": 5},
                 {"id": "deposit_33333333", "sha256": "c" * 64,
                  "display_name": "b.mp4", "size_bytes": 5}]
        r = propose_relink([
            {"asset_id": "asset_11111111", "sha256": H1},
            {"asset_id": "asset_22222222", "display_name": "b.mp4",
             "size_bytes": 5},
            {"asset_id": "asset_33333333", "display_name": "z.mp4",
             "size_bytes": 9}], cands)
        self.assertTrue(r[0]["auto"])
        self.assertEqual(r[1]["confidence"], "ambigu")
        self.assertFalse(r[1]["auto"])
        self.assertEqual(r[2]["confidence"], "aucun")

    def test_compatibility(self):
        self.assertEqual(compatibility("video", "mp4")["decision"], "native")
        self.assertEqual(compatibility("video", "mkv")["decision"], "convert")
        self.assertEqual(compatibility("video", "exe")["decision"], "reject")
        self.assertEqual(compatibility("video", "xyz")["decision"], "proxy")

    def test_thumbnails(self):
        self.assertEqual(thumbnail_timestamps(10), [5.0])
        ts = thumbnail_timestamps(100, 3)
        self.assertEqual(ts, [5.0, 50.0, 95.0])
        with self.assertRaises(ValueError):
            thumbnail_timestamps(0)

    def test_waveform(self):
        r = waveform_peaks([0.0, 0.5, -0.5, 1.0], buckets=2)
        self.assertEqual(r["peaks"][0]["max"], 0.5)
        self.assertEqual(r["peaks"][1]["min"], -0.5)
        self.assertEqual(r["peak_dbfs"], 0.0)
        self.assertIsNone(waveform_peaks([0.0, 0.0])["peak_dbfs"])
        with self.assertRaises(ValueError):
            waveform_peaks([])

    def test_metadata_allowlist_no_path(self):
        r = metadata_summary({"kind": "video", "codec": "h264",
                              "path": "/secret/rush.mp4", "sha256": H1,
                              "duration_s": 12.5})
        self.assertNotIn("path", r)
        self.assertEqual(r["probe_status"], "stored")
        self.assertEqual(metadata_summary({})["probe_status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
