"""Vague 19 — branchements prouvés par exécution mesurée.

Candidates matrice : 444 sélection par couleur HSL (hsl_range enum
fermé + hsl_hue/saturation/intensity_shift -1..1, huesaturation),
445 sélection par plage de luminance (luma_min/max 0..1 +
luma_shift -1..1, geq borné construit par le moteur), 448
isolation d'une couleur (isolate_range, complément désaturé).
Ici : bornes/refus fermés et filtres ; rendu mesuré au harnais.
"""
import unittest


class SelectionHslLumaTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        params = resolve_effect_params("color", 0.5, {
            "hsl_range": "blues", "hsl_saturation_shift": -1.0,
            "hsl_hue_shift": 0.5, "isolate_range": "reds",
            "luma_min": 0.4, "luma_max": 0.6, "luma_shift": 0.25})
        self.assertEqual(params["saturation_amount"], 1.0)
        chain = color_filters(params)
        self.assertTrue(any(
            c.startswith("huesaturation=colors=b:hue=45.0000")
            and "saturation=-1.0000" in c for c in chain), chain)
        self.assertTrue(any(
            c.startswith("huesaturation=colors=y+g+c+b+m")
            and "saturation=-1" in c for c in chain), chain)
        self.assertTrue(any(c.startswith("geq=lum='if(between(")
                            and "102.00,153.00" in c
                            for c in chain), chain)
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any("huesaturation" in c or "geq" in c
                             for c in neutre), neutre)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError,
            resolve_effect_params)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"hsl_saturation_shift": 2.0},
                      {"hsl_range": "../../etc"},
                      {"hsl_range": "whites"},
                      {"isolate_range": "psfile"},
                      {"luma_min": 1.5}, {"luma_shift": -2.0},
                      {"luma_min": 0.8, "luma_max": 0.2,
                       "luma_shift": 0.5},
                      {"hsl_expression": "lum(X,Y)"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {**base, **extra})
        Operation("effect.add", {**base, "hsl_range": "reds",
                                 "hsl_hue_shift": 1.0,
                                 "isolate_range": "blues",
                                 "luma_min": 0.4, "luma_max": 0.6,
                                 "luma_shift": 0.25})
        with self.assertRaises(ValueError):
            resolve_effect_params("color", 0.5, {
                "luma_min": 0.8, "luma_max": 0.2,
                "luma_shift": 0.5})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        for key in ("hsl_hue_shift", "hsl_saturation_shift",
                    "hsl_intensity_shift", "luma_shift"):
            schema = _EFFECT_FINE_PROPS[key]
            self.assertEqual(schema["minimum"], -1.0, key)
            self.assertEqual(schema["maximum"], 1.0, key)
            self.assertEqual(schema["multipleOf"], 0.001, key)
        for key in ("luma_min", "luma_max"):
            schema = _EFFECT_FINE_PROPS[key]
            self.assertEqual(schema["minimum"], 0.0, key)
            self.assertEqual(schema["maximum"], 1.0, key)
        for key in ("hsl_range", "isolate_range"):
            self.assertEqual(
                sorted(_EFFECT_FINE_PROPS[key]["enum"]),
                ["blues", "cyans", "greens", "magentas", "reds",
                 "yellows"], key)


if __name__ == "__main__":
    unittest.main()
