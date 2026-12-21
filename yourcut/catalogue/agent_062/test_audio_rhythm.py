import unittest
from .audio_rhythm import *
class T(unittest.TestCase):
 def test_ducking(self):
  e=ducking_envelope([(2,4)],10); self.assertTrue(any(p["gain_db"]==-12 for p in e)); self.assertEqual(e[0]["gain_db"],0)
 def test_rhythm(self):
  r=detect_rhythm([i*0.5 for i in range(9)]); self.assertAlmostEqual(r["bpm"],120,delta=1); self.assertGreater(r["confidence"],0.9)
 def test_grid_sync_cuts(self):
  g=beat_grid(120,4); self.assertEqual(len(g),9); self.assertTrue(g[4]["downbeat"])
  s=sync_music("music1",120,0,8); self.assertEqual(s["downbeats"],[0,2,4,6,8])
  c=cuts_on_beats(["a","b","c"],120,6,every_n_beats=2); self.assertEqual(c["cuts_s"],[1,2,3,4,5])
 def test_library_licence_gate(self):
  es=[{"asset_id":"s1","kind":"sfx","title":"Whoosh","tags":[],"licence":"CC0","commercial_use":True},
      {"asset_id":"s2","kind":"sfx","title":"Whoosh pro","tags":[]}]
  self.assertEqual([e["asset_id"] for e in library_search(es,"whoosh","sfx")],["s1"])
 def test_mix_master(self):
  self.assertEqual(mix_plan([{"asset_id":"v1","gain_db":-3}])["target_lufs"],-14)
  self.assertEqual(mastering_plan("podcast")["target_lufs"],-16)
 def test_invalid(self):
  for f in (lambda:ducking_envelope([(5,4)],10),lambda:detect_rhythm([1,2]),
            lambda:sync_music("../x",120,0,8),lambda:mastering_plan("x")):
   with self.assertRaises(ValueError): f()
if __name__=="__main__": unittest.main()
