"""Tests jobs_store_sim — tmp/SQLite, aucun job réel.

Lancer : python3 -m unittest yourcut.catalogue.jobs_store_sim.tests.test_store
"""
from __future__ import annotations

import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from ..store import (
    IdempotencyConflict, InvalidTransition, JobsStoreSim, NotFound,
    StaleLease, ValidationError,
)

S = dict(project_id="projet-sim", tool="export_sim", actor="agent-sim")


class Clock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="jobs-store-test-"))
        self.path = self.dir / "jobs.db"
        self.clock = Clock()
        self.store = JobsStoreSim(self.path, max_running=2,
                                  lease_seconds=30.0, clock=self.clock)

    def tearDown(self) -> None:
        self.store.close()

    def create(self, key="cle-sim-0001", payload=None, **kw):
        return self.store.create(**S, idempotency_key=key,
                                 payload=payload or {"sim": 1}, **kw)


class TestIdempotence(Base):
    def test_rejeu_meme_scope_meme_payload(self):
        a = self.create()
        b = self.create()
        self.assertTrue(a.created)
        self.assertFalse(b.created)
        self.assertEqual(a.job_id, b.job_id)
        self.assertEqual(b.state, "queued")

    def test_rejeu_apres_succes_ne_recree_pas(self):
        a = self.create()
        claimed = self.store.claim_next(worker_id="w1")
        self.store.succeed(a.job_id, lease_token=claimed.lease_token,
                           result={"sim": "ok"})
        replay = self.create()
        self.assertFalse(replay.created)
        self.assertEqual(replay.state, "succeeded")
        self.assertIsNone(self.store.claim_next(worker_id="w2"))

    def test_conflit_payload_different_original_intact(self):
        a = self.create()
        with self.assertRaises(IdempotencyConflict):
            self.create(payload={"sim": 2})
        got = self.store.get(a.job_id, **S)
        self.assertEqual(got.payload, {"sim": 1})
        self.assertEqual(got.state, "queued")

    def test_meme_cle_autre_scope_job_distinct(self):
        a = self.create()
        for override in (dict(project_id="autre-projet"),
                         dict(tool="autre_outil"),
                         dict(actor="autre-agent")):
            other = self.store.create(**{**S, **override},
                                      idempotency_key="cle-sim-0001",
                                      payload={"sim": 1})
            self.assertTrue(other.created)
            self.assertNotEqual(other.job_id, a.job_id)

    def test_cle_brute_jamais_stockee(self):
        self.create(key="cle-secrete-sim-9999")
        raw = sqlite3.connect(str(self.path))
        dump = "\n".join(str(r) for t in ("jobs", "tombstones")
                         for r in raw.execute(f"SELECT * FROM {t}"))
        raw.close()
        self.assertNotIn("cle-secrete-sim-9999", dump)

    def test_get_hors_scope_not_found(self):
        a = self.create()
        with self.assertRaises(NotFound):
            self.store.get(a.job_id, **{**S, "actor": "intrus-sim"})
        with self.assertRaises(NotFound):
            self.store.cancel(a.job_id, **{**S, "project_id": "autre"})

    def test_validation(self):
        with self.assertRaises(ValidationError):
            self.create(key="court")
        with self.assertRaises(ValidationError):
            self.store.create(**{**S, "tool": "Outil Invalide"},
                              idempotency_key="cle-sim-0009",
                              payload={})
        with self.assertRaises(ValidationError):
            self.create(payload={"x": float("nan")})
        with self.assertRaises(ValidationError):  # {1:..} vs {"1":..}
            self.create(payload={1: "a"})
        with self.assertRaises(ValidationError):  # hors tmp : refusé
            JobsStoreSim(Path.home() / "jobs-sim-interdit.db")


