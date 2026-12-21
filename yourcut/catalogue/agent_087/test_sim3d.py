import unittest
from yourcut.catalogue.agent_087.sim3d import (
    AABB, SpecError, aabb_collisions, camera_track_quality,
    caption_safe_zone_ok, diagnose, validate_compositing,
    validate_projection, validate_scene_import, validate_sim)


class Sim3dTests(unittest.TestCase):
    def test_sim_bounds_and_stability_risk(self):
        self.assertEqual(validate_sim(757, frames=48)["kind"], "cloth_sim")
        self.assertEqual(validate_sim(758, frames=48, stiffness=0.99,
                                      substeps=2)["stability_risk"], "eleve")
        for kw in (dict(frames=0), dict(frames=48, particles=10**9),
                   dict(frames=48, stiffness=2)):
            with self.assertRaises(SpecError):
                validate_sim(759, **kw)

    def test_aabb_collisions(self):
        boxes = [AABB((0, 0, 0), (1, 1, 1)), AABB((1, 0, 0), (2, 1, 1)),
                 AABB((5, 5, 5), (6, 6, 6))]
        self.assertEqual(aabb_collisions(boxes), [(0, 1)])
        with self.assertRaises(SpecError):
            AABB((2, 0, 0), (1, 1, 1))

    def test_camera_track_quality(self):
        self.assertEqual(camera_track_quality([0.4, 0.6, 0.5], 0.9)["verdict"], "accepte")
        self.assertEqual(camera_track_quality([9, 10], 0.2)["verdict"], "rejete")
        with self.assertRaises(SpecError):
            camera_track_quality([], 0.9)

    def test_projection(self):
        ok = validate_projection(763, uv=[(0, 0), (1, 0), (1, 1), (0, 1)])
        self.assertEqual(ok["kind"], "video_projection")
        with self.assertRaises(SpecError):  # degenerate UV
            validate_projection(762, uv=[(0, 0)] * 4)

    def test_compositing_requires_alpha_declaration(self):
        self.assertEqual(validate_compositing(
            [{"name": "fond", "alpha": "none"},
             {"name": "titre3d", "alpha": "premultiplied"}])["count"], 2)
        with self.assertRaises(SpecError):
            validate_compositing([{"name": "x"}])

    def test_scene_import_safety(self):
        self.assertEqual(validate_scene_import("scene.glb", size_bytes=10)["ext"], ".glb")
        for bad in ("../scene.glb", "scene.blend", "a/b.obj", "scene.py"):
            with self.assertRaises(SpecError):
                validate_scene_import(bad, size_bytes=10)
        with self.assertRaises(SpecError):
            validate_scene_import("scene.fbx", size_bytes=10, has_scripts=True)

    def test_caption_safe_zone(self):
        self.assertTrue(caption_safe_zone_ok((0.1, 0.1, 0.5, 0.4))["ok"])
        self.assertFalse(caption_safe_zone_ok((0.1, 0.6, 0.5, 0.8))["ok"])
        self.assertTrue(caption_safe_zone_ok((0.1, 0.6, 0.5, 0.8))["covers_caption_band"])

    def test_diagnose_root_cause_order(self):
        d = diagnose("sim_explose")
        self.assertIn("substeps", d["hypotheses_ordre_test"][0])
        with self.assertRaises(SpecError):
            diagnose("inconnu")


if __name__ == "__main__":
    unittest.main()
