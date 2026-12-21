"""Tests réels tâche 7c — fichiers WAV générés, mesures Goertzel/RMS, aucun mock."""
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from yourcut.catalogue.tache07c_audio import audio_tools as at

SR = 44100


def write_wav(path: Path, channels: list[list[float]]) -> Path:
    frames = len(channels[0])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(len(channels))
        w.setsampwidth(2)
        w.setframerate(SR)
        data = bytearray()
        for i in range(frames):
            for ch in channels:
                v = max(-1.0, min(1.0, ch[i]))
                data += struct.pack("<h", int(v * 32767))
        w.writeframes(bytes(data))
    return path


def sine(freq: float, seconds: float = 1.0, amp: float = 0.5) -> list[float]:
    return [amp * math.sin(2 * math.pi * freq * i / SR)
            for i in range(int(SR * seconds))]


def read_channels(path: Path) -> list[list[float]]:
    with wave.open(str(path), "rb") as w:
        nch, frames = w.getnchannels(), w.getnframes()
        raw = w.readframes(frames)
    vals = struct.unpack(f"<{len(raw) // 2}h", raw)
    return [[vals[i] / 32768.0 for i in range(c, len(vals), nch)]
            for c in range(nch)]


def goertzel(samples: list[float], freq: float) -> float:
    """Amplitude estimée à `freq` (sinusoïde pure -> ~ amplitude réelle)."""
    n = len(samples)
    k = 2 * math.pi * freq / SR
    coeff = 2 * math.cos(k)
    s1 = s2 = 0.0
    for x in samples:
        s0 = x + coeff * s1 - s2
        s2, s1 = s1, s0
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return 2 * math.sqrt(max(power, 0.0)) / n


def rms(samples: list[float]) -> float:
    return math.sqrt(sum(x * x for x in samples) / len(samples))


class AudioToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_489_merge_tracks(self):
        a = write_wav(self.dir / "a.wav", [sine(440)])
        b = write_wav(self.dir / "b.wav", [sine(880, seconds=0.5)])
        out = self.dir / "mix.wav"
        info = at.merge_tracks([a, b], out, gains=[1.0, 0.5])
        self.assertAlmostEqual(info["duration"], 1.0, delta=0.05)
        ch = read_channels(out)[0]
        self.assertAlmostEqual(goertzel(ch, 440), 0.5, delta=0.05)
        self.assertAlmostEqual(goertzel(ch[:SR // 2], 880), 0.25, delta=0.05)
        with self.assertRaises(ValueError):
            at.merge_tracks([a], self.dir / "x.wav")
        with self.assertRaises(FileExistsError):
            at.merge_tracks([a, b], out)

    def test_493_spectrogram(self):
        a = write_wav(self.dir / "a.wav", [sine(440)])
        out = self.dir / "spec.png"
        info = at.spectrogram(a, out, width=640, height=320)
        self.assertEqual(out.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        stream = info["streams"][0]
        self.assertEqual((stream["codec_name"], stream["width"], stream["height"]),
                         ("png", 640, 320))
        with self.assertRaises(ValueError):
            at.spectrogram(a, self.dir / "spec.jpg")

    def test_497_stereo_balance(self):
        src = write_wav(self.dir / "st.wav", [sine(440), sine(440)])
        centre = self.dir / "centre.wav"
        at.stereo_balance(src, centre, 0.0)
        left, right = read_channels(centre)
        self.assertAlmostEqual(rms(left), rms(right), delta=0.01)
        self.assertAlmostEqual(rms(left), 0.5 / math.sqrt(2), delta=0.02)
        hard_right = self.dir / "right.wav"
        at.stereo_balance(src, hard_right, 1.0)
        left, right = read_channels(hard_right)
        self.assertLess(rms(left), 0.001)
        self.assertAlmostEqual(rms(right), 0.5 / math.sqrt(2), delta=0.02)
        with self.assertRaises(ValueError):
            at.stereo_balance(src, self.dir / "bad.wav", 1.5)

    def test_513_echo(self):
        impulse = [0.0] * SR
        for i in range(200):  # bouffée courte en début de fichier
            impulse[i] = 0.8 * math.sin(2 * math.pi * 440 * i / SR)
        src = write_wav(self.dir / "imp.wav", [impulse])
        out = self.dir / "echo.wav"
        at.echo(src, out, delay_ms=250, decay=0.5)
        ch = read_channels(out)[0]
        at_delay = rms(ch[int(0.24 * SR):int(0.27 * SR)])
        before = rms(ch[int(0.10 * SR):int(0.20 * SR)])
        self.assertGreater(at_delay, 0.05)       # répétition mesurée à 250 ms
        self.assertLess(before, 0.005)           # silence avant la répétition
        with self.assertRaises(ValueError):
            at.echo(src, self.dir / "bad.wav", delay_ms=1)

    def test_525_suppress_resonances(self):
        mixed = [x + y for x, y in zip(sine(440, amp=0.4), sine(1000, amp=0.4))]
        src = write_wav(self.dir / "res.wav", [mixed])
        out = self.dir / "clean.wav"
        at.suppress_resonances(src, out, [1000.0])
        ch = read_channels(out)[0][SR // 4:]  # après transitoire du filtre
        self.assertLess(goertzel(ch, 1000), 0.04)        # résonance écrasée
        self.assertAlmostEqual(goertzel(ch, 440), 0.4, delta=0.08)
        with self.assertRaises(ValueError):
            at.suppress_resonances(src, self.dir / "bad.wav", [])

    def test_547_export_stems(self):
        voice = write_wav(self.dir / "voice.wav", [sine(440)])
        music_a = write_wav(self.dir / "m1.wav", [sine(880, amp=0.3)])
        music_b = write_wav(self.dir / "m2.wav", [sine(1320, amp=0.3)])
        out_dir = self.dir / "stems"
        results = at.export_stems(
            {"voice": [voice], "music": [music_a, music_b]}, out_dir)
        self.assertEqual(sorted(results), ["music", "voice"])
        v = read_channels(out_dir / "voice.wav")[0]
        m = read_channels(out_dir / "music.wav")[0]
        self.assertAlmostEqual(goertzel(v, 440), 0.5, delta=0.05)
        self.assertLess(goertzel(v, 880), 0.02)          # pas de fuite musique
        self.assertAlmostEqual(goertzel(m, 880), 0.3, delta=0.05)
        self.assertAlmostEqual(goertzel(m, 1320), 0.3, delta=0.05)
        self.assertLess(goertzel(m, 440), 0.02)          # pas de fuite voix
        # somme des stems = mix complet (les 3 fréquences présentes)
        total = self.dir / "total.wav"
        at.merge_tracks([out_dir / "voice.wav", out_dir / "music.wav"], total)
        t = read_channels(total)[0]
        for freq, amp in ((440, 0.5), (880, 0.3), (1320, 0.3)):
            self.assertAlmostEqual(goertzel(t, freq), amp, delta=0.06)
        with self.assertRaises(ValueError):              # nom avec chemin refusé
            at.export_stems({"../evil": [voice]}, self.dir / "s2")
        with self.assertRaises(FileExistsError):         # aucun écrasement
            at.export_stems({"voice": [voice]}, out_dir)


if __name__ == "__main__":
    unittest.main()
