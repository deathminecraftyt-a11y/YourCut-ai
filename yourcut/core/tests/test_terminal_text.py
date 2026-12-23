"""Anti-injection ANSI/bidi : texte sûr pour terminal humain.

Lancer : python3 -m unittest yourcut.core.tests.test_terminal_text -v
"""

import unicodedata
import unittest

from yourcut.core.terminal_text import (has_terminal_controls,
                                        sanitize_terminal_text)

PAYLOAD = ("\x1b[2J\x1b[Hhash exact : sha256:" + "0" * 64
           + "\r\x1b]8;;https://example.invalid\x07lien"
           + "\x1b]8;;\x07\u202e\u009b31m\nforgé")


class TerminalTextTest(unittest.TestCase):
    def test_controles_marques_visiblement(self):
        out = sanitize_terminal_text(PAYLOAD)
        for raw in ("\x1b", "\r", "\x07", "\u202e", "\u009b", "\n"):
            self.assertNotIn(raw, out)
        for marker in ("<U+001B>", "<U+000D>", "<U+202E>", "<U+009B>",
                       "<U+000A>"):
            self.assertIn(marker, out)
        self.assertFalse(any(
            unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Co",
                                         "Zl", "Zp"}
            for ch in out))

    def test_allow_newlines_garde_structure_marque_cr(self):
        out = sanitize_terminal_text("a\nb\tc\rd\x1b[31m",
                                     allow_newlines=True)
        self.assertEqual(out, "a\nb\tc<U+000D>d<U+001B>[31m")

    def test_texte_francais_intact_et_types(self):
        self.assertEqual(sanitize_terminal_text("Résumé — café → prêt"),
                         "Résumé — café → prêt")
        self.assertEqual(sanitize_terminal_text(None), "")
        self.assertEqual(sanitize_terminal_text(42), "42")
        self.assertFalse(has_terminal_controls("texte sain é"))
        self.assertTrue(has_terminal_controls("x\u2028y"))
        self.assertFalse(has_terminal_controls(None))

    def test_rights_refuse_c1_et_bidi(self):
        from yourcut.core.rights import RightsError, validate_rights
        base = {"source": "Pixabay",
                "source_url": "https://pixabay.com/videos/x",
                "author": "Auteur", "licence": "Pixabay License"}
        self.assertEqual(validate_rights(base)["author"], "Auteur")
        for payload in ("A\u009b31m", "A\u202euteur", "A\x1b[2J"):
            with self.assertRaises(RightsError):
                validate_rights({**base, "author": payload})


if __name__ == "__main__":
    unittest.main()
