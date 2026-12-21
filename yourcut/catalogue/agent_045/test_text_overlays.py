import unittest
from .text_overlays import OverlaySpec, choose_font, generique_roll


class TestOverlays(unittest.TestCase):
    def test_bandeau_ok(self):
        d = OverlaySpec("bandeau", "b1", "Nlox — créateur", 0, 3000).to_dict()
        self.assertEqual(d["engine"], "filmcraft_text")
        self.assertEqual(d["font_family"], "Inter")

    def test_bulle_requires_anchor(self):
        with self.assertRaises(ValueError):
            OverlaySpec("bulle", "b2", "Salut !", 0, 2000).validate()
        d = OverlaySpec("bulle", "b2", "Salut !", 0, 2000,
                        anchor_asset_id="perso-1").to_dict()
        self.assertEqual(d["anchor_asset_id"], "perso-1")

    def test_texte_3d_moteur_separe(self):
        d = OverlaySpec("texte_3d", "t3", "QUANTUM", 0, 2000).to_dict()
        self.assertEqual(d["engine"], "separate_3d")

    def test_generique_roll_duree(self):
        d = generique_roll(["Réalisation", "Nlox", ""], 1000, 1000)
        self.assertEqual(d["end_ms"], 3000)
        self.assertTrue(d["scroll"])

    def test_generique_long_non_tronque(self):
        lines = [f"Crédit numéro {i} — nom complet" for i in range(40)]
        d = generique_roll(lines, 0, 500)
        self.assertGreater(len(d["text"]), 500)
        self.assertEqual(d["text"].splitlines(), lines)
        with self.assertRaises(ValueError):
            generique_roll(["x" * 6000], 0, 500)

    def test_police_liste_blanche(self):
        self.assertEqual(choose_font("noto-serif")["font_family"], "Noto Serif")
        with self.assertRaises(ValueError):
            choose_font("/etc/passwd")
        with self.assertRaises(ValueError):
            OverlaySpec("legende", "l1", "x", 0, 1, font_id="comic").validate()

    def test_rejets(self):
        for bad in (OverlaySpec("annotation", "a1", "note", 500, 500,
                                anchor_asset_id="c1"),
                    OverlaySpec("texte_2d", "../evil", "x", 0, 1),
                    OverlaySpec("credits", "c1", "x", 0, 1, x=1.5),
                    OverlaySpec("legende", "l1", "x", 0, 1, scroll=True)):
            with self.assertRaises(ValueError):
                bad.validate()


if __name__ == "__main__":
    unittest.main()
