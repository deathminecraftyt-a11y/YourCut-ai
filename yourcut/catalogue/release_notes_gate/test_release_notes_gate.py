"""Tests de la garde release-notes (fixtures + mutations ciblées).

Lancement, depuis la racine du dépôt :
    python3 -m unittest yourcut.catalogue.release_notes_gate.test_release_notes_gate -v
"""
import unittest
from pathlib import Path

from .gate import evaluate_release_notes, format_report

FIXTURES = Path(__file__).parent / "fixtures"
SHA_A = "a" * 64


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class FixturesTest(unittest.TestCase):
    def test_valide_passe(self):
        result = evaluate_release_notes(load("valide.md"))
        self.assertTrue(result.ok, format_report(result))
        self.assertEqual(result.errors, ())

    def test_msi_explicitement_absent_passe(self):
        result = evaluate_release_notes(load("msi-absent-ok.md"))
        self.assertTrue(result.ok, format_report(result))

    def test_placeholder_refuse(self):
        result = evaluate_release_notes(load("placeholder.md"))
        self.assertFalse(result.ok)
        self.assertIn("PLACEHOLDER", result.codes())

    def test_sha_manquant_par_asset_refuse(self):
        result = evaluate_release_notes(load("sha-manquant.md"))
        self.assertFalse(result.ok)
        self.assertEqual(result.codes().count("SHA_MANQUANT"), 1)
        issue = next(i for i in result.errors if i.code == "SHA_MANQUANT")
        self.assertIn("yourcut-0.1.0-macos-arm64-non-signe.dmg", issue.message)

    def test_msi_sans_nom_hash_run_refuse(self):
        result = evaluate_release_notes(load("msi-sans-nom-hash-run.md"))
        self.assertFalse(result.ok)
        for code in ("MSI_NOM_MANQUANT", "MSI_SHA_MANQUANT",
                     "MSI_RUN_MANQUANT", "PLACEHOLDER"):
            self.assertIn(code, result.codes())

    def test_alpha_et_non_signe_absents_refuses(self):
        result = evaluate_release_notes(load("alpha-non-signe-absent.md"))
        self.assertFalse(result.ok)
        for code in ("ALPHA_ABSENT", "NON_SIGNE_ABSENT", "STABLE_SURPROMIS"):
            self.assertIn(code, result.codes())

    def test_licence_surpromesse_refusee(self):
        result = evaluate_release_notes(load("licence-surpromesse.md"))
        self.assertFalse(result.ok)
        self.assertIn("LICENCE_SURPROMESSE", result.codes())
        self.assertIn("LICENCE_MENTION_ERRONEE", result.codes())


class MutationsTest(unittest.TestCase):
    """Chaque règle isolée, par mutation de la fixture valide."""

    def setUp(self):
        self.valide = load("valide.md")

    def test_retirer_hash_msi_refuse(self):
        texte = self.valide.replace("c" * 64, "voir SHA256SUMS")
        codes = evaluate_release_notes(texte).codes()
        self.assertIn("MSI_SHA_MANQUANT", codes)
        self.assertIn("SHA_MANQUANT", codes)

    def test_retirer_nom_msi_refuse(self):
        texte = self.valide.replace(
            "yourcut-0.1.0-windows-x86_64-non-signe.msi", "MSI non signé")
        self.assertIn("MSI_NOM_MANQUANT",
                      evaluate_release_notes(texte).codes())

    def test_retirer_run_refuse(self):
        texte = self.valide.replace(
            "https://github.com/deathminecraftyt-a11y/YourCut-ai"
            "/actions/runs/12345678901", "run non renseigné")
        self.assertIn("MSI_RUN_MANQUANT",
                      evaluate_release_notes(texte).codes())

    def test_run_id_en_texte_suffit(self):
        texte = self.valide.replace(
            "https://github.com/deathminecraftyt-a11y/YourCut-ai"
            "/actions/runs/12345678901", "run 12345678901")
        self.assertTrue(evaluate_release_notes(texte).ok)

    def test_hash_en_bloc_sha256sums_suffit(self):
        texte = self.valide.replace(
            "| Linux x86_64 | `yourcut-0.1.0-linux-x86_64.tar.gz` | "
            f"`{SHA_A}` |",
            "| Linux x86_64 | `yourcut-0.1.0-linux-x86_64.tar.gz` | "
            "voir ci-dessous |\n\n"
            f"```text\n{SHA_A}  yourcut-0.1.0-linux-x86_64.tar.gz\n```")
        result = evaluate_release_notes(texte)
        self.assertTrue(result.ok, format_report(result))

    def test_alpha_seul_absent_refuse(self):
        texte = self.valide.replace("alpha", "préversion").replace(
            "Alpha", "Préversion")
        self.assertIn("ALPHA_ABSENT", evaluate_release_notes(texte).codes())

    def test_non_signe_seul_absent_refuse(self):
        texte = (self.valide.replace("NON SIGNÉE", "de test")
                 .replace("non signés", "de test")
                 .replace("non-signe", "test"))
        self.assertIn("NON_SIGNE_ABSENT",
                      evaluate_release_notes(texte).codes())

    def test_negations_licence_passent(self):
        texte = self.valide + (
            "\nCe n'est pas un logiciel libre et vous ne pouvez pas "
            "vendre le logiciel. Aucun filigrane obligatoire dans les "
            "vidéos exportées.\n")
        result = evaluate_release_notes(texte)
        self.assertTrue(result.ok, format_report(result))

    def test_base_craft_mit_passe(self):
        texte = self.valide + (
            "\nLa base Craft d'origine, open source sous MIT, reste "
            "réutilisable sans matériel YourCut.\n")
        result = evaluate_release_notes(texte)
        self.assertTrue(result.ok, format_report(result))

    def test_surpromesse_coupee_par_retour_ligne_refusee(self):
        texte = self.valide + "\nVous pouvez vendre le\nlogiciel librement.\n"
        self.assertIn("LICENCE_SURPROMESSE",
                      evaluate_release_notes(texte).codes())

    def test_autolien_pas_un_placeholder(self):
        texte = self.valide + "\nProjet : <https://example.invalid/yourcut>\n"
        result = evaluate_release_notes(texte)
        self.assertTrue(result.ok, format_report(result))

    def test_licence_absente_avertit_sans_refuser(self):
        texte = self.valide.split("## Licence")[0]
        result = evaluate_release_notes(texte)
        self.assertTrue(result.ok, format_report(result))
        self.assertIn("LICENCE_ABSENTE",
                      tuple(w.code for w in result.warnings))


if __name__ == "__main__":
    unittest.main()