class TestEtatsEtRenvoi(Base):
    def test_cycle_nominal_et_heartbeat(self):
        a = self.create()
        claimed = self.store.claim_next(worker_id="w1")
        self.assertEqual((claimed.state, claimed.attempts), ("running", 1))
        self.clock.advance(20)
        self.store.heartbeat(a.job_id, lease_token=claimed.lease_token)
        self.clock.advance(20)  # lease initial dépassé, heartbeat a prolongé
        done = self.store.succeed(a.job_id,
                                  lease_token=claimed.lease_token,
                                  result={"sim": "ok"})
        self.assertEqual(done.state, "succeeded")

    def test_mauvais_jeton_fencing(self):
        a = self.create()
        self.store.claim_next(worker_id="w1")
        with self.assertRaises(StaleLease):
            self.store.succeed(a.job_id, lease_token="faux-jeton",
                               result={})
        self.assertEqual(self.store.get(a.job_id, **S).state, "running")

    def test_uncertain_aucun_renvoi_silencieux(self):
        a = self.create()
        claimed = self.store.claim_next(worker_id="w1")
        self.store.mark_uncertain(a.job_id,
                                  lease_token=claimed.lease_token)
        self.assertIsNone(self.store.claim_next(worker_id="w2"))
        with self.assertRaises(InvalidTransition):
            self.store.retry(a.job_id, **S,
                             new_idempotency_key="cle-sim-retry1")
        with self.assertRaises(InvalidTransition):
            self.store.cancel(a.job_id, **S)
        # Rejeu idempotent : renvoie l'uncertain, ne relance rien.
        self.assertEqual(self.create().state, "uncertain")
        # Seule sortie : reconcile explicite.
        out = self.store.reconcile(a.job_id, **S,
                                   confirmed_state="succeeded",
                                   result={"sim": "confirme"})
        self.assertEqual(out.state, "succeeded")
        with self.assertRaises(InvalidTransition):
            self.store.reconcile(a.job_id, **S, confirmed_state="failed")

    def test_cancel_queued_seulement_et_retry_lie(self):
        a = self.create()
        self.assertEqual(self.store.cancel(a.job_id, **S).state,
                         "cancelled")
        retry = self.store.retry(a.job_id, **S,
                                 new_idempotency_key="cle-sim-retry2")
        self.assertTrue(retry.created)
        self.assertEqual(retry.retry_of, a.job_id)
        claimed = self.store.claim_next(worker_id="w1")
        with self.assertRaises(InvalidTransition):  # running non annulable
            self.store.cancel(retry.job_id, **S)
        self.store.fail(retry.job_id, lease_token=claimed.lease_token,
                        error_code="sim_echec_certain")
        again = self.store.retry(retry.job_id, **S,
                                 new_idempotency_key="cle-sim-retry3")
        self.assertEqual(again.state, "queued")


