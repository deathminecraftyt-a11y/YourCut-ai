#!/usr/bin/env python3
"""Tests des templates motion Quantum (unittest, stdlib uniquement).

Lancer : python3 -m unittest yourcut.templates.test_templates -v
         (ou python3 -m unittest test_templates -v depuis ce dossier)
"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# validate_templates.py est un module frère sans package : l'ajout de ce
# dossier rend l'import valable depuis la racine comme depuis ce dossier.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from validate_templates import contrast_ratio, validate_dir, validate_template


def load(template_id: str) -> tuple[dict, str]:
    raw = (HERE / f"{template_id}.json").read_text(encoding="utf-8")
    return json.loads(raw), raw


class TestTemplates(unittest.TestCase):
    def test_dossier_valide(self) -> None:
        self.assertEqual(validate_dir(HERE), [])

    def test_six_templates_deux_par_categorie(self) -> None:
        index = json.loads((HERE / "index.json").read_text(encoding="utf-8"))
        cats = [e["category"] for e in index["templates"]]
        self.assertEqual(len(cats), 6)
        for cat in ("title", "lower-third", "outro"):
            self.assertEqual(cats.count(cat), 2, cat)

    def test_aucun_asset_tiers(self) -> None:
        for path in HERE.glob("*.json"):
            if path.name in {"index.json", "schema.json"}:
                continue
            t = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(t["external_assets"], path.name)
            self.assertEqual(t["assets"], [], path.name)
            self.assertFalse(t["theme"]["font_bundled"], path.name)

    def test_contraste_texte_principal(self) -> None:
        # Blanc cassé sur fond canvas sombre et blanc sur bleu royal : AA+.
        self.assertGreaterEqual(contrast_ratio("#F8FAFC", "#0B1222"), 4.5)
        self.assertGreaterEqual(contrast_ratio("#FFFFFF", "#1D4ED8"), 4.5)
        self.assertGreaterEqual(contrast_ratio("#93C5FD", "#0B1222"), 4.5)

    def test_zone_sure_portrait_rejette_le_bas_plateforme(self) -> None:
        t, raw = load("lower-third-royal-glass")
        broken = copy.deepcopy(t)
        for e in broken["elements"]:
            if e["id"] == "panel":
                e["layouts"]["portrait_9_16"]["y"] = 0.85  # zone UI du bas
        errs = validate_template(broken, raw)
        self.assertTrue(any("zone sûre" in e or "chevauche" in e for e in errs), errs)

    def test_animation_lineaire_rejetee(self) -> None:
        t, raw = load("title-royal-center")
        broken = copy.deepcopy(t)
        broken["elements"][1]["animation"]["enter"]["easing"] = "linear"
        errs = validate_template(broken, raw)
        self.assertTrue(any("non-ressort" in e for e in errs), errs)

    def test_couleur_hors_palette_rejetee(self) -> None:
        t, raw = load("outro-royal-cta")
        broken = copy.deepcopy(t)
        broken["theme"]["tokens"]["accent"] = "#FF00AA"
        errs = validate_template(broken, raw)
        self.assertTrue(any("palette" in e or "ancrage" in e for e in errs), errs)

    def test_url_rejetee(self) -> None:
        t, raw = load("outro-royal-credits")
        errs = validate_template(t, raw + " https://example.invalid/logo.png")
        self.assertTrue(any("asset" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
