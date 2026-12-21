import unittest
from yourcut.catalogue.agent_001.project_lifecycle import *
class T(unittest.TestCase):
    def test_autosave(self):
        self.assertTrue(autosave_due(enabled=True,dirty=True,now_s=100,last_save_s=0,interval_s=60))
        self.assertFalse(autosave_due(enabled=True,dirty=False,now_s=100,last_save_s=0,interval_s=60))
    def test_duplicate(self):
        self.assertEqual(duplicate_name("Film",["Film (copie)"]),"Film (copie 2)")
    def test_recovery(self):
        c=recovery_candidate([{"project_id":"p1","revision":2,"dirty":True,"saved_at_s":10},{"project_id":"../x","revision":9,"dirty":True,"saved_at_s":99}])
        self.assertEqual(c["project_id"],"p1")
    def test_prune(self):
        v=[{"snapshot_id":f"s{i}","revision":i} for i in range(5)]; v[0]["named"]=True
        self.assertEqual(prune_versions(v,keep=3,protected_ids={"s1"}),["s2","s3"])
    def test_validate(self):
        self.assertEqual(validate_tool_call("yourcut.project_duplicate","p_1")["project_id"],"p_1")
        with self.assertRaises(ValueError): validate_tool_call("yourcut.project_duplicate","../etc")
if __name__=="__main__": unittest.main()
