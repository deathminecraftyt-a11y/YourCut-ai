import unittest
from .motion_text import *
class T(unittest.TestCase):
 def test_bar(self): r=data_visualization("bar",[{"label":"A","value":10},{"label":"B","value":5}]); self.assertEqual(r["items"][0]["normalized"],1.0)
 def test_pie(self): r=data_visualization("pie",[{"label":"A","value":1},{"label":"B","value":3}]); self.assertEqual(r["items"][1]["sweep_deg"],270)
 def test_viz_bad(self): self.assertRaises(ValueError,data_visualization,"pie",[{"label":"A","value":-1}])
 def test_template(self): self.assertEqual(motion_template("lower_third")["keyframes"][1]["opacity"],1.0)
 def test_template_bad(self): self.assertRaises(ValueError,motion_template,"x")
 def test_ae(self): r=import_after_effects("p.aep",100,[{"name":"T","type":"text"}]); self.assertIn("never executed",r["limitations"])
 def test_ae_bad(self): self.assertRaises(ValueError,import_after_effects,"p.exe",100)
 def test_link(self): self.assertTrue(dynamic_link("blender","asset-1","r2","r1")["changed"])
 def test_link_bad(self): self.assertRaises(ValueError,dynamic_link,"shell","a","r")
 def test_library(self): self.assertTrue(animation_library("fade")); self.assertEqual(apply_animation("pop",1)["end_s"],1.4)
 def test_preview(self): r=realtime_preview(2,30,1920,1080,"draft"); self.assertEqual((r["width"],r["frames"]),(480,60)); self.assertEqual(r["cache_key"],realtime_preview(2,30,1920,1080,"draft")["cache_key"])
 def test_text_title(self): self.assertTrue(free_text("Bonjour")["within_frame"]); self.assertEqual(title("Titre","Sous")["subtitle"]["text"],"Sous")
 def test_subs(self):
  r=manual_subtitles([{"start_s":0,"end_s":1,"text":"Bonjour <b>monde</b>."},{"start_s":1,"end_s":2,"text":"Suite"}])
  self.assertIn("BONJOUR MONDE.",r["srt"]); self.assertTrue(r["vtt"].startswith("WEBVTT")); self.assertTrue(r["cues"][0]["shorts_safe"]); self.assertFalse(r["burned_in"])
 def test_subs_overlap(self): self.assertRaises(ValueError,manual_subtitles,[{"start_s":0,"end_s":2,"text":"a"},{"start_s":1,"end_s":3,"text":"b"}])
if __name__=="__main__": unittest.main()
