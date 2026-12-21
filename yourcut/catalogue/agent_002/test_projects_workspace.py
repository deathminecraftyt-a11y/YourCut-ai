import unittest
from yourcut.catalogue.agent_002.projects_workspace import *
class T(unittest.TestCase):
 def test_templates_and_custom(self):
  self.assertEqual(template_project("short_vertical","A")["height"],1920)
  self.assertEqual(validate_custom_project(" X ",1280,720,24)["aspect"],1.7778)
  with self.assertRaises(ValueError): validate_custom_project("x",0,720,24)
 def test_delete_needs_snapshot_and_approval(self):
  with self.assertRaises(ValueError): plan_archive_or_delete("yc_1","delete")
  p=plan_archive_or_delete("yc_1","delete",snapshot_id="snap_1")
  self.assertTrue(p["requires_approval"] and not p["reversible"])
  self.assertTrue(plan_archive_or_delete("yc_1","archive")["reversible"])
 def test_import_export(self):
  self.assertTrue(validate_import_manifest({"format":"yourcut.project","schema_version":1,"asset_ids":["a_1"]})["requires_quarantine"])
  with self.assertRaises(ValueError): validate_import_manifest({"format":"x"})
  self.assertEqual(plan_export("yc_1")["output"],"asset_id")
 def test_multi_and_workspace(self):
  self.assertEqual(open_projects(["yc_1","yc_2"])["count"],2)
  with self.assertRaises(ValueError): open_projects(["yc_1","yc_1"])
  self.assertEqual(len(plan_windows(["yc_1","yc_2"])["windows"]),2)
  w=resolve_workspace("montage",panels=["preview","timeline"])
  self.assertTrue(w["customized"])
  with self.assertRaises(ValueError): resolve_workspace("montage",panels=["shell"])
if __name__=="__main__": unittest.main()
