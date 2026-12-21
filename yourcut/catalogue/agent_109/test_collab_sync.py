import unittest
from .collab_sync import CollabSync, CollabError

class T(unittest.TestCase):
    def setUp(self):
        self.t=[1000.0]; self.c=CollabSync(now=lambda:self.t[0])
    def test_lock_exclusive_and_expiry(self):
        self.c.lock_sequence("p","s1","alice")
        with self.assertRaises(CollabError): self.c.lock_sequence("p","s1","bob")
        with self.assertRaises(CollabError): self.c.unlock_sequence("p","s1","bob")
        self.t[0]+=301
        self.assertFalse(self.c.lock_status("p","s1")["locked"])
        self.c.lock_sequence("p","s1","bob"); self.assertEqual(self.c.lock_status("p","s1")["owner"],"bob")
    def test_presence(self):
        self.c.heartbeat("p","alice"); self.c.heartbeat("p","bob")
        self.assertEqual(self.c.present_users("p"),["alice","bob"])
        self.t[0]+=61; self.assertEqual(self.c.present_users("p"),[])
    def test_sync_and_conflict(self):
        r=self.c.apply_change("p","clip1","alice",0,{"start":0}); self.assertTrue(r["applied"])
        r=self.c.apply_change("p","clip1","bob",0,{"start":5})
        self.assertTrue(r["conflict"]); self.assertEqual(r["current_author"],"alice")
        out=self.c.changes_since("p",0); self.assertEqual(len(out["changes"]),1)
        self.assertEqual(self.c.changes_since("p",out["cursor"])["changes"],[])
    def test_resolve_strategies(self):
        self.c.apply_change("p","e","alice",0,"A")
        self.assertEqual(self.c.resolve_conflict("p","e","bob","keep_current")["value"],"A")
        r=self.c.resolve_conflict("p","e","bob","take_mine","B"); self.assertEqual(r["version"],2)
        with self.assertRaises(CollabError): self.c.resolve_conflict("p","e","bob","merge")
    def test_shared_version_immutable_snapshot(self):
        self.c.heartbeat("p","bob")
        self.c.apply_change("p","e","alice",0,{"x":1})
        v=self.c.publish_shared_version("p","alice","v1")
        self.c.apply_change("p","e","alice",1,{"x":2})
        listed=self.c.list_shared_versions("p"); self.assertEqual(len(listed),1)
        self.assertEqual(self.c.shared_versions["p"][0]["snapshot"]["e"],{"x":1})
        self.assertEqual(len(self.c.list_notifications("bob",unread_only=True)),1)
    def test_share_media_library(self):
        self.c.share_item("media","m1","alice","bob","view")
        self.c.share_item("library","l1","alice","bob","edit")
        self.assertEqual(len(self.c.shared_with("bob")),2)
        self.assertEqual(len(self.c.shared_with("bob","media")),1)
        with self.assertRaises(CollabError): self.c.share_item("media","m1","alice","alice")
        with self.assertRaises(CollabError): self.c.share_item("project","x","alice","bob")
    def test_workspace_invite_only(self):
        self.c.create_workspace("w1","Equipe","alice")
        with self.assertRaises(CollabError): self.c.join_workspace("w1","bob","mallory")
        self.assertEqual(self.c.join_workspace("w1","bob","alice")["members"],["alice","bob"])
    def test_notifications_read(self):
        self.c.notify("bob","mention",{"x":1}); self.c.notify("bob","share_media",{})
        self.assertEqual(self.c.mark_notifications_read("bob")["marked"],2)
        self.assertEqual(self.c.list_notifications("bob",unread_only=True),[])
    def test_fail_closed_ids(self):
        with self.assertRaises(CollabError): self.c.lock_sequence("","s","alice")
        with self.assertRaises(CollabError): self.c.apply_change("p","e","alice",-1,1)

if __name__=="__main__": unittest.main()
