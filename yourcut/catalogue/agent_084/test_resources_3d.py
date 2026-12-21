import unittest
from yourcut.catalogue.agent_084.resources_3d import *
A=Resource("asset_aaaaaaaa","Foret","image","CC-BY-4.0","Alice",("nature",))
B=Resource("asset_bbbbbbbb","Mer","video","CC0-1.0","Bob",("eau",))
C=Resource("asset_cccccccc","X","audio","inconnue")
class T(unittest.TestCase):
    def test_licence(self):
        r=licence_report([A,B,C]); self.assertEqual(r["counts"]["CC-BY-4.0"],1)
        self.assertIn({"asset_id":C.asset_id,"code":"licence_inconnue"},r["alerts"])
    def test_attribution(self): self.assertEqual(attribution_lines([A,A,B])[0],"Foret — Alice (CC-BY-4.0)")
    def test_search(self):
        self.assertEqual([r.asset_id for r in search_resources([A,B],query="NAT")],[A.asset_id])
        self.assertEqual(search_resources([A,B],kind="video"),[B])
    def test_preview(self):
        self.assertTrue(preview_descriptor(B)["needs_engine_render"])
        with self.assertRaises(ValueError): preview_descriptor(B,123)
    def test_collections(self):
        c=Collections(); self.assertTrue(c.toggle_favorite(A.asset_id)); self.assertFalse(c.toggle_favorite(A.asset_id))
        self.assertEqual(c.add_to("Intro",A.asset_id),[A.asset_id])
        with self.assertRaises(ValueError): c.toggle_favorite("../etc/passwd")
    def test_sniff(self):
        self.assertEqual(sniff_model3d(b"glTF\x02\x00"),"glb"); self.assertEqual(sniff_model3d(b"v 0 0 0"),"obj")
        with self.assertRaises(ValueError): sniff_model3d(b"MZ...")
    def test_rotate_place(self):
        self.assertEqual(rotate_xyz((1,0,0),rz_deg=90),(0.0,1.0,0.0))
        self.assertEqual(place((1,2,3),(10,0,0),2),(12.0,4.0,6.0))
        with self.assertRaises(ValueError): rotate_xyz((0,0,0),rx_deg=float("inf"))
if __name__=="__main__": unittest.main()
