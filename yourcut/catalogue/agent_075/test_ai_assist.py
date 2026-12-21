import unittest
from .ai_assist import (ChannelStats, ClipSpan, auto_color_correction,
                       detect_timeline_issues, improvement_suggestions,
                       shot_match, validate_agent_plan)


class TestColor(unittest.TestCase):
    def test_gray_world_neutralises_cast(self):
        # dominante rouge : gain_r < 1, gain_b > 1
        r = auto_color_correction(ChannelStats(0.6, 0.4, 0.3))
        self.assertLess(r["gain_r"], 1.0)
        self.assertGreater(r["gain_b"], 1.0)
        self.assertTrue(r["requires_approval"])

    def test_neutral_unchanged_and_bounds(self):
        r = auto_color_correction(ChannelStats(0.45, 0.45, 0.45))
        self.assertEqual((r["gain_r"], r["exposure_gain"]), (1.0, 1.0))
        dark = auto_color_correction(ChannelStats(0.01, 0.01, 0.01))
        self.assertLessEqual(dark["exposure_gain"], 2.0)

    def test_shot_match_moves_toward_reference(self):
        r = shot_match(ChannelStats(0.3, 0.3, 0.3), ChannelStats(0.6, 0.5, 0.4))
        self.assertGreater(r["offset_r"], 0.0)
        with self.assertRaises(ValueError):
            ChannelStats(1.5, 0.0, 0.0)


class TestIssues(unittest.TestCase):
    def test_gap_overlap_flash(self):
        clips = [ClipSpan("a", "V1", 0, 1000), ClipSpan("b", "V1", 1500, 2000),
                 ClipSpan("c", "V1", 1900, 1950)]
        kinds = {i["kind"] for i in detect_timeline_issues(clips)}
        self.assertEqual(kinds, {"gap", "overlap", "flash_frame"})

    def test_clean_timeline(self):
        clips = [ClipSpan("a", "V1", 0, 1000), ClipSpan("b", "V1", 1000, 2000)]
        self.assertEqual(detect_timeline_issues(clips), [])

    def test_suggestions_dedup_and_approval(self):
        s = improvement_suggestions([{"kind": "gap"}, {"kind": "gap"},
                                     {"kind": "loudness"}, {"kind": "???"}])
        self.assertEqual(len(s), 2)
        self.assertTrue(all(x["requires_approval"] for x in s))


class TestAgentPlan(unittest.TestCase):
    def test_valid_plan(self):
        steps = [{"tool": "yourcut.qa_report"},
                 {"tool": "yourcut.clip_trim", "write": True,
                  "requires_approval": True}]
        self.assertTrue(validate_agent_plan(
            steps, ["yourcut.qa_report", "yourcut.clip_trim"])["valid"])

    def test_shell_and_unapproved_write_rejected(self):
        steps = [{"tool": "yourcut.command_run"},
                 {"tool": "yourcut.clip_trim", "write": True}]
        r = validate_agent_plan(steps, ["yourcut.clip_trim"])
        self.assertFalse(r["valid"])
        self.assertEqual(len(r["errors"]), 2)


if __name__ == "__main__":
    unittest.main()
