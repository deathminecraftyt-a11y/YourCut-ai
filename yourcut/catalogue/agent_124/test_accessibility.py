import unittest
from .accessibility import *
class T(unittest.TestCase):
 def test_contrast(self):
  self.assertEqual(contrast_ratio("#000000","#ffffff"),21.0)
  self.assertTrue(check_contrast("#0f172a","#e8effc")["ok"])
  self.assertFalse(check_contrast("#93b4ec","#e8effc",high=True)["ok"])
  with self.assertRaises(ValueError): contrast_ratio("red","#fff")
 def test_text_motion_touch(self):
  self.assertEqual(text_scale(3)["font_px"],32); self.assertTrue(text_scale(3)["clamped"])
  self.assertTrue(resolve_motion(True)["reduced"]); self.assertFalse(resolve_motion(True,"full")["reduced"])
  self.assertTrue(touch_target(48,48)["ok"]); self.assertEqual(touch_target(32,48)["deficit_px"],16)
 def test_controls_captions_platform(self):
  self.assertTrue(audit_controls([{"id":"play","label":"Lire","interactive":True,"focusable":True,"width_px":48,"height_px":48}])["ok"])
  bad=audit_controls([{"id":"x","interactive":True,"focusable":False,"width_px":20,"height_px":20}])
  self.assertEqual(len(bad["issues"]),3)
  self.assertTrue(caption_accessibility([{"start_s":0,"end_s":2,"text":"Bonjour"}])["ok"])
  self.assertFalse(caption_accessibility([{"start_s":0,"end_s":0.5,"text":"x"*30}])["ok"])
  self.assertEqual(platform_support("darwin","arm64")["installer"],"dmg")
  self.assertEqual(platform_support("Windows")["installer"],"msi")
  self.assertTrue(platform_support("linux")["supported"]); self.assertFalse(platform_support("freebsd")["supported"])
if __name__=="__main__": unittest.main()
