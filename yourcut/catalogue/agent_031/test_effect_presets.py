import unittest
from .effect_presets import plan_effect, integrate_speed, source_time_at, speed_at
class T(unittest.TestCase):
    def test_glitch_deterministic(self):
        a=plan_effect("glitch","asset_1",0,2,0.8,seed=42); b=plan_effect("glitch","asset_1",0,2,0.8,seed=42)
        self.assertEqual(a,b); self.assertEqual(len(a["params"]["slice_offsets_px"]),12); self.assertFalse(a["rendered"])
    def test_pixelate_block(self):
        self.assertEqual(plan_effect("pixelate","a1",0,1,0.5)["params"]["block_px"],36)
        with self.assertRaises(ValueError): plan_effect("mosaic","a1",0,1,block_px=999)
    def test_no_path_asset(self):
        with self.assertRaises(ValueError): plan_effect("vhs","/etc/passwd",0,1)
    def test_speed_double_halves_duration(self):
        self.assertAlmostEqual(integrate_speed([[0,2],[1,2]],10),5.0,places=3)
        p=plan_effect("speed","a1",0,10,curve=[[0,2],[1,2]]); self.assertAlmostEqual(p["params"]["output_duration_s"],5.0,places=3)
    def test_time_warp_inverse(self):
        self.assertAlmostEqual(source_time_at([[0,1],[1,1]],0.5),0.5,places=3)
        self.assertGreater(source_time_at([[0,4],[1,4]],0.5),0.49)
    def test_invalid(self):
        with self.assertRaises(ValueError): plan_effect("nope","a1",0,1)
        with self.assertRaises(ValueError): plan_effect("retro","a1",2,1)
        with self.assertRaises(ValueError): plan_effect("speed","a1",0,1,curve=[[0,0],[1,1]])
    def test_face_and_presets(self):
        self.assertTrue(plan_effect("face_warp","a1",0,1)["params"]["track_face"])
        self.assertIn("to_create",plan_effect("vhs","a1",0,1)["engine"])
if __name__=="__main__": unittest.main()
