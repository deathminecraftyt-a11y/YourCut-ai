"""Tests agent 144 — logique pure productivité créateur (1259-1267)."""
import unittest

from yourcut.catalogue.agent_144.production_board import (
    QA_REQUIRED, dashboard, filter_productions, validate_hierarchy,
    validate_transition)

QA_OK = {k: True for k in QA_REQUIRED}
PRODS = [
    {"id": "p1", "titre": "Short ville", "statut": "en_cours",
     "entites": {"idee": [{"id": "i1"}], "plan": [{"id": "pl1"}]}},
    {"id": "p2", "titre": "Tuto", "statut": "terminee", "entites": {}},
    {"id": "p3", "titre": "Idée danse", "statut": "idee"},
]


class DashboardTests(unittest.TestCase):
    def test_counts_and_style(self):
        d = dashboard(PRODS)
        self.assertEqual((d["total"], d["en_cours"], d["terminees"]), (3, 1, 1))
        self.assertEqual(d["entites"]["idee"], 1)
        self.assertEqual(d["style"]["accent_clair"], "#1D4ED8")

    def test_empty(self):
        self.assertEqual(dashboard([])["total"], 0)

    def test_duplicate_id_fail_closed(self):
        with self.assertRaises(ValueError):
            dashboard(PRODS + [dict(PRODS[0])])

    def test_unknown_status_and_entity_fail_closed(self):
        with self.assertRaises(ValueError):
            dashboard([{"id": "x", "statut": "publiee"}])
        with self.assertRaises(ValueError):
            dashboard([{"id": "x", "statut": "idee",
                        "entites": {"budget": []}}])


class FilterTests(unittest.TestCase):
    def test_en_cours_et_terminees(self):
        self.assertEqual([p["id"] for p in filter_productions(PRODS, "en_cours")],
                         ["p1"])
        self.assertEqual([p["id"] for p in filter_productions(PRODS, "terminee")],
                         ["p2"])

    def test_unknown_filter_fail_closed(self):
        with self.assertRaises(ValueError):
            filter_productions(PRODS, "publiee")


class TransitionTests(unittest.TestCase):
    def test_legal_path(self):
        self.assertEqual(validate_transition("idee", "en_cours"), "en_cours")
        self.assertEqual(validate_transition("terminee", "en_cours"), "en_cours")

    def test_terminee_requires_full_qa(self):
        with self.assertRaises(ValueError):
            validate_transition("en_cours", "terminee")
        partial = dict(QA_OK, visionnage_integral=False)
        with self.assertRaises(ValueError) as ctx:
            validate_transition("en_cours", "terminee", partial)
        self.assertIn("visionnage_integral", str(ctx.exception))
        self.assertEqual(
            validate_transition("en_cours", "terminee", QA_OK), "terminee")

    def test_illegal_and_unknown_fail_closed(self):
        with self.assertRaises(ValueError):
            validate_transition("idee", "terminee", QA_OK)
        with self.assertRaises(ValueError):
            validate_transition("en_cours", "publiee", QA_OK)


ENTITES = {
    "idee": [{"id": "i1"}],
    "script": [{"id": "s1"}],
    "personnage": [{"id": "c1"}, {"id": "c2"}],
    "scene": [{"id": "sc1", "script_id": "s1"}],
    "plan": [{"id": "pl1", "scene_id": "sc1", "personnage_ids": ["c1"],
              "debut_s": 0, "fin_s": 4},
             {"id": "pl2", "scene_id": "sc1", "personnage_ids": ["c1", "c2"],
              "debut_s": 4, "fin_s": 9}],
    "storyboard": [{"id": "sb1", "scene_id": "sc1", "plan_id": "pl1",
                    "personnage_ids": ["c1"]}],
}


class HierarchyTests(unittest.TestCase):
    def test_valid_hierarchy_counts(self):
        counts = validate_hierarchy(ENTITES)
        self.assertEqual((counts["plan"], counts["personnage"]), (2, 2))

    def test_dangling_reference_fail_closed(self):
        bad = {k: [dict(x) for x in v] for k, v in ENTITES.items()}
        bad["storyboard"][0]["personnage_ids"] = ["ghost"]
        with self.assertRaises(ValueError):
            validate_hierarchy(bad)

    def test_overlapping_plans_rejected(self):
        bad = {k: [dict(x) for x in v] for k, v in ENTITES.items()}
        bad["plan"][1]["debut_s"] = 3
        with self.assertRaises(ValueError):
            validate_hierarchy(bad)

    def test_duplicate_and_unknown_kind_fail_closed(self):
        with self.assertRaises(ValueError):
            validate_hierarchy({"idee": [{"id": "i1"}, {"id": "i1"}]})
        with self.assertRaises(ValueError):
            validate_hierarchy({"budget": []})


if __name__ == "__main__":
    unittest.main()
