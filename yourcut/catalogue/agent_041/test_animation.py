import unittest
from yourcut.catalogue.agent_041.animation import make_track,evaluate,validate_value
class T(unittest.TestCase):
 def test_rotation_smooth_mid(self):
  tr=make_track("l1","rotation",[{"at_ms":0,"value":0},{"at_ms":1000,"value":90}])
  self.assertAlmostEqual(evaluate(tr,500),45.0); self.assertEqual(evaluate(tr,2000),90.0)
 def test_scale_opacity_depth(self):
  self.assertEqual(evaluate(make_track("l","scale",[{"at_ms":0,"value":[100,100,100],"interpolation":"linear"},{"at_ms":100,"value":[200,50,100]}]),50),[150.0,75.0,100.0])
  self.assertAlmostEqual(evaluate(make_track("l","opacity",[{"at_ms":0,"value":0,"interpolation":"linear"},{"at_ms":100,"value":100}]),25),25.0)
  self.assertAlmostEqual(evaluate(make_track("l","depth",[{"at_ms":0,"value":0,"interpolation":"linear"},{"at_ms":100,"value":-500}]),50),-250.0)
 def test_color_royal(self):
  v=evaluate(make_track("l","color",[{"at_ms":0,"value":"#1D4ED8","interpolation":"linear"},{"at_ms":100,"value":"#3B82F6"}]),50)
  self.assertEqual(len(v),4); self.assertTrue(all(0<=x<=1 for x in v))
 def test_mask_camera_light(self):
  m=make_track("l","mask",[{"at_ms":0,"value":{"path":[[0,0],[10,0],[10,10]],"opacity":0},"interpolation":"linear"},{"at_ms":100,"value":{"path":[[0,0],[20,0],[20,20]],"opacity":100}}])
  self.assertEqual(evaluate(m,50)["path"][1],[15.0,0.0])
  c=make_track("cam","camera",[{"at_ms":0,"value":{"position":[0,0,-1000],"zoom":1000},"interpolation":"linear"},{"at_ms":100,"value":{"position":[100,0,-500],"zoom":2000}}])
  self.assertEqual(evaluate(c,50)["position"],[50.0,0.0,-750.0])
  li=make_track("li","light",[{"at_ms":0,"value":{"kind":"spot","intensity":0},"interpolation":"linear"},{"at_ms":100,"value":{"kind":"spot","intensity":200}}])
  self.assertEqual(evaluate(li,50)["intensity"],100.0)
 def test_reduced_motion_and_hold(self):
  tr=make_track("l","rotation",[{"at_ms":0,"value":0},{"at_ms":100,"value":90}])
  self.assertEqual(evaluate(tr,50,reduced_motion=True),0.0)
 def test_rejects(self):
  for fn in [lambda:make_track("../x","rotation",[{"at_ms":0,"value":0}]),
             lambda:make_track("l","opacity",[{"at_ms":0,"value":101}]),
             lambda:make_track("l","color",[{"at_ms":0,"value":"red"}]),
             lambda:make_track("l","rotation",[{"at_ms":0,"value":0},{"at_ms":0,"value":1}]),
             lambda:validate_value("light",{"kind":"laser"})]:
   with self.assertRaises(ValueError): fn()
if __name__=="__main__": unittest.main()
