import unittest
from datetime import datetime, timezone

from yourcut.catalogue.agent_103.publish_plan import (
    AccountRegistry, ConnectedAccount, PlanError, build_oauth_intention,
    generate_description, generate_hashtags, generate_titles,
    plan_publication, validate_metadata)

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
FUTURE = "2027-01-21T00:00:00+00:00"


def account(platform="x", scopes=("tweet.write",), **kw):
    return ConnectedAccount(platform, "compte-1", "Nlox", scopes,
                            expires_at=FUTURE, **kw)


class TestGeneration(unittest.TestCase):
    def test_hashtags_normalises_dedup_plafond_x(self):
        tags = generate_hashtags(["#Été 2026", "ete2026", "Danse!", "a", "b"], "x")
        self.assertEqual(tags, ("#Ete2026", "#Danse", "#a"))

    def test_titres_deterministes_tronques(self):
        titles = generate_titles("Un gorille danse", ["Koba"], "x")
        self.assertEqual(titles[0], "Un gorille danse")
        self.assertIn("Koba", titles[1])
        long = generate_titles("mot " * 60, platform="x")[0]
        self.assertLessEqual(len(long), 100)

    def test_titre_sans_sujet_refuse(self):
        with self.assertRaises(PlanError):
            generate_titles("  ")

    def test_description_chapitres_hashtags(self):
        d = generate_description("Résumé.", [("00:00", "Intro")],
                                 ["#Shorts"], "youtube")
        self.assertIn("00:00 Intro", d)
        self.assertTrue(d.endswith("#Shorts"))
        with self.assertRaises(PlanError):
            generate_description("x", [("abc", "Intro")])


class TestValidation(unittest.TestCase):
    def test_x_280_total(self):
        self.assertEqual(validate_metadata("x", "Titre", "ok", ["#a"]), [])
        self.assertIn("x_text_too_long",
                      validate_metadata("x", "T", "x" * 300))

    def test_linkedin_et_plateforme_inconnue(self):
        self.assertEqual(validate_metadata("linkedin", "T", "d" * 2000), [])
        with self.assertRaises(PlanError) as ctx:
            validate_metadata("myspace", "T")
        self.assertEqual(ctx.exception.code, "unknown_platform")

    def test_secret_dans_metadonnees(self):
        self.assertIn("secret_in_metadata",
                      validate_metadata("x", "mon token secret"))


class TestComptesOAuth(unittest.TestCase):
    def test_registre_comptes_chaines_revocation(self):
        reg = AccountRegistry()
        reg.add(account("youtube", ("youtube.upload",),
                        channels=("NloxYt", "Nlox Animation")))
        self.assertEqual(reg.channels("youtube", "compte-1"),
                         ("NloxYt", "Nlox Animation"))
        self.assertEqual(len(reg.list("youtube")), 1)
        self.assertTrue(reg.revoke("youtube", "compte-1"))
        with self.assertRaises(PlanError):
            reg.channels("youtube", "compte-1")

    def test_scope_excessif_et_expiration_fail_closed(self):
        with self.assertRaises(PlanError):
            account(scopes=("tweet.write", "admin.all"))
        expired = ConnectedAccount("x", "c", "N", ("tweet.write",))
        self.assertTrue(expired.is_expired(NOW))  # inconnu = expiré
        self.assertFalse(expired.can_publish(NOW))

    def test_intention_oauth_pkce_sans_secret(self):
        intent = build_oauth_intention(
            "linkedin", "https://exemple.fr/callback", "s" * 20, "a" * 43)
        self.assertEqual(intent["code_challenge_method"], "S256")
        self.assertIn("w_member_social", intent["scope"])
        self.assertNotIn("secret", str(intent).lower())
        for bad in [("x", "http://x.fr/cb", "s" * 20, "a" * 43),
                    ("x", "https://x.fr/cb", "court", "a" * 43),
                    ("x", "https://x.fr/cb", "s" * 20, "plain")]:
            with self.assertRaises(PlanError):
                build_oauth_intention(*bad)


class TestPlanPublication(unittest.TestCase):
    def test_refus_sans_qa_ni_accord(self):
        for kw, code in [({}, "qa_required"),
                         ({"qa_passed": True}, "approval_required")]:
            with self.assertRaises(PlanError) as ctx:
                plan_publication("x", account(), "Titre", now=NOW, **kw)
            self.assertEqual(ctx.exception.code, code)

    def test_plan_x_et_linkedin_prets_prives(self):
        plan = plan_publication("x", account(), "Titre", "desc", ["#a"],
                                qa_passed=True, approved=True, now=NOW)
        self.assertEqual(plan["visibility"], "private")
        self.assertEqual(plan["hashtags"], ("#a",))
        li = account("linkedin", ("w_member_social",), channels=("Page Quantum",))
        plan = plan_publication("linkedin", li, "Titre", channel="Page Quantum",
                                qa_passed=True, approved=True, now=NOW)
        self.assertEqual(plan["channel"], "Page Quantum")
        with self.assertRaises(PlanError):
            plan_publication("linkedin", li, "Titre", channel="Autre",
                             qa_passed=True, approved=True, now=NOW)


if __name__ == "__main__":
    unittest.main()
