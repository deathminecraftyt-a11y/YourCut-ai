"""Tests unittest du prototype v2 de mapping ``ai_tool`` composite.

Une classe par défaut P1/P2 amendé Q1-Q7 ; formes exactes des
reproductions QA/plan, notes et comptes épinglés (pas de « contient »
là où le contrat promet un ordre ou un nombre).
"""
import json
import unittest

from yourcut.catalogue.ai_tool_mapping_v2 import (
    ALL_CODES, FIXTURES, map_ai_tool, map_many,
)


def strict_json(m):
    return json.loads(json.dumps(m.to_dict(), allow_nan=False))


class TestFixturesCategories(unittest.TestCase):
    def test_fixtures_v1_inchangees(self):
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


class TestP1Orphelins(unittest.TestCase):
    def test_segment_sans_outil_param_conserve(self):
        for raw in ("mode=fullscreen; yourcut.a_x",
                    "(mode=fullscreen); yourcut.a_x"):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertEqual(m.tools, ("a_x",))
                self.assertEqual(dict(m.params), {})
                self.assertEqual(m.note, "mode=fullscreen")
                self.assertEqual(m.codes, ("orphan_param",))
                self.assertTrue(m.ok)

    def test_orphelin_pas_de_conflit_invente(self):
        m = map_ai_tool("mode=fullscreen; yourcut.a_x (mode=window)")
        self.assertEqual(dict(m.params), {"mode": "window"})
        self.assertEqual(m.note, "mode=fullscreen")
        self.assertNotIn("param_conflict", m.codes)

    def test_orphelin_ordre_dans_note_libre(self):
        m = map_ai_tool("a verifier mode=x; yourcut.a_x")
        self.assertEqual(m.note, "a verifier ; mode=x")
        m = map_ai_tool("mode=x a verifier; yourcut.a_x")
        self.assertEqual(m.note, "mode=x ; a verifier")

    def test_orphelins_en_conflit_aucun_param_conflict(self):
        m = map_ai_tool("mode=a mode=b; yourcut.a_x")
        self.assertEqual(m.note, "mode=a ; mode=b")
        self.assertEqual(m.codes, ("orphan_param", "orphan_param"))
        self.assertEqual(dict(m.params), {})

    def test_orphelin_seul_sans_outil(self):
        m = map_ai_tool("mode=fullscreen")
        self.assertEqual(m.tools, ())
        self.assertFalse(m.ok)
        self.assertEqual(m.codes, ("orphan_param", "no_tool_found"))
        self.assertEqual(m.note, "mode=fullscreen")
        self.assertEqual(dict(m.params), {})
        self.assertEqual(m.category, "invalid")

    def test_orphelin_verbatim_pas_coerce(self):
        m = map_ai_tool("code=007; yourcut.a_x")
        self.assertEqual(m.note, "code=007")


class TestP1PointVirguleParenthese(unittest.TestCase):
    def test_conflit_premiere_gardee_une_fois(self):
        for raw in ("yourcut.a_x (kind=audio; kind=image)",
                    "yourcut.a_x (kind=audio;kind=image)"):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertEqual(dict(m.params), {"kind": "audio"})
                self.assertEqual(m.codes.count("param_conflict"), 1)
                self.assertEqual(m.note, "")

    def test_sans_conflit_deux_params(self):
        m = map_ai_tool("yourcut.a_x (kind=audio; mode=x)")
        self.assertEqual(dict(m.params),
                         {"kind": "audio", "mode": "x"})

    def test_note_point_virgule_preservee(self):
        m = map_ai_tool("yourcut.a_x (propose; a verifier)")
        self.assertEqual(m.note, "propose ; a verifier")
        self.assertEqual(dict(m.params), {})


