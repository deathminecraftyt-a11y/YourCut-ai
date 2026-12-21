import unittest

from yourcut.catalogue.agent_063.audio_export_metering import (
    channel_layout, lufs_verdict, monitoring_plan, plan_separate_tracks,
    plan_stems, stereo_fold_gains, validate_vst3_id, vu_meter,
)


class TestAgent063(unittest.TestCase):
    def test_layouts(self):
        self.assertEqual(channel_layout("mono")["channels"], 1)
        self.assertEqual(channel_layout("Stereo")["channels"], 2)
        self.assertTrue(channel_layout("5.1")["multichannel"])
        self.assertEqual(channel_layout("7.1")["channels"], 8)
        with self.assertRaises(ValueError):
            channel_layout("quad")

    def test_fold_drops_lfe(self):
        gains = stereo_fold_gains("5.1")
        self.assertEqual(gains["LFE"], (0.0, 0.0))
        self.assertEqual(gains["C"], (0.7071, 0.7071))

    def test_separate_tracks_mute_and_solo(self):
        tracks = [{"id": "a"}, {"id": "b", "muted": True}, {"id": "c", "layout": "mono"}]
        self.assertEqual([p["track_id"] for p in plan_separate_tracks(tracks)], ["a", "c"])
        solo = [{"id": "a"}, {"id": "b", "solo": True}]
        self.assertEqual([p["track_id"] for p in plan_separate_tracks(solo)], ["b"])
        with self.assertRaises(ValueError):
            plan_separate_tracks([{"id": "a"}, {"id": "a"}])
        with self.assertRaises(ValueError):
            plan_separate_tracks([{"id": "a", "muted": True}])

    def test_stems_no_double_assign(self):
        plan = plan_stems({"voice": ["v1"], "music": ["m1", "m2"]})
        self.assertEqual(plan[0]["start_offset_s"], 0.0)
        with self.assertRaises(ValueError):
            plan_stems({"voice": ["x"], "music": ["x"]})

    def test_voice_offset_caption_guard(self):
        with self.assertRaises(ValueError):
            plan_stems({"voice": ["v1"]}, voice_offset_s=0.5)
        plan = plan_stems({"voice": ["v1"]}, voice_offset_s=0.5, declared_offset=True)
        self.assertEqual(plan[0]["start_offset_s"], 0.5)

    def test_vu_meter(self):
        self.assertEqual(vu_meter(None)["zone"], "no_reading")
        self.assertEqual(vu_meter(0.0)["dbfs"], None)
        self.assertEqual(vu_meter(1.0), {"dbfs": 0.0, "zone": "red", "clipping": True})
        self.assertEqual(vu_meter(0.1)["zone"], "green")   # -20 dBFS
        self.assertEqual(vu_meter(0.5)["zone"], "yellow")  # -6 dBFS

    def test_lufs(self):
        self.assertEqual(lufs_verdict(None)["verdict"], "no_reading")
        self.assertEqual(lufs_verdict(-14.2, true_peak_dbtp=-1.5)["verdict"], "pass")
        self.assertEqual(lufs_verdict(-20.0)["suggested_gain_db"], 6.0)
        self.assertEqual(lufs_verdict(-14.0, true_peak_dbtp=-0.2)["verdict"], "fail_true_peak")

    def test_monitoring(self):
        with self.assertRaises(ValueError):
            monitoring_plan(None)
        plan = monitoring_plan("Speakers", "Mic", input_monitoring=True)
        self.assertTrue(plan["warnings"])
        self.assertFalse(monitoring_plan("Phones", "Mic", input_monitoring=True,
                                         headphones=True)["warnings"])

    def test_vst3_id(self):
        self.assertTrue(validate_vst3_id("vst3:" + "0123456789ABCDEF" * 2))
        self.assertFalse(validate_vst3_id("vst3:xyz"))
        self.assertFalse(validate_vst3_id("clap:0123"))


if __name__ == "__main__":
    unittest.main()
