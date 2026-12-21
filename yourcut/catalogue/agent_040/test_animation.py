import unittest
from .animation import (AnimationCurve,Keyframe,animate_position,apply_ease,
                       cubic_bezier_ease,spatial_bezier)
class T(unittest.TestCase):
    def test_linear(self):
        c=AnimationCurve("opacity").add(Keyframe(0,0.0)).add(Keyframe(1000,1.0))
        self.assertEqual(c.sample(250),0.25); self.assertEqual(c.sample(-5),0.0)
        self.assertEqual(c.sample(2000),1.0)
    def test_hold_et_doublon(self):
        c=AnimationCurve("x").add(Keyframe(0,10,"hold")).add(Keyframe(100,20))
        self.assertEqual(c.sample(99),10)
        with self.assertRaises(ValueError): c.add(Keyframe(0,1))
    def test_bezier_ease_in_out(self):
        c=AnimationCurve("scale").add(Keyframe(0,0,"bezier")).add(Keyframe(1000,100))
        self.assertAlmostEqual(c.sample(500),50,places=5)
        self.assertLess(c.sample(250),25)  # lent au debut
    def test_presets(self):
        self.assertLess(apply_ease("ease_in",0.5),0.5)
        self.assertGreater(apply_ease("ease_out",0.5),0.5)
        self.assertAlmostEqual(apply_ease("ease_in_out",0.5),0.5,places=6)
        self.assertAlmostEqual(apply_ease("linear",0.3),0.3,places=6)
        with self.assertRaises(ValueError): apply_ease("bounce",0.5)
        with self.assertRaises(ValueError): cubic_bezier_ease(1.5,0,0,1,1)
    def test_trajectoire_et_position(self):
        self.assertEqual(spatial_bezier((0,0),(0,10),(10,10),(10,0),0.5),(5.0,7.5))
        keys=[(0,(0.0,0.0),"ease_in_out",(50.0,0.0),(0.0,0.0)),
              (1000,(100.0,0.0),"linear",(0.0,0.0),(-50.0,0.0))]
        self.assertEqual(animate_position(keys,0),(0.0,0.0))
        mid=animate_position(keys,500); self.assertAlmostEqual(mid[0],50.0,places=5)
        self.assertEqual(animate_position(keys,1000),(100.0,0.0))
    def test_samples(self):
        c=AnimationCurve("y").add(Keyframe(0,0)).add(Keyframe(100,10))
        self.assertEqual([s["value"] for s in c.samples(0,100,50)],[0,5.0,10])
if __name__=="__main__": unittest.main()
