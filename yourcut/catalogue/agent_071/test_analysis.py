import unittest
from yourcut.catalogue.agent_071.analysis import *
class T(unittest.TestCase):
    def test_silence_and_removal(self):
        lv=[-20]*10+[-60]*20+[-20]*10
        s=detect_silences(lv,0.1,-50,0.8);self.assertEqual(len(s),1);self.assertAlmostEqual(s[0]["start_s"],1.0)
        r=propose_silence_removal(s,4.0);self.assertEqual(r["proposals"][0]["status"],"pending_approval");self.assertFalse(r["proposals"][0]["applied"]);self.assertEqual(len(r["keep_segments"]),2)
    def test_hesitations_repetitions(self):
        w=[{"text":t,"start_s":i*0.5,"end_s":i*0.5+0.4} for i,t in enumerate("euh bonjour a tous bonjour a tous merci".split())]
        w[-1]["start_s"]=5.0;w[-1]["end_s"]=5.4
        h=detect_hesitations(w);self.assertTrue(any(x["kind"]=="hesitation_filler" for x in h));self.assertTrue(any(x["kind"]=="hesitation_pause" for x in h))
        self.assertTrue(detect_repetitions(w,3))
    def test_scenes_and_shots(self):
        sc=detect_scenes([0.1]*30+[0.9]+[0.1]*30,step_s=1/30,threshold=0.4)
        self.assertEqual(len(sc),2)
        shots=[{"start_s":0,"end_s":4,"sharpness":0.9,"motion":0.4,"faces":2},{"start_s":4,"end_s":5,"sharpness":0.1,"motion":1,"faces":0}]
        best=select_best_shots(shots);self.assertEqual(len(best),1);self.assertEqual(best[0]["start_s"],0)
        self.assertEqual(len(detect_interesting_moments(shots)),1)
if __name__=="__main__": unittest.main()
