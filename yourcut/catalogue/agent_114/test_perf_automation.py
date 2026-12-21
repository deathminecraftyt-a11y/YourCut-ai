import unittest
from yourcut.catalogue.agent_114.perf_automation import *
class T(unittest.TestCase):
 def test_disk(self):
  self.assertEqual(disk_status(1000,400,10)["level"],"ok")
  self.assertEqual(disk_status(1000,40)["level"],"critical")
  self.assertFalse(disk_status(1000,40)["can_render"])
  with self.assertRaises(ValueError): disk_status(100,200)
 def test_network(self):
  r=network_status([{"t_s":0,"bytes":0,"latency_ms":10},{"t_s":1,"bytes":1250000,"latency_ms":20}])
  self.assertEqual(r["mbps_min"],10.0);self.assertEqual(r["level"],"ok")
  with self.assertRaises(ValueError): network_status([{"t_s":1,"bytes":5},{"t_s":1,"bytes":9}])
 def test_priority_parallel(self):
  tasks=[{"job_id":"a","priority":1,"seq":0},{"job_id":"b","priority":9,"seq":1},
         {"job_id":"c","priority":9,"seq":2,"depends_on":["b"]}]
  self.assertEqual(order_tasks(tasks),["b","c","a"])
  self.assertEqual(parallel_plan(tasks,2)["waves"],[["b","a"],["c"]])
  with self.assertRaises(ValueError): parallel_plan(tasks,99)
  with self.assertRaises(ValueError): order_tasks([{"job_id":"x","depends_on":["x"]}])
 def test_distributed(self):
  p=distributed_plan([{"start_ms":0,"end_ms":1000},{"start_ms":1000,"end_ms":2000}],["w1","w2"])
  self.assertEqual(len(p["assignments"]["w1"]),1)
 def test_recovery(self):
  r=recovery_decision("h1","h0",[{"op_id":"o1","committed":True},{"op_id":"o2"}])
  self.assertEqual(r["replay_op_ids"],["o2"]);self.assertEqual(r["skipped_committed"],["o1"])
  self.assertEqual(recovery_decision(None,None,[])["action"],"start_fresh")
 def test_macro_shortcut_automation(self):
  m={"macro_id":"m1","steps":[{"op":"clip.trim","params":{"clip_id":"c1","start_ms":0}}]}
  self.assertEqual(validate_macro(m)["steps"],1)
  with self.assertRaises(ValueError): validate_macro({"macro_id":"m2","steps":[{"op":"script.run","params":{}}]})
  with self.assertRaises(ValueError): validate_macro({"macro_id":"m3","steps":[{"op":"clip.add","params":{"path":"/etc/passwd"}}]})
  self.assertFalse(shortcut_conflicts([{"command_id":"a","shortcut":"Ctrl + K"},{"command_id":"b","shortcut":"ctrl+k"}])["ok"])
  rule={"rule_id":"r1","trigger":"job_succeeded","macro":m}
  self.assertTrue(automation_decision(rule,{"type":"job_succeeded"})["fired"])
  self.assertFalse(automation_decision(rule,{"type":"job_failed"})["fired"])
if __name__=="__main__": unittest.main()
