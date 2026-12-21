import unittest

from yourcut.catalogue.agent_018.timeline_ops import (
    TrackState, assert_editable, format_timecode, included_in_export,
    link_clips, linked_partners, move_linked, parse_timecode, set_track,
    snap_start, sync_by_timecode, sync_offset_ms, unlink_clips,
    visible_in_timeline,
)


class TestSnap(unittest.TestCase):
    def test_snap_start_edge(self):
        self.assertEqual(snap_start(1020, 500, [1000, 3000], 50), (1000, 1000))

    def test_snap_end_edge(self):
        # fin 1480 -> cible 1500 => start 1000
        self.assertEqual(snap_start(980, 500, [1500], 50), (1000, 1500))

    def test_outside_threshold_and_disabled(self):
        self.assertEqual(snap_start(1100, 500, [1000], 50), (1100, None))
        self.assertEqual(snap_start(1020, 500, [1000], 50, enabled=False), (1020, None))

    def test_never_negative_and_validation(self):
        self.assertEqual(snap_start(10, 500, [0], 50), (0, 0))
        with self.assertRaises(ValueError):
            snap_start(-1, 500, [0], 50)
        with self.assertRaises(ValueError):
            snap_start(0, 0, [0], 50)


class TestTracks(unittest.TestCase):
    def test_lock_blocks_edit(self):
        t = set_track(TrackState("V1"), locked=True)
        with self.assertRaises(PermissionError):
            assert_editable(t)
        assert_editable(TrackState("V1"))

    def test_disable_vs_hide(self):
        off = set_track(TrackState("A1"), enabled=False)
        hid = set_track(TrackState("V2"), hidden=True)
        self.assertFalse(included_in_export(off))
        self.assertTrue(included_in_export(hid))       # masquée != désactivée
        self.assertFalse(visible_in_timeline(hid))
        self.assertTrue(visible_in_timeline(off))

    def test_validation(self):
        with self.assertRaises(ValueError):
            TrackState("../evil")
        with self.assertRaises(ValueError):
            set_track(TrackState("V1"), volume=3)


class TestLink(unittest.TestCase):
    def test_link_unlink_partners(self):
        g = link_clips({}, ["v1", "a1"])
        self.assertEqual(linked_partners(g, "v1"), ["a1"])
        self.assertEqual(unlink_clips(g, ["a1"]), {})
        with self.assertRaises(ValueError):
            link_clips({}, ["v1", "v1"])

    def test_move_linked_keeps_sync(self):
        g = link_clips({}, ["v1", "a1"])
        pos = move_linked({"v1": 1000, "a1": 1000, "x": 0}, g, "v1", 2500)
        self.assertEqual(pos, {"v1": 2500, "a1": 2500, "x": 0})
        with self.assertRaises(ValueError):
            move_linked({"v1": 1000, "a1": 1000}, g, "v1", -5)


class TestSync(unittest.TestCase):
    def test_offset(self):
        self.assertEqual(sync_offset_ms(1000, 800), 200)
        self.assertEqual(sync_offset_ms(1000, 800, reference_offset_ms=40), 240)

    def test_timecode_roundtrip(self):
        f = parse_timecode("01:02:03:12", 25)
        self.assertEqual(format_timecode(f, 25), "01:02:03:12")
        with self.assertRaises(ValueError):
            parse_timecode("00:00:00:25", 25)
        with self.assertRaises(ValueError):
            parse_timecode("1:2:3:4", 25)

    def test_sync_by_timecode(self):
        self.assertEqual(sync_by_timecode("00:00:10:00", "00:00:09:12", 24), 12)
        self.assertEqual(
            sync_by_timecode("02:00:00:00", "05:00:00:00", 25, ignore_hours=True), 0)


if __name__ == "__main__":
    unittest.main()
