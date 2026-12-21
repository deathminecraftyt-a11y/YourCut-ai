import unittest

from .audio_cleanup_plan import (breath_reduction_plan, dialogue_cleanup_plan,
                                normalization_plan, resonance_notch_plan,
                                time_stretch_plan)


class TestAgent060(unittest.TestCase):
    def test_stretch_decomposition(self):
        p = time_stretch_plan("asset1", 4.0)
        self.assertTrue(all(0.5 <= s["tempo"] <= 2.0 for s in p["stages"]))
        prod = 1.0
        for s in p["stages"]:
            prod *= s["tempo"]
        self.assertAlmostEqual(prod, 4.0)
        self.assertEqual(time_stretch_plan("a", 0.25)["duration_factor"], 4.0)

    def test_dialogue_chain_order(self):
        names = [s["filter"] for s in dialogue_cleanup_plan("v1", leveler=True)["stages"]]
        self.assertEqual(names, ["highpass", "bandreject", "bandreject",
                                 "bandreject", "adeclick", "afftdn",
                                 "alimiter", "static_leveler"])

    def test_breath_and_resonance(self):
        self.assertEqual(breath_reduction_plan("v1")["stages"][0]["filter"], "agate")
        p = resonance_notch_plan("v1", [320, 320, 850, 2400], max_notches=2)
        self.assertEqual([s["hz"] for s in p["stages"]], [320.0, 850.0])

    def test_normalization_cap(self):
        p = normalization_plan("v1", -23.0, -14.0, -1.0, measured_tp_dbtp=-3.0)
        self.assertEqual(p["gain_db"], 2.0)
        self.assertTrue(p["capped_by_true_peak"])
        self.assertEqual(normalization_plan("v1", -20.0)["gain_db"], 6.0)

    def test_validation(self):
        for bad in (lambda: time_stretch_plan("../etc", 1.0),
                    lambda: time_stretch_plan("a", 99),
                    lambda: dialogue_cleanup_plan("a", declick="oui"),
                    lambda: resonance_notch_plan("a", []),
                    lambda: normalization_plan("a", float("nan"))):
            with self.assertRaises(ValueError):
                bad()


if __name__ == "__main__":
    unittest.main()
