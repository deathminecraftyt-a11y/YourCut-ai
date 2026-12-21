import io,json,unittest
from yourcut.mcp.relay import claim,poll_once
class Resp:
 def __init__(s,d): s.d=d
 def read(s): return json.dumps(s.d).encode()
 def __enter__(s): return s
 def __exit__(s,*a): pass
class T(unittest.TestCase):
 def test_cycle(self):
  calls=[]
  def opener(req,timeout=0):
   body=json.loads(req.data); calls.append((req.full_url,body,req.headers.get("Authorization")))
   if req.full_url.endswith("/claim"): return Resp({"device_id":"yc_1","device_token":"x"})
   if req.full_url.endswith("/poll"): return Resp({"command":{"command_id":"c1","action":"project_list","args":{}}})
   return Resp({"ok":True})
  self.assertEqual(claim("ABCD-1234",opener=opener)["device_id"],"yc_1")
  r=poll_once("yc_1","tok",lambda a,args:{"projects":[]},opener=opener)
  self.assertEqual(r["status"],"done"); self.assertEqual(calls[-1][1]["ok"],True)
 def test_unsupported(self):
  def opener(req,timeout=0):
   if req.full_url.endswith("/poll"): return Resp({"command":{"command_id":"c2","action":"command_run","args":{}}})
   return Resp({"ok":True})
  r=poll_once("yc_1","tok",lambda a,args:{},opener=opener)
  self.assertEqual(r["status"],"failed")
if __name__=="__main__": unittest.main()
