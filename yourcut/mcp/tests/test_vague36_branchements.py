"""Vague 36 — branchements prouvés par exécution mesurée.

Candidates matrice : 283 ordre des effets, 284 activation
individuelle, 286 sauvegarde des préréglages, 287 application
multi-clips, 295 masques circulaires, 296 masques elliptiques.
Ici : bornes/refus fermés, état, filtres émis, schéma MCP ;
rendu mesuré au harnais vague36.
"""
import unittest


def _state():
    return {
        "clips": {
            "c1": {"track_id": "V1", "asset_id": "a1",
                   "start_ms": 0, "duration_ms": 2000,
                   "gain_db": 0.0},
            "c2": {"track_id": "V1", "asset_id": "a1",
                   "start_ms": 2000, "duration_ms": 2000,
                   "gain_db": 0.0}},
        "captions": {}, "effects": {}}


class PileEffetsVague36Test(unittest.TestCase):
    def test_ordre_activation_preset_multi_clips(self):
        from yourcut.core.operations import (
            AtomicHistory, Operation)
        hist = AtomicHistory(_state())
        hist.apply_batch("vague36", [
            Operation("effect.add", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5,
                "brightness": 0.4, "effect_order": 10}),
            Operation("effect.add", {
                "effect_id": "e2", "clip_id": "c1",
                "effect_kind": "blur", "intensity": 0.5,
                "effect_order": 20}),
            Operation("effect.reorder", {
                "effect_id": "e2", "clip_id": "c1",
                "effect_order": 5}),
            Operation("effect.set_enabled", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_enabled": False}),
            Operation("effect.preset_save", {
                "preset_id": "p1", "effect_id": "e1"}),
            Operation("effect.preset_apply", {
                "preset_id": "p1", "effect_id": "e3",
                "clip_id": "c2"}),
        ])
        state = hist.state
        self.assertEqual(state["effects"]["e2"]["order"], 5)
        self.assertIs(state["effects"]["e1"]["enabled"], False)
        preset = state["effect_presets"]["p1"]
        self.assertEqual(preset["effect_kind"], "color")
        self.assertEqual(
            preset["params"]["brightness"], 0.4)
        applied = state["effects"]["e3"]
        self.assertEqual(applied["clip_id"], "c2")
        self.assertEqual(applied["params"]["brightness"], 0.4)
        self.assertIs(applied["enabled"], False)
        # Copie profonde : muter l'appliqué ne touche pas le preset.
        applied["params"]["brightness"] = -0.4
        self.assertEqual(
            state["effect_presets"]["p1"]["params"]["brightness"],
            0.4)

    def test_refus_fermes(self):
        from yourcut.core.operations import (
            AtomicHistory, BatchFailed, Operation,
            OperationValidationError)
        for params in (
                {"effect_order": 1000}, {"effect_order": -1},
                {"effect_order": True},
                {"effect_enabled": "oui"},
                {"mask_circle_radius": 2.0},
                {"mask_ellipse_rx": 0.5},
                {"mask_ellipse_ry": 0.5}):
            with self.assertRaises(
                    OperationValidationError, msg=params):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": "color", "intensity": 0.5,
                    **params})
        with self.assertRaises(BatchFailed):
            AtomicHistory(_state()).apply_batch("x", [
                Operation("effect.preset_apply", {
                    "preset_id": "absent", "effect_id": "e9",
                    "clip_id": "c1"})])
        with self.assertRaises(BatchFailed):
            AtomicHistory(_state()).apply_batch("x", [
                Operation("effect.reorder", {
                    "effect_id": "absent", "clip_id": "c1",
                    "effect_order": 1})])

    def test_masques_filtres_et_schema(self):
        from yourcut.core.operations import resolve_effect_params
        from yourcut.mcp.effect_render import color_filters
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"mask_circle_radius": 0.8}))
        self.assertTrue(any("if(lt(W,H),W,H)" in f for f in chain))
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"mask_ellipse_rx": 0.9,
                            "mask_ellipse_ry": 0.4}))
        self.assertTrue(any("0.4500*W" in f for f in chain))
        with self.assertRaises(ValueError):
            color_filters({"mask_circle_radius": 3.0})
        with self.assertRaises(ValueError):
            color_filters({"mask_ellipse_rx": 0.5})
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        specs = {s["name"]: s for s in WRITE_TOOL_SPECS}
        color = specs["yourcut.color_update"][
            "inputSchema"]["properties"]
        for name in ("mask_circle_radius", "mask_ellipse_rx",
                     "mask_ellipse_ry"):
            self.assertEqual(color[name]["maximum"], 1, name)
        for tool in ("yourcut.effect_add",
                     "yourcut.effect_update"):
            props = specs[tool]["inputSchema"]["properties"]
            self.assertEqual(
                props["effect_order"]["maximum"], 999, tool)
            self.assertEqual(
                props["effect_enabled"]["type"], "boolean", tool)
        ops = specs["yourcut.timeline_apply_operations"][
            "inputSchema"]["properties"]["operations"]
        text = str(ops)
        for op in ("effect.reorder", "effect.set_enabled",
                   "effect.preset_save", "effect.preset_apply"):
            self.assertIn(op, text)


if __name__ == "__main__":
    unittest.main()
