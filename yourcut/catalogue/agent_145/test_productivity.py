import unittest
from yourcut.catalogue.agent_145.productivity import *

class T(unittest.TestCase):
    def test_locations_conflict_permit(self):
        r=plan_locations([{"id":"a","name":"Studio","zone":"Bruxelles","start_min":0,"end_min":60,"permit_required":True},
                          {"id":"b","name":"studio","zone":"Bruxelles","start_min":30,"end_min":90}])
        self.assertFalse(r["ready"]); self.assertEqual(r["permit_blockers"],["a"]); self.assertEqual(len(r["conflicts"]),1)
    def test_location_address_refused(self):
        with self.assertRaises(ValueError): plan_locations([{"id":"a","name":"X","zone":"Z","address":"rue 1","start_min":0,"end_min":1}])
    def test_resources_shortage(self):
        r=plan_resources([{"id":"cam","quantity":2},{"id":"mic","quantity":1}],[{"id":"cam","quantity":1}])
        self.assertEqual(r["shortages"][0]["missing"],1); self.assertFalse(r["ready"])
    def test_tasks_dag_blocked_overdue(self):
        r=plan_tasks([{"id":"b","title":"Monter","depends_on":["a"],"due_min":10},
                      {"id":"a","title":"Tourner","status":"en_cours"}],now_min=20)
        self.assertEqual(r["order"],["a","b"]); self.assertEqual(r["blocked"],["b"]); self.assertEqual(r["overdue"],["b"])
    def test_tasks_cycle(self):
        with self.assertRaises(ValueError):
            plan_tasks([{"id":"a","title":"A","depends_on":["b"]},{"id":"b","title":"B","depends_on":["a"]}])
    def test_checklist_needs_evidence(self):
        r=checklist("avant_montage",{"medias_importes":{"done":True,"evidence":"12 assets"}})
        self.assertFalse(r["ready"]); self.assertIn("droits_verifies",r["missing"])
        full={k:{"done":True,"evidence":"preuve"} for k in
              ["medias_importes","droits_verifies","sauvegarde_projet","format_cible_choisi","audio_reference"]}
        self.assertTrue(checklist("avant_montage",full)["ready"])
    def test_checklist_publish_unknown_stage(self):
        with self.assertRaises(ValueError): checklist("apres",{})
    def test_workflow(self):
        r=instantiate_workflow({"id":"short","params":["titre"],"steps":[
            {"action":"monter","title":"Monter {titre}"},{"action":"publier","title":"Publier"}]},{"titre":"Demo"})
        self.assertEqual(r["approval_steps"],[1]); self.assertIn("Demo",r["steps"][0]["title"])
        with self.assertRaises(ValueError):
            instantiate_workflow({"id":"x","steps":[{"action":"shell","title":"rm"}]})
    def test_reuse_strips_secrets_new_ids(self):
        src={"id":"p1","format":"16:9","api_key":"x","clips":[{"id":"c1","path":"/tmp/a"}]}
        r=reuse_plan("projet",src,"9:16")
        self.assertEqual(r["copy"]["id"],"p1-copie"); self.assertNotIn("api_key",r["copy"])
        self.assertFalse(r["overwrites_source"]); self.assertTrue(r["warnings_fr"])
        self.assertEqual(src["id"],"p1")  # source intacte
    def test_reuse_intro_warning(self):
        self.assertTrue(reuse_plan("intro",{"id":"i1"})["warnings_fr"])
if __name__=="__main__": unittest.main()
