"""Preuve de licence par asset (§2) : validation, crédits, export."""
import unittest

from yourcut.core.rights import (
    RightsError, credits_block, proof_export, proof_markdown,
    risk_flags, validate_rights)

UPPBEAT = {
    "source": "Uppbeat",
    "source_url": "https://uppbeat.io/track/exemple/titre",
    "author": "Artiste Exemple",
    "licence": "Uppbeat Free License",
    "credit": "Music from Uppbeat: https://uppbeat.io/t/exemple/titre",
    "attribution_required": True,
    "retrieved_at": "2026-12-22",
}
SHA = "a" * 64


class ValidateRightsTest(unittest.TestCase):
    def test_preuve_complete_normalisee(self):
        clean = validate_rights(dict(UPPBEAT))
        self.assertEqual(clean["licence"], "Uppbeat Free License")
        self.assertEqual(clean["retrieved_at"], "2026-12-22")

    def test_champs_requis_et_credit_si_attribution(self):
        for missing in ("source", "source_url", "author", "licence",
                        "credit"):
            bad = dict(UPPBEAT)
            del bad[missing]
            with self.assertRaises(RightsError, msg=missing):
                validate_rights(bad)

    def test_url_https_publique_sans_identifiants(self):
        for url in ("http://uppbeat.io/x", "https://user:pw@uppbeat.io/x",
                    "https://localhost/x", "file:///etc/passwd"):
            with self.assertRaises(RightsError, msg=url):
                validate_rights({**UPPBEAT, "source_url": url})

    def test_date_future_et_champ_inconnu_refuses(self):
        with self.assertRaises(RightsError):
            validate_rights({**UPPBEAT, "retrieved_at": "2999-01-01"})
        with self.assertRaises(RightsError):
            validate_rights({**UPPBEAT, "secret": "x"})

    def test_sans_attribution_credit_optionnel(self):
        clean = validate_rights({
            "source": "Pexels", "source_url": "https://pexels.com/v/1",
            "author": "A", "licence": "Pexels License",
            "retrieved_at": "2026-12-22"})
        self.assertNotIn("credit", clean)
        self.assertFalse(clean["attribution_required"])


class CreditsProofTest(unittest.TestCase):
    def entries(self):
        return [
            {"id": "asset_1", "kind": "audio", "sha256": SHA,
             "display_name": "titre.mp3",
             "rights": {**UPPBEAT, "sha256": SHA,
                        "imported_at": "2026-12-22T15:00:00+00:00"}},
            {"id": "asset_2", "kind": "video", "sha256": "b" * 64,
             "rights": {"source": "Pexels",
                        "source_url": "https://pexels.com/v/1",
                        "author": "A", "licence": "Pexels License",
                        "attribution_required": False,
                        "retrieved_at": "2026-12-22"}},
            {"id": "asset_3", "kind": "video", "sha256": "c" * 64,
             "rights": {}},
        ]

    def test_bloc_credits_exact_sans_doublon_ni_invention(self):
        block = credits_block(self.entries() + self.entries()[:1])
        self.assertEqual(
            block,
            "Crédits / Credits:\n" + UPPBEAT["credit"])
        self.assertEqual(credits_block([self.entries()[1]]), "")

    def test_export_preuve_complet_et_trou_signale(self):
        proof = proof_export("yc_demo", self.entries(),
                             exported_at="2026-12-22T16:00:00+00:00")
        first, _second, third = proof["assets"]
        self.assertTrue(first["proof_complete"])
        self.assertEqual(first["sha256"], SHA)
        self.assertEqual(first["source_url"], UPPBEAT["source_url"])
        self.assertFalse(third["proof_complete"])
        self.assertIn("source_url", third["missing"])
        md = proof_markdown(proof)
        for needle in (UPPBEAT["source_url"], UPPBEAT["author"],
                       UPPBEAT["licence"], UPPBEAT["credit"], SHA,
                       "2026-12-22", "INCOMPLÈTE"):
            self.assertIn(needle, md)

    def test_alertes_licences_a_risque(self):
        self.assertEqual(
            risk_flags({"licence": "CC BY-NC-ND 4.0"}),
            ["non_commercial", "no_derivatives"])
        self.assertIn("restricted",
                      risk_flags({"licence": "Mixkit Restricted"}))
        self.assertEqual(risk_flags(UPPBEAT), [])


if __name__ == "__main__":
    unittest.main()
