import unittest
from yourcut.catalogue.agent_101.batch_plan import plan_multi_export, compare_export_to_timeline, classify_encoding_errors
class T(unittest.TestCase):
    def test_multi(self):
        p=plan_multi_export("proj1",["16:9","9:16"],["fr","en"],[1,2])
        self.assertEqual(p["job_count"],8); self.assertTrue(all(j["approval_required"] and not j["watermark_imposed"] for j in p["jobs"]))
        self.assertEqual(len({j["job_id"] for j in p["jobs"]}),8)
    def test_watermark_asset_only(self):
        self.assertEqual(plan_multi_export("proj1",["1:1"],["fr"],[1],"logo1")["jobs"][0]["watermark_asset_id"],"logo1")
        with self.assertRaises(ValueError): plan_multi_export("proj1",["1:1"],["fr"],[1],"/etc/passwd")
    def test_invalid(self):
        for a in [(["3:2"],["fr"],[1]),(["16:9"],["francais"],[1]),(["16:9"],["fr"],[0])]:
            with self.assertRaises(ValueError): plan_multi_export("proj1",*a)
    def test_compare(self):
        e={"duration_s":60,"width":1920,"height":1080,"fps":30,"audio_tracks":1,"subtitle_languages":["fr","en"]}
        self.assertTrue(compare_export_to_timeline(e,dict(e))["match"])
        bad=dict(e,duration_s=55,subtitle_languages=["fr"])
        r=compare_export_to_timeline(e,bad); self.assertFalse(r["match"]); self.assertEqual({d["field"] for d in r["diffs"]},{"duration_s","subtitle_languages"})
    def test_errors(self):
        r=classify_encoding_errors("Error while decoding stream\nUnknown encoder 'x'\nok")
        self.assertEqual([e["kind"] for e in r["errors"]],["decode_error","encoder_unavailable"]); self.assertFalse(r["ok"])
        self.assertTrue(classify_encoding_errors("")["ok"])
if __name__=="__main__": unittest.main()
