"""Tests agent 136 (ids 1189-1196). Lancer depuis la racine du dépôt :
python3 -m unittest yourcut.catalogue.agent_136.test_immersive"""
import unittest
from yourcut.catalogue.agent_136.immersive import (
    validate_equirect, plan_vr_export, preview_plan,
    convert_projection_plan, correction_plan, spatial_metadata,
    build_catalogue_index, search_catalogue)


class TestImmersive(unittest.TestCase):
    def test_equirect(self):
        self.assertTrue(validate_equirect(3840, 1920)["ok"])
        self.assertFalse(validate_equirect(1920, 1080)["ok"])
        self.assertTrue(validate_equirect(3840, 3840, "stereo_tb")["ok"])
        with self.assertRaises(ValueError):
            validate_equirect(3840, 1920, "??")

    def test_export_and_preview(self):
        p = plan_vr_export("youtube360", 3840, 1920, 30, spatial_audio=True)
        self.assertTrue(p["ready"] and p["spatial_audio"])
        self.assertFalse(plan_vr_export("quest", 1920, 1080, 24)["ready"])
        self.assertEqual(preview_plan(True)["mode"], "headset")
        flat = preview_plan(False)
        self.assertEqual(flat["mode"], "flat_drag")
        self.assertIn("Aucun casque", flat["message_fr"])

    def test_convert_correction_metadata(self):
        c = convert_projection_plan("equirect", "cubemap", 3072, 2048, True)
        self.assertEqual(c["ffmpeg_filter"], "v360=equirect:cubemap:w=3072:h=2048")
        self.assertEqual(c["audio"], "ambisonic_preserved")
        with self.assertRaises(ValueError):
            convert_projection_plan("flat", "equirect", 3840, 1920)
        self.assertEqual(correction_plan(yaw_deg=370)["yaw_deg"], 10)
        self.assertIsNotNone(correction_plan(roll_deg=45)["warning"])
        m = spatial_metadata("stereo_tb", 20)
        self.assertEqual(m["fields"]["GSpherical:StereoMode"], "top-bottom")
        self.assertIn("equirectangular", m["xml"])

    def test_catalogue(self):
        idx = build_catalogue_index([
            {"hash": "a", "name": "Plage 360.mp4", "kind": "video",
             "tags": ["VR"], "project": "p1"},
            {"hash": "a", "name": "Plage 360.mp4", "kind": "video",
             "tags": ["mer"], "project": "p2"},
            {"hash": "b", "name": "Musique.wav", "kind": "audio", "tags": []}])
        self.assertEqual((idx["count"], idx["duplicates_merged"]), (2, 1))
        self.assertEqual(idx["items"][1]["projects"], ["p1", "p2"])
        self.assertEqual(len(search_catalogue(idx, "plage", tag="vr")), 1)
        self.assertEqual(len(search_catalogue(idx, kind="audio")), 1)
        with self.assertRaises(ValueError):
            build_catalogue_index([{"name": "x"}])


if __name__ == "__main__":
    unittest.main()
