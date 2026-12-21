import unittest

from yourcut.catalogue.captions_burnin_sim import (
    DEFAULT_STYLE, SCHEMA, BurnInSim, ContractError, export_ass, export_srt,
    layout_cue, measured_contrast, parse_ass, parse_srt, validate_style,
    validate_track,
)


def track_fr():
    return {
        "schema": SCHEMA, "language": "fr", "direction": "ltr",
        "frame": {"width": 1080, "height": 1920},
        "cues": [
            {"start_ms": 0, "end_ms": 900, "words": [
                {"text": "BONJOUR", "start_ms": 0, "end_ms": 400},
                {"text": "TOUT", "start_ms": 400, "end_ms": 650},
                {"text": "LE", "start_ms": 650, "end_ms": 900}]},
            {"start_ms": 1200, "end_ms": 2100, "words": [
                {"text": "MONDE", "start_ms": 1200, "end_ms": 1700},
                {"text": "!", "start_ms": 1700, "end_ms": 2100}]},
        ],
    }


def codes(report):
    return [e["code"] for e in report["errors"]]


class TestTrackValidation(unittest.TestCase):
    def test_valid_track(self):
        r = validate_track(track_fr(), DEFAULT_STYLE)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["stats"], {"cues": 2, "words": 5, "max_cps": 16.67})
        self.assertEqual(r["flags"], [])

    def test_word_overlap_refused(self):
        t = track_fr(); t["cues"][0]["words"][1]["start_ms"] = 300
        self.assertIn("word_overlap_or_unordered", codes(validate_track(t)))

    def test_word_gap_in_cue_refused(self):
        t = track_fr(); t["cues"][0]["words"][1]["start_ms"] = 500
        self.assertIn("word_gap_in_cue_split_cue", codes(validate_track(t)))

    def test_cue_overlap_refused(self):
        t = track_fr(); t["cues"][1]["start_ms"] = 800
        t["cues"][1]["words"][0]["start_ms"] = 800
        self.assertIn("cue_overlap_or_unordered", codes(validate_track(t)))

    def test_non_monotonic_and_zero_duration(self):
        t = track_fr(); t["cues"][0]["words"][0]["end_ms"] = 0
        self.assertIn("word_time_not_positive", codes(validate_track(t)))

    def test_time_not_quantized_refused(self):
        t = track_fr(); t["cues"][0]["words"][0]["end_ms"] = 405
        t["cues"][0]["words"][1]["start_ms"] = 405
        self.assertIn("time_not_quantized_10ms", codes(validate_track(t)))

    def test_float_and_bool_times_refused(self):
        for bad in (0.0, True, "0"):
            t = track_fr(); t["cues"][0]["start_ms"] = bad
            self.assertIn("cue_time_not_int_ms", codes(validate_track(t)))

    def test_injection_chars_refused(self):
        for bad in ("{\\k10}X", "a-->b", "DEUX MOTS", "a\\b", "x\ny"):
            t = track_fr(); t["cues"][0]["words"][0]["text"] = bad
            self.assertIn("word_forbidden_chars", codes(validate_track(t)), bad)

    def test_cue_bounds_must_equal_word_bounds(self):
        t = track_fr(); t["cues"][0]["end_ms"] = 1000
        self.assertIn("cue_bounds_not_word_bounds", codes(validate_track(t)))

    def test_frame_must_be_shorts(self):
        t = track_fr(); t["frame"] = {"width": 1920, "height": 1080}
        self.assertIn("frame_not_shorts_1080x1920", codes(validate_track(t)))

    def test_too_many_words_and_long_track(self):
        t = track_fr()
        t["cues"][0]["words"] *= 2
        self.assertIn("too_many_words_per_cue", codes(validate_track(t)))
        t = track_fr(); t["cues"][1]["end_ms"] = 180_010
        t["cues"][1]["words"][-1]["end_ms"] = 180_010
        self.assertIn("track_exceeds_shorts_180s", codes(validate_track(t)))

    def test_unknown_field_and_schema(self):
        t = track_fr(); t["path"] = "/etc/passwd"
        self.assertIn("unknown_field", codes(validate_track(t)))
        t = track_fr(); t["schema"] = "autre/9"
        self.assertIn("schema_mismatch", codes(validate_track(t)))

    def test_high_cps_and_lowercase_flagged_not_silent(self):
        t = track_fr(); t["cues"][0]["words"][0]["text"] = "bonjour"
        r = validate_track(t, DEFAULT_STYLE)
        self.assertIn("text_not_uppercase", r["flags"])


