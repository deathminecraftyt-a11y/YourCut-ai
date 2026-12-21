"""Tests agent 096 (ids 837-844) - pure logic only, no rendering."""
import os
import sys
import unittest

from .export_plan import KINDS, plan_export, render_subtitles, sequence_filename

BASE = dict(project_id="yc_demo", timeline_id="tl_main", stem="film")


class PlanTest(unittest.TestCase):
    def test_all_eight_kinds_map_to_features(self):
        self.assertEqual(sorted(v[0] for v in KINDS.values()),
                         list(range(837, 845)))

    def test_still(self):
        p = plan_export("still", fmt="png", at_s=1.5, **BASE)
        self.assertEqual(p["outputs"], ["film.png"])
        self.assertEqual(p["ai_tool"], "yourcut.export_still")
        with self.assertRaises(ValueError):
            plan_export("still", fmt="png", **BASE)  # at_s missing
        with self.assertRaises(ValueError):
            plan_export("still", fmt="exr", at_s=0, **BASE)

    def test_image_sequence_naming_and_padding(self):
        self.assertEqual(sequence_filename("shot", 7, 240, "png"),
                         "shot0007.png")
        self.assertEqual(sequence_filename("shot", 12345, 20000, "exr"),
                         "shot12345.exr")
        p = plan_export("image_sequence", fmt="png", frame_count=240, **BASE)
        self.assertEqual(p["outputs"], ["film0000.png", "film0239.png"])
        for bad in (0, -1, 10**7 + 1, 1.5, True):
            with self.assertRaises(ValueError):
                plan_export("image_sequence", fmt="png",
                            frame_count=bad, **BASE)
        with self.assertRaises(ValueError):
            sequence_filename("../evil", 0, 10, "png")

    def test_subtitles_srt_vtt_and_forgery_refused(self):
        cues = [{"start_s": 0, "end_s": 1.5, "text": "Bonjour"},
                {"start_s": 2, "end_s": 3.25, "text": "a --> b\n\n2 forged"}]
        srt = render_subtitles(cues, "srt")
        self.assertIn("00:00:00,000 --> 00:00:01,500", srt)
        self.assertEqual(srt.count("-->"), 2)  # text cannot forge a cue
        self.assertTrue(render_subtitles(cues, "vtt").startswith("WEBVTT"))
        with self.assertRaises(ValueError):  # overlap
            render_subtitles([{"start_s": 0, "end_s": 2, "text": "x"},
                              {"start_s": 1, "end_s": 3, "text": "y"}])
        p = plan_export("subtitles", fmt="srt", **BASE)
        self.assertEqual(p["outputs"], ["film.srt"])

    def test_audio_tracks_and_stems_per_track(self):
        p = plan_export("audio_tracks", fmt="wav",
                        track_ids=["voix", "musique"], **BASE)
        self.assertEqual(p["outputs"], ["film_voix.wav", "film_musique.wav"])
        s = plan_export("stems", fmt="flac", track_ids=["dialogue", "fx"],
                        sample_rate_hz=48000, bit_depth=24, **BASE)
        self.assertEqual(s["feature_id"], 841)
        for kw in (dict(track_ids=[]), dict(track_ids=["a", "a"]),
                   dict(track_ids=["../a"]),
                   dict(track_ids=["a"], sample_rate_hz=22050),
                   dict(track_ids=["a"], bit_depth=8)):
            with self.assertRaises(ValueError):
                plan_export("stems", fmt="wav", **{**BASE, **kw})
        with self.assertRaises(ValueError):  # mp3 stems refused (lossy)
            plan_export("stems", fmt="mp3", track_ids=["a"], **BASE)

    def test_interchange_xml_aaf_edl_loss_reports(self):
        for kind, fmt, out in (("xml", "fcpxml", "film.fcpxml"),
                               ("xml", "mlt", "film.mlt"),
                               ("aaf", "aaf", "film.aaf"),
                               ("edl", "edl", "film.edl")):
            p = plan_export(kind, fmt=fmt, **BASE)
            self.assertEqual(p["outputs"], [out])
            self.assertTrue(p["loss_report"])  # never silent
            self.assertEqual(p["ai_tool"], "yourcut.export_interchange")
        with self.assertRaises(ValueError):
            plan_export("edl", fmt="aaf", **BASE)

    def test_safe_ids_stem_and_qa(self):
        for kw in (dict(project_id="../x"), dict(stem="a/b"),
                   dict(stem=""), dict(timeline_id="tl main")):
            with self.assertRaises(ValueError):
                plan_export("edl", fmt="edl", **{**BASE, **kw})
        p = plan_export("edl", fmt="edl", **BASE)
        self.assertIn("no_unintended_black_frame", p["qa_checks"])
        self.assertTrue(p["unverified_until_rendered"])


if __name__ == "__main__":
    unittest.main()
