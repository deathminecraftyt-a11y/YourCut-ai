import unittest
from yourcut.catalogue.agent_076.agents import *
class T(unittest.TestCase):
 def test_orchestrate_order_and_approval(self):
  plan=orchestrate([Task("b","verification","p1",depends_on=("a",)),
                    Task("a","coloriste","p1",{"intensity":0.5})])
  self.assertEqual([p["task_id"] for p in plan],["a","b"])
  self.assertEqual(plan[0]["approval"],"humaine_requise")
  self.assertEqual(plan[1]["approval"],"lecture")
 def test_cycle_and_forbidden_param(self):
  with self.assertRaises(AgentError):
   orchestrate([Task("a","coloriste","p",depends_on=("b",)),Task("b","sound_designer","p",depends_on=("a",))])
  with self.assertRaises(AgentError): Task("a","sous_titres","p",{"path":"/x"}).validate()
 def test_gate_no_self_approve_single_use(self):
  g=ApprovalGate(); g.submit("plan1","agent:coloriste")
  with self.assertRaises(AgentError): g.decide("plan1","agent:coloriste",True)
  self.assertEqual(g.decide("plan1","user:local",True),"approved")
  self.assertTrue(g.consume("plan1"))
  with self.assertRaises(AgentError): g.consume("plan1")
 def test_history_chain_and_tamper(self):
  h=HistoryLog(); h.append("agent:sound","yourcut.audio_mix_update","p1","ducking")
  h.append("user:local","approve","p1","ok"); self.assertTrue(h.verify())
  h.entries[0]["summary"]="modifie"; self.assertFalse(h.verify())
 def test_diff_and_verification(self):
  d=diff_before_after({"a":1,"b":2},{"a":1,"b":3,"c":4})
  self.assertEqual(d,{"added":["c"],"removed":[],"changed":["b"],"identical":False})
  self.assertTrue(verification_report({"qa":True})["ok"])
  self.assertEqual(verification_report({})["unverified"],["aucun controle execute"])
if __name__=="__main__": unittest.main()
