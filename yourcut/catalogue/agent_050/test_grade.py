import unittest
from .grade import build_payload, curve_lut, validate_curve, validate_scalar

class TestGrade(unittest.TestCase):
    def test_scalar_bounds(self):
        self.assertEqual(validate_scalar(432, 140)["values"], {"saturation": 140.0})
        with self.assertRaises(ValueError): validate_scalar(432, 201)
        with self.assertRaises(ValueError): validate_scalar(433, -101)
    def test_tones_mapping(self):
        p = build_payload("clip-1", {436: 25, 437: -10, 438: -20})
        self.assertEqual(p["sections"]["basic"], {"shadows": 25.0, "highlights": -20.0})
        self.assertEqual(p["sections"]["wheels"], {"wheel_midtones_l": -10.0})
    def test_curves(self):
        p = build_payload("clip-1", {439: {"curve_red": [[0,0],[1,1]]}, 440: [[0,0],[0.5,0.6],[1,1]]})
        self.assertIn("curve_red", p["sections"]["curves"])
        self.assertIn("curve_luma", p["sections"]["curves"])
        with self.assertRaises(ValueError): validate_curve([[0.5,0],[0.4,1]])
        with self.assertRaises(ValueError): build_payload("clip-1", {439: {"curve_luma": [[0,0],[1,1]]}})
    def test_lut_identity_and_clamp(self):
        lut = curve_lut([[0,0],[1,1]], size=5)
        self.assertEqual(lut, [0.0, 0.25, 0.5, 0.75, 1.0])
        self.assertEqual(curve_lut([[0.5,0.2],[1,1]], size=3)[0], 0.2)
    def test_asset_id_not_path(self):
        with self.assertRaises(ValueError): build_payload("/etc/passwd", {432: 100})

if __name__ == "__main__":
    unittest.main()
