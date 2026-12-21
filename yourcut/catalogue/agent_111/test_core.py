import unittest
from .core import ProjectPermissions, perf_plan


class TestPermissions(unittest.TestCase):
    def test_rbac(self):
        p = ProjectPermissions("proj1", "alice")
        p.set_role("alice", "bob", "editor")
        p.set_role("alice", "carol", "viewer")
        self.assertTrue(p.can("bob", "timeline.edit"))
        self.assertFalse(p.can("bob", "members.manage"))
        self.assertTrue(p.can("carol", "project.view"))
        self.assertFalse(p.can("carol", "comment.write"))
        self.assertFalse(p.can("mallory", "project.view"))

    def test_guards(self):
        p = ProjectPermissions("proj1", "alice")
        with self.assertRaises(PermissionError):
            p.set_role("bob", "bob", "editor")
        with self.assertRaises(ValueError):
            p.set_role("alice", "alice", "viewer")
        with self.assertRaises(ValueError):
            p.remove("alice", "alice")
        with self.assertRaises(ValueError):
            p.can("alice", "shell.run")


class TestPerfPlan(unittest.TestCase):
    def test_bounds_and_fallback(self):
        plan = perf_plan(cpu_cores=16, ram_mb=16384)
        self.assertLessEqual(plan["workers"], 8)
        self.assertEqual(plan["frame_cache_mb"], 4096)
        self.assertIsNone(plan["gpu_encode_route"])
        self.assertEqual(plan["fallback"], "software")

    def test_gpu_routes_and_small_machine(self):
        plan = perf_plan(cpu_cores=2, ram_mb=2048, gpu_encoders=["hevc_nvenc"],
                         gpu_decoders=["h264_cuvid"], prefer="speed")
        self.assertEqual(plan["gpu_encode_route"], ["hevc_nvenc"])
        self.assertEqual(plan["cpu_encoder_preset"], "veryfast")
        self.assertGreaterEqual(plan["workers"], 1)
        with self.assertRaises(ValueError):
            perf_plan(cpu_cores=0, ram_mb=2048)


if __name__ == "__main__":
    unittest.main()
