"""Tests purs — révocation serveur (P1). Aucun réseau, aucun secret."""
import copy
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.catalogue.p1_connexion import (
    P1Error,
    RevocationAck,
    RevocationReason,
    RevocationScope,
    RevocationStatus,
    apply_ack,
    apply_send_failure,
    create_revocation,
    local_access_allowed,
    next_retry_delay_seconds,
    revocation_from_dict,
    revocation_to_dict,
    token_epoch_valid,
    ui_state,
)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def make_state(**overrides):
    kwargs = dict(
        revocation_id="rev-001", account_id="acct-001",
        device_id="dev-001", token_family_id="fam-001",
        scope=RevocationScope.TOKEN_FAMILY,
        reason=RevocationReason.USER_SIGN_OUT,
        requested_by="device", requested_at=NOW)
    kwargs.update(overrides)
    return create_revocation(**kwargs)


def make_ack(state, **overrides):
    req = state.request
    kwargs = dict(
        revocation_id=req.revocation_id, account_id=req.account_id,
        device_id=req.device_id, token_family_id=req.token_family_id,
        scope=req.scope, revoked_at=NOW + timedelta(seconds=5),
        revocation_epoch=7)
    kwargs.update(overrides)
    return RevocationAck(**kwargs)


class RevocationTest(unittest.TestCase):
    def test_pending_denies_local_access_and_ui_is_honest(self):
        state = make_state()
        self.assertEqual(state.status, RevocationStatus.PENDING)
        self.assertFalse(local_access_allowed(state))
        self.assertEqual(ui_state(state), "revocation_en_attente")

    def test_ack_confirms_and_is_idempotent(self):
        state = apply_ack(make_state(), make_ack(make_state()))
        self.assertEqual(state.status, RevocationStatus.ACKNOWLEDGED)
        self.assertEqual(ui_state(state), "deconnecte_confirme")
        self.assertFalse(local_access_allowed(state))
        self.assertEqual(apply_ack(state, make_ack(make_state())), state)

    def test_ack_mismatch_refused(self):
        state = make_state()
        for bad in (dict(device_id="dev-999"), dict(account_id="acct-999"),
                    dict(token_family_id="fam-999"),
                    dict(scope=RevocationScope.DEVICE),
                    dict(revocation_id="rev-999")):
            with self.assertRaises(P1Error) as ctx:
                apply_ack(state, make_ack(state, **bad))
            self.assertEqual(ctx.exception.code, "ack_mismatch")

    def test_ack_before_request_and_conflicting_ack_refused(self):
        state = make_state()
        with self.assertRaises(P1Error):
            apply_ack(state, make_ack(state, revoked_at=NOW - timedelta(seconds=1)))
        done = apply_ack(state, make_ack(state))
        with self.assertRaises(P1Error) as ctx:
            apply_ack(done, make_ack(state, revocation_epoch=8))
        self.assertEqual(ctx.exception.code, "ack_conflict")

    def test_security_reasons_force_all_devices(self):
        for reason in (RevocationReason.PASSWORD_CHANGED,
                       RevocationReason.TWO_FACTOR_RESET,
                       RevocationReason.REFRESH_REUSE_DETECTED):
            with self.assertRaises(P1Error) as ctx:
                make_state(reason=reason)
            self.assertEqual(ctx.exception.code, "scope_too_narrow")
            state = make_state(reason=reason, device_id=None,
                               token_family_id=None,
                               scope=RevocationScope.ALL_DEVICES,
                               requested_by="security_system")
            self.assertEqual(state.request.scope, RevocationScope.ALL_DEVICES)

    def test_scope_shape_enforced(self):
        with self.assertRaises(P1Error):  # all_devices avec un appareil
            make_state(scope=RevocationScope.ALL_DEVICES, token_family_id=None)
        with self.assertRaises(P1Error):  # device avec une famille
            make_state(scope=RevocationScope.DEVICE)
        with self.assertRaises(P1Error):  # famille sans famille
            make_state(token_family_id=None)
        with self.assertRaises(P1Error):  # origine inconnue
            make_state(requested_by="support_telephone")

    def test_send_failure_stays_queued_with_bounded_backoff(self):
        state = make_state()
        for i in range(8):
            state = apply_send_failure(
                state, now=NOW + timedelta(minutes=i), error_code="network_down")
            self.assertFalse(local_access_allowed(state))
        self.assertEqual(state.status, RevocationStatus.NEEDS_ATTENTION)
        self.assertEqual(ui_state(state), "revocation_a_verifier")
        self.assertLessEqual(
            (state.next_retry_at - (NOW + timedelta(minutes=7))).total_seconds(),
            3600)
        self.assertEqual(next_retry_delay_seconds(0), 30)
        self.assertEqual(next_retry_delay_seconds(100), 3600)
        # Un échec tardif ne ressuscite pas une révocation confirmée.
        done = apply_ack(make_state(), make_ack(make_state()))
        self.assertEqual(
            apply_send_failure(done, now=NOW, error_code="network_down"), done)

    def test_error_code_is_stable_code_not_server_message(self):
        with self.assertRaises(P1Error):
            apply_send_failure(make_state(), now=NOW,
                               error_code="HTTP 500: token=abc leaked")

    def test_token_epoch(self):
        self.assertFalse(token_epoch_valid(issued_epoch=6, revocation_epoch=7))
        self.assertTrue(token_epoch_valid(issued_epoch=7, revocation_epoch=7))
        with self.assertRaises(P1Error):
            token_epoch_valid(issued_epoch=True, revocation_epoch=7)

    def test_round_trip_and_strict_deserialization(self):
        state = apply_send_failure(make_state(), now=NOW, error_code="timeout")
        self.assertEqual(revocation_from_dict(revocation_to_dict(state)), state)
        done = apply_ack(make_state(), make_ack(make_state()))
        self.assertEqual(revocation_from_dict(revocation_to_dict(done)), done)

        payload = revocation_to_dict(make_state())
        for mutate in (
                lambda p: p.update(extra="x"),
                lambda p: p.pop("status"),
                lambda p: p.update(v=99),
                lambda p: p["request"].update(refresh_token="secret"),
                lambda p: p.update(status="acknowledged"),  # sans accusé
        ):
            broken = copy.deepcopy(payload)
            mutate(broken)
            with self.assertRaises(P1Error):
                revocation_from_dict(broken)

    def test_naive_datetime_and_bad_ids_refused(self):
        with self.assertRaises(P1Error):
            make_state(requested_at=datetime(2026, 12, 21, 12, 0))
        with self.assertRaises(P1Error):
            make_state(device_id="../etc/passwd")


if __name__ == "__main__":
    unittest.main()
