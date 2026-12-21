import unittest
from yourcut.catalogue.agent_005.core import *
AID="asset_"+"a"*32; SHA="b"*64
class T(unittest.TestCase):
    def test_metadata(self):
        self.assertEqual(normalize_metadata({"title":"X","tags":["a"]})["title"],"X")
        with self.assertRaises(ValueError): normalize_metadata({"path":"/etc/passwd"})
        with self.assertRaises(ValueError): normalize_metadata({"title":"https://x"})
    def test_notes(self):
        n=ProductionNotes(); n.add("n1","p1","hello",at_ms=10); n.add("n2","p1","pin",pinned=True)
        self.assertEqual([x["note_id"] for x in n.list("p1")],["n2","n1"])
        self.assertTrue(n.remove("n1","p1"))
        with self.assertRaises(ValueError): n.remove("n2","other")
    def test_changelog(self):
        self.assertEqual(changelog([{"revision":1,"label":"a","operations":[1,2]}])[0]["operations"],2)
    def test_template(self):
        t={"template_id":"t1","name":"Short","width":1080,"height":1920,
           "tracks":[{"track_id":"v1","kind":"video"},{"track_id":"a1","kind":"audio"}]}
        s=instantiate_sequence(t,"seq1"); self.assertEqual(s["from_template"],"t1")
        self.assertEqual(validate_sequence_template(t)["style"]["accent_light"],"#1D4ED8")
    def test_settings_roundtrip(self):
        s={"width":1920,"height":1080,"language":"fr","theme":"dark"}
        self.assertEqual(import_settings(export_settings(s)),s)
        with self.assertRaises(ValueError): export_settings({"shell":"x"})
    def test_import_kinds(self):
        for k in ("video","image","audio"):
            self.assertEqual(plan_import("p1",AID,k,SHA,100)["kind"],k)
        with self.assertRaises(ValueError): plan_import("p1","/tmp/x.mp4","video",SHA)
        with self.assertRaises(ValueError): plan_import("p1",AID,"video",SHA,10**12)
    def test_batch_dedup(self):
        items=[{"asset_id":AID,"kind":"video","sha256":SHA},
               {"asset_id":"asset_"+"c"*32,"kind":"video","sha256":SHA},
               {"asset_id":"asset_"+"d"*32,"kind":"video","sha256":"e"*64}]
        r=plan_batch_import("p1",items); self.assertEqual((r["count"],r["duplicates_removed"]),(2,1))
if __name__=="__main__": unittest.main()
