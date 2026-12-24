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
# Porte L2 (cycle11) : hash de test 64 hex fixes distincts A/B, horloge
# injectée, aucun vrai réseau.
HASH_A="a"*64; HASH_B="b"*64; NOW=1_800_000_000
def l2_write(**over):
 cmd={"command_id":"c","action":"render_create","args":{},
  "subject_hash":HASH_A,"granted_scopes":["quantum:yourcut:write"],
  "expires_at":NOW+600}
 cmd.update(over); return cmd
def l2_read(**over):
 cmd={"command_id":"c","action":"project_list","args":{},
  "subject_hash":HASH_A,"granted_scopes":["quantum:yourcut:read"],
  "expires_at":NOW+600}
 cmd.update(over); return cmd
class T(unittest.TestCase):
 def test_cycle(self):
  calls=[]
  def opener(req,timeout=0):
   body=json.loads(req.data); calls.append((req.full_url,body,req.headers.get("Authorization")))
   if req.full_url.endswith("/claim"): return Resp({"device_id":"yc_1","device_token":"x"})
   if req.full_url.endswith("/poll"): return Resp({"command":l2_read(command_id="c1")})
   return Resp({"ok":True})
  self.assertEqual(claim("ABCD-1234",opener=opener)["device_id"],"yc_1")
  r=poll_once("yc_1","tok",lambda a,args:{"projects":[]},opener=opener,
   bound_subject_hash=HASH_A,now_fn=lambda:NOW)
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
   {"command":l2_read()},posted),bound_subject_hash=HASH_A,
   now_fn=lambda:NOW)
  self.assertEqual(posted[0]["result"]["error"]["code"],"backend_error")
  class E2(Exception): code="plan_not_approved"
  def boom2(a,args): raise E2()
  posted.clear()
  poll_once("yc_1","tok",boom2,opener=opener_for(
   {"command":l2_write(action="timeline_apply_operations")},posted),
   bound_subject_hash=HASH_A,now_fn=lambda:NOW)
  self.assertEqual(posted[0]["result"]["error"]["code"],"plan_not_approved")
 def test_resultat_non_serialisable_poste_erreur(self):
  posted=[]
  r=poll_once("yc_1","tok",lambda a,args:{"x":object()},
   opener=opener_for({"command":l2_read()},posted),
   bound_subject_hash=HASH_A,now_fn=lambda:NOW)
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
   {"command":l2_write()},posted),
   bound_subject_hash=HASH_A,now_fn=lambda:NOW)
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
   {"command":l2_write(action="project_create")},posted),
   bound_subject_hash=HASH_A,now_fn=lambda:NOW)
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
class L2GateTests(unittest.TestCase):
 # Porte L2 fail-closed (cycle11, matrice agent-28) : chaque refus
 # assert ran==[] ET le code posté ; aucun hash dans le résultat posté.
 def run_cmd(self,cmd,**kw):
  ran=[];posted=[]
  kw.setdefault("now_fn",lambda:NOW)
  r=poll_once("yc_1","tok",lambda a,args:ran.append(a) or {"ok":1},
   opener=opener_for({"command":cmd},posted),**kw)
  return r,ran,posted
 def assert_refused(self,cmd,code,**kw):
  r,ran,posted=self.run_cmd(cmd,**kw)
  self.assertEqual(r["status"],"failed",cmd); self.assertEqual(ran,[])
  self.assertEqual(posted[0]["ok"],False)
  self.assertEqual(posted[0]["result"]["error"]["code"],code,cmd)
  self.assertNotIn(HASH_A,json.dumps(posted))
  self.assertNotIn(HASH_B,json.dumps(posted))
  return posted
 def test_ecriture_complete_valide_executee(self):
  r,ran,posted=self.run_cmd(l2_write(),bound_subject_hash=HASH_A)
  self.assertEqual(r["status"],"done"); self.assertEqual(ran,["render_create"])
 def test_ecriture_sans_champs_l2_refusee(self):
  self.assert_refused({"command_id":"c","action":"render_create","args":{}},
   "subject_unbound",bound_subject_hash=HASH_A)
  # hash null (pepper absent) + scopes read synthétisés : même refus
  self.assert_refused(l2_write(subject_hash=None,
   granted_scopes=["quantum:yourcut:read"]),"subject_unbound",
   bound_subject_hash=HASH_A)
 def test_hash_autre_compte_refresh_confirme_lie_refuse(self):
  calls=[]
  def refresh(): calls.append(1); return HASH_A
  self.assert_refused(l2_write(subject_hash=HASH_B),"subject_unbound",
   bound_subject_hash=HASH_A,refresh_subject_hash=refresh)
  self.assertEqual(len(calls),1)
  # lecture : même fermeture de la fuite inter-comptes
  self.assert_refused(l2_read(subject_hash=HASH_B),"subject_unbound",
   bound_subject_hash=HASH_A,refresh_subject_hash=refresh)
 def test_rotation_refresh_rend_nouveau_hash_execute(self):
  calls=[]
  def refresh(): calls.append(1); return HASH_B
  r,ran,_=self.run_cmd(l2_write(subject_hash=HASH_B),
   bound_subject_hash=HASH_A,refresh_subject_hash=refresh)
  self.assertEqual(r["status"],"done"); self.assertEqual(len(calls),1)
 def test_non_lie_refresh_echoue_tout_refuse(self):
  # Cycle12 : faire echouer le refresh ne vaut pas verification,
  # lecture comprise (c'etait le downgrade lecture du cycle11).
  self.assert_refused(l2_write(),"subject_unbound",
   refresh_subject_hash=lambda:None)
  self.assert_refused(l2_read(),"subject_unbound",
   refresh_subject_hash=lambda:None)
  # sujet refuse avant scopes : meme avec scopes vides, motif sujet
  self.assert_refused(l2_read(granted_scopes=[]),"subject_unbound",
   refresh_subject_hash=lambda:None)
 def test_lecture_legacy_sans_champs_refusee(self):
  # Cycle12 anti-downgrade : champs retires = refus, appareil lie ou
  # non ; legacy et forge sont indistinguables, les deux ferment.
  legacy={"command_id":"c","action":"project_list","args":{}}
  self.assert_refused(legacy,"subject_unbound",bound_subject_hash=HASH_A)
  self.assert_refused(legacy,"subject_unbound")
  self.assert_refused(l2_read(subject_hash=None),"subject_unbound",
   bound_subject_hash=HASH_A)
  # downgrade partiel : un seul champ retire suffit a refuser
  cmd=l2_read(); del cmd["granted_scopes"]
  self.assert_refused(cmd,"insufficient_scope",bound_subject_hash=HASH_A)
  cmd=l2_read(); del cmd["expires_at"]
  posted=self.assert_refused(cmd,"invalid_command",
   bound_subject_hash=HASH_A)
  self.assertEqual(posted[0]["result"]["error"]["missing"],["expires_at"])
 def test_scopes_insuffisants_ou_malformes_refuses_sans_crash(self):
  posted=self.assert_refused(l2_write(granted_scopes=["quantum:yourcut:read"]),
   "insufficient_scope",bound_subject_hash=HASH_A)
  self.assertEqual(posted[0]["result"]["error"]["missing_scope"],
   "quantum:yourcut:write")
  for bad in ([],"quantum:yourcut:write",["wiki:write"],[42],42):
   self.assert_refused(l2_write(granted_scopes=bad),"insufficient_scope",
    bound_subject_hash=HASH_A)
  self.assert_refused(l2_read(granted_scopes=["wiki:read"]),
   "insufficient_scope",bound_subject_hash=HASH_A)
 def test_write_seul_implique_read_et_full_ne_approuve_pas(self):
  r,ran,_=self.run_cmd(l2_read(granted_scopes=["quantum:yourcut:write"]),
   bound_subject_hash=HASH_A)
  self.assertEqual(r["status"],"done")
  # quantum:full passe la porte mais l'approbation exécuteur reste due
  posted=[]
  def execute(a,args): raise relay.RelayError("approval_required")
  poll_once("yc_1","tok",execute,opener=opener_for(
   {"command":l2_write(granted_scopes=["quantum:full"])},posted),
   bound_subject_hash=HASH_A,now_fn=lambda:NOW)
  self.assertEqual(posted[0]["result"]["error"]["code"],"approval_required")
 def test_expiree_refusee_sans_refresh(self):
  calls=[]
  def refresh(): calls.append(1); return HASH_A
  for cmd in (l2_read(expires_at=NOW-1),l2_write(expires_at=NOW-1),
              l2_write(expires_at=NOW)):
   self.assert_refused(cmd,"command_expired",bound_subject_hash=HASH_B,
    refresh_subject_hash=refresh)
  self.assertEqual(calls,[])  # expiration avant sujet : pas de refresh
 def test_expires_at_absent_ecriture_ou_malforme(self):
  cmd=l2_write(); del cmd["expires_at"]
  posted=self.assert_refused(cmd,"invalid_command",bound_subject_hash=HASH_A)
  self.assertEqual(posted[0]["result"]["error"]["missing"],["expires_at"])
  for bad in (True,"demain",float("inf"),float("nan"),NOW+7200):
   self.assert_refused(l2_read(expires_at=bad),"invalid_command",
    bound_subject_hash=HASH_A)
   self.assert_refused(l2_write(expires_at=bad),"invalid_command",
    bound_subject_hash=HASH_A)
 def test_hash_malforme_refuse_sans_refresh(self):
  calls=[]
  def refresh(): calls.append(1); return HASH_A
  for bad in ("a"*63,"A"*64,42,["a"*64]):
   self.assert_refused(l2_read(subject_hash=bad),"subject_unbound",
    bound_subject_hash=HASH_A,refresh_subject_hash=refresh)
   self.assert_refused(l2_write(subject_hash=bad),"subject_unbound",
    bound_subject_hash=HASH_A,refresh_subject_hash=refresh)
  self.assertEqual(calls,[])
 def test_plan_preview_classe_ecriture(self):
  self.assert_refused({"command_id":"c","action":"plan_preview","args":{}},
   "subject_unbound",bound_subject_hash=HASH_A)
 def test_refresh_exception_aucune_fuite(self):
  def refresh(): raise RuntimeError("/home/user/secret")
  posted=self.assert_refused(l2_write(),"subject_unbound",
   refresh_subject_hash=refresh)
  self.assertNotIn("secret",json.dumps(posted))
  self.assert_refused(l2_read(),"subject_unbound",
   refresh_subject_hash=refresh)  # pas de lecture degradee
 def test_lie_refresh_echoue_refuse_meme_lecture(self):
  # Présent mais faux vs liaison connue + refresh impossible :
  # fail-closed, lecture comprise.
  self.assert_refused(l2_read(subject_hash=HASH_B),"subject_unbound",
   bound_subject_hash=HASH_A,refresh_subject_hash=lambda:None)
 def test_migration_lecture_par_refresh_executee(self):
  # Appairage anterieur a L2 : le serveur descend le hash, le refresh
  # authentifie lie l'appareil, la lecture complete s'execute.
  r,ran,_=self.run_cmd(l2_read(),refresh_subject_hash=lambda:HASH_A)
  self.assertEqual(r["status"],"done"); self.assertEqual(ran,["project_list"])
 def test_tool_action_incoherent_refuse(self):
  # Downgrade par classification : tool et action doivent designer
  # le meme outil, jamais le champ le plus permissif.
  for cmd in (l2_read(tool="yourcut.render_create"),
              l2_write(tool="yourcut.project_list"),
              l2_read(tool=123),l2_read(tool=["yourcut.project_list"])):
   self.assert_refused(cmd,"invalid_command",bound_subject_hash=HASH_A)
  r,ran,_=self.run_cmd(l2_read(tool="yourcut.project_list"),
   bound_subject_hash=HASH_A)
  self.assertEqual(r["status"],"done")
 def test_malformes_sans_crash_refus_types(self):
  # Cycle12 : chaque malforme est un refus type poste, jamais un
  # crash laissant la commande empoisonnee re-pollee en boucle.
  for bad in ([[]],[{"x":1}],["quantum:yourcut:read",[]],
              ["quantum:yourcut:read","wiki:read"],{"a":1}):
   self.assert_refused(l2_read(granted_scopes=bad),"insufficient_scope",
    bound_subject_hash=HASH_A)
  self.assert_refused(l2_write(
   granted_scopes=[[],"quantum:yourcut:write"]),"insufficient_scope",
   bound_subject_hash=HASH_A)
  # expires_at entier enorme : OverflowError avant cycle12
  self.assert_refused(l2_read(expires_at=10**400),"invalid_command",
   bound_subject_hash=HASH_A)
  self.assert_refused(l2_read(expires_at=-(10**400)),"command_expired",
   bound_subject_hash=HASH_A)
 def test_details_erreur_non_hashables_sans_crash(self):
  posted=[]
  def execute(a,args):
   raise relay.RelayError("approval_required",
    {"approval_level":["x"],"action":{"y":1}})
  r=poll_once("yc_1","tok",execute,opener=opener_for(
   {"command":l2_read()},posted),bound_subject_hash=HASH_A,
   now_fn=lambda:NOW)
  self.assertEqual(r["status"],"failed")
  self.assertEqual(posted[0]["result"]["error"],
                   {"code":"approval_required"})
 def test_json_et_resultat_profondement_imbriques_sans_crash(self):
  deep=b'{"command":'+b"["*100000+b"]"*100000+b"}"
  with self.assertRaises(relay.RelayError) as cm:
   poll_once("yc_1","tok",lambda a,args:{},
    opener=lambda req,timeout=0:Resp(deep))
  self.assertEqual(cm.exception.code,"invalid_response")
  nested={};cur=nested
  for _ in range(100000): cur["x"]={};cur=cur["x"]
  posted=[]
  r=poll_once("yc_1","tok",lambda a,args:nested,opener=opener_for(
   {"command":l2_read()},posted),bound_subject_hash=HASH_A,
   now_fn=lambda:NOW)
  self.assertEqual(r["status"],"failed")
  self.assertEqual(posted[0]["result"]["error"]["code"],"invalid_result")
 def test_fetch_subject_hash_valide_echo_et_format(self):
  def opener(req,timeout=0):
   self.assertTrue(req.full_url.endswith("/yourcut/device/subject-hash"))
   self.assertEqual(req.headers.get("Authorization"),"Bearer tok")
   return Resp({"device_id":"yc_1","subject_hash":HASH_A,
                "subject_fingerprint":HASH_A[:12]})
  self.assertEqual(relay.fetch_subject_hash("yc_1","tok",opener=opener),HASH_A)
  for resp in ({"device_id":"autre","subject_hash":HASH_A},
               {"device_id":"yc_1","subject_hash":"xyz"},
               {"device_id":"yc_1"}):
   with self.assertRaises(relay.RelayError) as cm:
    relay.fetch_subject_hash("yc_1","tok",
     opener=lambda req,timeout=0,r=resp:Resp(r))
   self.assertEqual(cm.exception.code,"invalid_response")
 def test_fenetre_expiration_600_plus_grace_60(self):
  # Agent-20 (agent-18 §2) : plafond 660 s (TTL 600 + grâce horloge
  # 60), plus 3600. +600/+660 exécutés, +661/+1800/+3600 refusés.
  for ahead in (600,660):
   r,ran,_=self.run_cmd(l2_read(expires_at=NOW+ahead),
    bound_subject_hash=HASH_A)
   self.assertEqual(r["status"],"done",ahead)
   self.assertEqual(ran,["project_list"],ahead)
  for ahead in (661,1800,3600):
   self.assert_refused(l2_read(expires_at=NOW+ahead),
    "invalid_command",bound_subject_hash=HASH_A)
 def test_idle_relay_warning_surface_allowliste(self):
  # Agent-20 (agent-18 §3.2) : idle nommé, motif étranger ignoré.
  r=poll_once("yc_1","tok",lambda a,args:{},
   opener=opener_for({"status":"idle","command":None,
    "relay_warning":"device_subject_corrupt",
    "relay_warnings":["device_subject_corrupt","motif_invente",42]}))
  self.assertEqual(r,{"status":"idle",
   "relay_warning":"device_subject_corrupt",
   "relay_warnings":["device_subject_corrupt"]})
  r=poll_once("yc_1","tok",lambda a,args:{},
   opener=opener_for({"status":"idle","command":None,
    "relay_warning":"queue_corrupt_purged"}))
  self.assertEqual(r["relay_warning"],"queue_corrupt_purged")
  r=poll_once("yc_1","tok",lambda a,args:{},
   opener=opener_for({"status":"idle","command":None}))
  self.assertEqual(r,{"status":"idle"})
 def test_subject_hash_unavailable_relaye_type(self):
  body=json.dumps({"error":{"code":"subject_hash_unavailable"}}).encode()
  def opener(req,timeout=0):
   raise urllib.error.HTTPError(req.full_url,400,"x",{},io.BytesIO(body))
  with self.assertRaises(relay.RelayError) as cm:
   relay.fetch_subject_hash("yc_1","tok",opener=opener)
  self.assertEqual(cm.exception.code,"subject_hash_unavailable")

