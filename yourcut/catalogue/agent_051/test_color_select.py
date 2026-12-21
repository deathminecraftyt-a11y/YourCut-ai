import math, unittest
from .color_select import (build_payload, hsl_key, luma_range_key,
    skin_correction_preset, skin_weight_oklab, validate_secondary,
    validate_wheels)

class TestColorSelect(unittest.TestCase):
    def test_wheels_unit_disk(self):
        p = build_payload("clip-1", wheels={"midtones": {"x": .3, "y": -.2, "lightness": 10}})
        self.assertEqual(p["sections"]["wheels"]["wheel_midtones"], [.3, -.2])
        with self.assertRaises(ValueError): validate_wheels({"offset": {"x": 0, "y": 0}})
        with self.assertRaises(ValueError): validate_wheels({"shadows": {"x": 1, "y": 1}})
    def test_primary_bounds(self):
        p = build_payload("clip-1", primary={"exposure": 1.5, "saturation": 120})
        self.assertEqual(p["sections"]["basic"]["exposure"], 1.5)
        with self.assertRaises(ValueError): build_payload("clip-1", primary={"exposure": 6})
        with self.assertRaises(ValueError): build_payload("/etc/passwd", primary={"tint": 1})
    def test_secondary_and_isolation(self):
        p = build_payload("clip-1", secondary={"hsl_hue": 0, "hsl_hue_range": 40},
                          show_mask="Color/Gray")
        self.assertTrue(p["sections"]["hsl"]["hsl_on"])
        self.assertEqual(p["sections"]["hsl"]["hsl_show_mask"], "Color/Gray")
        with self.assertRaises(ValueError):
            validate_secondary({"hsl_luma_min": 80, "hsl_luma_max": 20})
        with self.assertRaises(ValueError):
            validate_secondary({"hsl_clean_black": 60, "hsl_clean_white": 50})
    def test_color_selection_key(self):
        red, blue = (1, 0, 0), (0, 0, 1)
        self.assertGreater(hsl_key(red, hue_center=0, hue_range=40), .9)
        self.assertEqual(hsl_key(blue, hue_center=0, hue_range=40), 0.)
        # gris: saturation min par defaut exclut, sat_min=0 + luma pleine inclut
        self.assertEqual(hsl_key((.5, .5, .5), sat_min=0, luma_min=0, luma_max=100), 1.)
    def test_luma_range_only(self):
        self.assertEqual(luma_range_key((.9, .9, .9), 70, 100), 1.)
        self.assertEqual(luma_range_key((.1, .1, .1), 70, 100), 0.)
        with self.assertRaises(ValueError): luma_range_key((0, 0, 0), 80, 20)
    def test_skin_detection_and_preset(self):
        a, b = .05, .05  # teinte Oklab 45 deg, chroma ~.071
        self.assertEqual(skin_weight_oklab((.6, a, b)), 1.)
        self.assertEqual(skin_weight_oklab((.6, -.05, -.05)), 0.)  # teinte opposee
        self.assertEqual(skin_weight_oklab((.1, a, b)), 0.)        # L trop bas
        preset = skin_correction_preset(sat=90)
        self.assertEqual(preset["hsl_hue"], 25.); self.assertEqual(preset["hsl_sat"], 90.)

if __name__ == "__main__":
    unittest.main()
