import io,json,unittest,urllib.error,urllib.request
from yourcut.mcp import relay
from yourcut.mcp.relay import claim,poll_once
class Resp:
 def __init__(s,d): s.d=d if isinstance(d,bytes) else json.dumps(d).encode()
 def read(s,n=-1): return s.d if n is None or n<0 else s.d[:n]
 def __enter__(s): return s
 def __exit__(s,*a): pass
def opener_for(poll,posted=None):
 def opener(req,timeout=0):
  if req.full_url.endswith("/poll"): return Resp(poll)
  if posted is not None: posted.append(json.loads(req.data))
  return Resp({"ok":True})
 return opener
class T(unittest.TestCase):
 def test_cycle(self):
  calls=[]
  def opener(req,timeout=0):
   body=json.loads(req.data); calls.append((req.full_url,body,req.headers.get("Authorization")))
   if req.full_url.endswith("/claim"): return Resp({"device_id":"yc_1","device_token":"x"})
   if req.full_url.endswith("/poll"): return Resp({"command":{"command_id":"c1","action":"project_list","args":{}}})
   return Resp({"ok":True})
  self.assertEqual(claim("ABCD-1234",opener=opener)["device_id"],"yc_1")
  r=poll_once("yc_1","tok",lambda a,args:{"projects":[]},opener=opener)
  self.assertEqual(r["status"],"done"); self.assertEqual(calls[-1][1]["ok"],True)
 def test_unsupported(self):
  def opener(req,timeout=0):
   if req.full_url.endswith("/poll"): return Resp({"command":{"command_id":"c2","action":"command_run","args":{}}})
   return Resp({"ok":True})
  r=poll_once("yc_1","tok",lambda a,args:{},opener=opener)
  self.assertEqual(r["status"],"failed")
 def test_sans_command_id_rien_execute(self):
  ran=[];posted=[]
  r=poll_once("yc_1","tok",lambda a,args:ran.append(a) or {},
   opener=opener_for({"command":{"action":"plan_apply","args":{}}},posted))
  self.assertEqual(r,{"status":"failed","error":"invalid_command"})
  self.assertEqual(ran,[]); self.assertEqual(posted,[])
 def test_reponses_malformees_sans_crash(self):
  for poll in ({"command":"x"},{"commands":"abc"},{"commands":[42]},
               {"command":{"command_id":"c","tool":123}}):
   ran=[];posted=[]
   r=poll_once("yc_1","tok",lambda a,args:ran.append(a) or {},
    opener=opener_for(poll,posted))
   self.assertEqual(r["status"],"failed",poll); self.assertEqual(ran,[])
  # corps non-objet / non-JSON : erreur typée, pas de crash brut
  for body in (b"[1,2]",b"pas du json"):
   with self.assertRaises(relay.RelayError):
    poll_once("yc_1","tok",lambda a,args:{},
     opener=lambda req,timeout=0,b=body: Resp(b))
 def test_args_non_dict_refuse(self):
  ran=[];posted=[]
  r=poll_once("yc_1","tok",lambda a,args:ran.append(a) or {},
   opener=opener_for({"command":{"command_id":"c","action":"project_list","args":"x"}},posted))
  self.assertEqual(r["status"],"failed"); self.assertEqual(ran,[])
  self.assertEqual(posted[0]["result"]["error"]["code"],"invalid_argument")
 def test_code_erreur_assaini(self):
  class E(Exception): code="/home/user/secret"
  def boom(a,args): raise E()
  posted=[]
  poll_once("yc_1","tok",boom,opener=opener_for(
   {"command":{"command_id":"c","action":"project_list","args":{}}},posted))
  self.assertEqual(posted[0]["result"]["error"]["code"],"backend_error")
  class E2(Exception): code="plan_not_approved"
  def boom2(a,args): raise E2()
  posted.clear()
  poll_once("yc_1","tok",boom2,opener=opener_for(
   {"command":{"command_id":"c","action":"timeline_apply_operations","args":{}}},posted))
  self.assertEqual(posted[0]["result"]["error"]["code"],"plan_not_approved")
 def test_resultat_non_serialisable_poste_erreur(self):
  posted=[]
  r=poll_once("yc_1","tok",lambda a,args:{"x":object()},
   opener=opener_for({"command":{"command_id":"c","action":"project_list","args":{}}},posted))
  self.assertEqual(r["status"],"failed")
  self.assertEqual(posted[0]["result"]["error"]["code"],"invalid_result")
 def test_reponse_trop_grande(self):
  big=b'{"command":null,"pad":"'+b"x"*(relay._MAX_RESPONSE_BYTES+1)+b'"}'
  with self.assertRaises(relay.RelayError) as cm:
   poll_once("yc_1","tok",lambda a,args:{},
    opener=lambda req,timeout=0: Resp(big))
  self.assertEqual(cm.exception.code,"response_too_large")
 def test_base_https_imposee(self):
  self.assertEqual(relay._validate_base("https://exemple.test/"),"https://exemple.test")
  self.assertEqual(relay._validate_base("http://127.0.0.1:8787"),"http://127.0.0.1:8787")
  for bad in ("http://attaquant.example","https://user:pass@exemple.test",
              "https://exemple.test/?x=1","ftp://exemple.test","",None):
   with self.assertRaises(relay.RelayError,msg=repr(bad)):
    relay._validate_base(bad)
 def test_redirection_refusee(self):
  handler=relay._NoRedirect()
  req=urllib.request.Request("https://exemple.test/yourcut/device/poll",
   data=b"{}",headers={"Authorization":"Bearer tok"},method="POST")
  with self.assertRaises(urllib.error.HTTPError):
   handler.redirect_request(req,io.BytesIO(b""),302,"Found",{},
    "http://attaquant.example/vol")
 def test_capacites_derivees_table_scopes(self):
  # Tâche 12b : outils enregistrés sûrs, aucun plan_apply inventé,
  # aucun brut ; la table des scopes est la seule source, et tout
  # enregistré du registre non aligné scopes n'est pas annoncé.
  from yourcut.mcp.guard import is_raw_dispatch_name
  from yourcut.mcp.registry import ENTREES
  from yourcut.mcp.scopes import TOOL_SCOPES
  self.assertEqual(relay.CAPABILITIES,
                   [n.removeprefix("yourcut.") for n in TOOL_SCOPES])
  self.assertNotIn("plan_apply",relay.CAPABILITIES)
  self.assertEqual([a for a in relay.CAPABILITIES
                    if is_raw_dispatch_name(a)],[])
  for e in ENTREES:
   if e.registered and e.nom_complet not in TOOL_SCOPES:
    self.assertNotIn(e.nom,relay.CAPABILITIES)
 def test_ecriture_dispatch_et_details_approbation(self):
  posted=[]
  def execute(action,args):
   raise relay.RelayError("approval_required",{
    "approval_request_id":"req_abc123","approval_level":"enhanced",
    "action":action,"missing":["plan_id"],
    "message":"/home/user/secret","approval_request_id_evil":"x"})
  r=poll_once("yc_1","tok",execute,opener=opener_for(
   {"command":{"command_id":"c","action":"render_create","args":{}}},posted))
  self.assertEqual(r["status"],"failed")
  error=posted[0]["result"]["error"]
  self.assertEqual(error,{"code":"approval_required",
   "approval_request_id":"req_abc123","approval_level":"enhanced",
   "action":"render_create","missing":["plan_id"]})
  self.assertNotIn("secret",json.dumps(posted))
 def test_details_malformes_jamais_postes(self):
  posted=[]
  def execute(action,args):
   raise relay.RelayError("approval_required",{
    "approval_request_id":"../etc/passwd","approval_level":"root",
    "missing_scope":"quantum:full","missing":["ok","/chemin"]})
  poll_once("yc_1","tok",execute,opener=opener_for(
   {"command":{"command_id":"c","action":"project_create","args":{}}},posted))
  self.assertEqual(posted[0]["result"]["error"],
                   {"code":"approval_required"})
 def test_claim_annonce_capacites(self):
  bodies=[]
  def opener(req,timeout=0):
   bodies.append(json.loads(req.data))
   return Resp({"device_id":"yc_1","device_token":"x"})
  claim("ABCD-1234",opener=opener)
  self.assertEqual(bodies[0]["capabilities"],relay.CAPABILITIES)
 def test_entrees_invalides_avant_reseau(self):
  def jamais(req,timeout=0): raise AssertionError("réseau appelé")
  for fn in (lambda: claim("",opener=jamais),
             lambda: claim("x"*129,opener=jamais),
             lambda: poll_once("yc_1","",lambda a,args:{},opener=jamais),
             lambda: poll_once("","tok",lambda a,args:{},opener=jamais)):
   with self.assertRaises(relay.RelayError): fn()
if __name__=="__main__": unittest.main()
