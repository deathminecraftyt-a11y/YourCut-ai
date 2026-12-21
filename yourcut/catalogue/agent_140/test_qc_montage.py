import unittest
from .qc_montage import (collect_dependencies, missing_dependencies, check_montage,
    detect_short, detect_long, detect_repeated, detect_abrupt_transitions,
    detect_visual_jumps, detect_continuity)

DOC={"assets":[{"id":"asset_a","paths":["media/a.mp4"]},{"id":"asset_b","paths":["/secret/b.mp4"]}],
 "documents":[{"id":"doc_1","path":"film.fcproj"}],
 "effects":[{"id":"fx_1","document":"doc_1"}],
 "captions":[{"id":"cap_1","document":"doc_1","font":"Arial"}],
 "ai_generations":[{"id":"gen_1","output_asset":"asset_missing"}],
 "timelines":[{"id":"tl_1","document":"doc_1","clips":[
   {"id":"c1","asset":"asset_a","effects":["fx_1"],"start_s":0,"duration_s":2},
   {"id":"c2","asset":"asset_ghost","effects":["fx_ghost"],"start_s":2,"duration_s":2}]}]}
CLIPS=[
 {"id":"c1","asset":"a","start_s":0,"duration_s":0.2,"source_in_s":10,"luminance":0.1,"scene":"rue","speech":True},
 {"id":"c2","asset":"a","start_s":0.2,"duration_s":40,"source_in_s":10.1,"luminance":0.9,"scene":"maison","x":0},
 {"id":"c3","asset":"b","start_s":42,"duration_s":2,"source_in_s":0,"x":1}]

class T(unittest.TestCase):
    def test_collect_dedup_no_absolute_path(self):
        r=collect_dependencies(DOC); ids={(d["kind"],d["id"]) for d in r["dependencies"]}
        self.assertIn(("asset","asset_a"),ids); self.assertIn(("font","Arial"),ids)
        self.assertNotIn("/secret",str(r))
    def test_missing_referenced_and_unavailable(self):
        m=missing_dependencies(DOC); got={d["id"] for d in m["missing"]}
        self.assertTrue({"asset_ghost","fx_ghost","asset_missing"}<=got); self.assertFalse(m["ok"])
        m2=missing_dependencies(DOC,available_paths=["media/a.mp4"])
        self.assertTrue(any("file_unavailable" in d["reasons"] for d in m2["missing"] if d["id"]=="asset_a") is False)
    def test_short_long(self):
        self.assertEqual([i["clip_id"] for i in detect_short(CLIPS)],["c1"])
        self.assertEqual([i["clip_id"] for i in detect_long(CLIPS)],["c2"])
    def test_repeated_source_overlap(self):
        clips=[{"id":"a1","asset":"a","start_s":0,"duration_s":2,"source_in_s":5},
               {"id":"a2","asset":"a","start_s":2,"duration_s":2,"source_in_s":5.1},
               {"id":"a3","asset":"a","start_s":4,"duration_s":2,"source_in_s":20}]
        self.assertEqual([i["clip_id"] for i in detect_repeated(clips)],["a2"])
    def test_abrupt_and_transition_suppresses(self):
        self.assertEqual([i["clip_id"] for i in detect_abrupt_transitions(CLIPS)],["c2"])
        soft=[dict(c) for c in CLIPS]; soft[1]["transition_s"]=0.5
        self.assertEqual(detect_abrupt_transitions(soft),[])
    def test_visual_jump_source_and_position(self):
        got={i["clip_id"] for i in detect_visual_jumps(CLIPS)}
        self.assertIn("c3",got)  # x 0->1
        jump=[{"id":"a1","asset":"a","start_s":0,"duration_s":2,"source_in_s":0},
              {"id":"a2","asset":"a","start_s":2,"duration_s":2,"source_in_s":9}]
        self.assertEqual([i["clip_id"] for i in detect_visual_jumps(jump)],["a2"])
        cont=[dict(jump[0]),{**jump[1],"source_in_s":2}]
        self.assertEqual(detect_visual_jumps(cont),[])
    def test_continuity_gap_scene_caption(self):
        codes={i["code"] for i in detect_continuity(CLIPS)}
        self.assertTrue({"continuity_gap","continuity_scene_change","continuity_caption_missing"}<=codes)
    def test_ticks_and_aggregator(self):
        clips=[{"id":"t1","asset":"a","start_ticks":0,"duration_ticks":12,"source_in_ticks":0}]
        self.assertEqual(len(detect_short(clips,ticks_per_second=30)),1)
        with self.assertRaises(ValueError): detect_short(clips)
        r=check_montage(CLIPS); self.assertFalse(r["ok"]); self.assertGreater(r["issue_count"],3)
        clean=[{"id":"k1","asset":"a","start_s":0,"duration_s":2,"source_in_s":0},
               {"id":"k2","asset":"a","start_s":2,"duration_s":2,"source_in_s":2}]
        self.assertTrue(check_montage(clean)["ok"])
    def test_invalid(self):
        with self.assertRaises(ValueError): check_montage([{"id":"x","duration_s":0}])
        with self.assertRaises(ValueError): collect_dependencies([])
if __name__=="__main__": unittest.main()
