import unittest
from .broadcast import *

class T(unittest.TestCase):
 def test_routes_blocked_without_hardware(self):
  for kind in ("reference_monitor","sdi","hdmi"):
   r=output_route_plan(kind); self.assertFalse(r["ready"]); self.assertTrue(r["missing"])
  self.assertTrue(output_route_plan("sdi",device_present=True,driver_ok=True,clean_feed=True)["ready"])
  self.assertFalse(output_route_plan("reference_monitor",device_present=True,clean_feed=True)["ready"])  # non calibré
  with self.assertRaises(ValueError): output_route_plan("usb")
 def test_monitoring_lut_display_only(self):
  p=monitoring_lut_plan("lut-1"); self.assertEqual(p["scope"],"display_only"); self.assertFalse(p["bake_into_export"])
  self.assertFalse(monitoring_lut_plan("lut-1",bypass=True)["enabled"])
  with self.assertRaises(ValueError): monitoring_lut_plan("lut-1",bake_into_export=True)
 def test_hdr10(self):
  fixed=hdr10_metadata(); self.assertFalse(fixed["measured"]); self.assertEqual(len(fixed["warnings"]),2)
  m=hdr10_metadata(max_cll=1200,max_fall=400); self.assertTrue(m["measured"])
  with self.assertRaises(ValueError): hdr10_metadata(max_cll=100,max_fall=200)
  with self.assertRaises(ValueError): hdr10_metadata(max_cll=70000)
 def test_dolby_gate(self):
  self.assertTrue(dolby_vision_gate(profile=8)["allowed"])
  self.assertFalse(dolby_vision_gate(profile=5)["allowed"])
  self.assertFalse(dolby_vision_gate(profile=8,mode="encode")["allowed"])
  self.assertTrue(dolby_vision_gate(profile=8,mode="encode",licensed=True)["allowed"])
 def test_captions(self):
  self.assertEqual(broadcast_caption_plan("mcc",language="pt-BR")["standard"],"CEA-708")
  self.assertTrue(broadcast_caption_plan("stl")["broadcast"])
  self.assertFalse(broadcast_caption_plan("srt")["broadcast"])
  with self.assertRaises(ValueError): broadcast_caption_plan("scc",language="français")
 def test_intl_audio(self):
  ok=intl_audio_manifest([{"role":"full_mix","language":"fr","channels":2},
                          {"role":"m_and_e","language":"und","channels":2},
                          {"role":"dub","language":"en","channels":2}])
  self.assertTrue(ok["ok"]); self.assertEqual(ok["languages"],["en","fr","und"])
  bad=intl_audio_manifest([{"role":"dub","language":"en","channels":3,"sample_rate":44100}])
  self.assertFalse(bad["ok"]); self.assertIn("m_and_e_requis_pour_doublage",bad["issues"])
 def test_versions(self):
  v=version_variant_plan(100,[{"start_s":10,"end_s":12.5,"reason":"violence"},
                              {"start_s":50,"end_s":51,"reason":"langage"}])
  self.assertEqual((v["removed_s"],v["duration_s"]),(3.5,96.5)); self.assertTrue(v["original_preserved"])
  self.assertEqual(version_variant_plan(100,[],variant="uncensored")["duration_s"],100)
  with self.assertRaises(ValueError): version_variant_plan(100,[{"start_s":9,"end_s":101,"reason":"x"}])
  with self.assertRaises(ValueError): version_variant_plan(100,[{"start_s":1,"end_s":2}])
if __name__=="__main__": unittest.main()
