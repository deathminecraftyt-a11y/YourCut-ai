"""Tests logique pure P0 : aperçus avant/après hashés + jobs persistants.

Aucun rendu, aucun thread, aucun réseau : horloge injectée, store sur
répertoire temporaire. Lancer depuis la racine du dépôt :
    python3 -m unittest yourcut.catalogue.p0_apercus.tests.test_p0_apercus_jobs
"""

from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from yourcut.catalogue.p0_apercus import (
    JobError,
    JobStore,
    PreviewError,
    approve_pair,
    asset_id_for,
    build_pair,
    image_content_block,
    verify_asset_bytes,
)
from yourcut.catalogue.p0_apercus.jobs import LEASE_TTL, MAX_ATTEMPTS
from yourcut.catalogue.p0_apercus.previews import _ApprovalLedger

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
PLAN_HASH = "sha256:" + "a" * 64
PNG_BEFORE = b"\x89PNG\r\n\x1a\n" + b"avant" * 10
PNG_AFTER = b"\x89PNG\r\n\x1a\n" + b"apres" * 10


def make_pair(**overrides):
    kwargs = dict(
        project_id="yc_demo", timeline_id="tl_main", base_revision=42,
        plan_hash=PLAN_HASH, at_ticks=90_000,
        before=(PNG_BEFORE, "image/png", 640, 360),
        after=(PNG_AFTER, "image/png", 640, 360),
        now=NOW,
    )
    kwargs.update(overrides)
    return build_pair(**kwargs)


def code_of(fn) -> str:
    try:
        fn()
    except (PreviewError, JobError) as exc:
        return exc.code
    raise AssertionError("aucune erreur levée")


class PreviewPairTests(unittest.TestCase):
    def test_asset_id_is_content_hash(self):
        pair = make_pair()
        self.assertEqual(pair.before.asset_id, asset_id_for(PNG_BEFORE))
        self.assertEqual(
            pair.before.asset_id,
            "pv_" + hashlib.sha256(PNG_BEFORE).hexdigest())
        self.assertEqual(pair.after.sha256,
                         "sha256:" + hashlib.sha256(PNG_AFTER).hexdigest())
        # Mêmes octets -> même asset_id (déduplication), rôles distincts.
        self.assertNotEqual(pair.before.asset_id, pair.after.asset_id)

    def test_descriptor_has_no_bytes_path_url_or_base64(self):
        blob = json.dumps(make_pair().to_dict())
        for forbidden in ("base64", "/", "http", PNG_BEFORE.decode("latin1")):
            if forbidden == "/":
                continue  # media_type contient un slash, légitime
            self.assertNotIn(forbidden, blob)
        self.assertNotIn(str(Path.home()), blob)

    def test_image_block_returns_real_image_to_ai(self):
        pair = make_pair()
        block = image_content_block(pair.after, PNG_AFTER)
        self.assertEqual(block["type"], "image")
        self.assertEqual(block["mimeType"], "image/png")
        self.assertEqual(block["role"], "after")
        self.assertEqual(base64.b64decode(block["data"]), PNG_AFTER)

    def test_substituted_bytes_refused(self):
        pair = make_pair()
        self.assertEqual(
            code_of(lambda: verify_asset_bytes(pair.after, PNG_BEFORE)),
            "preview_hash_mismatch")
        self.assertEqual(
            code_of(lambda: image_content_block(pair.after, PNG_BEFORE)),
            "preview_hash_mismatch")

    def test_unchanged_pair_refused_honestly(self):
        self.assertEqual(
            code_of(lambda: make_pair(
                after=(PNG_BEFORE, "image/png", 640, 360))),
            "preview_unchanged")

    def test_magic_type_size_and_dimension_bounds(self):
        self.assertEqual(code_of(lambda: make_pair(
            before=(b"pas une image", "image/png", 640, 360))),
            "invalid_preview")
        self.assertEqual(code_of(lambda: make_pair(
            before=(PNG_BEFORE, "image/gif", 640, 360))), "invalid_preview")
        self.assertEqual(code_of(lambda: make_pair(
            before=(PNG_BEFORE, "image/png", 4000, 360))), "invalid_preview")
        big = b"\x89PNG\r\n\x1a\n" + b"x" * (2 * 1024 * 1024)
        self.assertEqual(code_of(lambda: make_pair(
            before=(big, "image/png", 640, 360))), "preview_too_large")

    def test_pair_hash_binds_plan_project_instant(self):
        base = make_pair()
        for overrides in ({"plan_hash": "sha256:" + "b" * 64},
                          {"project_id": "yc_autre"},
                          {"at_ticks": 91_000},
                          {"base_revision": 43}):
            self.assertNotEqual(make_pair(**overrides).pair_hash,
                                base.pair_hash)


class ApprovalTests(unittest.TestCase):
    def test_approval_on_exact_pair(self):
        pair = make_pair()
        receipt = approve_pair(pair, plan_hash=PLAN_HASH,
                               pair_hash=pair.pair_hash, nonce="n-1",
                               now=NOW + timedelta(minutes=1),
                               ledger=_ApprovalLedger())
        self.assertEqual(receipt.pair_hash, pair.pair_hash)

    def test_wrong_hash_expired_and_replay_refused(self):
        pair = make_pair()
        ledger = _ApprovalLedger()
        self.assertEqual(code_of(lambda: approve_pair(
            pair, plan_hash="sha256:" + "b" * 64, pair_hash=pair.pair_hash,
            nonce="n-1", now=NOW, ledger=ledger)), "preview_hash_mismatch")
        self.assertEqual(code_of(lambda: approve_pair(
            pair, plan_hash=PLAN_HASH, pair_hash=pair.pair_hash, nonce="n-1",
            now=pair.expires_at, ledger=ledger)), "preview_expired")
        approve_pair(pair, plan_hash=PLAN_HASH, pair_hash=pair.pair_hash,
                     nonce="n-1", now=NOW, ledger=ledger)
        self.assertEqual(code_of(lambda: approve_pair(
            pair, plan_hash=PLAN_HASH, pair_hash=pair.pair_hash, nonce="n-1",
            now=NOW, ledger=ledger)), "approval_replayed")


class JobStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.store = JobStore(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, store=None, **overrides):
        kwargs = dict(kind="captions", project_id="yc_demo",
                      params={"asset_id": "med_1"},
                      idempotency_key="cle-idempotence-1", now=NOW)
        kwargs.update(overrides)
        return (store or self.store).create(**kwargs)

    def test_create_persists_and_survives_restart(self):
        job = self.create()
        reopened = JobStore(self.dir)  # redémarrage simulé
        self.assertEqual(reopened.get(job.job_id).status, "queued")
        self.assertEqual(reopened.get(job.job_id).params,
                         {"asset_id": "med_1"})

    def test_idempotency_durable_and_conflict(self):
        first = self.create()
        again = self.create(store=JobStore(self.dir))
        self.assertEqual(again.job_id, first.job_id)  # pas de double job
        self.assertEqual(code_of(lambda: self.create(
            params={"asset_id": "med_2"})), "idempotency_conflict")
        # La clé en clair n'est jamais persistée ni exposée.
        raw = (self.dir / "jobs.json").read_text(encoding="utf-8")
        self.assertNotIn("cle-idempotence-1", raw)
        self.assertNotIn("idempotency", json.dumps(first.to_dict()))

    def test_sensitive_kind_requires_approved_plan(self):
        self.assertEqual(code_of(lambda: self.create(kind="render")),
                         "approval_required")
        pair = make_pair()
        job = self.create(kind="render", plan_hash=PLAN_HASH,
                          pair_hash=pair.pair_hash)
        self.assertEqual(job.pair_hash, pair.pair_hash)

    def test_secrets_and_absolute_paths_refused(self):
        self.assertEqual(code_of(lambda: self.create(
            params={"api_key": "x"})), "invalid_job")
        self.assertEqual(code_of(lambda: self.create(
            params={"source": "/home/user/video.mp4"})), "invalid_job")

    def test_lifecycle_and_monotone_progress(self):
        job = self.create()
        self.store.start(job.job_id, now=NOW)
        self.store.heartbeat(job.job_id, now=NOW, progress=0.4,
                             checkpoint={"segment": 12})
        self.assertEqual(code_of(lambda: self.store.heartbeat(
            job.job_id, now=NOW, progress=0.2)), "invalid_job")
        done = self.store.succeed(job.job_id, now=NOW,
                                  result={"asset_id": "med_out"})
        self.assertEqual((done.status, done.progress), ("succeeded", 1.0))
        # Terminal = immuable.
        self.assertEqual(code_of(lambda: self.store.cancel(
            job.job_id, now=NOW)), "invalid_transition")
        self.assertEqual(JobStore(self.dir).get(job.job_id).result,
                         {"asset_id": "med_out"})

    def test_failed_or_cancelled_publishes_no_partial_result(self):
        job = self.create()
        self.store.start(job.job_id, now=NOW)
        failed = self.store.fail(job.job_id, now=NOW, error_code="engine_down")
        self.assertIsNone(failed.result)

    def test_recovery_after_restart_with_checkpoint(self):
        job = self.create()
        self.store.start(job.job_id, now=NOW)
        self.store.heartbeat(job.job_id, now=NOW, progress=0.6,
                             checkpoint={"segment": 30})
        queued = self.create(idempotency_key="cle-idempotence-2")
        # Redémarrage après expiration du bail.
        reopened = JobStore(self.dir)
        later = NOW + LEASE_TTL + timedelta(seconds=1)
        recovered = reopened.recover(now=later)
        self.assertEqual([r.job_id for r in recovered], [job.job_id])
        interrupted = reopened.get(job.job_id)
        self.assertEqual(interrupted.status, "interrupted")
        self.assertEqual(interrupted.checkpoint, {"segment": 30})
        self.assertIsNone(interrupted.result)
        self.assertEqual(reopened.get(queued.job_id).status, "queued")
        # Reprise : requeue -> start (tentative 2), checkpoint conservé.
        reopened.requeue(job.job_id, now=later)
        resumed = reopened.start(job.job_id, now=later)
        self.assertEqual(resumed.attempt, 2)
        self.assertEqual(resumed.checkpoint, {"segment": 30})

    def test_live_lease_not_recovered(self):
        job = self.create()
        self.store.start(job.job_id, now=NOW)
        self.assertEqual(self.store.recover(
            now=NOW + timedelta(seconds=10)), [])
        self.assertEqual(self.store.get(job.job_id).status, "running")

    def test_attempts_capped_no_infinite_loop(self):
        job = self.create()
        now = NOW
        for _ in range(MAX_ATTEMPTS):
            self.store.start(job.job_id, now=now)
            now += LEASE_TTL + timedelta(seconds=1)
            self.store.recover(now=now)
            final = self.store.requeue(job.job_id, now=now)
        self.assertEqual(final.status, "failed")
        self.assertEqual(final.error_code, "attempts_exhausted")

    def test_corrupt_store_refused_not_guessed(self):
        (self.dir / "jobs.json").write_text("{pas du json", encoding="utf-8")
        self.assertEqual(code_of(lambda: JobStore(self.dir)),
                         "job_store_corrupt")


if __name__ == "__main__":
    unittest.main()
