"""Tests simulation recâblage agent_loop — émission TEST ONLY ici.

Seul ce fichier (et la fixture prototype qu'il importe) émet des
preuves : seed publique étiquetée, issuer ``test.invalid``, kid
``test-only-approval``. Le code simulé vérifie, il n'émet jamais.
Aucune E/S disque/réseau : horloges injectées, proof-file en texte.
"""
import base64
import json
import unittest
from pathlib import Path

from yourcut.catalogue.agent_loop_approval_sim import (
    IDS_CONDITIONNELS,
    AgentLoopSim,
    ErreurSimulation,
    analyser_proof_file,
    construire_chaine,
    evaluer_ids_conditionnels,
    simuler_ids_conditionnels,
)
from yourcut.catalogue.approval_verifier.tests.fixtures_test_only import (
    TEST_ISSUER,
    default_claims,
    mint_attacker_proof,
    mint_test_proof,
    test_jwks,
)
from yourcut.catalogue.approval_verifier.verifier import ApprovalVerifier

NOW = 1_700_000_000
ACTOR = "agent-1"


class Horloge:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return float(self.t)


def make_verifier(clock, **kw):
    kw.setdefault("issuer", TEST_ISSUER)
    kw.setdefault("jwks_source", test_jwks())
    kw.setdefault("clock", clock)
    return ApprovalVerifier(**kw)


def claims_pour(demande, now=NOW, **over):
    """Claims sur-ensemble plan §3 liés à la demande figée (TEST ONLY)."""
    claims = default_claims(
        now, plan_id=demande.ident, plan_hash=demande.hash_fige,
        project_id=demande.project_id, tool=demande.tool,
        approval_level=demande.approval_level, actor_id=demande.actor_id,
        nonce=f"jti-{demande.ident}-0001", jti=f"jti-{demande.ident}-0001",
        exp=min(now + 300, demande.expires_at),
        expires_at=min(now + 300, demande.expires_at))
    claims.update(over)
    return claims


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Horloge()
        self.loop = AgentLoopSim(actor_id=ACTOR,
                                 approval_verifier=make_verifier(self.clock),
                                 clock=self.clock)
        self.seq = 0

    def plan(self, loop=None, **kw):
        self.seq += 1
        kw.setdefault("plan_id", f"plan-{self.seq}")
        kw.setdefault("plan_hash", f"hash-{self.seq}")
        kw.setdefault("project_id", "proj-1")
        kw.setdefault("expires_at", NOW + 3600)
        (loop or self.loop).deposit_plan(**kw)
        return (loop or self.loop)._pending[kw["plan_id"]]

    def approve(self, demande, loop=None, now=NOW, mint=mint_test_proof,
                **over):
        proof = mint(claims_pour(demande, now=now, **over))
        (loop or self.loop).approve_via_proof_file(
            demande.ident, proof_file_text=proof + "\n")
        return proof

    def assertRefus(self, code, fn, *a, **kw):
        with self.assertRaises(ErreurSimulation) as cm:
            fn(*a, **kw)
        self.assertEqual(cm.exception.code, code)
        return cm.exception


class TestInjectionEtFailClosed(Base):
    def test_chaine_injection_main_server_loop_writepath(self):
        verifier = make_verifier(self.clock)
        server = construire_chaine(actor_id=ACTOR,
                                   approval_verifier=verifier,
                                   clock=self.clock)
        loop = server.agent_loop
        self.assertIs(loop.write_path.approval_verifier, verifier)
        self.assertIs(server.agent_loop, loop)  # construit une fois

    def test_sans_verificateur_preview_lecture_ok_apply_refuse(self):
        # État produit actuel : aucun point d'injection, fail-closed.
        server = construire_chaine(actor_id=ACTOR, clock=self.clock)
        loop = server.agent_loop
        demande = self.plan(loop=loop)
        self.assertEqual(len(loop.list_pending()), 1)
        self.assertIsNotNone(loop.pending(demande.ident))
        self.approve(demande, loop=loop)  # dépôt opaque accepté, non vérifié
        self.assertRefus("approval_unverified", loop.apply_plan,
                         demande.ident, demande.hash_fige,
                         tool="yourcut.clip_trim")
        self.assertEqual(loop.executions, [])
        self.assertIsNotNone(loop.pending(demande.ident))  # rien consommé
        # Action sans plan : même refus, exécuteur jamais appelé.
        loop.deposit_action(action="undo", approval_request_id="req-1",
                            action_hash="ahash-1", project_id="proj-1",
                            expires_at=NOW + 3600)
        demande_a = loop._pending["req-1"]
        self.approve(demande_a, loop=loop)
        appels = []
        self.assertRefus("approval_unverified", loop.execute_action,
                         "req-1", idempotency_key="k1",
                         executor=lambda: appels.append(1) or {})
        self.assertEqual(appels, [])

    def test_actor_user_interdit(self):
        self.assertRefus("invalid_argument", AgentLoopSim,
                         actor_id="user:alice")


