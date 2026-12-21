import unittest
from .logic import clamp_to_safe_area, spellcheck, validate_colour_params, auto_colour_suggestion
class T(unittest.TestCase):
    def test_clamp_moves_and_shrinks(self):
        r = clamp_to_safe_area({"x":0.9,"y":0.0,"w":0.5,"h":0.2},{"x":0.05,"y":0.08,"w":0.9,"h":0.68})
        self.assertTrue(r["changed"]); self.assertLessEqual(r["x"]+r["w"],0.95); self.assertGreaterEqual(r["y"],0.08)
    def test_clamp_inside_unchanged(self):
        self.assertFalse(clamp_to_safe_area({"x":0.1,"y":0.1,"w":0.5,"h":0.2},{"x":0.05,"y":0.08,"w":0.9,"h":0.68})["changed"])
    def test_spellcheck(self):
        r = spellcheck("Bonjor monde", ["bonjour","monde"])
        self.assertEqual(len(r),1); self.assertEqual(r[0]["suggestions"][0],"bonjour")
    def test_colour_clamp_and_reject(self):
        self.assertEqual(validate_colour_params({"exposure":99})["exposure"],5.0)
        with self.assertRaises(ValueError): validate_colour_params({"shell":"x"})
    def test_auto_dark_warm(self):
        s = auto_colour_suggestion([0.4,0.2,0.1]); self.assertGreater(s["exposure"],0); self.assertLess(s["temperature"],0)
if __name__ == "__main__": unittest.main()
