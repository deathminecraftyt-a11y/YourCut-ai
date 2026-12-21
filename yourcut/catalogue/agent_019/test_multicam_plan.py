import unittest

from .multicam_plan import (Marker, edit_angle, flatten_compound, make_group,
                           plan_angle_cuts, plan_multicam, preview_grid,
                           validate_markers, waveform_offset)


class Agent019Tests(unittest.TestCase):
    def test_waveform_offset(self):
        ref = [0, 1, 0, 3, 0, 1, 5, 0, 2, 0, 4, 1]
        target = [0, 0, 0] + ref  # same content 3 samples later
        r = waveform_offset(ref, target)
        self.assertEqual(r["lag_samples"], 3)
        self.assertEqual(r["shift_samples"], -3)
        self.assertTrue(r["reliable"])

    def test_multicam_and_cuts(self):
        plan = plan_multicam(["cam_a", "cam_b"], [10, 4])
        self.assertEqual([a["start_frame"] for a in plan["angles"]], [6, 0])
        segs = plan_angle_cuts(100, 2, [(40, 1), (70, 0)])
        self.assertEqual([(s["start_frame"], s["end_frame"], s["angle"])
                          for s in segs], [(0, 40, 0), (40, 70, 1), (70, 100, 0)])
        with self.assertRaises(ValueError):
            plan_angle_cuts(100, 2, [(40, 0)])  # same angle
        with self.assertRaises(ValueError):
            plan_multicam(["../etc/passwd", "cam_b"], [0, 0])

    def test_grid_and_edit_angle(self):
        g = preview_grid(20)
        self.assertEqual(g["layout"], "4x4")
        self.assertEqual(g["pages"], [list(range(16)), [16, 17, 18, 19]])
        angles = [{"name": "A", "enabled": True}, {"name": "B", "enabled": True}]
        self.assertEqual(edit_angle(angles, 1, name="Wide")[1]["name"], "Wide")
        with self.assertRaises(ValueError):
            edit_angle([{"enabled": False}, {"enabled": True}], 1, enabled=False)

    def test_group_compound_markers(self):
        self.assertEqual(make_group(["c1", "c2"])["clip_ids"], ["c1", "c2"])
        children = {"comp": ["c1", "inner"], "inner": ["c2", "c3"]}
        self.assertEqual(flatten_compound("comp", children), ["c1", "c2", "c3"])
        with self.assertRaises(ValueError):
            flatten_compound("a", {"a": ["b"], "b": ["a"]})
        ms = validate_markers([Marker(50, "Chap", "chapter"), Marker(10, "In")], 100)
        self.assertEqual([m["frame"] for m in ms], [10, 50])
        with self.assertRaises(ValueError):
            validate_markers([Marker(100, "Out")], 100)


if __name__ == "__main__":
    unittest.main()
