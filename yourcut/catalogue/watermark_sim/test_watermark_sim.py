"""Tests du contrat filigrane opt-in (logique pure, aucun rendu)."""
import copy
import math
import unittest

from yourcut.catalogue.watermark_sim.contract import (
    SCHEMA, WatermarkSim, compute_box, validate_request,
)


def base(**wm_over):
    wm = {
        "enabled": True, "proposed_by": "ai", "origin": "user_opt_in",
        "imposed": False,
        "consent": {"explicit": True, "actor": "user"},
        "source": {"kind": "user_text", "text": "@mon-atelier"},
        "placement": {"anchor": "bottom_right", "margin_x_pct": 3,
                      "margin_y_pct": 3, "width_pct": 18, "opacity_pct": 55,
                      "aspect_ratio_milli": 4000},
        "timing": {"start_ms": 0, "end_ms": 8000},
        "rotation_deg": 0,
    }
    wm.update(wm_over)
    return {"schema": SCHEMA, "video_asset_id": "vid-1",
            "frame": {"width": 1080, "height": 1920, "duration_ms": 30000},
            "watermark": wm}


def none_payload(wm=None):
    p = base()
    p["watermark"] = wm
    return p


class TestDefaultNone(unittest.TestCase):
    def test_null_is_licite_default(self):
        r = validate_request(none_payload(None))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["mode"], "none")
        self.assertIn("no_watermark_default", r["flags"])

    def test_disabled_exact_is_none(self):
        r = validate_request(none_payload({"enabled": False}))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["mode"], "none")

    def test_disabled_with_extras_ambiguous_refused(self):
        r = validate_request(none_payload(
            {"enabled": False, "opacity_pct": 50}))
        self.assertFalse(r["ok"])
        self.assertIn("watermark_disabled_with_extra_fields_ambiguous",
                      r["errors"])

    def test_none_still_validates_frame_and_schema(self):
        p = none_payload(None)
        p["schema"] = "autre"
        self.assertFalse(validate_request(p)["ok"])


class TestOptInNeverImposed(unittest.TestCase):
    def test_valid_ai_proposed_user_consented(self):
        r = validate_request(base())
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["mode"], "watermark")
        self.assertIn("ai_proposed_user_consent_required", r["flags"])

    def test_imposed_refused(self):
        for imposed in (True, None, "false", 0):
            r = validate_request(base(imposed=imposed))
            self.assertFalse(r["ok"], imposed)
            self.assertIn("imposed_not_explicitly_false", r["errors"])

    def test_origin_must_be_user_opt_in(self):
        for origin in ("yourcut_default", "preset", "ai", None):
            r = validate_request(base(origin=origin))
            self.assertIn("origin_not_user_opt_in", r["errors"], origin)

    def test_consent_must_be_explicit_user(self):
        for consent in ({"explicit": False, "actor": "user"},
                        {"explicit": True, "actor": "ai"},
                        {"explicit": 1, "actor": "user"}, None, "oui"):
            r = validate_request(base(consent=consent))
            self.assertFalse(r["ok"], consent)

    def test_branding_text_refused_even_obfuscated(self):
        for text in ("YourCut", "Your Cut", "Y0UR-CUT", "QUANTUM",
                     "fait avec Nlox", "yöurcut"):
            r = validate_request(base(
                source={"kind": "user_text", "text": text}))
            self.assertIn("source_text_branding_forbidden", r["errors"], text)

    def test_asset_requires_attestations(self):
        good = {"kind": "user_asset", "asset_id": "logo-atelier-1",
                "user_owned": True, "contains_yourcut_branding": False}
        self.assertTrue(validate_request(base(source=good))["ok"])
        for bad in ({**good, "user_owned": False},
                    {**good, "contains_yourcut_branding": True},
                    {**good, "asset_id": "yourcut-logo"},
                    {k: v for k, v in good.items() if k != "user_owned"}):
            self.assertFalse(validate_request(base(source=bad))["ok"], bad)

    def test_source_kind_closed(self):
        for source in ({"kind": "yourcut_logo"}, {"kind": "preset"},
                       "logo.png", None):
            self.assertFalse(validate_request(base(source=source))["ok"])


