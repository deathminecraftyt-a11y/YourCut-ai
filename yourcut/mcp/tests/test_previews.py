"""Tests synthétiques aperçus QA MCP (planche-contact, avant/après, zones).

Vidéos lavfi minuscules générées en temporaire ; verdicts et plafonds
assertés, hash revérifiés sur les fichiers réels, aucun chemin public.
Lancer : python3 -m unittest yourcut.mcp.tests.test_previews -v
"""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import unittest

from yourcut.mcp.previews import (
    MAX_PAIRS, MAX_TILES, PreviewError, Previews, check_safe_zones,
    ensure_unverified, safe_zone_profile, select_moments,
    sheet_timestamps,
)

TMP = tempfile.mkdtemp(prefix="yourcut-previews-test-")
ART_RE = re.compile(r"^art_[0-9a-f]{24}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def make(name, source, seconds=4):
    path = os.path.join(TMP, name)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source,
         "-t", str(seconds), "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "28", "-pix_fmt", "yuv420p", path],
        check=True)
    return path


class SyntheticPreviews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = make("before.mp4", "testsrc2=size=180x320:rate=10")
        cls.after = make("after.mp4", "color=c=red:size=180x320:rate=10")
        # Recadrage : ratio différent, le combiné doit padder, pas échouer.
        cls.after_wide = make("after_wide.mp4",
                              "color=c=blue:size=320x180:rate=10")
        cls.out = os.path.join(TMP, "out")
        cls.previews = Previews(cls.out)

    def assert_ref(self, bundle, ref):
        self.assertRegex(ref["id"], ART_RE)
        self.assertRegex(ref["sha256"], SHA_RE)
        path = bundle.paths[ref["id"]]
        with open(path, "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(),
                             ref["sha256"])
        self.assertEqual(os.path.getsize(path), ref["bytes"])
        self.assertGreater(ref["width"], 0)
        self.assertGreater(ref["height"], 0)

    def assert_public_clean(self, bundle):
        public = bundle.to_public_dict()
        self.assertTrue(public["unverified"])
        dumped = json.dumps(public)
        self.assertNotIn(self.out, dumped)
        self.assertNotIn(TMP, dumped)
        self.assertNotIn('"path"', dumped)
        return public

    # -- planche-contact --------------------------------------------------
    def test_contact_sheet_grid_and_refs(self):
        bundle = self.previews.contact_sheet(
            self.before, interval_s=1.0, tile_width=90)
        public = self.assert_public_clean(bundle)
        self.assertEqual(public["tile_count"], 4)
        self.assertEqual(public["timestamps_s"], [0.0, 1.0, 2.0, 3.0])
        self.assertEqual((public["columns"], public["rows"]), (2, 2))
        self.assertEqual(public["tile_height"], 160)
        sheet = public["sheet"]
        self.assert_ref(bundle, sheet)
        # tile : 2 vignettes + padding 4 + marges 2x4.
        self.assertEqual(sheet["width"], 2 * 90 + 4 + 8)
        self.assertEqual(sheet["height"], 2 * 160 + 4 + 8)
        self.assertEqual(sheet["mime"], "image/jpeg")

    def test_contact_sheet_tile_cap(self):
        bundle = self.previews.contact_sheet(
            self.before, interval_s=0.1, max_tiles=8, tile_width=60)
        public = self.assert_public_clean(bundle)
        self.assertEqual(public["tile_count"], 8)
        self.assertAlmostEqual(public["interval_s"], 0.5, places=2)
        # Plafond dur prouvé en pur (sans extraire 60 images).
        stamps, _ = sheet_timestamps(600, 0.05, max_tiles=500)
        self.assertEqual(len(stamps), MAX_TILES)

    def test_contact_sheet_flags_and_safe_zone(self):
        bundle = self.previews.contact_sheet(
            self.before, interval_s=1.0, tile_width=90, safe_zone="shorts",
            flags=[{"start_s": 1.0, "end_s": 1.5, "severity": "fail"},
                   {"start_s": 2.5, "end_s": 3.5, "severity": "warn"}])
        public = self.assert_public_clean(bundle)
        self.assertEqual(public["flagged"],
                         [{"index": 1, "at_s": 1.0, "severity": "fail"},
                          {"index": 3, "at_s": 3.0, "severity": "warn"}])
        self.assertEqual(public["safe_zone_profile"], "shorts")
        with self.assertRaises(PreviewError):
            self.previews.contact_sheet(
                self.before, flags=[{"start_s": 2, "end_s": 1,
                                     "severity": "warn"}])

    # -- paires avant/après ----------------------------------------------
    def test_pairs_cap_12_priority_first_last(self):
        moments = [{"at_s": i * 0.2, "priority": i,
                    "reason": f"moment {i}"} for i in range(20)]
        bundle = self.previews.before_after_pairs(
            self.before, self.after, moments=moments, width=90)
        public = self.assert_public_clean(bundle)
        self.assertEqual(public["pair_count"], MAX_PAIRS)
        self.assertGreaterEqual(public["dropped_moments"], 8)
        times = [p["at_s"] for p in public["pairs"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual(times[0], 0.0)               # première image
        self.assertAlmostEqual(times[-1], 3.85, places=2)  # dernière
        reasons = {p["reason"] for p in public["pairs"]}
        # moment 19 (3,8 s) écarté : trop proche de la dernière image
        self.assertIn("moment 18", reasons)           # plus forte priorité gardée
        for pair in public["pairs"]:
            self.assertTrue(pair["changed"])          # testsrc2 vs rouge
            self.assertEqual(pair["fps"], {"num": 10, "den": 1})
            self.assertEqual(pair["timecode_frames"],
                             round(pair["at_s"] * 10))
            for key in ("before", "after", "combined"):
                self.assert_ref(bundle, pair[key])
            self.assertEqual(pair["combined"]["width"], 180)

    def test_pairs_hard_cap_and_validation(self):
        moments = [{"at_s": i * 0.25, "priority": i} for i in range(16)]
        selected, _ = select_moments(moments, 4.0, max_pairs=99)
        self.assertEqual(len(selected), MAX_PAIRS)
        with self.assertRaises(PreviewError):
            self.previews.before_after_pairs(
                self.before, self.after, moments=moments, max_pairs=0)

    def test_pairs_identical_unchanged_and_clamped(self):
        bundle = self.previews.before_after_pairs(
            self.before, self.before, width=90,
            moments=[{"at_s": 99, "reason": "trop loin"}],
            include_first_last=False)
        public = self.assert_public_clean(bundle)
        self.assertEqual(public["pair_count"], 1)
        pair = public["pairs"][0]
        self.assertFalse(pair["changed"])
        self.assertTrue(pair["clamped"])
        self.assertAlmostEqual(pair["at_s"], 3.85, places=2)
        self.assertEqual(pair["before"]["sha256"],
                         pair["after"]["sha256"])
        self.assertNotEqual(pair["before"]["id"], pair["after"]["id"])

    def test_pairs_different_aspect_ratio(self):
        bundle = self.previews.before_after_pairs(
            self.before, self.after_wide, width=90,
            moments=[{"at_s": 1.0}], include_first_last=False)
        pair = bundle.result["pairs"][0]
        self.assertTrue(pair["changed"])
        self.assertEqual(pair["combined"]["width"], 180)
        self.assertEqual(pair["combined"]["height"], 160)  # hauteur max

    def test_pairs_default_moments_and_safe_zone_risks(self):
        bundle = self.previews.before_after_pairs(
            self.before, self.after, width=90, safe_zone="shorts",
            boxes=[{"id": "sous-titre", "kind": "subtitle",
                    "x": 0.1, "y": 0.85, "w": 0.7, "h": 0.08}])
        public = self.assert_public_clean(bundle)
        self.assertGreaterEqual(public["pair_count"], 2)
        self.assertLessEqual(public["pair_count"], MAX_PAIRS)
        self.assertTrue(public["risks"])
        self.assertTrue(all(r["code"] == "safe_zone_text"
                            for r in public["risks"]))

    # -- aperçu unique ------------------------------------------------------
    def test_preview_frame_safe_zone_overlay_differs(self):
        plain = self.previews.preview_frame(self.before, at_s=1.0, width=180)
        zoned = self.previews.preview_frame(
            self.before, at_s=1.0, width=180, safe_zone="shorts",
            boxes=[{"id": "titre", "kind": "title",
                    "x": 0.2, "y": 0.02, "w": 0.6, "h": 0.06}])
        self.assert_public_clean(plain)
        public = self.assert_public_clean(zoned)
        self.assertNotEqual(plain.result["frame"]["sha256"],
                            public["frame"]["sha256"])
        self.assertEqual(public["frame"]["width"], 180)
        self.assertEqual(public["frame"]["height"], 320)
        self.assertEqual([r["zones"] for r in public["risks"]], [["top"]])
        clamped = self.previews.preview_frame(self.before, at_s=99, width=90)
        self.assertTrue(clamped.result["clamped"])
        with self.assertRaises(PreviewError):
            self.previews.preview_frame(self.before, at_s=-1)
        with self.assertRaises(PreviewError):
            self.previews.preview_frame(os.path.join(TMP, "absent.mp4"))

    # -- zones sûres (pur) --------------------------------------------------
    def test_safe_zone_profiles(self):
        shorts = safe_zone_profile("shorts")
        self.assertEqual(shorts["zones"],
                         {"top": 0.10, "bottom": 0.22,
                          "right": 0.12, "left": 0.04})
        self.assertAlmostEqual(shorts["safe_rect"]["h"], 0.68)
        with self.assertRaises(PreviewError):
            safe_zone_profile("myspace")

    def test_check_safe_zones(self):
        report = check_safe_zones([
            {"id": "centre", "kind": "subtitle",
             "x": 0.1, "y": 0.45, "w": 0.7, "h": 0.06},
            {"id": "bas", "kind": "subtitle",
             "x": 0.1, "y": 0.85, "w": 0.7, "h": 0.08},
            {"id": "petit", "kind": "text",
             "x": 0.1, "y": 0.45, "w": 0.5, "h": 0.01},
            {"id": "boutons", "kind": "logo",
             "x": 0.9, "y": 0.45, "w": 0.08, "h": 0.08},
        ], profile="shorts", at_s=12.0)
        self.assertTrue(report["unverified"])
        self.assertEqual(report["checked"], 4)
        by_box = {}
        for risk in report["risks"]:
            by_box.setdefault(risk["box_id"], []).append(risk)
        self.assertNotIn("centre", by_box)
        self.assertEqual(by_box["bas"][0]["code"], "safe_zone_text")
        self.assertEqual(by_box["bas"][0]["zones"], ["bottom"])
        self.assertGreater(by_box["bas"][0]["covered_fraction"], 0)
        self.assertEqual(by_box["bas"][0]["at_s"], 12.0)
        self.assertEqual(by_box["petit"][0]["code"], "text_too_small")
        self.assertEqual(by_box["boutons"][0]["code"], "safe_zone_box")
        self.assertEqual(by_box["boutons"][0]["zones"], ["right"])
        with self.assertRaises(PreviewError):
            check_safe_zones([{"x": 0.9, "y": 0.5, "w": 0.5, "h": 0.1}])

    # -- sélection d'instants (pur) -----------------------------------------
    def test_select_moments_dedupe_and_cap(self):
        moments = [{"at_s": 1.0, "priority": 1},
                   {"at_s": 1.1, "priority": 5, "reason": "gros"},
                   {"at_s": 2.0, "priority": 2},
                   {"at_s": 3.0, "priority": 3}]
        selected, dropped = select_moments(moments, 4.0, max_pairs=3)
        times = [m["at_s"] for m in selected]
        self.assertEqual(len(selected), 3)
        self.assertIn(0.0, times)
        self.assertIn(3.95, times)  # marge par défaut 0,05 s
        self.assertIn(1.1, times)  # doublon fusionné, priorité gardée
        self.assertGreaterEqual(dropped, 1)

    # -- unverified obligatoire ----------------------------------------------
    def test_unverified_always_present(self):
        for result in ({}, {"unverified": []}, {"unverified": ["x"]}):
            filled = ensure_unverified(dict(result))
            self.assertTrue(filled["unverified"])
            self.assertIn("x", ensure_unverified(
                {"unverified": ["x"]}, extra=["y", "x"])["unverified"])
        self.assertEqual(
            ensure_unverified({"unverified": ["x"]},
                              extra=["y", "x"])["unverified"].count("x"), 1)


if __name__ == "__main__":
    unittest.main()
