import unittest
from .cinema_libraries import (film_borders, desqueeze, squeeze_for_display,
    normalize_camera_metadata, camera_profile, CreativeLibrary)

class TestCinema(unittest.TestCase):
    def test_letterbox_239_in_1080p(self):
        r = film_borders(1920, 1080, "2.39:1")
        self.assertEqual(r["content"]["width"], 1920)
        self.assertTrue(800 <= r["content"]["height"] <= 804)
        self.assertEqual(r["bars"]["top"] + r["bars"]["bottom"] + r["content"]["height"], 1080)
        self.assertGreater(r["bars"]["top"], 100)
    def test_pillarbox_916(self):
        r = film_borders(1920, 1080, "9:16")
        self.assertEqual(r["content"]["height"], 1080); self.assertGreater(r["bars"]["left"], 0)
    def test_desqueeze_2x(self):
        r = desqueeze(2048, 1080, 2.0)
        self.assertEqual(r["display"]["width"], 4096)
        self.assertAlmostEqual(squeeze_for_display(2048, 1080, "2.39:1"), 2.39*1080/2048, places=6)
    def test_metadata(self):
        m = normalize_camera_metadata({"make": " QuantumCam ", "iso": 800, "white_balance_k": 5600})
        self.assertEqual(m["make"], "QuantumCam")
        with self.assertRaises(ValueError): normalize_camera_metadata({"path": "/etc/passwd"})
        with self.assertRaises(ValueError): normalize_camera_metadata({"iso": 1})
    def test_profile_and_library(self):
        self.assertEqual(camera_profile("quantum_cine_log")["gamut"], "rec2020")
        lib = CreativeLibrary()
        lib.add("title", "title-royal-center", "Titre royal", tags=["Quantum"])
        lib.add("lut", "lut-log709", "Log vers 709", asset_id="asset_abc123")
        self.assertEqual(lib.counts(), {"title":1,"transition":0,"filter":0,"lut":1})
        self.assertEqual(len(lib.search(query="royal")), 1)
        with self.assertRaises(ValueError): lib.add("lut", "x", "X", asset_id="/tmp/x.cube")
        with self.assertRaises(ValueError): lib.add("title", "title-royal-center", "dup")

if __name__ == "__main__": unittest.main()
