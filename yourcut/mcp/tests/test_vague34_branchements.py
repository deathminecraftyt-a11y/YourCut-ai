"""Vague 34 — branchements prouvés par exécution mesurée.

Candidates matrice : 256 fumée, 257 feu, 261 brouillard,
262 éclairs, 263 ondulations, 264 déformation liquide
(paramètres bornés dans color_update, motifs déterministes,
aucune simulation physique prétendue). Ici : bornes/refus
fermés, filtres émis, schéma MCP ; rendu mesuré au harnais
vague34.
"""
import unittest

PARAMS = ("smoke_strength", "fire_strength", "fog_strength",
          "lightning_strength", "ripples_strength",
          "liquid_strength")


class CouleurVague34Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            **{name: 0.7 for name in PARAMS}})
        for extra in ({"smoke_strength": 2.0},
                      {"fire_strength": -0.1},
                      {"fog_strength": 1.5},
                      {"lightning_strength": -1.0},
                      {"ripples_strength": 5.0},
                      {"liquid_strength": -0.5}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": "color", "intensity": 0.5,
                    **extra})

    def test_filtres_emis(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        signatures = {
            "smoke_strength": "sin(X*0.021",
            "fire_strength": "sin(X*0.09",
            "fog_strength": "(185-lum(X,Y))",
            "lightning_strength": "46*sin(Y*0.045)",
            "ripples_strength": "*0.07-N*0.21",
            "liquid_strength": "sin(Y*0.028+N*0.18)",
        }
        for name, signature in signatures.items():
            chain = color_filters(resolve_effect_params(
                "color", 0.5, {name: 1.0}))
            self.assertTrue(
                any(signature in f for f in chain), name)
        resolved = resolve_effect_params(
            "color", 0.5, {"fog_strength": 1.0})
        self.assertEqual(resolved["saturation_amount"], 1.0)
        for bad in ({"smoke_strength": 3.0},
                    {"fire_strength": -1.0},
                    {"fog_strength": 2.0},
                    {"lightning_strength": -1.0},
                    {"ripples_strength": 2.0},
                    {"liquid_strength": -1.0}):
            with self.assertRaises(ValueError, msg=bad):
                color_filters(bad)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        props = spec["inputSchema"]["properties"]
        for name in PARAMS:
            self.assertEqual(props[name]["maximum"], 1, name)
            self.assertEqual(props[name]["minimum"], 0, name)


if __name__ == "__main__":
    unittest.main()
