import unittest
from .typography import *
class T(unittest.TestCase):
 def test_import(self):
  self.assertEqual(validate_font_import("font_abc-1","TTF","Inter",True)["kind"],"police")
  with self.assertRaises(ValueError): validate_font_import("../etc/passwd","ttf","X",True)
  with self.assertRaises(ValueError): validate_font_import("font_abc","ttf","X",False)
  with self.assertRaises(ValueError): validate_font_import("font_abc","exe","X",True)
 def test_style(self):
  p=build_text_style(size_px=104,weight=800,letter_spacing_em=-0.02,line_height=1.05,align="center",color="#1D4ED8")
  self.assertEqual(p["font_style"],"ExtraBold"); self.assertEqual(p["tracking"],-20.0)
  self.assertAlmostEqual(p["leading"],5.2); self.assertEqual(p["fill_color"],"#1d4ed8")
 def test_gradient(self):
  p=build_text_style(gradient=[{"position":0,"color":"#000000"},{"position":1,"color":"#ffffff"}],gradient_angle_deg=90)
  self.assertEqual(p["gradient_end"],"#ffffff"); self.assertEqual(lerp_color("#000000","#ffffff",0.5),"#808080")
  with self.assertRaises(ValueError): build_text_style(color="#fff",gradient=[{"position":0,"color":"#000000"},{"position":1,"color":"#ffffff"}])
  with self.assertRaises(ValueError): build_text_style(align="middle")
  with self.assertRaises(ValueError): build_text_style(size_px=0)
if __name__=="__main__": unittest.main()
