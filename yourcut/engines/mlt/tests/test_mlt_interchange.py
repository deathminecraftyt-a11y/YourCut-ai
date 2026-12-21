"""MLT interchange tests.

XML generation/validation always runs. The real 1s melt render runs only
when a melt binary is present on the machine, and is skipped cleanly
otherwise (reported as skipped, never as passed).
Run from repo root:
  python3 -m unittest discover -s yourcut/engines/mlt/tests -v
"""
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from yourcut.engines.mlt import (  # noqa: E402
    MeltNotFound, parse_timeline, probe_melt, render_timeline,
    synthetic_timeline, timeline_to_mlt_xml, validate_mlt_xml,
)
from yourcut.engines.mlt.__main__ import main as cli_main  # noqa: E402

MELT = probe_melt()


def timeline(**clip_overrides):
    clip = {"id": "c1", "start_frame": 0, "in_frame": 10, "out_frame": 39,
            "source": {"kind": "file", "path": "/media/a & b <test>.mp4"}}
    clip.update(clip_overrides)
    return {"version": 1, "title": "demo",
            "profile": {"width": 1280, "height": 720,
                        "fps_num": 30000, "fps_den": 1001},
            "tracks": [{"id": "V1", "kind": "video", "clips": [clip]}]}


class XmlGenerationTest(unittest.TestCase):
    def test_synthetic_1s_valid_and_lossless(self):
        xml, loss = timeline_to_mlt_xml(synthetic_timeline())
        stats = validate_mlt_xml(xml)
        self.assertEqual(loss.entries, [])
        self.assertEqual((stats["width"], stats["height"]), (320, 180))
        self.assertEqual(stats["total_frames"], 30)  # exactly 1s @30fps
        self.assertEqual(stats["entries"], 3)        # background + V1 + A1

    def test_tone_emits_frequency_property(self):
        # Regression (real melt render, 2026-12-21): MLT's tone producer
        # reads "frequency" (default 1000 Hz), not "resource"; without it
        # a 440 Hz clip rendered at 1000 Hz.
        xml, _ = timeline_to_mlt_xml(synthetic_timeline())
        self.assertIn("<property name=\"frequency\">440</property>", xml)

    def test_deterministic_and_escaped(self):
        xml1, _ = timeline_to_mlt_xml(timeline())
        xml2, _ = timeline_to_mlt_xml(timeline())
        self.assertEqual(xml1, xml2)
        self.assertIn("a &amp; b &lt;test&gt;.mp4", xml1)
        root = ET.fromstring(xml1)
        resources = [p.text for p in root.iter("property")
                     if p.get("name") == "resource"]
        self.assertIn("/media/a & b <test>.mp4", resources)

    def test_profile_rational_fps_and_aspect(self):
        xml, _ = timeline_to_mlt_xml(timeline())
        profile = ET.fromstring(xml).find("profile")
        self.assertEqual(profile.get("frame_rate_num"), "30000")
        self.assertEqual(profile.get("frame_rate_den"), "1001")
        self.assertEqual((profile.get("display_aspect_num"),
                          profile.get("display_aspect_den")), ("16", "9"))

    def test_gaps_and_trailing_blank_preserve_timing(self):
        data = timeline(start_frame=15)  # 15 blank + 30 clip = 45 on V1
        data["tracks"].append({"id": "A1", "kind": "audio", "clips": [
            {"id": "t", "start_frame": 0, "in_frame": 0, "out_frame": 59,
             "source": {"kind": "tone", "frequency_hz": 440}}]})
        xml, loss = timeline_to_mlt_xml(data)
        stats = validate_mlt_xml(xml)  # raises unless every playlist = 60
        self.assertEqual(stats["total_frames"], 60)
        self.assertEqual(loss.entries, [])
        blanks = [b.get("length") for b in ET.fromstring(xml).iter("blank")]
        self.assertEqual(blanks, ["15", "15"])  # head gap + trailing pad

    def test_audio_track_hidden_from_video_and_transitions(self):
        xml, _ = timeline_to_mlt_xml(synthetic_timeline())
        root = ET.fromstring(xml)
        tracks = root.find("tractor[@id='timeline']").findall("track")
        self.assertEqual([t.get("hide") for t in tracks],
                         ["audio", None, "video"])
        services = [p.text for p in root.iter("property")
                    if p.get("name") == "mlt_service"]
        self.assertIn("mix", services)
        self.assertIn("composite", services)

    def test_gain_filter_and_mute(self):
        xml, _ = timeline_to_mlt_xml(timeline(gain_db=-6))
        self.assertIn("<property name=\"level\">-6dB</property>", xml)
        xml, _ = timeline_to_mlt_xml(timeline(muted=True, gain_db=-6))
        self.assertIn("<property name=\"audio_index\">-1</property>", xml)
        self.assertNotIn("volume", xml)  # no gain filter on a muted clip

    def test_hidden_track_becomes_blank_with_major_loss(self):
        data = synthetic_timeline()
        data["tracks"][0]["hidden"] = True
        xml, loss = timeline_to_mlt_xml(data)
        validate_mlt_xml(xml)
        self.assertIn("hidden_track_skipped", loss.codes())
        self.assertTrue(loss.has_major)


