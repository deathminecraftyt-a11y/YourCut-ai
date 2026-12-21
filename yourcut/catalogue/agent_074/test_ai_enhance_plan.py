import unittest
from yourcut.catalogue.agent_074.ai_enhance_plan import plan_job,upscale_dimensions,inbetween_timestamps
class T(unittest.TestCase):
 def test_upscale_even(self): self.assertEqual(upscale_dimensions(641,361,2),{"width":1282,"height":722})
 def test_inbetween(self): self.assertEqual(inbetween_timestamps(0,1000,3),[250.0,500.0,750.0])
 def test_plans(self):
  self.assertEqual(plan_job(643,"asset_a",mask_asset_id="mask_1",prompt="mur")["engine"],"separate_gpu_inpaint_model")
  self.assertEqual(plan_job(644,"a1",background_asset_id="bg1")["background_asset_id"],"bg1")
  self.assertEqual(plan_job(650,"a1",start_ms=0,end_ms=100,count=1)["timestamps_ms"],[50.0])
  for fid in range(643,652):
   kw={643:{"mask_asset_id":"m1"},644:{"background_asset_id":"b1"},645:{"width":640,"height":360}}.get(fid,{})
   self.assertEqual(plan_job(fid,"asset_x",**kw)["approval"],"required_write")
 def test_reject(self):
  for fn in (lambda:plan_job(643,"../etc",mask_asset_id="m1"),lambda:plan_job(999,"a1"),
             lambda:plan_job(646,"a1",strength=2),lambda:upscale_dimensions(640,360,8),
             lambda:inbetween_timestamps(100,100,1),lambda:plan_job(643,"a1")):
   with self.assertRaises((ValueError,TypeError)): fn()
if __name__=="__main__": unittest.main()
