"""Régressions vague 8 : probe/waveform à l'import, ETA, limiter.

Branchements prouvés par le harnais vague 8 (34 promotions) :
- ``_probe_media`` mesure orientation/rotation/frames/animation ;
- ``_waveform_peaks`` génère les peaks stockés à l'import ;
- ``job_status`` expose ``eta_s`` honnête (null + basis si non
  estimable, extrapolation si progression mesurable) ;
- alias ``limiter`` -> ``maximizer`` résolu dans soundcraft_tools
  (avant : refusé ``plugin inconnu`` malgré le catalogue).
"""
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from yourcut.mcp.asset_import import _probe_media, _waveform_peaks
from yourcut.mcp.jobs import _Job
from yourcut.mcp.soundcraft_tools import (
    _require_plugin, _translate, find_binary)

FFMPEG = shutil.which("ffmpeg")


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=120)


@unittest.skipUnless(FFMPEG and shutil.which("ffprobe"), "ffmpeg absent")
class ProbeWaveformImportTest(unittest.TestCase):
    def test_probe_rotation_orientation_et_waveform(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clip = root / "clip.mp4"
            _ff("-f", "lavfi", "-i",
                "testsrc2=size=320x180:rate=10:duration=1",
                "-f", "lavfi", "-i",
                "sine=frequency=440:sample_rate=48000:duration=1",
                "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest", str(clip))
            rot = root / "rot.mp4"
            _ff("-display_rotation", "90", "-i", str(clip),
                "-c", "copy", str(rot))
            probe = _probe_media(rot)
            self.assertEqual(probe["probe_status"], "measured")
            self.assertEqual(probe["rotation_degrees"], 90)
            self.assertEqual(probe["orientation"], "portrait")
            self.assertEqual(
                (probe["display_width"], probe["display_height"]),
                (180, 320))
            self.assertTrue(probe["animated"])
            self.assertGreater(probe["frame_count"], 1)
            peaks = _waveform_peaks(clip, buckets=50)
            self.assertIsNotNone(peaks)
            self.assertEqual(len(peaks), 50)
            self.assertGreater(max(peaks), 0.01)

    def test_probe_fichier_illisible_honnete(self):
        with tempfile.TemporaryDirectory() as tmp:
            faux = Path(tmp) / "faux.mp4"
            faux.write_bytes(b"pas un media")
            probe = _probe_media(faux)
            self.assertEqual(probe["probe_status"], "unavailable")
            self.assertIsNone(_waveform_peaks(faux))


class EtaJobTest(unittest.TestCase):
    def _job(self, status, progress, started_delta_s=None):
        started = None
        if started_delta_s is not None:
            started = (datetime.now(timezone.utc)
                       - timedelta(seconds=started_delta_s)
                       ).isoformat()
        return _Job(job_id="job_x", kind="render", params={},
                    request_hash="h", status=status,
                    progress=progress, started_at=started)

    def test_eta_extrapolee_si_progression_mesurable(self):
        public = self._job("running", 0.5, 10).public()
        self.assertAlmostEqual(public["eta_s"], 10.0, delta=1.0)
        self.assertEqual(public["eta_basis"], "progression_lineaire")

    def test_eta_null_honnete_sinon(self):
        public = self._job("queued", 0.0).public()
        self.assertIsNone(public["eta_s"])
        self.assertEqual(public["eta_basis"], "en_attente")
        public = self._job("running", 0.0, 5).public()
        self.assertIsNone(public["eta_s"])
        self.assertEqual(public["eta_basis"],
                         "progression_insuffisante")
        public = self._job("succeeded", 1.0, 5).public()
        self.assertEqual(public["eta_s"], 0.0)


# Le catalogue plugins vient du moteur réel : sans soundcraft-cli,
# skip honnête (même convention que test_soundcraft_tools/midi_ops),
# jamais un faux catalogue.
@unittest.skipUnless(find_binary() is not None,
                     "soundcraft-cli absent")
class LimiterAliasTest(unittest.TestCase):
    def test_alias_resolu_catalogue_et_insert(self):
        plugin = _require_plugin("limiter", context="test",
                                 instrument=False)
        self.assertEqual(plugin["id"], "maximizer")
        command, params = _translate(
            {"kind": "insert_create", "track_id": 1, "slot": 0,
             "plugin_id": "limiter",
             "params": {"ceiling": -3.0}}, {})
        self.assertEqual(command, "mix.insert")
        self.assertEqual(params["plugin"], "maximizer")


if __name__ == "__main__":
    unittest.main()
