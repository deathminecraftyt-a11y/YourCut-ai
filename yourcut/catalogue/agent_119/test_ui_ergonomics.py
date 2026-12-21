import unittest
from .ui_ergonomics import *
class T(unittest.TestCase):
    def test_shortcut(self):
        r=ShortcutRegistry(); self.assertEqual(r.register("edit.cut",["ctrl","x"]),"Ctrl+X")
        self.assertEqual(format_shortcut(["meta","s"],"mac"),"Cmd+S")
        with self.assertRaises(ValueError): r.register("edit.copy",["ctrl","x"])
    def test_tooltip(self):
        t=TooltipRegistry(); t.set("btn.cut"," Couper  la selection ")
        self.assertEqual(t.get("btn.cut"),"Couper la selection"); self.assertEqual(t.missing(["btn.cut","btn.x"]),["btn.x"])
        with self.assertRaises(ValueError): t.set("a","x"*200)
    def test_guide(self):
        g=Guide("intro",[{"id":"s1","title":"Importer"},{"id":"s2","title":"Exporter"}])
        self.assertEqual(g.current()["id"],"s1"); g.advance(); self.assertEqual(g.progress()["step"],2)
        self.assertIsNone(g.advance()); self.assertTrue(g.done); g.back(); self.assertFalse(g.done)
    def test_onboarding(self):
        o=Onboarding(); o.choose_account("local"); o.complete_first_project(); self.assertTrue(o.state()["done"])
        with self.assertRaises(ValueError): Onboarding().choose_account("motdepasse")
    def test_recent_fav_panels_zoom(self):
        r=RecentProjects(limit=2); r.touch("p1",1); r.touch("p2",2); r.touch("p1",3); r.touch("p3",4)
        self.assertEqual([x["project_id"] for x in r.list()],["p3","p1"])
        f=Favorites(); self.assertTrue(f.toggle("asset:1")); self.assertFalse(f.toggle("asset:1"))
        p=CollapsiblePanels({"inspector":True}); self.assertFalse(p.toggle("inspector"))
        self.assertEqual(clamp_ui_zoom(9),2.0); self.assertEqual(clamp_ui_zoom(0.1),0.75); self.assertEqual(clamp_ui_zoom(1.25),1.25)
if __name__=="__main__": unittest.main()