class TestP1SlashEtColle(unittest.TestCase):
    def test_slash_code_et_expanded(self):
        m = map_ai_tool("yourcut.workspace_layout_get/set (proposé)")
        self.assertEqual(m.tools,
                         ("workspace_layout_get", "workspace_layout_set"))
        self.assertEqual(m.codes, ("slash_suffix_expanded",))
        self.assertEqual([r.expanded for r in m.tool_refs],
                         [False, True])
        self.assertEqual([r.segment_index for r in m.tool_refs], [0, 0])
        self.assertTrue(m.ok)

    def test_inventions_codees(self):
        for raw, tools in (
                ("yourcut.foo/set", ("foo", "foo_set")),
                ("yourcut.foo_bar/baz_qux", ("foo_bar", "foo_bar_baz_qux")),
                ("yourcut.effects.glow.apply/set",
                 ("effects.glow.apply", "effects.glow.apply_set"))):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertEqual(m.tools, tools)
                self.assertIn("slash_suffix_expanded", m.codes)
        m = map_ai_tool("yourcut.effects.glow.apply/set")
        self.assertEqual(set(m.codes),
                         {"non_flat_name", "slash_suffix_expanded"})

    def test_colle_erreur_liste_fermee(self):
        for raw, note in (("yourcut.project-create", "-create"),
                          ("yourcut.a_x.", "."),
                          ("yourcut.a_x-foo", "-foo"),
                          ("yourcut.a_x/foo-bar", "-bar"),
                          ("yourcut.a_x/foo.bar", ".bar"),
                          ("yourcut.a_x/", "/"),
                          ("yourcut.a_xéfoo", "éfoo"),
                          ("yourcut.animation.2d", ".2d")):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertFalse(m.ok)
                self.assertEqual(m.codes.count("glued_suffix"), 1)
                self.assertEqual(m.note, note)
                self.assertEqual(m.raw, raw)
                self.assertIn("invalid", m.categories)
                self.assertNotEqual(m.category, "invalid")

    def test_paires_colle_espace(self):
        for raw in ("yourcut.a_x -foo", "yourcut.a_x ."):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertTrue(m.ok)
                self.assertNotIn("glued_suffix", m.codes)
        m = map_ai_tool("yourcut.a_x+yourcut.b_y")
        self.assertTrue(m.ok)
        self.assertNotIn("glued_suffix", m.codes)
        self.assertIn("mentioned_tool_not_promoted", m.codes)
        m = map_ai_tool("yourcut.a_x +yourcut.b_y")
        self.assertTrue(m.ok)
        self.assertIn("mentioned_tool_not_promoted", m.codes)

    def test_ponctuation_phrase_exemptee(self):
        for raw, note in (("yourcut.a_x, propose", "propose"),
                          ("yourcut.a_x: propose", ": propose"),
                          ("yourcut.a_x=foo", "=foo")):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertTrue(m.ok, m.issues)
                self.assertNotIn("glued_suffix", m.codes)
                self.assertEqual(m.note, note)


