import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.ffmpeg import (PRESETS, EncoderUnavailable, FfmpegEngine,
                                    FfmpegJob, JobKind, available_encoders,
                                    get_preset, resolve_routes)
from yourcut.engines.ffmpeg.encoders import parse_encoders

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
AVAILABLE = available_encoders() if HAS_FFMPEG else frozenset()


class RouteUnitTests(unittest.TestCase):
    def test_parse_encoders(self):
        text = ("Encoders:\n V..... libx265  libx265 H.265\n"
                " A....D aac AAC\n nonsense line\n")
        self.assertEqual(parse_encoders(text), {"libx265", "aac"})

    def test_software_first_and_fallback_translation(self):
        routes = resolve_routes("av1", 30, "8", "mp4",
                                available={"libaom-av1", "librav1e",
                                           "av1_nvenc"})
        self.assertEqual([r.encoder for r in routes],
                         ["libaom-av1", "librav1e", "av1_nvenc"])
        self.assertTrue(all(r.fallback for r in routes))
        self.assertIn("-cpu-used", routes[0].args)   # aom: no -preset
        self.assertNotIn("-preset", routes[0].args)
        self.assertIn("-qp", routes[1].args)         # rav1e: quantizer
        self.assertIn("-cq", routes[2].args)         # nvenc: cq, not crf

    def test_hevc_hvc1_tag_only_in_mp4(self):
        mp4 = resolve_routes("hevc", 24, "medium", "mp4",
                             available={"libx265"})[0]
        mkv = resolve_routes("hevc", 24, "medium", "mkv",
                             available={"libx265"})[0]
        self.assertIn("hvc1", mp4.args)
        self.assertNotIn("hvc1", mkv.args)
        self.assertFalse(mp4.fallback)

    def test_unavailable_explains_and_suggests_alternative(self):
        with self.assertRaises(EncoderUnavailable) as ctx:
            resolve_routes("hevc", 24, "medium", "mp4", available=set())
        self.assertIn("libx265", str(ctx.exception))
        self.assertIn("youtube-1080p", str(ctx.exception))

    def test_catalogue_hevc_av1_presets(self):
        for preset_id, family in (("hevc-1080p", "hevc"), ("hevc-4k", "hevc"),
                                  ("hevc-shorts-1080x1920", "hevc"),
                                  ("av1-libre", "av1"),
                                  ("av1-shorts-1080x1920", "av1"),
                                  ("av1-4k", "av1")):
            preset = get_preset(preset_id)
            self.assertEqual(preset.codec_family, family)
            self.assertEqual(preset.loudness_lufs, -14.0)
        for preset in PRESETS.values():
            if preset.video_codec:
                self.assertIsNotNone(preset.codec_family, preset.id)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RealShortEncodeTests(unittest.TestCase):
    def _encode(self, preset_id, size):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-y",
                 "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:duration=1",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                 "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                 "-shortest", str(root / "src.mp4")],
                check=True, capture_output=True)
            engine = FfmpegEngine(root, root / "jobs", {"clip1": "src.mp4"})
            return engine.run(FfmpegJob(JobKind.ENCODE, "clip1",
                                        preset_id, "out"))

    @unittest.skipUnless("libx265" in AVAILABLE, "libx265 absent")
    def test_hevc_1080p_short(self):
        result = self._encode("hevc-1080p", "640x360")
        print(f"\n[real] hevc {result.encoder} {result.duration_ms} ms "
              f"{result.size_bytes} o {result.probe.video_codec} "
              f"loudness={result.loudness_lufs}")
        self.assertEqual(result.encoder, "libx265")
        self.assertEqual(result.probe.video_codec, "hevc")
        self.assertEqual((result.probe.width, result.probe.height),
                         (1920, 1080))

    @unittest.skipUnless(AVAILABLE & {"libsvtav1", "libaom-av1", "librav1e"},
                         "no software AV1 encoder")
    def test_av1_shorts_short(self):
        result = self._encode("av1-shorts-1080x1920", "360x640")
        print(f"\n[real] av1 {result.encoder} {result.duration_ms} ms "
              f"{result.size_bytes} o {result.probe.video_codec} "
              f"loudness={result.loudness_lufs}")
        self.assertEqual(result.probe.video_codec, "av1")
        self.assertEqual((result.probe.width, result.probe.height),
                         (1080, 1920))


    @unittest.skipUnless("libx264" in AVAILABLE, "libx264 absent")
    def test_failed_encoder_falls_back_to_next_candidate(self):
        # First candidate fails (invalid CRF, like a dead GPU encoder
        # listed by -encoders); the engine must retry the next route.
        from unittest import mock
        from yourcut.engines.ffmpeg import engine as engine_mod
        from yourcut.engines.ffmpeg.encoders import EncoderRoute
        bad = EncoderRoute("h264", "libx264",
                           ("-preset", "bogus-preset"), False)
        good = EncoderRoute("h264", "libx264",
                            ("-crf", "23", "-preset", "veryfast"), True)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-y", "-f", "lavfi",
                 "-i", "testsrc2=size=320x180:rate=30:duration=1",
                 "-c:v", "libx264", "-preset", "ultrafast",
                 str(root / "src.mp4")], check=True, capture_output=True)
            engine = FfmpegEngine(root, root / "jobs", {"clip1": "src.mp4"})
            with mock.patch.object(engine_mod, "resolve_routes",
                                   return_value=[bad, good]):
                result = engine.run(FfmpegJob(JobKind.PROXY, "clip1",
                                              "proxy-540p", "out"))
            self.assertEqual(result.probe.video_codec, "h264")
            self.assertTrue(any("falling back" in w
                                for w in result.warnings), result.warnings)


if __name__ == "__main__":
    unittest.main()
