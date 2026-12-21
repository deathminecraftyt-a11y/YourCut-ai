import struct
import unittest

from yourcut.catalogue.agent_006.import_formats import (
    ImportFormatError, build_import_plan, group_image_sequence, probe_svg)

AID = "asset_" + "A" * 32
GIF = b"GIF89a" + struct.pack("<HH", 16, 8) + b"\x00\x00\x00" \
    + b"\x21\xf9\x04\x00\x0a\x00\x00\x00" * 2 + b";"
PSD = b"8BPS" + struct.pack(">H", 1) + b"\x00" * 6 \
    + struct.pack(">HII", 3, 8, 16) + b"\x00" * 4
DNG = b"II*\x00" + b"\x00" * 20 + b"DNGVersion"


class ImportFormatsTest(unittest.TestCase):
    def test_gif_and_animated(self):
        p = build_import_plan(asset_id=AID, declared_format="gif", sample=GIF)
        self.assertEqual((p["width"], p["animated"], p["tool"]),
                         (16, True, "yourcut.asset_import"))
        a = build_import_plan(asset_id=AID, declared_format="animated",
                              sample=GIF)
        self.assertTrue(a["animated"])

    def test_raw_psd_illustrator(self):
        self.assertEqual(build_import_plan(
            asset_id=AID, declared_format="raw_dng", sample=DNG)["format"],
            "raw_dng")
        with self.assertRaises(ImportFormatError):  # TIFF sans marque DNG
            build_import_plan(asset_id=AID, declared_format="raw_dng",
                              sample=b"II*\x00" + b"\x00" * 30)
        self.assertEqual(build_import_plan(
            asset_id=AID, declared_format="psd", sample=PSD)["height"], 8)
        ai = build_import_plan(asset_id=AID, declared_format="illustrator",
                               sample=b"%PDF-1.6\n")
        self.assertTrue(ai["needs_decoder"])

    def test_svg_safe_and_dangerous(self):
        ok = build_import_plan(
            asset_id=AID, declared_format="svg",
            sample=b'<svg xmlns="http://www.w3.org/2000/svg" '
                   b'viewBox="0 0 10 10"><rect width="10" height="10"/></svg>')
        self.assertTrue(ok["needs_decoder"])
        for bad in (b"<svg><script>alert(1)</script></svg>",
                    b'<svg><image href="https://x.invalid/a.png"/></svg>',
                    b'<svg onload="x()"></svg>'):
            with self.assertRaises(ImportFormatError):
                probe_svg(bad)

    def test_xml_exchange_and_xxe_refused(self):
        p = build_import_plan(asset_id=AID, declared_format="xml",
                              sample=b'<?xml version="1.0"?><xmeml/>')
        self.assertEqual(p["tool"], "yourcut.interchange_import")
        with self.assertRaises(ImportFormatError):
            build_import_plan(
                asset_id=AID, declared_format="xml",
                sample=b'<!DOCTYPE x [<!ENTITY e "v">]><xmeml>&e;</xmeml>')

    def test_sequence_grouping_and_refusals(self):
        seq = group_image_sequence(
            ["shot_0002.png", "shot_0000.png", "shot_0003.png"])
        self.assertEqual((seq["count"], seq["missing"]), (3, [1]))
        plan = build_import_plan(
            asset_id=AID, declared_format="image_sequence", sample=b"",
            sequence_names=["a_001.dng", "a_002.dng"])
        self.assertEqual(plan["tool"],
                         "yourcut.media_import_image_sequence")
        for bad in (["../a_001.png"], ["a_001.png", "a_001.png"],
                    ["a.png"], ["a_001.png", "b_002.png"]):
            with self.assertRaises(ImportFormatError):
                group_image_sequence(bad)

    def test_asset_id_only_no_path(self):
        for bad in ("/tmp/x.gif", "asset_court", ""):
            with self.assertRaises(ImportFormatError):
                build_import_plan(asset_id=bad, declared_format="gif",
                                  sample=GIF)


if __name__ == "__main__":
    unittest.main()
