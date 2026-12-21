import unittest
from .effects_plan import build_chain, echo_weights, reflection_plan, validate_step


class TestEffectsPlan(unittest.TestCase):
    def test_echo_weights(self):
        self.assertEqual(echo_weights(3, 0.5), [1.0, 0.5, 0.25, 0.125])

    def test_reflection_plan(self):
        p = reflection_plan("asset-1", surface_y=0.8, opacity=0.4, fade=0.5)
        self.assertEqual(p["engine"], "a_creer")
        self.assertEqual(p["steps"][2], {"op": "opacity_gradient", "from": 0.4, "to": 0.2})

    def test_chain_order_and_validation(self):
        c = build_chain("a1", [{"tool": "yourcut.effect_mirror", "params": {"axis": "vertical"}},
                               {"tool": "yourcut.effect_visual_echo", "params": {"count": 3}}],
                        preset_name="miroir-echo")
        self.assertEqual([s["tool"] for s in c["steps"]],
                         ["yourcut.effect_mirror", "yourcut.effect_visual_echo"])

    def test_rejects_shell_and_bounds(self):
        with self.assertRaises(ValueError):
            validate_step("yourcut.effect_mirror", "a1", {"command": "rm"})
        with self.assertRaises(ValueError):
            validate_step("yourcut.effect_duplicate", "a1", {"columns": 99})
        with self.assertRaises(ValueError):
            validate_step("yourcut.effect_mirror", "", {})


if __name__ == "__main__":
    unittest.main()