class TestProofFile(Base):
    def test_analyser_proof_file(self):
        self.assertEqual(analyser_proof_file("  abc.def\n"), "abc.def")
        self.assertRefus("approval_proof_required", analyser_proof_file, None)
        for bad in ("", "pasdepoint", "a.b.c", "a b.c", ".sig", "body.",
                    "x" * 20000 + ".y", 42):
            with self.subTest(bad=str(bad)[:20]):
                self.assertRefus("approval_unverified",
                                 analyser_proof_file, bad)

    def test_approve_sans_proof_file_refus_honnete(self):
        demande = self.plan()
        exc = self.assertRefus("approval_proof_required",
                               self.loop.approve_via_proof_file,
                               demande.ident)
        self.assertIn("Quantum", exc.message)
        self.assertEqual(self.loop.executions, [])

    def test_approbateur_jamais_un_parametre(self):
        demande = self.plan()
        for kw in ({"approver_id": "user:alice"}, {"sub": "alice"}):
            with self.subTest(kw=kw):
                self.assertRefus("invalid_argument",
                                 self.loop.approve_via_proof_file,
                                 demande.ident, proof_file_text="a.b", **kw)

    def test_depot_affichage_non_verifie_et_idempotent(self):
        demande = self.plan()
        proof = mint_test_proof(claims_pour(demande))
        out = self.loop.approve_via_proof_file(
            demande.ident, proof_file_text=proof)
        self.assertFalse(out["display_unverified"]["verified"])
        self.assertEqual(out["display_unverified"]["sub"], "alice")
        out2 = self.loop.approve_via_proof_file(
            demande.ident, proof_file_text=proof)
        self.assertTrue(out2["idempotent"])
        # Preuve illisible : rien déposé par-dessus.
        self.assertRefus("approval_unverified",
                         self.loop.approve_via_proof_file, demande.ident,
                         proof_file_text="!!!.???")
        # Diff tronqué : dépôt refusé.
        tronque = self.plan(diff_truncated=True)
        self.assertRefus("diff_truncated",
                         self.loop.approve_via_proof_file, tronque.ident,
                         proof_file_text=mint_test_proof(
                             claims_pour(tronque)))


