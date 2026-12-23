"""Vague 28 — branchements prouvés par exécution mesurée.

Candidates matrice : 401 espacement des lignes, 404 dégradés de
texte, 407 reflets (line_spacing_px/text_gradient/
reflection_strength bornés dans text_update, rendu ASS), 692
halation et 693 bloom cinématographique (halation_strength/
bloom_strength bornés dans color_update, geq voisin construit
par le moteur). Ici : bornes/refus fermés, ASS/filtres émis ;
rendu mesuré au harnais vague28.
"""
import unittest

BASE = {"text_id": "t1", "track_id": "V1", "start_ms": 0,
        "end_ms": 2000, "text": "BONJOUR\nMONDE"}
STYLE = {"line_spacing_px": 40, "text_gradient": "royal_violet",
         "reflection_strength": 0.8}


class TexteVague28Test(unittest.TestCase):
    def test_operation_et_refus_fermes(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("text.set", {**BASE, **STYLE})
        for extra in ({"line_spacing_px": -1},
                      {"line_spacing_px": 81},
                      {"line_spacing_px": 20.5},
                      {"text_gradient": "rainbow"},
                      {"text_gradient": "#FF0000"},
                      {"reflection_strength": 1.5},
                      {"reflection_strength": -0.1}):
            with self.assertRaises(OperationValidationError,
                                   msg=extra):
                Operation("text.set", {**BASE, **extra})

    def test_ass_espacement_degrade_reflet(self):
        from yourcut.mcp.title_render import (
            TitleRenderError, build_titles_ass, parse_bundle_texts)
        doc = {"texts": [{"id": "t1", "track": "V1",
                          "start_ticks": 0,
                          "end_ticks": 254_016_000_000,
                          "text": "BONJOUR\nMONDE",
                          "position": "center",
                          "font_size_px": 64, **STYLE}]}
        ass = build_titles_ass(
            parse_bundle_texts(doc, 254_016_000_000), 640, 360)
        # Espacement : un événement par ligne, pas 120 px
        # (64*1,25 + 40) autour du centre 180.
        self.assertIn(r"\pos(320,120)", ass)
        self.assertIn(r"\pos(320,240)", ass)
        # Dégradé royal_violet : première lettre bleu royal
        # ASS BGR EB6325, dernière violet EA3393.
        self.assertIn(r"{\1c&HEB6325&}B", ass)
        self.assertIn(r"{\1c&HEA3393&}E", ass)
        # Reflet retourné sous le titre.
        self.assertIn(r"\frx180", ass)
        # Combinaison mot par mot refusée honnêtement.
        doc["texts"][0]["reveal"] = "word_by_word"
        with self.assertRaises(TitleRenderError):
            parse_bundle_texts(doc, 254_016_000_000)

    def test_schema_mcp_borne(self):
        from yourcut.mcp.registry_tools import tool_specs
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.text_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["line_spacing_px"]["maximum"], 80)
        self.assertEqual(props["text_gradient"]["enum"],
                         ["off", "royal_violet", "sunset", "gold"])
        self.assertEqual(
            props["reflection_strength"]["maximum"], 1)


class CouleurVague28Test(unittest.TestCase):
    def test_operation_et_filtres(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError,
            resolve_effect_params)
        from yourcut.mcp.effect_render import color_filters
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "halation_strength": 0.9, "bloom_strength": 0.7})
        with self.assertRaises(OperationValidationError):
            Operation("effect.add", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5,
                "halation_strength": 2.0})
        resolved = resolve_effect_params(
            "color", 0.5, {"halation_strength": 1.0})
        # Paramètre fin explicite : legacy intensity neutralisée.
        self.assertEqual(resolved["saturation_amount"], 1.0)
        chain = color_filters(resolved)
        halation = [f for f in chain if "yuv444p" in f]
        self.assertEqual(len(halation), 1)
        self.assertIn("cr='clip(cr(X,Y)+0.55*", halation[0])
        chain = color_filters(resolve_effect_params(
            "color", 0.5, {"bloom_strength": 1.0}))
        bloom = [f for f in chain if f.startswith("geq=")]
        self.assertEqual(len(bloom), 1)
        self.assertIn(":cb='cb(X,Y)':cr='cr(X,Y)'", bloom[0])
        with self.assertRaises(ValueError):
            color_filters({"halation_strength": 3.0})
        with self.assertRaises(ValueError):
            color_filters({"bloom_strength": -1.0})


if __name__ == "__main__":
    unittest.main()
