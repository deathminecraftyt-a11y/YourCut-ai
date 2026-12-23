#!/usr/bin/env python3
"""Tests espace communautaire : validation déclarative, registre, modération.

    python3 -m unittest yourcut.communaute.tests.test_communaute -v
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.communaute import PackError, Registry, RegistryError, validate_pack
from yourcut.communaute.cli import main as cli_main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def sample(**over):
    pack = {
        "schema": "yourcut-community-pack/1", "id": "effet-test",
        "version": "1.0.0", "kind": "visual_effect", "title": "Effet test",
        "description": "Un effet de test communautaire valide.",
        "author": {"name": "Testeuse", "id": "testeuse"},
        "license": "CC-BY-4.0", "rights_declared": True,
        "tags": ["test"], "params": {"vignette": 0.5, "saturation": 1.2},
    }
    pack.update(over)
    return pack


class ValidationTest(unittest.TestCase):
    def test_examples_all_valid_and_cover_kinds(self):
        kinds = set()
        for f in sorted(EXAMPLES.glob("*.json")):
            pack = validate_pack(json.loads(f.read_text(encoding="utf-8")))
            kinds.add(pack["kind"])
        self.assertEqual(kinds, {"visual_effect", "audio_effect", "preset",
                                 "template", "transition", "lut"})

    def test_rejects_code_url_and_unknown(self):
        for bad in (
            sample(params={"script": "rm -rf /"}),
            sample(params={"vignette": 0.5, "url": "https://exemple.invalid/x"}),
            sample(description="Voir https://exemple.invalid pour le code"),
            sample(params={"inconnu": 1}),
            sample(extra="x"),
            sample(id="../evasion"),
            sample(version="1.0"),
            sample(license="Propriétaire"),
            sample(rights_declared=False),
            sample(kind="plugin"),
            sample(params={}),
            sample(params={"vignette": 42}),          # hors bornes
            sample(params={"blend_mode": "difference"}),  # enum fermée
            sample(params={"vignette": True}),         # booléen != nombre
            sample(params={"vignette": float("nan")}),
        ):
            with self.assertRaises(PackError, msg=str(bad)[:80]):
                validate_pack(bad)

    def test_color_normalised_and_bounds_ok(self):
        pack = sample(kind="template",
                      params={"text_color": "#f8fafc", "font_size_px": 12})
        self.assertEqual(validate_pack(pack)["params"]["text_color"], "#F8FAFC")


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = Registry(Path(self.tmp.name) / "reg")

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self):
        for f in sorted(EXAMPLES.glob("*.json")):
            self.reg.publish_file(f)

    def test_publish_search_install_uninstall(self):
        self.seed()
        self.assertEqual(len(self.reg.list_packs()), 6)
        self.assertEqual([e["id"] for e in self.reg.search("royal")],
                         ["titre-royal-glass", "vignette-royale"])
        self.assertEqual([e["id"] for e in self.reg.search("Étalonnage nuit")],
                         ["lut-nuit-bleue"])  # accents ignorés
        self.assertEqual(len(self.reg.list_packs(kind="lut")), 1)
        r = self.reg.install("lut-nuit-bleue")
        self.assertEqual(r["version"], "1.0.0")
        self.assertEqual([i["id"] for i in self.reg.installed()], ["lut-nuit-bleue"])
        self.assertTrue(self.reg.uninstall("lut-nuit-bleue"))
        self.assertFalse(self.reg.uninstall("lut-nuit-bleue"))
        self.assertEqual(self.reg.installed(), [])

    def test_publish_idempotent_but_version_immutable(self):
        self.reg.publish(sample())
        again = self.reg.publish(sample())
        self.assertTrue(again["already_published"])
        with self.assertRaises(RegistryError):
            self.reg.publish(sample(params={"vignette": 0.9}))
        self.reg.publish(sample(version="1.1.0", params={"vignette": 0.9}))
        self.assertEqual(self.reg.install("effet-test")["version"], "1.1.0")
        self.assertEqual(self.reg.install("effet-test", "1.0.0")["version"], "1.0.0")

    def test_tampered_pack_refused(self):
        self.reg.publish(sample())
        path = Path(self.tmp.name) / "reg/packs/effet-test/1.0.0.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["params"]["vignette"] = 0.1
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(RegistryError):
            self.reg.install("effet-test")

    def test_moderation_hide_restore_remove_tombstone(self):
        self.seed()
        self.reg.report("vignette-royale", "Contenu à vérifier", by="visiteur")
        self.reg.moderate("vignette-royale", "hide", reason="vérification", local_owner=True)
        self.assertNotIn("vignette-royale",
                         [e["id"] for e in self.reg.list_packs()])
        self.assertIn("vignette-royale",
                      [e["id"] for e in self.reg.list_packs(include_hidden=True)])
        self.reg.moderate("vignette-royale", "restore", local_owner=True)
        self.assertIn("vignette-royale", [e["id"] for e in self.reg.list_packs()])

        self.reg.install("vignette-royale")
        self.reg.moderate("vignette-royale", "remove", reason="droits tiers", local_owner=True)
        self.assertNotIn("vignette-royale",
                         [e["id"] for e in self.reg.list_packs(include_hidden=True)])
        self.assertEqual(self.reg.installed(), [])  # désinstallé par la suppression
        with self.assertRaises(RegistryError):
            self.reg.install("vignette-royale")
        pack = json.loads((EXAMPLES / "vignette-royale.json").read_text(encoding="utf-8"))
        with self.assertRaises(RegistryError):  # tombstone : pas de republication
            self.reg.publish(pack)

    def test_catalogue_export(self):
        self.seed()
        cat = self.reg.catalogue()
        self.assertEqual(cat["schema"], "yourcut-community-catalogue/1")
        self.assertEqual(len(cat["packs"]), 6)
        for p in cat["packs"]:
            validate_pack({k: v for k, v in p.items()
                           if k not in ("hash", "published_at")})
            self.assertEqual(len(p["hash"]), 64)

    def test_cli_roundtrip(self):
        root = str(Path(self.tmp.name) / "cli-reg")
        self.assertEqual(cli_main(["--root", root, "seed"]), 0)
        self.assertEqual(cli_main(["--root", root, "search", "royal"]), 0)
        self.assertEqual(cli_main(["--root", root, "install", "voix-claire"]), 0)
        self.assertEqual(cli_main(["--root", root, "installed"]), 0)
        self.assertEqual(cli_main(["--root", root, "uninstall", "voix-claire"]), 0)
        self.assertEqual(cli_main(["--root", root, "install", "inconnu"]), 1)
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text(json.dumps(sample(params={"script": "x"})), encoding="utf-8")
        self.assertEqual(cli_main(["--root", root, "publish", str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
