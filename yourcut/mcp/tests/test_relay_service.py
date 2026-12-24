import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.relay import RelayError
from yourcut.mcp.relay_service import LocalExecutor, RelayService
from yourcut.mcp.system_vault import SystemVault
from yourcut.mcp.tests.test_system_vault import FakeRunner


def make_service(tmp, **kw):
    runner = FakeRunner()
    vault = SystemVault(platform="linux", runner=runner,
                        which=lambda name: "/usr/bin/secret-tool")
    return RelayService(tmp, vault=vault, sleep_fn=lambda s: None, **kw), runner


class PairingTests(unittest.TestCase):
    def test_pair_jeton_coffre_seul_etat_sans_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, runner = make_service(
                tmp, claim_fn=lambda code, device_name: {
                    "device_id": "yc_1", "device_token": "jeton-secret"})
            result = svc.pair("CODE-1234")
            self.assertEqual(result, {"status": "paired",
                                      "device_id": "yc_1",
                                      "subject_bound": False,
                                      "subject_fingerprint": None})
            state = Path(tmp, "quantum-connection.json").read_text()
            self.assertNotIn("jeton-secret", state)
            self.assertNotIn("CODE-1234", state)
            status = svc.status()
            self.assertTrue(status["paired"])
            self.assertTrue(status["token_in_vault"])
            self.assertNotIn("jeton-secret", json.dumps(status))
            self.assertEqual(status["scopes_prepared"],
                             ["quantum:yourcut:read", "quantum:yourcut:write"])

    def test_pair_sans_coffre_refuse_avant_reseau(self):
        with tempfile.TemporaryDirectory() as tmp:
            called = []
            vault = SystemVault(platform="linux", runner=FakeRunner(),
                                which=lambda name: None)
            svc = RelayService(tmp, vault=vault,
                               claim_fn=lambda *a, **k: called.append(1))
            with self.assertRaises(RelayError) as cm:
                svc.pair("CODE-1234")
            self.assertEqual(cm.exception.code, "vault_unavailable")
            self.assertEqual(called, [])  # code à usage unique non brûlé

    def test_pair_reponse_invalide(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _ = make_service(tmp, claim_fn=lambda code, device_name: {})
            with self.assertRaises(RelayError) as cm:
                svc.pair("CODE-1234")
            self.assertEqual(cm.exception.code, "invalid_response")
            self.assertFalse(svc.status()["paired"])

    def test_etat_profondement_imbrique_sans_crash(self):
        # Cycle12 : état local pathologique = non appairé, pas un
        # RecursionError au démarrage du service.
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "quantum-connection.json").write_bytes(
                b'{"x":' + b"[" * 100000 + b"]" * 100000 + b"}")
            svc, _ = make_service(tmp)
            self.assertFalse(svc.status()["paired"])
            self.assertFalse(svc.status()["subject_bound"])

    def test_unpair_local_honnete(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _ = make_service(
                tmp, claim_fn=lambda code, device_name: {
                    "device_id": "yc_1", "device_token": "t"})
            svc.pair("CODE-1234")
            result = svc.unpair()
            self.assertTrue(result["vault_entry_removed"])
            self.assertEqual(result["server_revocation"],
                             "not_performed_local_only")
            self.assertFalse(svc.status()["paired"])


class PollLoopTests(unittest.TestCase):
    def _paired(self, tmp, poll_fn):
        svc, _ = make_service(
            tmp, claim_fn=lambda code, device_name: {
                "device_id": "yc_1", "device_token": "t"},
            poll_fn=poll_fn)
        svc.pair("CODE-1234")
        return svc

    def test_boucle_bornee_et_backoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcomes = iter([{"status": "done"}, RuntimeError("down"),
                             {"status": "idle"}, {"status": "failed"}])

            def poll(device_id, token, execute, **kw):
                self.assertEqual(token, "t")  # relu du coffre, jamais loggé
                item = next(outcomes)
                if isinstance(item, Exception):
                    raise item
                return item

            svc = self._paired(tmp, poll)
            result = svc.poll_loop(lambda a, args: {}, max_cycles=4)
            self.assertEqual(result, {"cycles": 4, "done": 1, "failed": 1,
                                      "errors": 1})

    def test_non_appaire_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _ = make_service(tmp)
            with self.assertRaises(RelayError) as cm:
                svc.poll_loop(lambda a, args: {}, max_cycles=1)
            self.assertEqual(cm.exception.code, "not_paired")


class FakeServer:
    def __init__(self):
        self.calls = []

    def handle(self, message):
        self.calls.append(message)
        if message["method"] == "initialize":
            return {"jsonrpc": "2.0", "id": message["id"],
                    "result": {"protocolVersion": "2025-06-18"}}
        name = message["params"]["name"]
        if name == "yourcut.project_list":
            payload, is_error = {"projects": []}, False
        elif name == "yourcut.render_create":
            payload = {"error": {"code": "approval_required",
                                 "approval_request_id": "req_test1",
                                 "approval_level": "enhanced",
                                 "action": "render_create"}}
            is_error = True
        else:
            payload = {"error": {"code": "project_not_found"}}
            is_error = True
        return {"jsonrpc": "2.0", "id": message["id"],
                "result": {"structuredContent": payload, "isError": is_error}}


class LocalExecutorTests(unittest.TestCase):
    def test_lecture_deleguee_au_serveur_local(self):
        server = FakeServer()
        executor = LocalExecutor(server)
        self.assertEqual(executor("project_list", {}), {"projects": []})
        # Initialize paresseux, acteur stable, une seule fois.
        self.assertEqual(server.calls[0]["method"], "initialize")
        self.assertEqual(
            server.calls[0]["params"]["clientInfo"]["name"],
            "yourcut-relay-quantum")
        self.assertEqual(server.calls[1]["params"]["name"],
                         "yourcut.project_list")

    def test_reponse_locale_malformee_sans_crash(self):
        # Cycle12 : result/error non-objet = backend_error typé,
        # jamais un AttributeError sans résultat posté.
        for resp in ({"result": [1]}, {"result": "x"},
                     {"result": {"structuredContent": {"error": "boom"},
                                 "isError": True}},
                     {"result": {"structuredContent": {"error": [1]},
                                 "isError": True}}):
            class S:
                def handle(self, m, resp=resp):
                    return {"result": {}} if m["method"] == "initialize" \
                        else resp
            with self.assertRaises(RelayError) as cm:
                LocalExecutor(S())("project_list", {})
            self.assertEqual(cm.exception.code, "backend_error")

    def test_erreur_outil_code_stable(self):
        executor = LocalExecutor(FakeServer())
        with self.assertRaises(RelayError) as cm:
            executor("timeline_get", {"project_id": "x"})
        self.assertEqual(cm.exception.code, "project_not_found")

    def test_plan_apply_distant_refuse_sans_approbation_locale(self):
        server = FakeServer()
        executor = LocalExecutor(server)
        with self.assertRaises(RelayError) as cm:
            executor("plan_apply", {"project_id": "p", "approved": True,
                                    "approval_hash": "0" * 64,
                                    "operations": []})
        self.assertEqual(cm.exception.code, "local_approval_required")
        self.assertEqual(server.calls, [])  # rien n'a été exécuté

    def test_action_inconnue_refusee(self):
        executor = LocalExecutor(FakeServer())
        with self.assertRaises(RelayError) as cm:
            executor("command_run", {})
        self.assertEqual(cm.exception.code, "unsupported_action")

    def test_outils_enregistres_delegues(self):
        # Chaque capacité atteint le serveur local sous son nom réel ;
        # l'erreur métier du faux serveur prouve la délégation.
        from yourcut.mcp import relay as relay_mod
        server = FakeServer()
        executor = LocalExecutor(server)
        for action in relay_mod.CAPABILITIES:
            with self.subTest(action=action):
                try:
                    executor(action, {})
                except RelayError as exc:
                    self.assertIn(exc.code, ("project_not_found",
                                             "approval_required"))
        names = [c["params"]["name"] for c in server.calls
                 if c["method"] == "tools/call"]
        self.assertEqual(names, ["yourcut." + a
                                 for a in relay_mod.CAPABILITIES])

    def test_details_approbation_preserves(self):
        executor = LocalExecutor(FakeServer())
        with self.assertRaises(RelayError) as cm:
            executor("render_create", {"project_id": "p"})
        self.assertEqual(cm.exception.code, "approval_required")
        self.assertEqual(cm.exception.details["approval_request_id"],
                         "req_test1")
        self.assertEqual(cm.exception.details["approval_level"],
                         "enhanced")

    def test_auto_approbation_refusee_avant_serveur(self):
        server = FakeServer()
        executor = LocalExecutor(server)
        for key in ("approved", "approval_hash", "consent"):
            with self.subTest(key=key):
                with self.assertRaises(RelayError) as cm:
                    executor("clip_trim", {"project_id": "p", key: True})
                self.assertEqual(cm.exception.code, "invalid_argument")
        self.assertEqual(server.calls, [])

    def test_canoniques_non_alignes_tool_not_exposed(self):
        # Enregistré au registre mais absent de la table des scopes :
        # refus typé distinct, rien délégué (fail-closed). Ensemble
        # calculé dynamiquement (vide quand tâche 6 est alignée).
        from yourcut.mcp import relay_service
        from yourcut.mcp.registry import ENTREES
        from yourcut.mcp.scopes import TOOL_SCOPES
        attendus = {e.nom for e in ENTREES if e.registered
                    and e.nom_complet not in TOOL_SCOPES}
        self.assertEqual(set(relay_service._NOT_EXPOSED), attendus)
        server = FakeServer()
        executor = LocalExecutor(server)
        for action in sorted(attendus):
            with self.subTest(action=action):
                with self.assertRaises(RelayError) as cm:
                    executor(action, {})
                self.assertEqual(cm.exception.code, "tool_not_exposed")
        self.assertEqual(server.calls, [])
        # Hors registre gelé : unsupported_action. (34/34 canoniques
        # branchés depuis publish_*, 2026-12-22 : publish_create est
        # une capacité relais, paquet local approuvé côté appareil.)
        with self.assertRaises(RelayError) as cm:
            executor("invente_create", {})
        self.assertEqual(cm.exception.code, "unsupported_action")


class PauseTests(unittest.TestCase):
    def test_pause_persistee_bloque_polling_avant_reseau(self):
        with tempfile.TemporaryDirectory() as tmp:
            polled = []
            svc, _ = make_service(
                tmp, claim_fn=lambda code, device_name: {
                    "device_id": "yc_1", "device_token": "t"},
                poll_fn=lambda *a, **k: polled.append(1) or {"status": "idle"})
            svc.pair("CODE-1234")
            self.assertFalse(svc.status()["paused"])
            from yourcut.mcp import relay as relay_mod
            self.assertEqual(svc.status()["capabilities_count"],
                             len(relay_mod.CAPABILITIES))
            svc.pause()
            # Nouvelle instance : la pause survit au redémarrage.
            svc2, _ = make_service(tmp)
            self.assertTrue(svc2.status()["paused"])
            with self.assertRaises(RelayError) as cm:
                svc.poll_loop(lambda a, args: {}, max_cycles=1)
            self.assertEqual(cm.exception.code, "relay_paused")
            self.assertEqual(polled, [])
            svc.resume()
            self.assertFalse(svc.status()["paused"])
            result = svc.poll_loop(lambda a, args: {}, max_cycles=1)
            self.assertEqual(result["cycles"], 1)


class BoutEnBoutReelTests(unittest.TestCase):
    """Vrai McpServer local : écriture distante seulement après
    approbation locale exacte (tâche 3 consommée, non modifiée)."""

    def test_project_create_approbation_locale_exacte(self):
        import os
        from unittest import mock

        from yourcut.mcp.scopes import SCOPE_WRITE
        from yourcut.mcp.server import McpServer

        with tempfile.TemporaryDirectory() as tmp:
            env = {"YOURCUT_APPROVAL_KEY_FILE":
                   str(Path(tmp) / "approval-device.key")}
            with mock.patch.dict(os.environ, env):
                server = McpServer(Path(tmp) / "bundles", [SCOPE_WRITE])
                executor = LocalExecutor(server)
                args = {"name": "Projet relais", "expected_revision": 0,
                        "idempotency_key": "relais-create-1"}
                # 1. Sans approbation : demande déposée, rien créé.
                with self.assertRaises(RelayError) as cm:
                    executor("project_create", args)
                self.assertEqual(cm.exception.code, "approval_required")
                request_id = cm.exception.details["approval_request_id"]
                self.assertEqual(
                    cm.exception.details["approval_level"], "enhanced")
                # Réémission avant approbation : toujours refusée.
                with self.assertRaises(RelayError) as cm:
                    executor("project_create",
                             {**args, "approval_request_id": request_id})
                self.assertEqual(cm.exception.code, "approval_required")
                # 2. Approbation humaine locale du hash exact.
                pending = server.agent_loop.inbox.pending(request_id)
                server.agent_loop.inbox.approve(
                    request_id, expected_hash=pending["action_hash"])
                # 3. Réémission : exécution unique, rejeu idempotent.
                result = executor(
                    "project_create",
                    {**args, "approval_request_id": request_id})
                self.assertIn("project_id", result)
                replay = executor(
                    "project_create",
                    {**args, "approval_request_id": request_id})
                self.assertEqual(replay["project_id"],
                                 result["project_id"])
                # Écriture plan sans plan approuvé : refus typé + champs.
                with self.assertRaises(RelayError) as cm:
                    executor("timeline_apply_operations",
                             {"project_id": result["project_id"],
                              "operations": [{
                                  "op": "caption.set",
                                  "params": {"caption_id": "cue_1",
                                             "start_ms": 0,
                                             "end_ms": 1000,
                                             "text": "Bonjour"}}]})
                self.assertEqual(cm.exception.code,
                                 "plan_approval_required")
                self.assertIn("plan_hash", cm.exception.details["missing"])
                # Voix routée adaptateur média, non provisionnée ici :
                # refus honnête nommé (canal approval_request_id,
                # plus de champs de plan).
                with self.assertRaises(RelayError) as cm:
                    executor("voice_generate",
                             {"project_id": result["project_id"],
                              "text": "Bonjour", "voice_id": "ff_siwis",
                              "language": "fr",
                              "expected_revision": 0,
                              "idempotency_key": "v1"})
                self.assertEqual(cm.exception.code, "write_not_available")
                self.assertEqual(cm.exception.details["approval_level"],
                                 "enhanced")
                server.close()


class LiaisonL2Tests(unittest.TestCase):
    """Liaison subject_hash persistée + migration par refresh (cycle11)."""

    HASH_A = "a" * 64
    HASH_B = "b" * 64

    def _svc(self, tmp, claim_extra=None, **kw):
        claim = {"device_id": "yc_1", "device_token": "t"}
        claim.update(claim_extra or {})
        svc, _ = make_service(
            tmp, claim_fn=lambda code, device_name: claim, **kw)
        return svc

    def test_pair_avec_hash_lie_sans_hash_complet_expose(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = self._svc(tmp, {"subject_hash": self.HASH_A})
            result = svc.pair("CODE-1234")
            self.assertEqual(result, {"status": "paired",
                                      "device_id": "yc_1",
                                      "subject_bound": True,
                                      "subject_fingerprint": "a" * 12})
            state = json.loads(Path(
                tmp, "quantum-connection.json").read_text())
            self.assertEqual(state["subject_hash"], self.HASH_A)
            status = svc.status()
            self.assertTrue(status["subject_bound"])
            self.assertEqual(status["subject_fingerprint"], "a" * 12)
            self.assertNotIn(self.HASH_A, json.dumps(status))
            self.assertNotIn(self.HASH_A, json.dumps(result))

    def test_pair_sans_hash_ou_malforme_appaire_non_lie(self):
        for extra in ({}, {"subject_hash": None},
                      {"subject_hash": "pas-un-hash"}):
            with tempfile.TemporaryDirectory() as tmp:
                svc = self._svc(tmp, extra)
                result = svc.pair("CODE-1234")  # code non brûlé
                self.assertFalse(result["subject_bound"])
                self.assertIsNone(result["subject_fingerprint"])
                self.assertTrue(svc.status()["paired"])
                self.assertFalse(svc.status()["subject_bound"])

    def test_migration_refresh_persiste_puis_cooldown(self):
        # Appareil appairé avant L2 : premier poll avec hash -> refresh
        # authentifié -> lié ; salve mismatch -> 1 tentative / 60 s.
        import time as _time
        from yourcut.mcp import relay as relay_mod
        with tempfile.TemporaryDirectory() as tmp:
            refresh_calls = []
            clock = [1000.0]

            def subject_hash_fn(device_id, token):
                refresh_calls.append((device_id, token))
                return self.HASH_A

            now = int(_time.time())
            commands = iter([
                {"command_id": "c1", "action": "project_list", "args": {},
                 "subject_hash": self.HASH_A,
                 "granted_scopes": ["quantum:yourcut:read"],
                 "expires_at": now + 600},
                {"command_id": "c2", "action": "render_create", "args": {},
                 "subject_hash": self.HASH_B,
                 "granted_scopes": ["quantum:yourcut:write"],
                 "expires_at": now + 600},
                {"command_id": "c3", "action": "render_create", "args": {},
                 "subject_hash": self.HASH_B,
                 "granted_scopes": ["quantum:yourcut:write"],
                 "expires_at": now + 600},
            ])
            posted = []

            def opener(req, timeout=0):
                if req.full_url.endswith("/poll"):
                    body = json.dumps(
                        {"command": next(commands)}).encode()
                else:
                    posted.append(json.loads(req.data))
                    body = b'{"ok":true}'
                return _Resp(body)

            svc = self._svc(
                tmp, subject_hash_fn=subject_hash_fn,
                monotonic_fn=lambda: clock[0],
                poll_fn=lambda d, t, e, **kw: relay_mod.poll_once(
                    d, t, e, opener=opener, **kw))
            svc.pair("CODE-1234")
            self.assertFalse(svc.status()["subject_bound"])
            ran = []
            result = svc.poll_loop(lambda a, args: ran.append(a) or {},
                                   max_cycles=3)
            # Lecture migrée exécutée ; 2 écritures hash étranger
            # refusées subject_unbound, rien exécuté pour elles.
            self.assertEqual(ran, ["project_list"])
            self.assertEqual(result["done"], 1)
            self.assertEqual(result["failed"], 2)
            self.assertEqual(
                [p["result"]["error"]["code"] for p in posted
                 if not p["ok"]],
                ["subject_unbound", "subject_unbound"])
            # Refresh tenté une seule fois malgré 3 commandes (cooldown).
            self.assertEqual(len(refresh_calls), 1)
            self.assertTrue(svc.status()["subject_bound"])
            self.assertEqual(svc.status()["subject_fingerprint"], "a" * 12)
            # Après cooldown, une nouvelle tentative est permise.
            clock[0] += 61
            self.assertEqual(
                svc._refresh_subject_hash("yc_1", "t"), self.HASH_A)
            self.assertEqual(len(refresh_calls), 2)

    def test_refresh_ne_ressuscite_pas_etat_efface(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = self._svc(
                tmp, subject_hash_fn=lambda d, t: self.HASH_A)
            svc.pair("CODE-1234")
            svc.unpair()
            self.assertIsNone(svc._refresh_subject_hash("yc_1", "t"))
            self.assertFalse(
                Path(tmp, "quantum-connection.json").exists())

    def test_adopt_device_hash_optionnel_valide(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _ = make_service(tmp)
            with self.assertRaises(RelayError) as cm:
                svc.adopt_device("yc_1", "t", subject_hash="malforme")
            self.assertEqual(cm.exception.code, "invalid_device")
            result = svc.adopt_device("yc_1", "t")
            self.assertFalse(result["subject_bound"])
            svc.pause()
            svc.resume()  # préserve l'état entier
            self.assertFalse(svc.status()["subject_bound"])
        with tempfile.TemporaryDirectory() as tmp:
            svc, _ = make_service(tmp)
            result = svc.adopt_device("yc_1", "t",
                                      subject_hash=self.HASH_A)
            self.assertTrue(result["subject_bound"])
            svc.pause()
            svc.resume()
            self.assertTrue(svc.status()["subject_bound"])
            svc.unpair()  # la liaison part avec l'état
            self.assertFalse(svc.status()["subject_bound"])


class _Resp:
    def __init__(self, body):
        self._body = body

    def read(self, n=-1):
        return self._body if n is None or n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class PollLoopWarningCycle16Tests(unittest.TestCase):
 # F3 : le warning allowliste remonte a on_cycle et au bilan, un motif
 # invente par un poll_fn quelconque est jete (re-assaini).
 def test_warning_allowliste_remonte_invente_jete(self):
  with tempfile.TemporaryDirectory() as tmp:
   outcomes=iter([
    {"status":"failed","relay_warning":"subject_hash_unavailable",
     "relay_warnings":["subject_hash_unavailable","motif_invente"]},
    {"status":"idle"}])
   svc,_=make_service(
    tmp,claim_fn=lambda code,device_name:{
     "device_id":"yc_1","device_token":"t"},
    poll_fn=lambda d,t,e,**kw:next(outcomes))
   svc.pair("CODE-1234")
   seen=[]
   result=svc.poll_loop(lambda a,args:{},max_cycles=2,on_cycle=seen.append)
   self.assertEqual(seen[0]["relay_warning"],"subject_hash_unavailable")
   self.assertEqual(seen[0]["relay_warnings"],["subject_hash_unavailable"])
   self.assertNotIn("relay_warning",seen[1])
   self.assertEqual(result["relay_warning"],"subject_hash_unavailable")
   self.assertNotIn("motif_invente",json.dumps(seen)+json.dumps(result))

if __name__ == "__main__":
    unittest.main()
