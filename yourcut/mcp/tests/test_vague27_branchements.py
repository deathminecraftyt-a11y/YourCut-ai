"""Vague 27 — branchements prouvés par exécution mesurée.

Candidates matrice : 396 choisir les polices, 398 modifier la
taille, 399 modifier la graisse (font_family/font_size_px/
font_weight bornés dans text_update, rendu ASS par titre), 474
corrections sélectives (selective_range + CMYK color_update).
Ici : bornes/refus fermés, ASS émis ; rendu mesuré au harnais
vague27.
"""
import unittest

BASE = {"text_id": "t1", "track_id": "V1", "start_ms": 0,
        "end_ms": 2000, "text": "BONJOUR"}
FONT = {"font_family": "serif", "font_size_px": 96,
        "font_weight": "normal"}


class PoliceTexteTest(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("text.set", {**BASE, **FONT})
        for extra in ({"font_family": "Comic Sans"},
                      {"font_family": "/usr/share/fonts/x.ttf"},
                      {"font_size_px": 8},
                      {"font_size_px": 200},
                      {"font_size_px": 48.5},
                      {"font_weight": "black"},
                      {"font_weight": 900}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("text.set", {**BASE, **extra})

    def test_ass_police_taille_graisse(self):
        from yourcut.mcp.title_render import (
            build_titles_ass, parse_bundle_texts)
        doc = {"texts": [{"id": "t1", "track": "V1",
                          "start_ticks": 0,
                          "end_ticks": 254_016_000_000,
                          "text": "BONJOUR", "position": "center",
                          **FONT}]}
        ass = build_titles_ass(
            parse_bundle_texts(doc, 254_016_000_000), 640, 360)
        self.assertIn(
            "Style: YourCutTitle-t1,DejaVu Serif,96,", ass)
        # Bold ASS = 0 pour normal (défaut historique -1).
        self.assertIn(",0,0,0,0,100,100,0,0,1,", ass)
        doc["texts"][0].update(font_family="mono",
                               font_weight="bold")
        ass2 = build_titles_ass(
            parse_bundle_texts(doc, 254_016_000_000), 640, 360)
        self.assertIn("DejaVu Sans Mono,96,", ass2)
        self.assertIn(",-1,0,0,0,100,100,0,0,1,", ass2)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.registry_tools import tool_specs
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.text_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["font_family"]["enum"],
                         ["sans", "serif", "mono"])
        self.assertEqual(props["font_size_px"]["minimum"], 12)
        self.assertEqual(props["font_size_px"]["maximum"], 160)
        self.assertEqual(props["font_weight"]["enum"],
                         ["normal", "bold"])


if __name__ == "__main__":
    unittest.main()
