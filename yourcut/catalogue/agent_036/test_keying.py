"""Tests unittest du keying agent 036 (fonctionnalités 311-316)."""
import unittest

from .keying import (
    BLUE_SCREEN,
    GREEN_SCREEN,
    ChromaKeyParams,
    LumaKeyParams,
    apply_alpha,
    blue_screen_alpha,
    chroma_key_alpha,
    composite_over,
    despill_pixel,
    green_screen_alpha,
    luma_key_alpha,
    luminance,
    remove_color,
)

# 3 pixels : vert pur, rouge (sujet), vert proche du fond
PIXELS = bytes([0, 255, 0, 200, 30, 30, 10, 240, 20])


class TestChromaKey(unittest.TestCase):
    def test_green_screen_removes_green_keeps_subject(self):
        alpha = green_screen_alpha(PIXELS)
        self.assertEqual(alpha[0], 0)      # fond vert pur -> transparent
        self.assertEqual(alpha[1], 255)    # sujet rouge -> opaque
        self.assertEqual(alpha[2], 0)      # vert proche -> transparent

    def test_blue_screen_preset(self):
        pixels = bytes([0, 0, 255, 240, 200, 180])
        alpha = blue_screen_alpha(pixels)
        self.assertEqual(alpha, bytes([0, 255]))

    def test_blend_gives_partial_alpha_at_edge(self):
        # pixel à distance intermédiaire de la couleur clé
        pixels = bytes([0, 160, 0])
        alpha = chroma_key_alpha(pixels, ChromaKeyParams(GREEN_SCREEN, 0.1, 0.3))
        self.assertTrue(0 < alpha[0] < 255)

    def test_hard_edge_without_blend(self):
        alpha = chroma_key_alpha(PIXELS, ChromaKeyParams(GREEN_SCREEN, 0.25, 0.0))
        self.assertEqual(set(alpha) <= {0, 255}, True)

    def test_invalid_params_rejected(self):
        with self.assertRaises(ValueError):
            ChromaKeyParams((0, 300, 0))
        with self.assertRaises(ValueError):
            ChromaKeyParams(GREEN_SCREEN, similarity=1.5)
        with self.assertRaises(ValueError):
            chroma_key_alpha(b"\x00\x01", ChromaKeyParams())


class TestLumaKey(unittest.TestCase):
    def test_dark_transparent_bright_opaque(self):
        pixels = bytes([0, 0, 0, 255, 255, 255])
        alpha = luma_key_alpha(pixels, LumaKeyParams(threshold=0.5, softness=0.0))
        self.assertEqual(alpha, bytes([0, 255]))

    def test_invert(self):
        pixels = bytes([0, 0, 0, 255, 255, 255])
        alpha = luma_key_alpha(pixels, LumaKeyParams(0.5, 0.0, invert=True))
        self.assertEqual(alpha, bytes([255, 0]))

    def test_softness_partial(self):
        pixels = bytes([128, 128, 128])
        alpha = luma_key_alpha(pixels, LumaKeyParams(threshold=0.6, softness=0.3))
        self.assertTrue(0 < alpha[0] < 255)

    def test_luminance_bounds(self):
        self.assertAlmostEqual(luminance(0, 0, 0), 0.0)
        self.assertAlmostEqual(luminance(255, 255, 255), 1.0)


class TestRemoveColorAndComposite(unittest.TestCase):
    def test_remove_color_makes_transparent_rgba(self):
        rgba = remove_color(PIXELS, GREEN_SCREEN)
        self.assertEqual(len(rgba), 12)
        self.assertEqual(rgba[3], 0)     # vert supprimé
        self.assertEqual(rgba[7], 255)   # sujet conservé

    def test_despill_reduces_green_halo(self):
        r, g, b = despill_pixel((100, 220, 90), GREEN_SCREEN, 1.0)
        self.assertEqual(g, 100)  # ramené au max des autres canaux
        self.assertEqual((r, b), (100, 90))

    def test_despill_noop_without_halo(self):
        self.assertEqual(despill_pixel((200, 30, 30), GREEN_SCREEN, 1.0), (200, 30, 30))

    def test_composite_over_background(self):
        fg = bytes([255, 0, 0, 255, 0, 0, 0, 0])   # rouge opaque, transparent
        bg = bytes([0, 0, 255, 0, 0, 255])           # fond bleu
        self.assertEqual(composite_over(fg, bg), bytes([255, 0, 0, 0, 0, 255]))

    def test_composite_half_alpha(self):
        fg = bytes([255, 255, 255, 128])
        bg = bytes([0, 0, 0])
        self.assertEqual(composite_over(fg, bg), bytes([128, 128, 128]))

    def test_apply_alpha_and_size_checks(self):
        rgba = apply_alpha(PIXELS, bytes([0, 255, 128]))
        self.assertEqual(rgba[3::4], bytes([0, 255, 128]))
        with self.assertRaises(ValueError):
            apply_alpha(PIXELS, bytes([0]))
        with self.assertRaises(ValueError):
            composite_over(bytes([0, 0, 0, 0]), bytes([0, 0]))

    def test_blue_constant(self):
        self.assertEqual(BLUE_SCREEN, (0, 0, 255))


if __name__ == "__main__":
    unittest.main(verbosity=2)
