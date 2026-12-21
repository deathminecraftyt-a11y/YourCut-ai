import unittest
from .graphic_library import GraphicLibrary, LibraryError
P={"contrast_ratio":7.0,"reduced_motion":True}
class T(unittest.TestCase):
    def setUp(self):
        self.lib=GraphicLibrary()
        self.lib.register("font","font_royal","Royal","asset_font1","OFL-1.1")
        self.lib.register("model3d","model_cube","Cube","asset_cube1","CC0")
        self.lib.register("character","char_nova","Nova","asset_nova1","YourCut")
        self.lib.register("animated_scene","scene_intro","Intro","asset_intro1","YourCut",P)
    def test_list_by_kind(self):
        self.assertEqual([r["id"] for r in self.lib.list("font")],["font_royal"])
        self.assertEqual(len(self.lib.list()),4)
    def test_template_create_edit_versions(self):
        self.lib.create_template("tpl_title","Titre","asset_tpl1","YourCut",P)
        r=self.lib.edit_template("tpl_title",name="Titre v2")
        self.assertEqual((r["version"],r["name"]),(2,"Titre v2"))
    def test_rejects_path_url_secret_low_contrast(self):
        for fn in (lambda:self.lib.register("font","font_x","https://evil/x","asset_x1","OFL"),
                   lambda:self.lib.register("font","font_y","Y","/home/x.ttf","OFL"),
                   lambda:self.lib.register("template","tpl_bad","B","asset_b1","L",{"contrast_ratio":2,"reduced_motion":True})):
            with self.assertRaises(LibraryError): fn()
    def test_pack_roundtrip_and_tamper(self):
        self.lib.create_template("tpl_title","Titre","asset_tpl1","YourCut",P)
        pack=self.lib.export_pack("pack_royal",["font_royal","tpl_title"])
        other=GraphicLibrary(); added=other.import_pack(pack)
        self.assertEqual(len(added),2)
        pack["items"][0]["name"]="pirate"
        with self.assertRaises(LibraryError): GraphicLibrary().import_pack(pack)
if __name__=="__main__": unittest.main()
