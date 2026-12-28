import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.library import LibraryError, search_library
from yourcut.library.catalogue import PRIVATE_ENV


class TestBibliotheque(unittest.TestCase):
    def test_public_musique_sfx_fx_clips(self):
        self.assertGreaterEqual(search_library("", kind="music")["total"], 1)
        self.assertGreaterEqual(search_library("", kind="sound_fx")["total"], 1)
        self.assertEqual(search_library("", kind="fx")["total"], 8)
        self.assertEqual(search_library("", kind="clip")["total"], 6)

    def test_public_aucune_entree_privee(self):
        r = search_library("", limit=100)
        self.assertEqual(r["section"], "public")
        self.assertTrue(all(not e.get("private") for e in r["results"]))
        self.assertEqual(search_library("", kind="voix")["total"], 0)
        self.assertFalse(r["cloud_heberge"])

    def test_prive_exclu_par_defaut_meme_manifeste_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "prive.json"
            p.write_text(json.dumps({"entrees": [{
                "id": "prive-x", "titre": "secret-anime", "type": "voix",
                "categorie": "voix-anime", "tags": ["anime"],
                "licence": "inconnue/non verifiee", "private": True,
                "redistribution": "interdite", "usage_amv": "prive"}]}))
            with mock.patch.dict(os.environ, {PRIVATE_ENV: str(p)}):
                self.assertEqual(
                    search_library("secret-anime")["total"], 0)
                r = search_library("secret-anime", private=True)
                self.assertEqual(r["section"], "private")
                self.assertEqual(r["total"], 1)
                self.assertIn("redistribution interdite", r["note_fr"])

    def test_prive_sans_manifeste_refuse(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(LibraryError) as ctx:
                search_library("x", private=True)
            self.assertEqual(ctx.exception.code,
                             "private_library_unavailable")

    def test_filtres(self):
        r = search_library("", kind="clip", orientation="horizontal")
        self.assertGreaterEqual(r["total"], 1)
        r = search_library("", kind="musique", licence="CC BY")
        self.assertGreaterEqual(r["total"], 1)
        self.assertTrue(all("CC BY" in e["licence"]
                            for e in r["results"]))


if __name__ == "__main__":
    unittest.main()
