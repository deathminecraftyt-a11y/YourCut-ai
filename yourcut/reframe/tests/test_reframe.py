"""Tests reframe 16:9 -> 9:16 : rendus FFmpeg réels, pixels mesurés.

Le provider IA de test est un **double déterministe** (bandes magenta) :
il prouve la plomberie (canvas/masque/composite/encodage) et le rapport
doit dire ``ai_rendered=False``. Aucun test ne prétend prouver un modèle.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.reframe import (MIGAN_MODEL, MiganOnnxProvider,
                             OutpaintUnavailable, extract_frame,
                             fetch_migan_model, make_outpaint_canvas,
                             outpaint_status, plan_reframe,
                             preview_outpaint_frame, probe_media,
                             reframe_video)

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

TARGET = (360, 640)          # 9:16 réduit pour la vitesse des tests


def _gradient_energy(img, box):
    """Énergie moyenne des gradients horizontaux dans ``box`` (netteté)."""
    crop = img.crop(box).convert("L")
    px = crop.load()
    total, n = 0, 0
    for y in range(0, crop.height, 3):
        for x in range(1, crop.width, 3):
            total += abs(px[x, y] - px[x - 1, y])
            n += 1
    return total / max(n, 1)


class MagentaDouble:
    """Double de test, explicitement pas une IA."""
    is_ai_model = False
    name = "double-de-test-magenta"

    def outpaint(self, init_png, mask_png, out_png, prompt, seed):
        img = Image.open(init_png).convert("RGB")
        mask = Image.open(mask_png).convert("L")
        magenta = Image.new("RGB", img.size, (255, 0, 255))
        img.paste(magenta, mask=mask)
        img.save(out_png)


class TestPlan(unittest.TestCase):
    def test_geometrie_1080x1920(self):
        plan = plan_reframe(1920, 1080)
        self.assertEqual((plan.target_w, plan.target_h), (1080, 1920))
        self.assertEqual((plan.fg_w, plan.fg_h), (1080, 608))
        self.assertEqual((plan.fg_x, plan.fg_y), (0, 656))
        self.assertEqual(plan.band_h, 656)
        self.assertTrue(plan.source_is_16_9)

    def test_refus(self):
        for kwargs in ({"mode": "miroir"}, {"bg_style": "degrade"},
                       {"target": (1080, 1080)},
                       {"target": (1081, 1920)}, {"blur_sigma": 0},
                       {"blur_sigma": float("nan")}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                plan_reframe(1920, 1080, **kwargs)
        with self.assertRaises(ValueError):
            plan_reframe(0, 1080)


@unittest.skipUnless(HAS_FFMPEG and HAS_PIL, "ffmpeg/Pillow requis")
class TestRendu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="yourcut-reframe-test-")
        cls.src = Path(cls.tmp.name) / "source-16x9.mp4"
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
             "-f", "lavfi", "-i",
             "testsrc2=size=640x360:rate=10:duration=1",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=1",
             "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt",
             "yuv420p", "-c:a", "aac", "-shortest", str(cls.src)],
            check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def out(self, name):
        return Path(self.tmp.name) / name

    def test_fond_flou_pixels(self):
        dst, sheet = self.out("flou.mp4"), self.out("apercu-flou.png")
        report = reframe_video(self.src, dst, target=TARGET,
                               preview_path=sheet, preview_at_s=0.5)
        self.assertFalse(report["ai_rendered"])
        probe = report["output_probe"]
        self.assertEqual((probe["width"], probe["height"]), TARGET)
        self.assertTrue(probe["has_audio"])
        self.assertAlmostEqual(probe["duration_s"], 1.0, delta=0.2)
        self.assertTrue(sheet.is_file() and sheet.stat().st_size > 5000)
        plan = plan_reframe(640, 360, TARGET)
        frame = Image.open(extract_frame(dst, 0.5,
                                         self.out("frame-flou.png")))
        self.assertEqual(frame.size, TARGET)
        # Pas de barre noire : la bande haute porte les couleurs de la source.
        top = frame.crop((0, 0, TARGET[0], plan.band_h - 8)).convert("L")
        mean_top = sum(top.getdata()) / (top.width * top.height)
        self.assertGreater(mean_top, 25)
        # Fond réellement flouté : bien moins net que l'avant-plan.
        bg_energy = _gradient_energy(frame, (0, 0, TARGET[0],
                                             plan.band_h - 8))
        fg_energy = _gradient_energy(
            frame, (0, plan.fg_y + 8, TARGET[0],
                    plan.fg_y + plan.fg_h - 8))
        self.assertLess(bg_energy, fg_energy * 0.5,
                        f"bg={bg_energy:.2f} fg={fg_energy:.2f}")
        # Avant-plan = source entière : centre proche de la source à 0,5 s.
        src_frame = Image.open(extract_frame(self.src, 0.5,
                                             self.out("frame-src.png")))
        src_center = src_frame.crop((220, 130, 420, 230)).resize((90, 50))
        out_center = frame.crop(
            (135, plan.fg_y + plan.fg_h // 2 - 25,
             225, plan.fg_y + plan.fg_h // 2 + 25))
        diffs = [abs(a - b) for pa, pb in zip(src_center.getdata(),
                                              out_center.getdata())
                 for a, b in zip(pa, pb)]
        self.assertLess(sum(diffs) / len(diffs), 25)

    def test_ia_sans_modele_refus_sans_fichier(self):
        dst = self.out("ia-absente.mp4")
        status = outpaint_status("/nonexistent/modele-yourcut")
        self.assertFalse(status["available"])
        self.assertTrue(status["reasons"])
        with self.assertRaises(OutpaintUnavailable):
            reframe_video(self.src, dst, mode="ai_outpaint", target=TARGET,
                          model_path="/nonexistent/modele-yourcut")
        self.assertFalse(dst.exists(), "aucun faux rendu IA ne doit exister")
        sheet = self.out("apercu-ia-absente.png")
        report = preview_outpaint_frame(
            self.src, sheet, model_path="/nonexistent/modele-yourcut",
            target=TARGET)
        self.assertFalse(report["ai_rendered"])
        self.assertFalse(report["preview"]["after_rendered"])
        self.assertTrue(sheet.is_file() and sheet.stat().st_size > 5000)

    def test_canvas_masque(self):
        plan = plan_reframe(640, 360, TARGET, mode="ai_outpaint")
        frame = extract_frame(self.src, 0.5, self.out("frame-canvas.png"))
        init, mask = make_outpaint_canvas(frame, plan,
                                          self.out("init.png"),
                                          self.out("mask.png"))
        with Image.open(init) as im:
            self.assertEqual(im.size, TARGET)
        m = Image.open(mask).convert("L")
        self.assertEqual(m.size, TARGET)
        self.assertGreater(m.getpixel((TARGET[0] // 2, 4)), 240)   # à générer
        self.assertLess(m.getpixel((TARGET[0] // 2, TARGET[1] // 2)), 15)

    def test_plomberie_provider_double_pas_une_ia(self):
        dst = self.out("provider-double.mp4")
        report = reframe_video(self.src, dst, mode="ai_outpaint",
                               target=TARGET, provider=MagentaDouble())
        self.assertEqual(report["provider"], "double-de-test-magenta")
        self.assertFalse(report["ai_rendered"],
                         "un double de test ne doit jamais passer pour IA")
        self.assertGreater(report["ai_frames"], 5)
        probe = probe_media(dst)
        self.assertEqual((probe["width"], probe["height"]), TARGET)
        self.assertTrue(probe["has_audio"])
        frame = Image.open(extract_frame(dst, 0.5,
                                         self.out("frame-double.png")))
        r, g, b = frame.getpixel((TARGET[0] // 2, 6))
        self.assertGreater(r, 180)
        self.assertLess(g, 90)
        self.assertGreater(b, 180)
        # Aperçu une frame via le même double : étiqueté non-IA aussi.
        sheet = self.out("apercu-double.png")
        prev = preview_outpaint_frame(self.src, sheet,
                                      provider=MagentaDouble(),
                                      target=TARGET)
        self.assertTrue(prev["preview"]["after_rendered"])
        self.assertFalse(prev["ai_rendered"])

    def test_plafond_frames_ia(self):
        with self.assertRaises(ValueError):
            reframe_video(self.src, self.out("trop-long.mp4"),
                          mode="ai_outpaint", target=TARGET,
                          provider=MagentaDouble(), max_ai_frames=3)
        self.assertFalse(self.out("trop-long.mp4").exists())

    def test_fond_miroir_et_cover(self):
        for style in ("mirror", "cover"):
            dst = self.out(f"flou-{style}.mp4")
            report = reframe_video(self.src, dst, target=TARGET,
                                   bg_style=style)
            self.assertEqual(report["plan"]["bg_style"], style)
            probe = report["output_probe"]
            self.assertEqual((probe["width"], probe["height"]), TARGET)
            frame = Image.open(extract_frame(
                dst, 0.5, self.out(f"frame-{style}.png")))
            plan = plan_reframe(640, 360, TARGET, bg_style=style)
            top = frame.crop((0, 0, TARGET[0],
                              plan.band_h - 8)).convert("L")
            self.assertGreater(sum(top.getdata()) / (top.width
                                                     * top.height), 25)
            bg = _gradient_energy(frame, (0, 0, TARGET[0],
                                          plan.band_h - 8))
            fg = _gradient_energy(frame, (0, plan.fg_y + 8, TARGET[0],
                                          plan.fg_y + plan.fg_h - 8))
            self.assertLess(bg, fg * 0.5, f"{style} bg={bg:.2f} fg={fg:.2f}")

    def test_migan_statut_et_fetch_sans_reseau(self):
        # Modèle absent : kind inconnu, raisons explicites, provider refuse.
        status = outpaint_status("/nonexistent/migan_pipeline_v2.onnx")
        self.assertFalse(status["available"])
        self.assertEqual(status["recommended_model"]["sha256"],
                         MIGAN_MODEL["sha256"])
        with self.assertRaises(OutpaintUnavailable):
            MiganOnnxProvider("/nonexistent/migan_pipeline_v2.onnx")
        # Faux .onnx (mauvaise taille) : détecté MI-GAN mais refusé.
        fake = self.out("faux.onnx")
        fake.write_bytes(b"pas un modele")
        status = outpaint_status(str(fake))
        self.assertEqual(status["kind"], "migan_onnx")
        self.assertFalse(status["available"])
        self.assertTrue(any("taille" in r for r in status["reasons"]))
        # Fetch sur fichier existant non conforme : refuse AVANT réseau.
        with self.assertRaises(FileExistsError):
            fetch_migan_model(fake)

    def test_ecrasement_refuse(self):
        dst = self.out("deja-la.mp4")
        reframe_video(self.src, dst, target=TARGET)
        with self.assertRaises(FileExistsError):
            reframe_video(self.src, dst, target=TARGET)
        with self.assertRaises(ValueError):
            reframe_video(self.src, self.src, target=TARGET, overwrite=True)


if __name__ == "__main__":
    unittest.main()
