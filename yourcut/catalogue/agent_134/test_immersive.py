import math, unittest
from .immersive import *

class T(unittest.TestCase):
    def test_import(self):
        self.assertTrue(classify_360_import(3840,1920)["is_360"])
        self.assertEqual(classify_360_import(3840,1920)["confidence"],"heuristic")
        self.assertFalse(classify_360_import(1920,1080)["is_360"])
        self.assertTrue(classify_360_import(1920,1920,stereo="top_bottom")["is_360"])
        self.assertEqual(classify_360_import(1920,1080,projection="equirect")["confidence"],"metadata")
        with self.assertRaises(ValueError): classify_360_import(0,10)
        with self.assertRaises(ValueError): classify_360_import(10,10,projection="bogus")
    def test_preview_edit(self):
        p=spherical_preview_plan(yaw=370,pitch=200,fov=999)
        self.assertEqual((p["yaw"],p["pitch"],p["fov"]),(10.0,90.0,120.0))
        self.assertIn("v360=input=e:output=flat",p["ffmpeg_filter"])
        e=edit_plan_360([{"start_s":0,"end_s":2},{"start_s":5,"end_s":6,"effects":["crop_flat"]}])
        self.assertEqual(e["total_s"],3.0); self.assertTrue(e["issues"])
        with self.assertRaises(ValueError): edit_plan_360([])
        with self.assertRaises(ValueError): edit_plan_360([{"start_s":2,"end_s":2}])
    def test_stitch_seam(self):
        c=stitch_correction_plan([{"yaw_offset":5},{"yaw_offset":2,"pitch_offset":-1}])
        self.assertEqual(c["cameras"][1]["yaw_correction"],-2.0)
        with self.assertRaises(ValueError): stitch_correction_plan([{"yaw_offset":99},{"yaw_offset":0}])
        s=stitch_plan(["a","b"]); self.assertIn("input=dfisheye:output=e",s["ffmpeg_filter"])
        with self.assertRaises(ValueError): stitch_plan(["a"])
        with self.assertRaises(ValueError): stitch_plan(["a","b"],out_w=1000,out_h=1000)
        self.assertTrue(seam_correction()["ok"])
        bad=seam_correction(blend_px=4,exposure_delta=0.5,offset_px=10)
        self.assertFalse(bad["ok"]); self.assertEqual(len(bad["issues"]),3)
    def test_stab_horizon_view(self):
        st=stabilization_360([{"yaw":179},{"yaw":-179},{"yaw":178}],window=3)
        # moyenne circulaire: pas de correction énorme au passage ±180
        self.assertTrue(all(abs(s["yaw_correction"])<10 for s in st["samples"]))
        with self.assertRaises(ValueError): stabilization_360([],window=3)
        with self.assertRaises(ValueError): stabilization_360([{"yaw":float("nan")}])
        h=recenter_horizon(10,-5); self.assertEqual((h["pitch_correction"],h["roll_correction"]),(-10.0,5.0))
        v=view_orientation(0,0); self.assertEqual(v["direction"],[0.0,0.0,-1.0])
        v2=view_orientation(90,90); self.assertTrue(v2["at_pole"])
        self.assertAlmostEqual(math.sqrt(sum(x*x for x in v2["direction"])),1.0,places=5)

if __name__=="__main__": unittest.main()
