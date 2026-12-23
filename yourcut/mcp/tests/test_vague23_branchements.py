"""Vague 23 — branchements prouvés par exécution mesurée.

Candidates matrice : 465 tone mapping (tone_map enum fermé
reinhard/hable/mobius + tone_map_strength 0..1, filtre ffmpeg
tonemap en linéaire float) et 478 masques colorimétriques
(color_mask_mode enum fermé off/white_black/color_gray +
color_mask_range famille, masque Cb/Cr geq borné). Ici :
bornes/refus fermés et filtres ; rendu mesuré au harnais vague23.
"""
import unittest


class ToneMapMasqueTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        params = resolve_effect_params("color", 0.5, {
            "tone_map": "hable", "tone_map_strength": 1.0,
            "color_mask_mode": "white_black",
            "color_mask_range": "reds"})
        self.assertEqual(params["saturation_amount"], 1.0)
        chain = color_filters(params)
        self.assertTrue(any(
            "tonemap=tonemap=hable:desat=0:peak=10.0000" in c
            for c in chain), chain)
        self.assertTrue(any(
            c.startswith("geq=lum='if(gt(cr(X,Y),160),255,0)'")
            for c in chain), chain)
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any("tonemap" in c or "geq" in c
                             for c in neutre), neutre)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"tone_map_strength": 1.5},
                      {"tone_map_strength": -0.1},
                      {"tone_map": "aces"},
                      {"color_mask_mode": "invert"},
                      {"color_mask_range": "skin"},
                      {"tone_map_expression": "lum(X,Y)"},
                      {"mask_filter": "geq=lum=255"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {**base, **extra})
        Operation("effect.add", {**base, "tone_map": "mobius",
                                 "tone_map_strength": 0.5,
                                 "color_mask_mode": "color_gray",
                                 "color_mask_range": "blues"})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        schema = _EFFECT_FINE_PROPS["tone_map_strength"]
        self.assertEqual(schema["minimum"], 0.0)
        self.assertEqual(schema["maximum"], 1.0)
        self.assertEqual(schema["multipleOf"], 0.001)
        self.assertEqual(_EFFECT_FINE_PROPS["tone_map"]["enum"],
                         ["hable", "mobius", "reinhard"])
        self.assertEqual(_EFFECT_FINE_PROPS["color_mask_mode"]["enum"],
                         ["color_gray", "off", "white_black"])


if __name__ == "__main__":
    unittest.main()