class TestLanguageRtl(unittest.TestCase):
    def test_rtl_language_flagged(self):
        t = track_fr(); t["language"] = "ar"; t["direction"] = "rtl"
        for cue in t["cues"]:
            for w in cue["words"]:
                w["text"] = "مرحبا"
        r = validate_track(t)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["direction"], "rtl")
        for f in ("rtl_language", "rtl_requires_bidi_shaping",
                  "ass_rtl_rendering_unverified"):
            self.assertIn(f, r["flags"])

    def test_direction_mismatch_refused(self):
        t = track_fr(); t["language"] = "he"   # direction reste ltr
        self.assertIn("direction_mismatch_or_missing",
                      codes(validate_track(t)))

    def test_script_language_mismatch_flagged(self):
        t = track_fr(); t["cues"][0]["words"][0]["text"] = "مرحبا"
        self.assertIn("mixed_direction_text", validate_track(t)["flags"])
        t = track_fr()
        for cue in t["cues"]:
            for w in cue["words"]:
                w["text"] = "שלום"
        self.assertIn("script_language_mismatch", validate_track(t)["flags"])

    def test_bad_language_refused(self):
        for bad in ("FR", "français", "f", "fr-FR-x", ""):
            t = track_fr(); t["language"] = bad
            self.assertIn("language_invalid", codes(validate_track(t)), bad)


class TestSafeZoneAndStyle(unittest.TestCase):
    def test_default_style_contrast_measured(self):
        r = validate_style(DEFAULT_STYLE)
        self.assertTrue(r["ok"], r)
        c = r["contrast"]
        self.assertGreaterEqual(c["text_color"]["worst"], 4.5)
        self.assertGreaterEqual(c["highlight_color"]["worst"], 4.5)
        # valeurs mesurées épinglées (pire cas = fond blanc)
        self.assertEqual(c["text_color"]["worst"], 5.71)
        self.assertEqual(c["highlight_color"]["worst"], 4.68)

    def test_low_contrast_refused(self):
        s = dict(DEFAULT_STYLE, plate_color="#3B82F6", plate_alpha_pct=50)
        self.assertIn("contrast_below_wcag_aa", codes(validate_style(s)))
        s = dict(DEFAULT_STYLE, text_color="#1D4ED8")  # texte = plaque
        self.assertIn("contrast_below_wcag_aa", codes(validate_style(s)))

    def test_margins_below_safe_zone_refused(self):
        for field, value in (("margin_l_px", 60), ("margin_r_px", 0),
                             ("margin_v_px", 200), ("margin_v_px", 1800)):
            s = dict(DEFAULT_STYLE, **{field: value})
            self.assertFalse(validate_style(s)["ok"], (field, value))

    def test_font_size_max_enforced(self):
        for bad in (43, 65, 200):
            s = dict(DEFAULT_STYLE, font_size_px=bad)
            self.assertIn("font_size_out_of_bounds",
                          codes(validate_style(s)))

    def test_layout_inside_safe_zone(self):
        box = layout_cue("BONJOUR TOUT LE", DEFAULT_STYLE)
        self.assertGreaterEqual(box["x_px"], 173)
        self.assertGreaterEqual(box["y_px"], 154)
        self.assertLessEqual(box["bottom_px"], 1440)
        self.assertLessEqual(box["width_px"], 734)

    def test_too_wide_caption_refused_resplit(self):
        with self.assertRaises(ContractError) as cm:
            layout_cue("ANTICONSTITUTIONNELLEMENT PARLEMENT", DEFAULT_STYLE)
        self.assertEqual(cm.exception.code, "caption_too_wide_resplit")
        t = track_fr(); t["cues"][0]["words"][0]["text"] = "ANTICONSTITUTIONNELLEMENT"
        self.assertIn("caption_too_wide_resplit",
                      codes(validate_track(t, DEFAULT_STYLE)))


