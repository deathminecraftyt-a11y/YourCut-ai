"""Tests réels tâche 7d : fichiers générés par ffmpeg, mesures de pixels.

Aucun mock : chaque effet est appliqué à une vraie vidéo puis vérifié par
échantillonnage RGB d'une image extraite (rawvideo) et sondage ffprobe.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.tache07d_video_effects import video_effects as ve


def make_video(path, lavfi, size="160x90", rate=10, duration=1, vf=None):
    args = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
            "-i", f"{lavfi}:size={size}:rate={rate}:duration={duration}"]
    if vf:
        args += ["-vf", vf]
    subprocess.run(
        args + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True, text=True, timeout=120)


def frame_rgb(path):
    """Première image en RGB24 brut + (largeur, hauteur) sondées."""
    info = ve.probe(path)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    w, h = int(v["width"]), int(v["height"])
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=120)
    assert len(out.stdout) == w * h * 3, (len(out.stdout), w, h)
    return out.stdout, w, h


def px(buf, w, x, y):
    i = (y * w + x) * 3
    return buf[i], buf[i + 1], buf[i + 2]


class TestVideoEffects(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_215_perspective_resserre_le_haut(self):
        src = self.dir / "src.mp4"
        # Rectangle blanc sur fond noir (un aplat blanc masquerait l'effet
        # par clamp des bords du filtre perspective).
        make_video(src, "color=black",
                   vf="drawbox=x=20:y=0:w=120:h=90:color=white:t=fill")
        dst = self.dir / "persp.mp4"
        # Coins haut rentrés : le haut de l'image devient plus étroit.
        ve.perspective_correction(
            src, dst, [(0.30, 0.0), (0.70, 0.0), (0.0, 1.0), (1.0, 1.0)])
        buf, w, h = frame_rgb(dst)
        def white_run(y):
            return sum(1 for x in range(w) if px(buf, w, x, y)[0] > 200)
        top, bottom = white_run(4), white_run(h - 5)
        self.assertLess(top, bottom - 20, (top, bottom))
        with self.assertRaises(ValueError):
            ve.perspective_correction(src, self.dir / "x.mp4", [(0, 0)] * 3)
        with self.assertRaises(FileExistsError):
            ve.perspective_correction(
                src, dst, [(0, 0), (1, 0), (0, 1), (1, 1)])

    def test_221_ecran_partage_horizontal_et_grille(self):
        red, blue = self.dir / "red.mp4", self.dir / "blue.mp4"
        make_video(red, "color=red")
        make_video(blue, "color=blue")
        dst = self.dir / "split.mp4"
        ve.split_screen([red, blue], dst, cell=(80, 90))
        buf, w, h = frame_rgb(dst)
        self.assertEqual((w, h), (160, 90))
        r_left = px(buf, w, 40, 45)
        b_right = px(buf, w, 120, 45)
        self.assertGreater(r_left[0], 150)
        self.assertGreater(b_right[2], 150)
        green, yellow = self.dir / "g.mp4", self.dir / "y.mp4"
        make_video(green, "color=green")
        make_video(yellow, "color=yellow")
        grid = self.dir / "grid.mp4"
        ve.split_screen([red, blue, green, yellow], grid,
                        layout="grid", cell=(80, 44))
        buf, w, h = frame_rgb(grid)
        self.assertEqual((w, h), (160, 88))
        self.assertGreater(px(buf, w, 40, 66)[1], 100)   # vert bas-gauche
        self.assertGreater(px(buf, w, 120, 66)[0], 150)  # jaune bas-droit
        with self.assertRaises(ValueError):
            ve.split_screen([red, blue], self.dir / "z.mp4", layout="grid")

    def test_230_carre_crop_et_pad(self):
        src = self.dir / "src.mp4"
        make_video(src, "color=red")
        crop = self.dir / "crop.mp4"
        ve.square_format(src, crop, size=96, mode="crop")
        buf, w, h = frame_rgb(crop)
        self.assertEqual((w, h), (96, 96))
        self.assertGreater(px(buf, w, 48, 48)[0], 150)
        pad = self.dir / "pad.mp4"
        ve.square_format(src, pad, size=96, mode="pad")
        buf, w, h = frame_rgb(pad)
        self.assertEqual((w, h), (96, 96))
        self.assertLess(px(buf, w, 48, 4)[0], 40)      # bande noire haut
        self.assertGreater(px(buf, w, 48, 48)[0], 150)  # image au centre
        with self.assertRaises(ValueError):
            ve.square_format(src, self.dir / "z.mp4", size=95)

    def test_249_aberration_chromatique_frange(self):
        src = self.dir / "bar.mp4"
        # Barre verticale blanche centrée sur fond noir.
        make_video(src, "color=black", vf="drawbox=x=70:y=0:w=20:h=90:color=white:t=fill")
        dst = self.dir / "aber.mp4"
        ve.chromatic_aberration(src, dst, shift_px=6)
        buf, w, h = frame_rgb(dst)
        # À gauche de la barre : frange rouge (R décalé à droite de B).
        left = px(buf, w, 68, 45)
        right = px(buf, w, 92, 45)
        self.assertGreater(left[0], left[2] + 60, left)
        self.assertGreater(right[2], right[0] + 60, right)
        with self.assertRaises(ValueError):
            ve.chromatic_aberration(src, self.dir / "z.mp4", shift_px=0)

    def test_252_bloom_halo(self):
        src = self.dir / "dot.mp4"
        make_video(src, "color=0x202020", vf="drawbox=x=75:y=40:w=10:h=10:color=white:t=fill")
        before, w, h = frame_rgb(src)
        dst = self.dir / "bloom.mp4"
        ve.bloom(src, dst, strength=0.9, sigma=8)
        after, w2, h2 = frame_rgb(dst)
        self.assertEqual((w, h), (w2, h2))
        # Pixel voisin du point : nettement plus lumineux après bloom.
        self.assertGreater(px(after, w, 95, 45)[0], px(before, w, 95, 45)[0] + 25)
        with self.assertRaises(ValueError):
            ve.bloom(src, self.dir / "z.mp4", strength=2.0)

    def test_266_vhs_bruit_et_desaturation(self):
        src = self.dir / "flat.mp4"
        make_video(src, "color=0x808080")
        dst = self.dir / "vhs.mp4"
        ve.vhs(src, dst, intensity=0.8)
        buf, w, h = frame_rgb(dst)
        self.assertEqual((w, h), (160, 90))
        vals = [px(buf, w, x, 45)[0] for x in range(0, w, 4)]
        mean = sum(vals) / len(vals)
        variance = sum((v - mean) ** 2 for v in vals) / len(vals)
        self.assertGreater(variance, 30)  # bruit réel, plus un aplat
        with self.assertRaises(ValueError):
            ve.vhs(src, self.dir / "z.mp4", intensity=0)
        with self.assertRaises(FileNotFoundError):
            ve.vhs(self.dir / "absent.mp4", self.dir / "z.mp4")


if __name__ == "__main__":
    unittest.main()
