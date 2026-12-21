import math
import unittest

from .transform import Transform, progressive_zoom


class TestTransform(unittest.TestCase):
    def test_identity_places_centre(self):
        t = Transform(asset_id="clip_1")
        self.assertEqual(t.apply(50, 50, 100, 100, 1080, 1920), (540.0, 960.0))

    def test_rotation_90(self):
        t = Transform(asset_id="clip_1", rotation_deg=90)
        x, y = t.apply(100, 50, 100, 100, 100, 100)
        self.assertAlmostEqual(x, 50.0); self.assertAlmostEqual(y, 100.0)

    def test_scale_and_zoom(self):
        t = Transform(asset_id="a", scale_x=2, zoom=1.5)
        a, b, c, d, _, _ = t.affine(100, 100, 100, 100)
        self.assertEqual((a, d), (3.0, 3.0))

    def test_crop_rect_and_empty_rejected(self):
        t = Transform(asset_id="a", crop_left=0.25, crop_right=0.25, crop_top=0.5)
        self.assertEqual(t.crop_rect(200, 100), (50, 50, 100, 50))
        with self.assertRaises(ValueError):
            Transform(asset_id="a", crop_left=0.6, crop_right=0.4)

    def test_flip_horizontal_mirrors_x(self):
        plain = Transform(asset_id="a")
        flipped = Transform(asset_id="a", flip_horizontal=True)
        self.assertEqual(plain.apply(100, 50, 100, 100, 100, 100)[0], 100.0)
        self.assertEqual(flipped.apply(100, 50, 100, 100, 100, 100)[0], 0.0)

    def test_anchor_pivot_position_precise(self):
        # ancrage coin haut-gauche placé exactement à (0,0) du cadre
        t = Transform(asset_id="a", anchor_x=0, anchor_y=0, pivot_x=0, pivot_y=0,
                      position_x=0, position_y=0)
        self.assertEqual(t.apply(0, 0, 100, 100, 1080, 1920), (0.0, 0.0))
        t2 = Transform(asset_id="a", position_x=0.25, position_y=0.75)
        self.assertEqual(t2.apply(50, 50, 100, 100, 1080, 1920), (270.0, 1440.0))

    def test_progressive_zoom_bounds_and_midpoint(self):
        self.assertEqual(progressive_zoom(1, 2, 0), 1.0)
        self.assertEqual(progressive_zoom(1, 2, 1), 2.0)
        self.assertAlmostEqual(progressive_zoom(1, 4, 0.5), 2.0)  # géométrique
        self.assertEqual(progressive_zoom(1, 2, 0.5, "hold"), 1.0)
        with self.assertRaises(ValueError):
            progressive_zoom(1, 2, 1.5)

    def test_validation(self):
        for kw in ({"asset_id": "../etc/passwd"}, {"asset_id": "a", "scale_x": 0},
                   {"asset_id": "a", "zoom": math.inf},
                   {"asset_id": "a", "anchor_x": 2},
                   {"asset_id": "a", "flip_horizontal": "oui"}):
            with self.assertRaises((ValueError, TypeError)):
                Transform(**kw)


if __name__ == "__main__":
    unittest.main()
