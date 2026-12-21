import unittest
from .markers_navigation import *
class T(unittest.TestCase):
    def test_color_comment_chapter_sync(self):
        s=MarkerStore(); s.add(Marker("m1","tl1",100,color="red"))
        s.add(Marker("m2","tl1",200,kind="comment",comment="revoir"))
        s.add(Marker("m3","tl1",300,kind="chapter",name="Intro"))
        s.add(Marker("m4","tl1",250,kind="sync",asset_id="asset_1"))
        self.assertEqual([m.marker_id for m in s.chapters("tl1")],["m3"])
        self.assertEqual(s.nearest_sync("tl1",240).marker_id,"m4")
        self.assertEqual(len(s.list(color="red")),1)
        with self.assertRaises(ValueError): Marker("x","tl1",0,color="neon")
        with self.assertRaises(ValueError): Marker("x","tl1",0,kind="chapter")
    def test_in_out_step_shortcut(self):
        self.assertEqual(validate_in_out(10,40,100)["length_frames"],30)
        with self.assertRaises(ValueError): validate_in_out(40,10,100)
        self.assertEqual(step_frame(0,-1,100),0); self.assertEqual(step_frame(99,5,100),99)
        self.assertEqual(shortcut_action("ArrowRight"),1)
        with self.assertRaises(ValueError): shortcut_action("F13")
    def test_zoom_scroll(self):
        self.assertEqual(clamp_zoom(99999),1000.0)
        self.assertEqual(scroll_offset(0,10,800,100),0.0)
        self.assertEqual(scroll_offset(100,10,800,100),200.0)
        self.assertEqual(visible_range(200,10,800),(20.0,100.0))
if __name__=="__main__": unittest.main()
