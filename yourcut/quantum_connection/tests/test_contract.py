"""Tests du contrat local de connexion Quantum (critic-loop).

Lancer : python3 -m unittest yourcut.quantum_connection.tests.test_contract -v

Angles adversariaux couverts : rejeu d'appairage, empreinte fausse,
consentement au-delà du demandé, ``quantum:full`` en douce, escalade
de scopes après coup, révocation contournée, reprise d'identifiant
d'appareil, payloads trafiqués (champ secret imbriqué, fenêtre
allongée, statut incohérent), horloges naïves, identifiants piégés.
"""

import unittest
from datetime import datetime, timedelta, timezone

from yourcut.mcp.scopes import SERVICES, ConsentChoice
from yourcut.quantum_connection import (
    ConnectionRegistry,
    ConnectionStatus,
    PairingStatus,
    QuantumConnectionError,
    assert_no_secret_fields,
    cancel_pairing,
    confirm_pairing,
    connection_from_dict,
    connection_status_at,
    connection_to_dict,
    create_pairing_request,
    has_granted_scope,
    pairing_from_dict,
    pairing_status_at,
    pairing_to_dict,
    reduce_scopes,
    revoke_connection,
    service_states,
)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
FP = "sha256:" + "a" * 64
FP_OTHER = "sha256:" + "b" * 64
READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"
FULL = "quantum:full"


def make_request(**over):
    kwargs = dict(pairing_id="pair-1", device_id="tablet-1",
                  device_label="Tablette salon", platform="android",
                  public_key_fingerprint=FP,
                  requested_scopes=[WRITE], now=NOW)
    kwargs.update(over)
    return create_pairing_request(**kwargs)


def make_connection(**over):
    kwargs = dict(confirmed_fingerprint=FP,
                  consent=ConsentChoice(mode="all"),
                  connection_id="conn-1", now=NOW)
    request = over.pop("request", None) or make_request()
    kwargs.update(over)
    return confirm_pairing(request, **kwargs)


class PairingCreationTest(unittest.TestCase):
    def test_valid_request_defaults(self):
        req = make_request()
        self.assertEqual(req.status, PairingStatus.PENDING)
        self.assertEqual(req.expires_at, NOW + timedelta(seconds=600))
        self.assertEqual(req.requested_scopes, (WRITE,))

    def test_scopes_deduped_sorted(self):
        req = make_request(requested_scopes=[WRITE, READ, WRITE])
        self.assertEqual(req.requested_scopes, (READ, WRITE))

    def test_empty_or_unknown_scopes_refused(self):
        for bad in ([], ["quantum:yourcut:admin"], ["quantum:inconnu:read"],
                    ["quantum:yourcut:*"], READ, None):
            with self.subTest(bad=bad), self.assertRaises(
                    QuantumConnectionError):
                make_request(requested_scopes=bad)

    def test_trapped_identifiers_refused(self):
        for field in ("pairing_id", "device_id"):
            for bad in ("../etc", "a..b", "ab", "a b c", "x" * 65,
                        "-lead", "", None, 42):
                with self.subTest(field=field, bad=bad), \
                        self.assertRaises(QuantumConnectionError):
                    make_request(**{field: bad})

    def test_label_and_platform_and_fingerprint(self):
        for bad in ("", "  ", "x" * 65, "ligne\n2", "tab\tici", None):
            with self.subTest(bad=bad), self.assertRaises(
                    QuantumConnectionError):
                make_request(device_label=bad)
        with self.assertRaises(QuantumConnectionError):
            make_request(platform="amiga")
        for bad in ("sha256:" + "A" * 64, "sha256:abc", "a" * 64,
                    FP + "ff", None):
            with self.subTest(bad=bad), self.assertRaises(
                    QuantumConnectionError):
                make_request(public_key_fingerprint=bad)

    def test_ttl_bounds_and_naive_clock(self):
        for bad in (0, -1, 901, True, 1.5, "600"):
            with self.subTest(bad=bad), self.assertRaises(
                    QuantumConnectionError):
                make_request(ttl_seconds=bad)
        with self.assertRaises(QuantumConnectionError):
            make_request(now=datetime(2026, 12, 21, 12, 0))  # naïf

    def test_non_utc_clock_normalized(self):
        tz = timezone(timedelta(hours=1))
        req = make_request(now=datetime(2026, 12, 21, 13, 0, tzinfo=tz))
        self.assertEqual(req.created_at, NOW)


