import unittest

from yourcut.catalogue.agent_092.formats import (
    RESOLUTIONS, audio_format_plan, caption_geometry, evidence_gate,
    export_plan, import_assessment)


class TestFormats(unittest.TestCase):
    def test_resolutions_804_809(self):
        self.assertEqual(RESOLUTIONS["720p"], (1280, 720))
        self.assertEqual(RESOLUTIONS["1080p"], (1920, 1080))
        self.assertEqual(RESOLUTIONS["1440p"], (2560, 1440))
        self.assertEqual(RESOLUTIONS["4k"], (3840, 2160))
        self.assertEqual(RESOLUTIONS["5k"], (5120, 2880))
        self.assertEqual(RESOLUTIONS["6k"], (6144, 3456))
        for w, h in RESOLUTIONS.values():
            self.assertEqual(w * 9, h * 16)
            self.assertEqual((w % 2, h % 2), (0, 0))

    def test_status_from_existing_presets_only(self):
        src = dict(source_width=3840, source_height=2160)
        self.assertEqual(export_plan("1080p", **src)["status"],
                         "codee_non_prouvee")
        self.assertEqual(export_plan("4K", **src)["status"],
                         "codee_non_prouvee")
        for label in ("720p", "1440p", "5k", "6k"):
            plan = export_plan(label, **src)
            self.assertEqual(plan["status"], "a_creer", label)
            self.assertEqual(plan["existing_presets"], [])

    def test_upscale_flagged_never_silent(self):
        plan = export_plan("6k", source_width=1920, source_height=1080)
        self.assertTrue(plan["upscale"])
        self.assertAlmostEqual(plan["upscale_factor"], 3.2)
        self.assertFalse(export_plan(
            "720p", source_width=1920, source_height=1080)["upscale"])

    def test_caption_geometry_scales_and_stays_safe(self):
        # Captions skill: 82px at 2560 height, centre 71.5%, width 68%.
        self.assertEqual(caption_geometry(1440, 2560)["font_px"], 82)
        for w, h in RESOLUTIONS.values():
            g = caption_geometry(w, h)
            self.assertTrue(g["safe_zone_ok"])
            self.assertTrue(g["separate_clip"] and not g["burned_in"])
            self.assertEqual(g["max_width_px"], round(0.68 * w))

    def test_import_high_resolution_803(self):
        a = import_assessment(6144, 3456)
        self.assertEqual(a["tier"], "6k+")
        self.assertTrue(a["proxy_recommended"])
        self.assertFalse(a["exceeds_mlt_profile_cap"])
        self.assertTrue(import_assessment(8192, 4320)
                        ["exceeds_mlt_profile_cap"])
        self.assertFalse(import_assessment(1920, 1080)
                         ["proxy_recommended"])

    def test_eac3_801_decode_coded_encode_not_wired(self):
        p = audio_format_plan("E-AC-3", channels=6)
        self.assertEqual(p["status"], "codee_non_prouvee")
        self.assertEqual(p["encode"], "a_creer_preset")

    def test_atmos_802_licence_gate(self):
        p = audio_format_plan("Dolby Atmos", channels=12)
        self.assertEqual(p["status"], "materiel_cloud_licence")
        self.assertEqual(p["channel_format_hint"], "Atmos714")
        p2 = audio_format_plan("atmos", channels=12,
                               licence_acknowledged=True,
                               engine_available=True)
        self.assertEqual(p2["status"], "a_creer")

    def test_evidence_gate_no_probe_no_proof(self):
        self.assertFalse(evidence_gate(None, label="1080p")["proven"])
        bad = {"width": 1280, "height": 720, "sha256": "x"}
        self.assertEqual(evidence_gate(bad, label="1080p")["missing"],
                         ["width", "height"])
        good = {"width": 3840, "height": 2160, "video_codec": "h264",
                "audio_codec": "aac", "sha256": "abc"}
        self.assertTrue(evidence_gate(
            good, label="4k", video_codec="h264",
            audio_codec="aac")["proven"])

    def test_invalid_inputs(self):
        for fn in (lambda: export_plan("8k", source_width=1,
                                       source_height=1),
                   lambda: import_assessment(0, 1080),
                   lambda: audio_format_plan("mp3"),
                   lambda: caption_geometry(0, 720)):
            with self.assertRaises(ValueError):
                fn()


if __name__ == "__main__":
    unittest.main()
