import unittest
from .automation import (AutomationError, Step, workflow_order, batch_plan,
    trigger_matches, organize_plan, backup_retention, publish_queue, next_runs)

class T(unittest.TestCase):
    def test_workflow_order_and_cycle(self):
        steps=[Step("b","yourcut.export_enqueue",("asset-1",),("a",)),
               Step("a","yourcut.captions_transcribe",("asset-1",))]
        self.assertEqual([s.step_id for s in workflow_order(steps)],["a","b"])
        with self.assertRaises(AutomationError):
            workflow_order([Step("a","yourcut.asset_probe",(),("b",)),
                            Step("b","yourcut.asset_probe",(),("a",))])
    def test_no_free_shell(self):
        with self.assertRaises(AutomationError): Step("x","command_run").validate()
        with self.assertRaises(AutomationError):
            Step("x","yourcut.asset_probe",("../etc/passwd",)).validate()
    def test_batch_dedup_idempotent(self):
        lots=batch_plan("yourcut.asset_probe",["a-1","a-2","a-1"],chunk_size=1)
        self.assertEqual(len(lots),2)
        self.assertEqual(lots[0]["idempotency_key"],
            batch_plan("yourcut.asset_probe",["a-1"],1)[0]["idempotency_key"])
    def test_trigger(self):
        r={"event":"asset_imported","conditions":{"kind":"video"}}
        self.assertTrue(trigger_matches(r,{"type":"asset_imported","kind":"video"}))
        self.assertFalse(trigger_matches(r,{"type":"asset_imported","kind":"audio"}))
    def test_organize_backup_publish_schedule(self):
        self.assertEqual(organize_plan([{"asset_id":"a-1","kind":"Video","created_month":"2026-12"}])[0]["target_folder"],"video/2026-12")
        snaps=[{"snapshot_id":f"s{i}","created_at":i,"named":i==0} for i in range(4)]
        self.assertIn("s0",backup_retention(snaps,keep_last=1)["keep"])
        self.assertTrue(publish_queue([{"asset_id":"a-1","platform":"youtube","scheduled_at":"2026-12-22T13:00"}])[0]["approval_required"])
        self.assertEqual(next_runs(100,60,2),[160,220])
if __name__=="__main__": unittest.main()
