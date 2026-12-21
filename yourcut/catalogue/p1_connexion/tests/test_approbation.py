"""Tests purs — pont d'approbation appareil (P1)."""
import copy
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.catalogue.p1_connexion import (
    ApprovalBridge,
    ApprovalDecision,
    ApprovalStatus,
    DecisionKind,
    P1Error,
    approval_from_dict,
    approval_status_at,
    approval_to_dict,
    create_approval_request,
    decide,
    is_approved_for,
)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
PLAN = "sha256:" + "a" * 64
OTHER_PLAN = "sha256:" + "b" * 64


def make_request(**overrides):
    kwargs = dict(
        approval_id="appr-001", account_id="acct-001",
        approver_device_id="dev-phone", requester_id="client-ia-1",
        action_kind="plan_apply", plan_hash=PLAN,
        summary_fr="Appliquer le plan : couper le clip 3, ajouter un titre",
        required_scopes=["quantum:yourcut:read", "quantum:yourcut:write"],
        seq=1, now=NOW)
    kwargs.update(overrides)
    return create_approval_request(**kwargs)


def make_decision(kind=DecisionKind.APPROVE, **overrides):
    kwargs = dict(approval_id="appr-001", kind=kind,
                  decided_by_device_id="dev-phone", plan_hash=PLAN,
                  decided_at=NOW + timedelta(seconds=30))
    kwargs.update(overrides)
    return ApprovalDecision(**kwargs)


class ApprobationTest(unittest.TestCase):
    def test_approve_exact_plan_only(self):
        approved = decide(make_request(), make_decision())
        self.assertEqual(approved.status, ApprovalStatus.APPROVED)
        self.assertTrue(is_approved_for(approved, plan_hash=PLAN, now=NOW))
        # Le plan a changé entre l'approbation et l'exécution : refus.
        self.assertFalse(is_approved_for(approved, plan_hash=OTHER_PLAN, now=NOW))
        self.assertFalse(is_approved_for(make_request(), plan_hash=PLAN, now=NOW))

    def test_decision_must_echo_presented_plan(self):
        with self.assertRaises(P1Error) as ctx:
            decide(make_request(), make_decision(plan_hash=OTHER_PLAN))
        self.assertEqual(ctx.exception.code, "plan_hash_mismatch")

    def test_only_target_device_decides(self):
        with self.assertRaises(P1Error) as ctx:
            decide(make_request(),
                   make_decision(decided_by_device_id="dev-attaquant"))
        self.assertEqual(ctx.exception.code, "wrong_approver")

    def test_timeout_is_refusal_never_approval(self):
        request = make_request()
        later = NOW + timedelta(seconds=301)
        self.assertEqual(approval_status_at(request, later),
                         ApprovalStatus.EXPIRED)
        with self.assertRaises(P1Error) as ctx:
            decide(request, make_decision(decided_at=later))
        self.assertEqual(ctx.exception.code, "approval_expired")

    def test_second_different_decision_refused_same_is_idempotent(self):
        approved = decide(make_request(), make_decision())
        self.assertEqual(decide(approved, make_decision()), approved)
        with self.assertRaises(P1Error) as ctx:
            decide(approved, make_decision(DecisionKind.REJECT))
        self.assertEqual(ctx.exception.code, "already_decided")
        rejected = decide(make_request(), make_decision(DecisionKind.REJECT))
        with self.assertRaises(P1Error):
            decide(rejected, make_decision())

    def test_write_action_cannot_be_presented_as_read(self):
        with self.assertRaises(P1Error) as ctx:
            make_request(required_scopes=["quantum:yourcut:read"])
        self.assertEqual(ctx.exception.code, "scope_understated")
        with self.assertRaises(P1Error):  # jamais quantum:full
            make_request(required_scopes=["quantum:full"])
        with self.assertRaises(P1Error):  # action hors liste fermée
            make_request(action_kind="shell_exec")

    def test_summary_cannot_spoof_the_card(self):
        for bad in ("Plan\u202egnp.exe", "ligne1\nligne2", "", "x" * 201):
            with self.assertRaises(P1Error):
                make_request(summary_fr=bad)

    def test_bridge_one_pending_and_monotonic_seq(self):
        bridge = ApprovalBridge()
        bridge.submit(make_request(), now=NOW)
        with self.assertRaises(P1Error) as ctx:  # empilement de cartes
            bridge.submit(make_request(approval_id="appr-002", seq=2), now=NOW)
        self.assertEqual(ctx.exception.code, "approval_already_pending")
        bridge.decide(make_decision())
        with self.assertRaises(P1Error) as ctx:  # rejeu de séquence
            bridge.submit(make_request(approval_id="appr-003", seq=1), now=NOW)
        self.assertEqual(ctx.exception.code, "seq_replayed")
        bridge.submit(make_request(approval_id="appr-004", seq=2), now=NOW)
        with self.assertRaises(P1Error):  # décision inconnue
            bridge.decide(make_decision(approval_id="appr-999"))
        expired = bridge.get("appr-004", now=NOW + timedelta(seconds=301))
        self.assertEqual(expired.status, ApprovalStatus.EXPIRED)

    def test_round_trip_and_strict_deserialization(self):
        approved = decide(make_request(), make_decision())
        self.assertEqual(approval_from_dict(approval_to_dict(approved)), approved)
        payload = approval_to_dict(make_request())
        for mutate in (
                lambda p: p.update(token="secret"),
                lambda p: p.pop("plan_hash"),
                lambda p: p.update(status="approved"),  # sans auteur
                lambda p: p.update(decided_by_device_id="dev-autre",
                                   decided_at="2026-12-21T12:00:30Z",
                                   status="approved"),
        ):
            broken = copy.deepcopy(payload)
            mutate(broken)
            with self.assertRaises(P1Error):
                approval_from_dict(broken)


if __name__ == "__main__":
    unittest.main()
