import unittest
from .effect_stack import EffectStack, apply_preset_to_clips, sample_keyframes
class T(unittest.TestCase):
    def test_stack_order_enable_preset_multi(self):
        s=EffectStack("clip_01").add("fx1","blur",{"radius":4}).add("fx2","gain",{"db":-3})
        s.reorder(["fx2","fx1"]); s.set_enabled("fx1",False)
        self.assertEqual([e["effect_id"] for e in s.active()],["fx2"])
        p=s.to_preset("preset_look1"); stacks=apply_preset_to_clips(p,["clip_02","clip_03"])
        self.assertEqual(sorted(stacks),["clip_02","clip_03"])
        self.assertEqual([e["effect_id"] for e in stacks["clip_02"].active()],["fx2"])
        with self.assertRaises(ValueError): s.reorder(["fx1"])
        with self.assertRaises(ValueError): EffectStack("../etc")
    def test_keyframes(self):
        f=[{"ticks":0,"value":0.0,"interp":"linear"},{"ticks":100,"value":10.0},
           {"ticks":200,"value":10.0,"interp":"hold"},{"ticks":300,"value":20.0}]
        self.assertEqual(sample_keyframes(f,50),5.0); self.assertEqual(sample_keyframes(f,250),10.0)
        self.assertEqual(sample_keyframes(f,-5),0.0); self.assertEqual(sample_keyframes(f,999),20.0)
if __name__=="__main__": unittest.main()
