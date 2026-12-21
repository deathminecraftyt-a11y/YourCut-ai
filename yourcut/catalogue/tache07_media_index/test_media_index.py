"""Preuves tâche 7 sur fichiers réels générés par ffmpeg (pas de mocks)."""
import os
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.catalogue.tache07_media_index.media_index import (
    MediaIndex, dominant_color, execute_temp_cleanup, jpeg_exif_orientation,
    plan_temp_cleanup, probe_orientation)

FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def make_video(path, color, size="160x90", rotate=None):
    cmd = ["ffmpeg", "-v", "quiet", "-y", "-f", "lavfi",
           "-i", f"color=c={color}:s={size}:d=0.2:r=5",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    if rotate:  # display matrix réelle (le tag rotate est ignoré par ffmpeg 9)
        tmp = str(path) + ".rot.mp4"
        subprocess.run(["ffmpeg", "-v", "quiet", "-y",
                        "-display_rotation:v", str(rotate), "-i", str(path),
                        "-c", "copy", tmp], check=True, capture_output=True)
        Path(tmp).replace(path)


@unittest.skipUnless(FFMPEG, "ffmpeg/ffprobe requis")
class TestMediaIndexReel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="yc-t07-"))
        cls.rouge = cls.dir / "Plan Rouge été.mp4"
        cls.bleu = cls.dir / "plan bleu.mp4"
        cls.tourne = cls.dir / "vertical tourne.mp4"
        make_video(cls.rouge, "red")
        make_video(cls.bleu, "blue")
        make_video(cls.tourne, "green", rotate=90)
        cls.index = MediaIndex()
        cls.e_rouge = cls.index.add_file(cls.rouge)
        cls.e_bleu = cls.index.add_file(cls.bleu)
        cls.e_tourne = cls.index.add_file(cls.tourne)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_84_orientation_rotation_reelle(self):
        probe = probe_orientation(self.tourne)
        self.assertEqual(probe["rotation"] % 180, 90)
        self.assertEqual(probe["orientation"], "portrait")
        self.assertEqual(self.e_rouge.orientation, "paysage")

    def test_87_recherche_nom_accent_insensible(self):
        hits = self.index.search_by_name("ete rouge")
        self.assertEqual([h.asset_id for h in hits], [self.e_rouge.asset_id])
        self.assertEqual(len(self.index.search_by_name("plan")), 2)

    def test_91_couleur_dominante_reelle(self):
        r, g, b = dominant_color(self.rouge)
        self.assertGreater(r, 150)
        self.assertLess(b, 90)
        hits = self.index.search_by_dominant_color((255, 0, 0), tolerance=80)
        self.assertIn(self.e_rouge.asset_id, [h.asset_id for h in hits])
        self.assertNotIn(self.e_bleu.asset_id, [h.asset_id for h in hits])

    def test_89_90_date_et_resolution(self):
        now = time.time()
        self.assertEqual(len(self.index.search_by_date(now - 3600, now + 60)), 3)
        self.assertEqual(len(self.index.search_by_resolution(100, 50)), 2)  # tourné = 90x160

    def test_111_usage_utilises_inutilises(self):
        report = self.index.usage_report([self.e_rouge.asset_id])
        self.assertEqual(report["used"], [self.e_rouge.asset_id])
        self.assertEqual(len(report["unused"]), 2)
        self.assertGreater(report["unused_bytes"], 0)

    def test_persistance_index(self):
        path = self.dir / "index.json"
        self.index.save(path)
        loaded = MediaIndex.load(path)
        self.assertEqual(set(loaded.entries), set(self.index.entries))
        self.assertEqual(loaded.entries[self.e_rouge.asset_id].display_name,
                         "Plan Rouge été.mp4")

    def test_112_nettoyage_temp_securise(self):
        cache = self.dir / "cache"
        cache.mkdir(exist_ok=True)
        old_tmp = cache / "rendu.tmp"
        recent_tmp = cache / "recent.tmp"
        keep = cache / "important.mp4"
        for p in (old_tmp, recent_tmp, keep):
            p.write_bytes(b"x" * 10)
        old = time.time() - 30 * 86400
        os.utime(old_tmp, (old, old))
        os.utime(keep, (old, old))
        plan = plan_temp_cleanup(cache, older_than_days=7)
        self.assertEqual([Path(i["path"]).name for i in plan], ["rendu.tmp"])
        # tentative d'évasion hors racine refusée
        plan.append({"path": str(keep), "size_bytes": 10})
        result = execute_temp_cleanup(cache, plan)
        self.assertFalse(old_tmp.exists())
        self.assertTrue(recent_tmp.exists())
        self.assertTrue(keep.exists())
        self.assertEqual(len(result["removed"]), 1)
        self.assertEqual(len(result["refused"]), 1)


class TestExif(unittest.TestCase):
    def test_orientation_exif_jpeg(self):
        # JPEG minimal avec APP1 EXIF orientation=6 (rotation 90)
        tiff = b"II*\x00\x08\x00\x00\x00" + struct.pack("<H", 1) + \
            struct.pack("<HHI", 0x0112, 3, 1) + struct.pack("<HH", 6, 0) + \
            struct.pack("<I", 0)
        app1 = b"Exif\x00\x00" + tiff
        jpeg = b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xd9"
        self.assertEqual(jpeg_exif_orientation(jpeg), 6)
        self.assertIsNone(jpeg_exif_orientation(b"pas un jpeg"))


if __name__ == "__main__":
    unittest.main()
