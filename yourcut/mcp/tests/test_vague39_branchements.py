"""Vague 39 — compositing, précomp, imbriqué, calques, fusion, animation image.
Candidates 321/322/323/328/329/337 ; rendu mesuré au harnais vague39."""
import unittest

PARAMS = ["composite_multilayer_strength", "precompose_strength",
          "nested_composition_strength", "layer_composite_strength",
          "video_merge_strength", "image_animation_strength"]


class Vague39Test(unittest.TestCase):
    def test_bornes_et_filtres(self):
        from yourcut.core.operations import EFFECT_PARAM_SPECS
        from yourcut.mcp.effect_render import color_filters
        specs = EFFECT_PARAM_SPECS["color"]
        for k in PARAMS:
            self.assertEqual(specs[k], (0.0, 1.0), k)
            chain = color_filters({k: 0.8})
            self.assertTrue(chain, k)
            with self.assertRaises(ValueError):
                color_filters({k: 2.0})

    def test_schema_mcp(self):
        from yourcut.mcp.server import _EFFECT_FINE_PROPS
        for k in PARAMS:
            self.assertIn(k, _EFFECT_FINE_PROPS)
            self.assertEqual(_EFFECT_FINE_PROPS[k]["maximum"], 1.0)

    def test_operation_refuse_hors_bornes(self):
        from yourcut.core.operations import (
            AtomicHistory, Operation, OperationsError)
        state = {"clips": {"c1": {"track_id": "V1",
                                  "asset_id": "a1",
                                  "start_ms": 0,
                                  "duration_ms": 2000,
                                  "gain_db": 0.0}},
                 "captions": {}, "effects": {}}
        hist = AtomicHistory(state)
        with self.assertRaises((OperationsError, ValueError)):
            hist.apply_batch("vague39", [Operation("effect.add", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5,
                "precompose_strength": 2.0})])

    def test_color_update_ne_perd_aucun_parametre(self):
        # Anti-no-op : tout paramètre du schéma color_update doit
        # survivre dans l'opération reconstruite (vague 39 perdu en
        # silence par le tuple fine_keys recopié à la main).
        from yourcut.core.operations import EFFECT_PARAM_SPECS
        from yourcut.mcp.server import McpServer
        srv = McpServer.__new__(McpServer)
        srv._agent_loop = type("L", (), {"current_state": staticmethod(
            lambda pid: {"state": {"effects": {"e1": {
                "effect_kind": "color",
                "params": {"precompose_strength": 0.8},
                "keyframes": {}}}, "clips": {}}})})()
        args = {"project_id": "p1", "effect_id": "e1",
                "clip_id": "c1", "intensity": 0.5}
        exemples = {
            "color_nodes": "n1:brightness=0.2",
            "custom_space": "custom:0.64,0.33;0.30,0.60;"
                            "0.15,0.06;0.3127,0.3290;2.2"}
        for k, bound in EFFECT_PARAM_SPECS["color"].items():
            if k in exemples:
                args[k] = exemples[k]
            elif isinstance(bound, frozenset):
                args[k] = sorted(bound)[0]
            else:
                args[k] = (bound[0] + bound[1]) / 2
        params = srv._operations_for(
            "yourcut.color_update", args)[-1]["params"]
        for k in EFFECT_PARAM_SPECS["color"]:
            self.assertIn(k, params, k)
        # intensity seul : les paramètres existants sont conservés
        params = srv._operations_for("yourcut.color_update", {
            "project_id": "p1", "effect_id": "e1", "clip_id": "c1",
            "intensity": 0.9})[-1]["params"]
        self.assertEqual(params["precompose_strength"], 0.8)


if __name__ == "__main__":
    unittest.main()
