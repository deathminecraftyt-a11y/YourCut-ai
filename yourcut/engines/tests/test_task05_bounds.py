"""Tâche 5 plan concret : bornes moteurs (descendants, agrégats,
NaN/inf, confinement manifests déguisés, captions/voix bornées,
consentement épinglé et borné). Reproductions d'abord constatées
hors tests : descendant aux pipes fermés survivant à run_bounded,
MPD derrière un commentaire XML de 5 Kio accepté, PNG bomb décompressé
sans borne, durée NaN acceptée par silences."""
import json
import os
import struct
import sys
import tempfile
import time
import unittest
import wave
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from yourcut.engines import _proc
from yourcut.engines._confinement import reject_nested_manifest
from yourcut.engines._proc import (ProcOutputTooLarge, run_bounded)
from yourcut.engines.blender.engine import (BlenderEngine, BlenderError,
                                            _png_rgba_stats)
from yourcut.engines.captions.engine import CaptionsEngine, CaptionsError
from yourcut.engines.captions.types import TranscribeJob
from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
from yourcut.engines.mlt.__main__ import main as mlt_main
from yourcut.engines.scenes.engine import (ScenesEngine, ScenesError,
                                           build_scenes)
from yourcut.engines.silences.engine import (SilencesEngine, SilencesError,
                                             parse_silencedetect)
from yourcut.engines.voice.consent import ConsentError, parse_consent
from yourcut.engines.voice.engine import VoiceEngine, VoiceError
from yourcut.engines.voice.runner import make_kokoro_runner
from yourcut.engines.voice.types import EngineKind, VoiceJob

PY = sys.executable
NAN, INF = float("nan"), float("inf")


class DescendantTests(unittest.TestCase):
    def test_detached_pipe_grandchild_is_killed(self):
        # Parent exits, grandchild closed its pipes: invisible to the
        # readers, it must still not outlive the bounded run.
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "alive.txt"
            child = (f"import time;time.sleep(1);"
                     f"open({str(marker)!r},'w').write('x')")
            code = ("import subprocess,sys;"
                    f"subprocess.Popen([sys.executable,'-c',{child!r}],"
                    "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,"
                    "stdin=subprocess.DEVNULL)")
            run_bounded([PY, "-c", code], timeout_s=30)
            time.sleep(2)
            self.assertFalse(marker.exists())

    def test_windows_kill_tree_uses_taskkill_T(self):
        with mock.patch.object(_proc.subprocess, "run") as run:
            self.assertTrue(_proc._windows_kill_tree(4242))
        args = run.call_args[0][0]
        self.assertEqual(args, ["taskkill", "/PID", "4242", "/T", "/F"])


class WatchDirTests(unittest.TestCase):
    def test_aggregate_dir_cap_kills_during_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = (f"import time;"
                    f"[open({tmp!r}+'/f%d'%i,'wb').write(b'x'*60000) "
                    f"for i in range(4)];time.sleep(120)")
            start = time.monotonic()
            with self.assertRaises(ProcOutputTooLarge):
                run_bounded([PY, "-c", code], timeout_s=90,
                            watch_dirs=[(tmp, 100_000)])
            self.assertLess(time.monotonic() - start, 30)

    def test_watch_dir_nonfinite_refused(self):
        for bad in (NAN, INF, 0, -1, True):
            with self.assertRaises(ValueError):
                run_bounded([PY, "-c", "pass"], timeout_s=5,
                            watch_dirs=[("/tmp", bad)])


class ConfinementTests(unittest.TestCase):
    def test_disguised_manifests_refused(self):
        cases = {
            "evil.mp4": (b'<?xml version="1.0"?><!--' + b"A" * 5000
                         + b'--><MPD><BaseURL>../outside/</BaseURL></MPD>'),
            "list.mp4": b'FILE "../outside.wav" WAVE\n  TRACK 01 AUDIO\n',
            "list.cue": b'FILE "x.wav" WAVE\n  TRACK 01 AUDIO\n',
            "stream.sdp": b"v=0\n",
            "frame_%03d.png": b"\x89PNG\r\n\x1a\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in cases.items():
                path = Path(tmp) / name
                path.write_bytes(content)
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        reject_nested_manifest(path)
            ok = Path(tmp) / "clip.mp4"
            ok.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
            reject_nested_manifest(ok)  # must not raise


class FiniteBoundTests(unittest.TestCase):
    def test_constructors_refuse_nan_inf(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in (NAN, INF, 0, -5, True, "10"):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        FfmpegEngine(tmp, tmp, {}, timeout_s=bad)
                    with self.assertRaises(ValueError):
                        FfmpegEngine(tmp, tmp, {}, max_output_bytes=bad)
                    with self.assertRaises(ValueError):
                        ScenesEngine(tmp, tmp, {}, timeout_s=bad)
                    with self.assertRaises(ValueError):
                        SilencesEngine(tmp, {}, timeout_s=bad)
                    with self.assertRaises(ValueError):
                        CaptionsEngine(tmp, tmp, {}, timeout_s=bad)
                    with self.assertRaises(ValueError):
                        BlenderEngine(tmp, timeout_s=bad)
                    with self.assertRaises(ValueError):
                        BlenderEngine(tmp, max_output_bytes=bad)
                    with self.assertRaises(ValueError):
                        make_kokoro_runner(PY, timeout_s=bad)

    def test_scenes_silences_nan_duration_refused(self):
        for bad in (NAN, INF, 0, -1):
            with self.assertRaises(ScenesError):
                build_scenes([1.0], bad, 30, 0.5)
            with self.assertRaises(SilencesError):
                parse_silencedetect("silence_start: 0", bad, 0.1)
        with self.assertRaises(ScenesError):
            build_scenes([NAN], 10.0, 30, 0.5)

    def test_ffmpeg_probe_nan_duration_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "ffprobe"
            fake.write_text(
                "#!/bin/sh\n"
                "echo '{\"format\":{\"duration\":\"nan\"},\"streams\":[]}'\n")
            fake.chmod(0o755)
            engine = FfmpegEngine(tmp, tmp, {}, ffprobe_bin=str(fake))
            with self.assertRaises(FfmpegError):
                engine.probe(Path(tmp) / "x.mp4")


class BlenderPngTests(unittest.TestCase):
    def test_png_bomb_refused_without_unbounded_decompress(self):
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data)
                                  & 0xFFFFFFFF))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bomb.png"
            ihdr = struct.pack(">IIBBBBB", 100000, 100000, 8, 6, 0, 0, 0)
            idat = zlib.compress(b"\x00" * (50 * 1024**2))
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                             + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
            start = time.monotonic()
            with self.assertRaises(BlenderError):
                _png_rgba_stats(path)
            self.assertLess(time.monotonic() - start, 5)


