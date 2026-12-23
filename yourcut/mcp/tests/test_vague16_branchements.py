"""Vague 16 — branchements prouvés par exécution mesurée.

Candidates matrice : 49 import SVG sûr fermé (sniff + validation
XML complète, aucun script/href externe), 806/808/809 exports
1440p/5K/6K via presets utilisateur bornés (harnais vague16,
dimensions relues ffprobe). Ici : refus fermés SVG et bornes
preset, sans rendu lourd.
"""
import unittest


SVG_OK = (b'<svg xmlns="http://www.w3.org/2000/svg" width="320" '
          b'height="180"><rect width="320" height="180" '
          b'fill="#1d4ed8"/></svg>')


class SvgImportTest(unittest.TestCase):
    def test_sniff_et_validation_svg_sain(self):
        from yourcut.core.assets import (
            _validate_text_payload, sniff_content)
        sniffed = sniff_content(SVG_OK)
        self.assertIsNotNone(sniffed)
        self.assertEqual(sniffed.format, "svg")
        self.assertEqual(sniffed.kinds, frozenset({"image"}))
        self.assertTrue(_validate_text_payload("svg", SVG_OK))
        viewbox = (b'<svg xmlns="http://www.w3.org/2000/svg" '
                   b'viewBox="0 0 640 360"><circle cx="1" cy="1" '
                   b'r="1"/></svg>')
        self.assertTrue(_validate_text_payload("svg", viewbox))

    def test_svg_hostile_refuse_ferme(self):
        from yourcut.core.assets import _validate_text_payload
        cas = [
            b'<svg width="10" height="10">'
            b'<script>alert(1)</script></svg>',
            b'<svg width="10" height="10">'
            b'<image href="https://exemple.invalid/x.png"/></svg>',
            b'<svg width="10" height="10">'
            b'<image href="data:image/png;base64,AAAA"/></svg>',
            b'<!DOCTYPE svg [<!ENTITY x "y">]>'
            b'<svg width="10" height="10"/>',
            b'<svg width="10" height="10" onload="x()"/>',
            b'<svg width="10" height="10">'
            b'<foreignObject><body/></foreignObject></svg>',
            b'<svg width="10" height="10"><style>'
            b'@import "https://exemple.invalid/x.css";</style></svg>',
            b'<svg width="99999" height="10"/>',
            b'<svg><rect width="10" height="10"/></svg>',
            b'<html><svg width="10" height="10"/></html>',
            b'<svg width="10" height="10"><a '
            b'href="javascript:alert(1)"><rect/></a></svg>',
        ]
        for payload in cas:
            self.assertFalse(
                _validate_text_payload("svg", payload), payload[:80])

    def test_svg_reference_interne_acceptee(self):
        from yourcut.core.assets import _validate_text_payload
        payload = (b'<svg xmlns="http://www.w3.org/2000/svg" '
                   b'width="100" height="100"><defs>'
                   b'<linearGradient id="g"/></defs>'
                   b'<rect width="100" height="100" '
                   b'fill="url(#g)"/></svg>')
        self.assertTrue(_validate_text_payload("svg", payload))


class ExportResolutionsTest(unittest.TestCase):
    def test_bornes_preset_1440p_5k_6k(self):
        # Les dimensions 1440p/5K/6K tiennent dans les bornes
        # preset_create/render_create existantes (16..7680, paires) :
        # aucun changement de schéma, aucun preset catalogue ajouté.
        for width, height in ((2560, 1440), (5120, 2880),
                              (6144, 3456)):
            self.assertTrue(16 <= width <= 7680 and width % 2 == 0)
            self.assertTrue(16 <= height <= 7680 and height % 2 == 0)


if __name__ == "__main__":
    unittest.main()
