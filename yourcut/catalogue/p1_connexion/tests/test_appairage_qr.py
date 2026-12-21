"""Tests purs — appairage QR (P1). Le QR ne contient aucun secret."""
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.catalogue.p1_connexion import (
    P1Error,
    build_qr_payload,
    claim_decision,
    parse_qr_payload,
)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
FP = "sha256:" + "0123456789abcdef" * 4
OTHER_FP = "sha256:" + "f" * 64


def make_qr(**overrides):
    kwargs = dict(
        pairing_id="pair-001", device_id="dev-tablette",
        device_label="Tablette de Nlox", platform="android",
        public_key_fingerprint=FP,
        requested_scopes=["quantum:yourcut:read"], now=NOW)
    kwargs.update(overrides)
    return build_qr_payload(**kwargs)


class AppairageQrTest(unittest.TestCase):
    def test_round_trip_and_short_fingerprint(self):
        text = make_qr()
        self.assertTrue(text.startswith(
            "https://quantum-mcp-nlox.vercel.app/pair?"))
        self.assertLessEqual(len(text), 512)
        payload = parse_qr_payload(text, now=NOW + timedelta(minutes=1))
        self.assertEqual(payload.device_id, "dev-tablette")
        self.assertEqual(payload.requested_scopes, ("quantum:yourcut:read",))
        self.assertEqual(payload.short_fingerprint, "0123-4567-89AB-CDEF")

    def test_no_secret_in_payload(self):
        text = make_qr().lower()
        for word in ("token", "password", "secret", "code="):
            self.assertNotIn(word, text)

    def test_lookalike_origin_refused(self):
        text = make_qr()
        for evil in (
                text.replace("quantum-mcp-nlox.vercel.app",
                             "quantum-mcp-nlox.vercel.app.evil.example"),
                text.replace("https://", "http://"),
                text.replace("/pair?", "/pair/autre?"),
        ):
            with self.assertRaises(P1Error) as ctx:
                parse_qr_payload(evil, now=NOW)
            self.assertEqual(ctx.exception.code, "wrong_origin")

    def test_tampering_breaks_checksum(self):
        text = make_qr()
        for evil in (
                text.replace("scopes=r", "scopes=rw"),       # escalade
                text.replace("Tablette", "Attaquant"),        # label
                text.replace("dev-tablette", "dev-attaquant"),
        ):
            with self.assertRaises(P1Error) as ctx:
                parse_qr_payload(evil, now=NOW)
            self.assertEqual(ctx.exception.code, "checksum_mismatch")

    def test_strict_params(self):
        text = make_qr()
        with self.assertRaises(P1Error):  # paramètre en trop
            parse_qr_payload(text + "&admin=1", now=NOW)
        with self.assertRaises(P1Error):  # paramètre en double
            parse_qr_payload(text + "&v=1", now=NOW)
        with self.assertRaises(P1Error):  # fragment
            parse_qr_payload(text + "#x", now=NOW)
        with self.assertRaises(P1Error):  # version inconnue
            parse_qr_payload(text.replace("v=1", "v=2"), now=NOW)

    def test_expiry_and_ttl_cap(self):
        text = make_qr()
        with self.assertRaises(P1Error) as ctx:
            parse_qr_payload(text, now=NOW + timedelta(seconds=601))
        self.assertEqual(ctx.exception.code, "pairing_expired")
        with self.assertRaises(P1Error):
            make_qr(ttl_seconds=601)
        # QR forgé « de loin » avec une expiration lointaine : même avec
        # une somme valide, la fenêtre restante > 10 min est refusée
        # (vérifié via un payload construit dans le futur).
        future = build_qr_payload(
            pairing_id="pair-002", device_id="dev-tablette",
            device_label="Tablette", platform="android",
            public_key_fingerprint=FP,
            requested_scopes=["quantum:yourcut:read"],
            now=NOW + timedelta(hours=2))
        with self.assertRaises(P1Error) as ctx:
            parse_qr_payload(future, now=NOW)
        self.assertEqual(ctx.exception.code, "invalid_ttl")

    def test_scopes_never_full_never_other_service(self):
        for bad in (["quantum:full"], ["quantum:wiki:write"], []):
            with self.assertRaises(P1Error):
                make_qr(requested_scopes=bad)

    def test_claim_decision_single_use_attempts_fingerprint(self):
        payload = parse_qr_payload(make_qr(), now=NOW)
        base = dict(presented_fingerprint=FP, attempts_so_far=0,
                    already_claimed=False, now=NOW)
        self.assertEqual(claim_decision(payload, **base), "accept")
        self.assertEqual(claim_decision(
            payload, **{**base, "already_claimed": True}), "already_claimed")
        self.assertEqual(claim_decision(
            payload, **{**base, "attempts_so_far": 3}), "too_many_attempts")
        self.assertEqual(claim_decision(
            payload, **{**base, "presented_fingerprint": OTHER_FP}),
            "fingerprint_mismatch")
        self.assertEqual(claim_decision(
            payload, **{**base, "now": NOW + timedelta(seconds=601)}),
            "expired")

    def test_label_spoofing_refused(self):
        with self.assertRaises(P1Error):
            make_qr(device_label="Tablette\u202eelleciffo")
        with self.assertRaises(P1Error):
            make_qr(platform="plan9")


if __name__ == "__main__":
    unittest.main()
