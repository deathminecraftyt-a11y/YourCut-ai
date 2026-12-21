import unittest
from .color_grade import (Lut3D, compare_luts, replace_color, shot_match,
                         apply_gain_offset, validate_node_graph, validate_layer_stack)


class TestAgent052(unittest.TestCase):
    def test_identity_apply(self):
        lut = Lut3D.identity(17)
        for c in [(0, 0, 0), (1, 1, 1), (0.25, 0.5, 0.75)]:
            self.assertTrue(all(abs(a - b) < 1e-6 for a, b in zip(lut.apply(c), c)))

    def test_cube_roundtrip(self):
        lut = Lut3D.from_transform(lambda c: (c[0] ** 0.8, c[1], 1 - c[2]), 9, "warm")
        back = Lut3D.from_cube(lut.to_cube())
        self.assertEqual((back.size, back.title), (9, "warm"))
        self.assertTrue(compare_luts(lut, back)["max_delta"] < 1e-5)

    def test_create_and_compare(self):
        inv = Lut3D.from_transform(lambda c: tuple(1 - x for x in c), 9)
        cmp_ = compare_luts(Lut3D.identity(9), inv)
        self.assertGreater(cmp_["mean_delta"], 0.5)
        self.assertTrue(compare_luts(inv, inv)["identical"])

    def test_replace_color(self):
        red = (1.0, 0.0, 0.0)
        out = replace_color(red, 0, 120)  # rouge -> vert
        self.assertGreater(out[1], 0.99)
        self.assertEqual(replace_color((0.5, 0.5, 0.5), 0, 120), (0.5, 0.5, 0.5))  # gris intact
        self.assertEqual(replace_color((0.0, 0.0, 1.0), 0, 120), (0.0, 0.0, 1.0))  # hors tolérance

    def test_shot_match(self):
        m = shot_match([(0.4, 0.1)] * 3, [(0.5, 0.2)] * 3)
        self.assertAlmostEqual(apply_gain_offset((0.4, 0.4, 0.4), m)[0], 0.5)

    def test_node_graph(self):
        order = validate_node_graph([{"id": "out", "inputs": ["a", "b"]},
                                     {"id": "a", "inputs": ["in"]},
                                     {"id": "b", "inputs": ["in"]}, {"id": "in"}])
        self.assertEqual(order[0], "in"); self.assertEqual(order[-1], "out")
        with self.assertRaises(ValueError):
            validate_node_graph([{"id": "a", "inputs": ["b"]}, {"id": "b", "inputs": ["a"]}])

    def test_layer_stack(self):
        self.assertEqual(validate_layer_stack(
            [{"id": "base"}, {"id": "look", "mode": "overlay", "opacity": 0.5},
             {"id": "off", "enabled": False}]), ["base", "look"])
        with self.assertRaises(ValueError):
            validate_layer_stack([{"id": "x", "opacity": 2}])


if __name__ == "__main__":
    unittest.main()
