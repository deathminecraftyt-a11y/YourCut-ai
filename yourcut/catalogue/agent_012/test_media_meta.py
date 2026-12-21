import unittest
from .media_meta import MediaLibrary, frame_step
class T(unittest.TestCase):
    def setUp(self):
        self.lib=MediaLibrary()
        self.lib.register("a1","video","Plage"); self.lib.register("a2","audio","Voix")
    def test_collections_tags_fav_note_rating(self):
        self.lib.add_to_collection("a1","Voyage"); self.lib.set_tags("a1",[" Mer ","mer"])
        self.lib.set_favorite("a1",True); self.lib.set_note("a1"," garder ")
        d=self.lib.set_rating("a1",5)
        self.assertEqual(d["collections"],["Voyage"]); self.assertEqual(d["tags"],["mer"])
        self.assertTrue(d["favorite"]); self.assertEqual(d["note"],"garder"); self.assertEqual(d["rating"],5)
        with self.assertRaises(ValueError): self.lib.set_rating("a1",6)
        with self.assertRaises(ValueError): self.lib.set_favorite("a1","oui")
        with self.assertRaises(ValueError): self.lib.add_to_collection("../etc","x")
    def test_custom_sort_and_combined_filter(self):
        self.lib.add_to_collection("a1","Voyage"); self.lib.add_to_collection("a2","Voyage")
        self.lib.set_rating("a1",5); self.lib.set_rating("a2",2); self.lib.set_favorite("a2",True)
        self.lib.set_custom_order(["a2","a1"])
        self.assertEqual([d["asset_id"] for d in self.lib.sort(["a1","a2"])],["a2","a1"])
        self.assertEqual([d["asset_id"] for d in self.lib.sort(["a1","a2"],"rating_desc")],["a1","a2"])
        got=self.lib.filter(collection="Voyage",min_rating=3)
        self.assertEqual([d["asset_id"] for d in got],["a1"])
        self.assertEqual(self.lib.filter(collection="Voyage",favorite=True,min_rating=3),[])
    def test_frame_step(self):
        self.assertAlmostEqual(frame_step(fps_num=30000,fps_den=1001,frame_index=29)["at_s"],30*1001/30000)
        with self.assertRaises(ValueError): frame_step(fps_num=25,frame_index=0,step=-1)
        with self.assertRaises(ValueError): frame_step(fps_num=25,frame_index=9,total_frames=10)
if __name__=="__main__": unittest.main()
