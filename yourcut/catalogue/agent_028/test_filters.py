import unittest
from yourcut.catalogue.agent_028.filters import plan_effect,gaussian_kernel,sharpen_kernel,EFFECTS
class T(unittest.TestCase):
 def test_all_effects(self):
  for e in EFFECTS:
   kw={"preset":"teal_orange"} if e=="cinematic_filter" else {"depth_asset_id":"depth-1"} if e=="depth_blur" else {}
   p=plan_effect(e,"asset-1","clip-1",**kw)
   self.assertTrue(p["approval_required"] and p["undoable"] and not p["raw_filtergraph_exposed"])
 def test_kernel_sums_one(self): self.assertAlmostEqual(sum(gaussian_kernel(2)),1,places=6)
 def test_sharpen_identity_at_zero(self): self.assertEqual(sharpen_kernel(0)[1][1],1)
 def test_depth_requires_map(self):
  with self.assertRaises(ValueError): plan_effect("depth_blur","a","c")
 def test_rejects_path_and_bad_strength(self):
  for fn in (lambda:plan_effect("gaussian_blur","/etc/passwd","c"),
             lambda:plan_effect("gaussian_blur","a","c",strength=2),
             lambda:plan_effect("cinematic_filter","a","c",preset="x")):
   with self.assertRaises(ValueError): fn()
if __name__=="__main__": unittest.main()