class TestPlanApply(Base):
    def test_plan_approuve_apply_double_verification_journal_propre(self):
        demande = self.plan()
        proof = self.approve(demande)
        out = self.loop.apply_plan(demande.ident, demande.hash_fige,
                                   tool="yourcut.clip_trim")
        self.assertTrue(out["applied"])
        self.assertEqual(out["approver_id"], "user:alice")
        # Ingestion + revérification à l'apply (G4 : pas de jti consommé
        # par le vérificateur entre les deux).
        self.assertEqual(self.loop.write_path.verifications, 2)
        journal = json.dumps(self.loop.journal)
        self.assertNotIn(proof, journal)
        self.assertNotIn("session-test-only", journal)
        self.assertIn("sid_sha256", journal)
        # Usage unique : second apply et redépôt refusés.
        self.assertRefus("plan_not_found", self.loop.apply_plan,
                         demande.ident, demande.hash_fige)
        self.assertRefus("plan_not_found",
                         self.loop.approve_via_proof_file, demande.ident,
                         proof_file_text=proof)

    def test_plan_sans_preuve_ou_rejete_rien_consomme(self):
        demande = self.plan()
        self.assertRefus("plan_not_approved", self.loop.apply_plan,
                         demande.ident, demande.hash_fige)
        self.assertIsNotNone(self.loop.pending(demande.ident))
        self.loop.reject(demande.ident)
        self.assertRefus("plan_rejected", self.loop.apply_plan,
                         demande.ident, demande.hash_fige)
        self.assertEqual(self.loop.executions, [])
        # Une preuve fraîche après rejet efface le rejet (inbox cible).
        self.approve(demande)
        self.assertTrue(self.loop.apply_plan(
            demande.ident, demande.hash_fige)["applied"])

    def test_preuves_forgees_cross_plan_auto_approbation(self):
        demande = self.plan()
        autre = self.plan()
        cas = [
            ("forgée clé hors JWKS", mint_attacker_proof, {}),
            ("cross-plan", mint_test_proof,
             {"plan_id": autre.ident, "plan_hash": autre.hash_fige}),
            ("cross-scope", mint_test_proof,
             {"scope": "yourcut.export.publish.approve"}),
            ("outil écriture au lieu demande G1/T1", mint_test_proof,
             {"tool": "yourcut.clip_trim"}),
            ("niveau différent", mint_test_proof,
             {"approval_level": "enhanced", "amr": ["webauthn"]}),
            ("acteur différent", mint_test_proof, {"actor_id": "agent-2"}),
        ]
        for nom, mint, over in cas:
            with self.subTest(nom=nom):
                self.approve(demande, mint=mint, **over)
                with self.assertRaises(ErreurSimulation):
                    self.loop.apply_plan(demande.ident, demande.hash_fige)
                self.assertEqual(self.loop.executions, [])
                self.assertIsNotNone(self.loop.pending(demande.ident))
        # Claim altéré après signature.
        proof = mint_test_proof(claims_pour(demande))
        body, sig = proof.split(".")
        claims = json.loads(base64.urlsafe_b64decode(body + "=="))
        claims["sub"] = "mallory"
        claims["approver_id"] = "user:mallory"
        tampered = base64.urlsafe_b64encode(
            json.dumps(claims).encode()).rstrip(b"=").decode() + "." + sig
        self.loop.approve_via_proof_file(demande.ident,
                                         proof_file_text=tampered)
        self.assertRefus("approval_unverified", self.loop.apply_plan,
                         demande.ident, demande.hash_fige)
        # Auto-approbation signée.
        self.approve(demande, sub=ACTOR, approver_id=f"user:{ACTOR}",
                     nonce="jti-self-00001", jti="jti-self-00001")
        self.assertRefus("approval_self_approval", self.loop.apply_plan,
                         demande.ident, demande.hash_fige)
        self.assertEqual(self.loop.executions, [])

    def test_expiration_entre_depot_et_apply_puis_assertion_fraiche(self):
        demande = self.plan()
        self.approve(demande)  # exp NOW+300
        self.clock.t = NOW + 301  # expirée avant l'apply
        with self.assertRaises(ErreurSimulation) as cm:
            self.loop.apply_plan(demande.ident, demande.hash_fige)
        self.assertEqual(cm.exception.code, "approval_expired")
        self.assertEqual(self.loop.executions, [])
        self.assertIsNotNone(self.loop.pending(demande.ident))
        # Assertion fraîche (nouveau jti) sur le même plan : apply OK,
        # jamais de prolongation silencieuse de l'ancienne.
        self.approve(demande, now=NOW + 301, nonce="jti-frais-0001",
                     jti="jti-frais-0001")
        self.assertTrue(self.loop.apply_plan(
            demande.ident, demande.hash_fige)["applied"])

    def test_reverification_apply_echoue_plan_non_consomme(self):
        # Vérificateur callback G2 instable : OK à l'ingestion, KO à la
        # revérification (ex. rotation JWKS entre les deux) -> refus,
        # plan intact, assertion fraîche ensuite acceptée.
        etat = {"appels": 0}

        def callback(claims, proof, binding):
            etat["appels"] += 1
            return etat["appels"] != 2

        loop = AgentLoopSim(actor_id=ACTOR, approval_verifier=callback,
                            clock=self.clock)
        demande = self.plan(loop=loop)
        self.approve(demande, loop=loop)
        self.assertRefus("plan_not_approved", loop.apply_plan,
                         demande.ident, demande.hash_fige)
        self.assertEqual(loop.executions, [])
        self.assertIsNotNone(loop.pending(demande.ident))
        self.approve(demande, loop=loop, nonce="jti-frais-0002",
                     jti="jti-frais-0002")
        self.assertTrue(loop.apply_plan(demande.ident,
                                        demande.hash_fige)["applied"])

    def test_rejeu_nonce_sur_nouveau_plan(self):
        d1 = self.plan()
        self.approve(d1)
        self.loop.apply_plan(d1.ident, d1.hash_fige)
        d2 = self.plan()
        # Même jti que la preuve consommée, lié au nouveau plan : rejeu.
        self.approve(d2, nonce=f"jti-{d1.ident}-0001",
                     jti=f"jti-{d1.ident}-0001")
        self.assertRefus("approval_replay", self.loop.apply_plan,
                         d2.ident, d2.hash_fige)
        self.assertEqual(len(self.loop.executions), 1)

    def test_enhanced_step_up(self):
        demande = self.plan(approval_level="enhanced")
        self.approve(demande, amr=["pwd"])
        self.assertRefus("approval_step_up_required", self.loop.apply_plan,
                         demande.ident, demande.hash_fige,
                         approval_level="enhanced")
        self.approve(demande, amr=["pwd", "webauthn"],
                     nonce="jti-enh-000001", jti="jti-enh-000001")
        self.assertTrue(self.loop.apply_plan(
            demande.ident, demande.hash_fige,
            approval_level="enhanced")["applied"])

    def test_verificateur_production_epingle_refuse_double(self):
        # Issuer épinglé par défaut : le jeton du double est refusé.
        loop = AgentLoopSim(
            actor_id=ACTOR, clock=self.clock,
            approval_verifier=ApprovalVerifier(jwks_source=test_jwks(),
                                               clock=self.clock))
        demande = self.plan(loop=loop)
        self.approve(demande, loop=loop)
        self.assertRefus("approval_unverified", loop.apply_plan,
                         demande.ident, demande.hash_fige)
        self.assertEqual(loop.executions, [])