class ConfirmPairingTest(unittest.TestCase):
    def test_confirm_all_grants_requested_only(self):
        conn = make_connection()
        self.assertEqual(conn.granted_scopes, (WRITE,))
        self.assertEqual(conn.status, ConnectionStatus.CONNECTED)
        self.assertTrue(has_granted_scope(conn, READ, NOW))   # write⊃read
        self.assertTrue(has_granted_scope(conn, WRITE, NOW))
        self.assertFalse(has_granted_scope(conn, "quantum:wiki:read", NOW))

    def test_choose_cannot_exceed_requested(self):
        req = make_request(requested_scopes=[READ])
        conn = make_connection(
            request=req,
            consent=ConsentChoice(mode="choose",
                                  selections={"yourcut": "write"}))
        self.assertEqual(conn.granted_scopes, (READ,))

    def test_full_requested_choose_never_grants_full(self):
        req = make_request(requested_scopes=[FULL])
        conn = make_connection(
            request=req,
            consent=ConsentChoice(mode="choose",
                                  selections={"yourcut": "read"}))
        self.assertEqual(conn.granted_scopes, (READ,))

    def test_refuse_and_empty_choose_create_nothing(self):
        for consent in (ConsentChoice(mode="refuse"),
                        ConsentChoice(mode="choose", selections={}),
                        ConsentChoice(mode="choose",
                                      selections={"yourcut": "none"})):
            with self.subTest(consent=consent), self.assertRaises(
                    QuantumConnectionError) as ctx:
                make_connection(consent=consent)
            self.assertEqual(ctx.exception.code, "consent_refused")

    def test_wrong_fingerprint_refused(self):
        with self.assertRaises(QuantumConnectionError) as ctx:
            make_connection(confirmed_fingerprint=FP_OTHER)
        self.assertEqual(ctx.exception.code, "fingerprint_mismatch")

    def test_expired_pairing_cannot_confirm(self):
        req = make_request()
        late = NOW + timedelta(seconds=600)  # borne incluse = expiré
        self.assertEqual(pairing_status_at(req, late),
                         PairingStatus.EXPIRED)
        with self.assertRaises(QuantumConnectionError) as ctx:
            make_connection(request=req, now=late)
        self.assertEqual(ctx.exception.code, "pairing_not_pending")

    def test_cancelled_or_confirmed_cannot_replay(self):
        cancelled = cancel_pairing(make_request(), NOW)
        with self.assertRaises(QuantumConnectionError):
            make_connection(request=cancelled)
        # Rejeu via le registre : la demande confirmée est close.
        registry = ConnectionRegistry()
        registry.create_pairing(
            pairing_id="pair-1", device_id="tablet-1",
            device_label="Tablette", platform="android",
            public_key_fingerprint=FP, requested_scopes=[READ], now=NOW)
        registry.confirm_pairing(
            "pair-1", confirmed_fingerprint=FP,
            consent=ConsentChoice(mode="all"), connection_id="conn-1",
            now=NOW)
        with self.assertRaises(QuantumConnectionError):
            registry.confirm_pairing(
                "pair-1", confirmed_fingerprint=FP,
                consent=ConsentChoice(mode="all"),
                connection_id="conn-2", now=NOW)

    def test_invalid_consent_mode_refused(self):
        with self.assertRaises(QuantumConnectionError):
            make_connection(consent=ConsentChoice(mode="oui"))


