import unittest
from .transcript_tools import (search_phrase, correct_transcript, resync_cues,
    text_edit_plan, cues_from_words, validate_multilingual_tracks, apply_translation)
W=[{"text":"Bonjour","start_ms":0,"end_ms":400},{"text":"le","start_ms":400,"end_ms":500},
   {"text":"monde!","start_ms":500,"end_ms":900},{"text":"bonjour","start_ms":1000,"end_ms":1400},
   {"text":"Québec","start_ms":1400,"end_ms":1800}]
class T(unittest.TestCase):
    def test_search(self):
        self.assertEqual(search_phrase(W,"bonjour le monde")[0]["end_ms"],900)
        self.assertEqual(len(search_phrase(W,"BONJOUR")),2)
        self.assertEqual(search_phrase(W,"quebec")[0]["word_from"],4)
        self.assertEqual(search_phrase(W,"absent"),[])
    def test_correct(self):
        out=correct_transcript(W,{2:"Monde."}); self.assertEqual(out[2]["text"],"Monde.")
        self.assertEqual(out[2]["start_ms"],500)
        with self.assertRaises(ValueError): correct_transcript(W,{99:"x"})
    def test_resync(self):
        r=resync_cues([{"start_ms":1000,"end_ms":2000,"text":"a"}],offset_ms=-1500,scale=2)
        self.assertEqual((r["cues"][0]["start_ms"],r["cues"][0]["end_ms"],r["clamped"]),(500,2500,0))
        r=resync_cues([{"start_ms":0,"end_ms":100,"text":"a"}],offset_ms=-50)
        self.assertEqual((r["cues"][0]["start_ms"],r["clamped"]),(0,1))
        with self.assertRaises(ValueError): resync_cues([],scale=0)
    def test_text_edit(self):
        p=text_edit_plan(W,[1,2]); self.assertEqual(p["cuts"],[{"start_ms":400,"end_ms":900}])
        self.assertEqual(p["removed_ms"],500); self.assertEqual(len(p["kept_words"]),3)
    def test_cues(self):
        cues=cues_from_words(W,max_chars=12)
        self.assertTrue(all(len(c["text"])<=12 for c in cues)); self.assertGreaterEqual(len(cues),3)
    def test_multilingual(self):
        ok=validate_multilingual_tracks([{"language":"fr","cues":[{"start_ms":0,"end_ms":1}]},
                                         {"language":"en-CA","cues":[]}])
        self.assertEqual(ok["languages"],["en-CA","fr"])
        with self.assertRaises(ValueError):
            validate_multilingual_tracks([{"language":"fr","cues":[]},{"language":"fr","cues":[]}])
    def test_translation_apply(self):
        cues=cues_from_words(W,max_chars=12)
        tr=apply_translation(cues,["x"]*len(cues),"en")
        self.assertEqual(tr["cues"][0]["start_ms"],cues[0]["start_ms"])
        with self.assertRaises(ValueError): apply_translation(cues,["x"],"en")
if __name__=="__main__": unittest.main()