class TestBounds(unittest.TestCase):
    def placement(self, **over):
        p = base()
        p["watermark"]["placement"].update(over)
        return p

    def test_opacity_bounds(self):
        for ok in (5, 55, 85):
            self.assertTrue(validate_request(
                self.placement(opacity_pct=ok))["ok"], ok)
        for bad in (0, 4, 86, 100, -1):
            r = validate_request(self.placement(opacity_pct=bad))
            self.assertFalse(r["ok"], bad)

    def test_position_and_size_bounds(self):
        for key, bads in (("margin_x_pct", (0, 1, 26)),
                          ("margin_y_pct", (0, 26, 50)),
                          ("width_pct", (0, 4, 41, 100)),
                          ("aspect_ratio_milli", (0, 249, 8001)),
                          ("anchor", ("haut", "", None, 3))):
            for bad in bads:
                self.assertFalse(validate_request(
                    self.placement(**{key: bad}))["ok"], (key, bad))

    def test_no_floats_bools_or_nan(self):
        for bad in (55.0, True, "55", math.nan, math.inf, None):
            r = validate_request(self.placement(opacity_pct=bad))
            self.assertIn("placement_opacity_pct_not_int", r["errors"], bad)

    def test_rotation_bounds_and_ack(self):
        self.assertFalse(validate_request(base(rotation_deg=31))["ok"])
        self.assertFalse(validate_request(base(rotation_deg=-31))["ok"])
        r = validate_request(base(rotation_deg=10))
        self.assertTrue(r["ok"], r)
        self.assertIn("rotated_watermark_bbox_not_computed",
                      r["required_acks"])

    def test_box_geometry_bottom_right(self):
        box = compute_box(1080, 1920, base()["watermark"]["placement"])
        # w=194, h=48, marges 32/57
        self.assertEqual(box, {"x": 854, "y": 1815, "width": 194,
                               "height": 48})

    def test_box_too_tall_or_large_refused(self):
        # aspect 0.25 => hauteur = 4x largeur, dépasse 40 % du cadre.
        r = validate_request(self.placement(width_pct=40,
                                            aspect_ratio_milli=250))
        self.assertFalse(r["ok"])
        self.assertTrue(any(e.startswith("box_") for e in r["errors"]), r)

    def test_flags_require_ack(self):
        r = validate_request(self.placement(anchor="center",
                                            opacity_pct=80, width_pct=30))
        self.assertTrue(r["ok"], r)
        for flag in ("center_occlusion", "high_opacity_over_60pct",
                     "large_watermark_over_25pct_width"):
            self.assertIn(flag, r["required_acks"])
        r2 = validate_request(self.placement(opacity_pct=5))
        self.assertIn("low_opacity_under_10pct", r2["required_acks"])


class TestTimingTextAndShape(unittest.TestCase):
    def test_timing_bounds(self):
        for timing in ({"start_ms": -1, "end_ms": 5000},
                       {"start_ms": 5000, "end_ms": 5000},
                       {"start_ms": 0, "end_ms": 499},
                       {"start_ms": 0, "end_ms": 30001},
                       {"start_ms": 0.0, "end_ms": 5000}):
            self.assertFalse(validate_request(base(timing=timing))["ok"],
                             timing)

    def test_full_duration_flag_ack(self):
        r = validate_request(base(timing={"start_ms": 0, "end_ms": 30000}))
        self.assertTrue(r["ok"], r)
        self.assertIn("watermark_full_duration", r["required_acks"])

    def test_text_injection_and_shape(self):
        for text in ("{\\k10}pub", "<b>x</b>", "a/b", "x" * 65, "  ",
                     "ligne\n2", "cafe\u0301"):  # NFD refusé
            r = validate_request(base(
                source={"kind": "user_text", "text": text}))
            self.assertFalse(r["ok"], repr(text))

    def test_unknown_and_missing_fields_fail_closed(self):
        p = base()
        p["extra"] = 1
        self.assertFalse(validate_request(p)["ok"])
        p = base()
        del p["watermark"]["placement"]["opacity_pct"]
        self.assertFalse(validate_request(p)["ok"])
        p = base()
        p["watermark"]["placement"]["path"] = "/tmp/x.png"
        r = validate_request(p)
        self.assertIn("placement_unknown_field:path", r["errors"])

    def test_payload_not_dict(self):
        for bad in (None, [], "x", 42):
            self.assertFalse(validate_request(bad)["ok"])


