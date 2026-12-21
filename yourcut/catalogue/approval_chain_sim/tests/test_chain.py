"""Tests chaîne simulée. TEST ONLY : la preuve vient du double étiqueté
``approval_verifier.tests.fixtures_test_only`` (seed publique, issuer
réservé) ; la chaîne elle-même ne minte rien. Stores en tmp uniquement.
"""
from __future__ import annotations

import dataclasses
import tempfile
import threading
import unittest
from pathlib import Path

from ...approval_verifier.tests.fixtures_test_only import (
    TEST_ISSUER, default_claims, mint_attacker_proof, mint_test_proof,
    test_jwks,
)
from ...approval_verifier.verifier import ApprovalVerifier
from ...jobs_idempotence_v2.store import JobStoreV2
from ...jti_store_v2.durable import DurableJtiStore
from ..chain import ApprovalChainSim, ChainRefusal

NOW = 1_700_000_000
# TEST ONLY : clé publique de test du magasin jti tmp, aucun secret réel.
JTI_KEY = b"TEST ONLY approval chain sim jti key 0123456789"
PLAN = {"plan_id": "plan-1"}
DRAFT_ARGS = {"platform": "youtube", "account_id": "acct-1",
              "render_id": "render-1", "visibility": "private"}
PUBLIC_ARGS = dict(DRAFT_ARGS, visibility="public")
STATE = {"revision": 0}