class TestFormatsRoundTrip(unittest.TestCase):
    def test_ass_roundtrip_lossless(self):
        out = export_ass(track_fr(), DEFAULT_STYLE)
        back = parse_ass(out["content"])
        self.assertEqual(back["track"], track_fr())
        self.assertEqual(back["style"], DEFAULT_STYLE)
        self.assertEqual(back["flags"], [])

    def test_ass_roundtrip_rtl_and_alpha_variants(self):
        t = track_fr(); t["language"] = "ar-EG"; t["direction"] = "rtl"
        for cue in t["cues"]:
            for w in cue["words"]:
                w["text"] = "مرحبا"
        for alpha in (50, 75):   # contraste mesuré insuffisant : refusés
            s = dict(DEFAULT_STYLE, plate_alpha_pct=alpha)
            self.assertIn("contrast_below_wcag_aa",
                          codes(validate_style(s)))
        for alpha in (92, 100):
            s = dict(DEFAULT_STYLE, plate_alpha_pct=alpha)
            back = parse_ass(export_ass(t, s)["content"])
            self.assertEqual(back["track"], t)
            self.assertEqual(back["style"], s)

    def test_srt_karaoke_roundtrip_lossless(self):
        out = export_srt(track_fr())
        self.assertIn("{\\k40}BONJOUR", out["content"])
        back = parse_srt(out["content"], language="fr")
        self.assertEqual(back["track"], track_fr())
        self.assertIn("language_supplied_by_caller", back["flags"])

    def test_srt_plain_loss_is_declared(self):
        out = export_srt(track_fr(), preserve_words=False)
        self.assertIn("word_timings_dropped", out["flags"])
        back = parse_srt(out["content"], language="fr")
        self.assertIsNone(back["track"])
        self.assertIn("word_timings_absent", back["flags"])
        self.assertEqual(back["cues"][0]["text"], "BONJOUR TOUT LE")

    def test_srt_tampered_duration_refused(self):
        content = export_srt(track_fr())["content"].replace("{\\k40}", "{\\k41}")
        with self.assertRaises(ContractError) as cm:
            parse_srt(content, language="fr")
        self.assertEqual(cm.exception.code, "karaoke_duration_mismatch")

    def test_ass_tampered_playres_and_schema_refused(self):
        content = export_ass(track_fr(), DEFAULT_STYLE)["content"]
        with self.assertRaises(ContractError):
            parse_ass(content.replace("PlayResX: 1080", "PlayResX: 720"))
        with self.assertRaises(ContractError):
            parse_ass(content.replace("YourCut-Schema", "Autre-Schema"))

    def test_export_refuses_invalid_track_or_style(self):
        t = track_fr(); t["cues"][0]["words"][1]["start_ms"] = 100
        with self.assertRaises(ContractError):
            export_ass(t, DEFAULT_STYLE)
        with self.assertRaises(ContractError):
            export_srt(t)
        with self.assertRaises(ContractError):
            export_ass(track_fr(), dict(DEFAULT_STYLE, margin_r_px=10))


