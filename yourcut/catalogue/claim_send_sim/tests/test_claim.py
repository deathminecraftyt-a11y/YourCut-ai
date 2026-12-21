"""Tests claim_send simulé. TEST ONLY : les preuves (création et envoi)
viennent du double étiqueté ``approval_verifier.tests.fixtures_test_only``
(seed publique, issuer réservé) ; le prototype ne minte rien et le
sender est un double compteur, aucun envoi réel. Stores en tmp.
"""
from __future__ import annotations

import dataclasses
import tempfile
import threading
import unittest
from pathlib import Path

from ...approval_chain_sim.chain import ApprovalChainSim
from ...approval_verifier.tests.fixtures_test_only import (
    TEST_ISSUER, default_claims, mint_test_proof, test_jwks,
)
from ...approval_verifier.verifier import ApprovalVerifier
from ...jobs_idempotence_v2.store import JobStoreV2
from ...jti_store_v2.durable import DurableJtiStore
from ..claim import (
    ClaimRefusal, ClaimSendSim, SendNotDeparted, SendUncertain,
)

NOW = 1_700_000_000
# TEST ONLY : clé publique de test du magasin jti tmp, aucun secret réel.
JTI_KEY = b"TEST ONLY claim send sim jti key 0123456789abcd"
PLAN = {"plan_id": "plan-1"}
DRAFT_ARGS = {"platform": "youtube", "account_id": "acct-1",
              "render_id": "render-1", "visibility": "private"}
PUBLIC_ARGS = dict(DRAFT_ARGS, visibility="public")
STATE = {"revision": 0}


class CountingSender:
    """Double sender : compte les appels, joue un script d'issues."""

    def __init__(self, *script):
        self.script = list(script) or ["pub-1"]
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        outcome = self.script.pop(0) if self.script else "pub-1"
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    @property
    def calls(self):
        return len(self.requests)


class ClaimSendTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.jti_path = root / "jti.json"
        self.jobs_path = str(root / "jobs.db")
        self.jti_store = DurableJtiStore.create(self.jti_path, JTI_KEY)
        self.job_store = JobStoreV2(self.jobs_path)
        self.verifier = ApprovalVerifier(
            issuer=TEST_ISSUER, jwks_source=test_jwks(),
            clock=lambda: NOW)
        self.chain = ApprovalChainSim(
            verifier=self.verifier, jti_store=self.jti_store,
            job_store=self.job_store, clock=lambda: NOW)
        self.sim = self._sim()
        self._n = 0

    def tearDown(self):
        self.job_store.close()
        self._tmp.cleanup()

    def _sim(self, verifier="default", jti_store=None, job_store=None):
        return ClaimSendSim(
            verifier=self.verifier if verifier == "default" else verifier,
            jti_store=jti_store or self.jti_store,
            job_store=job_store or self.job_store,
            clock=lambda: NOW)

    def _jti(self):
        self._n += 1
        return f"jti-{self._n:02d}-Ab3dEf7hJk9mNp2qRs"

    def _proof(self, prepared, jti=None, **over):
        jti = jti or self._jti()
        base = dict(
            plan_id=prepared.plan_id, plan_hash=prepared.binding_hash,
            project_id=prepared.project_id, tool=prepared.tool,
            approval_level=prepared.level, actor_id=prepared.actor_id,
            nonce=jti, jti=jti,
            amr=["webauthn"] if prepared.level == "enhanced" else ["pwd"])
        base.update(over)
        return mint_test_proof(default_claims(NOW, **base))

    def _prepared_job(self, args=DRAFT_ARGS, state=STATE, key="key-1",
                      tool="publish_create", actor_id="agent-1"):
        """Chaîne complète jusqu'à prepared ; renvoie (prepared, job,
        preuve de création déjà brûlée, ticket)."""
        prepared = self.chain.prepare(
            tool, args, state, PLAN, project_id="proj-1",
            actor_id=actor_id, idempotency_key=key, mode="publish")
        proof = None if prepared.level == "none" else self._proof(prepared)
        result = self.chain.execute(prepared, proof=proof,
                                    current_state=state)
        self.assertEqual(result.job["status"], "prepared")
        ticket = self.sim.register(prepared, result.job)
        return prepared, result.job, proof, ticket

    def assertRefusal(self, code, fn, stage=None):
        with self.assertRaises(ClaimRefusal) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)
        if stage is not None:
            self.assertEqual(ctx.exception.stage, stage)
        return ctx.exception

    # -- chemin heureux prepared -> sending -> sent -------------------------
    def test_plan_draft_claim_then_sent(self):
        prepared, job, _creation, ticket = self._prepared_job()
        sender = CountingSender("pub-42")
        proof = self._proof(prepared)
        result = self.sim.send(ticket, proof=proof, current_state=STATE,
                               sender=sender)
        self.assertEqual(result.outcome, "sent")
        self.assertEqual(result.job["status"], "sent")
        self.assertEqual(result.job["publish_id"], "pub-42")
        self.assertEqual(sender.calls, 1)
        request = sender.requests[0]
        self.assertEqual(request.job_id, job["job_id"])
        self.assertEqual(request.arguments, DRAFT_ARGS)
        self.assertEqual(result.trace, (
            "claim:level:plan", "job:prepared",
            "policy:reevaluated_at_claim", "proof:verified_at_claim",
            "jti:consumed_at_claim", "jti:verified_consumed",
            "job:claim_send:sending", "job:sent"))
        self.assertTrue(result.jti_fingerprint.startswith("hmac-sha256:"))
        self.assertNotIn(proof, repr(result))
        self.assertNotIn(ticket.token, repr(result))
        self.assertNotIn(proof, repr(request))

    def test_enhanced_public_step_up_at_claim(self):
        prepared, _job, _c, ticket = self._prepared_job(args=PUBLIC_ARGS)
        sender = CountingSender()
        jti = self._jti()
        self.assertRefusal(
            "approval_step_up_required",
            lambda: self.sim.send(
                ticket, proof=self._proof(prepared, jti=jti, amr=["pwd"]),
                current_state=STATE, sender=sender),
            stage="proof")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "prepared")
        # Même jti, preuve renforcée : rien n'a été brûlé.
        result = self.sim.send(
            ticket, proof=self._proof(prepared, jti=jti),
            current_state=STATE, sender=sender)
        self.assertEqual(result.outcome, "sent")

    def test_creation_proof_reuse_at_claim_is_replay(self):
        prepared, _job, creation_proof, ticket = self._prepared_job()
        sender = CountingSender()
        self.assertRefusal(
            "approval_replay",
            lambda: self.sim.send(ticket, proof=creation_proof,
                                  current_state=STATE, sender=sender),
            stage="jti")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.sim.send(
            ticket, proof=self._proof(prepared), current_state=STATE,
            sender=sender).outcome, "sent")

    def test_none_level_no_proof_and_proof_refused(self):
        _p, _job, _c, ticket = self._prepared_job(args={},
                                                  tool="publish_list")
        sender = CountingSender()
        self.assertRefusal(
            "proof_not_required_for_none_level",
            lambda: self.sim.send(ticket, proof="x.y", current_state=STATE,
                                  sender=sender),
            stage="proof")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.sim.send(ticket, current_state=STATE,
                                       sender=sender).outcome, "sent")

    # -- réévaluation au claim ----------------------------------------------
    def test_state_changed_same_level_refused_proof_not_burned(self):
        prepared, _job, _c, ticket = self._prepared_job()
        sender = CountingSender()
        proof = self._proof(prepared)
        self.assertRefusal(
            "binding_hash_changed",
            lambda: self.sim.send(ticket, proof=proof,
                                  current_state={"revision": 1},
                                  sender=sender),
            stage="policy_reevaluation_at_claim")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "prepared")
        # État revenu : la même preuve d'envoi passe, rien n'était brûlé.
        self.assertEqual(self.sim.send(
            ticket, proof=proof, current_state=STATE,
            sender=sender).outcome, "sent")

    def test_level_escalation_at_claim_refused(self):
        args = {"publish_id": "pub-0", "visibility": "private"}
        state = {"revision": 0, "current_visibility": "private"}
        prepared, _job, _c, ticket = self._prepared_job(
            args=args, state=state, tool="publish_update")
        self.assertEqual(prepared.level, "plan")
        sender = CountingSender()
        proof = self._proof(prepared)
        exposed = {"revision": 1, "current_visibility": "public"}
        self.assertRefusal(
            "level_changed_on_reevaluation",
            lambda: self.sim.send(ticket, proof=proof,
                                  current_state=exposed, sender=sender),
            stage="policy_reevaluation_at_claim")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.sim.send(
            ticket, proof=proof, current_state=state,
            sender=sender).outcome, "sent")

    def test_missing_proof_and_no_verifier_fail_closed(self):
        prepared, _job, _c, ticket = self._prepared_job()
        sender = CountingSender()
        self.assertRefusal(
            "approval_proof_required",
            lambda: self.sim.send(ticket, current_state=STATE,
                                  sender=sender),
            stage="proof")
        blind = self._sim(verifier=None)
        ticket2 = blind.register(prepared, {"job_id": ticket.job_id})
        self.assertRefusal(
            "approval_unverified",
            lambda: blind.send(ticket2, proof=self._proof(prepared),
                               current_state=STATE, sender=sender),
            stage="proof")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "prepared")

    def test_stale_expected_revision_refused_before_burning(self):
        prepared, _job, _c, ticket = self._prepared_job()
        sender = CountingSender()
        proof = self._proof(prepared)
        self.assertRefusal(
            "stale_state",
            lambda: self.sim.send(ticket, proof=proof, current_state=STATE,
                                  sender=sender, expected_revision=99),
            stage="claim_precheck")
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.sim.send(
            ticket, proof=proof, current_state=STATE,
            sender=sender).outcome, "sent")

    # -- ticket / IDOR ---------------------------------------------------------
    def test_forged_tampered_and_foreign_tickets_refused(self):
        prepared, job, _c, ticket = self._prepared_job()
        sender = CountingSender()
        forged = dataclasses.replace(ticket, token="0" * 32)
        tampered = dataclasses.replace(ticket, actor_id="agent-2")
        other_sim = self._sim()
        foreign = other_sim.register(prepared, job)
        for bad in (forged, tampered, foreign):
            with self.subTest(bad=bad):
                self.assertRefusal(
                    "unknown_send_ticket",
                    lambda bad=bad: self.sim.send(
                        bad, proof=self._proof(prepared),
                        current_state=STATE, sender=sender),
                    stage="claim")
        self.assertEqual(sender.calls, 0)
        # Register d'un job étranger à la demande : refusé.
        _p2, job2, _c2, _t2 = self._prepared_job(key="key-2")
        self.assertRefusal(
            "invalid_argument",
            lambda: self.sim.register(
                dataclasses.replace(prepared, actor_id="agent-2"), job2),
            stage="register")

    # -- échec avant départ -> prepared ---------------------------------------
    def test_not_departed_returns_prepared_then_fresh_proof_sends(self):
        prepared, _job, _c, ticket = self._prepared_job()
        sender = CountingSender(SendNotDeparted("validation locale"),
                               "pub-7")
        first_proof = self._proof(prepared)
        result = self.sim.send(ticket, proof=first_proof,
                               current_state=STATE, sender=sender)
        self.assertEqual(result.outcome, "send_failed_before_departure")
        self.assertEqual(result.job["status"], "prepared")
        self.assertEqual(result.job["error_code"],
                         "send_failed_before_departure")
        # La preuve du claim échoué est brûlée : nouvel envoi = nouvelle
        # approbation, pas de rejeu de la même preuve.
        self.assertRefusal(
            "approval_replay",
            lambda: self.sim.send(ticket, proof=first_proof,
                                  current_state=STATE, sender=sender),
            stage="jti")
        result = self.sim.send(ticket, proof=self._proof(prepared),
                               current_state=STATE, sender=sender)
        self.assertEqual((result.outcome, result.job["publish_id"]),
                         ("sent", "pub-7"))
        self.assertEqual(sender.calls, 2)  # 1 non-parti prouvé + 1 parti

    # -- send_uncertain sans renvoi ---------------------------------------------
    def _uncertain_ticket(self, sender):
        prepared, _job, _c, ticket = self._prepared_job()
        result = self.sim.send(ticket, proof=self._proof(prepared),
                               current_state=STATE, sender=sender)
        self.assertEqual(result.outcome, "send_uncertain")
        self.assertEqual(result.job["status"], "send_uncertain")
        return prepared, ticket

    def test_uncertain_no_resend_then_reconcile_not_sent(self):
        sender = CountingSender(SendUncertain("timeout"), "pub-9")
        prepared, ticket = self._uncertain_ticket(sender)
        self.assertRefusal(
            "send_uncertain_no_resend",
            lambda: self.sim.send(ticket, proof=self._proof(prepared),
                                  current_state=STATE, sender=sender),
            stage="claim_precheck")
        self.assertEqual(sender.calls, 1)  # aucun renvoi silencieux
        back = self.sim.reconcile(ticket, outcome="confirmed_not_sent")
        self.assertEqual((back.outcome, back.job["status"]),
                         ("reconciled_not_sent", "prepared"))
        result = self.sim.send(ticket, proof=self._proof(prepared),
                               current_state=STATE, sender=sender)
        self.assertEqual((result.outcome, result.job["publish_id"]),
                         ("sent", "pub-9"))

    def test_unknown_sender_exception_is_uncertain_and_sanitized(self):
        canary = "CANARY-SECRET-DO-NOT-LEAK"
        sender = CountingSender(RuntimeError(canary))
        prepared, _job, _c, ticket = self._prepared_job()
        result = self.sim.send(ticket, proof=self._proof(prepared),
                               current_state=STATE, sender=sender)
        self.assertEqual(result.outcome, "send_uncertain")
        self.assertNotIn(canary, repr(result))
        self.assertRefusal(
            "send_uncertain_no_resend",
            lambda: self.sim.send(ticket, proof=self._proof(prepared),
                                  current_state=STATE, sender=sender))
        self.assertEqual(sender.calls, 1)

    def test_invalid_publish_id_is_uncertain(self):
        sender = CountingSender("pas un id valide !!")
        _prepared, ticket = self._uncertain_ticket(sender)
        self.assertEqual(sender.calls, 1)
        done = self.sim.reconcile(ticket, outcome="confirmed_sent",
                                  publish_id="pub-reel-1")
        self.assertEqual((done.outcome, done.job["status"],
                          done.job["publish_id"]),
                         ("reconciled_sent", "sent", "pub-reel-1"))

    def test_reconcile_guards(self):
        prepared, _job, _c, ticket = self._prepared_job()
        self.assertRefusal(
            "invalid_transition",
            lambda: self.sim.reconcile(ticket,
                                       outcome="confirmed_not_sent"),
            stage="reconcile")
        sender = CountingSender(SendUncertain())
        self.sim.send(ticket, proof=self._proof(prepared),
                      current_state=STATE, sender=sender)
        self.assertRefusal(
            "invalid_argument",
            lambda: self.sim.reconcile(ticket, outcome="confirmed_sent"),
            stage="reconcile")
        self.assertRefusal(
            "invalid_argument",
            lambda: self.sim.reconcile(ticket,
                                       outcome="confirmed_not_sent",
                                       publish_id="pub-x"),
            stage="reconcile")
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "send_uncertain")

    # -- already_sent / redémarrage ----------------------------------------------
    def test_already_sent_retry_never_resends_nor_burns(self):
        prepared, _job, _c, ticket = self._prepared_job()
        sender = CountingSender("pub-1")
        self.sim.send(ticket, proof=self._proof(prepared),
                      current_state=STATE, sender=sender)
        retry_proof = self._proof(prepared)
        again = self.sim.send(ticket, proof=retry_proof,
                              current_state={"revision": 99}, sender=sender)
        self.assertEqual((again.outcome, again.job["publish_id"]),
                         ("already_sent", "pub-1"))
        self.assertEqual(sender.calls, 1)
        # Preuve du retry non brûlée : utilisable pour un autre job de
        # même liaison.
        _p2, _j2, _c2, ticket2 = self._prepared_job(key="key-2")
        self.assertEqual(self.sim.send(
            ticket2, proof=retry_proof, current_state=STATE,
            sender=sender).outcome, "sent")

    def test_crash_during_sender_restart_uncertain_no_resend(self):
        prepared, job, _c, ticket = self._prepared_job()
        sender = CountingSender(KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.sim.send(ticket, proof=self._proof(prepared),
                          current_state=STATE, sender=sender)
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "sending")
        # Redémarrage : stores rouverts, sending -> send_uncertain.
        self.job_store.close()
        self.job_store = JobStoreV2(self.jobs_path)
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "send_uncertain")
        sim2 = self._sim(
            jti_store=DurableJtiStore.open(self.jti_path, JTI_KEY),
            job_store=self.job_store)
        # L'ancien ticket (registre perdu) ne peut rien claimer.
        self.assertRefusal(
            "unknown_send_ticket",
            lambda: sim2.send(ticket, proof=self._proof(prepared),
                              current_state=STATE, sender=sender),
            stage="claim")
        ticket2 = sim2.register(prepared, job)
        self.assertRefusal(
            "send_uncertain_no_resend",
            lambda: sim2.send(ticket2, proof=self._proof(prepared),
                              current_state=STATE, sender=sender),
            stage="claim_precheck")
        self.assertEqual(sender.calls, 1)
        sim2.reconcile(ticket2, outcome="confirmed_not_sent")
        self.assertEqual(sim2.send(
            ticket2, proof=self._proof(prepared), current_state=STATE,
            sender=CountingSender("pub-apres")).outcome, "sent")

    # -- scheduled ---------------------------------------------------------------
    def test_scheduled_claim_reevaluates_and_not_departed_returns_prepared(self):
        args = dict(DRAFT_ARGS, schedule_at="2026-12-22T13:00:00+01:00")
        prepared, _job, _c, ticket = self._prepared_job(args=args)
        self.assertEqual(prepared.level, "enhanced")  # exposition future
        scheduled = self.sim.schedule(ticket)
        self.assertEqual(scheduled.job["status"], "scheduled")
        self.assertRefusal("invalid_transition",
                           lambda: self.sim.schedule(ticket),
                           stage="schedule")
        sender = CountingSender(SendNotDeparted(), "pub-planifie")
        result = self.sim.send(ticket, proof=self._proof(prepared),
                               current_state=STATE, sender=sender)
        self.assertEqual((result.outcome, result.job["status"]),
                         ("send_failed_before_departure", "prepared"))
        # Retour prepared : la programmation est à refaire explicitement.
        self.sim.schedule(ticket)
        result = self.sim.send(ticket, proof=self._proof(prepared),
                               current_state=STATE, sender=sender)
        self.assertEqual((result.outcome, result.job["publish_id"]),
                         ("sent", "pub-planifie"))

    # -- concurrence ---------------------------------------------------------------
    def test_concurrent_sends_one_sender_call(self):
        prepared, _job, _c, ticket = self._prepared_job()
        sender = CountingSender("pub-concurrent")
        outcomes = []
        proofs = [self._proof(prepared) for _ in range(8)]

        def worker(proof):
            try:
                outcomes.append(("ok", self.sim.send(
                    ticket, proof=proof,
                    current_state=STATE, sender=sender).outcome))
            except ClaimRefusal as exc:
                outcomes.append(("refused", exc.code))

        threads = [threading.Thread(target=worker, args=(p,))
                   for p in proofs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sender.calls, 1)
        self.assertEqual(sum(1 for k, o in outcomes
                             if k == "ok" and o == "sent"), 1)
        for kind, value in outcomes:
            if kind == "refused":
                self.assertIn(value, ("claim_in_progress",
                                      "send_uncertain_no_resend"))
            else:
                self.assertIn(value, ("sent", "already_sent"))
        self.assertEqual(self.job_store.status(ticket.job_id)["status"],
                         "sent")

    def test_two_instances_same_store_one_sender_call(self):
        prepared, job, _c, ticket = self._prepared_job()
        store2 = JobStoreV2(self.jobs_path)
        try:
            sim2 = self._sim(job_store=store2)
            ticket2 = sim2.register(prepared, job)
            sender = CountingSender("pub-a", "pub-b")
            outcomes = []

            def worker(sim, tk, proof):
                try:
                    outcomes.append(("ok", sim.send(
                        tk, proof=proof,
                        current_state=STATE, sender=sender).outcome))
                except ClaimRefusal as exc:
                    outcomes.append(("refused", exc.code))

            threads = [threading.Thread(
                           target=worker,
                           args=(self.sim, ticket, self._proof(prepared))),
                       threading.Thread(
                           target=worker,
                           args=(sim2, ticket2, self._proof(prepared)))]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sender.calls, 1)
            self.assertEqual(sum(1 for k, o in outcomes
                                 if k == "ok" and o == "sent"), 1)
            self.assertEqual(
                self.job_store.status(ticket.job_id)["status"], "sent")
        finally:
            store2.close()

    # -- garde de surface ------------------------------------------------------------
    def test_source_has_no_mint_no_fixture_no_product_import(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("claim.py", "__init__.py"):
            src = (root / name).read_text(encoding="utf-8")
            for forbidden in ("mint_test_proof", "mint_attacker_proof",
                              "approval_verifier.tests", "test.invalid",
                              "from ...mcp", "from ...export",
                              "import yourcut.mcp", "_TEST_SEED",
                              "ed25519_sign"):
                self.assertNotIn(forbidden, src, f"{name}: {forbidden}")


if __name__ == "__main__":
    unittest.main()
