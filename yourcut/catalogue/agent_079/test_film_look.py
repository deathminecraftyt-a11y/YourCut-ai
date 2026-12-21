import unittest
from .film_look import plan, flicker_sequence, FILM_STOCKS
class T(unittest.TestCase):
 def test_all_features(self):
  for f in ["motion_deblur","film_simulation","sensor_simulation","lens_simulation","film_grain","halation","cinematic_bloom","light_leaks","film_flicker"]:
   r=plan("asset_1",f); self.assertTrue(r["approval_required"]); self.assertEqual(r["asset_id"],"asset_1")
 def test_flicker_deterministic(self):
  self.assertEqual(flicker_sequence(10,0.1,7),flicker_sequence(10,0.1,7))
  self.assertTrue(all(0.9<=g<=1.1 for g in flicker_sequence(50,0.1,1)))
 def test_validation(self):
  for bad in [lambda:plan("../x","film_grain"),lambda:plan("a","film_grain",{"amount":999}),
              lambda:plan("a","film_simulation",{"stock":"inconnu"}),lambda:plan("a","nope")]:
   with self.assertRaises(ValueError): bad()
 def test_stocks_original_profiles(self): self.assertIn("super8_home",FILM_STOCKS)
if __name__=="__main__": unittest.main()