class RevocationAndReductionTest(unittest.TestCase):
    def test_revoke_is_terminal_and_idempotent(self):
        conn = make_connection()
        revoked = revoke_connection(conn, now=NOW, reason="device_lost")
        self.assertEqual(revoked.status, ConnectionStatus.REVOKED)
        self.assertFalse(has_granted_scope(revoked, READ, NOW))
        again = revoke_connection(revoked, now=NOW + timedelta(days=1),
                                  reason="security")
        self.assertEqual(again, revoked)  # première révocation conservée

    def test_revoke_unknown_reason_and_time_travel(self):
        conn = make_connection()
        with self.assertRaises(QuantumConnectionError):
            revoke_connection(conn, now=NOW, reason="parce_que")
        with self.assertRaises(QuantumConnectionError):
            revoke_connection(conn, now=NOW - timedelta(seconds=1))

    def test_reduce_write_to_read_ok_escalation_refused(self):
        conn = make_connection()
        reduced = reduce_scopes(conn, [READ], now=NOW)
        self.assertEqual(reduced.granted_scopes, (READ,))
        with self.assertRaises(QuantumConnectionError) as ctx:
            reduce_scopes(reduced, [WRITE], now=NOW)
        self.assertEqual(ctx.exception.code, "scope_escalation")
        with self.assertRaises(QuantumConnectionError):
            reduce_scopes(conn, ["quantum:wiki:read"], now=NOW)
        with self.assertRaises(QuantumConnectionError):
            reduce_scopes(conn, [], now=NOW)  # vide = révoquer, pas réduire

    def test_reduce_full_to_per_service_ok(self):
        conn = make_connection(request=make_request(
            requested_scopes=[FULL]))
        reduced = reduce_scopes(conn, [READ], now=NOW)
        self.assertEqual(reduced.granted_scopes, (READ,))

    def test_reduce_revoked_or_expired_refused(self):
        conn = make_connection(connection_ttl_seconds=60)
        later = NOW + timedelta(seconds=60)
        self.assertEqual(connection_status_at(conn, later),
                         ConnectionStatus.EXPIRED)
        self.assertFalse(has_granted_scope(conn, READ, later))
        with self.assertRaises(QuantumConnectionError):
            reduce_scopes(conn, [READ], now=later)
        revoked = revoke_connection(conn, now=NOW)
        with self.assertRaises(QuantumConnectionError):
            reduce_scopes(revoked, [READ], now=NOW)


class ServiceStatesTest(unittest.TestCase):
    def test_no_connection_all_not_connected(self):
        states = service_states(None, NOW)
        self.assertEqual([s["service"] for s in states], list(SERVICES))
        self.assertTrue(all(s["state"] == "not_connected"
                            for s in states))

    def test_write_read_and_other_services(self):
        states = {s["service"]: s["state"]
                  for s in service_states(make_connection(), NOW)}
        self.assertEqual(states["yourcut"], "write")
        self.assertEqual(states["wiki"], "not_connected")
        read_only = make_connection(request=make_request(
            requested_scopes=[READ]))
        states = {s["service"]: s["state"]
                  for s in service_states(read_only, NOW)}
        self.assertEqual(states["yourcut"], "read")

    def test_revoked_and_expired_show_no_residual_access(self):
        revoked = revoke_connection(make_connection(), now=NOW)
        self.assertTrue(all(s["state"] == "revoked"
                            for s in service_states(revoked, NOW)))
        expiring = make_connection(connection_ttl_seconds=60)
        later = NOW + timedelta(seconds=61)
        self.assertTrue(all(s["state"] == "expired"
                            for s in service_states(expiring, later)))

    def test_full_grants_write_everywhere_with_fr_labels(self):
        conn = make_connection(request=make_request(
            requested_scopes=[FULL]))
        states = service_states(conn, NOW)
        self.assertTrue(all(s["state"] == "write" for s in states))
        yourcut = [s for s in states if s["service"] == "yourcut"][0]
        self.assertIn("YourCut AI", yourcut["label_write_fr"])


