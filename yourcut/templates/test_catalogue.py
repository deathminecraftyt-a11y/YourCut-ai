"""Tests du catalogue UI des templates Quantum Effets (stdlib uniquement).

Lancer : python3 -m unittest yourcut.templates.test_catalogue -v
         (ou python3 -m unittest test_catalogue -v depuis ce dossier)
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# catalogue.py est un module frère sans package : l'ajout de ce dossier
# rend l'import valable depuis la racine du dépôt comme depuis ce dossier.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from catalogue import CatalogueError, WEB_CATALOGUE, build_catalogue, render


class TestCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalogue = build_catalogue()
        cls.by_id = {t["id"]: t for t in cls.catalogue["templates"]}

    def test_six_templates_deux_par_categorie(self) -> None:
        self.assertEqual(len(self.catalogue["templates"]), 6)
        cats = [t["category"] for t in self.catalogue["templates"]]
        for cat in ("title", "lower-third", "outro"):
            self.assertEqual(cats.count(cat), 2, cat)

    def test_catalogue_web_a_jour_sans_derive(self) -> None:
        self.assertTrue(WEB_CATALOGUE.is_file(), "catalogue.py jamais lancé")
        self.assertEqual(WEB_CATALOGUE.read_text(encoding="utf-8"),
                         render(self.catalogue))

    def test_entrees_completes_pour_ui(self) -> None:
        for t in self.catalogue["templates"]:
            self.assertFalse(t["external_assets"], t["id"])
            self.assertEqual([f["label_fr"] for f in t["formats"]],
                             ["16:9", "9:16", "1:1"], t["id"])
            self.assertGreater(t["duration_s_default"], 0, t["id"])
            self.assertTrue(t["props"], t["id"])
            # Skill motion-design-premium : ressorts vidéo uniquement.
            self.assertEqual(t["motion"]["entrance"], "spring", t["id"])
            self.assertGreaterEqual(t["motion"]["damping"][0], 8, t["id"])
            self.assertLessEqual(t["motion"]["damping"][1], 13, t["id"])
            self.assertGreaterEqual(t["motion"]["stiffness"][0], 160, t["id"])
            self.assertLessEqual(t["motion"]["stiffness"][1], 220, t["id"])
            # Entrées décalées (stagger), jamais tout en même temps.
            self.assertGreater(len(t["motion"]["stagger_delays_frames"]), 2,
                               t["id"])
            texts = [e["text"] for e in t["preview"]["elements"]
                     if e["kind"] == "text"]
            self.assertTrue(all(texts), t["id"])

    def test_apercu_depuis_elements_reels(self) -> None:
        source = json.loads((HERE / "title-royal-center.json")
                            .read_text(encoding="utf-8"))
        preview = self.by_id["title-royal-center"]["preview"]["elements"]
        self.assertEqual([e["id"] for e in preview],
                         [e["id"] for e in source["elements"]])
        title = next(e for e in preview if e["id"] == "title")
        self.assertEqual(title["text"], "Le titre de la vidéo")
        self.assertEqual(title["box"],
                         source["elements"][4]["layouts"]["landscape_16_9"])

    def test_sur_titre_outro_cta_present(self) -> None:
        # Régression : « À BIENTÔT » était sur le panneau, pas le sur-titre.
        texts = [e.get("text") for e in
                 self.by_id["outro-royal-cta"]["preview"]["elements"]]
        self.assertIn("À BIENTÔT", texts)

    def test_template_invalide_refuse_ferme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for f in HERE.glob("*.json"):
                shutil.copy(f, folder / f.name)
            broken = json.loads((folder / "title-royal-center.json")
                                .read_text(encoding="utf-8"))
            broken = copy.deepcopy(broken)
            broken["elements"][4]["animation"]["enter"]["easing"] = "linear"
            (folder / "title-royal-center.json").write_text(
                json.dumps(broken), encoding="utf-8")
            with self.assertRaises(CatalogueError):
                build_catalogue(folder)


if __name__ == "__main__":
    unittest.main()
