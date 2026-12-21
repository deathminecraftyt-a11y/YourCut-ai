import unittest
try:
    from .audio_formats import plan, FORMATS
except ImportError:
    from yourcut.catalogue.agent_091.audio_formats import plan, FORMATS


class T(unittest.TestCase):
    def test_all_eight_formats(self):
        self.assertEqual(sorted(f["feature_id"] for f in FORMATS.values()),
                         list(range(793, 801)))
        for fmt in FORMATS:
            r = plan("asset_1", fmt)
            self.assertTrue(r["approval_required"])
            self.assertEqual(r["render"], "plan_only")
            self.assertTrue(r["qa_expectation"]["probe"]["audio_present"])
            self.assertTrue(r["qa_expectation"]["unverified_until_render"])

    def test_lossy_vs_lossless_params(self):
        self.assertEqual(plan("a", "mp3")["params"]["bitrate_kbps"], 192)
        self.assertEqual(plan("a", "aac", {"container": "m4a"})["container"], "m4a")
        flac = plan("a", "flac", {"flac_level": 8, "bit_depth": 24})
        self.assertEqual(flac["params"]["flac_level"], 8)
        self.assertNotIn("bitrate_kbps", flac["params"])
        self.assertEqual(plan("a", "pcm")["codec"], "pcm_s24le")
        self.assertEqual(plan("a", "aiff", {"bit_depth": 24})["codec"], "pcm_s24be")

    def test_ogg_is_container_codec_explicit(self):
        self.assertEqual(plan("a", "ogg")["codec"], "vorbis")
        self.assertEqual(plan("a", "ogg", {"ogg_codec": "opus"})["codec"], "opus")
        with self.assertRaises(ValueError):
            plan("a", "ogg", {"ogg_codec": "mp3"})

    def test_separate_engine_statuses(self):
        for fmt in ("ogg", "opus", "ac3"):
            self.assertEqual(plan("a", fmt)["status"], "moteur_separe", fmt)
        for fmt in ("mp3", "aac", "flac", "aiff", "pcm"):
            self.assertEqual(plan("a", fmt)["status"], "codee_non_prouvee", fmt)

    def test_validation(self):
        bad = [lambda: plan("../x", "mp3"),
               lambda: plan("a", "wav"),
               lambda: plan("a", "mp3", {"channels": 6}),
               lambda: plan("a", "mp3", {"bitrate_kbps": 999}),
               lambda: plan("a", "flac", {"bitrate_kbps": 320}),
               lambda: plan("a", "flac", {"flac_level": 9}),
               lambda: plan("a", "opus", {"sample_rate": 44100}),
               lambda: plan("a", "ac3", {"channels": 8}),
               lambda: plan("a", "aac", {"container": "ogg"}),
               lambda: plan("a", "pcm", {"bit_depth": 12}),
               lambda: plan("a", "mp3", {"shell": "rm"})]
        for fn in bad:
            with self.assertRaises(ValueError):
                fn()


if __name__ == "__main__":
    unittest.main()
