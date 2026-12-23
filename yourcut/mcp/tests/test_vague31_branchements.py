"""Vague 31 — branchements prouvés par exécution mesurée.

Candidates matrice : 242 flou de mouvement, 253 lens flare,
265 glitch, 266 VHS, 274 écho visuel (paramètres bornés dans
color_update). Ici : bornes/refus fermés, filtres émis, schéma
MCP ; rendu mesuré au harnais vague31.
"""
import unittest


class CouleurVague31Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "motion_blur_strength": 0.8,
            "lens_flare_strength": 0.7,
            "glitch_strength": 0.6,
            "vhs_strength": 0.9,
            "visual_echo_strength": 0.5})
        for extra in ({"motion_blur_strength": 2.0},
                      {"lens_flare_strength": -0.1},
                      {"glitch_strength": 1.5},
                      {"vhs_strength": -1.0},
                      {"visual_echo_strength": 5.0}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": "color", "intensity": 0.5,
                    **extra})

    def test_filtres_emis(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"motion_blur_strength": 1.0}))
        self.assertEqual(chain.count(
            "tblend=all_mode=average:all_opacity=0.850"), 4)
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"lens_flare_strength": 1.0}))
        self.assertTrue(any(
            "exp(-((X-W*0.30)" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"glitch_strength": 1.0}))
        self.assertTrue(any(
            "floor(Y/36)+N" in f and "rgbashift=rh=8" in f
            for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"vhs_strength": 1.0}))
        self.assertTrue(any(
            "rgbashift=rh=6" in f and "mod(Y,3)" in f
            for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"visual_echo_strength": 1.0}))
        self.assertIn("lagfun=decay=0.990", chain)
        resolved = resolve_effect_params(
            "color", 0.5, {"glitch_strength": 1.0})
        self.assertEqual(resolved["saturation_amount"], 1.0)
        for bad in ({"motion_blur_strength": 3.0},
                    {"lens_flare_strength": -1.0},
                    {"glitch_strength": 2.0},
                    {"vhs_strength": -1.0},
                    {"visual_echo_strength": 2.0}):
            with self.assertRaises(ValueError, msg=bad):
                color_filters(bad)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        props = spec["inputSchema"]["properties"]
        for name in ("motion_blur_strength",
                     "lens_flare_strength", "glitch_strength",
                     "vhs_strength", "visual_echo_strength"):
            self.assertEqual(props[name]["maximum"], 1, name)


if __name__ == "__main__":
    unittest.main()
