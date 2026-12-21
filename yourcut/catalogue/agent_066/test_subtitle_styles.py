import unittest
from .subtitle_styles import *
W=[{"word":"Bonjour","start_ms":0,"end_ms":400},{"word":"le","start_ms":400,"end_ms":600},
   {"word":"monde.","start_ms":600,"end_ms":1100},{"word":"Ensuite","start_ms":2000,"end_ms":2400}]
class T(unittest.TestCase):
    def test_manual_translation_keeps_timing(self):
        cues=by_phrase(W); out=manual_translation(cues,{cues[0]["caption_id"]:"Hello world."})
        self.assertEqual(out[0]["text"],"Hello world."); self.assertEqual(out[0]["end_ms"],1100)
        with self.assertRaises(ValueError): manual_translation(cues,{"zz":"x"})
    def test_word_by_word(self):
        cues=word_by_word(W); self.assertEqual(len(cues),4); self.assertEqual(cues[2]["text"],"monde.")
    def test_by_phrase_sentence_and_pause(self):
        cues=by_phrase(W); self.assertEqual([c["text"] for c in cues],["Bonjour le monde.","Ensuite"])
    def test_dynamic_highlight(self):
        cue=by_phrase(W)[0]; plan=dynamic_plan(cue,W[:3])
        self.assertEqual(plan["spans"][1]["highlight_color"],"#3B82F6")
        with self.assertRaises(ValueError): dynamic_plan(cue,W)
    def test_animated(self):
        plan=animated_plan(by_phrase(W)[0],"pop",30)
        self.assertEqual(plan["keyframes"][-1]["scale"],1.0)
        with self.assertRaises(ValueError): animated_plan(by_phrase(W)[0],"spin")
    def test_karaoke_and_colors(self):
        cue=by_phrase(W)[0]; plan=karaoke_plan(cue,W[:3])
        self.assertEqual(plan["spans"][0]["fill"]["to"],1.0)
        self.assertEqual(color_style("#ffffff")["color"],"#FFFFFF")
        with self.assertRaises(ValueError): color_style("red;evil")
    def test_invalid_word(self):
        with self.assertRaises(ValueError): word_by_word([{"word":"x","start_ms":5,"end_ms":5}])
if __name__=="__main__": unittest.main()
