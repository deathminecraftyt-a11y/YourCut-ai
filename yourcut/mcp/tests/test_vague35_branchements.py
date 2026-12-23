"""Vague 35 — branchements prouvés par exécution mesurée.

Candidates matrice : 267 rétro, 270 déformation de visage
(renflement central, aucune détection prétendue), 276
réflexion, 277 profondeur, 278 caméra, 279 mouvement
(paramètres bornés dans color_update, motifs déterministes).
Ici : bornes/refus fermés, filtres émis, schéma MCP ; rendu
mesuré au harnais vague35.
"""
import unittest

PARAMS = ("retro_strength", "face_warp_strength",
          "mirror_reflection_strength", "depth_strength",
          "camera_strength", "motion_effect_strength")


class CouleurVague35Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            **{name: 0.7 for name in PARAMS}})
        for name in PARAMS:
            for bad in (2.0, -0.1):
                with self.assertRaises(
                        OperationValidationError,
                        msg=(name, bad)):
                    Operation("effect.add", {
                        "effect_id": "e1", "clip_id": "c1",
                        "effect_kind": "color",
                        "intensity": 0.5, name: bad})

    def test_filtres_emis(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        signatures = {
            "retro_strength": "floor(lum(X,Y)/255*",
            "face_warp_strength": "exp(-(",
            "mirror_reflection_strength": "lum(X,H-1-Y)",
            "depth_strength": "abs(Y/H-0.5)*2",
            "camera_strength": "sin(N*0.11)",
            "motion_effect_strength": "clip(X-8.0,0,W-1)",
        }
        for name, signature in signatures.items():
            chain = color_filters(resolve_effect_params(
                "color", 0.5, {name: 1.0}))
            self.assertTrue(
                any(signature in f for f in chain), name)
        resolved = resolve_effect_params(
            "color", 0.5, {"retro_strength": 1.0})
        self.assertEqual(resolved["saturation_amount"], 1.0)
        for name in PARAMS:
            with self.assertRaises(ValueError, msg=name):
                color_filters({name: 3.0})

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
