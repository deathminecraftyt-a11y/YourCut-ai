import unittest
from .mask_model import *
class T(unittest.TestCase):
    def test_combine_modes(self):
        self.assertAlmostEqual(combine("add",0,0.5),0.5); self.assertAlmostEqual(combine("subtract",1,0.25),0.75)
        self.assertAlmostEqual(combine("intersect",0.5,0.5),0.25); self.assertAlmostEqual(combine("difference",1,1),0)
        with self.assertRaises(ValueError): combine("bogus",0,0)
    def test_feather_and_invert(self):
        self.assertEqual(feather_alpha(10,20),1.0); self.assertEqual(feather_alpha(0,20),0.5); self.assertEqual(feather_alpha(-1,0),0.0)
        self.assertAlmostEqual(apply_mask(0.8,50,True),0.1)
    def test_animated_interpolation_and_hold(self):
        m=AnimatedMask([MaskKeyframe(0,[(0,0),(10,0),(10,10)]),MaskKeyframe(2,[(10,0),(20,0),(20,10)])])
        self.assertEqual(m.at(1).vertices[0],(5.0,0.0))
        m2=AnimatedMask([MaskKeyframe(0,[(0,0),(1,0),(1,1)]),MaskKeyframe(2,[(0,0),(1,0),(1,1),(0,1)])])
        self.assertEqual(len(m2.at(1).vertices),3)  # hold on vertex-count mismatch
    def test_multiple_and_polygon_and_track(self):
        self.assertAlmostEqual(stack_coverages([("add",0.5),("intersect",0.5)]),0.25)
        self.assertTrue(point_in_polygon(5,5,[(0,0),(10,0),(10,10),(0,10)]))
        self.assertFalse(point_in_polygon(15,5,[(0,0),(10,0),(10,10),(0,10)]))
        self.assertEqual(track_offset([(10,10),(12,9)]),[(0,0),(2,-1)])
if __name__=="__main__": unittest.main()
