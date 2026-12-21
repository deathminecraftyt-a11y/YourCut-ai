import struct
import unittest

from .import_parsers import (ImportParseError, parse_ass, parse_cube_lut,
                            parse_edl, parse_srt, parse_transcript, parse_vtt,
                            sniff_font, sniff_interchange)


class TestAgent007(unittest.TestCase):
    def test_srt_vtt_ass(self):
        srt = parse_srt("1\n00:00:01,000 --> 00:00:02,500\nBonjour\n")
        self.assertEqual(srt[0]["end_s"], 2.5)
        vtt = parse_vtt("WEBVTT\n\n00:01.000 --> 00:02.000\n<v Nlox>Salut</v>\n")
        self.assertEqual(vtt[0]["speaker"], "Nlox")
        ass = parse_ass("[Events]\nFormat: Layer, Start, End, Name, Text\n"
                        "Dialogue: 0,0:00:01.00,0:00:02.00,Nlox,{\\b1}Yo\\Nla\n")
        self.assertEqual(ass[0]["text"], "Yo\nla")

    def test_edl_and_transcript(self):
        edl = parse_edl("TITLE: Demo\n001  REEL1 V C 00:00:01:00 00:00:03:00 "
                        "00:00:00:00 00:00:02:00\n")
        self.assertEqual(edl["events"][0]["reel"], "REEL1")
        tr = parse_transcript('{"language":"fr","words":[{"text":"bonjour",'
                              '"start":0,"end":0.5}]}')
        self.assertEqual(tr["words"][0]["text"], "bonjour")
        txt = parse_transcript("[00:01] bonjour\n[00:03] salut\n")
        self.assertEqual(txt["words"][0]["end_s"], 3.0)

    def test_lut_font_sniff(self):
        lut = parse_cube_lut("LUT_3D_SIZE 2\n" + "0 0 0\n" * 8)
        self.assertEqual(lut["entries"], 8)
        font = sniff_font(b"\x00\x01\x00\x00" + struct.pack(">H", 10) + b"\0" * 6)
        self.assertEqual(font["format"], "ttf")
        aaf = sniff_interchange(bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 100, "aaf")
        self.assertEqual(aaf["format"], "aaf")
        self.assertEqual(sniff_interchange(b"<fcpxml/>", "fcpxml")["format"], "fcpxml")

    def test_fail_closed(self):
        for fn, bad in [(parse_srt, "pas de timing"), (parse_vtt, "00:01 --> 00:02\nx"),
                        (parse_ass, "Dialogue: 0,x"), (parse_edl, "TITLE: x\n"),
                        (parse_cube_lut, "LUT_3D_SIZE 2\n0 0 0\n")]:
            with self.assertRaises(ImportParseError):
                fn(bad)
        with self.assertRaises(ImportParseError):
            sniff_font(b"NOPE" + b"\0" * 20)


if __name__ == "__main__":
    unittest.main()
