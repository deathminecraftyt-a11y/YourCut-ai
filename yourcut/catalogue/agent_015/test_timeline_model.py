import unittest
from .timeline_model import Clip, Track, Sequence, validate_project, magnetic_close_gaps, snap_tick, flatten_nested

def seq(sid="s1", w=1920, h=1080, mode="classic", tracks=None):
    return Sequence(sid, w, h, mode=mode, tracks=tracks or [Track("v1", "video", [Clip("c1", "asset_a", 0, 100)])])

class TestAgent015(unittest.TestCase):
    def test_mask_and_composition_tracks_need_target(self):
        with self.assertRaises(ValueError): Track("m1", "mask")
        s = seq(tracks=[Track("v1", "video"), Track("m1", "mask", [], "v1"),
                        Track("k1", "composition", [], "v1")])
        self.assertEqual([t.kind for t in s.tracks], ["video", "mask", "composition"])
    def test_magnetic_close_gaps_and_snap(self):
        t = Track("v1", "video", [Clip("a", "asset_a", 50, 100), Clip("b", "asset_b", 300, 50)])
        closed = magnetic_close_gaps(t)
        self.assertEqual([(c.clip_id, c.start_ticks) for c in closed.clips], [("a", 0), ("b", 100)])
        self.assertEqual(snap_tick(97, [0, 100, 200], 5), 100)
        self.assertEqual(snap_tick(80, [0, 100], 5), 80)
    def test_classic_multilayer_overlap_rejected_per_track(self):
        with self.assertRaises(ValueError):
            Track("v1", "video", [Clip("a", "asset_a", 0, 100), Clip("b", "asset_b", 50, 100)])
        s = seq(tracks=[Track("v1", "video", [Clip("a", "asset_a", 0, 100)]),
                        Track("v2", "video", [Clip("b", "asset_b", 0, 100)])])  # overlap across layers OK
        self.assertEqual(len(s.tracks), 2)
    def test_multiple_sequences_different_resolutions_nested(self):
        inner = seq("inner", 1080, 1920)
        outer = seq("outer", 1920, 1080, tracks=[Track("v1", "video",
                    [Clip("n1", None, 200, 100, nested_sequence_id="inner")])])
        info = validate_project([outer, inner])
        self.assertEqual(info, {"sequence_count": 2, "resolutions": [(1080, 1920), (1920, 1080)], "nested_refs": 1})
        flat = flatten_nested([outer, inner], "outer")
        self.assertEqual(flat[0]["asset_id"], "asset_a"); self.assertEqual(flat[0]["start_ticks"], 200)
    def test_nested_cycle_and_unknown_rejected(self):
        a = seq("a", tracks=[Track("v1", "video", [Clip("x", None, 0, 10, nested_sequence_id="b")])])
        b = seq("b", tracks=[Track("v1", "video", [Clip("y", None, 0, 10, nested_sequence_id="a")])])
        with self.assertRaises(ValueError): validate_project([a, b])
        with self.assertRaises(ValueError): validate_project([a])

if __name__ == "__main__":
    unittest.main()
