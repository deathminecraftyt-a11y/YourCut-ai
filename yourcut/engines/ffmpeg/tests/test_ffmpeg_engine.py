import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.ffmpeg import (FfmpegEngine, FfmpegError, FfmpegJob,
                                    JobKind, get_preset)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class ValidationTests(unittest.TestCase):
    def test_unknown_preset_refused(self):
        with self.assertRaises(ValueError):
            get_preset("rm-rf")

    def test_path_traversal_ids_refused(self):
        for bad in ("../secret", "/etc/passwd", "a/b", ""):
            with self.assertRaises(ValueError):
                FfmpegJob(JobKind.ENCODE, bad, "proxy-540p", "out")
            with self.assertRaises(ValueError):
                FfmpegJob(JobKind.ENCODE, "asset1", "proxy-540p", bad)

    def test_unknown_asset_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = FfmpegEngine(tmp, tmp, {})
            job = FfmpegJob(JobKind.ENCODE, "ghost", "proxy-540p", "out")
            with self.assertRaises(FfmpegError):
                engine.run(job)

    def test_registry_escape_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = FfmpegEngine(tmp, tmp, {"evil": "../outside.mp4"})
            job = FfmpegJob(JobKind.ENCODE, "evil", "proxy-540p", "out")
            with self.assertRaises(FfmpegError):
                engine.run(job)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RealEncodeTests(unittest.TestCase):
    def test_shorts_encode_measured(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src.mp4"
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-y",
                 "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=2",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                 "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                 "-shortest", str(src)], check=True, capture_output=True)
            engine = FfmpegEngine(root, root / "jobs", {"clip1": "src.mp4"})
            job = FfmpegJob(JobKind.ENCODE, "clip1", "shorts-1080x1920", "short")
            result = engine.run(job)
            print(f"\n[real] {result.duration_ms} ms, {result.size_bytes} o, "
                  f"{result.probe.width}x{result.probe.height} "
                  f"{result.probe.video_codec}/{result.probe.audio_codec} "
                  f"{result.probe.duration_s:.2f}s "
                  f"loudness={result.loudness_lufs} LUFS tp={result.true_peak_dbtp}")
            self.assertEqual((result.probe.width, result.probe.height), (1080, 1920))
            self.assertEqual(result.probe.video_codec, "h264")
            self.assertGreater(result.probe.duration_s, 1.5)
            self.assertIsNotNone(result.loudness_lufs)
            self.assertAlmostEqual(result.loudness_lufs, -14.0, delta=2.0)


if __name__ == "__main__":
    unittest.main()
