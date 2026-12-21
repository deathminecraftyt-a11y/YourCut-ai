import os, sys, unittest
from .qc_detect import (subtitle_offscreen, audio_errors, level_too_high,
                       level_too_low, saturation, parasitic_noise,
                       missing_tracks, missing_images, codec_errors, qc_report)

OK_PROBE = {"vcodec": "h264", "acodec": "aac", "sample_rate": 48000,
            "channels": 2, "duration_s": 30.0}

class TestQC(unittest.TestCase):
    def test_1241_offscreen_margin_ok_invalid(self):
        r = subtitle_offscreen([{"id": "a", "x": 1000, "y": 100, "w": 200, "h": 50},
                                {"id": "b", "x": 10, "y": 900, "w": 300, "h": 50},
                                {"id": "c", "x": 300, "y": 900, "w": 300, "h": 50},
                                {"id": "d", "x": None, "y": 0, "w": 10, "h": 10}], 1080, 1920)
        self.assertEqual([x["code"] for x in r],
                         ["subtitle_offscreen", "subtitle_outside_safe_margin", "subtitle_bbox_invalid"])
        self.assertEqual(r[0]["overflow_px"], 120)
        with self.assertRaises(ValueError):
            subtitle_offscreen([], 0, 100)

    def test_1242_audio_errors(self):
        self.assertEqual(audio_errors(OK_PROBE), [])
        self.assertEqual(audio_errors(None)[0]["code"], "audio_missing")
        codes = [x["code"] for x in audio_errors(
            {"acodec": "aac", "sample_rate": 22050, "channels": 3, "duration_s": 0}, 1)]
        self.assertEqual(codes, ["decode_error", "audio_format", "audio_format", "audio_duration_invalid"])

    def test_1243_too_high(self):
        self.assertEqual(level_too_high(-14.0, -1.5), [])
        r = level_too_high(-10.0, 0.2)
        self.assertEqual([(x["code"], x["severity"]) for x in r],
                         [("loudness_too_high", "fail"), ("true_peak", "fail")])
        self.assertEqual(r[0]["suggested_gain_db"], -4.0)
        self.assertEqual(level_too_high(-12.5, -0.5)[0]["severity"], "warn")

    def test_1244_too_low(self):
        self.assertEqual(level_too_low(-14.0, 0.1), [])
        self.assertEqual(level_too_low(None)[0]["code"], "loudness_mute")
        r = level_too_low(-20.0, 0.6)
        self.assertEqual([(x["code"], x["severity"]) for x in r],
                         [("loudness_too_low", "fail"), ("silence_majority", "warn")])

    def test_1245_saturation(self):
        self.assertEqual(saturation(-3.0, 0, 48000), [])
        self.assertEqual(saturation(0.0)[0]["code"], "clipping")
        self.assertEqual(saturation(-6.0, 100, 48000)[0]["code"], "clipping")
        self.assertEqual(saturation(-0.1)[0]["code"], "near_clipping")

    def test_1246_noise(self):
        self.assertEqual(parasitic_noise(-60, -20), [])
        self.assertEqual(parasitic_noise(-25, -20)[0]["severity"], "fail")  # SNR 5
        self.assertEqual(parasitic_noise(-35, -20)[0]["severity"], "warn")  # SNR 15
        self.assertEqual(parasitic_noise(-40)[0]["code"], "noise_floor_high")
        self.assertEqual(parasitic_noise(None)[0]["code"], "noise_unmeasured")
        self.assertIn("hum_detected", [x["code"] for x in parasitic_noise(-60, -20, -50)])

    def test_1247_missing_tracks(self):
        self.assertEqual(missing_tracks({"video": 1, "audio": 1}, {"video": 1, "audio": 2}), [])
        r = missing_tracks({"video": 1, "audio": 1, "subtitle": 1}, {"video": 1})
        self.assertEqual([x["code"] for x in r], ["audio_track_missing", "subtitle_track_missing"])

    def test_1248_missing_images(self):
        clips = [{"id": "c1", "asset": "a1", "kind": "image"},
                 {"id": "c2", "asset": "ghost", "kind": "image"},
                 {"id": "c3", "asset": "a2", "kind": "image"},
                 {"id": "c4", "asset": "ghost", "kind": "audio"}]
        assets = [{"id": "a1", "online": True}, {"id": "a2", "online": False}]
        r = missing_images(clips, assets)
        self.assertEqual([(x["clip"], x["code"]) for x in r],
                         [("c2", "image_missing"), ("c3", "image_offline")])

    def test_1249_codec(self):
        self.assertEqual(codec_errors(OK_PROBE, "h264", "aac"), [])
        r = codec_errors({"vcodec": "wmv3", "acodec": "wma"}, "h264", "aac", 1)
        self.assertEqual([x["code"] for x in r],
                         ["decode_error", "vcodec_unsupported", "acodec_unsupported",
                          "codec_mismatch", "codec_mismatch"])

    def test_report_pass_and_fail(self):
        ok = qc_report({"probe": OK_PROBE, "lufs": -14.0, "true_peak_dbtp": -1.5,
                        "peak_db": -3.0, "noise_floor_dbfs": -60, "signal_rms_dbfs": -20,
                        "expected_tracks": {"video": 1, "audio": 1},
                        "present_tracks": {"video": 1, "audio": 1},
                        "expected_vcodec": "h264", "expected_acodec": "aac",
                        "cues": [{"id": "s", "x": 300, "y": 1300, "w": 400, "h": 60}]})
        self.assertEqual((ok["status"], ok["checks"]), ("pass", []))
        bad = qc_report({"probe": None, "lufs": None})
        self.assertEqual(bad["status"], "fail")
        self.assertTrue(all(1241 <= c["feature_id"] <= 1249 for c in bad["checks"]))

if __name__ == "__main__":
    unittest.main()