class SerializationTest(unittest.TestCase):
    def test_round_trips(self):
        req = make_request()
        self.assertEqual(pairing_from_dict(pairing_to_dict(req)), req)
        conn = revoke_connection(make_connection(), now=NOW,
                                 reason="consent_withdrawn")
        self.assertEqual(connection_from_dict(connection_to_dict(conn)),
                         conn)

    def test_secret_fields_rejected_anywhere(self):
        for key in ("password", "Password", "access_token", "api-key",
                    "privateKey", "Authorization", "pairing_code"):
            payload = connection_to_dict(make_connection())
            payload[key] = "x"
            with self.subTest(key=key), self.assertRaises(
                    QuantumConnectionError) as ctx:
                connection_from_dict(payload)
            self.assertEqual(ctx.exception.code, "secret_field_forbidden")
        with self.assertRaises(QuantumConnectionError):
            assert_no_secret_fields({"a": [{"nested": {"token": "x"}}]})

    def test_unknown_or_missing_fields_rejected(self):
        payload = pairing_to_dict(make_request())
        payload["surprise"] = 1
        with self.assertRaises(QuantumConnectionError):
            pairing_from_dict(payload)
        payload = pairing_to_dict(make_request())
        del payload["device_id"]
        with self.assertRaises(QuantumConnectionError):
            pairing_from_dict(payload)
        payload = pairing_to_dict(make_request())
        payload["contract_version"] = 99
        with self.assertRaises(QuantumConnectionError):
            pairing_from_dict(payload)

    def test_tampered_windows_and_statuses_rejected(self):
        payload = pairing_to_dict(make_request())
        payload["expires_at"] = "2027-12-21T12:00:00Z"  # fenêtre allongée
        with self.assertRaises(QuantumConnectionError):
            pairing_from_dict(payload)

        payload = connection_to_dict(make_connection())
        payload["status"] = "revoked"  # sans date ni motif
        with self.assertRaises(QuantumConnectionError):
            connection_from_dict(payload)

        payload = connection_to_dict(make_connection())
        payload["revoked_at"] = "2026-12-21T12:00:00Z"  # actif + révocation
        payload["revocation_reason"] = "user_revoked"
        with self.assertRaises(QuantumConnectionError):
            connection_from_dict(payload)

        payload = connection_to_dict(make_connection())
        payload["status"] = "expired"  # dérivé, jamais stocké
        with self.assertRaises(QuantumConnectionError):
            connection_from_dict(payload)

        payload = connection_to_dict(make_connection())
        payload["granted_scopes"] = []
        with self.assertRaises(QuantumConnectionError):
            connection_from_dict(payload)

        payload = connection_to_dict(make_connection())
        payload["paired_at"] = "2026-12-21T12:00:00"  # naïf
        with self.assertRaises(QuantumConnectionError):
            connection_from_dict(payload)


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.registry = ConnectionRegistry()

    def _pair(self, pairing_id="pair-1", device_id="tablet-1",
              fingerprint=FP, scopes=(READ,), now=NOW):
        return self.registry.create_pairing(
            pairing_id=pairing_id, device_id=device_id,
            device_label="Tablette", platform="android",
            public_key_fingerprint=fingerprint,
            requested_scopes=list(scopes), now=now)

    def _confirm(self, pairing_id="pair-1", connection_id="conn-1",
                 consent=None, fingerprint=FP, now=NOW):
        return self.registry.confirm_pairing(
            pairing_id, confirmed_fingerprint=fingerprint,
            consent=consent or ConsentChoice(mode="all"),
            connection_id=connection_id, now=now)

    def test_full_cycle_and_service_states(self):
        self._pair(scopes=(WRITE,))
        conn = self._confirm()
        self.assertEqual(conn.granted_scopes, (WRITE,))
        states = {s["service"]: s["state"] for s in
                  self.registry.service_states_for_device("tablet-1", NOW)}
        self.assertEqual(states["yourcut"], "write")
        self.registry.revoke("conn-1", now=NOW, reason="user_revoked")
        states = {s["service"]: s["state"] for s in
                  self.registry.service_states_for_device("tablet-1", NOW)}
        self.assertTrue(all(v == "revoked" for v in states.values()))

    def test_duplicate_pending_and_id_reuse_refused(self):
        self._pair()
        with self.assertRaises(QuantumConnectionError):
            self._pair(pairing_id="pair-2")       # déjà en attente
        with self.assertRaises(QuantumConnectionError):
            self._pair(device_id="tablet-2")      # pairing_id réutilisé

    def test_refused_consent_closes_request(self):
        self._pair()
        with self.assertRaises(QuantumConnectionError):
            self._confirm(consent=ConsentChoice(mode="refuse"))
        with self.assertRaises(QuantumConnectionError):
            self._confirm(connection_id="conn-2")  # pas de second essai
        # Un nouvel appairage reste possible après refus.
        self._pair(pairing_id="pair-2")
        self.assertEqual(self._confirm("pair-2").device_id, "tablet-1")

    def test_already_connected_must_revoke_first(self):
        self._pair()
        self._confirm()
        self._pair(pairing_id="pair-2", scopes=(WRITE,))
        with self.assertRaises(QuantumConnectionError) as ctx:
            self._confirm("pair-2", connection_id="conn-2")
        self.assertEqual(ctx.exception.code, "device_already_connected")
        self.registry.revoke("conn-1", now=NOW)
        conn = self._confirm("pair-2", connection_id="conn-2")
        self.assertEqual(conn.granted_scopes, (WRITE,))

    def test_device_id_cannot_change_fingerprint(self):
        self._pair()
        self._confirm()
        self.registry.revoke("conn-1", now=NOW)
        with self.assertRaises(QuantumConnectionError) as ctx:
            self._pair(pairing_id="pair-2", fingerprint=FP_OTHER)
        self.assertEqual(ctx.exception.code, "device_identity_mismatch")

    def test_unknown_ids_and_prune(self):
        with self.assertRaises(QuantumConnectionError):
            self._confirm("pair-inconnu")
        with self.assertRaises(QuantumConnectionError):
            self.registry.revoke("conn-inconnu", now=NOW)
        self._pair()
        later = NOW + timedelta(seconds=601)
        self.assertEqual(self.registry.prune_expired_pairings(later), 1)
        self.assertEqual(self.registry.prune_expired_pairings(later), 0)

    def test_reduce_via_registry(self):
        self._pair(scopes=(WRITE,))
        self._confirm()
        reduced = self.registry.reduce_scopes("conn-1", [READ], now=NOW)
        self.assertEqual(reduced.granted_scopes, (READ,))
        with self.assertRaises(QuantumConnectionError):
            self.registry.reduce_scopes("conn-1", [WRITE], now=NOW)


