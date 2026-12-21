"""Real-output dialogue restoration measured on synthetic dirty dialogue.

Synthetic signal (FFmpeg lavfi, no fixture files), 6 s mono:
  voice: 1000 Hz tone present only 2-4 s
  hum:   50 Hz + 150 Hz continuous
  noise: white noise continuous
  clicks: 0.9-amplitude impulses every 0.5 s
Cleanup is measured in the noise-only window (0.5-1.5 s: RMS, hum-band
RMS, click peak) and preservation in the voice window (2.5-3.5 s).
A second run with the leveler on a quiet-voice variant checks the
measured static leveler lifts voice toward target while preserving
SNR (noise rises by the same static gain, no extra pumping).
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.ffmpeg import (DialogueJob, DialogueParams,
                                    DialogueRestorer, FfmpegEngine)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _generate(root: Path, name: str, voice_volume: float):
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
         "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=6",
         "-f", "lavfi", "-i", "sine=frequency=50:sample_rate=48000:duration=6",
         "-f", "lavfi", "-i", "sine=frequency=150:sample_rate=48000:duration=6",
         "-f", "lavfi",
         "-i", "anoisesrc=color=white:sample_rate=48000:duration=6"
               ":amplitude=0.05:seed=42",
         "-f", "lavfi",
         "-i", r"aevalsrc=exprs='if(eq(mod(n\,24000)\,12000)\,0.9\,0)'"
               ":sample_rate=48000:duration=6",
         "-filter_complex",
         f"[0:a]volume='if(between(t,2,4),{voice_volume},0)':eval=frame[v];"
         "[1:a]volume=0.8[h1];[2:a]volume=0.4[h2];"
         "[v][h1][h2][3:a][4:a]amix=inputs=5:normalize=0[m]",
         "-map", "[m]", "-c:a", "pcm_s16le", str(root / name)],
        check=True, capture_output=True)


class DialogueValidationTests(unittest.TestCase):
    def test_params_out_of_range_refused(self):
        for kwargs in ({"hum_hz": 55}, {"hum_hz": True},
                       {"hum_harmonics": 0}, {"hum_harmonics": 9},
                       {"highpass_hz": 5}, {"noise_reduction_db": 99},
                       {"noise_floor_db": 0}, {"ceiling": 2},
                       {"declick": "yes"}, {"leveler_max_gain": 0.5}):
            with self.assertRaises(ValueError):
                DialogueParams(**kwargs)

    def test_traversal_ids_and_bad_windows_refused(self):
        with self.assertRaises(ValueError):
            DialogueJob("../voice", "out")
        with self.assertRaises(ValueError):
            DialogueJob("voice1", "a/b")
        with self.assertRaises(ValueError):
            DialogueJob("voice1", "out", noise_window=(-1, 1))
        with self.assertRaises(ValueError):
            DialogueJob("voice1", "out", voice_window=(0, 0))

    def test_filter_chain_built_from_typed_params_only(self):
        chain = DialogueRestorer(None)._filter_chain(DialogueParams())
        for stage in ("highpass=f=70", "bandreject=f=50", "bandreject=f=150",
                      "bandreject=f=250", "adeclick", "afftdn=nr=18",
                      "alimiter=limit=0.89"):
            self.assertIn(stage, chain)
        self.assertNotIn("dynaudnorm", chain)  # no gain riding (pumping)
        bare = DialogueRestorer(None)._filter_chain(
            DialogueParams(hum_hz=0, declick=False, noise_reduction_db=0))
        self.assertNotIn("bandreject", bare)
        self.assertNotIn("adeclick", bare)
        self.assertNotIn("afftdn", bare)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RealDialogueTests(unittest.TestCase):
    def test_restoration_measured_on_real_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _generate(root, "dirty.wav", voice_volume=1.6)
            engine = FfmpegEngine(root, root / "jobs", {"voice1": "dirty.wav"})
            result = DialogueRestorer(engine).run(
                DialogueJob("voice1", "clean",
                            noise_window=(0.5, 1.0), voice_window=(2.5, 1.0)))
            print(
                f"\n[real] {result.duration_ms} ms, {result.size_bytes} o, "
                f"{result.probe.duration_s:.2f}s {result.probe.audio_codec}\n"
                f"  LUFS {result.input_lufs} -> {result.output_lufs}; "
                f"peak {result.output_peak_db} dB\n"
                f"  noise RMS {result.noise_rms_db:.2f} -> "
                f"{result.cleaned_noise_rms_db:.2f} dB "
                f"(reduction {result.noise_reduction_db:.2f} dB)\n"
                f"  hum band {result.hum_band_rms_db:.2f} -> "
                f"{result.cleaned_hum_band_rms_db:.2f} dB "
                f"(reduction {result.hum_reduction_db:.2f} dB)\n"
                f"  click peak {result.noise_peak_db:.2f} -> "
                f"{result.cleaned_noise_peak_db:.2f} dB "
                f"(reduction {result.click_peak_reduction_db:.2f} dB)\n"
                f"  voice RMS {result.voice_rms_db:.2f} -> "
                f"{result.cleaned_voice_rms_db:.2f} dB "
                f"(change {result.voice_change_db:.2f} dB); "
                f"warnings={result.warnings}")

            self.assertTrue(Path(result.output_path).is_file())
            self.assertEqual(
                [p.name for p in Path(result.output_path).parent.iterdir()],
                ["clean.wav"])
            self.assertGreater(result.probe.duration_s, 5.5)
            # Cleanup strong in the noise window...
            self.assertGreaterEqual(result.noise_reduction_db, 5.0)
            self.assertGreaterEqual(result.hum_reduction_db, 20.0)
            self.assertGreaterEqual(result.click_peak_reduction_db, 10.0)
            # ...while the voice itself is preserved.
            self.assertLessEqual(abs(result.voice_change_db), 2.0)
            self.assertLessEqual(result.output_peak_db, -0.5)
            self.assertEqual(result.warnings, [])

    def test_leveler_lifts_quiet_voice_preserving_snr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _generate(root, "quiet.wav", voice_volume=0.25)
            engine = FfmpegEngine(root, root / "jobs", {"voice1": "quiet.wav"})
            plain = DialogueRestorer(engine).run(
                DialogueJob("voice1", "plain",
                            noise_window=(0.5, 1.0), voice_window=(2.5, 1.0)))
            leveled = DialogueRestorer(engine).run(
                DialogueJob("voice1", "leveled",
                            params=DialogueParams(leveler=True),
                            noise_window=(0.5, 1.0), voice_window=(2.5, 1.0)))
            print(
                f"\n[real] leveler: voice RMS plain "
                f"{plain.cleaned_voice_rms_db:.2f} -> leveled "
                f"{leveled.cleaned_voice_rms_db:.2f} dB; noise RMS plain "
                f"{plain.cleaned_noise_rms_db:.2f} -> leveled "
                f"{leveled.cleaned_noise_rms_db:.2f} dB")
            voice_lift = (leveled.cleaned_voice_rms_db
                          - plain.cleaned_voice_rms_db)
            noise_lift = (leveled.cleaned_noise_rms_db
                          - plain.cleaned_noise_rms_db)
            self.assertGreaterEqual(voice_lift, 6.0)
            self.assertGreater(leveled.leveler_gain_db, 0.0)
            # Separate renders: afftdn noise tracking varies ~1 dB.
            self.assertAlmostEqual(voice_lift, leveled.leveler_gain_db,
                                   delta=2.0)
            # Static gain: noise rises by the same amount, SNR preserved,
            # no dynaudnorm-style pumping of the pauses.
            self.assertLessEqual(noise_lift, voice_lift + 1.0)


if __name__ == "__main__":
    unittest.main()
