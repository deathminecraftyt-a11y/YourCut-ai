import unittest
from .render_codec_planner import (HW_ENCODERS, plan_codec, plan_render,
                                  split_frames)

ALL = {"libx264", "libx265", "libsvtav1", "prores_ks", "hevc_nvenc"}


class CodecTests(unittest.TestCase):
    def test_software_first_and_audio_loudness_pairing(self):
        for fam, enc in (("h264", "libx264"), ("hevc", "libx265"),
                         ("av1", "libsvtav1")):
            p = plan_codec(fam, ALL)
            self.assertEqual((p.encoder, p.audio_codec, p.loudness_lufs,
                              p.true_peak_dbtp, p.hardware),
                             (enc, "aac", -14.0, -1.0, False))

    def test_prores_master_pcm_no_loudness_norm(self):
        p = plan_codec("prores", ALL)
        self.assertEqual((p.encoder, p.container, p.audio_codec,
                          p.loudness_lufs),
                         ("prores_ks", "mov", "pcm_s16le", None))
        self.assertIn("Apple", p.licence_note)

    def test_missing_encoder_explains_and_offers_alternative(self):
        p = plan_codec("hevc", {"libx264"})
        self.assertIsNone(p.encoder)
        self.assertIn("libx265", p.fallback)
        self.assertIn("h264", p.fallback)

    def test_hardware_only_is_flagged(self):
        p = plan_codec("hevc", {"hevc_nvenc"})
        self.assertTrue(p.hardware and p.encoder in HW_ENCODERS)

    def test_closed_catalogue_and_containers(self):
        with self.assertRaises(ValueError):
            plan_codec("vp9", ALL)
        with self.assertRaises(ValueError):
            plan_codec("prores", ALL, container="mp4")


class RenderTests(unittest.TestCase):
    def test_cpu_default_separate_engine_cancellable(self):
        p = plan_render("cpu", 48)
        self.assertIn("Cycles CPU", p.engine)
        self.assertTrue(p.cancellable and p.chunks == ((1, 48),))

    def test_gpu_absent_falls_back_cpu_with_warning(self):
        p = plan_render("gpu", 10, gpu_available=False)
        self.assertEqual(p.mode, "cpu")
        self.assertTrue(any("GPU absent" in w for w in p.warnings))
        self.assertEqual(plan_render("gpu", 10, gpu_available=True).mode, "gpu")

    def test_distributed_exact_coverage_no_overlap(self):
        for frames, workers in ((100, 3), (7, 7), (5, 9), (240, 4)):
            chunks = split_frames(frames, workers)
            covered = [f for a, b in chunks for f in range(a, b + 1)]
            self.assertEqual(covered, list(range(1, frames + 1)))
        with self.assertRaises(ValueError):
            plan_render("distributed", 10, workers=1)

    def test_preview_reduced_never_master(self):
        p = plan_render("preview", 30, 3840, 2160)
        self.assertLessEqual((p.width, p.height), (640, 360))
        self.assertTrue(any("ne remplace pas" in w for w in p.warnings))

    def test_bounds(self):
        for bad in (lambda: plan_render("cpu", 0),
                    lambda: plan_render("cloud", 10),
                    lambda: split_frames(0, 2)):
            with self.assertRaises(ValueError):
                bad()


if __name__ == "__main__":
    unittest.main()
