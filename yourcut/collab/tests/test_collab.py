import tempfile,unittest,zipfile
from pathlib import Path
from yourcut.collab import import_shared_bundle,CollabError
class T(unittest.TestCase):
 def make(self,entries):
  d=tempfile.TemporaryDirectory(); p=Path(d.name)/"x.zip"
  with zipfile.ZipFile(p,"w",zipfile.ZIP_DEFLATED) as z:
   for n,c in entries: z.writestr(n,c)
  return d,p,Path(d.name)/"q"
 def test_ok(self):
  d,p,q=self.make([("proj.yourcut/yourcut.json","{}")]); r=import_shared_bundle(p,q); self.assertEqual(len(r["files"]),1); d.cleanup()
 def test_traversal(self):
  d,p,q=self.make([("../evil","x")])
  with self.assertRaises(CollabError): import_shared_bundle(p,q)
  d.cleanup()
 def test_bomb_ratio(self):
  d,p,q=self.make([("big.bin","0"*2000000)])
  with self.assertRaises(CollabError): import_shared_bundle(p,q)
  d.cleanup()
if __name__=="__main__": unittest.main()