class TestBurnInJob(unittest.TestCase):
    def setUp(self):
        self.sim = BurnInSim()
        self.preview = self.sim.request_preview(
            track_fr(), DEFAULT_STYLE, "vid1")

    def test_preview_carries_boxes_and_contrast(self):
        self.assertEqual(len(self.preview["cue_boxes"]), 2)
        self.assertTrue(self.preview["contrast"]["ok"])
        self.assertEqual(self.preview["ack_required"], [])

    def test_preview_idempotent_same_payload(self):
        again = self.sim.request_preview(track_fr(), DEFAULT_STYLE, "vid1")
        self.assertEqual(again["preview_id"], self.preview["preview_id"])

    def test_no_job_without_preview(self):
        for bad in (None, "", "prev_inconnu"):
            with self.assertRaises(ContractError):
                self.sim.confirm_burnin(bad, "cle-idempotence-1")

    def test_changed_track_invalidates_old_preview_for_new_payload(self):
        t = track_fr(); t["cues"][0]["words"][0]["text"] = "SALUT"
        other = self.sim.request_preview(t, DEFAULT_STYLE, "vid1")
        self.assertNotEqual(other["preview_id"], self.preview["preview_id"])
        self.assertNotEqual(other["payload_hash"],
                            self.preview["payload_hash"])

    def test_idempotent_confirm_and_run(self):
        job = self.sim.confirm_burnin(self.preview["preview_id"],
                                      "cle-idempotence-1")
        replay = self.sim.confirm_burnin(self.preview["preview_id"],
                                         "cle-idempotence-1")
        self.assertEqual(job["job_id"], replay["job_id"])
        done = self.sim.run_burnin(job["job_id"])
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["render_count"], 1)
        again = self.sim.run_burnin(job["job_id"])
        self.assertEqual(again["output_asset_id"], done["output_asset_id"])
        self.assertEqual(again["render_count"], 1)   # pas de re-rendu
        replay2 = self.sim.confirm_burnin(self.preview["preview_id"],
                                          "cle-idempotence-1")
        self.assertEqual(replay2["status"], "done")

    def test_idempotency_conflict_same_key_other_payload(self):
        self.sim.confirm_burnin(self.preview["preview_id"], "cle-partagee-1")
        t = track_fr(); t["cues"][0]["words"][0]["text"] = "SALUT"
        other = self.sim.request_preview(t, DEFAULT_STYLE, "vid1")
        with self.assertRaises(ContractError) as cm:
            self.sim.confirm_burnin(other["preview_id"], "cle-partagee-1")
        self.assertEqual(cm.exception.code, "idempotency_conflict")

    def test_double_confirm_other_key_refused(self):
        self.sim.confirm_burnin(self.preview["preview_id"], "cle-une-12345")
        with self.assertRaises(ContractError) as cm:
            self.sim.confirm_burnin(self.preview["preview_id"], "cle-deux-1234")
        self.assertEqual(cm.exception.code, "preview_already_confirmed")

    def test_rtl_requires_ack(self):
        t = track_fr(); t["language"] = "ar"; t["direction"] = "rtl"
        for cue in t["cues"]:
            for w in cue["words"]:
                w["text"] = "مرحبا"
        preview = self.sim.request_preview(t, DEFAULT_STYLE, "vid1")
        self.assertIn("rtl_requires_bidi_shaping", preview["ack_required"])
        with self.assertRaises(ContractError) as cm:
            self.sim.confirm_burnin(preview["preview_id"], "cle-rtl-12345")
        self.assertEqual(cm.exception.code, "flag_ack_required")
        job = self.sim.confirm_burnin(
            preview["preview_id"], "cle-rtl-12345",
            ack_flags=preview["ack_required"])
        self.assertEqual(job["status"], "queued")

    def test_executor_failure_then_explicit_retry(self):
        job = self.sim.confirm_burnin(self.preview["preview_id"],
                                      "cle-echec-1234")
        def boom(_payload):
            raise RuntimeError("moteur absent")
        failed = self.sim.run_burnin(job["job_id"], executor=boom)
        self.assertEqual((failed["status"], failed["error_code"]),
                         ("failed", "executor_failed"))
        with self.assertRaises(ContractError):
            self.sim.run_burnin(job["job_id"])       # retry explicite requis
        self.sim.retry_burnin(job["job_id"])
        done = self.sim.run_burnin(job["job_id"],
                                   executor=lambda p: "out_final1")
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["attempts"], 2)
        self.assertEqual(done["render_count"], 1)

    def test_executor_receives_ids_only_and_must_return_asset_id(self):
        job = self.sim.confirm_burnin(self.preview["preview_id"],
                                      "cle-ids-123456")
        seen = {}
        def spy(payload):
            seen.update(payload)
            return "/tmp/evil.mp4"                   # chemin refusé
        failed = self.sim.run_burnin(job["job_id"], executor=spy)
        self.assertEqual(failed["error_code"], "executor_output_invalid")
        self.assertEqual(set(seen), {"job_id", "video_asset_id",
                                     "payload_hash", "track", "style"})
        self.assertEqual(seen["track"], track_fr())  # payload figé à l'aperçu

    def test_invalid_asset_and_key_refused(self):
        with self.assertRaises(ContractError):
            self.sim.request_preview(track_fr(), DEFAULT_STYLE, "../vid")
        with self.assertRaises(ContractError):
            self.sim.confirm_burnin(self.preview["preview_id"], "court")

    def test_preview_refuses_invalid_track(self):
        t = track_fr(); t["cues"][1]["start_ms"] = 100
        t["cues"][1]["words"][0]["start_ms"] = 100
        with self.assertRaises(ContractError):
            self.sim.request_preview(t, DEFAULT_STYLE, "vid1")