class ChainTest(unittest.TestCase):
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
        self.chain = self._chain()
        self._n = 0

    def tearDown(self):
        self.job_store.close()
        self._tmp.cleanup()

    def _chain(self, verifier="default", jti_store=None, job_store=None):
        return ApprovalChainSim(
            verifier=self.verifier if verifier == "default" else verifier,
            jti_store=jti_store or self.jti_store,
            job_store=job_store or self.job_store,
            clock=lambda: NOW)

    def _jti(self):
        self._n += 1
        # >= 22 car., >= 8 distincts (exigence entropie jti v2 F3).
        return f"jti-{self._n:02d}-Ab3dEf7hJk9mNp2qRs"

    def _prepare(self, args=DRAFT_ARGS, state=STATE, key="key-1",
                 tool="publish_create", chain=None, actor_id="agent-1",
                 **kw):
        return (chain or self.chain).prepare(
            tool, args, state, PLAN, project_id="proj-1",
            actor_id=actor_id, idempotency_key=key, **kw)

    def _proof(self, prepared, jti=None, attacker=False, **over):
        jti = jti or self._jti()
        base = dict(
            plan_id=prepared.plan_id, plan_hash=prepared.binding_hash,
            project_id=prepared.project_id, tool=prepared.tool,
            approval_level=prepared.level, actor_id=prepared.actor_id,
            nonce=jti, jti=jti,
            amr=["webauthn"] if prepared.level == "enhanced" else ["pwd"])
        base.update(over)
        claims = default_claims(NOW, **base)
        return mint_attacker_proof(claims) if attacker \
            else mint_test_proof(claims)

    def assertRefusal(self, code, fn, stage=None):
        with self.assertRaises(ChainRefusal) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)
        if stage is not None:
            self.assertEqual(ctx.exception.stage, stage)
        return ctx.exception

    # -- chemins heureux -------------------------------------------------
    def test_plan_private_draft_full_chain(self):
        p = self._prepare()
        self.assertEqual(p.level, "plan")
        proof = self._proof(p)
        result = self.chain.execute(p, proof=proof, current_state=STATE)
        self.assertFalse(result.replayed)
        self.assertEqual(result.job["status"], "queued")
        self.assertEqual(result.trace, (
            "policy:plan", "policy:reevaluated", "proof:verified",
            "jti:consumed", "jti:verified_consumed", "job:created"))
        self.assertTrue(result.jti_fingerprint.startswith("hmac-sha256:"))
        self.assertNotIn(proof, repr(result))

    def test_enhanced_public_with_step_up(self):
        p = self._prepare(args=PUBLIC_ARGS)
        self.assertEqual(p.level, "enhanced")
        result = self.chain.execute(p, proof=self._proof(p),
                                    current_state=STATE)
        self.assertEqual(result.job["status"], "queued")

    def test_none_level_needs_no_proof_and_refuses_one(self):
        p = self._prepare(args={}, tool="publish_list")
        self.assertEqual(p.level, "none")
        self.assertRefusal(
            "proof_not_required_for_none_level",
            lambda: self.chain.execute(p, proof="x.y", current_state=STATE),
            stage="proof")
        result = self.chain.execute(p, current_state=STATE)  # clé intacte
        self.assertEqual(result.job["status"], "queued")
        self.assertIsNone(result.jti_fingerprint)

    def test_publish_mode_creates_prepared(self):
        p = self._prepare(mode="publish")
        result = self.chain.execute(p, proof=self._proof(p),
                                    current_state=STATE)
        self.assertEqual(result.job["status"], "prepared")

    # -- refus policy / preuve, sans brûler le jti -----------------------
    def test_policy_refusals_at_prepare(self):
        self.assertRefusal("unknown_tool_not_enumerated",
                           lambda: self._prepare(tool="publish_delete"),
                           stage="policy")
        self.assertRefusal("wildcard_tool_name",
                           lambda: self._prepare(tool="publish_*"),
                           stage="policy")
        self.assertRefusal(
            "provider_not_consented",
            lambda: self._prepare(
                args={"model_source": "external",
                      "estimated_cost_cents": 10},
                state={}, tool="thumbnail_generate"),
            stage="policy")

    def test_missing_proof_then_valid_same_key(self):
        p = self._prepare()
        self.assertRefusal(
            "approval_proof_required",
            lambda: self.chain.execute(p, current_state=STATE), stage="proof")
        result = self.chain.execute(p, proof=self._proof(p),
                                    current_state=STATE)
        self.assertFalse(result.replayed)

    def test_forged_proof_refused_jti_not_burned(self):
        p = self._prepare()
        jti = self._jti()
        self.assertRefusal(
            "approval_unverified",
            lambda: self.chain.execute(
                p, proof=self._proof(p, jti=jti, attacker=True),
                current_state=STATE),
            stage="proof")
        result = self.chain.execute(p, proof=self._proof(p, jti=jti),
                                    current_state=STATE)
        self.assertFalse(result.replayed)

    def test_hash_mismatch_proof_refused_jti_not_burned(self):
        p = self._prepare()
        jti = self._jti()
        self.assertRefusal(
            "approval_unverified",
            lambda: self.chain.execute(
                p, proof=self._proof(p, jti=jti, plan_hash="0" * 64),
                current_state=STATE),
            stage="proof")
        self.assertFalse(self.chain.execute(
            p, proof=self._proof(p, jti=jti), current_state=STATE).replayed)

    def test_cross_binding_proofs_refused(self):
        p = self._prepare()
        for over in ({"project_id": "proj-2"}, {"actor_id": "agent-2"},
                     {"tool": "publish_update"},
                     {"approval_level": "enhanced", "amr": ["webauthn"]},
                     {"plan_id": "plan-2"}):
            with self.subTest(over=over):
                self.assertRefusal(
                    "approval_unverified",
                    lambda over=over: self.chain.execute(
                        p, proof=self._proof(p, **over), current_state=STATE),
                    stage="proof")
        self.assertFalse(self.chain.execute(
            p, proof=self._proof(p), current_state=STATE).replayed)

    def test_self_approval_and_expired_and_step_up(self):
        p = self._prepare()
        self.assertRefusal(
            "approval_self_approval",
            lambda: self.chain.execute(
                p, proof=self._proof(p, sub="agent-1",
                                     approver_id="user:agent-1"),
                current_state=STATE))
        self.assertRefusal(
            "approval_expired",
            lambda: self.chain.execute(
                p, proof=self._proof(p, iat=NOW - 400, nbf=NOW - 400,
                                     exp=NOW - 100, expires_at=NOW - 100,
                                     auth_time=NOW - 410),
                current_state=STATE))
        # Aucun job créé : une preuve valide sur la même clé passe.
        self.assertFalse(self.chain.execute(
            p, proof=self._proof(p), current_state=STATE).replayed)

        p2 = self._prepare(args=PUBLIC_ARGS, key="key-2")
        jti = self._jti()
        self.assertRefusal(
            "approval_step_up_required",
            lambda: self.chain.execute(
                p2, proof=self._proof(p2, jti=jti, amr=["pwd"]),
                current_state=STATE))
        self.assertFalse(self.chain.execute(
            p2, proof=self._proof(p2, jti=jti), current_state=STATE).replayed)

    def test_no_verifier_fail_closed_but_none_ok(self):
        chain = self._chain(verifier=None)
        p = self._prepare(chain=chain)
        self.assertRefusal(
            "approval_unverified",
            lambda: chain.execute(p, proof=self._proof(p),
                                  current_state=STATE), stage="proof")
        p_none = self._prepare(args={}, tool="publish_list", key="key-9",
                               chain=chain)
        self.assertEqual(chain.execute(p_none, current_state=STATE)
                         .job["status"], "queued")

    def test_verifier_with_jti_consumer_forbidden(self):
        bad = ApprovalVerifier(issuer=TEST_ISSUER, jwks_source=test_jwks(),
                               clock=lambda: NOW,
                               jti_consumer=lambda jti, exp: True)
        self.assertRefusal("verifier_jti_consumer_forbidden",
                           lambda: self._chain(verifier=bad), stage="init")

    # -- état changé / hash ----------------------------------------------
    def test_state_changed_same_level_refused_jti_not_burned(self):
        p = self._prepare()
        proof = self._proof(p)
        self.assertRefusal(
            "binding_hash_changed",
            lambda: self.chain.execute(p, proof=proof,
                                       current_state={"revision": 1}),
            stage="policy_reevaluation")
        self.assertFalse(self.chain.execute(
            p, proof=proof, current_state=STATE).replayed)

    def test_state_changed_level_escalation_refused(self):
        args = {"publish_id": "pub-1", "visibility": "private"}
        state = {"revision": 0, "current_visibility": "private"}
        p = self._prepare(args=args, state=state, tool="publish_update")
        self.assertEqual(p.level, "plan")
        proof = self._proof(p)
        exposed = {"revision": 1, "current_visibility": "public"}
        self.assertRefusal(
            "level_changed_on_reevaluation",
            lambda: self.chain.execute(p, proof=proof,
                                       current_state=exposed),
            stage="policy_reevaluation")
        self.assertFalse(self.chain.execute(
            p, proof=proof, current_state=state).replayed)

    def test_caller_mutation_after_prepare_does_not_change_request(self):
        args = dict(DRAFT_ARGS)
        p = self.chain.prepare("publish_create", args, STATE, PLAN,
                               project_id="proj-1", actor_id="agent-1",
                               idempotency_key="key-1")
        args["visibility"] = "public"  # mutation après figement
        result = self.chain.execute(p, proof=self._proof(p),
                                    current_state=STATE)
        self.assertEqual(result.level, "plan")

    # -- rejeu / conflit ---------------------------------------------------
    def test_replay_same_key_same_proof_returns_same_job(self):
        p = self._prepare()
        proof = self._proof(p)
        first = self.chain.execute(p, proof=proof, current_state=STATE)
        again = self.chain.execute(p, proof=proof, current_state=STATE)
        self.assertTrue(again.replayed)
        self.assertEqual(again.job["job_id"], first.job["job_id"])
        # Rejeu avant refus : même sans preuve et état changé, le job
        # existant est renvoyé (sémantique jobs v2, même acteur scopé).
        bare = self.chain.execute(p, current_state={"revision": 99})
        self.assertTrue(bare.replayed)
        self.assertEqual(bare.job["job_id"], first.job["job_id"])

    def test_conflict_same_key_other_params_proof_not_burned(self):
        p1 = self._prepare()
        self.chain.execute(p1, proof=self._proof(p1), current_state=STATE)
        other_args = dict(DRAFT_ARGS, render_id="render-2")
        p2 = self._prepare(args=other_args)  # même clé, autre requête
        proof2 = self._proof(p2)
        self.assertRefusal(
            "idempotency_conflict",
            lambda: self.chain.execute(p2, proof=proof2,
                                       current_state=STATE),
            stage="job_replay")
        p3 = self._prepare(args=other_args, key="key-2")
        # Même binding_hash (clé d'idempotence hors hash) : preuve intacte.
        self.assertEqual(p3.binding_hash, p2.binding_hash)
        self.assertFalse(self.chain.execute(
            p3, proof=proof2, current_state=STATE).replayed)

    def test_jti_replay_other_key_refused_no_second_job(self):
        p1 = self._prepare()
        proof = self._proof(p1)
        self.chain.execute(p1, proof=proof, current_state=STATE)
        p2 = self._prepare(key="key-2")  # même demande, autre clé job
        self.assertRefusal(
            "approval_replay",
            lambda: self.chain.execute(p2, proof=proof,
                                       current_state=STATE),
            stage="jti")
        # La clé job n'a pas été brûlée : preuve fraîche -> création.
        self.assertFalse(self.chain.execute(
            p2, proof=self._proof(p2), current_state=STATE).replayed)

    def test_revoked_jti_tombstone_refused(self):
        p = self._prepare()
        jti = self._jti()
        binding = self.jti_store.binding_fingerprint(
            scope="yourcut.mcp.write_path.approve", plan_id=p.plan_id,
            plan_hash=p.binding_hash, project_id=p.project_id, tool=p.tool,
            approval_level=p.level, actor_id=p.actor_id)
        self.jti_store.revoke(
            jti, revoker_sub="alice", now=NOW, signature_verified=True,
            scope="yourcut.mcp.write_path.approve", binding=binding,
            sub="alice", sid="session-test-only", iat=NOW, exp=NOW + 300)
        self.assertRefusal(
            "jti_revoked",
            lambda: self.chain.execute(p, proof=self._proof(p, jti=jti),
                                       current_state=STATE),
            stage="jti")

    def test_job_precheck_refuses_before_burning(self):
        p = self._prepare(args=dict(DRAFT_ARGS, url="https://example.invalid"))
        proof = self._proof(p)
        for _ in range(2):  # jamais approval_replay : rien n'est brûlé
            self.assertRefusal(
                "invalid_argument",
                lambda: self.chain.execute(p, proof=proof,
                                           current_state=STATE),
                stage="job_precheck")

    # -- concurrence / redémarrage -----------------------------------------
    def _run_concurrent(self, prepared_list, proof):
        outcomes = []

        def worker(p):
            try:
                outcomes.append(("ok", self.chain.execute(
                    p, proof=proof, current_state=STATE)))
            except ChainRefusal as exc:
                outcomes.append(("refused", exc.code))

        threads = [threading.Thread(target=worker, args=(p,))
                   for p in prepared_list]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return outcomes

    def test_concurrent_same_key_one_created_rest_replayed(self):
        p = self._prepare()
        outcomes = self._run_concurrent([p] * 8, self._proof(p))
        oks = [r for kind, r in outcomes if kind == "ok"]
        self.assertEqual(len(oks), 8)
        self.assertEqual(sum(1 for r in oks if not r.replayed), 1)
        self.assertEqual(len({r.job["job_id"] for r in oks}), 1)

    def test_concurrent_same_proof_other_keys_one_success(self):
        prepared = [self._prepare(key=f"key-{i}") for i in range(8)]
        outcomes = self._run_concurrent(prepared, self._proof(prepared[0]))
        oks = [r for kind, r in outcomes if kind == "ok"]
        refused = [c for kind, c in outcomes if kind == "refused"]
        self.assertEqual(len(oks), 1)
        self.assertEqual(refused, ["approval_replay"] * 7)

    def test_restart_replay_fail_closed_then_fresh_proof_finds_job(self):
        p = self._prepare()
        proof = self._proof(p)
        first = self.chain.execute(p, proof=proof, current_state=STATE)
        # Redémarrage simulé : nouvelle chaîne (index mémoire perdu),
        # mêmes stores tmp rouverts.
        self.job_store.close()
        self.job_store = JobStoreV2(self.jobs_path)
        chain2 = self._chain(
            jti_store=DurableJtiStore.open(self.jti_path, JTI_KEY),
            job_store=self.job_store)
        p2 = self._prepare(chain=chain2)
        self.assertRefusal(
            "approval_replay",
            lambda: chain2.execute(p2, proof=proof, current_state=STATE),
            stage="jti")
        found = chain2.execute(p2, proof=self._proof(p2),
                               current_state=STATE)
        self.assertTrue(found.replayed)
        self.assertEqual(found.job["job_id"], first.job["job_id"])

    def test_other_actor_cannot_replay_or_probe(self):
        p1 = self._prepare()
        first = self.chain.execute(p1, proof=self._proof(p1),
                                   current_state=STATE)
        p2 = self._prepare(actor_id="agent-2")  # même clé, autre acteur
        self.assertRefusal(
            "approval_proof_required",
            lambda: self.chain.execute(p2, current_state=STATE),
            stage="proof")
        second = self.chain.execute(p2, proof=self._proof(p2),
                                    current_state=STATE)
        self.assertFalse(second.replayed)
        self.assertNotEqual(second.job["job_id"], first.job["job_id"])

    def test_forged_prepared_and_oversized_proof_refused(self):
        p = self._prepare()
        forged = dataclasses.replace(p, scoped_key="0" * 64)
        self.assertRefusal(
            "invalid_argument",
            lambda: self.chain.execute(forged, proof=self._proof(p),
                                       current_state=STATE),
            stage="execute")
        self.assertRefusal(
            "approval_unverified",
            lambda: self.chain.execute(p, proof="a" * 20_000,
                                       current_state=STATE),
            stage="proof")
        self.assertFalse(self.chain.execute(
            p, proof=self._proof(p), current_state=STATE).replayed)

    # -- garde de surface ----------------------------------------------------
    def test_chain_source_has_no_mint_no_fixture_no_product_import(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("chain.py", "__init__.py"):
            src = (root / name).read_text(encoding="utf-8")
            for forbidden in ("mint_test_proof", "mint_attacker_proof",
                              "approval_verifier.tests", "test.invalid",
                              "from ...mcp", "from ...export",
                              "import yourcut.mcp", "_TEST_SEED",
                              "ed25519_sign"):
                self.assertNotIn(forbidden, src, f"{name}: {forbidden}")


if __name__ == "__main__":
    unittest.main()
