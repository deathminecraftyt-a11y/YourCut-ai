import unittest

from .color_pipeline import (
    ChannelStats, apply_gain_offset, convert_rgb, gamma_decode, gamma_encode,
    harmonise_gain_offset, named_space_matrix, pq_decode, pq_encode,
    rgb_to_xyz_matrix, srgb_decode, srgb_encode, tone_map_aces_filmic,
    tone_map_reinhard,
)


class TestColorPipeline(unittest.TestCase):
    def test_gamma_roundtrip_and_midpoint(self):
        for v in (0.0, 0.18, 0.5, 1.0, 4.0):
            self.assertAlmostEqual(gamma_decode(gamma_encode(v, 2.4), 2.4), v, places=9)
        self.assertAlmostEqual(gamma_encode(0.18, 2.2), 0.18 ** (1 / 2.2), places=12)
        with self.assertRaises(ValueError):
            gamma_encode(0.5, 0)

    def test_srgb_roundtrip(self):
        for v in (0.0, 0.001, 0.18, 1.0):
            self.assertAlmostEqual(srgb_decode(srgb_encode(v)), v, places=9)

    def test_rec709_matrix_matches_published(self):
        m = named_space_matrix("rec709")
        # ITU-R BT.709 RGB->XYZ (D65), rounded published values.
        self.assertAlmostEqual(m[0][0], 0.4124, places=3)
        self.assertAlmostEqual(m[1][1], 0.7152, places=3)
        self.assertAlmostEqual(m[2][2], 0.9505, places=3)

    def test_custom_space_white_maps_to_white(self):
        m = rgb_to_xyz_matrix(((0.70, 0.30), (0.20, 0.70), (0.15, 0.05)))
        white_xyz = tuple(sum(row) for row in m)
        self.assertAlmostEqual(white_xyz[1], 1.0, places=9)  # Y of white = 1

    def test_acescg_conversion_roundtrip(self):
        rgb = (0.2, 0.4, 0.1)
        back = convert_rgb(convert_rgb(rgb, "acescg_ap1", "rec709"), "rec709", "acescg_ap1")
        for a, b in zip(rgb, back):
            self.assertAlmostEqual(a, b, places=9)
        with self.assertRaises(ValueError):
            convert_rgb(rgb, "nope", "rec709")

    def test_tone_mapping_monotonic_bounded(self):
        xs = [0, 0.18, 1, 4, 16, 100]
        for fn in (tone_map_reinhard, tone_map_aces_filmic):
            ys = [fn(x) for x in xs]
            self.assertEqual(ys, sorted(ys))
        # ACES filmic is display-bounded; extended Reinhard reaches 1.0 at its white point.
        self.assertLessEqual(max(tone_map_aces_filmic(x) for x in xs), 1.0 + 1e-9)
        self.assertAlmostEqual(tone_map_reinhard(4.0, white=4.0), 1.0, places=9)
        self.assertAlmostEqual(tone_map_aces_filmic(0.0), 0.0)

    def test_pq_roundtrip_and_reference_white(self):
        for nits in (0.0, 100.0, 203.0, 1000.0, 10000.0):
            self.assertAlmostEqual(pq_decode(pq_encode(nits)), nits, delta=max(0.5, nits * 0.001))
        self.assertAlmostEqual(pq_encode(10000.0), 1.0, places=6)
        with self.assertRaises(ValueError):
            pq_decode(1.5)

    def test_harmonise_maps_stats_onto_reference(self):
        src = ChannelStats(mean=(0.3, 0.35, 0.4), std=(0.1, 0.1, 0.1))
        ref = ChannelStats(mean=(0.5, 0.5, 0.45), std=(0.2, 0.15, 0.1))
        gain, offset = harmonise_gain_offset(src, ref)
        mapped_mean = apply_gain_offset(src.mean, gain, offset)
        for a, b in zip(mapped_mean, ref.mean):
            self.assertAlmostEqual(a, b, places=9)
        g0, o0 = harmonise_gain_offset(src, ref, strength=0.0)
        self.assertEqual(g0, (1.0, 1.0, 1.0))
        self.assertEqual(o0, (0.0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            harmonise_gain_offset(ChannelStats((0, 0, 0), (0, 1, 1)), ref)


if __name__ == "__main__":
    unittest.main()
