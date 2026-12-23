"""Vague 37 — masques polygonaux/Bézier/animés/multiples/feather/inversion.
Candidates 297/299/300/301/302/303 ; rendu mesuré au harnais vague37."""
import unittest

PARAMS = ["mask_polygon_radius", "mask_polygon_sides",
          "mask_bezier_strength", "mask_animated_strength",
          "mask_multi_radius", "mask_feather_strength",
          "mask_invert_strength"]


class MasquesVague37Test(unittest.TestCase):
    def test_bornes_et_filtres(self):
        from yourcut.core.operations import EFFECT_PARAM_SPECS
        from yourcut.mcp.effect_render import color_filters
        specs = EFFECT_PARAM_SPECS["color"]
        for k in PARAMS:
            self.assertEqual(specs[k], (0.0, 1.0), k)
            chain = color_filters(
                {"mask_polygon_radius": 0.8,
                 "mask_polygon_sides": 0.333}
                if k.startswith("mask_polygon") else {k: 0.8})
            self.assertTrue(any("geq" in c for c in chain), k)
            with self.assertRaises(ValueError):
                color_filters({k: 2.0})

    def test_schema_mcp(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        for k in PARAMS:
            self.assertIn(k, _EFFECT_FINE_PROPS)
            self.assertEqual(_EFFECT_FINE_PROPS[k]["maximum"], 1.0)

    def test_operation_refuse_hors_bornes(self):
        from yourcut.core.operations import (
            AtomicHistory, Operation, OperationsError)
        state = {"clips": {"c1": {"track_id": "V1",
                                  "asset_id": "a1",
                                  "start_ms": 0,
                                  "duration_ms": 2000,
                                  "gain_db": 0.0}},
                 "captions": {}, "effects": {}}
        hist = AtomicHistory(state)
        with self.assertRaises((OperationsError, ValueError)):
            hist.apply_batch("vague37", [Operation("effect.add", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5,
                "mask_polygon_radius": 2.0})])


if __name__ == "__main__":
    unittest.main()
