"""Tests agent 132 (ids 1153-1161). Lancer :
python3 -m unittest yourcut.catalogue.agent_132.test_broadcast_qc -v"""
import unittest

from yourcut.catalogue.agent_132.broadcast_qc import (
    audio_dropouts, audio_levels, broadcast_gate, classify_intervals,
    legal_color_ranges, sync_error, technical_conformity)


class AudioLevels(unittest.TestCase):
    def test_ebu_pass(self):
        r = audio_levels(-23.2, -3.0, "ebu_r128")
        self.assertEqual(r["status"], "pass")

    def test_shorts_level_fails_ebu_and_gain_capped_by_tp(self):
        r = audio_levels(-14.0, -0.5, "ebu_r128")
        self.assertEqual(r["status"], "fail")  # loudness + TP warn
        self.assertEqual(r["suggested_gain_db"], -9.0)

    def test_gain_capped(self):
        # +5 dB demandes mais plafond TP -1 avec TP -2 -> +1 max.
        r = audio_levels(-28.0, -2.0, "ebu_r128")
        self.assertEqual(r["suggested_gain_db"], 1.0)

    def test_muted_and_bad_profile(self):
        self.assertEqual(audio_levels(None, -3)["status"], "fail")
        with self.assertRaises(ValueError):
            audio_levels(-23, -3, "inconnu")


class Conformity(unittest.TestCase):
    def test_match_and_mismatch(self):
        exp = {"width": 1920, "height": 1080, "vcodec": "h264",
               "sample_rate": 48000, "audio_required": True}
        ok = {"width": 1920, "height": 1080, "vcodec": "h264",
              "acodec": "aac", "sample_rate": 48000}
        self.assertEqual(technical_conformity(ok, exp)["status"], "pass")
        bad = {**ok, "width": 1280, "acodec": None}
        r = technical_conformity(bad, exp)
        self.assertEqual(r["status"], "fail")
        codes = {c["code"] for c in r["checks"]}
        self.assertIn("width_mismatch", codes)
        self.assertIn("audio_missing", codes)


class Intervals(unittest.TestCase):
    def test_black_edges_fail_intentional_ok(self):
        r = classify_intervals("black", [{"start_s": 0, "end_s": 1.0}],
                               60)
        self.assertEqual(r["status"], "fail")
        r = classify_intervals("black", [{"start_s": 10, "end_s": 11}],
                               60, intentional=[{"start_s": 10,
                                                  "end_s": 11}])
        self.assertEqual(r["status"], "pass")

    def test_freeze_warn_full_silence_fail(self):
        self.assertEqual(classify_intervals(
            "freeze", [{"start_s": 5, "end_s": 8}], 60)["status"], "warn")
        self.assertEqual(classify_intervals(
            "silence", [{"start_s": 0, "end_s": 60}], 60)["status"],
            "fail")

    def test_invalid(self):
        with self.assertRaises(ValueError):
            classify_intervals("black", [{"start_s": 5, "end_s": 5}], 60)


class DropoutsSyncLegal(unittest.TestCase):
    def test_dropout_vs_long_silence(self):
        w = [{"start_s": 0, "end_s": 1, "rms_db": -20},
             {"start_s": 1, "end_s": 1.2, "rms_db": -80},
             {"start_s": 1.2, "end_s": 2.2, "rms_db": -21}]
        r = audio_dropouts(w)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["checks"][0]["code"], "audio_dropout")
        long = [w[0], {"start_s": 1, "end_s": 3, "rms_db": -80},
                {"start_s": 3, "end_s": 4, "rms_db": -20}]
        self.assertEqual(audio_dropouts(long)["status"], "pass")

    def test_sync_thresholds_and_drift(self):
        self.assertEqual(sync_error(20)["status"], "pass")
        self.assertEqual(sync_error(60)["status"], "warn")
        r = sync_error(10, drift_ms_per_min=2, duration_s=3600)
        self.assertEqual(r["end_offset_ms"], 130.0)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["suggested_audio_delay_ms"], -10.0)

    def test_legal_ranges(self):
        self.assertEqual(legal_color_ranges(0.0)["status"], "pass")
        self.assertEqual(legal_color_ranges(0.5)["status"], "warn")
        self.assertEqual(legal_color_ranges(5)["status"], "fail")
        with self.assertRaises(ValueError):
            legal_color_ranges(0, range_kind="hdr")


class Gate(unittest.TestCase):
    ALL = ["audio_levels", "conformity", "black", "freeze", "silence",
           "dropouts", "sync", "legal_ranges"]

    def test_ready_warn_missing(self):
        ok = {k: "pass" for k in self.ALL}
        self.assertTrue(broadcast_gate(ok)["ready_for_broadcast"])
        warn = {**ok, "sync": "warn"}
        r = broadcast_gate(warn)
        self.assertFalse(r["ready_for_broadcast"])
        self.assertTrue(r["needs_human_approval"])
        del ok["legal_ranges"]
        r = broadcast_gate(ok)
        self.assertFalse(r["ready_for_broadcast"])
        self.assertIn("legal_ranges: rapport absent", r["blockers"])


if __name__ == "__main__":
    unittest.main()
