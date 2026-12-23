"""Vague 33 — branchements prouvés par exécution mesurée.

Candidates matrice : 254 effets de lumière, 255 particules,
258 étincelles, 259 pluie, 260 neige (paramètres bornés dans
color_update). Ici : bornes/refus fermés, filtres émis, schéma
MCP ; rendu mesuré au harnais vague33.
"""
import unittest


class CouleurVague33Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "light_effects_strength": 0.8,
            "particles_strength": 0.7,
            "sparks_strength": 0.6,
            "rain_strength": 0.9,
            "snow_strength": 0.5})
        for extra in ({"light_effects_strength": 2.0},
                      {"particles_strength": -0.1},
                      {"sparks_strength": 1.5},
                      {"rain_strength": -1.0},
                      {"snow_strength": 5.0}):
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
            "color", 0.5, {"light_effects_strength": 1.0}))
        self.assertTrue(any(
            "sin(X*0.055+Y*0.008)" in f and "max(0,1-Y/H)" in f
            for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"particles_strength": 1.0}))
        self.assertTrue(any(
            "mod(X+37*floor(Y/56)+2*N,72)" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"sparks_strength": 1.0}))
        self.assertTrue(any(
            "mod(Y+6*N+41*floor(X/48),64)" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"rain_strength": 1.0}))
        self.assertTrue(any(
            "mod(X+2*Y+9*N,48)" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"snow_strength": 1.0}))
        self.assertTrue(any(
            "mod(Y-4*N+17*floor(X/64),64)" in f for f in chain))
        resolved = resolve_effect_params(
            "color", 0.5, {"rain_strength": 1.0})
        self.assertEqual(resolved["saturation_amount"], 1.0)
        for bad in ({"light_effects_strength": 3.0},
                    {"particles_strength": -1.0},
                    {"sparks_strength": 2.0},
                    {"rain_strength": -1.0},
                    {"snow_strength": 2.0}):
            with self.assertRaises(ValueError, msg=bad):
                color_filters(bad)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        props = spec["inputSchema"]["properties"]
        for name in ("light_effects_strength",
                     "particles_strength", "sparks_strength",
                     "rain_strength", "snow_strength"):
            self.assertEqual(props[name]["maximum"], 1, name)


if __name__ == "__main__":
    unittest.main()
