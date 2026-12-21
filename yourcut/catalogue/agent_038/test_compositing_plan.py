import unittest
from yourcut.catalogue.agent_038.compositing_plan import (
    over, premultiply, unpremultiply, validate_layer_stack, validate_node_graph)

class CompositingPlan(unittest.TestCase):
    def test_premultiply_roundtrip(self):
        self.assertEqual(premultiply((1, 0.5, 0, 0.5)), (0.5, 0.25, 0.0, 0.5))
        r, g, b, a = unpremultiply((0.5, 0.25, 0.0, 0.5))
        self.assertAlmostEqual((r, g, b, a), (1.0, 0.5, 0.0, 0.5))
        self.assertEqual(unpremultiply((0, 0, 0, 0)), (0.0, 0.0, 0.0, 0.0))
    def test_over_opaque_fg_wins_and_transparent_fg_keeps_bg(self):
        self.assertEqual(over((1, 0, 0, 1), (0, 0, 1, 1)), (1.0, 0.0, 0.0, 1.0))
        self.assertEqual(over((1, 0, 0, 0), (0, 0, 1, 1)), (0.0, 0.0, 1.0, 1.0))
        r, g, b, a = over((1, 1, 1, 0.5), (0, 0, 0, 1))
        self.assertAlmostEqual(r, 0.5); self.assertAlmostEqual(a, 1.0)
    def test_layer_stack_order_and_rejections(self):
        layers = [{"asset_id": "bg"}, {"asset_id": "fg", "opacity": 0.5,
                   "blend": "screen", "alpha_mode": "premultiplied"}]
        self.assertEqual(validate_layer_stack(layers), ["bg", "fg"])
        for bad in ([], [{"asset_id": "a/b"}], [{"asset_id": "x"}, {"asset_id": "x"}],
                    [{"asset_id": "x", "opacity": 2}], [{"asset_id": "x", "blend": "zz"}]):
            with self.assertRaises(ValueError):
                validate_layer_stack(bad)
    def test_node_graph_topo_and_cycle(self):
        nodes = [{"node_id": n} for n in ("src", "key", "merge", "out")]
        edges = [{"from_node": "src", "to_node": "key"},
                 {"from_node": "key", "to_node": "merge"},
                 {"from_node": "merge", "to_node": "out"}]
        self.assertEqual(validate_node_graph(nodes, edges),
                         ["src", "key", "merge", "out"])
        with self.assertRaises(ValueError):
            validate_node_graph(nodes, edges + [{"from_node": "out", "to_node": "src"}])
        with self.assertRaises(ValueError):
            validate_node_graph(nodes, [{"from_node": "ghost", "to_node": "out"}])

if __name__ == "__main__":
    unittest.main()
