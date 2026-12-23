"""Sécurité analyse audio (P1 audit 2026-12-23, agent 9) : garde-fous ffmpeg.

Avant correctif, ``music_analyze`` lançait ffmpeg en
``subprocess.run(capture_output=True)`` sans refus des manifests
imbriqués, sans ``-protocol_whitelist file`` et sans lanceur borné :
un HLS/ffconcat déguisé en média dans la racine faisait ouvrir à
ffmpeg des segments ``../``, absolus ou distants (http), avec
l'environnement parent complet et une sortie non plafonnée.

Ces tests prouvent par exécution :
- manifest référençant réseau / fichier hors racine refusé AVANT tout
  spawn ffmpeg (binaire volontairement inexistant : si ffmpeg était
  lancé, le code d'erreur serait ``music_decode_failed``, pas
  ``music_manifest_refused``) ;
- ``-protocol_whitelist file`` avant ``-i`` et ``-t`` systématique
  (décodage et loudness), via un faux ffmpeg qui enregistre argv/env ;
- environnement minimal : un sentinel « secret » et ``LD_PRELOAD``
  posés dans l'env parent ne traversent pas ;
- caps stdout/stderr streamés : un faux ffmpeg qui inonde est tué
  pendant l'exécution, erreur typée, pas de bufferisation sans borne ;
- timeout dur câblé (constante patchée à 1 s, faux ffmpeg qui dort) ;
- analyse normale d'un vrai WAV toujours OK, loudness mesurée.
"""
import json
import math
import os
import stat
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from yourcut.engines.music import MusicAnalyzeError, analyze_music
from yourcut.engines.music import analyze as analyze_mod
from yourcut.engines.music.analyze import SR, _loudness

FAUX_FFMPEG = '''#!/usr/bin/env python3
import json, math, os, struct, sys, time
MODE = {mode!r}
RECORD = {record!r}
args = sys.argv[1:]
with open(RECORD, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"argv": args,
                          "env": sorted(os.environ)}}) + "\\n")
if MODE == "sleep":
    time.sleep(30)
elif MODE == "flood_stdout":
    chunk = b"\\x00" * 65536
    try:
        for _ in range(128):            # 8 Mio >> cap durée 1 s
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
    except BrokenPipeError:
        pass
elif MODE == "flood_stderr":
    chunk = "x" * 65536
    try:
        for _ in range(128):            # 8 Mio >> cap stderr 1 Mio
            sys.stderr.write(chunk)
            sys.stderr.flush()
    except BrokenPipeError:
        pass
elif any("loudnorm" in a for a in args):
    sys.stderr.write('{{"input_i": "-20.00", "input_tp": "-3.00",'
                     ' "input_lra": "5.00"}}')
else:
    pcm = b"".join(struct.pack("<f", 0.5 * math.sin(
        2 * math.pi * 440 * i / {sr})) for i in range(2 * {sr}))
    sys.stdout.buffer.write(pcm)
'''


