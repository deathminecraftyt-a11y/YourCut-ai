"""Tests de la garde commit du lot notices (staging exact, refus extra/manquant)."""
import unittest

from yourcut.catalogue.notices_commit_gate_sim import (
    DECLARED_HASHES,
    DECLARED_LOT,
    DECLARED_PATHS,
    check_staging,
)
from yourcut.catalogue.notices_commit_gate_sim import fixtures


class TestManifeste(unittest.TestCase):
    def test_neuf_fichiers_declares(self):
        self.assertEqual(len(DECLARED_LOT), 9)
        self.assertEqual(len(set(DECLARED_PATHS)), 9)
        for path in DECLARED_PATHS:
            self.assertTrue(path.startswith("LICENSES/craft/craft-libs-"), path)

    def test_hash_declares_bien_formes(self):
        for digest in DECLARED_HASHES.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


class TestAcceptation(unittest.TestCase):
    def test_staging_exact_accepte(self):
        result = check_staging(fixtures.exact_staging())
        self.assertTrue(result.ok, result.violations)
        self.assertEqual(result.violations, ())

    def test_ordre_indifferent(self):
        entries = fixtures.exact_staging()[::-1]
        self.assertTrue(check_staging(entries).ok)

    def test_forme_mapping_acceptee(self):
        self.assertTrue(check_staging(dict(DECLARED_LOT)).ok)

    def test_generateur_accepte(self):
        self.assertTrue(check_staging(iter(fixtures.exact_staging())).ok)


class TestRefusExtraManquant(unittest.TestCase):
    def test_extra_refuse(self):
        result = check_staging(fixtures.staging_with_extra())
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("EXTRA_FILE",))
        self.assertEqual(result.violations[0].path, "README.md")

    def test_manquant_refuse(self):
        result = check_staging(fixtures.staging_missing_one())
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("MISSING_FILE",))
        self.assertEqual(result.violations[0].path, DECLARED_PATHS[-1])

    def test_vide_refuse_neuf_manquants(self):
        result = check_staging(fixtures.staging_empty())
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("MISSING_FILE",) * 9)

    def test_extra_et_manquant_cumules(self):
        entries = fixtures.staging_missing_one() + [("LICENSES/craft/autre.txt", "b" * 64)]
        result = check_staging(entries)
        self.assertFalse(result.ok)
        self.assertIn("EXTRA_FILE", result.codes())
        self.assertIn("MISSING_FILE", result.codes())

    def test_fichier_voisin_du_lot_refuse(self):
        # Un autre fichier de LICENSES/craft/ n'est pas dans le lot.
        entries = fixtures.exact_staging() + [
            ("LICENSES/craft/filmcraft-NOTICE.txt", "c" * 64)]
        result = check_staging(entries)
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("EXTRA_FILE",))


class TestRefusHash(unittest.TestCase):
    def test_hash_modifie_refuse(self):
        result = check_staging(fixtures.staging_tampered_hash())
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("HASH_MISMATCH",))

    def test_hash_echanges_entre_fichiers_refuses(self):
        # Deux hash valides du lot mais permutés : refusés tous les deux.
        entries = fixtures.exact_staging()
        (p1, h1), (p2, h2) = entries[0], entries[1]
        self.assertNotEqual(h1, h2)
        entries[0], entries[1] = (p1, h2), (p2, h1)
        result = check_staging(entries)
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("HASH_MISMATCH", "HASH_MISMATCH"))

    def test_hash_majuscules_refuse_pas_normalise(self):
        entries = fixtures.exact_staging()
        path, digest = entries[1]
        entries[1] = (path, digest.upper())
        result = check_staging(entries)
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("HASH_MALFORMED",))

    def test_hash_court_refuse(self):
        entries = fixtures.exact_staging()
        path, _ = entries[0]
        entries[0] = (path, "abcd")
        result = check_staging(entries)
        self.assertEqual(result.codes(), ("HASH_MALFORMED",))

    def test_hash_avec_newline_refuse(self):
        # Le $ de regex tolère un \n final : fullmatch doit le refuser.
        entries = fixtures.exact_staging()
        path, digest = entries[1]
        entries[1] = (path, digest + "\n")
        result = check_staging(entries)
        self.assertEqual(result.codes(), ("HASH_MALFORMED",))

    def test_hash_non_textuel_refuse(self):
        entries = fixtures.exact_staging()
        path, _ = entries[0]
        entries[0] = (path, None)
        result = check_staging(entries)
        self.assertEqual(result.codes(), ("HASH_MALFORMED",))


class TestRefusChemins(unittest.TestCase):
    def test_casse_differente_refusee(self):
        result = check_staging(fixtures.staging_case_variant())
        self.assertFalse(result.ok)
        self.assertIn("EXTRA_FILE", result.codes())
        self.assertIn("MISSING_FILE", result.codes())

    def test_dot_slash_refuse(self):
        result = check_staging(fixtures.staging_dot_slash())
        self.assertFalse(result.ok)
        self.assertIn("PATH_NOT_CANONICAL", result.codes())
        self.assertIn("MISSING_FILE", result.codes())

    def test_chemins_non_canoniques(self):
        mauvais = [
            "/LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt",
            "LICENSES/../LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt",
            "LICENSES//craft/craft-libs-MIT-filmcraft-52b9746.txt",
            "LICENSES\\craft\\craft-libs-MIT-filmcraft-52b9746.txt",
            " LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt",
            "LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt ",
            "LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt/",
            "",
        ]
        for path in mauvais:
            with self.subTest(path=path):
                entries = fixtures.exact_staging() + [(path, "d" * 64)]
                result = check_staging(entries)
                self.assertFalse(result.ok)
                self.assertIn("PATH_NOT_CANONICAL", result.codes())

    def test_lookalike_unicode_refuse(self):
        # 'L' cyrillique en tête : visuellement proche, refusé.
        entries = fixtures.exact_staging()
        path, digest = entries[0]
        entries[0] = ("Л" + path[1:], digest)  # Л cyrillique U+041B
        result = check_staging(entries)
        self.assertFalse(result.ok)
        self.assertIn("PATH_NOT_CANONICAL", result.codes())

    def test_doublon_refuse(self):
        result = check_staging(fixtures.staging_duplicate())
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("DUPLICATE_PATH",))

    def test_doublon_hash_different_refuse(self):
        entries = fixtures.exact_staging()
        path, _ = entries[0]
        result = check_staging(entries + [(path, "e" * 64)])
        self.assertFalse(result.ok)
        self.assertEqual(result.codes(), ("DUPLICATE_PATH",))

    def test_entree_malformee_refusee(self):
        result = check_staging(fixtures.exact_staging() + ["README.md"])
        self.assertFalse(result.ok)
        self.assertIn("ENTRY_MALFORMED", result.codes())


if __name__ == "__main__":
    unittest.main()
