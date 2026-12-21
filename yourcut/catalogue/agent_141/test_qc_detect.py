import unittest
from yourcut.catalogue.agent_141.qc_detect import *

class T(unittest.TestCase):
    def test_brightness(self):
        r = brightness_jumps([{"t_s":1,"mean_luma":0.9},{"t_s":0,"mean_luma":0.5},{"t_s":2,"mean_luma":0.85}])
        self.assertEqual([i["at_s"] for i in r["issues"]], [1.0]); self.assertTrue(r["unverified"])
        self.assertEqual(brightness_jumps([])["issues"], [])
    def test_color(self):
        r = color_shifts([{"t_s":0,"mean_rgb":[1,0,0]},{"t_s":1,"mean_rgb":[0,0,1]}])
        self.assertEqual(len(r["issues"]), 1)
        with self.assertRaises(ValueError): color_shifts([{"t_s":0,"mean_rgb":[2,0,0]}])
    def test_sharpness_and_blurry(self):
        s = [{"t_s":i,"laplacian_var":v,"shot_id":"s1"} for i,v in enumerate([10,20,500])]
        self.assertEqual(len(sharpness_issues(s)["issues"]), 2)
        self.assertEqual(blurry_shots(s)["issues"][0]["shot_id"], "s1")  # 2/3 >= 0.6
        self.assertEqual(blurry_shots(s, min_fraction=0.9)["issues"], [])
    def test_framing_vs_cut(self):
        boxes = [{"id":"a","x":0.0,"y":0.3,"w":0.3,"h":0.4},
                 {"id":"b","x":-0.1,"y":0.3,"w":0.4,"h":0.4},
                 {"id":"c","x":0.3,"y":0.3,"w":0.3,"h":0.4}]
        self.assertEqual([i["box_id"] for i in framing_errors(boxes)["issues"]], ["a"])
        cut = cut_subjects(boxes)["issues"]
        self.assertEqual(cut[0]["box_id"], "b"); self.assertEqual(cut[0]["outside_fraction"], 0.25)
    def test_text(self):
        t = [{"id":"t1","x":0.1,"y":0.8,"w":0.5,"h":0.01,"contrast_ratio":2,"chars":100,"duration_s":2},
             {"id":"t2","x":0.1,"y":0.8,"w":0.5,"h":0.05,"contrast_ratio":7,"chars":20,"duration_s":2}]
        self.assertEqual([i["box_id"] for i in unreadable_text(t)["issues"]], ["t1"])
    def test_subtitle_sync(self):
        r = subtitle_sync_issues([{"id":"c1","start_s":1.1},{"id":"c2","start_s":5.0}],
                                 [{"start_s":1.0},{"start_s":4.0}])
        self.assertEqual([i["cue_id"] for i in r["issues"]], ["c2"])
        self.assertEqual(r["median_offset_s"], 0.55)
        self.assertEqual(subtitle_sync_issues([{"id":"c1","start_s":0}], [])["issues"][0]["code"],
                         "subtitle_no_speech_ref")
    def test_guards(self):
        for bad in (float("nan"), float("inf"), True, "x"):
            with self.assertRaises(ValueError):
                brightness_jumps([{"t_s":0,"mean_luma":bad}])
        with self.assertRaises(ValueError): validate_tool_call("yourcut.qc_framing", "../etc")
        self.assertEqual(validate_tool_call("yourcut.qc_framing","p_1")["approval"], "none_read")
if __name__ == "__main__":
    unittest.main()
