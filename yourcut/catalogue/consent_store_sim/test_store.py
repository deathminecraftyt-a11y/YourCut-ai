"""Tests du store persistant simulé (tmp seulement, aucune voix réelle)."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from .store import (ConsentRefused, ConsentStoreSim, StoreCorrupt,
                    StorePathRefused, _checksum)

T0 = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
ACCT = "qacct_alice001"
ACCT2 = "qacct_bob00002"
VOICE = "voice_fake0001"
VOICE2 = "voice_fake0002"


class StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory(
            prefix="consent-store-sim-test-")
        self.path = Path(self._td.name) / "consents.json"
        self.store = ConsentStoreSim(self.path)

    def tearDown(self) -> None:
        self._td.cleanup()

    def grant(self, store=None, **over):
        kw = dict(consent_id="consent_test0001", account_id=ACCT,
                  voice_id=VOICE,
                  usages={"preview_internal",
                          "publication_noncommercial"},
                  granted_at=T0, expires_at=T0 + timedelta(days=90),
                  now=T0)
        kw.update(over)
        return (store or self.store).grant(**kw)

    def authorize(self, store=None, **over):
        kw = dict(consent_id="consent_test0001", account_id=ACCT,
                  voice_id=VOICE, usage="preview_internal", now=T0)
        kw.update(over)
        return (store or self.store).authorize(**kw)

    def assertRefused(self, code, fn, **kw):
        with self.assertRaises(ConsentRefused) as cm:
            fn(**kw)
        self.assertEqual(cm.exception.code, code)


class TestTmpOnly(StoreCase):
    def test_path_outside_tmp_refused(self):
        with self.assertRaises(StorePathRefused):
            ConsentStoreSim(Path.home() / "consents.json")

    def test_symlink_inside_tmp_pointing_outside_refused(self):
        link = Path(self._td.name) / "link.json"
        link.symlink_to(Path.home() / "consents.json")
        with self.assertRaises(StorePathRefused):
            ConsentStoreSim(link)

    def test_directory_path_refused(self):
        with self.assertRaises(StorePathRefused):
            ConsentStoreSim(Path(self._td.name))


class TestGrantAuthorize(StoreCase):
    def test_grant_then_authorize_allowed_and_persisted(self):
        self.grant()
        self.assertTrue(self.path.exists())
        self.assertEqual(oct(self.path.stat().st_mode & 0o777), "0o600")
        d = self.authorize()
        self.assertTrue(d.allowed)
        snap = ConsentStoreSim(self.path).snapshot()  # redémarrage
        self.assertEqual(len(snap["records"]), 1)
        self.assertEqual(snap["records"][0]["account_id"], ACCT)
        self.assertEqual(snap["events"][0]["event"], "granted")

    def test_account_voice_usage_binding(self):
        self.grant()
        self.assertEqual(self.authorize(account_id=ACCT2).code,
                         "account_mismatch")  # rejeu inter-comptes
        self.assertEqual(self.authorize(voice_id=VOICE2).code,
                         "voice_mismatch")
        self.assertEqual(
            self.authorize(usage="publication_commercial").code,
            "usage_not_covered_commercial")
        self.assertEqual(self.authorize(usage="Publication_Commercial").code,
                         "usage_unknown")
        self.assertEqual(self.authorize(consent_id="consent_inconnu1").code,
                         "consent_unknown")
        self.assertFalse(self.authorize(account_id=None).allowed)
        self.assertFalse(self.authorize(usage=None).allowed)

    def test_malformed_grants_refused_without_file(self):
        self.assertRefused("consent_id_malformed", self.grant,
                           consent_id="x")
        self.assertRefused("account_id_malformed", self.grant,
                           account_id="alice@example.com")
        self.assertRefused("voice_id_malformed", self.grant,
                           voice_id="voix de Alice")
        self.assertRefused("usage_unknown_or_empty", self.grant, usages=set())
        self.assertRefused("usage_unknown_or_empty", self.grant,
                           usages={"preview_internal", "tout"})
        self.assertRefused("usage_unknown_or_empty", self.grant,
                           usages="preview_internal")
        self.assertRefused("step_up_declared_malformed", self.grant,
                           step_up_declared="oui")
        self.assertRefused("timestamp_naive_or_malformed", self.grant,
                           now=datetime(2026, 12, 21, 12, 0))
        self.assertFalse(self.path.exists())

    def test_window_rules(self):
        self.assertRefused("consent_not_yet_valid", self.grant,
                           granted_at=T0 + timedelta(days=1),
                           expires_at=T0 + timedelta(days=2))
        self.assertRefused("consent_already_expired", self.grant,
                           expires_at=T0)
        self.assertRefused("consent_validity_too_long", self.grant,
                           expires_at=T0 + timedelta(days=367))
        self.grant(expires_at=T0 + timedelta(days=366))  # borne admise

    def test_duplicate_id_never_resurrects(self):
        self.grant()
        self.assertRefused("consent_id_duplicate", self.grant)
        self.store.revoke(consent_id="consent_test0001", account_id=ACCT,
                          now=T0 + timedelta(hours=1))
        self.assertRefused("consent_id_duplicate", self.grant)


class TestCommercialStepUpDeclared(StoreCase):
    def test_commercial_requires_declared_step_up(self):
        self.assertRefused(
            "commercial_requires_step_up_declared", self.grant,
            usages={"publication_commercial"}, step_up_declared=False)
        self.assertFalse(self.path.exists())
        self.grant(usages={"publication_commercial"},
                   step_up_declared=True)
        d = self.authorize(usage="publication_commercial")
        self.assertTrue(d.allowed)
        rec = self.store.snapshot()["records"][0]
        self.assertIs(rec["step_up_declared"], True)

    def test_crafted_commercial_without_step_up_is_corrupt(self):
        # Même avec checksum recalculé, la validation stricte refuse.
        self.grant()
        doc = json.loads(self.path.read_text())
        doc["payload"]["records"][0]["usages"] = ["publication_commercial"]
        doc["checksum"] = _checksum(doc["payload"])
        self.path.write_text(json.dumps(doc))
        d = self.authorize(usage="publication_commercial")
        self.assertEqual((d.allowed, d.code), (False, "store_corrupt"))


class TestRevocationExpiration(StoreCase):
    def test_revocation_immediate_across_instances_and_restart(self):
        self.grant()
        other = ConsentStoreSim(self.path)
        self.assertTrue(self.authorize(store=other).allowed)
        self.store.revoke(consent_id="consent_test0001", account_id=ACCT,
                          now=T0 + timedelta(minutes=5))
        for s in (self.store, other, ConsentStoreSim(self.path)):
            d = self.authorize(store=s, now=T0 + timedelta(minutes=6))
            self.assertEqual((d.allowed, d.code),
                             (False, "consent_revoked"))

    def test_revoke_refusals_keep_blocking(self):
        self.grant()
        self.assertRefused("account_mismatch", self.store.revoke,
                           consent_id="consent_test0001", account_id=ACCT2,
                           now=T0)
        self.assertTrue(self.authorize().allowed)
        self.store.revoke(consent_id="consent_test0001", account_id=ACCT,
                          now=T0)
        self.assertRefused("consent_already_revoked", self.store.revoke,
                           consent_id="consent_test0001", account_id=ACCT,
                           now=T0)
        self.assertRefused("consent_unknown", self.store.revoke,
                           consent_id="consent_inconnu1", account_id=ACCT,
                           now=T0)
        self.assertEqual(self.authorize().code, "consent_revoked")

    def test_revoke_before_grant_refused_store_not_bricked(self):
        self.grant()
        self.assertRefused("timestamp_before_grant", self.store.revoke,
                           consent_id="consent_test0001", account_id=ACCT,
                           now=T0 - timedelta(days=1))
        self.assertTrue(self.authorize().allowed)  # pas de corruption

    def test_expiration_boundary_inclusive(self):
        self.grant()
        just_before = T0 + timedelta(days=90) - timedelta(seconds=1)
        self.assertTrue(self.authorize(now=just_before).allowed)
        d = self.authorize(now=T0 + timedelta(days=90))
        self.assertEqual((d.allowed, d.code), (False, "consent_expired"))

    def test_authorize_never_writes(self):
        self.grant()
        before = self.path.read_bytes()
        self.authorize()
        self.authorize(account_id=ACCT2)
        self.assertEqual(self.path.read_bytes(), before)


class TestCorruptionFailClosed(StoreCase):
    def _corrupt_and_check(self, data: bytes):
        self.path.write_bytes(data)
        d = self.authorize()
        self.assertEqual((d.allowed, d.code), (False, "store_corrupt"))
        with self.assertRaises(StoreCorrupt):
            self.grant(consent_id="consent_test0002")
        self.assertEqual(self.path.read_bytes(), data)  # jamais écrasé

    def test_garbage_json(self):
        self.grant()
        self._corrupt_and_check(b"{pas du json")

    def test_empty_file_is_corrupt_not_empty_store(self):
        self.grant()
        self._corrupt_and_check(b"")

    def test_tampered_revocation_erased_detected_by_checksum(self):
        self.grant()
        self.store.revoke(consent_id="consent_test0001", account_id=ACCT,
                          now=T0)
        doc = json.loads(self.path.read_text())
        doc["payload"]["records"][0]["revoked_at"] = None  # sans recalcul
        self._corrupt_and_check(json.dumps(doc).encode())

    def test_unknown_schema_and_extra_field(self):
        self.grant()
        doc = json.loads(self.path.read_text())
        doc["payload"]["schema"] = "yourcut.voice-consent/2"
        doc["checksum"] = _checksum(doc["payload"])
        self._corrupt_and_check(json.dumps(doc).encode())

    def test_extra_record_field_rejected_even_with_checksum(self):
        self.grant()
        doc = json.loads(self.path.read_text())
        doc["payload"]["records"][0]["audio_ref"] = "secret.wav"
        doc["checksum"] = _checksum(doc["payload"])
        self._corrupt_and_check(json.dumps(doc).encode())

    def test_persist_failure_rolls_back(self):
        with mock.patch.object(ConsentStoreSim, "_persist",
                               side_effect=OSError("disque plein")):
            self.assertRefused("store_persist_failed", self.grant)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.authorize().code, "consent_unknown")
        self.grant()  # le store reste utilisable après l'échec
        self.assertTrue(self.authorize().allowed)


class TestConcurrency(StoreCase):
    def test_concurrent_authorizes_after_revoke_all_denied(self):
        self.grant()
        self.store.revoke(consent_id="consent_test0001", account_id=ACCT,
                          now=T0)
        results: list[str] = []

        def worker():
            s = ConsentStoreSim(self.path)
            results.append(self.authorize(store=s).code)

        threads = [threading.Thread(target=worker) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, ["consent_revoked"] * 16)

    def test_concurrent_grants_distinct_ids_no_loss(self):
        errors: list[Exception] = []

        def worker(i: int):
            try:
                s = ConsentStoreSim(self.path)
                self.grant(store=s, consent_id=f"consent_thread{i:02d}x")
            except Exception as exc:  # noqa: BLE001 - remonté en assert
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.store.snapshot()["records"]), 8)


if __name__ == "__main__":
    unittest.main()
