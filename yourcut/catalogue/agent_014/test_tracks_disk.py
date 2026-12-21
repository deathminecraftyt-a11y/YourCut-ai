import unittest

from yourcut.catalogue.agent_014.tracks_disk import (
    MAX_TRACKS_PER_KIND, TrackError, TrackRegistry, disk_usage)


class TracksTest(unittest.TestCase):
    def test_multitrack_all_kinds(self):
        r = TrackRegistry()
        for i, kind in enumerate(
                ("video", "audio", "image", "text", "subtitle", "effect",
                 "adjustment")):
            r.add_track(f"T{i}", kind)
        r.add_track("V2", "video")
        r.add_track("A2", "audio")
        s = r.summary()
        self.assertEqual(s["total"], 9)
        self.assertEqual(s["by_kind"]["video"], 2)
        self.assertEqual(s["by_kind"]["subtitle"], 1)

    def test_rejects_bad_id_kind_duplicate(self):
        r = TrackRegistry()
        r.add_track("V1", "video")
        for args in (("../x", "video"), ("V2", "hologramme"), ("V1", "audio")):
            with self.assertRaises(TrackError):
                r.add_track(*args)

    def test_cap_999_not_unlimited(self):
        r = TrackRegistry()
        for i in range(MAX_TRACKS_PER_KIND):
            r.add_track(f"V{i}", "video")
        with self.assertRaises(TrackError):
            r.add_track("V9999", "video")
        r.add_track("A1", "audio")  # plafond par type, pas global


class DiskUsageTest(unittest.TestCase):
    def test_aggregate_by_kind_and_offline(self):
        out = disk_usage([
            {"asset_id": "a1", "kind": "video", "size_bytes": 1 << 30},
            {"asset_id": "a2", "kind": "audio", "size_bytes": 1 << 20},
            {"asset_id": "a3", "kind": "image", "size_bytes": None},
        ], quota_bytes=2 << 30)
        self.assertEqual(out["total_bytes"], (1 << 30) + (1 << 20))
        self.assertEqual(out["by_kind_bytes"]["video"], 1 << 30)
        self.assertEqual(out["assets_offline"], 1)
        self.assertFalse(out["over_quota"])
        self.assertIn("Gio", out["human"])

    def test_rejects_path_like_id_and_bad_size(self):
        for assets in (
                [{"asset_id": "/etc/passwd", "kind": "video",
                  "size_bytes": 1}],
                [{"asset_id": "a1", "kind": "video", "size_bytes": -1}],
                [{"asset_id": "a1", "kind": "video", "size_bytes": True}]):
            with self.assertRaises(TrackError):
                disk_usage(assets)


if __name__ == "__main__":
    unittest.main()
