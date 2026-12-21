import unittest
from .ui_prefs import *
L={"layout_id":"montage_a","panels":[{"panel":"timeline","x":0,"y":600,"w":1200,"h":300,"screen":1},{"panel":"preview","x":0,"y":0,"w":800,"h":450}]}
class T(unittest.TestCase):
 def test_roundtrip_and_screen_fallback(self):
  b=serialize_layout(L); self.assertEqual(restore_layout(b,screens=2)["panels"][0]["screen"],1)
  self.assertEqual(restore_layout(b,screens=1)["panels"][0]["screen"],0)
 def test_tamper_refused(self):
  b=serialize_layout(L); b["payload"]+=" "
  with self.assertRaises(UiError): restore_layout(b)
 def test_touch(self): self.assertEqual(touch_target_audit([{"id":"a","w":48,"h":48},{"id":"b","w":32,"h":48}])["too_small"],["b"])
 def test_focus(self): self.assertEqual(focus_order([{"id":"b","y":10},{"id":"a","y":0},{"id":"c","disabled":True}]),["a","b"])
 def test_hidpi_locale_notif_secure(self):
  self.assertEqual(hidpi_scale(390,844,2)["device"],[780,1688])
  self.assertEqual(locale_fallback("nl-BE"),"nl"); self.assertEqual(locale_fallback("ja"),"fr")
  self.assertFalse(validate_notifications({"export_done":False})["export_done"])
  self.assertTrue(secure_connection_policy("https://x.example",True,"system_vault")["ok"])
  self.assertFalse(secure_connection_policy("http://x.example",True,"system_vault")["ok"])
if __name__=="__main__": unittest.main()
