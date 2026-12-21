import unittest

from .analysis_logic import (motion_segments, search_segments, sort_media,
                            summarize_segments)

SEGS = [
    {"asset_id": "a1", "start_s": 0, "end_s": 4, "media_kind": "video",
     "text": "Le chat court dans le jardin", "tags": ["animal"]},
    {"asset_id": "a1", "start_s": 4, "end_s": 8, "media_kind": "audio",
     "text": "On entend la pluie sur le toit"},
    {"asset_id": "b2", "start_s": 0, "end_s": 3, "media_kind": "video",
     "text": "Un chien dort près du chat"},
]


class MotionTests(unittest.TestCase):
    def test_segments_merge_and_filter(self):
        samples = [{"t_s": t / 10, "score": s} for t, s in
                   [(0, .1), (5, .9), (10, .8), (30, .9), (60, .1)]]
        out = motion_segments("a1", samples, threshold=.5,
                              min_duration_s=.4, merge_gap_s=2.5)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["start_s"], out[0]["end_s"]), (0.5, 3.0))
        self.assertEqual(out[0]["peak_score"], 0.9)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            motion_segments("../x", [])
        with self.assertRaises(ValueError):
            motion_segments("a1", [{"t_s": 0, "score": 2}])


class SearchTests(unittest.TestCase):
    def test_video_and_audio_accent_insensitive(self):
        self.assertEqual(search_segments("chat jardin", SEGS, "video")[0]
                         ["asset_id"], "a1")
        hits = search_segments("pluie toit", SEGS, "audio")
        self.assertEqual(hits[0]["score"], 1.0)
        self.assertEqual(search_segments("pluie", SEGS, "video"), [])

    def test_empty_query(self):
        with self.assertRaises(ValueError):
            search_segments("le la", SEGS)


class SortTests(unittest.TestCase):
    def test_ranking_deterministic(self):
        out = sort_media([
            {"asset_id": "b", "quality": .5, "relevance": .5, "duration_s": 9},
            {"asset_id": "a", "quality": 1, "relevance": 1, "recency": 1}])
        self.assertEqual([r["asset_id"] for r in out], ["a", "b"])


class SummaryTests(unittest.TestCase):
    def test_extractive_chronological_no_invention(self):
        out = summarize_segments("a1", SEGS[:2], max_items=1)
        self.assertIn(out["segments"][0]["text"], out["summary"])
        self.assertEqual(summarize_segments("a1", [])["summary"], "")


if __name__ == "__main__":
    unittest.main()
