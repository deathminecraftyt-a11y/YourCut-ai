"""Vague 30 — branchements prouvés par exécution mesurée.

Candidates matrice : 269 mosaïque, 240 flou directionnel,
241 flou radial, 245 réduction du bruit vidéo, 247 bruit
numérique (paramètres bornés dans color_update) +
revérification séparée 246 grain cinématographique. Ici :
bornes/refus fermés, filtres émis, schéma MCP ; rendu mesuré
au harnais vague30.
"""
import unittest


class CouleurVague30Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "mosaic_strength": 0.8,
            "directional_blur_strength": 0.7,
            "directional_blur_angle_deg": 45,
            "radial_blur_strength": 0.6,
            "video_denoise_strength": 0.9,
            "digital_noise_strength": 0.5})
        for extra in ({"mosaic_strength": 2.0},
                      {"directional_blur_strength": -0.1},
                      {"directional_blur_angle_deg": 120},
                      {"directional_blur_angle_deg": -5},
                      {"radial_blur_strength": 1.5},
                      {"video_denoise_strength": -1.0},
                      {"digital_noise_strength": 5.0}):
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
            "color", 0.5, {"mosaic_strength": 1.0}))
        self.assertTrue(any(
            "mod(X,24)" in f and "0.30" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5,
            {"directional_blur_strength": 1.0,
             "directional_blur_angle_deg": 0}))
        self.assertIn("avgblur=sizeX=30:sizeY=0", chain)
        chain = color_filters(resolve_effect_params(
            "color", 0.5,
            {"directional_blur_strength": 1.0,
             "directional_blur_angle_deg": 90}))
        self.assertIn("avgblur=sizeX=1:sizeY=30", chain)
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"radial_blur_strength": 1.0}))
        self.assertTrue(any(
            "W/2+(X-W/2)*1.1200" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"video_denoise_strength": 1.0}))
        self.assertIn("hqdn3d=60.00:45.00:40.00:30.00", chain)
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"digital_noise_strength": 1.0}))
        self.assertIn("noise=alls=50:allf=t", chain)
        # Paramètre fin explicite : legacy intensity neutralisée.
        resolved = resolve_effect_params(
            "color", 0.5, {"mosaic_strength": 1.0})
        self.assertEqual(resolved["saturation_amount"], 1.0)
        for bad in ({"mosaic_strength": 3.0},
                    {"directional_blur_strength": -1.0},
                    {"directional_blur_strength": 0.5,
                     "directional_blur_angle_deg": 200},
                    {"radial_blur_strength": 2.0},
                    {"video_denoise_strength": -1.0},
                    {"digital_noise_strength": 2.0}):
            with self.assertRaises(ValueError, msg=bad):
                color_filters(bad)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(
            props["directional_blur_angle_deg"]["maximum"], 90)
        for name in ("mosaic_strength",
                     "directional_blur_strength",
                     "radial_blur_strength",
                     "video_denoise_strength",
                     "digital_noise_strength"):
            self.assertEqual(props[name]["maximum"], 1, name)


if __name__ == "__main__":
    unittest.main()
