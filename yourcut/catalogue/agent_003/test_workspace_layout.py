import unittest
from yourcut.catalogue.agent_003.workspace_layout import WorkspaceLayout, Panel, preset
class T(unittest.TestCase):
    def test_resize_clamped(self):
        l=preset("professional"); p=l.resize("timeline",99999,10)
        self.assertEqual((p.width,p.height),(3840,120))
    def test_detach_and_dock(self):
        l=preset("professional"); l.detach("scopes")
        self.assertTrue(l._get("scopes").detached); l.dock("scopes")
        self.assertFalse(l._get("scopes").detached)
    def test_last_docked_refused(self):
        l=WorkspaceLayout(panels=[Panel("program")])
        with self.assertRaises(ValueError): l.detach("program")
    def test_modes(self):
        self.assertEqual([p.panel_id for p in preset("fullscreen").panels if p.visible],["program"])
        self.assertEqual({p.panel_id for p in preset("cinema").panels if p.visible},{"program","timeline"})
        self.assertTrue(all(p.width<=420 for p in preset("compact").panels))
        self.assertTrue(all(p.visible for p in preset("professional").panels))
    def test_roundtrip_and_unknown(self):
        l=preset("compact"); self.assertEqual(WorkspaceLayout.from_dict(l.to_dict()).to_dict(),l.to_dict())
        with self.assertRaises(ValueError): Panel("shell")
        with self.assertRaises(ValueError): preset("ultra")
if __name__=="__main__": unittest.main()
