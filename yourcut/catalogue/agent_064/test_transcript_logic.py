import unittest
from .transcript_logic import Segment, normalize_manual, speaker_changes, separate_speakers, fit_sync, apply_sync
S=[Segment(2,3," bonjour  monde ","S2"),Segment(0,2,"salut","S1"),Segment(3,4,"oui","S1")]
class T(unittest.TestCase):
    def test_manual(self): self.assertEqual([s.text for s in normalize_manual(S)],["salut","bonjour monde","oui"])
    def test_overlap(self): self.assertRaises(ValueError,normalize_manual,[Segment(0,2,"a"),Segment(1,3,"b")])
    def test_changes(self): self.assertEqual(speaker_changes(S),[{"at_s":2,"from":"S1","to":"S2"},{"at_s":3,"from":"S2","to":"S1"}])
    def test_separate(self):
        d=separate_speakers(S); self.assertEqual(d["S1"]["speaking_s"],3.0); self.assertEqual(len(d["S2"]["segments"]),1)
    def test_sync(self):
        a,b,e=fit_sync([(0,1),(10,21)]); self.assertEqual((a,b,e),(2.0,1.0,0.0))
        self.assertEqual(apply_sync([Segment(0,1,"x")],a,b)[0].end_s,3.0)
    def test_sync_bad(self): self.assertRaises(ValueError,fit_sync,[(1,1)])
if __name__=="__main__": unittest.main()
