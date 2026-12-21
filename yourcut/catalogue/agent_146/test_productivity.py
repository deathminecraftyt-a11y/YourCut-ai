import copy, unittest
from .productivity import (reuse_transition, reuse_animation, reuse_export_params,
    production_report, editing_time, render_estimate, external_costs, ai_credit_ledger)

class T(unittest.TestCase):
    def test_transition_deep_copy(self):
        p={"type":"fade","duration_s":0.5,"easing":"ease_out"}
        r=reuse_transition(p,["clip_1","clip_2"]); self.assertEqual(r["applied"],2)
        r["items"][0]["transition"]["duration_s"]=9
        self.assertEqual(r["items"][1]["transition"]["duration_s"],0.5); self.assertEqual(p["duration_s"],0.5)
    def test_transition_rejects(self):
        for bad in ({"type":"spin","duration_s":1},{"type":"fade","duration_s":-1},
                    {"type":"fade","duration_s":1,"shell":"rm"}):
            with self.assertRaises(ValueError): reuse_transition(bad,["a"])
        with self.assertRaises(ValueError): reuse_transition({"type":"fade","duration_s":1},["a","a"])
    def test_animation(self):
        r=reuse_animation({"property":"opacity","keyframes":[{"t_s":0,"value":0},{"t_s":1,"value":1}]},["t1"])
        self.assertEqual(r["applied"],1)
        with self.assertRaises(ValueError):
            reuse_animation({"property":"opacity","keyframes":[{"t_s":1,"value":0},{"t_s":1,"value":1}]},["t1"])
    def test_export_params(self):
        r=reuse_export_params({"container":"mp4","width":1080,"height":1920,"fps":30,"loudness_lufs":-14},["s1"])
        self.assertEqual(r["items"][0]["export_params"]["fps"],30)
        with self.assertRaises(ValueError): reuse_export_params({"container":"exe"}, ["s1"])
        with self.assertRaises(ValueError): reuse_export_params({"container":"mp4","fps":True}, ["s1"])
    def test_report(self):
        r=production_report("proj_1",[{"kind":"export","status":"done","duration_s":10},
                                      {"kind":"qa","status":"unverified"}])
        self.assertFalse(r["complete"]); self.assertEqual(r["unverified"],1); self.assertEqual(r["total_duration_s"],10)
        self.assertTrue(production_report("p",[{"kind":"export","status":"done"}])["complete"])
        self.assertFalse(production_report("p",[])["complete"])
    def test_editing_time_overlap_and_idle(self):
        r=editing_time([{"start":0,"end":100},{"start":50,"end":150},{"start":10000,"end":10100}])
        self.assertEqual(r["merged_intervals"],2); self.assertEqual(r["active_s"],250)
        r2=editing_time([{"start":0,"end":100},{"start":200,"end":300}], idle_gap_s=300)
        self.assertEqual(r2["active_s"],300)  # écart court compté
        with self.assertRaises(ValueError): editing_time([{"start":5,"end":1}])
    def test_render_estimate_measured_vs_heuristic(self):
        m=render_estimate(60,30,1920,1080,samples_fps=[10,12,1000])
        self.assertEqual(m["frames"],1800); self.assertEqual(m["confidence"],"measured")
        self.assertEqual(m["processing_fps_assumed"],12)  # médiane, pas l'outlier
        h=render_estimate(60,30,3840,2160)
        self.assertEqual(h["confidence"],"heuristic_unverified"); self.assertLess(h["low_s"],h["high_s"])
    def test_costs_no_conversion_budget(self):
        r=external_costs([{"category":"voice","amount":5,"currency":"EUR"},
                          {"category":"stock","amount":3,"currency":"USD"}],
                         budget={"currency":"EUR","amount":4})
        self.assertEqual(r["totals"],{"EUR":5.0,"USD":3.0}); self.assertFalse(r["converted"])
        self.assertTrue(r["budget"]["over_budget"]); self.assertEqual(r["budget"]["remaining"],-1.0)
        with self.assertRaises(ValueError): external_costs([{"category":"x","amount":-1,"currency":"EUR"}])
    def test_credits(self):
        r=ai_credit_ledger({"elevenlabs":100},[
            {"id":"t1","provider":"elevenlabs","kind":"spend","amount":30},
            {"id":"t2","provider":"elevenlabs","kind":"topup","amount":10}], low_threshold=90)
        self.assertEqual(r["balance"]["elevenlabs"],80); self.assertEqual(r["low"],["elevenlabs"])
        with self.assertRaises(ValueError):  # solde insuffisant: refus, pas de négatif
            ai_credit_ledger({"a":5},[{"id":"t1","provider":"a","kind":"spend","amount":6}])
        with self.assertRaises(ValueError):  # idempotence
            ai_credit_ledger({"a":50},[{"id":"t1","provider":"a","kind":"spend","amount":1},
                                       {"id":"t1","provider":"a","kind":"spend","amount":1}])

if __name__=="__main__": unittest.main()
