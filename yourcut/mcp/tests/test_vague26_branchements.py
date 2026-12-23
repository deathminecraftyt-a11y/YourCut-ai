"""Vague 26 — branchements prouvés par exécution mesurée.

Candidates matrice : 400 espacement des lettres, 402 alignement,
403 couleur, 405 contours, 406 ombres portées, 408 effets
lumineux (style de texte borné text_update, rendu ASS par titre),
646 netteté (sharpen), 651 réduction du bruit (temporal/chroma
denoise). Ici : bornes/refus fermés, ASS émis, projection d'état
canonique avec glow ; rendu mesuré au harnais vague26.
"""
import unittest

BASE = {"text_id": "t1", "track_id": "V1", "start_ms": 0,
        "end_ms": 2000, "text": "BONJOUR"}
STYLE = {"letter_spacing_px": 30, "text_align": "left",
         "text_color": "yellow", "stroke_width_px": 10,
         "shadow_depth_px": 12, "glow_strength": 1.0}


class StyleTexteTest(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("text.set", {**BASE, **STYLE})
        for extra in ({"letter_spacing_px": 99},
                      {"text_align": "justifie"},
                      {"text_color": "#FF00FF"},
                      {"stroke_width_px": 50},
                      {"shadow_depth_px": -1},
                      {"glow_strength": 2},
                      {"text_style": "gras-rouge"}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("text.set", {**BASE, **extra})

    def test_ass_style_dedie(self):
        from yourcut.mcp.title_render import (
            build_titles_ass, parse_bundle_texts)
        doc = {"texts": [{"id": "t1", "track": "V1",
                          "start_ticks": 0,
                          "end_ticks": 254_016_000_000,
                          "text": "BONJOUR", "position": "center",
                          **STYLE}]}
        ass = build_titles_ass(
            parse_bundle_texts(doc, 254_016_000_000), 640, 360)
        self.assertIn("Style: YourCutTitle-t1", ass)
        self.assertIn(",30,0,1,10,12,4,", ass)  # spacing/bord/ombre/align
        self.assertIn(r"\pos(51,180)", ass)
        self.assertIn(r"\blur", ass)
        # Sans style : cartouche historique inchangée.
        doc2 = {"texts": [{**doc["texts"][0]}]}
        for key in STYLE:
            doc2["texts"][0].pop(key)
        ass2 = build_titles_ass(
            parse_bundle_texts(doc2, 254_016_000_000), 640, 360)
        self.assertNotIn("YourCutTitle-t1", ass2)
        self.assertIn("YourCutTitle-center", ass2)

    def test_projection_etat_glow_canonique(self):
        from yourcut.mcp.write_path import project_state_for_plan
        state = {"texts": {"t1": {**BASE, **STYLE}}}
        projected = project_state_for_plan(state)
        self.assertEqual(
            projected["texts"]["t1"]["glow_strength_milli"], 1000)
        self.assertNotIn("glow_strength", projected["texts"]["t1"])

    def test_schema_mcp_borne(self):
        from yourcut.mcp.registry_tools import tool_specs
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.text_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["letter_spacing_px"]["maximum"], 40)
        self.assertEqual(props["text_align"]["enum"],
                         ["left", "center", "right"])
        self.assertEqual(props["text_color"]["enum"],
                         ["white", "royal_blue", "yellow", "red",
                          "black"])
        self.assertEqual(props["stroke_width_px"]["maximum"], 12)
        self.assertEqual(props["shadow_depth_px"]["maximum"], 12)
        self.assertEqual(props["glow_strength"]["maximum"], 1)


if __name__ == "__main__":
    unittest.main()
