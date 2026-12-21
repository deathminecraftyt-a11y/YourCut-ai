"""Tests purs du gate P1 interface (plan : docs/catalogue/p1-interface.md).

Aucun accès à craft/ ni web/ : mesures synthétiques + les chiffres réels du
rapport QA captures 2026-12-21 (docs/captures-linux/RAPPORT-CLAIR-SOMBRE.md)
et le thème livré dans yourcut/theme/. Lancer :
    python3 -m unittest yourcut.catalogue.p1_interface.tests.test_p1_interface
"""
import json
import unittest
from pathlib import Path

from yourcut.catalogue.p1_interface.preuves import (
    MesureCapture, bilan_tsv, contraste, fuites_identite, langue_effective,
    mesurer_pixels, pixel_proche, problemes_tokens, variante_vraiment_claire,
    verdict_clair_sombre, verdict_retour_sombre, version_coherente,
)

RACINE = Path(__file__).resolve().parents[4]


class GatePixelTest(unittest.TestCase):
    def test_montage_casse_du_rapport_qa_echoue(self):
        # Chiffres mesurés 2026-12-21 : clair persisté mais rendu sombre.
        sombre = MesureCapture(28.6, 1.3, "0d04ad39724a6afe")
        clair = MesureCapture(34.0, 2.2, "fb40b773d6a2c123")
        verdict = verdict_clair_sombre(sombre, clair)
        self.assertFalse(verdict.ok)
        self.assertEqual(len(verdict.raisons), 2)  # Δ +5,4 et 2,2 % de pixels clairs

    def test_effets_et_audio_du_rapport_qa_passent(self):
        for sombre, clair in [
            (MesureCapture(21.3, 0.9, "3518333d9ef180e4"), MesureCapture(192.3, 79.9, "eeb1ceb8ba871841")),
            (MesureCapture(50.8, 6.7, "0a020680d10e44bb"), MesureCapture(208.4, 86.4, "41d9d2444c8e9288")),
        ]:
            self.assertTrue(verdict_clair_sombre(sombre, clair).ok)

    def test_captures_identiques_echoue_meme_si_claires(self):
        # Le piège des captures 01/02/03 identiques comptées comme 3 preuves.
        meme = MesureCapture(200.0, 80.0, "abc")
        self.assertFalse(verdict_clair_sombre(meme, meme).ok)

    def test_retour_sombre_prouve_aller_retour(self):
        clair = MesureCapture(192.3, 79.9, "clair")
        self.assertTrue(verdict_retour_sombre(clair, MesureCapture(28.6, 1.3, "sombre")).ok)
        self.assertFalse(verdict_retour_sombre(clair, MesureCapture(190.0, 78.0, "toujours-clair")).ok)

    def test_mesurer_pixels_synthetiques(self):
        moyenne, part = mesurer_pixels([(255, 255, 255)] * 3 + [(0, 0, 0)])
        self.assertAlmostEqual(moyenne, 191.25)
        self.assertAlmostEqual(part, 75.0)
        with self.assertRaises(ValueError):
            mesurer_pixels([])

    def test_pixel_proche_du_token_fond_clair(self):
        self.assertTrue(pixel_proche((232, 239, 252), "#e8effc"))
        self.assertFalse(pixel_proche((6, 10, 20), "#e8effc"))  # fond sombre en mode clair


class TokensThemeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        theme = json.loads((RACINE / "yourcut/theme/quantum.royal.json").read_text())
        cls.light, cls.dark = theme["light"], theme["dark"]

    def test_variante_claire_vraiment_claire(self):
        self.assertTrue(variante_vraiment_claire(self.light, self.dark))

    def test_contrastes_aa_des_deux_variantes(self):
        self.assertEqual(problemes_tokens(self.light, "clair"), [])
        self.assertEqual(problemes_tokens(self.dark, "sombre"), [])

    def test_contraste_bornes(self):
        self.assertAlmostEqual(contraste("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(contraste("#1d4ed8", "#1d4ed8"), 1.0)


class CatalogueFrTest(unittest.TestCase):
    def test_bilan_tsv(self):
        texte = (
            "@id\tlanguage.name\tFrançais\n"
            "# commentaire\n"
            "menu\tFile\tFichier\n"
            "menu\tEdit\t\n"
            "menu\tFile\tFichier\n"
            "menu\tExport\tExport\n"
            "ligne cassee\n"
        )
        bilan = bilan_tsv(texte)
        self.assertEqual(bilan.entrees, 5)
        self.assertEqual(bilan.vides, 2)        # vide + ligne cassée
        self.assertEqual(bilan.doublons, 1)
        self.assertEqual(bilan.identiques_source, 1)

    def test_langue_effective(self):
        self.assertEqual(langue_effective("system", "fr_BE.UTF-8"), "fr")
        self.assertEqual(langue_effective("system", None), "en")      # cas QA : attendu
        self.assertEqual(langue_effective("system", "C.UTF-8"), "en")
        self.assertEqual(langue_effective("fr", None), "fr")          # FR actif forcé
        self.assertEqual(langue_effective("fr", "en_US.UTF-8"), "fr")


class IdentiteTest(unittest.TestCase):
    def test_fuites_amont_detectees(self):
        lignes = [
            "YourCut Montage 0.1.0-test",
            "FilmCraft 0.21.1",
            "report at https://github.com/storytold/effectcraft/issues",
            "Untitled.fcproj",
            "Basé sur FilmCraft, licence Apache-2.0",  # attribution : liste blanche
        ]
        self.assertEqual(len(fuites_identite(lignes)), 3)

    def test_version_coherente(self):
        self.assertTrue(version_coherente(
            ["YourCut Montage 0.1.0-test", "YourCut Effets 0.1.0-test"], "0.1.0-test"))
        self.assertFalse(version_coherente(["FilmCraft 0.21.1"], "0.1.0-test"))
        self.assertFalse(version_coherente([], "0.1.0-test"))


class PlanTest(unittest.TestCase):
    def test_plan_present_et_complet(self):
        plan = (RACINE / "docs/catalogue/p1-interface.md").read_text()
        for section in ("Thème clair Montage", "FR actif", "Identité",
                        "Preuve pixel", "Acceptation", "Non vérifié"):
            self.assertIn(section, plan)


if __name__ == "__main__":
    unittest.main()
