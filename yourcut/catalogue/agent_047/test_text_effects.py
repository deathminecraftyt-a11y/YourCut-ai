import unittest
from .text_effects import (stroke_plan,shadow_plan,reflection_plan,glow_plan,warp_plan,
    curved_layout,path_layout,stagger_schedule)
class T(unittest.TestCase):
    def test_stroke_shadow_glow_reflection(self):
        self.assertEqual(stroke_plan(3,"#000000")["position"],"outside")
        self.assertEqual(shadow_plan()["effect"],"drop_shadow")
        self.assertEqual(glow_plan()["color"],"#3B82F6")
        self.assertEqual(reflection_plan()["flip"],"vertical")
        with self.assertRaises(ValueError): stroke_plan(3,"red")
        with self.assertRaises(ValueError): glow_plan(radius_px=999)
    def test_warp(self):
        g=warp_plan("ABC","arc",0.5)["glyphs"]; self.assertLess(g[1]["dy_em"],g[0]["dy_em"])
        self.assertEqual(warp_plan("AB","skew",0.5)["glyphs"][0]["skew_deg"],15.0)
    def test_curved(self):
        g=curved_layout("AB",radius_px=100,advance_px=10)["glyphs"]
        self.assertAlmostEqual(g[0]["y"],-100.0); self.assertNotEqual(g[0]["x"],g[1]["x"])
    def test_path(self):
        r=path_layout("ABC",[(0,0),(100,0),(100,100)],advance_px=60)
        self.assertEqual(r["path_length_px"],200.0); self.assertEqual(r["glyphs"][2]["rotation_deg"],90.0)
        self.assertTrue(path_layout("ABCD",[(0,0),(10,0)],advance_px=60)["glyphs"][3]["clamped"])
    def test_stagger(self):
        w=stagger_schedule("un deux trois","word",step_s=0.1,duration_s=0.2)
        self.assertEqual(len(w["items"]),3); self.assertAlmostEqual(w["total_end_s"],0.4)
        l=stagger_schedule("abc","letter",step_s=0.05)
        self.assertEqual([i["token"] for i in l["items"]],["a","b","c"])
        with self.assertRaises(ValueError): stagger_schedule("x","syllable")
if __name__=="__main__": unittest.main()
