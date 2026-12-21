"""Tests agent 086 (749-756) + critic-loop adversarial pass."""
import math
import unittest

from .anim3d import (validate_camera_animation, validate_character_animation,
                    validate_object_animation, validate_particles,
                    validate_rig, validate_simulation)

CAM = {"camera_id": "cam1", "fps": 30, "duration_s": 4,
       "keyframes": [{"time_s": 0, "position": [0, 0, 11], "focal_mm": 35},
                     {"time_s": 4, "position": [4, 0, 11], "focal_mm": 50}]}
OBJ = {"object_id": "cube", "duration_s": 2,
       "keyframes": [{"time_s": 0, "easing": "smoothstep"},
                     {"time_s": 2, "position": [2, 0, 0], "rotation_deg": [0, 90, 0]}]}
RIG = {"asset_id": "hero", "bones": [
    {"name": "root", "parent": None, "head": [0, 0, 0], "tail": [0, 1, 0]},
    {"name": "arm", "parent": "root", "head": [0, 1, 0], "tail": [1, 1, 0]}],
    "vertex_weights": [{"root": 0.25, "arm": 0.75}]}


class TestAnim(unittest.TestCase):
    def test_749_camera_sample_mid(self):
        r = validate_camera_animation(CAM)
        self.assertEqual(r["frames"], 120)
        self.assertEqual(r["sample_mid"]["position"], [2.0, 0.0, 11.0])
        self.assertEqual(r["sample_mid"]["focal_mm"], 42.5)

    def test_749_camera_on_target_rejected(self):
        bad = {**CAM, "keyframes": [{"time_s": 0, "position": [0, 0, 0],
                                     "look_at": [0, 0, 0]}]}
        with self.assertRaises(ValueError):
            validate_camera_animation(bad)

    def test_750_object_smoothstep_mid_is_half(self):
        r = validate_object_animation(OBJ)
        self.assertEqual(r["sample_mid"]["position"], [1.0, 0.0, 0.0])
        self.assertEqual(r["sample_mid"]["rotation_deg"], [0.0, 45.0, 0.0])

    def test_751_character_loop_and_pingpong(self):
        base = {"asset_id": "hero", "clip_id": "walk", "clip_duration_s": 2,
                "duration_s": 5, "joint_count": 65}
        self.assertEqual(validate_character_animation(
            {**base, "loop_mode": "loop"})["clip_time_at_end_s"], 1.0)
        self.assertEqual(validate_character_animation(
            {**base, "loop_mode": "ping_pong"})["clip_time_at_end_s"], 1.0)
        self.assertEqual(validate_character_animation(base)["clip_time_at_end_s"], 2.0)

    def test_752_rig_ok(self):
        r = validate_rig(RIG)
        self.assertEqual((r["bone_count"], r["root"]), (2, "root"))

    def test_753_particles_deterministic_and_capped(self):
        p = {"emitter_id": "sparks", "duration_s": 3, "birth_rate_per_s": 100,
             "lifetime_s": 2, "seed": 42, "velocity_spread": 0.5}
        a, b = validate_particles(p), validate_particles(p)
        self.assertEqual(a, b)
        self.assertEqual(a["alive_estimate"], 200)
        with self.assertRaises(ValueError):  # explosion cap
            validate_particles({**p, "birth_rate_per_s": 100000, "lifetime_s": 600})

    def test_754_755_756_sim_plans(self):
        for kind, extra in (("fluid", "viscosity"), ("smoke", "buoyancy"),
                            ("fire", "temperature_k")):
            r = validate_simulation({"domain_id": "d1", "duration_s": 2, "fps": 24,
                                     "resolution": [64, 64, 64], "substeps": 4}, kind)
            self.assertEqual(r["voxels"], 262144)
            self.assertEqual(r["total_steps"], 192)
            self.assertIn(extra, r)

    # --- critic-loop adversarial ---
    def test_adversarial(self):
        with self.assertRaises(ValueError):  # duplicate keyframe time
            validate_object_animation({**OBJ, "keyframes": [
                {"time_s": 1}, {"time_s": 1}]})
        with self.assertRaises(ValueError):  # NaN / bool-as-number
            validate_camera_animation({**CAM, "duration_s": math.nan})
        with self.assertRaises(ValueError):
            validate_particles({"emitter_id": "e", "duration_s": True,
                                "birth_rate_per_s": 1})
        with self.assertRaises(ValueError):  # path injection via id
            validate_character_animation({"asset_id": "../etc/passwd",
                                          "clip_id": "c", "clip_duration_s": 1,
                                          "duration_s": 1, "joint_count": 1})
        with self.assertRaises(ValueError):  # rig cycle (no root)
            validate_rig({"asset_id": "x", "bones": [
                {"name": "a", "parent": "b", "head": [0, 0, 0], "tail": [0, 1, 0]},
                {"name": "b", "parent": "a", "head": [0, 0, 0], "tail": [0, 1, 0]}]})
        with self.assertRaises(ValueError):  # weights != 1
            validate_rig({**RIG, "vertex_weights": [{"root": 0.5}]})
        with self.assertRaises(ValueError):  # unknown field (free-code smuggling)
            validate_object_animation({**OBJ, "keyframes": [
                {"time_s": 0, "script": "rm -rf"}]})
        with self.assertRaises(ValueError):  # voxel explosion
            validate_simulation({"domain_id": "d", "duration_s": 1,
                                 "resolution": [257, 8, 8]}, "fluid")
        with self.assertRaises(ValueError):  # zero scale
            validate_object_animation({**OBJ, "keyframes": [
                {"time_s": 0, "scale": [0, 1, 1]}]})


if __name__ == "__main__":
    unittest.main()
