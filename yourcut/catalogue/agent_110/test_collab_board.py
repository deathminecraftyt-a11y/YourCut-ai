import unittest
from datetime import datetime, timezone, timedelta
from .collab_board import CollabBoard, CollabBoardError
NOW=datetime(2026,12,21,tzinfo=timezone.utc)
class T(unittest.TestCase):
    def setUp(self): self.b=CollabBoard("proj-1",{"nlox":"admin","lea":"editor","sam":"viewer"})
    def test_discussion_and_access(self):
        r=self.b.post_message("lea","A revoir",asset_id="asset-1",at=NOW)
        self.assertEqual(r["message"]["author"],"lea")
        with self.assertRaises(CollabBoardError): self.b.post_message("sam","x")
        with self.assertRaises(CollabBoardError): self.b.post_message("inconnu","x")
    def test_tasks_progress_deadlines(self):
        t=self.b.create_task("lea","Etalonnage",assignee="lea",due=NOW-timedelta(days=1))
        self.b.assign_task("nlox",t["id"],"nlox"); self.b.set_task_status("nlox",t["id"],"doing")
        p=self.b.progress("sam",now=NOW); self.assertEqual(p["overdue_task_ids"],[t["id"]])
        self.b.set_task_status("nlox",t["id"],"done")
        self.assertEqual(self.b.progress("sam",now=NOW)["percent"],100.0)
        with self.assertRaises(CollabBoardError): self.b.create_task("lea","x",assignee="ghost")
    def test_review_history_append_only(self):
        self.b.review("lea","asset-1","changes_requested","plus clair",at=NOW)
        self.b.review("nlox","asset-1","approved",at=NOW)
        h=self.b.validation_history("sam","asset-1")
        self.assertEqual([e["decision"] for e in h],["changes_requested","approved"])
    def test_preview_link_expiry_revoke(self):
        l=self.b.create_preview_link("lea","asset-1",ttl_hours=2,now=NOW)
        self.assertTrue(self.b.check_preview_link(l["link_id"],l["token"],now=NOW))
        self.assertFalse(self.b.check_preview_link(l["link_id"],"faux",now=NOW))
        self.assertFalse(self.b.check_preview_link(l["link_id"],l["token"],now=NOW+timedelta(hours=3)))
        self.b.revoke_preview_link("nlox",l["link_id"])
        self.assertFalse(self.b.check_preview_link(l["link_id"],l["token"],now=NOW))
        self.assertNotIn(l["token"],str(self.b.links))  # empreinte seulement
if __name__=="__main__": unittest.main()
