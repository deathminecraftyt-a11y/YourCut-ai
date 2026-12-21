import unittest
from .export_profile import (validate_preset, validate_custom_profile,
                            estimate_size_mb, validate_project_export,
                            validate_consolidated_media, validate_export_plan)

CUSTOM = {"profile_id": "mon-profil", "video_codec": "hevc", "container": "mp4",
          "width": 1920, "height": 1080, "fps_num": 30000, "fps_den": 1001,
          "video_bitrate_mbps": 12.5, "audio_codec": "aac",
          "audio_bitrate_kbps": 192}


class TestExportProfile(unittest.TestCase):
    def test_preset_closed_catalogue(self):
        self.assertFalse(validate_preset("yourcut-shorts")["custom"])
        with self.assertRaises(ValueError):
            validate_preset("rm-rf")

    def test_custom_ok_and_size(self):
        p = validate_custom_profile(CUSTOM)
        self.assertEqual(p["fps"], [30000, 1001])
        self.assertEqual(estimate_size_mb(p, 80), round((12.5 + 0.192) * 10, 3))

    def test_codec_container_incompatible(self):
        for bad in ({"video_codec": "prores_422_hq", "container": "mp4"},
                    {"video_codec": "vp9", "container": "mp4"},
                    {"video_codec": "h264", "container": "wav"}):
            with self.assertRaises(ValueError):
                validate_custom_profile({**CUSTOM, **bad})

    def test_geometry_fps_bitrate_bounds(self):
        for patch in ({"width": 1919}, {"height": 8}, {"fps_num": 17},
                      {"video_bitrate_mbps": 0}, {"audio_bitrate_kbps": 9999},
                      {"script": "evil"}):
            with self.assertRaises(ValueError):
                validate_custom_profile({**CUSTOM, **patch})

    def test_prores_and_audio_only_derived_bitrate(self):
        p = validate_custom_profile({**CUSTOM, "video_codec": "prores_422_hq",
                                     "container": "mov", "audio_codec": "pcm_s24le",
                                     "video_bitrate_mbps": None,
                                     "audio_bitrate_kbps": None})
        self.assertIsNone(estimate_size_mb(p, 60))
        a = validate_custom_profile({"profile_id": "pod", "video_codec": "none",
                                     "container": "wav", "audio_codec": "pcm_s16le"})
        self.assertIsNone(a["width"])
        with self.assertRaises(ValueError):
            validate_custom_profile({"profile_id": "pod", "video_codec": "none",
                                     "container": "wav", "width": 1920})

    def test_project_export_manifest(self):
        m = validate_project_export({"project_id": "yc_demo",
                                     "asset_ids": ["a1", "a2"]})
        self.assertEqual(m["asset_count"], 2)
        for bad in ({"project_id": "p", "asset_ids": ["a1", "a1"]},
                    {"project_id": "p", "asset_ids": ["../etc/passwd"]},
                    {"project_id": "p", "format": "otio", "include_media": True}):
            with self.assertRaises(ValueError):
                validate_project_export(bad)

    def test_consolidated_media_merges_overlaps_with_handles(self):
        r = validate_consolidated_media({"handles_s": 1.0, "clips": [
            {"asset_id": "a1", "in_s": 10, "out_s": 20},
            {"asset_id": "a1", "in_s": 21, "out_s": 25},
            {"asset_id": "a2", "in_s": 0, "out_s": 5}]})
        self.assertEqual(r["segment_count"], 2)
        self.assertEqual(r["segments"][0], {"asset_id": "a1", "in_s": 9.0, "out_s": 26.0})
        self.assertEqual(r["total_media_s"], 23.0)

    def test_full_plan_preset_xor_custom(self):
        plan = validate_export_plan({"custom_profile": CUSTOM, "duration_s": 80,
                                     "project_export": {"project_id": "yc_demo"}})
        self.assertGreater(plan["estimated_size_mb"], 0)
        with self.assertRaises(ValueError):
            validate_export_plan({"preset_id": "yourcut-shorts",
                                  "custom_profile": CUSTOM})
        with self.assertRaises(ValueError):
            validate_export_plan({})


if __name__ == "__main__":
    unittest.main()
