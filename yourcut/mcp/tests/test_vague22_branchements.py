"""Vague 22 — branchements prouvés par exécution mesurée.

Candidates matrice : 476 réduction du bruit temporel
(temporal_denoise 0..1, moyenne temporelle tmix 2..5 images) et
477 netteté sélective (selective_sharpen 0..1 limité à la famille
sharpen_range en enum fermé, masque Cb/Cr + laplacien geq borné).
Ici : bornes/refus fermés et filtres ; rendu mesuré au harnais
vague22.
"""
import unittest


class TemporelNetteteTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        params = resolve_effect_params("color", 0.5, {
            "temporal_denoise": 1.0, "selective_sharpen": 1.0,
            "sharpen_range": "blues"})
        self.assertEqual(params["saturation_amount"], 1.0)
        chain = color_filters(params)
        self.assertTrue(any(c == "tmix=frames=5"
                            for c in chain), chain)
        self.assertTrue(any(
            c.startswith("geq=lum='if(gt(cb(X,Y),160)")
            for c in chain), chain)
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any("tmix" in c or "geq" in c
                             for c in neutre), neutre)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"temporal_denoise": 1.5},
                      {"temporal_denoise": -0.1},
                      {"selective_sharpen": 2.0},
                      {"sharpen_range": "skin"},
                      {"sharpen_expression": "lum(X,Y)"},
                      {"denoise_filter": "hqdn3d=9"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {**base, **extra})
        Operation("effect.add", {**base, "temporal_denoise": 1.0,
                                 "selective_sharpen": 0.5,
                                 "sharpen_range": "reds"})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        for key in ("temporal_denoise", "selective_sharpen"):
            schema = _EFFECT_FINE_PROPS[key]
            self.assertEqual(schema["minimum"], 0.0, key)
            self.assertEqual(schema["maximum"], 1.0, key)
            self.assertEqual(schema["multipleOf"], 0.001, key)


if __name__ == "__main__":
    unittest.main()
