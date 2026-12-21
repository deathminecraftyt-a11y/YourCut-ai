import unittest
from .timeline_view import (vertical_scroll, fit_timeline, thumbnail_plan, waveform_peaks,
                           format_timecode, clip_info, detect_gaps, plan_close_gaps)
CLIPS=[{"clip_id":"c1","asset_id":"a1","track_id":"V1","start_s":0,"duration_s":2},
       {"clip_id":"c2","asset_id":"a2","track_id":"V1","start_s":3.5,"duration_s":1},
       {"clip_id":"c3","asset_id":"a3","track_id":"A1","start_s":0,"duration_s":4}]
class T(unittest.TestCase):
    def test_scroll_clamped(self):
        r=vertical_scroll([40,40,40],50,offset_px=0,delta_px=999)
        self.assertEqual(r["offset_px"],70); self.assertEqual(r["visible_track_indexes"],[1,2])
        self.assertFalse(vertical_scroll([10],50)["can_scroll"])
    def test_fit(self):
        r=fit_timeline(60,632); self.assertAlmostEqual(r["px_per_second"],10); self.assertTrue(r["fits_entirely"])
    def test_thumbnails(self):
        r=thumbnail_plan("a1",10,4,50,tile_w_px=100); self.assertEqual(r["tile_count"],2)
        self.assertEqual(r["source_times_s"],[11.0,13.0])
    def test_waveform(self):
        r=waveform_peaks([0.1,-0.5,0.9,-0.2],2)
        self.assertEqual(r["buckets"],[{"min":-0.5,"max":0.1},{"min":-0.2,"max":0.9}]); self.assertEqual(r["peak"],0.9)
    def test_timecode(self):
        self.assertEqual(format_timecode(3661.5,25),"01:01:01:13")  # arrondi frame .5*25=12.5->12 (banker)
        self.assertEqual(format_timecode(0),"00:00:00:00")
    def test_clip_info(self):
        r=clip_info({**CLIPS[1],"fps":25}); self.assertEqual(r["end_s"],4.5); self.assertEqual(r["start_timecode"],"00:00:03:13")
    def test_gaps_and_plan(self):
        d=detect_gaps(CLIPS); self.assertEqual(d["gap_count"],1); self.assertAlmostEqual(d["total_gap_s"],1.5)
        p=plan_close_gaps(CLIPS); self.assertTrue(p["requires_approval"])
        self.assertEqual(p["moves"],[{"clip_id":"c2","track_id":"V1","from_start_s":3.5,"to_start_s":2.0,"shift_s":1.5}])
    def test_overlap_refused(self):
        bad=[CLIPS[0],{"clip_id":"x","asset_id":"a9","track_id":"V1","start_s":1,"duration_s":2}]
        self.assertEqual(len(detect_gaps(bad)["overlaps"]),1)
        with self.assertRaises(ValueError): plan_close_gaps(bad)
    def test_invalid(self):
        with self.assertRaises(ValueError): fit_timeline(0,800)
        with self.assertRaises(ValueError): thumbnail_plan("",0,1,10)
if __name__=="__main__": unittest.main(verbosity=2)