class TestP1JsonStrictEtGrammaire(unittest.TestCase):
    def test_non_finis_et_exposants_chaines(self):
        for value in ("nan", "inf", "-inf", "1e999", "1e-999", "1e3"):
            with self.subTest(value=value):
                m = map_ai_tool(f"yourcut.a_x v={value}")
                self.assertEqual(m.params["v"], value)
                self.assertIs(type(m.params["v"]), str)
                self.assertTrue(m.ok)
                strict_json(m)

    def test_grammaire_numerique_complete(self):
        cases = {
            "007": "007", "+1": "+1", "1_000": "1_000", "١٢٣": "١٢٣",
            "-0": "-0", ".5": ".5", "5.": "5.", "+1.5": "+1.5",
            "1_0.5": "1_0.5", "007.5": "007.5",
            "0": 0, "-3": -3, "1920": 1920,
            "1.5": 1.5, "0.1": 0.1, "-0.0": -0.0, "0.0": 0.0,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                m = map_ai_tool(f"yourcut.a_x v={text}")
                self.assertEqual(m.params["v"], expected)
                self.assertIs(type(m.params["v"]), type(expected))
                strict_json(m)
        # Sous-débordement décimal ordinaire : chaîne, pas 0.0.
        huge = "9" * 10000
        m = map_ai_tool(f"yourcut.a_x v={huge}")
        self.assertEqual(m.params["v"], huge)
        strict_json(m)
        tiny = "0." + "0" * 400 + "1"
        m = map_ai_tool(f"yourcut.a_x v={tiny}")
        self.assertEqual(m.params["v"], tiny)

    def test_bool_casse_et_cles_majuscules(self):
        m = map_ai_tool("yourcut.a_x flag=TRUE other=False Flag=true")
        self.assertEqual(dict(m.params),
                         {"flag": True, "other": False, "Flag": True})

    def test_invalides_json_strict_raw_type(self):
        for raw in (None, 42, True, b"yourcut.a_x", object(),
                    ["yourcut.x"], {"ai_tool": 1}):
            with self.subTest(raw=type(raw).__name__):
                m = map_ai_tool(raw)
                self.assertFalse(m.ok)
                d = strict_json(m)
                self.assertEqual(d["raw_type"], type(raw).__name__)
        # Discriminant : b"x" et "b'x'" ne se confondent plus.
        self.assertNotEqual(map_ai_tool(b"x").to_dict(),
                            map_ai_tool("b'x'").to_dict())
        self.assertEqual(map_ai_tool(None).to_dict()["raw"], None)
        self.assertEqual(map_ai_tool("None").to_dict()["raw"], "None")
        self.assertEqual(map_ai_tool(b"x").to_dict()["raw"],
                         "<bytes len=1>")
        self.assertEqual(map_ai_tool(["a", "b"]).to_dict()["raw"],
                         "<list len=2>")

    def test_repr_hostile_et_plafonnee(self):
        class Hostile:
            def __repr__(self):
                raise RuntimeError("boom")

        m = map_ai_tool(Hostile())
        self.assertEqual(m.to_dict()["raw"], "<Hostile repr failed>")
        strict_json(m)

        class Bavard:
            def __repr__(self):
                return "x" * 5000

        raw = map_ai_tool(Bavard()).to_dict()["raw"]
        self.assertLessEqual(len(raw), 200)
        self.assertTrue(raw.endswith("…[tronqué]"))


class TestP2NoteSpans(unittest.TestCase):
    def test_entrelacement_intra_segment(self):
        m = map_ai_tool("yourcut.a_x avant (milieu) apres")
        self.assertEqual(m.note, "avant ; milieu ; apres")

    def test_ordre_reel_asset_probe(self):
        m = map_ai_tool(
            "yourcut.asset_probe (a etendre: x) propose")
        self.assertEqual(m.note, "a etendre: x ; propose")

    def test_note_globale_avant_outil(self):
        m = map_ai_tool("note libre; yourcut.a_x (propose)")
        self.assertEqual(m.note, "note libre ; propose")
        m = map_ai_tool("mode=x; yourcut.a_x (propose)")
        self.assertEqual(m.note, "mode=x ; propose")

    def test_notes_identiques_segments_distincts(self):
        m = map_ai_tool("yourcut.a_x (propose); yourcut.b_y (propose)")
        self.assertEqual(m.note, "propose ; propose")

    def test_note_get_set_une_fois(self):
        m = map_ai_tool("yourcut.a_get/set (propose)")
        self.assertEqual(m.note, "propose")
        self.assertEqual([r.note for r in m.tool_refs],
                         ["propose", "propose"])

    def test_queue_et_parenthese_meme_texte_deux_fois(self):
        m = map_ai_tool("yourcut.a_x propose (propose)")
        self.assertEqual(m.note, "propose ; propose")

    def test_parenthese_vide_codee(self):
        m = map_ai_tool("yourcut.a_x ()")
        self.assertEqual(m.codes, ("empty_parentheses",))
        self.assertEqual(m.note, "")
        self.assertTrue(m.ok)

    def test_parentheses_imbriquees_conservees(self):
        m = map_ai_tool("yourcut.a_x (a (b) c)")
        self.assertEqual(m.note, "a (b) c")

    def test_fermante_orpheline_codee_a_sa_place(self):
        m = map_ai_tool("yourcut.a_x (propose))")
        self.assertEqual(m.note, "propose ; )")
        self.assertIn("unbalanced_parentheses", m.codes)

    def test_ouvrante_non_fermee_sans_perte(self):
        m = map_ai_tool("yourcut.project_create (propose")
        self.assertEqual(m.canonical, "project_create")
        self.assertEqual(m.note, "propose")
        self.assertIn("unbalanced_parentheses", m.codes)


class TestP2Mentions(unittest.TestCase):
    def test_demotions_queue_codees(self):
        for raw in ("yourcut.a_x, yourcut.b_y",
                    "yourcut.a_x +yourcut.b_y",
                    "yourcut.a_x\u00a0+\u00a0yourcut.b_y",
                    "yourcut.a_x yourcut.b_y"):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertEqual(m.tools, ("a_x",))
                self.assertEqual(m.mentioned_tools, ("b_y",))
                self.assertEqual(
                    m.codes.count("mentioned_tool_not_promoted"), 1)
                self.assertTrue(m.ok)
                self.assertEqual(m.mentioned_refs[0].origin, "tail")

    def test_alias_parenthese_aucun_code(self):
        m = map_ai_tool(
            "yourcut.project_open (alias propose de yourcut.project_get)")
        self.assertEqual(m.mentioned_tools, ("project_get",))
        self.assertEqual(m.codes, ())
        self.assertEqual(m.mentioned_refs[0].origin, "parenthesized")

    def test_segment_note_intentionnel_aucun_code(self):
        m = map_ai_tool(
            "yourcut.project_create / preset propose "
            "yourcut.format_preset")
        self.assertEqual(m.mentioned_tools, ("format_preset",))
        self.assertEqual(m.codes, ())
        self.assertEqual(m.mentioned_refs[0].origin, "no_tool_segment")
        self.assertEqual(m.mentioned_refs[0].segment_index, 1)

    def test_valeur_param_pas_une_mention(self):
        m = map_ai_tool("yourcut.a_x note=yourcut.b_y")
        self.assertEqual(m.mentioned_tools, ())
        self.assertEqual(m.mentioned_refs, ())
        self.assertEqual(dict(m.params), {"note": "yourcut.b_y"})

    def test_mention_deja_promue(self):
        m = map_ai_tool("yourcut.a_x yourcut.a_x")
        self.assertEqual(m.mentioned_tools, ())
        self.assertEqual(len(m.mentioned_refs), 1)
        self.assertEqual(m.codes, ())

    def test_mention_slash_developpee_codee(self):
        m = map_ai_tool("yourcut.a_x (alias yourcut.b_y/set)")
        self.assertEqual(m.mentioned_tools, ("b_y", "b_y_set"))
        self.assertEqual(m.codes, ("mentioned_slash_expanded",))
        self.assertEqual([r.expanded for r in m.mentioned_refs],
                         [False, True])

    def test_mention_tronquee_codee(self):
        m = map_ai_tool("yourcut.a_x (alias yourcut.project-create)")
        self.assertEqual(m.mentioned_tools, ("project",))
        self.assertEqual(m.codes, ("mentioned_tool_truncated",))
        self.assertTrue(m.mentioned_refs[0].truncated)
        self.assertTrue(m.ok)

    def test_mentions_repetees_un_code_deux_refs(self):
        m = map_ai_tool("yourcut.a_x yourcut.b_y yourcut.b_y")
        self.assertEqual(len(m.mentioned_refs), 2)
        self.assertEqual(m.codes.count("mentioned_tool_not_promoted"), 1)
        self.assertEqual(m.mentioned_tools, ("b_y",))


class TestP2CategorieInvalide(unittest.TestCase):
    def test_no_tool_found_invalid_forme_conservee(self):
        for raw in ("YourCut.project_create", "yourcut.2fa_enable",
                    "texte libre"):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertFalse(m.ok)
                self.assertIn("no_tool_found", m.codes)
                self.assertEqual(m.category, "invalid")
        m = map_ai_tool("texte; autre")
        self.assertEqual(m.categories,
                         ("invalid", "semicolon", "with_note"))
        for raw in ("", "   ", None, 42):
            self.assertEqual(map_ai_tool(raw).categories, ("invalid",))

    def test_glued_categorie_forme_invalid_dans_categories(self):
        m = map_ai_tool("yourcut.a_x-foo")
        self.assertEqual(m.category, "with_note")
        self.assertIn("invalid", m.categories)
        self.assertFalse(m.ok)


class TestP2ConflitsQ1(unittest.TestCase):
    def test_vrai_doublon_fusion_get_set_une_fois(self):
        m = map_ai_tool("yourcut.a_x mode=audio; yourcut.b_get/set "
                        "mode=image")
        self.assertEqual(m.codes.count("param_conflict"), 1)
        self.assertEqual(dict(m.params), {"mode": "audio"})

    def test_exemple_plan_deux_desaccords_distincts(self):
        m = map_ai_tool("yourcut.a_x kind=audio (kind=image); "
                        "yourcut.b_y kind=video")
        self.assertEqual(m.codes.count("param_conflict"), 2)
        messages = [i.message for i in m.issues
                    if i.code == "param_conflict"]
        self.assertIn("'audio'", messages[0])
        self.assertIn("'image'", messages[0])
        self.assertIn("'video'", messages[1])

    def test_citation_distincte_meme_triplet_deux_fois(self):
        m = map_ai_tool("yourcut.a_x kind=audio (kind=image); "
                        "yourcut.b_y kind=image")
        self.assertEqual(m.codes.count("param_conflict"), 2)

    def test_repetition_intra_identique_une_fois(self):
        m = map_ai_tool("yourcut.a_x kind=audio kind=image kind=image")
        self.assertEqual(m.codes.count("param_conflict"), 1)

    def test_types_confondus_signales(self):
        for raw in ("yourcut.a_x mode=1 (mode=true)",
                    "yourcut.a_x mode=1 (mode=1.0)"):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertEqual(m.codes.count("param_conflict"), 1)
                self.assertIs(type(m.params["mode"]), int)
                self.assertEqual(m.params["mode"], 1)

    def test_trois_valeurs_trois_segments_deux_codes(self):
        m = map_ai_tool("yourcut.a_x k=1; yourcut.b_y k=2; "
                        "yourcut.c_z k=3")
        self.assertEqual(m.codes.count("param_conflict"), 2)


class TestP2Quotes(unittest.TestCase):
    def test_espace_protege_valeur_verbatim(self):
        m = map_ai_tool("yourcut.a_x label='a b'")
        self.assertEqual(dict(m.params), {"label": "a b"})
        m = map_ai_tool("yourcut.a_x label='007' flag='true' vide=''")
        self.assertEqual(dict(m.params),
                         {"label": "007", "flag": "true", "vide": ""})
        m = map_ai_tool('yourcut.a_x label="a b"')
        self.assertEqual(dict(m.params), {"label": "a b"})

    def test_structurelles_codees_aucun_param(self):
        for raw, category in (("yourcut.a_x label='a + b'", "plus"),
                              ("yourcut.a_x label='a;b'", "semicolon"),
                              ("yourcut.a_x (label='a (b) c')",
                               "with_note")):
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertNotIn("label", m.params)
                self.assertIn("unbalanced_quote", m.codes)
                self.assertEqual(m.category, category)

    def test_quote_non_fermee_en_note_verbatim(self):
        m = map_ai_tool("yourcut.a_x label='abc")
        self.assertEqual(dict(m.params), {})
        self.assertEqual(m.note, "label='abc")
        self.assertEqual(m.codes, ("unbalanced_quote",))


class TestP2Api(unittest.TestCase):
    def test_segment_index_tous_segments_non_vides(self):
        m = map_ai_tool("note libre; yourcut.a_x; yourcut.b_y")
        self.assertEqual([r.segment_index for r in m.tool_refs], [1, 2])
        m = map_ai_tool("yourcut.a_x;; yourcut.b_y")
        self.assertEqual([r.segment_index for r in m.tool_refs], [0, 1])
        m = map_ai_tool("yourcut.a_x + yourcut.b_y")
        self.assertEqual([r.segment_index for r in m.tool_refs], [0, 1])
        d = strict_json(m)
        self.assertEqual(d["tool_refs"][1]["segment_index"], 1)
        self.assertEqual(d["tool_refs"][1]["expanded"], False)

    def test_raw_mutable_copie_defensive(self):
        source = ["yourcut.x", {"a": [1]}]
        m = map_ai_tool(source)
        source.append("mute")
        source[1]["a"].append(2)
        self.assertEqual(m.raw, ["yourcut.x", {"a": [1]}])
        self.assertIsNot(m.raw, source)
        cycle = []
        cycle.append(cycle)
        m = map_ai_tool(cycle)
        self.assertIs(m.raw[0], m.raw)
        strict_json(m)

    def test_feuille_exotique_par_reference(self):
        class Exotique:
            pass

        feuille = Exotique()
        m = map_ai_tool([feuille])
        self.assertIs(m.raw[0], feuille)

    def test_map_many_gardes(self):
        for bad in ("yourcut.a_x", b"yourcut.a_x", None,
                    {"yourcut.a_x": 1}, {"yourcut.a_x"},
                    frozenset({"yourcut.a_x"}), 42):
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(TypeError):
                    map_many(bad)
        ms = map_many(["yourcut.a_b", "", "yourcut.c_d + yourcut.e_f"])
        self.assertEqual([x.canonical for x in ms], ["a_b", None, "c_d"])
        ms = map_many(x for x in ["yourcut.a_b"])
        self.assertEqual(ms[0].canonical, "a_b")

    def test_params_immuables(self):
        m = map_ai_tool("yourcut.track_add (kind=audio)")
        with self.assertRaises(TypeError):
            m.params["kind"] = "image"
        with self.assertRaises(TypeError):
            m.tool_refs[0].params["kind"] = "image"


class TestInvariants(unittest.TestCase):
    # Oracle indépendant : tokens attendus écrits à la main, jamais la
    # regex de l'implémentation. Chaque token est dans params (clé +
    # valeur), verbatim en note, ou clé+valeur rejetée dans un message.
    CAS = (
        ("yourcut.a_x kind=audio (kind=image)", ("kind=audio", "kind=image")),
        ("mode=fullscreen; yourcut.a_x", ("mode=fullscreen",)),
        ("yourcut.a_x (kind=audio; kind=image)", ("kind=audio", "kind=image")),
        ("yourcut.a_x code=007 ratio=1.5", ("code=007", "ratio=1.5")),
        ("yourcut.a_x label='a b'", ("label='a b'",)),
        ("mode=a mode=b; yourcut.a_x", ("mode=a", "mode=b")),
    )

    def test_aucun_token_perdu(self):
        for raw, tokens in self.CAS:
            m = map_ai_tool(raw)
            messages = " ".join(i.message for i in m.issues)
            for token in tokens:
                key, _, value = token.partition("=")
                value = value.strip("'")
                found = (
                    (key in m.params and str(m.params[key]) == value)
                    or token in m.note
                    or (key in messages and value in messages))
                self.assertTrue(found, (raw, token, m))

    def test_invariants_transverses(self):
        raws = [f[0] for f in FIXTURES] + [c[0] for c in self.CAS] + [
            "", "texte", "yourcut.a_x-foo", "yourcut.foo/set",
            "yourcut.a_x, yourcut.b_y", "mode=x", "yourcut.a_x ()",
            "yourcut.animation.2d",
        ]
        for raw in raws:
            with self.subTest(raw=raw):
                m = map_ai_tool(raw)
                self.assertEqual(m.raw, raw)
                self.assertEqual(
                    m.canonical, m.tools[0] if m.tools else None)
                self.assertEqual(len(set(m.tools)), len(m.tools))
                for key, value in m.params.items():
                    self.assertTrue(any(
                        key in r.params and r.params[key] == value
                        and type(r.params[key]) is type(value)
                        for r in m.tool_refs), (raw, key))
                self.assertTrue(set(m.codes) <= set(ALL_CODES))
                strict_json(m)

    def test_consommateur_filtre_selon_contrat(self):
        """Double de filtrage du contrat consommateur (doc v2)."""
        def utilisables(m):
            if not m.ok:
                return ()
            return tuple(r.name for r in m.tool_refs if not r.expanded)

        self.assertEqual(
            utilisables(map_ai_tool("yourcut.a_get/set")), ("a_get",))
        self.assertEqual(
            utilisables(map_ai_tool("yourcut.project-create")), ())
        self.assertEqual(
            utilisables(map_ai_tool("yourcut.a_x, yourcut.b_y")),
            ("a_x",))
        self.assertEqual(utilisables(map_ai_tool("texte")), ())


if __name__ == "__main__":
    unittest.main()