class TestConcurrenceBornee(Base):
    def test_borne_globale_et_fifo(self):
        ids = [self.create(key=f"cle-sim-000{i}",
                           payload={"sim": i}).job_id for i in range(4)]
        first = self.store.claim_next(worker_id="w1")
        second = self.store.claim_next(worker_id="w2")
        self.assertEqual([first.job_id, second.job_id], ids[:2])  # FIFO
        self.assertIsNone(self.store.claim_next(worker_id="w3"))
        self.assertEqual(self.store.capacity(),
                         {"running": 2, "queued": 2, "max_running": 2,
                          "slots_free": 0})
        self.store.succeed(first.job_id, lease_token=first.lease_token,
                           result={})
        self.assertEqual(self.store.claim_next(worker_id="w3").job_id,
                         ids[2])

    def test_borne_par_projet_sans_blocage_tete_de_file(self):
        store = JobsStoreSim(self.dir / "per-project.db", max_running=4,
                             max_running_per_project=1, clock=self.clock)
        try:
            for i in range(2):
                store.create(**S, idempotency_key=f"cle-proj-a-{i}",
                             payload={"sim": i})
            other = store.create(**{**S, "project_id": "projet-b"},
                                 idempotency_key="cle-proj-b-0",
                                 payload={"sim": 9})
            self.assertIsNotNone(store.claim_next(worker_id="w1"))
            # Projet A saturé (1/1) mais B passe : pas de head-of-line.
            claimed = store.claim_next(worker_id="w2")
            self.assertEqual(claimed.job_id, other.job_id)
            self.assertIsNone(store.claim_next(worker_id="w3"))
        finally:
            store.close()

    def test_course_creation_meme_cle_un_seul_job(self):
        results, errors = [], []

        def worker():
            try:
                s = JobsStoreSim(self.path, max_running=2, clock=self.clock)
                results.append(s.create(**S, idempotency_key="cle-course-1",
                                        payload={"sim": 1}))
                s.close()
            except Exception as exc:  # noqa: BLE001 - remonté en assert
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        self.assertEqual(errors, [])
        self.assertEqual(len({r.job_id for r in results}), 1)
        self.assertEqual(sum(r.created for r in results), 1)

    def test_course_claim_borne_respectee(self):
        for i in range(10):
            self.create(key=f"cle-claim-{i:02d}", payload={"sim": i})
        claimed, errors = [], []
        lock = threading.Lock()

        def worker(n):
            try:
                s = JobsStoreSim(self.path, max_running=2, clock=self.clock)
                job = s.claim_next(worker_id=f"w{n}")
                if job is not None:
                    with lock:
                        claimed.append(job.job_id)
                s.close()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        self.assertEqual(errors, [])
        self.assertEqual(len(claimed), 2)          # borne, pas plus
        self.assertEqual(len(set(claimed)), 2)     # jamais le même job


class TestReprise(Base):
    def _restart(self) -> JobsStoreSim:
        self.store.close()
        self.store = JobsStoreSim(self.path, max_running=2,
                                  lease_seconds=30.0, clock=self.clock)
        return self.store

    def test_redemarrage_simule(self):
        effect = self.create(key="cle-restart-effet", payload={"sim": "e"})
        pure = self.create(key="cle-restart-pur", payload={"sim": "p"},
                           side_effect=False)
        queued = self.create(key="cle-restart-file", payload={"sim": "q"})
        self.store.claim_next(worker_id="w1")  # effect -> running
        self.store.claim_next(worker_id="w2")  # pure -> running
        store = self._restart()
        with self.assertRaises(ValidationError):  # confirmation exigée
            store.recover_on_startup(confirm_previous_stopped=False)
        counts = store.recover_on_startup(confirm_previous_stopped=True)
        self.assertEqual(counts,
                         {"requeued": 1, "uncertain": 1, "failed": 0})
        self.assertEqual(store.get(effect.job_id, **S).state, "uncertain")
        self.assertEqual(store.get(effect.job_id, **S).error_code,
                         "interrupted_restart")
        self.assertEqual(store.get(pure.job_id, **S).state, "queued")
        self.assertEqual(store.get(queued.job_id, **S).state, "queued")
        # Idempotent : second appel, rien ne bouge.
        self.assertEqual(
            store.recover_on_startup(confirm_previous_stopped=True),
            {"requeued": 0, "uncertain": 0, "failed": 0})
        # L'uncertain n'est jamais réclamé après reprise.
        claimed = {store.claim_next(worker_id="w3").job_id,
                   store.claim_next(worker_id="w4").job_id}
        self.assertEqual(claimed, {pure.job_id, queued.job_id})

    def test_lease_expire_pur_requeue_bornee_puis_failed(self):
        pure = self.create(side_effect=False, max_attempts=2)
        self.store.claim_next(worker_id="w1")
        self.clock.advance(31)
        self.assertEqual(self.store.recover_expired_leases(),
                         {"requeued": 1, "uncertain": 0, "failed": 0})
        claimed = self.store.claim_next(worker_id="w2")
        self.assertEqual(claimed.attempts, 2)
        self.clock.advance(31)
        self.assertEqual(self.store.recover_expired_leases(),
                         {"requeued": 0, "uncertain": 0, "failed": 1})
        got = self.store.get(pure.job_id, **S)
        self.assertEqual((got.state, got.error_code),
                         ("failed", "attempts_exhausted"))

    def test_lease_expire_effet_uncertain_et_ancien_worker_bloque(self):
        a = self.create()
        claimed = self.store.claim_next(worker_id="w1")
        self.clock.advance(31)
        with self.assertRaises(StaleLease):  # lease expiré : plus d'écriture
            self.store.succeed(a.job_id, lease_token=claimed.lease_token,
                               result={})
        self.assertEqual(self.store.recover_expired_leases(),
                         {"requeued": 0, "uncertain": 1, "failed": 0})
        self.assertEqual(self.store.get(a.job_id, **S).state, "uncertain")


