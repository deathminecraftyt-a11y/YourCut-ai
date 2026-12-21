import unittest
from .timeline_ops import Clip, SequenceRate, drop_place, move_clip, split_clip, trim_clip

C = Clip("c1", "a1", "V1", 1000, 4000, 500, 10000)
class T(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(SequenceRate(30000, 1001).ms_to_frame(1001), 30)
        self.assertEqual(SequenceRate(25).frame_to_ms(25), 1000)
        self.assertEqual(SequenceRate(24).convert_ms(1000, SequenceRate(30)), 1000)
        with self.assertRaises(ValueError): SequenceRate(0)
        with self.assertRaises(ValueError): SequenceRate(240)
    def test_drop_snap_overlap(self):
        cand, inv = drop_place([C], clip_id="c2", asset_id="a2", track_id="V1",
                               start_ms=5024, duration_ms=1000, snap_ms=40)
        self.assertEqual(cand.start_ms, 5040); self.assertEqual(inv["op"], "clip.remove")
        with self.assertRaises(ValueError):
            drop_place([C], clip_id="c3", asset_id="../x", track_id="V1", start_ms=9000, duration_ms=10)
        with self.assertRaises(ValueError):
            drop_place([C], clip_id="c3", asset_id="a3", track_id="V1", start_ms=2000, duration_ms=10)
    def test_move(self):
        cand, inv = move_clip([C], C, track_id="V2", start_ms=0)
        self.assertEqual((cand.track_id, inv["start_ms"]), ("V2", 1000))
    def test_split(self):
        (l, r), _ = split_clip(C, at_ms=3000, new_clip_id="c2")
        self.assertEqual((l.duration_ms, r.start_ms, r.source_in_ms), (2000, 3000, 2500))
        with self.assertRaises(ValueError): split_clip(C, at_ms=1000, new_clip_id="c2")
    def test_trim_shorten_extend_bounds(self):
        cand, _ = trim_clip([C], C, duration_ms=2000); self.assertEqual(cand.duration_ms, 2000)
        cand, _ = trim_clip([C], C, duration_ms=9000); self.assertEqual(cand.end_ms, 10000)
        with self.assertRaises(ValueError): trim_clip([C], C, duration_ms=9600)  # > source
        cand, _ = trim_clip([C], C, start_ms=1500)  # rogner la tete
        self.assertEqual((cand.source_in_ms, cand.duration_ms), (1000, 3500))
        with self.assertRaises(ValueError): trim_clip([C], C, start_ms=0)  # avant source
        unknown = Clip("c9", "a9", "V1", 0, 1000)
        with self.assertRaises(ValueError): trim_clip([unknown], unknown, duration_ms=2000)
if __name__ == "__main__":
    unittest.main()
