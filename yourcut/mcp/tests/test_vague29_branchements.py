"""Vague 29 — branchements prouvés par exécution mesurée.

Candidates matrice : 248 distorsion, 249 aberration
chromatique, 251 Glow, 268 pixelisation (paramètres bornés
dans color_update) + revérification séparée 252 Bloom. Ici :
bornes/refus fermés, filtres émis, schéma MCP ; rendu mesuré
au harnais vague29.
"""
import unittest


class CouleurVague29Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "distortion_strength": -0.8,
            "chromatic_aberration_strength": 0.7,
            "effect_glow_strength": 0.9,
            "pixelate_strength": 0.6})
        for extra in ({"distortion_strength": 2.0},
                      {"distortion_strength": -2.0},
                      {"chromatic_aberration_strength": -0.1},
                      {"effect_glow_strength": 1.5},
                      {"pixelate_strength": 5.0}):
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
            "color", 0.5, {"distortion_strength": 1.0}))
        self.assertTrue(any(
            f.startswith("lenscorrection=") for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5,
            {"chromatic_aberration_strength": 1.0}))
        self.assertIn("rgbashift=rh=-12:bh=12:rv=0:bv=0", chain)
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"effect_glow_strength": 1.0}))
        self.assertTrue(any(
            f.startswith("geq=") and "-80)" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"pixelate_strength": 1.0}))
        self.assertTrue(any("mod(X,24)" in f for f in chain))
        # Paramètre fin explicite : legacy intensity neutralisée.
        resolved = resolve_effect_params(
            "color", 0.5, {"pixelate_strength": 1.0})
        self.assertEqual(resolved["saturation_amount"], 1.0)
        for bad in ({"distortion_strength": 3.0},
                    {"chromatic_aberration_strength": -1.0},
                    {"effect_glow_strength": 2.0},
                    {"pixelate_strength": -1.0}):
            with self.assertRaises(ValueError, msg=bad):
                color_filters(bad)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(
            props["distortion_strength"]["minimum"], -1)
        self.assertEqual(
            props["distortion_strength"]["maximum"], 1)
        for name in ("chromatic_aberration_strength",
                     "effect_glow_strength", "pixelate_strength"):
            self.assertEqual(props[name]["maximum"], 1, name)


if __name__ == "__main__":
    unittest.main()