class L2Cycle16F1F2F3Tests(unittest.TestCase):
 # Cycle16 agent-08 : F1 horloge re-evaluee apres refresh, F2 newline
 # refuse (hash + famille regex), F3 warning pepper allowliste joint
 # au refus a file non vide. Aucun hash/secret dans les sorties.
 def run_poll(self,poll,posted=None,**kw):
  ran=[];posted=[] if posted is None else posted
  kw.setdefault("now_fn",lambda:NOW)
  r=poll_once("yc_1","tok",lambda a,args:ran.append(a) or {"ok":1},
   opener=opener_for(poll,posted),**kw)
  return r,ran,posted
 def test_f1_refresh_depasse_expiration_refuse_sans_executer(self):
  clock={"now":NOW}
  def refresh():
   clock["now"]=NOW+29;return HASH_A
  r,ran,posted=self.run_poll(
   {"command":l2_read(expires_at=NOW+1)},
   refresh_subject_hash=refresh,now_fn=lambda:clock["now"])
  self.assertEqual(r["status"],"failed");self.assertEqual(ran,[])
  self.assertEqual(posted[0]["result"]["error"]["code"],"command_expired")
 def test_f1_refresh_lent_mais_avant_expiration_execute(self):
  clock={"now":NOW}
  def refresh():
   clock["now"]=NOW+29;return HASH_A
  r,ran,posted=self.run_poll(
   {"command":l2_read(expires_at=NOW+60)},
   refresh_subject_hash=refresh,now_fn=lambda:clock["now"])
  self.assertEqual(r["status"],"done");self.assertEqual(ran,["project_list"])
 def test_f1_horloge_recule_pendant_refresh_fenetre_rejugee(self):
  clock={"now":NOW}
  def refresh():
   clock["now"]=NOW-10;return HASH_A
  r,ran,posted=self.run_poll(
   {"command":l2_read(expires_at=NOW+660)},
   refresh_subject_hash=refresh,now_fn=lambda:clock["now"])
  self.assertEqual(r["status"],"failed");self.assertEqual(ran,[])
  self.assertEqual(posted[0]["result"]["error"]["code"],"invalid_command")
 def test_f1_refresh_echoue_apres_expiration_code_exact(self):
  clock={"now":NOW}
  def refresh():
   clock["now"]=NOW+29;return None
  r,ran,posted=self.run_poll(
   {"command":l2_read(expires_at=NOW+1)},
   refresh_subject_hash=refresh,now_fn=lambda:clock["now"])
  self.assertEqual(r["status"],"failed");self.assertEqual(ran,[])
  self.assertEqual(posted[0]["result"]["error"]["code"],"command_expired")
 def test_f2_hash_newline_refuse_partout(self):
  self.assertTrue(relay.valid_subject_hash(HASH_A))
  for bad in (HASH_A+"\n",HASH_A+"\r","\n"+HASH_A,HASH_A+" "):
   self.assertFalse(relay.valid_subject_hash(bad),repr(bad))
  # commande au hash newline : malforme, aucun refresh tente
  calls=[]
  r,ran,posted=self.run_poll(
   {"command":l2_read(subject_hash=HASH_A+"\n")},
   bound_subject_hash=HASH_A,
   refresh_subject_hash=lambda:calls.append(1) or HASH_A)
  self.assertEqual(ran,[]);self.assertEqual(calls,[])
  self.assertEqual(posted[0]["result"]["error"]["code"],"subject_unbound")
  # endpoint subject-hash rendant la forme newline : jamais liee
  with self.assertRaises(relay.RelayError) as cm:
   relay.fetch_subject_hash("yc_1","tok",opener=lambda req,timeout=0:Resp(
    {"device_id":"yc_1","subject_hash":HASH_A+"\n"}))
  self.assertEqual(cm.exception.code,"invalid_response")
 def test_f2_famille_regex_newline_refusee(self):
  class E(Exception): code="plan_not_approved\n"
  self.assertEqual(relay._safe_error_code(E()),"backend_error")
  class E2(Exception):
   code="approval_required"
   details={"approval_request_id":"req_abc\n",
    "missing_scope":"quantum:yourcut:write\n","missing":["ok\n"]}
  self.assertEqual(relay._safe_error_details(E2()),{})
 def test_f3_pepper_warning_joint_au_refus_file_non_vide(self):
  r,ran,posted=self.run_poll(
   {"command":l2_read(subject_hash=None),
    "relay_warning":"subject_hash_unavailable",
    "relay_warnings":["subject_hash_unavailable","motif_invente",42]},
   bound_subject_hash=HASH_A)
  self.assertEqual(r["status"],"failed");self.assertEqual(ran,[])
  error=posted[0]["result"]["error"]
  self.assertEqual(error["code"],"subject_unbound")
  self.assertEqual(error["relay_warning"],"subject_hash_unavailable")
  self.assertEqual(error["relay_warnings"],["subject_hash_unavailable"])
  self.assertEqual(r["relay_warning"],"subject_hash_unavailable")
  self.assertNotIn("motif_invente",json.dumps(posted))
  self.assertNotIn(HASH_A,json.dumps(posted))
 def test_f3_sans_warning_aucune_cle_ajoutee(self):
  r,ran,posted=self.run_poll({"command":l2_read(subject_hash=None)},
   bound_subject_hash=HASH_A)
  self.assertNotIn("relay_warning",r)
  self.assertNotIn("relay_warning",posted[0]["result"]["error"])
 def test_f3_warning_invente_seul_ignore(self):
  r,ran,posted=self.run_poll(
   {"command":l2_read(subject_hash=None),
    "relay_warning":"pepper_absent_chez_moi"},
   bound_subject_hash=HASH_A)
  self.assertNotIn("relay_warning",r)
  self.assertNotIn("relay_warning",posted[0]["result"]["error"])
 def test_f3_warning_sur_commande_valide_retour_seul(self):
  r,ran,posted=self.run_poll(
   {"command":l2_read(),"relay_warning":"queue_corrupt_purged"},
   bound_subject_hash=HASH_A)
  self.assertEqual(r["status"],"done");self.assertEqual(ran,["project_list"])
  self.assertEqual(r["relay_warning"],"queue_corrupt_purged")
  self.assertNotIn("relay_warning",json.dumps(posted[0]["result"]))
if __name__=="__main__": unittest.main()
