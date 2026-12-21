import unittest
from .logic import (validate_style, validate_position, wrap_lines,
                   check_char_limits, check_durations, linguistic_errors,
                   export_srt, export_vtt, export_ass)

CUES = [{"id": "c1", "start_s": 0.0, "end_s": 2.0, "text": "Bonjour le monde."},
        {"id": "c2", "start_s": 2.5, "end_s": 4.5, "text": "Deuxième ligne ici."}]

class TestAgent067(unittest.TestCase):
    def test_style(self):
        self.assertEqual(validate_style("inter-bold", 3.2)["font_id"], "inter-bold")
        with self.assertRaises(ValueError): validate_style("/etc/passwd", 3.2)
        with self.assertRaises(ValueError): validate_style("inter-bold", 99)
    def test_position(self):
        self.assertTrue(validate_position("bottom", 50, 71.5)["safe"])
        self.assertFalse(validate_position("bottom", 50, 95)["safe"])
    def test_lines_and_limits(self):
        w = wrap_lines("un deux trois quatre cinq", 10, 2)
        self.assertTrue(w["overflow"])
        r = check_char_limits(CUES, max_total=10)
        self.assertTrue(all(x["issues"] for x in r))
    def test_durations(self):
        self.assertEqual(check_durations(CUES)[0]["issues"], [])
        bad = [{"id": "x", "start_s": 0, "end_s": 0.2, "text": "x" * 50}]
        self.assertTrue(check_durations(bad)[0]["issues"])
    def test_linguistic(self):
        cues = [{"id": "a", "text": "le le chat de"},
                {"id": "b", "text": "Bonjour monde."}]
        r = linguistic_errors(cues, dictionary=["bonjour", "monde", "le", "chat", "de"])
        self.assertGreaterEqual(len(r[0]["issues"]), 2)
        self.assertEqual(r[1]["issues"], [])
    def test_exports(self):
        self.assertIn("00:00:00,000 --> 00:00:02,000", export_srt(CUES))
        self.assertTrue(export_vtt(CUES).startswith("WEBVTT"))
        self.assertIn("line:72%", export_vtt(CUES, validate_position("bottom")))
        ass = export_ass(CUES)
        self.assertIn("[V4+ Styles]", ass)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:02.00", ass)
        self.assertNotIn("{\\an8}", export_ass(
            [{"start_s": 0, "end_s": 1, "text": "{\\an8}pirate"}]))

if __name__ == "__main__":
    unittest.main()
