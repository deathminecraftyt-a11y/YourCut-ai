import unittest
from .broadcast import template_plan, organize_rushes, shooting_log, script_breakdown, sync_rushes, multicam_cut_plan

class T(unittest.TestCase):
    def test_templates(self):
        for k in ("reportage","sport","spectacle","podcast_video","film_multicam"):
            p=template_plan(k); self.assertTrue(p["captions_required"]); self.assertIn("captions",p["tracks"])
        with self.assertRaises(ValueError): template_plan("pub")
    def test_rushes(self):
        r=organize_rushes([{"id":"a","scene":1,"take":1,"camera":"A","timecode_start_s":10,"sha256":"x","rating":5},
                           {"id":"b","scene":1,"take":2,"camera":"B","sha256":"x"}])
        self.assertFalse(r["ok"]); self.assertEqual(r["duplicate_hashes"],["x"])
        self.assertIn("b:manque_timecode_start_s",r["issues"]); self.assertEqual(r["selects"],["a"])
    def test_log(self):
        r=shooting_log([{"id":"a","scene":1,"take":1,"circled":True},{"id":"b","scene":1,"take":3}])
        self.assertEqual(r["take_gaps"],{"1":[2]}); self.assertEqual(r["circled"],["a"])
    def test_script(self):
        r=script_breakdown([{"heading":"INT. STUDIO - JOUR","dialogue":"un deux trois quatre cinq six sept huit neuf dix"},
                            {"heading":"sans en-tete","dialogue":""}])
        self.assertFalse(r["ok"]); self.assertEqual(r["locations"],["STUDIO"]); self.assertEqual(r["scenes"][0]["est_dialogue_s"],4.0)
    def test_sync_timecode_et_derive(self):
        r=sync_rushes([{"id":"ref","timecode_start_s":100,"duration_s":60,"fps":25},
                       {"id":"b","timecode_start_s":102.5,"duration_s":60.5,"fps":25}],reference_id="ref")
        self.assertEqual(r["clips"][1]["offset_s"],2.5); self.assertFalse(r["ok"])
    def test_sync_clap(self):
        r=sync_rushes([{"id":"ref","clap_peak_s":5.0},{"id":"b","clap_peak_s":7.25}],reference_id="ref")
        self.assertTrue(r["ok"]); self.assertEqual(r["clips"][1]["offset_s"],2.25)
    def test_multicam(self):
        ok=multicam_cut_plan([{"angle":"A","start_s":0,"end_s":10},{"angle":"B","start_s":10,"end_s":20}],angles=["A","B"])
        self.assertTrue(ok["ok"]); self.assertEqual(ok["duration_s"],20)
        bad=multicam_cut_plan([{"angle":"A","start_s":0,"end_s":10},{"angle":"A","start_s":12,"end_s":50}],angles=["A"])
        self.assertFalse(bad["ok"])
if __name__=="__main__": unittest.main()
