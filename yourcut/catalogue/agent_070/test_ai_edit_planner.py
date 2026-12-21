import unittest
from yourcut.catalogue.agent_070.ai_edit_planner import *
class T(unittest.TestCase):
    def test_script(self):
        r=script_outline("les volcans",60); self.assertEqual(len(r["beats"]),5)
        self.assertAlmostEqual(sum(b["duration_s"] for b in r["beats"]),60,places=2)
    def test_scenario(self):
        r=scenario_structure("Film",[{"title":"A","objective":"x","duration_s":30}])
        self.assertEqual(r["total_duration_s"],30)
    def test_storyboard(self):
        r=storyboard_from_scenes([{"description":"ville","duration_s":4,"asset_id":"a1"}])
        self.assertEqual(r["panels"][0]["panel"],1)
    def test_prompt_plan(self):
        r=plan_from_prompt("montage rapide ville",["a1","a2"],"rapide",10)
        self.assertEqual(len(r["operations"]),5); self.assertEqual(r["status"],"pending_approval")
    def test_script_plan(self):
        r=plan_from_script("[0] NARRATEUR: Bonjour\n[3] Suite",["a1"])
        self.assertEqual(r["operations"][0]["speaker"],"NARRATEUR")
        self.assertEqual(r["operations"][1]["start_s"],3.0)
    def test_transcript_plan(self):
        words=[{"word":w,"start_s":i,"end_s":i+0.9} for i,w in enumerate("un deux trois quatre".split())]
        r=plan_from_transcript(words,[[1,2]]); self.assertEqual(r["kept_words"],3)
    def test_dubbing_consent(self):
        with self.assertRaises(ValueError): dubbing_job("a1","fr","en","v1",False)
        self.assertEqual(dubbing_job("a1","fr","en","v1",True)["kind"],"dubbing_job")
    def test_lipsync_and_bad_asset(self):
        self.assertEqual(lipsync_job("v1","a1",True)["engine"],"gpu_model_separate_process")
        with self.assertRaises(ValueError): plan_from_prompt("abc",["../etc/passwd"])
if __name__=="__main__": unittest.main()