class LossReportTest(unittest.TestCase):
    def test_every_loss_is_reported_with_path(self):
        data = timeline(
            opacity=0.5, speed=2.0, transition_in="crossfade",
            effects=[{"kind": "blur", "radius": 4}, {"kind": "gain",
                                                       "gain_db": 3}],
            gain_db=30, mystery_key=True)
        data["future_top_key"] = 1
        _, loss = timeline_to_mlt_xml(data)
        codes = loss.codes()
        for expected in ("opacity_not_applied", "speed_not_applied",
                         "unsupported_transition", "unsupported_effect",
                         "gain_clamped", "unsupported_key"):
            self.assertIn(expected, codes)
        self.assertEqual(codes.count("unsupported_key"), 2)  # clip + top
        self.assertTrue(all(e.path for e in loss.entries))
        report = json.loads(loss.to_json())
        self.assertFalse(report["lossless"])
        self.assertGreater(report["counts"]["major"], 0)

    def test_text_and_unknown_sources_become_placeholders(self):
        data = timeline(source={"kind": "text", "text": "Bonjour"})
        xml, loss = timeline_to_mlt_xml(data)
        validate_mlt_xml(xml)  # timing preserved
        self.assertIn("text_placeholder", loss.codes())
        data = timeline(source={"kind": "hologram"})
        _, loss = timeline_to_mlt_xml(data)
        self.assertIn("unknown_source_placeholder", loss.codes())

    def test_missing_file_only_when_checked(self):
        _, loss = timeline_to_mlt_xml(timeline())
        self.assertNotIn("missing_file", loss.codes())
        _, loss = timeline_to_mlt_xml(timeline(), check_files=True)
        self.assertIn("missing_file", loss.codes())

    def test_duplicate_and_unsafe_ids(self):
        data = synthetic_timeline()
        data["tracks"][1]["clips"][0]["id"] = "blue"  # duplicate of V1 clip
        xml, loss = timeline_to_mlt_xml(data)
        validate_mlt_xml(xml)
        self.assertIn("duplicate_clip_id", loss.codes())
        data = timeline(id="bad id/with slash")
        xml, loss = timeline_to_mlt_xml(data)
        validate_mlt_xml(xml)
        self.assertIn("id_sanitized", loss.codes())


class ValidationTest(unittest.TestCase):
    def test_structural_errors_raise(self):
        bad = timeline(out_frame=5)  # out < in
        with self.assertRaises(ValueError):
            parse_timeline(bad)
        overlap = synthetic_timeline()
        overlap["tracks"][0]["clips"].append(
            {"id": "x", "start_frame": 10, "in_frame": 0, "out_frame": 20,
             "source": {"kind": "color", "color": "red"}})
        with self.assertRaisesRegex(ValueError, "overlap"):
            parse_timeline(overlap)
        for mutate in (
                lambda d: d.update(version=2),
                lambda d: d["profile"].update(width=8),
                lambda d: d["profile"].update(fps_num=0),
                lambda d: d.update(tracks=[]),
                lambda d: d["tracks"][0].update(kind="subtitle")):
            data = timeline()
            mutate(data)
            with self.assertRaises(ValueError):
                parse_timeline(data)

    def test_validate_rejects_broken_references(self):
        xml, _ = timeline_to_mlt_xml(synthetic_timeline())
        broken = xml.replace('producer="producer_blue"',
                             'producer="producer_ghost"', 1)
        with self.assertRaises(ValueError):
            validate_mlt_xml(broken)
        with self.assertRaises(ValueError):
            validate_mlt_xml("<mlt><profile/></mlt>")
        with self.assertRaises(ValueError):
            validate_mlt_xml("not xml at all")


class MeltRunnerTest(unittest.TestCase):
    def test_probe_shape(self):
        info = probe_melt()
        self.assertIsInstance(info.present, bool)
        if info.present:
            self.assertTrue(Path(info.path).is_file())
        else:
            self.assertIsNone(info.path)

    def test_render_without_melt_keeps_artefacts(self):
        if MELT.present:
            self.skipTest("melt present: covered by the real render test")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(MeltNotFound):
                render_timeline(synthetic_timeline(), tmp, "demo1s")
            # .mlt + loss report survive for another machine / editor.
            xml = (Path(tmp) / "demo1s.mlt").read_text(encoding="utf-8")
            self.assertEqual(validate_mlt_xml(xml)["total_frames"], 30)
            loss = json.loads((Path(tmp) / "demo1s.loss.json")
                              .read_text(encoding="utf-8"))
            self.assertTrue(loss["lossless"])

    @unittest.skipUnless(MELT.present, "melt absent on this machine")
    def test_real_melt_render_1s_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = render_timeline(synthetic_timeline(), tmp, "demo1s",
                                     preset_id="mp4-h264", timeout_s=120)
            self.assertTrue(Path(result.output_path).is_file())
            self.assertGreater(result.size_bytes, 0)
            self.assertEqual(result.xml_stats["total_frames"], 30)
            self.assertTrue(result.loss["lossless"])

    def test_cli_convert_and_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "timeline.json"
            src.write_text(json.dumps(synthetic_timeline()), encoding="utf-8")
            out, loss = Path(tmp) / "out.mlt", Path(tmp) / "loss.json"
            rc = cli_main(["convert", str(src), "-o", str(out),
                           "--loss", str(loss)])
            self.assertEqual(rc, 0)
            self.assertEqual(validate_mlt_xml(
                out.read_text(encoding="utf-8"))["total_frames"], 30)
            self.assertTrue(json.loads(loss.read_text())["lossless"])
            self.assertEqual(cli_main(["probe"]), 0 if MELT.present else 3)


if __name__ == "__main__":
    unittest.main()
