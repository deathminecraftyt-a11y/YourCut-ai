import unittest
from .weather_fx import build_preset

KINDS = ["smoke", "fire", "sparks", "rain", "snow", "fog", "lightning", "ripples", "liquid"]

class TestWeatherFx(unittest.TestCase):
    def test_all_kinds_build(self):
        for k in KINDS:
            p = build_preset(k, asset_id="asset_1")
            self.assertEqual(p["kind"], k)
            self.assertTrue(p["effect_stack"][0]["effect_id"].startswith("ec."))
            self.assertTrue(p["requires_approval"])
    def test_dedicated_vs_composed(self):
        self.assertFalse(build_preset("rain", asset_id="a")["composed_recipe"])
        self.assertEqual(build_preset("rain", asset_id="a")["effect_stack"][0]["effect_id"], "ec.sim.ccrainfall")
        self.assertTrue(build_preset("smoke", asset_id="a")["composed_recipe"])
    def test_invalid(self):
        for kw in [dict(kind="hail", asset_id="a"), dict(kind="rain", asset_id=""),
                   dict(kind="rain", asset_id="../x"), dict(kind="rain", asset_id="a", intensity=2),
                   dict(kind="rain", asset_id="a", duration_frames=0),
                   dict(kind="rain", asset_id="a", blend_mode="x")]:
            with self.assertRaises(ValueError):
                build_preset(**kw)

if __name__ == "__main__":
    unittest.main()