class TestActionsSansPlan(Base):
    def action(self, action="undo", ident="req-undo-1", **kw):
        kw.setdefault("action_hash", f"ahash-{ident}")
        kw.setdefault("project_id", "proj-1")
        kw.setdefault("expires_at", NOW + 3600)
        self.loop.deposit_action(action=action, approval_request_id=ident,
                                 **kw)
        return self.loop._pending[ident]

    def test_chaque_action_signee_executee_une_fois(self):
        for i, action in enumerate(
                ("undo", "redo", "snapshot", "create_project")):
            with self.subTest(action=action):
                demande = self.action(action, f"req-{action}")
                self.approve(demande)
                appels = []
                out = self.loop.execute_action(
                    demande.ident, idempotency_key=f"k-{action}",
                    executor=lambda a=action: appels.append(a)
                    or {"done": a})
                self.assertEqual(out["done"], action)
                self.assertEqual(appels, [action])
                # Rejeu idempotent : résultat stocké, pas de ré-exécution.
                out2 = self.loop.execute_action(
                    demande.ident, idempotency_key=f"k-{action}",
                    executor=lambda: appels.append("bis") or {})
                self.assertTrue(out2["replayed"])
                self.assertEqual(appels, [action])

    def test_create_project_exige_project_id_fige(self):
        # Le vérificateur refuse un claim project_id vide : la demande
        # de création doit figer l'id du projet à créer (constat A2).
        self.assertRefus("invalid_argument", self.loop.deposit_action,
                         action="create_project",
                         approval_request_id="req-create-0",
                         action_hash="ahash-create-0", project_id=None,
                         expires_at=NOW + 3600)
        demande = self.action("create_project", "req-create-1",
                              project_id="proj-nouveau")
        self.approve(demande)
        out = self.loop.execute_action(demande.ident,
                                       idempotency_key="k-create")
        self.assertEqual(out["action"], "create_project")

    def test_action_sans_preuve_forgee_cross_action(self):
        demande = self.action()
        appels = []
        self.assertRefus("plan_not_approved", self.loop.execute_action,
                         demande.ident, idempotency_key="k0",
                         executor=lambda: appels.append(1) or {})
        self.approve(demande, mint=mint_attacker_proof)
        self.assertRefus("approval_unverified", self.loop.execute_action,
                         demande.ident, idempotency_key="k0",
                         executor=lambda: appels.append(1) or {})
        autre = self.action("snapshot", "req-snap-1")
        self.approve(demande, plan_id=autre.ident,
                     plan_hash=autre.hash_fige, tool=autre.tool)
        with self.assertRaises(ErreurSimulation):
            self.loop.execute_action(
                demande.ident, idempotency_key="k0",
                executor=lambda: appels.append(1) or {})
        self.assertEqual(appels, [])
        self.assertIsNotNone(self.loop.pending(demande.ident))


