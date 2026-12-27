"""Kinds d'effets Short posables par plan IA (2026-12-22).

Bug bloquant montage complet : le rendu local savait shake /
punch_zoom / whip / flash / rotation / velocity_curve /
reframe_fill, mais core.operations, le pont bundle et le schéma MCP
ne connaissaient que fade/blur/zoom/color — aucun plan approuvé ne
pouvait les poser. Source unique : core.operations.EFFECT_KINDS.
``text_center`` reste non créable (texte non modélisé par
effect.add : le poser serait un no-op silencieux).

Lancer : python3 -m unittest yourcut.mcp.tests.test_montage_effect_kinds -v
"""
import unittest

from yourcut.core.operations import EFFECT_KINDS, Operation
from yourcut.core.read_tools import DEFAULT_EFFECT_CATALOG
from yourcut.mcp.agent_loop import _EFFECT_KINDS as BRIDGE_KINDS
from yourcut.mcp.jobs_render import _EFFECT_KINDS as RENDER_KINDS
from yourcut.mcp.server import _EFFECT_KINDS as MCP_KINDS

SHORT_KINDS = {"shake", "punch_zoom", "rotation", "velocity_curve",
               "flash", "whip", "reframe_fill"}


class EffectKindsTest(unittest.TestCase):
    def test_short_kinds_posables_en_operation(self):
        self.assertTrue(SHORT_KINDS <= EFFECT_KINDS)
        for kind in sorted(EFFECT_KINDS):
            # 339 shape_morph exige ses deux paths bornés (aucune
            # forme devinée) et 243 depth_blur son asset carte de
            # profondeur : kinds non posables à intensity seule.
            extra = ({
                "shape_path_from": "M 0.5 0.15 L 0.85 0.8 L 0.15 0.8 Z",
                "shape_path_to": "M 0.5 0.08 L 0.86 0.29 L 0.86 0.71 "
                                 "L 0.5 0.92 L 0.14 0.71 L 0.14 0.29 Z",
            } if kind == "shape_morph" else
                {"depth_asset_id": "depth_1"}
                if kind == "depth_blur" else {})
            op = Operation("effect.add", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "effect_kind": kind, "intensity": 0.5, **extra})
            self.assertEqual(op.params["effect_kind"], kind)

    def test_source_unique_pont_mcp_rendu(self):
        self.assertEqual(set(MCP_KINDS), EFFECT_KINDS)
        # Pont et rendu acceptent en plus text_center (bundle existant).
        self.assertEqual(BRIDGE_KINDS, EFFECT_KINDS | {"text_center"})
        self.assertEqual(set(RENDER_KINDS), EFFECT_KINDS | {"text_center"})

    def test_text_center_non_creable(self):
        self.assertNotIn("text_center", EFFECT_KINDS)
        with self.assertRaises(Exception):
            Operation("effect.add", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "effect_kind": "text_center", "intensity": 0.5})

    def test_catalogue_lecture_couvre_les_kinds_posables(self):
        ids = {entry["id"] for entry in DEFAULT_EFFECT_CATALOG}
        self.assertTrue(EFFECT_KINDS <= ids)


if __name__ == "__main__":
    unittest.main()


class PreviewRefsBeforeAfterTest(unittest.TestCase):
    """preview_frame après rendu réel : les images avant/après vivent
    dans previews/before-after/art_*.png (kinds before/after_frame).
    Avant correctif : preview_unavailable malgré les fichiers."""

    def test_before_after_refs_trouvees_sans_at_ticks_invente(self):
        import json
        import tempfile
        from pathlib import Path

        from yourcut.core.read_tools import ReadTools

        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "demo.yourcut"
            ba = bundle / "previews" / "before-after"
            ba.mkdir(parents=True)
            (ba / "art_612d1e5c8ffbe658a57846df.png").write_bytes(b"png")
            (ba / "art_d8fd84efffb275faeb652b39.jpg").write_bytes(b"jpg")
            (bundle / "yourcut.json").write_text(json.dumps({
                "format": "yourcut.project", "schema_version": 1,
                "project_id": "yc_demo", "name": "Démo", "revision": 1,
                "settings": {}, "documents": [], "assets": [],
                "timelines": [], "effects": [], "captions": [],
                "previews": [{"id": "art_idx", "kind": "before_frame",
                              "sha256": "x"}],
            }), encoding="utf-8")
            tools = ReadTools(tmp)
            frame = tools.preview_frame({"project_id": "yc_demo"})
            self.assertEqual(frame["preview"]["kind"], "frame")
            sheet = tools.preview_contact_sheet({"project_id": "yc_demo"})
            ids = {f["artifact_id"] for f in sheet["frames"]}
            self.assertIn("preview_art_612d1e5c8ffbe658a57846df", ids)
            for ref in sheet["frames"]:
                self.assertIsNone(ref["at_ticks"], ref)
