"""Confinement HLS/manifest de la QA : rejet suffixe + contenu avant
tout ffmpeg/ffprobe, ``-protocol_whitelist file`` sur chaque entrée,
processus bornés (timeout/plafonds finis).
Lancer : python3 -m unittest yourcut.qa.tests.test_confinement -v"""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

from yourcut.qa import analyze
from yourcut.qa.alpha_mire import measure_variant
from yourcut.qa.runner import QaError, Runner

HLS = ("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n"
       "#EXTINF:1.0,\n../outside/seg.ts\n#EXT-X-ENDLIST\n")


class FakeRunner:
    ffmpeg = "ffmpeg"
    ffprobe = "ffprobe"

    def __init__(self):
        self.calls = []

    def run(self, binary, args):
        self.calls.append((binary, list(args)))
        if binary == self.ffprobe:
            payload = {"streams": [{
                "codec_type": "audio", "codec_name": "aac",
                "sample_rate": "48000", "channels": 2}],
                "format": {"duration": "3.0", "size": "123"}}
            return SimpleNamespace(
                returncode=0, stdout=json.dumps(payload).encode(),
                stderr=b"")
        stderr = b""
        if any("loudnorm" in a for a in args):
            stderr = (b'{"input_i": "-16.0", "input_tp": "-3.0",'
                      b' "input_lra": "1.0"}')
        return SimpleNamespace(returncode=0, stdout=b"", stderr=stderr)


class ExplodingRunner(FakeRunner):
    def run(self, binary, args):  # ne doit jamais être atteint
        raise AssertionError(f"processus lancé sur un manifest: {args}")


class ManifestRefused(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="yourcut-qa-conf-")

    def write(self, name, content):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def assert_refused(self, path):
        report = analyze(path, runner=ExplodingRunner())
        self.assertEqual(report["status"], "fail", report)
        self.assertIn("manifest_refused",
                      {c["code"] for c in report["checks"]})

    def test_hls_suffix_refused_without_process(self):
        self.assert_refused(self.write("render.m3u8", HLS))

    def test_hls_suffix_uppercase_refused(self):
        self.assert_refused(self.write("render.M3U8", HLS))

    def test_dash_suffix_refused(self):
        self.assert_refused(self.write(
            "render.mpd",
            '<?xml version="1.0"?><MPD><Period/></MPD>'))

    def test_hls_content_disguised_as_mp4_refused(self):
        self.assert_refused(self.write("render.mp4", HLS))

    def test_dash_content_disguised_as_mp4_refused(self):
        self.assert_refused(self.write(
            "render.mp4",
            '<?xml version="1.0"?>\n<MPD xmlns="urn:mpeg:dash">'
            "<Period/></MPD>"))

    def test_ffconcat_content_disguised_refused(self):
        self.assert_refused(self.write(
            "render.mp4", "ffconcat version 1.0\nfile ../outside/seg.ts\n"))

    def test_alpha_mire_manifest_refused_without_process(self):
        path = self.write("mire.m3u8", HLS)
        with self.assertRaises(QaError):
            measure_variant(path, runner=ExplodingRunner())


class ProtocolWhitelist(unittest.TestCase):
    def test_every_input_whitelisted_file_only(self):
        tmp = tempfile.mkdtemp(prefix="yourcut-qa-conf-")
        path = os.path.join(tmp, "render.mp4")
        with open(path, "wb") as fh:
            fh.write(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
        runner = FakeRunner()
        report = analyze(path, preset_id="podcast-audio", runner=runner)
        self.assertNotIn("manifest_refused",
                         {c["code"] for c in report["checks"]})
        # ffprobe + décodage + silence + loudnorm + astats.
        self.assertGreaterEqual(len(runner.calls), 5)
        for binary, args in runner.calls:
            pairs = list(zip(args, args[1:]))
            self.assertIn(("-protocol_whitelist", "file"), pairs,
                          (binary, args))
            wl = args.index("-protocol_whitelist")
            if "-i" in args:
                self.assertLess(wl, args.index("-i"), (binary, args))
            else:  # ffprobe : whitelist avant le fichier positionnel
                self.assertLess(wl, args.index(path), (binary, args))


class BoundedRunner(unittest.TestCase):
    def test_non_finite_or_non_positive_bounds_refused(self):
        for kwargs in ({"timeout": math.inf}, {"timeout": math.nan},
                       {"timeout": 0}, {"timeout": -1}, {"timeout": True},
                       {"max_output_bytes": math.inf},
                       {"max_output_bytes": 0}):
            with self.assertRaises(QaError, msg=str(kwargs)):
                Runner(**kwargs)

    def test_timeout_kills_process(self):
        runner = Runner(timeout=0.2)
        with self.assertRaises(QaError):
            runner.run(sys.executable,
                       ["-c", "import time; time.sleep(10)"])

    def test_output_cap_kills_process(self):
        runner = Runner(timeout=10, max_output_bytes=1024)
        with self.assertRaises(QaError):
            runner.run(sys.executable,
                       ["-c", "print('x' * 100000)"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe absent")
class RealFfmpeg(unittest.TestCase):
    def test_hls_escaping_segment_refused_end_to_end(self):
        tmp = tempfile.mkdtemp(prefix="yourcut-qa-conf-")
        outside = os.path.join(tmp, "outside")
        inside = os.path.join(tmp, "inside")
        os.makedirs(outside)
        os.makedirs(inside)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "sine=frequency=440", "-t", "1", "-c:a", "aac", "-f",
             "mpegts", os.path.join(outside, "seg.ts")], check=True)
        playlist = os.path.join(inside, "render.m3u8")
        with open(playlist, "w", encoding="utf-8") as fh:
            fh.write(HLS)
        # Preuve du trou fermé : ffprobe sait suivre le segment externe,
        # même avec -protocol_whitelist file (segment local).
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file",
             "-show_entries", "format=duration", "-of", "csv=p=0",
             playlist], capture_output=True, text=True)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        report = analyze(playlist)
        self.assertEqual(report["status"], "fail", report)
        self.assertIn("manifest_refused",
                      {c["code"] for c in report["checks"]})

    def test_legit_media_still_analyzed(self):
        tmp = tempfile.mkdtemp(prefix="yourcut-qa-conf-")
        path = os.path.join(tmp, "render.m4a")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000,volume=8dB", "-t", "1",
             "-c:a", "aac", "-ar", "48000", "-ac", "2", path], check=True)
        report = analyze(path, preset_id="podcast-audio")
        codes = {c["code"] for c in report["checks"]}
        self.assertNotIn("manifest_refused", codes)
        self.assertNotIn("unreadable", codes)
        self.assertIn("probe", report)


if __name__ == "__main__":
    unittest.main()