def _faux_ffmpeg(root: Path, mode: str = "ok") -> tuple[str, Path]:
    record = root / f"record-{mode}.jsonl"
    script = root / f"faux-ffmpeg-{mode}"
    script.write_text(FAUX_FFMPEG.format(mode=mode, record=str(record),
                                         sr=SR), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return str(script), record


def _wav_reel(path: Path, seconds: float = 8.0) -> Path:
    """WAV mono 16 bits : bursts graves à 120 BPM (analyse normale)."""
    x = np.zeros(int(seconds * SR))
    t = 0.25
    while t < seconds:
        start = int(t * SR)
        burst = 0.8 * np.sin(2 * math.pi * 60 *
                             np.arange(int(0.09 * SR)) / SR)
        burst *= np.exp(-np.arange(len(burst)) / (0.03 * SR))
        x[start:start + len(burst)] += burst
        t += 0.5
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes((x * 32767).astype("<i2").tobytes())
    return path


MANIFESTS_DEGUISES = {
    # HLS déguisé en .mp4, segment distant : egress réseau.
    "track.mp4": ("#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:4.0,\n"
                  "http://127.0.0.1:9/seg.ts\n"),
    # ffconcat déguisé en .wav, référence hors racine.
    "track.wav": "ffconcat version 1.0\nfile '../outside.wav'\n",
    # DASH déguisé en .m4a, BaseURL distante.
    "track.m4a": ('<?xml version="1.0"?><MPD><BaseURL>'
                  "http://127.0.0.1:9/</BaseURL></MPD>"),
    # Cue sheet déguisée en .mp3, FILE hors racine.
    "track.mp3": 'FILE "../outside.wav" WAVE\n  TRACK 01 AUDIO\n',
    # Suffixe manifest assumé, segment local relatif.
    "playlist.m3u8": "#EXTM3U\n#EXTINF:4.0,\n../outside.ts\n",
    # Motif séquence image2 : ouvrirait les frères non enregistrés.
    "frame_%03d.wav": "pas un vrai wav",
}


class MusicAnalyzeSecuriteTests(unittest.TestCase):
    def test_manifests_refuses_avant_tout_ffmpeg(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in MANIFESTS_DEGUISES.items():
                with self.subTest(name=name):
                    cible = root / name
                    cible.write_text(content, encoding="utf-8")
                    with self.assertRaises(MusicAnalyzeError) as ctx:
                        analyze_music(
                            cible,
                            ffmpeg="/nonexistent/ffmpeg-absent-xyz")
                    # Refus avant spawn : un lancement ffmpeg aurait
                    # échoué sur le binaire absent (decode_failed).
                    self.assertEqual(ctx.exception.code,
                                     "music_manifest_refused")
                    # Aucun chemin serveur complet dans le message.
                    self.assertNotIn(str(root), ctx.exception.message)

    def test_manifest_refuse_via_mcp(self):
        from yourcut.mcp.registry_tools import (CanonicalToolError,
                                                CanonicalTools)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "track.mp4").write_text(
                MANIFESTS_DEGUISES["track.mp4"], encoding="utf-8")
            with self.assertRaises(CanonicalToolError) as ctx:
                CanonicalTools(root).call(
                    "yourcut.music_analyze", {"file": "track.mp4"})
            self.assertEqual(ctx.exception.code,
                             "music_manifest_refused")

    def test_loudness_refus_manifest_non_avale(self):
        # _loudness avale les échecs de mesure (None), pas le refus
        # de confinement.
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "track.mp4"
            cible.write_text(MANIFESTS_DEGUISES["track.mp4"],
                             encoding="utf-8")
            with self.assertRaises(MusicAnalyzeError) as ctx:
                _loudness(cible, 0.0, None, "ffmpeg")
            self.assertEqual(ctx.exception.code,
                             "music_manifest_refused")

    def test_whitelist_t_systematique_et_env_minimal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = _wav_reel(root / "music.wav")
            faux, record = _faux_ffmpeg(root)
            with mock.patch.dict(os.environ, {
                    "YOURCUT_SENTINEL_SECRET": "ne-doit-pas-traverser",
                    "LD_PRELOAD": "/tmp/nope.so"}):
                result = analyze_music(wav, ffmpeg=faux)
            self.assertEqual(result["schema"], "yourcut.music_analyze/1")
            self.assertEqual(result["loud"]["lufs"], -20.0)
            lignes = [json.loads(l) for l in
                      record.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lignes), 2)  # décodage + loudness
            for ligne in lignes:
                argv = ligne["argv"]
                i_wl = argv.index("-protocol_whitelist")
                self.assertEqual(argv[i_wl + 1], "file")
                self.assertLess(i_wl, argv.index("-i"))
                # -t systématique, borné à MAX_DURATION_S sans durée.
                i_t = argv.index("-t")
                self.assertEqual(argv[i_t + 1], "600.000")
                self.assertNotIn("YOURCUT_SENTINEL_SECRET",
                                 ligne["env"])
                self.assertNotIn("LD_PRELOAD", ligne["env"])
                self.assertIn("PATH", ligne["env"])

    def test_caps_sortie_streames(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = _wav_reel(root / "music.wav")
            for mode in ("flood_stdout", "flood_stderr"):
                with self.subTest(mode=mode):
                    faux, _record = _faux_ffmpeg(root, mode)
                    debut = time.monotonic()
                    with self.assertRaises(MusicAnalyzeError) as ctx:
                        analyze_music(wav, duration_s=1.0, ffmpeg=faux)
                    self.assertEqual(ctx.exception.code,
                                     "music_decode_failed")
                    # Tué au cap pendant l'exécution, pas après
                    # bufferisation des 8 Mio ni au timeout 120 s.
                    self.assertLess(time.monotonic() - debut, 30)

    def test_timeout_dur(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = _wav_reel(root / "music.wav")
            faux, _record = _faux_ffmpeg(root, "sleep")
            debut = time.monotonic()
            with mock.patch.object(analyze_mod, "FFMPEG_TIMEOUT_S", 1.0):
                with self.assertRaises(MusicAnalyzeError) as ctx:
                    analyze_music(wav, ffmpeg=faux)
            self.assertEqual(ctx.exception.code, "music_decode_failed")
            self.assertLess(time.monotonic() - debut, 15)

    def test_analyse_normale_wav_reel(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = _wav_reel(Path(tmp) / "music.wav")
            result = analyze_music(wav)
            self.assertEqual(result["schema"], "yourcut.music_analyze/1")
            self.assertAlmostEqual(result["bpm"], 120, delta=3)
            self.assertIsNotNone(result["loud"]["lufs"])
            json.dumps(result, allow_nan=False)
            # Segment borné : toujours OK avec start/duration.
            seg = analyze_music(wav, start_s=1.0, duration_s=4.0)
            self.assertEqual(seg["src"]["start_s"], 1.0)

    def test_symlink_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = _wav_reel(root / "music.wav")
            lien = root / "lien.wav"
            try:
                lien.symlink_to(wav)
            except OSError:
                self.skipTest("symlink indisponible")
            with self.assertRaises(MusicAnalyzeError) as ctx:
                analyze_music(lien)
            self.assertEqual(ctx.exception.code, "music_not_found")


if __name__ == "__main__":
    unittest.main()
