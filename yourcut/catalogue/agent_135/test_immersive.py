import unittest
from .immersive import *

class T(unittest.TestCase):
    def test_camera_wrap_seam(self):
        ks=[{"t_s":0,"yaw":170,"pitch":0,"fov":90},{"t_s":10,"yaw":-170,"pitch":20,"fov":60}]
        mid=camera_at(ks,5)
        self.assertAlmostEqual(abs(mid["yaw"]),180.0,places=6)  # plus court chemin, pas retour par 0
        self.assertAlmostEqual(mid["pitch"],10.0); self.assertAlmostEqual(mid["fov"],75.0)
        self.assertEqual(camera_at(ks,99)["yaw"],-170.0)
        with self.assertRaises(ValueError): camera_at([{"t_s":0,"yaw":0,"pitch":91,"fov":90}],0)
        with self.assertRaises(ValueError): camera_at([],0)
    def test_overlay_title(self):
        o=place_overlay(175,10,20,view_yaw=180,view_fov=90)
        self.assertTrue(o["crosses_seam"]); self.assertTrue(o["visible_in_view"])
        self.assertFalse(place_overlay(180,0,10,view_yaw=0,view_fov=60)["visible_in_view"])
        self.assertTrue(place_overlay(0,75,10)["near_pole_distortion"])
        self.assertAlmostEqual(angular_distance(179,0,-179,0),2.0,places=6)
    def test_effects(self):
        self.assertTrue(validate_effect_chain(["color_grade","blur_wrap"])["ok"])
        self.assertFalse(validate_effect_chain(["blur_2d"])["ok"])
    def test_spatial_ambisonic(self):
        r=spatial_audio(90); self.assertGreater(r["right_gain"],r["left_gain"]); self.assertAlmostEqual(r["pan"],1.0)
        self.assertTrue(spatial_audio(180)["hrtf_required_for_behind"])
        self.assertLess(spatial_audio(0,distance_m=10)["attenuation"],spatial_audio(0)["attenuation"])
        self.assertEqual(ambisonic_channels(1),4); self.assertEqual(ambisonic_channels(3),16)
        f=ambisonic_foa_encode(0,0); self.assertEqual((f["W"],f["X"],f["Y"],f["Z"]),(1.0,1.0,0.0,0.0))
        f=ambisonic_foa_encode(90,0); self.assertAlmostEqual(f["Y"],1.0)
        with self.assertRaises(ValueError): ambisonic_channels(4)
    def test_stereo_depth(self):
        p=stereo_plan(3840,1920,"sbs"); self.assertEqual((p["eye_width"],p["eye_height"]),(1920,1920)); self.assertFalse(p["rendered"])
        self.assertEqual(stereo_plan(1920,2160,"tb")["eye_height"],1080)
        with self.assertRaises(ValueError): stereo_plan(3839,1920,"sbs")
        with self.assertRaises(ValueError): stereo_plan(1920,1080,"vr")
        d=depth_from_disparity(65,baseline_m=0.065,focal_px=1000,frame_width_px=1920)
        self.assertAlmostEqual(d["depth_m"],1.0); self.assertFalse(d["comfort_ok"])  # 3.385% > 3%
        self.assertTrue(depth_from_disparity(0)["at_infinity"])
        self.assertTrue(depth_from_disparity(10)["comfort_ok"])
if __name__=="__main__": unittest.main()
