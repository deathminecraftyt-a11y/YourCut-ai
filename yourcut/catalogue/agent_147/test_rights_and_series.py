import unittest
from datetime import date

from yourcut.catalogue.agent_147.rights_and_series import (
    assess_adobe, assess_licence, check_publication, check_usage_rights,
    plan_duplication, plan_language_versions, plan_series)

ON = date(2026, 12, 21)
GOOD = {"licence": "CC-BY-4.0", "expires_on": "2027-12-31",
        "territories": ["BE", "FR"], "commercial": True,
        "languages": ["fr", "en"]}


class RightsTests(unittest.TestCase):
    def test_free_text_only_blocked(self):  # état actuel assets.py
        r = assess_licence({"licence": "libre de droits"}, ON)
        self.assertTrue(r["blocked"])

    def test_expired_blocked(self):
        self.assertTrue(assess_licence(
            {**GOOD, "expires_on": "2026-01-01"}, ON)["blocked"])

    def test_good_licence_ok(self):
        self.assertTrue(assess_licence(GOOD, ON)["ok"])

    def test_usage_territory_and_commercial_and_language(self):
        kw = dict(purpose="publication", language="fr", territory="BE",
                  commercial=True, on=ON)
        self.assertTrue(check_usage_rights(GOOD, **kw)["ok"])
        self.assertFalse(check_usage_rights(GOOD, **{**kw, "territory": "US"})["ok"])
        self.assertFalse(check_usage_rights(
            {**GOOD, "commercial": False}, **kw)["ok"])
        self.assertFalse(check_usage_rights(GOOD, **{**kw, "language": "de"})["ok"])

    def test_usage_unknown_purpose_fail_closed(self):
        with self.assertRaises(ValueError):
            check_usage_rights(GOOD, purpose="vente", language="fr",
                               territory="BE", commercial=False, on=ON)


class PublicationTests(unittest.TestCase):
    def test_all_gates(self):
        base = dict(plan_hash="abc", approved_hash="abc", rights_ok=True,
                    expired=False, already_published=False)
        self.assertTrue(check_publication(**base)["ok"])
        for bad in ({"rights_ok": False}, {"approved_hash": "xyz"},
                    {"approved_hash": None}, {"expired": True},
                    {"already_published": True}):
            self.assertFalse(check_publication(**{**base, **bad})["ok"], bad)


class VersionsSeriesDupTests(unittest.TestCase):
    def test_language_versions_separate_captions(self):
        v = plan_language_versions(["fr", "en-US"])
        self.assertEqual(len(v), 2)
        self.assertFalse(any(x["captions_burned"] for x in v))
        with self.assertRaises(ValueError):
            plan_language_versions(["fr", "fr"])
        with self.assertRaises(ValueError):
            plan_language_versions(["francais"])

    def test_series_bounded_unique(self):
        self.assertEqual(plan_series("shorts", ["e1", "e2"])["episodes"],
                         ["e1", "e2"])
        with self.assertRaises(ValueError):
            plan_series("shorts", ["e1", "e1"])
        with self.assertRaises(ValueError):
            plan_series("", ["e1"])

    def test_duplication_all_or_nothing(self):
        r = plan_duplication(["a", "b", "a"], {"a": "a2", "b": "b2"})
        self.assertEqual(r["clips"], ["a2", "b2", "a2"])
        self.assertFalse(plan_duplication(["a", "b"], {"a": "a2"})["ok"])
        self.assertFalse(plan_duplication(
            ["a", "b"], {"a": "x", "b": "x"})["ok"])


class AdobeTests(unittest.TestCase):
    def test_table_honest(self):
        self.assertEqual(assess_adobe("photoshop")["status"], "moteur_separe")
        self.assertEqual(assess_adobe("illustrator")["status"], "a_creer")
        self.assertEqual(assess_adobe("after_effects")["status"],
                         "moteur_separe")
        for app in ("photoshop", "illustrator", "after_effects"):
            self.assertFalse(assess_adobe(app)["dynamic_link"])
        with self.assertRaises(ValueError):
            assess_adobe("premiere")


if __name__ == "__main__":
    unittest.main()