class TestPurgeTombstones(Base):
    def _succeed(self, key="cle-sim-0001"):
        job = self.create(key=key)
        claimed = self.store.claim_next(worker_id="w1")
        self.store.succeed(job.job_id, lease_token=claimed.lease_token,
                           result={"sim": "ok"})
        return job

    def test_purge_rejeu_sans_resurrection_puis_expiration(self):
        self._succeed()
        self.assertEqual(self.store.purge_terminal(
            older_than_seconds=0, tombstone_retention_seconds=100), 1)
        with self.assertRaises(NotFound):
            self.store.get("job_disparu", **S)
        replay = self.create()  # même clé + même payload
        self.assertFalse(replay.created)
        self.assertEqual(replay.error_code, "purged_tombstone")
        self.assertEqual(replay.state, "succeeded")
        self.assertIsNone(self.store.claim_next(worker_id="w2"))
        with self.assertRaises(IdempotencyConflict):
            self.create(payload={"sim": "autre"})
        # Avant expiration : rien à purger ; après : clé libérée.
        self.assertEqual(self.store.purge_tombstones(), 0)
        self.clock.advance(101)
        self.assertEqual(self.store.purge_tombstones(), 1)
        fresh = self.create()
        self.assertTrue(fresh.created)
        self.assertEqual(fresh.state, "queued")

    def test_purge_ne_touche_jamais_actifs_ni_uncertain(self):
        uncertain = self.create(key="cle-purge-unc", payload={"sim": "u"})
        c_unc = self.store.claim_next(worker_id="w0")
        self.store.mark_uncertain(c_unc.job_id,
                                  lease_token=c_unc.lease_token)
        queued = self.create(key="cle-purge-file", payload={"sim": "q"})
        running = self.create(key="cle-purge-run", payload={"sim": "r"})
        c1 = self.store.claim_next(worker_id="w1")   # FIFO: queued -> running
        self.assertEqual(c1.job_id, queued.job_id)
        self.clock.advance(10_000)
        self.assertEqual(self.store.purge_terminal(
            older_than_seconds=0, tombstone_retention_seconds=100), 0)
        self.assertEqual(self.store.get(c1.job_id, **S).state, "running")
        self.assertEqual(self.store.get(uncertain.job_id, **S).state,
                         "uncertain")
        self.assertEqual(self.store.get(running.job_id, **S).state,
                         "queued")

    def test_purge_respecte_age_minimum(self):
        self._succeed()
        self.assertEqual(self.store.purge_terminal(
            older_than_seconds=3600, tombstone_retention_seconds=100), 0)
        self.clock.advance(3601)
        self.assertEqual(self.store.purge_terminal(
            older_than_seconds=3600, tombstone_retention_seconds=100), 1)


class TestGardesSource(unittest.TestCase):
    def test_aucun_moteur_reseau_ni_sous_processus(self):
        src = (Path(__file__).resolve().parent.parent / "store.py"
               ).read_text(encoding="utf-8")
        for forbidden in ("import subprocess", "import socket",
                          "urllib", "requests", "os.system", "eval(",
                          "exec("):
            self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
