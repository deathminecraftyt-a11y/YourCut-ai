import unittest
from yourcut.catalogue.agent_098.encoding_plan import *

class T(unittest.TestCase):
    def test_cbr_vbr(self):
        self.assertEqual(validate_rate_control("cbr", bitrate_kbps=16000)["passes"], 1)
        self.assertEqual(validate_rate_control("vbr2Pass", bitrate_kbps=18000)["passes"], 2)
        with self.assertRaises(ValueError): validate_rate_control("cbr")
        with self.assertRaises(ValueError): validate_rate_control("abr", bitrate_kbps=1000)
    def test_multipass_h264_only(self):
        with self.assertRaises(ValueError):
            validate_rate_control("vbr2Pass", bitrate_kbps=18000, family="hevc")
    def test_quality_crf(self):
        self.assertEqual(validate_rate_control("crf", crf=18)["quality"], 18)
        self.assertEqual(validate_rate_control("cqp")["quality"], 23)
        with self.assertRaises(ValueError): validate_rate_control("crf", bitrate_kbps=8000)
        with self.assertRaises(ValueError): validate_rate_control("crf", crf=99)
        self.assertEqual(quality_label(0), "sans perte")
        self.assertEqual(quality_label(23), "haute")
    def test_encoder_software_first(self):
        r = resolve_encoder("hevc", {"libx265", "hevc_nvenc"})
        self.assertEqual((r["encoder"], r["hardware"]), ("libx265", False))
        r = resolve_encoder("hevc", {"libx265", "hevc_nvenc"}, preference="gpu")
        self.assertEqual((r["encoder"], r["hardware"]), ("hevc_nvenc", True))
    def test_encoder_fallback_and_closed(self):
        r = resolve_encoder("av1", {"libsvtav1"}, preference="hardware")
        self.assertEqual(r["encoder"], "libsvtav1"); self.assertTrue(r["fallback"])
        with self.assertRaises(ValueError): resolve_encoder("hevc", {"evil_encoder"})
        with self.assertRaises(ValueError): resolve_encoder("vp9", {"libvpx-vp9"})
    def test_audio(self):
        self.assertEqual(validate_audio("aac")["bitrate_kbps"], 192)
        self.assertTrue(validate_audio("pcm_s24le")["lossless"])
        with self.assertRaises(ValueError): validate_audio("pcm_s24le", bitrate_kbps=320)
        with self.assertRaises(ValueError): validate_audio("aac", bitrate_kbps=8)
        with self.assertRaises(ValueError): validate_audio("mp3")
    def test_estimate_and_tool(self):
        self.assertEqual(estimate_size_mb(60, 16000, 320), 122.4)
        with self.assertRaises(ValueError): estimate_size_mb(0, 16000)
        self.assertEqual(validate_tool_call("yourcut.render_create", "yourcut-shorts")["preset_id"], "yourcut-shorts")
        with self.assertRaises(ValueError): validate_tool_call("yourcut.render_create", "../etc")
if __name__ == "__main__": unittest.main()
