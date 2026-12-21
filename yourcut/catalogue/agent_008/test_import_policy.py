import unittest

from yourcut.catalogue.agent_008.import_policy import (
    classify_import, validate_import_url)


class TestImportPolicy(unittest.TestCase):
    def test_preset_local_ok(self):
        d = classify_import(family="effect_preset", source="local_picker",
                            filename="glow.json")
        self.assertTrue(d.allowed); self.assertEqual(d.route, "core_asset")

    def test_plugin_binaire_refuse(self):
        for name in ("fx.vst3", "fx.dll", "pack.zip", "t.mogrt"):
            d = classify_import(family="effect_preset", source="local_picker",
                                filename=name)
            self.assertFalse(d.allowed, name)

    def test_transition_et_template_json(self):
        for fam in ("transition", "graphic_template"):
            self.assertTrue(classify_import(
                family=fam, source="external_disk", filename="x.json").allowed)

    def test_3d_moteur_separe(self):
        d = classify_import(family="model_3d", source="local_picker",
                            filename="scene.glb")
        self.assertTrue(d.allowed); self.assertEqual(d.route, "separate_engine")

    def test_telephone_camera_materiel(self):
        for src in ("phone", "camera"):
            d = classify_import(family="media", source=src, filename="a.mp4")
            self.assertEqual(d.route, "hardware")

    def test_cloud_compte(self):
        d = classify_import(family="media", source="cloud", filename="a.mp4")
        self.assertEqual(d.route, "cloud")
        self.assertEqual(d.approval, "account_consent")

    def test_url_https_ok(self):
        self.assertTrue(validate_import_url(
            "https://cdn.example.com/clip.mp4").allowed)

    def test_url_refus(self):
        for url in ("http://example.com/a.mp4",
                    "https://user:pw@example.com/a.mp4",
                    "https://127.0.0.1/a.mp4",
                    "https://localhost/a.mp4",
                    "https://example.com:8443/a.mp4",
                    "https://example.com/pack.zip"):
            self.assertFalse(validate_import_url(url).allowed, url)

    def test_asset_id_forge_refuse(self):
        d = classify_import(family="media", source="local_picker",
                            filename="a.mp4", asset_id="../../etc/passwd")
        self.assertFalse(d.allowed)

    def test_source_inconnue_refusee(self):
        self.assertFalse(classify_import(
            family="media", source="shell", filename="a.mp4").allowed)


if __name__ == "__main__":
    unittest.main()