class CaptionsVoiceBoundTests(unittest.TestCase):
    def _fake_python(self, tmp, body):
        fake = Path(tmp) / "fake_python"
        fake.write_text(f"#!{PY}\n{body}\n")
        fake.chmod(0o755)
        return str(fake)

    def test_captions_transcribe_dir_bounded_during_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "assets").mkdir(); (base / "jobs").mkdir()
            (base / "assets" / "a.wav").write_bytes(b"RIFF" + b"\x00" * 64)
            # Worker floods its job dir (sparse) then sleeps: the
            # aggregate watch must kill it, not the 20 s timeout.
            fake = self._fake_python(tmp, (
                "import sys,time\n"
                "out=sys.argv[sys.argv.index('--out-dir')+1]\n"
                "f=open(out+'/flood.bin','wb');f.truncate(300*1024**2);"
                "f.close();time.sleep(120)"))
            engine = CaptionsEngine(base / "assets", base / "jobs",
                                    {"a": "a.wav"}, python_bin=fake,
                                    timeout_s=60)
            start = time.monotonic()
            with self.assertRaises(CaptionsError):
                engine.transcribe(TranscribeJob(asset_id="a"))
            self.assertLess(time.monotonic() - start, 30)
            self.assertEqual(list((base / "jobs").iterdir()), [])

    def test_kokoro_runner_output_bounded_during_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "model").mkdir()
            fake = self._fake_python(tmp, (
                "import sys,json,time\n"
                "req=json.loads(sys.stdin.read())\n"
                "f=open(req['output_path'].replace('.wav','.tmp.wav'),'wb')\n"
                "f.truncate(600*1024**2);f.close();time.sleep(120)"))
            runner = make_kokoro_runner(fake, timeout_s=60)
            request = SimpleNamespace(
                engine=EngineKind.KOKORO, blocks=("bonjour",),
                voice_id="ff_siwis", language="fr", speed=1.0,
                model_dir=base / "model", output_path=base / "out.wav")
            start = time.monotonic()
            with self.assertRaises(VoiceError):
                runner(request)
            self.assertLess(time.monotonic() - start, 30)

    def test_voice_engine_refuses_oversized_and_overlong(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "assets").mkdir(); (base / "jobs").mkdir()
            (base / "model").mkdir()
            for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
                (base / "model" / name).write_bytes(b"x")
            job = VoiceJob(engine=EngineKind.KOKORO, text="Bonjour.",
                           language="fr", output_name="out",
                           voice_id="ff_siwis")

            def sparse_runner(request):
                with open(request.output_path, "wb") as fh:
                    fh.truncate(600 * 1024**2)
            engine = VoiceEngine(base / "assets", base / "jobs", {},
                                 model_dirs={EngineKind.KOKORO:
                                             base / "model"},
                                 runner=sparse_runner)
            with self.assertRaises(VoiceError):
                engine.run(job)
            self.assertEqual(list((base / "jobs").iterdir()), [])

            def overlong_runner(request):
                with wave.open(str(request.output_path), "wb") as wav:
                    wav.setnchannels(1); wav.setsampwidth(1)
                    wav.setframerate(8000)
                    wav.writeframes(b"\x80" * (8000 * 3601))
            engine.runner = overlong_runner
            with self.assertRaises(VoiceError):
                engine.run(job)


class ConsentBoundTests(unittest.TestCase):
    def test_oversized_consent_refused_before_parse(self):
        big = json.dumps({"schema": "yourcut.voice-consent/2",
                          "x": "A" * (200 * 1024)})
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(big)
        self.assertEqual(ctx.exception.code, "consent_malformed")
        with self.assertRaises(ConsentError):
            parse_consent({"schema": "yourcut.voice-consent/2",
                           "x": "A" * (200 * 1024)})


class MltCliBoundTests(unittest.TestCase):
    def test_oversized_timeline_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            timeline = Path(tmp) / "big.json"
            with open(timeline, "wb") as fh:
                fh.truncate(11_000_000)
            rc = mlt_main(["convert", str(timeline), "-o",
                           str(Path(tmp) / "out.mlt")])
            self.assertEqual(rc, 2)
            self.assertFalse((Path(tmp) / "out.mlt").exists())


if __name__ == "__main__":
    unittest.main()
