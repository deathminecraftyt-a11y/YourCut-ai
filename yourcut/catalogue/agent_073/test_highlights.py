import unittest
from yourcut.catalogue.agent_073.highlights import (
    Segment, extract_highlights, vertical_plan, reframe_track)

SEGS=[Segment(0,10,.2,.2,.1,.8),Segment(12,30,.9,.9,.8,0.),
      Segment(32,50,.8,.7,.6,.1),Segment(33,45,1,1,1,0.),Segment(60,61,1,1,1,0.)]

class T(unittest.TestCase):
    def test_highlights_ranked_non_overlapping(self):
        r=extract_highlights("asset-1",SEGS,max_clips=2)
        self.assertEqual(r["status"],"pending_approval")
        self.assertEqual([(h["start_s"],h["end_s"]) for h in r["highlights"]],
                         [(12,30),(33,45)])  # 32-50 overlaps winner 33-45, dropped
    def test_asset_id_only(self):
        with self.assertRaises(ValueError): extract_highlights("../etc/passwd",SEGS)
    def test_vertical_plans(self):
        h={"start_s":12,"end_s":30}
        for p,preset in [("shorts","yourcut-shorts"),("reels","yourcut-reels"),
                         ("tiktok","yourcut-tiktok")]:
            plan=vertical_plan("asset-1",p,h)
            self.assertEqual((plan["preset_id"],plan["width"],plan["height"]),
                             (preset,1080,1920))
        with self.assertRaises(ValueError):
            vertical_plan("asset-1","shorts",{"start_s":0,"end_s":999})
        with self.assertRaises(ValueError): vertical_plan("asset-1","vimeo",h)
    def test_reframe_follows_and_clamps(self):
        track=reframe_track(1920,1080,[(0,0.05,0.5),(1,0.5,0.5),(2,0.98,0.5)],
                            smoothing=1.0)
        self.assertEqual(track[0]["x"],0.0)
        self.assertAlmostEqual(track[1]["width"],607.5)
        self.assertAlmostEqual(track[2]["x"],1920-607.5)
        self.assertTrue(all(0<=k["x"]<=1920-k["width"] for k in track))
    def test_reframe_smoothing_damps_jump(self):
        track=reframe_track(1920,1080,[(0,0.5,0.5),(1,1.0,0.5)],smoothing=0.2)
        self.assertLess(track[1]["x"],1920-607.5)
if __name__=="__main__": unittest.main()
