"""Vague 38 — pack pro, main levée, suivi, roto, luma, alpha.
Candidates 292/298/304/308/314/326 ; rendu mesuré au harnais vague38."""
import unittest

PARAMS = ["effect_pack_strength", "mask_freehand_strength",
          "mask_track_strength", "mask_roto_strength",
          "luma_key_strength", "alpha_channel_strength"]


class Vague38Test(unittest.TestCase):
    def test_bornes_et_filtres(self):
        from yourcut.core.operations import EFFECT_PARAM_SPECS
        from yourcut.mcp.effect_render import color_filters
        specs = EFFECT_PARAM_SPECS["color"]
        for k in PARAMS:
            self.assertEqual(specs[k], (0.0, 1.0), k)
            chain = color_filters({k: 0.8})
            self.assertTrue(chain, k)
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
            hist.apply_batch("vague38", [Operation("effect.add", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5,
                "mask_freehand_strength": 2.0})])


if __name__ == "__main__":
    unittest.main()
