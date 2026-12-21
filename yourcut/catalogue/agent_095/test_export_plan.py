"""Tests agent 95 (828-836) : logique pure, aucun moteur lancé."""
import json
import pathlib
import unittest

from .export_plan import (FEATURES, ExportError, export_plan, hdr_plan,
                         sanitize_metadata, validate_colorspace)

HERE = pathlib.Path(__file__).parent


class Metadata(unittest.TestCase):
    def test_strip_by_default_removes_gps_and_device(self):
        kept, removed = sanitize_metadata(
            {"title": "Film", "gps_latitude": "50.8", "device_serial": "x"})
        self.assertEqual(kept, {})
        self.assertEqual(removed, ["device_serial", "gps_latitude", "title"])

    def test_keep_safe_only_allowlist(self):
        kept, removed = sanitize_metadata(
            {"title": "Film", "location": "Bruxelles"}, "keep_safe")
        self.assertEqual(kept, {"title": "Film"})
        self.assertEqual(removed, ["location"])

    def test_write_refuses_secret_and_long_and_control(self):
        for bad in ({"api_token": "x"}, {"title": "a" * 301},
                    {"title": "a\nb"}, {"title": "  "}):
            with self.assertRaises(ExportError):
                sanitize_metadata(bad, "write")

    def test_bad_mode_and_type(self):
        with self.assertRaises(ExportError):
            sanitize_metadata({}, "keep_all")
        with self.assertRaises(ExportError):
            sanitize_metadata(["title"])


class ColorspaceHdr(unittest.TestCase):
    def test_rec709_and_pq_tags(self):
        self.assertFalse(validate_colorspace("rec709")["hdr"])
        pq = validate_colorspace("rec2020_pq", 10)
        self.assertTrue(pq["hdr"])
        self.assertEqual(pq["qa_tags"]["color_trc"], "smpte2084")

    def test_pq_needs_10bit_and_unknown_refused(self):
        with self.assertRaises(ExportError):
            validate_colorspace("rec2020_pq", 8)
        with self.assertRaises(ExportError):
            validate_colorspace("aces")
        with self.assertRaises(ExportError):
            validate_colorspace("rec709", True)

    def test_hdr_plan_valid_and_warnings(self):
        plan = hdr_plan(mastering_max_nits=1000, max_cll=800, max_fall=200)
        self.assertTrue(plan["tone_map_preview_required"])
        self.assertEqual(plan["warnings"], [])
        self.assertTrue(hdr_plan()["warnings"])  # luminance inconnue signalée

    def test_hdr_refusals(self):
        for kw in ({"colorspace": "rec709"}, {"container": "gif"},
                   {"max_cll": 100, "max_fall": 200},
                   {"mastering_max_nits": 99999}):
            with self.assertRaises(ExportError):
                hdr_plan(**kw)


class ExportPlan(unittest.TestCase):
    def plan(self, container, **kw):
        kw.setdefault("asset_id", "asset_001")
        kw.setdefault("output_name", "film")
        return export_plan(container, **kw)

    def test_all_containers_closed_catalogue(self):
        for c in ("mp4", "mov", "mkv", "webm", "gif", "wav"):
            p = self.plan(c, width=640, height=360, fps=24)
            self.assertEqual(p["output_name"], f"film.{c}")
            self.assertEqual(p["approval"], "required")
            self.assertTrue(p["ui"]["cancellable"])

    def test_audio_only_has_no_video(self):
        p = self.plan("wav")
        self.assertTrue(p["audio_only"])
        self.assertIsNone(p["video_codec"])
        self.assertIsNone(p["colorspace"])
        with self.assertRaises(ExportError):
            self.plan("wav", video_codec="h264")

    def test_gif_caps_and_no_audio_loop_default(self):
        p = self.plan("gif", width=480, height=270, fps=15, duration_s=5)
        self.assertEqual(p["loop"], 0)
        for kw in ({"width": 1920}, {"fps": 60, "width": 480},
                   {"duration_s": 60, "width": 480},
                   {"audio_codec": "aac", "width": 480}):
            with self.assertRaises(ExportError):
                self.plan("gif", **kw)

    def test_codec_compatibility(self):
        with self.assertRaises(ExportError):
            self.plan("webm", video_codec="h264")
        with self.assertRaises(ExportError):
            self.plan("mp4", audio_codec="flac")
        self.assertEqual(self.plan("mov", video_codec="prores_422_hq")
                         ["video_codec"], "prores_422_hq")

    def test_security_paths_urls_reserved(self):
        for name in ("../film", "a/b", "a\\b", "CON", ""):
            with self.assertRaises(ExportError):
                self.plan("mp4", output_name=name)
        for asset in ("http://x/y", "/etc/passwd", "a/b", "x"):
            with self.assertRaises(ExportError):
                self.plan("mp4", asset_id=asset)

    def test_metadata_stripped_in_plan_with_warning(self):
        p = self.plan("mp4", metadata={"title": "F", "gps": "1"})
        self.assertEqual(p["metadata_kept"], {})
        self.assertEqual(p["metadata_removed"], ["gps", "title"])
        self.assertTrue(any("retirée" in w for w in p["warnings"]))

    def test_hdr_export_requires_10bit(self):
        p = self.plan("mkv", colorspace="rec2020_hlg", bit_depth=10)
        self.assertTrue(p["colorspace"]["hdr"])
        with self.assertRaises(ExportError):
            self.plan("mp4", colorspace="rec2020_pq", bit_depth=8)


class Catalogue(unittest.TestCase):
    def test_features_828_836(self):
        self.assertEqual(sorted(FEATURES), list(range(828, 837)))
        self.assertEqual(FEATURES[835]["status"], "a_creer")
        self.assertEqual(FEATURES[831]["status"], "moteur_separe")

    def test_spec_matches_features(self):
        spec = json.loads((HERE / "spec.json").read_text())
        self.assertEqual(spec["agent"], 95)
        self.assertEqual([t["feature_id"] for t in spec["tools"]],
                         list(range(828, 837)))
        for t in spec["tools"]:
            self.assertEqual(t["status"], FEATURES[t["feature_id"]]["status"])
            self.assertEqual(t["ai_tool"], FEATURES[t["feature_id"]]["ai_tool"])


if __name__ == "__main__":
    unittest.main()