class TestPreviewConfirmRun(unittest.TestCase):
    def setUp(self):
        self.sim = WatermarkSim()

    def preview_ok(self, payload=None):
        r = self.sim.request_preview(payload or base())
        self.assertTrue(r["ok"], r)
        return r

    def test_preview_required_no_direct_job(self):
        r = self.sim.confirm("wmprev_inconnu", "k1")
        self.assertEqual(r["errors"], ["preview_unknown"])
        self.assertEqual(self.sim.run("wmjob_x", lambda _: "out-1")["errors"],
                         ["job_unknown"])

    def test_invalid_payload_no_preview(self):
        r = self.sim.request_preview(base(imposed=True))
        self.assertFalse(r["ok"])
        self.assertNotIn("preview_id", r)

    def test_same_payload_same_preview_and_frozen(self):
        p = base()
        r1 = self.preview_ok(p)
        p["watermark"]["placement"]["opacity_pct"] = 85  # mutation après
        r2 = self.preview_ok(base())
        self.assertEqual(r1["preview_id"], r2["preview_id"])
        job = self.sim.confirm(r1["preview_id"], "k1")
        seen = {}
        out = self.sim.run(job["job_id"],
                           lambda ctx: seen.update(ctx) or "out-1")
        self.assertTrue(out["ok"], out)
        # Le payload figé garde l'opacité de l'aperçu, pas la mutation.
        self.assertEqual(
            seen["payload"]["watermark"]["placement"]["opacity_pct"], 55)
        self.assertNotIn("path", seen)

    def test_none_mode_preview_confirm_run(self):
        r = self.preview_ok(none_payload(None))
        self.assertEqual(r["mode"], "none")
        self.assertIsNone(r["box"])
        job = self.sim.confirm(r["preview_id"], "k-none")
        out = self.sim.run(job["job_id"], lambda ctx: "out-sans-filigrane")
        self.assertTrue(out["ok"], out)

    def test_idempotency_replay_conflict_double(self):
        r = self.preview_ok()
        j1 = self.sim.confirm(r["preview_id"], "k1")
        j2 = self.sim.confirm(r["preview_id"], "k1")
        self.assertEqual(j1["job_id"], j2["job_id"])
        self.assertTrue(j2["replayed"])
        other = self.preview_ok(base(rotation_deg=5))
        conflict = self.sim.confirm(other["preview_id"], "k1",
                                    ["rotated_watermark_bbox_not_computed"])
        self.assertEqual(conflict["errors"], ["idempotency_conflict"])
        double = self.sim.confirm(r["preview_id"], "k2")
        self.assertEqual(double["errors"], ["preview_already_confirmed"])

    def test_ack_exact_set_no_string_bypass(self):
        r = self.preview_ok(base(timing={"start_ms": 0, "end_ms": 30000}))
        self.assertEqual(
            self.sim.confirm(r["preview_id"], "k1")["errors"],
            ["flag_ack_required"])
        self.assertEqual(
            self.sim.confirm(r["preview_id"], "k1",
                             "watermark_full_duration")["errors"],
            ["ack_flags_not_list"])
        self.assertEqual(
            self.sim.confirm(r["preview_id"], "k1",
                             ["watermark_full_duration", "inconnu"])["errors"],
            ["ack_flags_unknown"])
        self.assertEqual(
            self.sim.confirm(r["preview_id"], "k1",
                             ["watermark_full_duration"] * 2)["errors"],
            ["ack_flags_duplicated"])
        ok = self.sim.confirm(r["preview_id"], "k1",
                              ["watermark_full_duration"])
        self.assertTrue(ok["ok"], ok)

    def test_run_replay_no_second_render(self):
        r = self.preview_ok()
        job = self.sim.confirm(r["preview_id"], "k1")["job_id"]
        calls = []
        first = self.sim.run(job, lambda ctx: calls.append(1) or "out-1")
        second = self.sim.run(job, lambda ctx: calls.append(1) or "out-2")
        self.assertEqual(first["output_asset_id"], "out-1")
        self.assertEqual(second["output_asset_id"], "out-1")
        self.assertEqual(second["render_count"], 1)
        self.assertEqual(len(calls), 1)

    def test_executor_failure_retry_explicit(self):
        r = self.preview_ok()
        job = self.sim.confirm(r["preview_id"], "k1")["job_id"]

        def boom(ctx):
            raise RuntimeError("moteur absent (simulation)")

        failed = self.sim.run(job, boom)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(self.sim.run(job, lambda c: "out-1")["errors"],
                         ["job_failed_retry_required"])
        self.assertTrue(self.sim.retry(job)["ok"])
        self.assertTrue(self.sim.run(job, lambda c: "out-1")["ok"])

    def test_executor_output_must_be_asset_id_not_path(self):
        for bad in ("/tmp/out.mp4", "", None, 42, "../out"):
            sim = WatermarkSim()
            r = sim.request_preview(base())
            job = sim.confirm(r["preview_id"], "k1")["job_id"]
            out = sim.run(job, lambda ctx, b=bad: b)
            self.assertFalse(out["ok"], bad)
            self.assertEqual(out["errors"],
                             ["executor_output_not_asset_id"])

    def test_critic_homoglyph_branding_refused(self):
        # о et у cyrilliques, visuellement identiques au latin.
        for text in ("YоurCut", "уourcut", "Quаntum"):
            r = validate_request(base(
                source={"kind": "user_text", "text": text}))
            self.assertIn("source_text_branding_forbidden", r["errors"],
                          text)

    def test_critic_replay_still_requires_acks(self):
        r = self.preview_ok(base(timing={"start_ms": 0, "end_ms": 30000}))
        ok = self.sim.confirm(r["preview_id"], "k1",
                              ["watermark_full_duration"])
        self.assertTrue(ok["ok"], ok)
        replay_no_ack = self.sim.confirm(r["preview_id"], "k1")
        self.assertEqual(replay_no_ack["errors"], ["flag_ack_required"])
        replay = self.sim.confirm(r["preview_id"], "k1",
                                  ["watermark_full_duration"])
        self.assertTrue(replay["replayed"])

    def test_non_string_ids_refused_without_crash(self):
        for bad in (None, 42, ["x"], {"x": 1}):
            self.assertFalse(self.sim.confirm(bad, "k1")["ok"])
            self.assertFalse(self.sim.run(bad, lambda c: "out")["ok"])
            self.assertFalse(self.sim.retry(bad)["ok"])


if __name__ == "__main__":
    unittest.main()
