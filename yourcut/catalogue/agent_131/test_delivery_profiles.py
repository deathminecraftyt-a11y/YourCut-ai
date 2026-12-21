import unittest
from .delivery_profiles import (plan_dcp, plan_imf, plan_broadcast, plan_hdr,
    plan_sdr, plan_international, check_standard, check_video_levels)

P = "project_abc123"
class T(unittest.TestCase):
    def test_dcp_ok_and_blockers(self):
        p = plan_dcp(P, width=2048, height=1080, fps=24, encrypted=True)
        self.assertEqual(p.engine, "separate"); self.assertTrue(p.requires_approval)
        self.assertTrue(any("KDM" in b for b in p.blockers))
    def test_dcp_rejects(self):
        for kw in (dict(width=1920, height=1080, fps=24), dict(width=2048, height=1080, fps=23.976),
                   dict(width=2048, height=1080, fps=24, audio_sample_rate=44100)):
            with self.assertRaises(ValueError): plan_dcp(P, **kw)
        with self.assertRaises(ValueError): plan_dcp(P, width=2048, height=1080, fps=24, kdm="x")
        with self.assertRaises(ValueError): plan_dcp("/etc/passwd", width=2048, height=1080, fps=24)
    def test_imf(self):
        self.assertEqual(plan_imf(P).spec["application"], "app2e")
        with self.assertRaises(ValueError): plan_imf(P, application="app9")
        with self.assertRaises(ValueError): plan_imf(P, width=3839)
    def test_broadcast(self):
        p = plan_broadcast(P); self.assertEqual(p.spec["loudness_target"], -23.0)
        with self.assertRaises(ValueError): plan_broadcast(P, standard_id="streaming_-14")
        with self.assertRaises(ValueError): plan_broadcast(P, codec="h264")
    def test_hdr_sdr(self):
        self.assertEqual(plan_hdr(P, max_cll=1000, max_fall=400).kind, "hdr")
        with self.assertRaises(ValueError): plan_hdr(P)  # PQ sans métadonnées
        with self.assertRaises(ValueError): plan_hdr(P, transfer="hlg", bit_depth=8)
        with self.assertRaises(ValueError): plan_sdr(P, source_is_hdr=True)
        self.assertTrue(plan_sdr(P, source_is_hdr=True, tone_map=True).spec["tone_map"])
    def test_international(self):
        p = plan_international(P, versions=[
            {"locale": "fr-FR", "captions_asset_id": "asset_c1"},
            {"locale": "en", "dub_asset_id": "asset_d1", "me_stem_asset_id": "asset_m1"}])
        self.assertEqual(len(p.spec["versions"]), 2)
        with self.assertRaises(ValueError): plan_international(P, versions=[{"locale": "de", "dub_asset_id": "asset_d1"}])
        with self.assertRaises(ValueError): plan_international(P, versions=[{"locale": "de"}])
        with self.assertRaises(ValueError): plan_international(P, versions=[
            {"locale": "de", "captions_asset_id": "asset_c1"}, {"locale": "de", "captions_asset_id": "asset_c2"}])
    def test_standard(self):
        self.assertTrue(check_standard("ebu_r128", loudness=-23.2, true_peak_dbtp=-1.5)["pass"])
        self.assertFalse(check_standard("ebu_r128", loudness=-14, true_peak_dbtp=-0.5)["pass"])
        with self.assertRaises(ValueError): check_standard("ebu_r128", loudness=float("nan"), true_peak_dbtp=-1)
        with self.assertRaises(ValueError): check_standard("inconnue", loudness=-23, true_peak_dbtp=-1)
    def test_levels(self):
        self.assertTrue(check_video_levels(bit_depth=10, luma_min=64, luma_max=940)["pass"])
        self.assertFalse(check_video_levels(bit_depth=8, luma_min=0, luma_max=255)["pass"])
        self.assertFalse(check_video_levels(bit_depth=10, luma_min=64, luma_max=940, pct_above_white=2)["pass"])
        with self.assertRaises(ValueError): check_video_levels(bit_depth=9, luma_min=0, luma_max=1)

if __name__ == "__main__":
    unittest.main()
