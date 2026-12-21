import unittest
from yourcut.catalogue.agent_037.compositing import (alpha_over,composite_stack,
    flatten_nested,plan_background_replace,premultiply,unpremultiply)
class T(unittest.TestCase):
    def test_over_opaque(self):
        self.assertEqual(alpha_over((1,0,0,1),(0,0,1,1)),(1.0,0.0,0.0,1.0))
    def test_over_half(self):
        r,g,b,a=alpha_over((1,1,1,0.5),(0,0,0,1)); self.assertAlmostEqual(r,0.5); self.assertEqual(a,1.0)
    def test_opacity_zero(self):
        self.assertEqual(alpha_over((1,0,0,1),(0,0,1,1),0),(0.0,0.0,1.0,1.0))
    def test_stack_transparent(self):
        self.assertEqual(composite_stack([((0,0,0,0),1),((1,0,0,0),1)]),(0.0,0.0,0.0,0.0))
    def test_premult_roundtrip(self):
        self.assertAlmostEqual(unpremultiply(premultiply((0.8,0.4,0.2),0.5))[0],0.8)
        self.assertEqual(unpremultiply((0,0,0,0)),(0.0,0.0,0.0,0.0))
    def test_nested_opacity(self):
        comps={"root":[{"id":"bg"},{"id":"pre","comp_id":"sub","opacity":0.5}],
               "sub":[{"id":"a","opacity":0.5},{"id":"b"}]}
        self.assertEqual(flatten_nested(comps,"root"),[("bg",1.0),("a",0.25),("b",0.5)])
    def test_cycle_and_unknown(self):
        with self.assertRaises(ValueError): flatten_nested({"a":[{"id":"x","comp_id":"a"}]},"a")
        with self.assertRaises(KeyError): flatten_nested({},"zzz")
    def test_plan(self):
        p=plan_background_replace("asset_s","asset_bg",feather_px=2)
        self.assertTrue(p["requires_matte"]); self.assertEqual(p["alpha_mode"],"straight")
        with self.assertRaises(ValueError): plan_background_replace("../etc","asset_bg")
if __name__=="__main__": unittest.main()
