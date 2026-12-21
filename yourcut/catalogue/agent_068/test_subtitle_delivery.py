import unittest

from .subtitle_delivery import (Cue, delivery_plan, to_ass, to_srt, to_vtt,
                               validate_generation_request)

CUES = [Cue(0, 1200, "Bonjour le monde"), Cue(1300, 2500, "Deuxième ligne")]


class TestSubtitles(unittest.TestCase):
    def test_srt_vtt(self):
        self.assertIn("00:00:00,000 --> 00:00:01,200", to_srt(CUES))
        self.assertTrue(to_vtt(CUES).startswith("WEBVTT"))
        self.assertIn("00:00:01.300", to_vtt(CUES))

    def test_ass_burned_style(self):
        ass = to_ass(CUES)
        self.assertIn("BONJOUR LE MONDE", ass)
        self.assertIn("PlayResY: 1920", ass)

    def test_overlap_refused(self):
        with self.assertRaises(ValueError):
            to_srt([Cue(0, 2000, "a"), Cue(1000, 3000, "b")])

    def test_plans(self):
        e = delivery_plan("embedded", "vid_001", CUES)
        self.assertEqual(e["subtitle_codec"], "mov_text")
        self.assertFalse(e["executed"])
        b = delivery_plan("burned", "vid_001", CUES)
        self.assertIn("irreversible", b["warning"])
        t = delivery_plan("toggleable", "vid_001", CUES, container="mkv")
        self.assertEqual(t["subtitle_codec"], "srt")
        self.assertFalse(t["default_enabled"])

    def test_path_as_asset_refused(self):
        with self.assertRaises(ValueError):
            delivery_plan("embedded", "/etc/passwd", CUES)


class TestGeneration(unittest.TestCase):
    def test_text_to_video_blocked_no_engine(self):
        r = validate_generation_request("text_to_video", "un chat",
                                        cost_acknowledged=True)
        self.assertEqual(r["status"], "blocked_no_engine")
        self.assertTrue(r["approval_required"])

    def test_source_required_and_cost(self):
        with self.assertRaises(ValueError):
            validate_generation_request("extend_video", "continue",
                                        cost_acknowledged=True)
        with self.assertRaises(ValueError):
            validate_generation_request("text_to_video", "x")


if __name__ == "__main__":
    unittest.main()