class TestCriticLoopRegressions(unittest.TestCase):
    """Failles trouvées en passe adversariale, corrigées avec preuve."""

    def test_preview_id_wrong_type_refused_not_crash(self):
        sim = BurnInSim()
        with self.assertRaises(ContractError):
            sim.confirm_burnin(["prev_x"], "cle-12345678")

    def test_ack_flags_string_refused(self):
        sim = BurnInSim()
        t = track_fr(); t["language"] = "ar"; t["direction"] = "rtl"
        for cue in t["cues"]:
            for w in cue["words"]:
                w["text"] = "مرحبا"
        preview = sim.request_preview(t, DEFAULT_STYLE, "vid1")
        with self.assertRaises(ContractError) as cm:
            sim.confirm_burnin(preview["preview_id"], "cle-rtl-9999",
                               ack_flags="rtl_requires_bidi_shaping "
                                         "ass_rtl_rendering_unverified")
        self.assertEqual(cm.exception.code, "flag_ack_required")

    def test_validate_track_bad_style_no_crash(self):
        r = validate_track(track_fr(), {"uppercase": True})
        self.assertIn("style_invalid_for_layout", codes(r))

    def test_bom_tolerated_both_formats(self):
        srt = "\ufeff" + export_srt(track_fr())["content"]
        self.assertEqual(parse_srt(srt, "fr")["track"], track_fr())
        ass = "\ufeff" + export_ass(track_fr(), DEFAULT_STYLE)["content"]
        self.assertEqual(parse_ass(ass)["track"], track_fr())

    def test_nfd_text_refused_canonical_nfc(self):
        import unicodedata
        t = track_fr()
        t["cues"][0]["words"][0]["text"] = unicodedata.normalize("NFD", "CAFÉ")
        self.assertIn("word_text_not_nfc", codes(validate_track(t)))

    def test_comma_word_roundtrips_ass(self):
        t = track_fr(); t["cues"][0]["words"][0]["text"] = "BONJOUR,"
        back = parse_ass(export_ass(t, DEFAULT_STYLE)["content"])
        self.assertEqual(back["track"], t)

    def test_mutating_track_after_preview_does_not_change_job(self):
        sim = BurnInSim()
        t = track_fr()
        preview = sim.request_preview(t, DEFAULT_STYLE, "vid1")
        t["cues"][0]["words"][0]["text"] = "MODIFIE"
        job = sim.confirm_burnin(preview["preview_id"], "cle-figee-1234")
        seen = {}
        sim.run_burnin(job["job_id"],
                       executor=lambda p: seen.update(p) or "out_fige1")
        self.assertEqual(seen["track"]["cues"][0]["words"][0]["text"],
                         "BONJOUR")


if __name__ == "__main__":
    unittest.main()
