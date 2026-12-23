"""Vague 20 — branchements prouvés par exécution mesurée.

Candidates matrice : 446 correction de peau (skin_strength 0..1 +
skin_warmth -1..1, masque tons chair heuristique Cb/Cr, geq borné),
447 détection de tons chair (color_scope_list scopes=["skin"],
part/RGB moyen mesurés), 475 réduction du bruit chromatique
(chroma_denoise 0..1, chromanr). Ici : bornes/refus fermés,
filtres et scope ; rendu mesuré au harnais vague20.
"""
import unittest


class PeauDenoiseTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        params = resolve_effect_params("color", 0.5, {
            "skin_strength": 1.0, "skin_warmth": 0.5,
            "chroma_denoise": 1.0})
        self.assertEqual(params["saturation_amount"], 1.0)
        chain = color_filters(params)
        self.assertTrue(any(
            c.startswith("geq=lum='if(between(cr(X,Y),138,178)")
            for c in chain), chain)
        self.assertTrue(any(c == "chromanr=thres=200.0"
                            for c in chain), chain)
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any("geq" in c or "chromanr" in c
                             for c in neutre), neutre)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"skin_strength": 1.5},
                      {"skin_strength": -0.1},
                      {"skin_warmth": 2.0},
                      {"chroma_denoise": 2.0},
                      {"skin_expression": "cr(X,Y)"},
                      {"skin_mask": "../../etc"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {**base, **extra})
        Operation("effect.add", {**base, "skin_strength": 1.0,
                                 "skin_warmth": -1.0,
                                 "chroma_denoise": 0.5})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        for key, lo, hi in (("skin_strength", 0.0, 1.0),
                            ("skin_warmth", -1.0, 1.0),
                            ("chroma_denoise", 0.0, 1.0)):
            schema = _EFFECT_FINE_PROPS[key]
            self.assertEqual(schema["minimum"], lo, key)
            self.assertEqual(schema["maximum"], hi, key)
            self.assertEqual(schema["multipleOf"], 0.001, key)

    def test_scope_skin_mesure(self):
        from yourcut.mcp.registry_tools import _scopes_from_rgb
        # 2 bandes peau (claire/foncée) + bleu + gris, 4x4.
        px = [(231, 183, 138), (140, 84, 35),
              (30, 58, 191), (128, 128, 128)]
        raw = bytes(v for row in px for _ in range(4) for v in row)
        out = _scopes_from_rgb("p", "a", 0, 4, 4, raw, 4, ["skin"])
        skin = out["scopes"]["skin"]
        self.assertEqual(skin["skin_percent"], 50.0)
        self.assertEqual(skin["skin_pixels"], 8)
        self.assertIsNotNone(skin["mean_rgb"])


if __name__ == "__main__":
    unittest.main()
