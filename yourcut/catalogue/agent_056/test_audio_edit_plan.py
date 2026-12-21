import unittest
from .audio_edit_plan import *
C = Clip("c1", "asset1", "A1", 2.0, 0.5, 4.0)
class T(unittest.TestCase):
    def test_split(self):
        a, b = split_clip(C, 4.0, "c2"); self.assertEqual((a.duration_s, b.start_s, b.source_in_s), (2.0, 4.0, 2.5))
        with self.assertRaises(ValueError): split_clip(C, 9.0, "x")
    def test_move_trim(self):
        self.assertEqual(move_clip(C, "A2", 1.0).track_id, "A2")
        t = trim_clip(C, 1.0, 1.0); self.assertEqual((t.start_s, t.source_in_s, t.duration_s), (3.0, 1.5, 2.0))
    def test_merge_separate(self):
        p = merge_tracks_plan([C, Clip("c2", "a2", "A2", 3.0, 0, 2.0)], "A3")
        self.assertEqual(p["mode"], "mix_bounce"); self.assertEqual(p["overlaps"], [("c1", "c2")])
        self.assertEqual(len(separate_track_plan("A1", 2)["outputs"]), 2)
        self.assertEqual(separate_track_plan("A1", 2, "stems")["requires"], "separate_engine_model")
    def test_sync_waveform_multitrack(self):
        ref = [0, 0, 1, 0, 0, 0]; tgt = [1, 0, 0]
        self.assertAlmostEqual(sync_offset_s(ref, tgt, 1), 2.0)
        self.assertEqual(waveform_peaks([-1, 1, -0.5, 0.5], 2), [{"min": -1, "max": 1}, {"min": -0.5, "max": 0.5}])
        self.assertEqual(multitrack_summary([C, move_clip(C, "A2", 0)])["track_count"], 2)
if __name__ == "__main__": unittest.main()
