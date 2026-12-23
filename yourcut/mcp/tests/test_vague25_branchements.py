"""Vague 25 — branchements prouvés par exécution mesurée.

Candidates matrice : 688 simulation pellicule (film_look enum
fermé), 691 grain personnalisable (film_grain_strength/mode),
694 fuites de lumière (light_leak_strength/side), 695
scintillement (film_flicker_strength), 522 suppression du
souffle (debreath_strength gate borné), 458 harmonisation de
plans (color_match_apply multi-plans), 774 ProRes (preset
master). Ici : bornes/refus fermés et filtres ; rendu mesuré au
harnais vague25.
"""
import unittest


class PelliculeTest(unittest.TestCase):
    def test_resolve_et_filtres(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        chain = color_filters(resolve_effect_params("color", 0.5, {
            "film_look": "warm_stock",
            "film_grain_strength": 1.0, "film_grain_mode": "mono",
            "film_flicker_strength": 1.0,
            "light_leak_strength": 1.0, "light_leak_side": "left"}))
        self.assertTrue(any("curves=r=" in c for c in chain), chain)
        self.assertTrue(any(
            "noise=c0s=60:c0f=t+u" in c for c in chain), chain)
        self.assertTrue(any(
            "sin(2*PI*t*8)" in c for c in chain), chain)
        self.assertTrue(any(
            "geq=lum='lum(X,Y)+120*(1-X/W)*(1-X/W)'" in c
            for c in chain), chain)
        neutre = color_filters(resolve_effect_params("color", 0.5, {}))
        self.assertFalse(any(
            "noise=" in c or "curves=" in c for c in neutre), neutre)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for extra in ({"film_look": "kodak_2383"},
                      {"film_grain_strength": 1.5},
                      {"film_grain_mode": "argentique"},
                      {"film_flicker_strength": 2},
                      {"light_leak_side": "diagonale"},
                      {"film_expression": "noise(X,Y)"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("effect.add", {**base, **extra})
        Operation("effect.add", {**base, "film_look": "noir_stock",
                                 "film_grain_strength": 0.5})

    def test_schema_mcp_borne(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        self.assertEqual(
            _EFFECT_FINE_PROPS["film_look"]["enum"],
            ["cool_stock", "noir_stock", "off", "warm_stock"])
        self.assertEqual(
            _EFFECT_FINE_PROPS["film_grain_mode"]["enum"],
            ["color", "mono"])
        self.assertEqual(
            _EFFECT_FINE_PROPS["light_leak_side"]["enum"],
            ["left", "right", "top"])

    def test_debreath_borne(self):
        from yourcut.engines.ffmpeg.dialogue import (
            DialogueParams, DialogueRestorer)
        chain = DialogueRestorer.__new__(
            DialogueRestorer)._filter_chain(
                DialogueParams(debreath_strength=1.0))
        self.assertIn("agate=threshold=0.1000:ratio=10.00", chain)
        neutre = DialogueRestorer.__new__(
            DialogueRestorer)._filter_chain(DialogueParams())
        self.assertNotIn("agate=", neutre)
        with self.assertRaises(ValueError):
            DialogueParams(debreath_strength=1.5)


if __name__ == "__main__":
    unittest.main()
