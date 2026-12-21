import unittest

from yourcut.catalogue.agent_143.quality_control import (
    compare_reference, correction_plan, duration_error, export_gate,
    exportable_report, rank_anomalies, suggest_corrections)

REPORT = {
    "status": "fail", "file_sha256": "a" * 64,
    "probe": {"duration_s": 10.7, "width": 1080, "height": 1920,
              "fps": "30/1", "vcodec": "h264", "acodec": "aac"},
    "loudness": {"integrated_lufs": -20.0, "true_peak_dbtp": -3.0,
                 "suggested_gain_db": 6.0},
    "checks": [
        {"code": "freeze_interval", "severity": "warn", "detail_fr": "gel"},
        {"code": "duration_mismatch", "severity": "fail", "detail_fr": "durée"},
        {"code": "black_interval", "severity": "ok", "detail_fr": "intentionnel"},
        {"code": "loudness_off_target", "severity": "warn", "detail_fr": "LUFS"},
        {"code": "mystere", "severity": "warn", "detail_fr": "token=abc123 /home/x/f.mp4"},
    ],
    "unverified": ["Visionnage complet"],
}


class TestQuality143(unittest.TestCase):
    def test_rank_fail_first_stable(self):
        codes = [c["code"] for c in rank_anomalies(REPORT)]
        self.assertEqual(codes, ["duration_mismatch", "freeze_interval",
                                 "loudness_off_target", "mystere", "black_interval"])

    def test_rank_rejects_unknown_severity(self):
        with self.assertRaises(ValueError):
            rank_anomalies({"checks": [{"code": "x", "severity": "critique"}]})

    def test_duration_thresholds_and_unknown(self):
        self.assertEqual(duration_error(REPORT, 10.0)["severity"], "fail")
        self.assertEqual(duration_error(REPORT, 10.5)["severity"], "warn")
        self.assertEqual(duration_error(REPORT, 10.65)["severity"], "ok")
        self.assertEqual(duration_error({}, 10)["code"], "duration_unknown")
        with self.assertRaises(ValueError):
            duration_error(REPORT, -1)

    def test_suggestions_closed_unknown_manual(self):
        sug = {s["code"]: s for s in suggest_corrections(REPORT)}
        self.assertEqual(sug["loudness_off_target"]["correction"], "gain_db")
        self.assertIsNone(sug["mystere"]["correction"])
        self.assertTrue(sug["mystere"]["important"])
        self.assertNotIn("black_interval", sug)

    def test_plan_requires_snapshot_and_human_for_important(self):
        with self.assertRaises(ValueError):
            correction_plan(REPORT, snapshot_id="")
        plan = correction_plan(REPORT, snapshot_id="snap-1", actor="ia")
        self.assertTrue(plan["human_validation_required"])
        self.assertIn("duration_mismatch", plan["blocked_codes"])
        gain = [s for s in plan["steps"] if s["code"] == "loudness_off_target"][0]
        self.assertEqual((gain["state"], gain["gain_db"]), ("ready", 6.0))
        self.assertTrue(all(s["reversible"] and not s["applied"] for s in plan["steps"]))
        # auto-approbation refusée, approbateur distinct accepté
        self.assertTrue(correction_plan(REPORT, snapshot_id="s", actor="ia",
                                        approved_by="ia")["human_validation_required"])
        ok = correction_plan(REPORT, snapshot_id="s", actor="ia", approved_by="nlox")
        self.assertFalse(ok["human_validation_required"])

    def test_big_gain_becomes_important(self):
        r = {**REPORT, "loudness": {"suggested_gain_db": 12.0},
             "checks": [{"code": "loudness_off_target", "severity": "warn"}]}
        plan = correction_plan(r, snapshot_id="s", actor="ia")
        self.assertEqual(plan["steps"][0]["state"], "awaiting_human_validation")

    def test_compare_reference(self):
        ref = {"file_sha256": "b" * 64,
               "probe": {**REPORT["probe"], "duration_s": 10.0, "width": 720},
               "loudness": {"integrated_lufs": -14.0, "true_peak_dbtp": -3.0}}
        out = compare_reference(REPORT, ref)
        self.assertFalse(out["match"])
        fields = {d["field"]: d["severity"] for d in out["diffs"]}
        self.assertEqual(fields, {"width": "fail", "duration_s": "warn",
                                  "integrated_lufs": "warn"})
        self.assertTrue(compare_reference(REPORT, REPORT)["match"])
        with self.assertRaises(ValueError):
            compare_reference(REPORT, ref, {"fps": 1})

    def test_gates(self):
        self.assertEqual(export_gate(REPORT, "pre_export")["decision"], "blocked")
        warn = {"checks": [{"code": "silence", "severity": "warn"}]}
        self.assertEqual(export_gate(warn, "post_export")["decision"], "ack_required")
        self.assertEqual(export_gate({"checks": []}, "post_export")["decision"], "pass")
        with self.assertRaises(ValueError):
            export_gate(warn, "pendant")

    def test_exportable_redacts_secret_and_path(self):
        out = exportable_report(REPORT)
        blob = str(out)
        self.assertNotIn("abc123", blob)
        self.assertNotIn("/home/x", blob)
        self.assertEqual(out["unverified"], ["Visionnage complet"])
        self.assertEqual(out["anomalies_ranked"][0]["code"], "duration_mismatch")


if __name__ == "__main__":
    unittest.main()