class CriticLoopRegressionTest(unittest.TestCase):
    """Failles trouvées en deuxième passe adversariale, corrigées."""

    def test_direct_construction_cannot_fabricate_connection(self):
        from yourcut.quantum_connection.contract import DeviceConnection
        with self.assertRaises(QuantumConnectionError):
            DeviceConnection(
                connection_id="conn-x", device_id="../etc",
                device_label="l", platform="amiga",
                public_key_fingerprint="nope",
                granted_scopes=(FULL,), paired_at=NOW)
        with self.assertRaises(QuantumConnectionError):
            DeviceConnection(
                connection_id="conn-x", device_id="tablet-1",
                device_label="l", platform="android",
                public_key_fingerprint=FP, granted_scopes=(),
                paired_at=NOW)

    def test_malformed_consent_and_scopes_are_typed_refusals(self):
        with self.assertRaises(QuantumConnectionError):
            make_connection(consent=ConsentChoice(
                mode="choose", selections="yourcut"))
        for bad in (42, {READ: 1}):
            with self.subTest(bad=bad), self.assertRaises(
                    QuantumConnectionError):
                make_request(requested_scopes=bad)

    def test_bidi_label_and_bool_version_and_deep_payload(self):
        with self.assertRaises(QuantumConnectionError):
            make_request(device_label="Tab\u202elet")
        payload = pairing_to_dict(make_request())
        payload["contract_version"] = True
        with self.assertRaises(QuantumConnectionError):
            pairing_from_dict(payload)
        deep, cursor = {}, None
        cursor = deep
        for _ in range(100):
            cursor["a"] = {}
            cursor = cursor["a"]
        with self.assertRaises(QuantumConnectionError):
            assert_no_secret_fields(deep)


if __name__ == "__main__":
    unittest.main()
