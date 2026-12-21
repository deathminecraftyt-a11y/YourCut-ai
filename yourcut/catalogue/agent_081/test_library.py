#!/usr/bin/env python3
"""Tests agent 081 — lancer : python3 -m unittest test_library -v (ici)."""
import unittest

from .library import (Entry, Library, LibraryError, default_library,
                     shape_path)


class TestLibrary(unittest.TestCase):
    def test_default_counts(self):
        lib = default_library()
        self.assertEqual(len(lib.list("shape")), 5)
        self.assertEqual(len(lib.list("icon")), 7)
        self.assertEqual(len(lib.list("emoji")), 8)

    def test_search_accent_insensitive(self):
        lib = default_library()
        self.assertEqual([e.id for e in lib.search("etoile")],
                         ["emoji-etoile", "shape-star"])
        self.assertTrue(lib.search("ICONE", "icon"))

    def test_logo_requires_asset_id_not_path(self):
        lib = Library()
        with self.assertRaises(LibraryError):
            lib.add(Entry("logo-x", "logo", "Logo X"))
        with self.assertRaises(LibraryError):
            lib.add(Entry("logo-y", "logo", "Logo Y",
                          asset_id="/home/user/logo.png"))
        lib.add(Entry("logo-ok", "logo", "Logo OK",
                      asset_id="asset_abc123"))
        self.assertEqual(lib.get("logo-ok").asset_id, "asset_abc123")

    def test_sticker_and_duplicate(self):
        lib = Library()
        lib.add(Entry("sticker-a", "sticker", "Sticker A",
                      asset_id="asset_xyz789"))
        with self.assertRaises(LibraryError):
            lib.add(Entry("sticker-a", "sticker", "Bis",
                          asset_id="asset_xyz789"))

    def test_emoji_validation(self):
        lib = Library()
        with self.assertRaises(LibraryError):
            lib.add(Entry("emoji-bad", "emoji", "Bad", codepoints=(0x41,)))
        lib.add(Entry("emoji-feu", "emoji", "Feu", codepoints=(0x1F525,)))

    def test_shape_path(self):
        self.assertTrue(shape_path("star", 100, 5).endswith("Z"))
        self.assertEqual(shape_path("polygon", 100, 6).count("L"), 5)
        with self.assertRaises(LibraryError):
            shape_path("blob")
        with self.assertRaises(LibraryError):
            shape_path("circle", 0)

    def test_bad_category_and_fill(self):
        lib = Library()
        with self.assertRaises(LibraryError):
            lib.list("nope")
        with self.assertRaises(LibraryError):
            lib.add(Entry("shape-x", "shape", "X", svg_path="M0 0 Z",
                          props={"fill": "red"}))


if __name__ == "__main__":
    unittest.main()
