import unittest
from yourcut.catalogue.agent_148.integrations import (
    INTEGRATIONS, assess_integration, validate_handoff)

class TestCatalogue(unittest.TestCase):
    def test_nine_features_ids_1294_1302(self):
        self.assertEqual(sorted(e["id"] for e in INTEGRATIONS.values()), list(range(1294, 1303)))
    def test_only_blender_proven_and_separate(self):
        proven = [a for a, e in INTEGRATIONS.items() if e["proven_in_app"]]
        self.assertEqual(proven, ["blender"])
        self.assertEqual(assess_integration("blender")["status"], "moteur_separe")
    def test_proprietary_never_announceable(self):
        for a in ("audition", "pro_tools", "logic_pro", "cinema_4d", "unreal", "fusion", "fairlight"):
            self.assertFalse(assess_integration(a)["announceable_as_compatible"], a)
    def test_unknown_app_fail_closed(self):
        with self.assertRaises(ValueError): assess_integration("premiere")
    def test_aaf_route_rejected_no_invention(self):
        with self.assertRaises(ValueError): validate_handoff("pro_tools", "aaf")
    def test_edl_requires_loss_report(self):
        with self.assertRaises(ValueError): validate_handoff("fairlight", "edl")
        self.assertEqual(validate_handoff("fairlight", "edl", loss_report_shown=True)["route"], "edl")
    def test_wav_stems_48k_only(self):
        with self.assertRaises(ValueError): validate_handoff("audition", "wav_stems", sample_rate_hz=44100)
        self.assertTrue(validate_handoff("logic_pro", "wav_stems"))
    def test_blender_template_allowlist(self):
        with self.assertRaises(ValueError): validate_handoff("blender", "bpy_template_allowlist", template="script_libre")
        self.assertTrue(validate_handoff("blender", "bpy_template_allowlist", template="title-3d-alpha"))
    def test_cinema4d_unreal_no_route_yet(self):
        for a in ("cinema_4d", "unreal"):
            self.assertEqual(assess_integration(a)["status"], "a_creer")
            with self.assertRaises(ValueError): validate_handoff(a, "otio")
    def test_handoff_non_destructive_approval(self):
        r = validate_handoff("fusion", "otio")
        self.assertEqual(r["approval"], "approbation_explicite")
        self.assertIn("inchangée", r["undo"])

if __name__ == "__main__":
    unittest.main()
