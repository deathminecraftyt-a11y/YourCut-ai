"""Tests du prototype contrat callback publish (simulation, non câblé)."""
import json
import threading
import unittest

from yourcut.catalogue.publish_callback_sim import (
    SCOPE, CallbackRegistry, PublishCallbackSim,
    check_publish_compatibility, simulate_publish_call,
)

NOW = 1_700_000_000
BINDING = {
    "plan_id": "plan-1", "plan_hash": "a" * 64, "project_id": "proj-1",
    "tool": "publish_create", "approval_level": "enhanced",
    "actor_id": "actor-1", "approver_id": "human-1",
}


def claims(**over):
    base = dict(BINDING, scope=SCOPE, v=1, iat=NOW - 10, exp=NOW + 300,
                jti="jti-1")
    base.update(over)
    return base


def verifier(proof, binding):
    """Double injecté : la preuve EST les claims vérifiés (aucune signature)."""
    if proof == "forged":
        raise ValueError("signature invalide (simulée)")
    return json.loads(proof)


def proof_of(c):
    return json.dumps(c, sort_keys=True)


class CallbackTest(unittest.TestCase):
    def setUp(self):
        self.now = [float(NOW)]
        self.sim = PublishCallbackSim(verifier, clock=lambda: self.now[0])
        self.approve = self.sim.make_callback("approve")
        self.apply = self.sim.make_callback("apply")
        self.c = claims()
        self.proof = proof_of(self.c)

    # -- phases approve / apply -------------------------------------------
    def test_approve_then_apply_then_replay_refused(self):
        self.assertTrue(self.approve(self.c, self.proof, BINDING))
        self.assertTrue(self.approve(self.c, self.proof, BINDING))  # idempotent
        self.assertTrue(self.apply(self.c, self.proof, BINDING))
        self.assertFalse(self.apply(self.c, self.proof, BINDING))  # rejeu
        self.assertFalse(self.approve(self.c, self.proof, BINDING))

    def test_apply_without_approve_refused_and_not_burned(self):
        self.assertFalse(self.apply(self.c, self.proof, BINDING))
        self.assertTrue(self.approve(self.c, self.proof, BINDING))
        self.assertTrue(self.apply(self.c, self.proof, BINDING))

    def test_expired_between_phases_refused(self):
        self.assertTrue(self.approve(self.c, self.proof, BINDING))
        self.now[0] = NOW + 301  # exp dépassé, plan encore « valide »
        self.assertFalse(self.apply(self.c, self.proof, BINDING))

    def test_concurrent_apply_exactly_one_passes(self):
        self.assertTrue(self.approve(self.c, self.proof, BINDING))
        results = []
        threads = [threading.Thread(
            target=lambda: results.append(
                self.apply(self.c, self.proof, BINDING)))
            for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 7)

    def test_unknown_phase_refused_at_factory(self):
        with self.assertRaises(ValueError):
            self.sim.make_callback("publish")

    # -- binding complet ---------------------------------------------------
    def test_every_binding_field_is_bound(self):
        for key in BINDING:
            other = dict(BINDING)
            other[key] = "b" * 64 if key == "plan_hash" else (
                "plan" if key == "approval_level" else "autre-1")
            if key == "tool":
                other[key] = "publish_update"
            self.assertFalse(self.approve(self.c, self.proof, other), key)

    def test_binding_incomplete_extra_or_malformed_refused(self):
        for bad in ({k: v for k, v in BINDING.items() if k != "actor_id"},
                    dict(BINDING, scope=SCOPE),          # scope non fourni
                    dict(BINDING, actor_id=None),
                    dict(BINDING, approval_level=["enhanced"]),  # non-hashable
                    dict(BINDING, plan_hash="XYZ"),
                    None, "binding", 42, [("plan_id", "plan-1")]):
            self.assertFalse(self.approve(self.c, self.proof, bad), repr(bad))

    def test_claims_scope_v_ttl_jti_controlled_internally(self):
        for over in ({"scope": "yourcut.mcp.write_path.approve"},
                     {"scope": ["x"]}, {"v": 1.0}, {"v": True}, {"v": 2},
                     {"exp": NOW - 1}, {"iat": NOW + 3600},
                     {"exp": NOW + 10_000}, {"jti": ""}, {"jti": 7}):
            c = claims(**over)
            self.assertFalse(self.approve(c, proof_of(c), BINDING), repr(over))

    def test_presented_claims_mismatch_refused_without_burn(self):
        altered = claims(approver_id="attaquant")
        self.assertFalse(self.approve(altered, self.proof, BINDING))
        self.assertFalse(self.apply(altered, self.proof, BINDING))
        # Non-burn : la même preuve légitime passe ensuite approve+apply.
        self.assertTrue(self.approve(self.c, self.proof, BINDING))
        self.assertTrue(self.apply(self.c, self.proof, BINDING))

    def test_forged_proof_and_bad_types_fail_closed(self):
        self.assertFalse(self.approve(self.c, "forged", BINDING))
        for bad_claims, bad_proof in ((None, self.proof), ("x", self.proof),
                                      (self.c, None), (self.c, ""),
                                      (self.c, 123), ({"a": {1, 2}}, self.proof)):
            self.assertFalse(self.approve(bad_claims, bad_proof, BINDING))

    # -- interdiction de partage publish / TypeError fail-closed ----------
    def test_two_arg_publish_call_typeerror_fail_closed(self):
        with self.assertRaises(TypeError):
            self.approve(self.c, self.proof)  # arité publish historique
        result = simulate_publish_call(self.approve, self.c, self.proof)
        self.assertFalse(result.ok)
        self.assertEqual(result.code, "approval_unverified")
        self.assertEqual(result.error_type, "TypeError")  # diagnostic surface
        # Rien consommé/approuvé par l'appel partagé refusé.
        self.assertTrue(self.approve(self.c, self.proof, BINDING))
        self.assertTrue(self.apply(self.c, self.proof, BINDING))

    def test_compatibility_check_refuses_binding_callback(self):
        self.assertEqual(check_publish_compatibility(self.approve),
                         "callback_requires_binding_not_publish_compatible")
        self.assertEqual(check_publish_compatibility(self.apply),
                         "callback_requires_binding_not_publish_compatible")
        self.assertIsNone(check_publish_compatibility(
            lambda claims_, proof_: True))  # ancien contrat 2-args
        self.assertEqual(check_publish_compatibility(None),
                         "callback_not_callable")
        self.assertEqual(check_publish_compatibility(
            lambda a, b, c: True),
            "callback_requires_binding_not_publish_compatible")

    def test_simulated_legacy_publish_still_works_with_2arg(self):
        result = simulate_publish_call(lambda c, p: True, self.c, self.proof)
        self.assertTrue(result.ok)
        # Retour truthy non-True et exception interne : refus, comme produit.
        self.assertFalse(simulate_publish_call(
            lambda c, p: 1, self.c, self.proof).ok)
        boom = simulate_publish_call(
            lambda c, p: (_ for _ in ()).throw(RuntimeError()),
            self.c, self.proof)
        self.assertEqual((boom.ok, boom.error_type), (False, "RuntimeError"))

    def test_registry_forbids_sharing_instance_across_surface_or_phase(self):
        reg = CallbackRegistry()
        self.assertIsNone(reg.register(self.approve, surface="publish",
                                       phase="approve"))
        self.assertIsNone(reg.register(self.approve, surface="publish",
                                       phase="approve"))  # même enregistrement
        self.assertEqual(reg.register(self.approve, surface="write_path",
                                      phase="approve"),
                         "callback_surface_mismatch")
        self.assertEqual(reg.register(self.approve, surface="publish",
                                      phase="apply"),
                         "callback_phase_mismatch")
        legacy = lambda c, p: True  # noqa: E731 — callback non étiqueté
        self.assertIsNone(reg.register(legacy, surface="publish",
                                       phase="approve"))
        self.assertEqual(reg.register(legacy, surface="write_path",
                                      phase="approve"),
                         "callback_already_shared")
        self.assertEqual(reg.register(None, surface="publish",
                                      phase="approve"),
                         "callback_not_callable")


if __name__ == "__main__":
    unittest.main()
