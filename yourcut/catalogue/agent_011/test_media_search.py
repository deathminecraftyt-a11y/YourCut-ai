import unittest

from .media_search import (
    assign_folder, search_by_date, search_by_dominant_color, search_by_folder,
    search_by_person, search_by_resolution, search_by_scene,
    search_by_spoken_words, search_by_visual_content,
)

RECORDS = [
    {"asset_id": "asset_a", "imported_at": "2026-12-01T10:00:00+00:00",
     "probe": {"width": 1920, "height": 1080}, "dominant_rgb": [30, 80, 200],
     "person_ids": ["nlox"], "visual_tags": ["Plage", "coucher de soleil"],
     "transcript_cues": [{"start_s": 1.0, "end_s": 3.0, "text": "Bonjour à tous"}],
     "scenes": [{"index": 0, "start_s": 0.0, "end_s": 4.0, "duration_s": 4.0}],
     "folder_id": "rushes"},
    {"asset_id": "asset_b", "imported_at": "2026-11-01T10:00:00Z",
     "probe": {"width": 1080, "height": 1920}, "dominant_rgb": [220, 40, 40],
     "person_ids": [], "visual_tags": ["ville"],
     "transcript_cues": [{"start_s": 0.0, "end_s": 2.0, "text": "Autre phrase"}],
     "scenes": [{"index": 0, "start_s": 0.0, "end_s": 1.0, "duration_s": 1.0}],
     "folder_id": "rushes"},
]


class MediaSearchTest(unittest.TestCase):
    def test_date(self):
        self.assertEqual([r["asset_id"] for r in search_by_date(
            RECORDS, date_from="2026-11-15T00:00:00Z")], ["asset_a"])
        with self.assertRaises(ValueError):
            search_by_date(RECORDS, date_from="pas-une-date")

    def test_resolution(self):
        self.assertEqual(search_by_resolution(RECORDS, min_width=1920)[0]["asset_id"], "asset_a")
        self.assertEqual(search_by_resolution(RECORDS, orientation="portrait")[0]["asset_id"], "asset_b")

    def test_color(self):
        self.assertEqual(search_by_dominant_color(RECORDS, rgb=[25, 75, 205])[0]["asset_id"], "asset_a")
        with self.assertRaises(ValueError):
            search_by_dominant_color(RECORDS, rgb=[300, 0, 0])

    def test_person_label_only(self):
        self.assertEqual(search_by_person(RECORDS, person_id="nlox")[0]["asset_id"], "asset_a")
        with self.assertRaises(ValueError):
            search_by_person(RECORDS, person_id="../etc/passwd")

    def test_visual_tags_accent_fold(self):
        self.assertEqual(search_by_visual_content(RECORDS, query_tags=["plage"])[0]["asset_id"], "asset_a")

    def test_spoken_words_accent_fold(self):
        hit = search_by_spoken_words(RECORDS, query="bonjour a tous")
        self.assertEqual((hit[0]["asset_id"], hit[0]["start_s"]), ("asset_a", 1.0))

    def test_scene(self):
        self.assertEqual(search_by_scene(RECORDS, min_duration_s=2)[0]["asset_id"], "asset_a")

    def test_folders(self):
        self.assertEqual(search_by_folder(RECORDS), [{"folder_id": "rushes", "count": 2}])
        self.assertEqual(assign_folder(RECORDS, asset_ids=["asset_b"], folder_id="final"),
                         {"folder_id": "final", "asset_ids": ["asset_b"]})
        with self.assertRaises(ValueError):
            assign_folder(RECORDS, asset_ids=["asset_zzz"], folder_id="final")
        with self.assertRaises(ValueError):
            assign_folder(RECORDS, asset_ids=["asset_b"], folder_id="/tmp/x")


if __name__ == "__main__":
    unittest.main()
