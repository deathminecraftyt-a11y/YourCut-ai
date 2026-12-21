import io, unittest, wave
from .generation import synthesize_music, synthesize_sfx, cutaway_plan, voice_translation_plan
class T(unittest.TestCase):
    def _dur(self,b):
        with wave.open(io.BytesIO(b)) as w: return w.getnframes()/w.getframerate(), w.getnchannels()
    def test_music(self):
        b=synthesize_music("calme",2.0,90,seed=1); d,ch=self._dur(b)
        self.assertAlmostEqual(d,2.0,places=2); self.assertEqual(ch,1)
        self.assertEqual(b,synthesize_music("calme",2.0,90,seed=1))
        with self.assertRaises(ValueError): synthesize_music("inconnu")
    def test_sfx(self):
        for k in ("pop","boom","whoosh","tada","crickets"):
            d,_=self._dur(synthesize_sfx(k,0.5)); self.assertAlmostEqual(d,0.5,places=2)
        with self.assertRaises(ValueError): synthesize_sfx("x")
    def test_cutaway(self):
        s=cutaway_plan([{"start_s":0,"end_s":10,"text":"atelier"},
                        {"start_s":14,"end_s":16}])
        self.assertTrue(any(x.reason=="long_segment" for x in s))
        self.assertTrue(any(x.reason=="gap" for x in s))
        with self.assertRaises(ValueError): cutaway_plan([{"start_s":2,"end_s":1}])
    def test_translation(self):
        p=voice_translation_plan("asset_1","fr","en")
        self.assertEqual(p["status"],"planned_not_executed")
        with self.assertRaises(ValueError):
            voice_translation_plan("asset_1","fr","en",preserve_voice=True)
        with self.assertRaises(ValueError):
            voice_translation_plan("../etc","fr","en")
if __name__=="__main__": unittest.main()