class TestIdsConditionnels(Base):
    def test_scenarios_ids_mais_statut_inchange(self):
        out = simuler_ids_conditionnels(
            lambda demande: mint_test_proof(claims_pour(demande)),
            approval_verifier=make_verifier(self.clock), actor_id=ACTOR,
            clock=self.clock, expires_at=NOW + 3600)
        self.assertTrue(out["simulation_ok"])
        self.assertEqual(sorted(out["resultats"]), [135, 136, 137, 138,
                                                    139, 585])
        self.assertEqual(len(out["executions"]), 6)
        self.assertEqual(out["verifications"], 12)  # 2 par apply
        for ident_id, meta in IDS_CONDITIONNELS.items():
            self.assertEqual(out["resultats"][ident_id]["ai_tool"],
                             meta["ai_tool"])
        # La simulation seule ne re-prouve rien.
        self.assertEqual(out["ids"]["statut"], "conditionnel_non_reprouve")
        self.assertEqual(out["ids"]["totaux_si_retrogrades"]
                         ["disponible_prouvee_ia"], 10)

    def test_evaluer_ids_portes(self):
        self.assertEqual(
            evaluer_ids_conditionnels(simulation_ok=True).statut,
            "conditionnel_non_reprouve")
        self.assertEqual(
            evaluer_ids_conditionnels(
                simulation_ok=True, suite_agent_loop_verte=True).statut,
            "reprouvable_par_double_etiquete_pas_en_production")
        self.assertEqual(
            evaluer_ids_conditionnels(
                simulation_ok=True, suite_agent_loop_verte=True,
                emission_quantum_reelle=True).statut,
            "reprouvable_en_production")
        self.assertEqual(
            evaluer_ids_conditionnels(
                simulation_ok=False, suite_agent_loop_verte=True,
                emission_quantum_reelle=True).statut,
            "conditionnel_non_reprouve")


class TestGardes(unittest.TestCase):
    def test_aucune_emission_ni_produit_dans_le_simulateur(self):
        racine = Path(__file__).parent
        for nom in ("simulateur.py", "__init__.py"):
            texte = (racine / nom).read_text(encoding="utf-8")
            for interdit in ("mint_", "ed25519_sign", "_scalarmult",
                             "fixtures_test_only", "approval_key",
                             "local_approver_id", "from yourcut.mcp", "import yourcut.mcp",
                             "test.invalid", "test-only-approval"):
                with self.subTest(fichier=nom, interdit=interdit):
                    self.assertNotIn(interdit, texte)

    def test_resume_serialisable_sans_preuve(self):
        clock = Horloge()
        loop = AgentLoopSim(actor_id=ACTOR,
                            approval_verifier=make_verifier(clock),
                            clock=clock)
        loop.deposit_plan(plan_id="plan-r", plan_hash="hash-r",
                          project_id="proj-1", expires_at=NOW + 3600)
        demande = loop._pending["plan-r"]
        proof = mint_test_proof(claims_pour(demande))
        loop.approve_via_proof_file("plan-r", proof_file_text=proof)
        loop.apply_plan("plan-r", "hash-r", tool="yourcut.clip_trim")
        resume = json.dumps(loop.resume())
        self.assertNotIn(proof, resume)
        self.assertNotIn("session-test-only", resume)


if __name__ == "__main__":
    unittest.main()
