import unittest
from .collab_review import *
class T(unittest.TestCase):
 def test_comment_clip(self): self.assertEqual(Comment("c1","clip1","alice"," ok ").text,"ok")
 def test_comment_timecode(self): self.assertEqual(Comment("c1","clip1","alice","x",48).timecode_frame,48)
 def test_comment_bad(self):
  for kw in [dict(comment_id="../x",clip_id="c",author_id="a",text="x"),
             dict(comment_id="c1",clip_id="c",author_id="a",text=" "),
             dict(comment_id="c1",clip_id="c",author_id="a",text="x",timecode_frame=-1),
             dict(comment_id="c1",clip_id="c",author_id="a",text="x",timecode_frame=True)]:
   with self.assertRaises(CollabError): Comment(**kw)
 def test_annotation_ok(self): Annotation("a1","clip1","alice","ici",.1,.2,.3,.4,10)
 def test_annotation_out(self):
  with self.assertRaises(CollabError): Annotation("a1","clip1","alice","x",.9,0,.2,.2,0)
  with self.assertRaises(CollabError): Annotation("a1","clip1","alice","x",0,0,0,.2,0)
 def test_review_no_self_and_terminal(self):
  r=Review("r1","modification","clip1","alice")
  with self.assertRaises(CollabError): r.decide("alice",True)
  r.decide("bob",True); self.assertEqual((r.state,r.decided_by),("approved","bob"))
  with self.assertRaises(CollabError): r.decide("carol",False)
 def test_review_export_reject(self):
  r=Review("r2","export","exp1","alice"); r.decide("bob",False); self.assertEqual(r.state,"rejected")
  with self.assertRaises(CollabError): Review("r3","autre","x","alice")
 def test_history_authors(self):
  log=ContributionLog(); log.append("alice","comment","clip1"); log.append("bob","lock","clip1"); log.append("alice","export","exp1")
  self.assertEqual([e.seq for e in log.entries],[1,2,3])
  self.assertEqual(log.authors(),["alice","bob"]); self.assertEqual(len(log.by_author("alice")),2)
  with self.assertRaises(CollabError): log.append("alice","hack","clip1")
 def test_locks_clip_track(self):
  reg=LockRegistry(); reg.lock("clip","clip1","alice"); reg.lock("track","track1","bob")
  self.assertFalse(reg.can_edit("clip","clip1","bob")); self.assertTrue(reg.can_edit("clip","clip1","alice"))
  with self.assertRaises(CollabError): reg.lock("clip","clip1","bob")
  with self.assertRaises(CollabError): reg.unlock("clip","clip1","bob")
  reg.unlock("clip","clip1","admin",is_admin=True); self.assertTrue(reg.can_edit("clip","clip1","bob"))
  reg.unlock("track","track1","bob")
  with self.assertRaises(CollabError): reg.lock("projet","x","alice")
if __name__=="__main__": unittest.main()
