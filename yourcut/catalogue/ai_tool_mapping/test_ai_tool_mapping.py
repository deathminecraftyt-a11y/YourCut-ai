"""Tests unittest du prototype de mapping ``ai_tool`` composite."""
import json
import unittest

from yourcut.catalogue.ai_tool_mapping import FIXTURES, map_ai_tool, map_many


class TestFixturesCategories(unittest.TestCase):
    def test_fixtures(self):
        for raw, canonical, tools, params, note, category in FIXTURES:
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertTrue(m.ok, m.issues)
                self.assertEqual(m.raw, raw)
                self.assertEqual(m.canonical, canonical)
                self.assertEqual(m.tools, tools)
                self.assertEqual(dict(m.params), params)
                self.assertEqual(m.note, note)
                self.assertEqual(m.category, category)
                self.assertIn(category, m.categories)

    def test_categories_couvertes(self):
        self.assertEqual(
            {f[5] for f in FIXTURES},
            {"simple", "dotted", "plus", "slash_list", "slash_suffix",
             "semicolon", "with_params", "with_note"})


class TestRegles(unittest.TestCase):
    def test_alias_en_parenthese_mentioned_pas_outil(self):
        m = map_ai_tool("yourcut.project_open (alias propose de yourcut.project_get)")
        self.assertEqual(m.tools, ("project_open",))
        self.assertEqual(m.mentioned_tools, ("project_get",))

    def test_params_par_outil_preserves(self):
        m = map_ai_tool(
            "yourcut.export_encoders_list + "
            "yourcut.export_encoding_plan (preference=hardware)")
        self.assertEqual(dict(m.tool_refs[0].params), {})
        self.assertEqual(dict(m.tool_refs[1].params),
                         {"preference": "hardware"})

    def test_conflit_param_signale_premiere_gardee(self):
        m = map_ai_tool("yourcut.track_add kind=audio (kind=image)")
        self.assertEqual(dict(m.params), {"kind": "audio"})
        self.assertIn("param_conflict", m.codes)
        self.assertTrue(m.ok)  # avertissement, mapping utilisable

    def test_doublon_outil_dedup_ordre_garde(self):
        m = map_ai_tool("yourcut.clip_trim + yourcut.clip_trim")
        self.assertEqual(m.tools, ("clip_trim",))

    def test_pointé_avertissement_non_plat(self):
        m = map_ai_tool("yourcut.effects.glow.apply")
        self.assertTrue(m.ok)
        self.assertIn("non_flat_name", m.codes)

    def test_parenthese_non_fermee_note_pas_perdue(self):
        m = map_ai_tool("yourcut.project_create (propose")
        self.assertEqual(m.canonical, "project_create")
        self.assertEqual(m.note, "propose")
        self.assertIn("unbalanced_parentheses", m.codes)

    def test_invalides_sans_exception_raw_preserve(self):
        for raw in ("", "   ", None, 42, ["yourcut.x"], {"ai_tool": 1}):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertFalse(m.ok)
                self.assertIsNone(m.canonical)
                self.assertEqual(m.tools, ())
                self.assertEqual(m.raw, raw)

    def test_texte_sans_outil_rien_devine(self):
        m = map_ai_tool("a creer cote moteur")
        self.assertFalse(m.ok)
        self.assertIn("no_tool_found", m.codes)
        self.assertEqual(m.note, "a creer cote moteur")

    def test_outil_pas_en_tete_pas_promu(self):
        m = map_ai_tool("lecture via yourcut.project_get existant")
        self.assertFalse(m.ok)
        self.assertEqual(m.mentioned_tools, ("project_get",))

    def test_params_immuables_et_to_dict_json(self):
        m = map_ai_tool("yourcut.track_add (kind=audio)")
        with self.assertRaises(TypeError):
            m.params["kind"] = "image"
        d = json.loads(json.dumps(m.to_dict()))
        self.assertEqual(d["canonical"], "track_add")
        self.assertEqual(d["params"], {"kind": "audio"})
        self.assertEqual(d["raw"], "yourcut.track_add (kind=audio)")

    def test_map_many_ordre(self):
        ms = map_many(["yourcut.a_b", "", "yourcut.c_d + yourcut.e_f"])
        self.assertEqual([m.canonical for m in ms], ["a_b", None, "c_d"])


if __name__ == "__main__":
    unittest.main()
