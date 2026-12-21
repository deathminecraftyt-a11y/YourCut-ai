import unittest
from yourcut.catalogue.agent_104.publish_meta import *
NOW="2026-12-21T15:00:00+01:00"
class T(unittest.TestCase):
 def test_keywords_title_weighted(self):
  r=generate_keywords("Montage vidéo facile","le montage vidéo avec des sous titres montage")
  self.assertIn("montage",r["keywords"][:3]); self.assertNotIn("le",r["keywords"])
 def test_keywords_empty_title(self):
  with self.assertRaises(ValueError): generate_keywords(" ")
 def test_tags_caps(self):
  r=generate_tags("Quantum montage vidéo","quantum montage vidéo quantum",limit=3,max_chars=30)
  self.assertLessEqual(len(r["tags"]),3); self.assertTrue(all(h.startswith("#") and " " not in h for h in r["hashtags"]))
 def test_chapters_youtube_rules(self):
  r=generate_chapters([{"at_s":65,"title":"Suite"},{"at_s":5,"title":"Intro"},{"at_s":70,"title":"Trop proche"},{"at_s":130,"title":"Fin"}],200)
  self.assertTrue(r["youtube_valid"]); self.assertTrue(r["description_block"].startswith("0:00"))
  self.assertEqual([c["timecode"] for c in r["chapters"]],["0:00","1:05","2:10"])
 def test_chapters_out_of_range(self):
  with self.assertRaises(ValueError): generate_chapters([{"at_s":0,"title":"A"}],0)
 def test_thumbnail_plan_and_edit(self):
  p=plan_thumbnail("asset-123","shorts","Montage facile",2.5)
  self.assertEqual((p["width"],p["height"],p["rendered"]),(1080,1920,False))
  e=edit_thumbnail(p,headline="Nouveau titre",crop=[0,0,0.5,1],brightness=0.2)
  self.assertEqual(e["headline"],"NOUVEAU TITRE"); self.assertEqual(e["crop"],[0,0,0.5,1])
 def test_thumbnail_rejects_path_and_long_text(self):
  with self.assertRaises(ValueError): plan_thumbnail("../x.png")
  with self.assertRaises(ValueError): plan_thumbnail("asset-123",headline="un deux trois quatre cinq six sept")
 def test_preview_issues(self):
  r=preview_publication("Titre","desc","youtube")
  self.assertIn("miniature_absente",r["issues"]); self.assertFalse(r["ready_for_approval"])
  ok=preview_publication("Titre","desc","youtube",thumbnail={"asset_id":"a-123"})
  self.assertTrue(ok["ready_for_approval"])
 def test_schedule_future_tz_approval(self):
  s=schedule_publication("asset-123","youtube","2026-12-24T13:00:00+01:00",NOW)
  self.assertEqual(s["publish_at_utc"],"2026-12-24T12:00:00+00:00"); self.assertEqual(s["status"],"awaiting_approval")
  with self.assertRaises(ValueError): schedule_publication("asset-123","youtube","2026-12-20T13:00:00+01:00",NOW)
  with self.assertRaises(ValueError): schedule_publication("asset-123","youtube","2026-12-24T13:00:00",NOW)
 def test_calendar_conflict_and_queue(self):
  a=schedule_publication("asset-111","youtube","2026-12-24T13:00:00+01:00",NOW,approved=True)
  b=schedule_publication("asset-222","youtube","2026-12-24T13:00:00+01:00",NOW,approved=True)
  cal=editorial_calendar([b,a]); self.assertEqual(cal["count"],2); self.assertEqual(len(cal["conflicts"]),1)
  q=publication_queue([a,b],"2026-12-25T00:00:00+01:00")
  self.assertEqual(len(q["due"]),2); self.assertFalse(q["auto_publish"])
if __name__=="__main__": unittest.main()
