"""Tests G4. Le mint ci-dessous est un double de test uniquement :
aucune fonction de fabrication de preuve n'existe dans ``sim.py``."""

import base64
import hashlib
import hmac
import json
import threading
import unittest

from .sim import (LegacyPlanGate, PlanApprovalRecovery, PlanBinding,
                  ProofRejected, SimError)

T0 = 1_000
PLAN_EXP = T0 + 1_800  # plan valide 30 min, preuve 10 min max


def binding(**over):
    base = dict(plan_id="plan-1", plan_hash="hash-1", project_id="proj-1",
                approver_id="user:session-1", approval_level="plan",
                tool=None, plan_expires_at=PLAN_EXP)
    base.update(over)
    return PlanBinding(**base)


class TestDouble:
    """Émetteur + vérificateur de test (HMAC), révocation par kid."""

    def __init__(self):
        self.revoked_kids = set()
        self.verify_calls = 0
        self._secret = b"test-only-secret"

    def mint(self, *, nonce, iat, exp, kid="kid-1", **over):
        claims = {"plan_id": "plan-1", "plan_hash": "hash-1",
                  "project_id": "proj-1", "approver_id": "user:session-1",
                  "approval_level": "plan", "tool": None,
                  "nonce": nonce, "iat": iat, "exp": exp, "kid": kid}
        claims.update(over)
        body = base64.urlsafe_b64encode(
            json.dumps(claims, sort_keys=True).encode()).decode()
        sig = hmac.new(self._secret, body.encode(), hashlib.sha256).hexdigest()
        return f"{body}.{sig}"

    def verifier(self, proof, _binding, now):
        self.verify_calls += 1
        try:
            body, sig = proof.split(".", 1)
            claims = json.loads(base64.urlsafe_b64decode(body))
        except Exception:
            raise ProofRejected("invalid") from None
        expected = hmac.new(self._secret, body.encode(),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ProofRejected("invalid")
        if claims.get("kid") in self.revoked_kids:
            raise ProofRejected("key_revoked")
        if now >= claims["exp"]:
            raise ProofRejected("expired")
        return claims


def fresh(double, nonce="nonce-fresh-0001", iat=T0 + 601, exp=T0 + 1_201, **kw):
    return double.mint(nonce=nonce, iat=iat, exp=exp, **kw)


class LegacyStuckTest(unittest.TestCase):
    """Reproduction G4 : plan coincé après exp, redépôt inutile."""

    def setUp(self):
        self.double = TestDouble()
        self.gate = LegacyPlanGate(binding(), self.double.verifier)
        self.gate.approve_initial(
            self.double.mint(nonce="nonce-old-000001", iat=T0, exp=T0 + 600), T0)

    def test_plan_coince_apres_exp(self):
        now = T0 + 601  # preuve expirée, plan encore valide 1 199 s
        diag = self.gate.diagnose(now)
        self.assertTrue(diag["stuck"])
        self.assertEqual(diag["state"], "expired")
        with self.assertRaises(SimError) as ctx:
            self.gate.apply(now, idempotency_key="k1", operations_hash="ops")
        self.assertEqual(ctx.exception.code, "approval_proof_expired")
        # Redépôt d'une preuve fraîche valide : ignoré par le gate actuel.
        out = self.gate.redeposit_fresh_proof(fresh(self.double), now)
        self.assertFalse(out["ingested"])
        self.assertEqual(out["status"]["nonce"], "nonce-old-000001")
        # Toujours coincé, jusqu'à l'expiration du plan.
        self.assertTrue(self.gate.diagnose(PLAN_EXP - 1)["stuck"])
        with self.assertRaises(SimError) as ctx:
            self.gate.apply(PLAN_EXP, idempotency_key="k1",
                            operations_hash="ops")
        self.assertEqual(ctx.exception.code, "plan_expired")

    def test_redepot_meme_invalide_ignore_sans_verification(self):
        calls = self.double.verify_calls
        out = self.gate.redeposit_fresh_proof("preuve-pourrie", T0 + 601)
        self.assertFalse(out["ingested"])
        self.assertEqual(self.double.verify_calls, calls)  # jamais vérifiée


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.double = TestDouble()
        self.rec = PlanApprovalRecovery(binding(), self.double.verifier)
        self.old = self.double.mint(
            nonce="nonce-old-000001", iat=T0, exp=T0 + 600)
        self.rec.approve_initial(self.old, T0)

    def test_remplacement_sans_rejeu_puis_apply_meme_cle(self):
        now = T0 + 601
        # Apply refusé d'abord : rien consommé, clé d'idempotence intacte.
        with self.assertRaises(SimError) as ctx:
            self.rec.apply(now, idempotency_key="k1", operations_hash="ops")
        self.assertEqual(ctx.exception.code, "approval_proof_expired")
        self.assertIn("nouvelle assertion", ctx.exception.next_step_fr)
        status = self.rec.status(now)
        self.assertTrue(status["recoverable"])
        self.assertEqual(status["replacements_remaining"], 3)
        # Remplacement par preuve fraîche, même binding.
        out = self.rec.replace_expired(fresh(self.double), now,
                                       expected_generation=0)
        self.assertEqual(out["generation"], 1)
        self.assertEqual(out["replaced_reason"], "expired")
        self.assertEqual(out["replacements_remaining"], 2)
        # Même clé d'idempotence : l'apply réussit, une seule fois.
        result = self.rec.apply(now + 1, idempotency_key="k1",
                                operations_hash="ops")
        self.assertFalse(result["replayed"])
        self.assertEqual(result["generation"], 1)
        # Rejeu idempotent même après expiration preuve+plan (jobs v2).
        replay = self.rec.apply(PLAN_EXP + 9_999, idempotency_key="k1",
                                operations_hash="ops")
        self.assertTrue(replay["replayed"])
        with self.assertRaises(SimError) as ctx:
            self.rec.apply(now + 2, idempotency_key="k1",
                           operations_hash="autres-ops")
        self.assertEqual(ctx.exception.code, "idempotency_conflict")
        with self.assertRaises(SimError) as ctx:
            self.rec.apply(now + 2, idempotency_key="k2",
                           operations_hash="ops")
        self.assertEqual(ctx.exception.code, "plan_consumed")

    def test_burn_supplantee_definitif(self):
        now = T0 + 601
        self.rec.replace_expired(fresh(self.double), now)
        self.assertIn("nonce-old-000001", self.rec.burned_nonces())
        self.assertIn("nonce-fresh-0001", self.rec.burned_nonces())
        # Même nonce supplanté dans une preuve fraîche par ailleurs valide.
        zombie = fresh(self.double, nonce="nonce-old-000001",
                       iat=T0 + 1_000, exp=T0 + 1_600)
        # L'approbation courante est valide : refus still_valid d'abord ;
        # après son expiration, c'est le burn qui refuse le zombie.
        with self.assertRaises(SimError) as ctx:
            self.rec.replace_expired(zombie, T0 + 1_201)
        self.assertEqual(ctx.exception.code, "approval_replay")
        # Et sur un autre plan partageant le registre global de nonces.
        other = PlanApprovalRecovery(
            binding(plan_id="plan-2", plan_hash="hash-2"),
            self.double.verifier,
            burned_registry=dict(self.rec._burned))  # registre global partagé
        with self.assertRaises(SimError) as ctx:
            other.approve_initial(
                self.double.mint(nonce="nonce-old-000001", iat=now,
                                 exp=now + 600, plan_id="plan-2",
                                 plan_hash="hash-2"), now)
        self.assertEqual(ctx.exception.code, "approval_replay")

    def test_non_burn_sur_refus_puis_meme_preuve_acceptee(self):
        # Preuve fraîche sous kid révoqué : refus, nonce non brûlé,
        # ancien enregistrement intact ; kid rétabli -> même preuve OK.
        proof = fresh(self.double, kid="kid-2")
        self.double.revoked_kids.add("kid-2")
        with self.assertRaises(SimError) as ctx:
            self.rec.replace_expired(proof, T0 + 601)
        self.assertEqual(ctx.exception.code, "approval_unverified")
        self.assertNotIn("nonce-fresh-0001", self.rec.burned_nonces())
        self.assertEqual(self.rec.approval_status()["generation"], 0)
        self.double.revoked_kids.clear()
        out = self.rec.replace_expired(proof, T0 + 602)
        self.assertEqual(out["generation"], 1)

    def test_remplacement_refuse_si_encore_valide_sans_burn(self):
        proof = self.double.mint(nonce="nonce-early-0001", iat=T0 + 300,
                                 exp=T0 + 900)
        with self.assertRaises(SimError) as ctx:
            self.rec.replace_expired(proof, T0 + 300)
        self.assertEqual(ctx.exception.code, "approval_still_valid")
        self.assertIn("Limite", ctx.exception.next_step_fr)
        self.assertNotIn("nonce-early-0001", self.rec.burned_nonces())
        # Après expiration de l'ancienne, la même preuve passe : non-burn.
        out = self.rec.replace_expired(proof, T0 + 601)
        self.assertEqual(out["nonce"], "nonce-early-0001")

    def test_binding_different_refuse_ancien_intact(self):
        for over in ({"approver_id": "user:autre"}, {"plan_hash": "hash-x"},
                     {"project_id": "proj-x"}, {"approval_level": "admin"},
                     {"tool": "clip.trim"}):
            with self.subTest(over=over):
                with self.assertRaises(SimError) as ctx:
                    self.rec.replace_expired(fresh(self.double, **over),
                                             T0 + 601)
                self.assertEqual(ctx.exception.code, "approval_unverified")
                self.assertEqual(
                    self.rec.approval_status()["nonce"], "nonce-old-000001")

    def test_fenetres_hors_bornes_refusees(self):
        cases = [
            fresh(self.double, nonce="nonce-ttl-000001",
                  iat=T0 + 601, exp=T0 + 601 + 601),          # TTL > 600
            fresh(self.double, nonce="nonce-beyond-001",
                  iat=PLAN_EXP - 10, exp=PLAN_EXP + 1),       # au-delà plan
            fresh(self.double, nonce="nonce-expired-01",
                  iat=T0, exp=T0 + 600),                      # déjà expirée
        ]
        for proof in cases:
            with self.assertRaises(SimError):
                self.rec.replace_expired(proof, T0 + 601)
        self.assertEqual(self.rec.approval_status()["generation"], 0)
        self.assertEqual(self.rec.burned_nonces(),
                         frozenset({"nonce-old-000001"}))

    def test_cle_revoquee_remplacable_avant_exp(self):
        self.double.revoked_kids.add("kid-1")  # rotation/révocation JWKS
        status = self.rec.status(T0 + 100)
        self.assertEqual(status["state"], "key_revoked")
        self.assertTrue(status["recoverable"])
        proof = self.double.mint(nonce="nonce-rotated-01", iat=T0 + 100,
                                 exp=T0 + 700, kid="kid-2")
        out = self.rec.replace_expired(proof, T0 + 100)
        self.assertEqual(out["replaced_reason"], "key_revoked")
        result = self.rec.apply(T0 + 101, idempotency_key="k1",
                                operations_hash="ops")
        self.assertEqual(result["generation"], 1)

    def test_ancienne_invalide_non_reparable(self):
        # Registre forgé : preuve stockée invalide -> fail-closed annoncé.
        self.rec._record.proof = "forgee.invalide"
        status = self.rec.status(T0 + 100)
        self.assertEqual(status["state"], "invalid")
        self.assertFalse(status["recoverable"])
        with self.assertRaises(SimError) as ctx:
            self.rec.replace_expired(
                self.double.mint(nonce="nonce-fresh-0002", iat=T0 + 100,
                                 exp=T0 + 700), T0 + 100)
        self.assertEqual(ctx.exception.code, "approval_unverified")
        self.assertIn("nouveau plan", ctx.exception.next_step_fr)

    def test_plafond_et_limite_annoncee(self):
        rec = PlanApprovalRecovery(binding(), self.double.verifier,
                                   max_replacements=1)
        rec.approve_initial(self.old, T0)
        rec.replace_expired(fresh(self.double), T0 + 601)
        # Deuxième expiration : plafond atteint, limite chiffrée annoncée.
        with self.assertRaises(SimError) as ctx:
            rec.replace_expired(
                fresh(self.double, nonce="nonce-second-001",
                      iat=T0 + 1_201, exp=T0 + 1_800), T0 + 1_201)
        self.assertEqual(ctx.exception.code, "replacement_limit_reached")
        self.assertIn("1 remplacements maximum", ctx.exception.next_step_fr)
        self.assertFalse(rec.status(T0 + 1_201)["recoverable"])

    def test_zero_remplacement_limite_g4b(self):
        rec = PlanApprovalRecovery(binding(), self.double.verifier,
                                   max_replacements=0)
        rec.approve_initial(self.old, T0)
        status = rec.status(T0 + 601)
        self.assertFalse(status["recoverable"])
        self.assertIn("Limite annoncée", status["next_step_fr"])
        with self.assertRaises(SimError) as ctx:
            rec.replace_expired(fresh(self.double), T0 + 601)
        self.assertEqual(ctx.exception.code, "replacement_limit_reached")

    def test_plan_expire_remplacement_refuse(self):
        with self.assertRaises(SimError) as ctx:
            self.rec.replace_expired(
                fresh(self.double, iat=PLAN_EXP, exp=PLAN_EXP + 600),
                PLAN_EXP)
        self.assertEqual(ctx.exception.code, "plan_expired")
        self.assertIn("ne prolonge jamais", ctx.exception.next_step_fr)

    def test_generation_perimee_sans_burn(self):
        with self.assertRaises(SimError) as ctx:
            self.rec.replace_expired(fresh(self.double), T0 + 601,
                                     expected_generation=7)
        self.assertEqual(ctx.exception.code, "stale_state")
        self.assertNotIn("nonce-fresh-0001", self.rec.burned_nonces())

    def test_journal_sans_preuve(self):
        proof = fresh(self.double)
        self.rec.replace_expired(proof, T0 + 601)
        journal = self.rec.journal
        self.assertEqual([e["kind"] for e in journal],
                         ["plan_approved", "plan_approval_supplanted"])
        event = journal[1]
        self.assertEqual(event["old_nonce"], "nonce-old-000001")
        self.assertEqual(event["new_nonce"], "nonce-fresh-0001")
        self.assertEqual(event["reason"], "expired")
        self.assertNotIn(proof, json.dumps(journal))
        self.assertNotIn(self.old, json.dumps(journal))

    def test_concurrence_un_seul_remplacement(self):
        now = T0 + 601
        proofs = [fresh(self.double, nonce=f"nonce-race-{i:04d}",
                        iat=now, exp=now + 600) for i in range(8)]
        outcomes = []

        def attempt(proof):
            try:
                self.rec.replace_expired(proof, now, expected_generation=0)
                outcomes.append("ok")
            except SimError as exc:
                outcomes.append(exc.code)

        threads = [threading.Thread(target=attempt, args=(p,))
                   for p in proofs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertEqual(len(self.rec.burned_nonces()), 2)  # ancien + gagnant
        self.assertEqual(self.rec.approval_status()["generation"], 1)

    def test_initial_rejeu_et_double_ingestion(self):
        with self.assertRaises(SimError) as ctx:
            self.rec.approve_initial(fresh(self.double), T0 + 10)
        self.assertEqual(ctx.exception.code, "approval_exists")
        other = PlanApprovalRecovery(binding(), self.double.verifier)
        other.approve_initial(self.old, T0)
        # Même preuve ré-ingérée ailleurs sans registre partagé : limite
        # du modèle par instance, documentée (production : set global).
        self.assertEqual(other.approval_status()["nonce"],
                         "nonce-old-000001")


if __name__ == "__main__":
    unittest.main()
