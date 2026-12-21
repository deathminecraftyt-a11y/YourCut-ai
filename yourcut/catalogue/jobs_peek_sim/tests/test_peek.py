"""Tests prototype peek scopé jobs (store tmp uniquement)."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from yourcut.catalogue.jobs_idempotence_v2 import (
    JobIdempotenceError, JobStoreV2, request_hash)
from yourcut.catalogue.jobs_peek_sim import (
    JobsPeekSim, PeekGuardSim, PeekResult)

CANARY = "cle-canari-tres-secrete-123"


def kw(**over):
    base = dict(project_id="proj1", tool="export_create", actor_id="nlox",
                idempotency_key="k1", params_clean={"fmt": "mp4"})
    base.update(over)
    return base


class PeekCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "jobs.db")
        self.store = JobStoreV2(self.path)
        self.peek = JobsPeekSim(self.path)
        self.guard = PeekGuardSim(peek=self.peek, job_store=self.store)

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def create(self, **over):
        over.setdefault("approval_level", "plan")
        over.setdefault("plan_approved", True)
        return self.store.start(**kw(**over))

    def code_of(self, fn, **args):
        with self.assertRaises(JobIdempotenceError) as ctx:
            fn(**args)
        return ctx.exception


class TestClassification(PeekCase):
    def test_miss_replay_conflict(self):
        self.assertEqual(self.peek.peek(**kw()), PeekResult("miss"))
        job = self.create()
        r = self.peek.peek(**kw())
        self.assertEqual(r.outcome, "replay")
        self.assertTrue(r.replayed)
        self.assertEqual(r.job["job_id"], job["job_id"])
        self.assertEqual(r.job["status"], "queued")
        self.assertTrue(r.job["replayed"])
        c = self.peek.peek(**kw(params_clean={"fmt": "webm"}))
        self.assertEqual(c, PeekResult("conflict"))
        self.assertIsNone(c.job)  # aucun job_id divulgué sur conflit

    def test_autre_acteur_projet_outil_indistinguable(self):
        self.create()
        absent = self.peek.peek(**kw(idempotency_key="jamais-vue"))
        for over in (dict(actor_id="autre"), dict(project_id="proj2"),
                     dict(tool="template_apply")):
            with self.subTest(over=over):
                r = self.peek.peek(**kw(**over))
                self.assertEqual(r, absent)
                self.assertEqual(r.to_dict(), absent.to_dict())

    def test_replay_ne_divulgue_ni_params_ni_cle_ni_acteur(self):
        self.create(idempotency_key=CANARY)
        r = self.peek.peek(**kw(idempotency_key=CANARY))
        self.assertEqual(r.outcome, "replay")
        for forbidden in ("params_json", "params_clean", "actor_id",
                          "scoped_key", "idempotency_key"):
            self.assertNotIn(forbidden, r.job)
        self.assertNotIn(CANARY, repr(r.to_dict()))

    def test_request_hash_value_equivaut_params(self):
        job = self.create()
        by_params = self.peek.peek(**kw())
        args = kw()
        del args["params_clean"]
        by_hash = self.peek.peek(
            **args,
            request_hash_value=request_hash("export_create", {"fmt": "mp4"}))
        self.assertEqual(by_hash, by_params)
        self.assertEqual(by_hash.job["job_id"], job["job_id"])
        other = self.peek.peek(
            **args,
            request_hash_value=request_hash("export_create", {"fmt": "webm"}))
        self.assertEqual(other.outcome, "conflict")

    def test_exactement_un_de_params_ou_hash(self):
        args = kw()
        del args["params_clean"]
        self.assertEqual(self.code_of(self.peek.peek, **args).code,
                         "invalid_argument")
        self.assertEqual(
            self.code_of(self.peek.peek, **kw(),
                         request_hash_value="sha256:" + "0" * 64).code,
            "invalid_argument")
        for bad in ("", "sha256:xyz", "SHA256:" + "0" * 64, 42, None):
            with self.subTest(bad=bad):
                if bad is None:
                    continue
                self.assertEqual(
                    self.code_of(self.peek.peek, **args,
                                 request_hash_value=bad).code,
                    "invalid_argument")


class TestSansMutation(PeekCase):
    def test_peek_miss_ne_brule_pas_la_cle(self):
        for _ in range(3):
            self.assertEqual(self.peek.peek(**kw()).outcome, "miss")
        job = self.create()
        self.assertFalse(job["replayed"])

    def test_peek_replay_ne_touche_ni_statut_ni_revision(self):
        job = self.create()
        for _ in range(3):
            self.assertEqual(self.peek.peek(**kw()).job["revision"], 0)
        self.assertEqual(self.store.status(job["job_id"])["revision"], 0)
        self.assertEqual(self.peek.peek(
            **kw(params_clean={"fmt": "webm"})).outcome, "conflict")
        self.assertEqual(self.store.status(job["job_id"])["status"], "queued")

    def test_peek_fichier_absent_fail_closed_sans_creation(self):
        absent = os.path.join(self._tmp.name, "absent.db")
        err = self.code_of(JobsPeekSim(absent).peek, **kw())
        self.assertEqual(err.code, "job_peek_unavailable")
        self.assertFalse(os.path.exists(absent))

    def test_peek_fichier_illisible_fail_closed(self):
        bad = os.path.join(self._tmp.name, "bad.db")
        Path(bad).write_bytes(b"pas du sqlite" * 64)
        self.assertEqual(self.code_of(JobsPeekSim(bad).peek, **kw()).code,
                         "job_peek_unavailable")

    def test_statut_inconnu_corrompu_fail_closed(self):
        job = self.create()
        conn = sqlite3.connect(self.path)
        conn.execute("UPDATE jobs SET status='???' WHERE job_id=?",
                     (job["job_id"],))
        conn.commit()
        conn.close()
        self.assertEqual(self.code_of(self.peek.peek, **kw()).code,
                         "job_store_corrupt")

    def test_colonne_scope_alteree_miss_pas_fuite(self):
        job = self.create()
        conn = sqlite3.connect(self.path)
        conn.execute("UPDATE jobs SET actor_id='autre' WHERE job_id=?",
                     (job["job_id"],))
        conn.commit()
        conn.close()
        self.assertEqual(self.peek.peek(**kw()).outcome, "miss")
        self.assertEqual(self.peek.peek(**kw(actor_id="autre")).outcome,
                         "miss")


class TestRedemarrageEtEtats(PeekCase):
    def test_rejeu_apres_redemarrage_sans_start(self):
        # Régression cause racine : nouvel index chaîne vide, store rouvert,
        # peek classe rejeu/conflit avant toute preuve/consommation.
        job = self.create()
        self.store.close()
        self.store = JobStoreV2(self.path)
        peek = JobsPeekSim(self.path)
        r = peek.peek(**kw())
        self.assertEqual((r.outcome, r.job["job_id"]),
                         ("replay", job["job_id"]))
        self.assertEqual(
            peek.peek(**kw(params_clean={"fmt": "webm"})).outcome,
            "conflict")
        self.assertEqual(peek.peek(**kw(actor_id="autre")).outcome, "miss")

    def test_peek_seul_apres_fermeture_writer(self):
        job = self.create()
        self.store.close()
        r = JobsPeekSim(self.path).peek(**kw())
        self.assertEqual((r.outcome, r.job["job_id"]),
                         ("replay", job["job_id"]))
        self.store = JobStoreV2(self.path)  # pour tearDown

    def test_chemin_avec_espaces_et_point_interrogation(self):
        weird = os.path.join(self._tmp.name, "dossier jobs?x.db")
        store = JobStoreV2(weird)
        try:
            job = store.start(**kw())
            r = JobsPeekSim(weird).peek(**kw())
            self.assertEqual(r.job["job_id"], job["job_id"])
        finally:
            store.close()

    def test_deux_instances_peek_meme_fichier(self):
        job = self.create()
        a, b = JobsPeekSim(self.path), JobsPeekSim(self.path)
        self.assertEqual(a.peek(**kw()).job["job_id"], job["job_id"])
        self.assertEqual(b.peek(**kw()), a.peek(**kw()))

    def test_etats_terminaux_et_prepared_rejouent(self):
        failed = self.create(idempotency_key="kf")
        self.store.transition(failed["job_id"], expected_revision=0,
                              new_status="running")
        self.store.transition(failed["job_id"], expected_revision=1,
                              new_status="failed", error_code="boom")
        r = self.peek.peek(**kw(idempotency_key="kf"))
        self.assertEqual((r.outcome, r.job["status"], r.job["error_code"]),
                         ("replay", "failed", "boom"))

        sent = self.create(idempotency_key="ks", mode="publish")
        self.assertEqual(self.peek.peek(
            **kw(idempotency_key="ks")).job["status"], "prepared")
        self.store.transition(sent["job_id"], expected_revision=0,
                              new_status="sending")
        self.store.transition(sent["job_id"], expected_revision=1,
                              new_status="sent", publish_id="pub1")
        r = self.peek.peek(**kw(idempotency_key="ks"))
        self.assertEqual((r.job["status"], r.job["publish_id"]),
                         ("sent", "pub1"))

        done = self.create(idempotency_key="kd")
        self.store.transition(done["job_id"], expected_revision=0,
                              new_status="running")
        self.store.transition(done["job_id"], expected_revision=1,
                              new_status="succeeded",
                              output_asset_id="asset1")
        r = self.peek.peek(**kw(idempotency_key="kd"))
        self.assertEqual(r.job["status"], "succeeded")
        self.assertTrue(r.job["pair_hash"].startswith("sha256:"))
        self.store.supersede(done["job_id"],
                             replacement_job_id="job_remplacant1")
        r = self.peek.peek(**kw(idempotency_key="kd"))
        self.assertEqual((r.job["status"], r.job["replacement_job_id"]),
                         ("superseded", "job_remplacant1"))

    def test_tombstone_rejoue_puis_cle_liberee(self):
        job = self.create()
        self.store.transition(job["job_id"], expected_revision=0,
                              new_status="cancelled")
        self.store.purge(max_retained_terminal=0, now=1000.0,
                         tombstone_ttl_s=60.0)
        r = self.peek.peek(**kw())
        self.assertEqual((r.outcome, r.job["tombstone"]), ("replay", True))
        self.assertEqual(
            self.peek.peek(**kw(params_clean={"fmt": "webm"})).outcome,
            "conflict")
        self.store.purge_tombstones(now=1061.0)
        self.assertEqual(self.peek.peek(**kw()).outcome, "miss")
        nouveau = self.create()
        self.assertNotEqual(nouveau["job_id"], job["job_id"])
        self.assertFalse(nouveau["replayed"])


class TestValidation(PeekCase):
    def test_entrees_invalides_sans_echo_secret(self):
        cases = [
            kw(project_id=""), kw(project_id="a b"), kw(actor_id=None),
            kw(tool="Export"), kw(tool=""), kw(idempotency_key=""),
            kw(idempotency_key="x" * 257),
            kw(params_clean={"token": CANARY}),
            kw(params_clean={"blob": "x" * (64 * 1024)}),
            kw(params_clean={"v": float("nan")}),
            kw(params_clean={"v": {1, 2}}),
            kw(params_clean="pas-un-objet"),
        ]
        for args in cases:
            with self.subTest(args=str(args)[:60]):
                err = self.code_of(self.peek.peek, **args)
                self.assertEqual(err.code, "invalid_argument")
                self.assertNotIn(CANARY, str(err))

    def test_cle_brute_absente_du_fichier(self):
        self.create(idempotency_key=CANARY)
        self.assertEqual(
            self.peek.peek(**kw(idempotency_key=CANARY)).outcome, "replay")
        self.store.close()
        self.store = JobStoreV2(self.path)  # pour tearDown
        self.assertNotIn(CANARY.encode(), Path(self.path).read_bytes())


class TestGuardOrdre(PeekCase):
    def test_rejeu_avant_refus_sans_consommation(self):
        job = self.create()
        calls = []
        out = self.guard.start(
            **kw(), approval_level="plan", plan_approved=False,
            consume_approval=lambda: calls.append(1))
        self.assertEqual(out["job_id"], job["job_id"])
        self.assertTrue(out["replayed"])
        self.assertEqual(calls, [])  # preuve/jti intacts

    def test_conflit_avant_refus_sans_consommation(self):
        self.create()
        calls = []
        err = self.code_of(
            self.guard.start, **kw(params_clean={"fmt": "webm"}),
            approval_level="enhanced", plan_approved=False,
            consume_approval=lambda: calls.append(1))
        self.assertEqual(err.code, "idempotency_conflict")
        self.assertEqual(calls, [])

    def test_miss_sans_approbation_refus_cle_intacte(self):
        calls = []
        err = self.code_of(
            self.guard.start, **kw(), approval_level="plan",
            plan_approved=False,
            consume_approval=lambda: calls.append(1))
        self.assertEqual(err.code, "plan_approval_required")
        self.assertEqual(calls, [])
        out = self.guard.start(
            **kw(), approval_level="plan", plan_approved=True,
            consume_approval=lambda: calls.append(1))
        self.assertFalse(out["replayed"])
        self.assertEqual(calls, [1])
        # Second appel : rejeu, pas de seconde consommation.
        out2 = self.guard.start(
            **kw(), approval_level="plan", plan_approved=True,
            consume_approval=lambda: calls.append(1))
        self.assertEqual(out2["job_id"], out["job_id"])
        self.assertEqual(calls, [1])

    def test_miss_niveau_none_sans_consommation(self):
        calls = []
        out = self.guard.start(
            **kw(), approval_level="none",
            consume_approval=lambda: calls.append(1))
        self.assertEqual(out["status"], "queued")
        self.assertEqual(calls, [])

    def test_consommation_en_echec_rien_cree_retry_possible(self):
        def refuse():
            raise JobIdempotenceError("approval_unverified", "preuve KO")
        err = self.code_of(self.guard.start, **kw(),
                           approval_level="plan", plan_approved=True,
                           consume_approval=refuse)
        self.assertEqual(err.code, "approval_unverified")
        self.assertEqual(self.peek.peek(**kw()).outcome, "miss")
        out = self.guard.start(**kw(), approval_level="plan",
                               plan_approved=True,
                               consume_approval=lambda: None)
        self.assertFalse(out["replayed"])

    def test_peek_indisponible_fail_closed_rien_cree(self):
        absent = os.path.join(self._tmp.name, "absent.db")
        guard = PeekGuardSim(peek=JobsPeekSim(absent),
                             job_store=self.store)
        calls = []
        err = self.code_of(guard.start, **kw(), approval_level="plan",
                           plan_approved=True,
                           consume_approval=lambda: calls.append(1))
        self.assertEqual(err.code, "job_peek_unavailable")
        self.assertEqual(calls, [])
        self.assertFalse(self.create()["replayed"])  # rien n'avait été créé

    def test_autre_acteur_ne_rejoue_pas_via_guard(self):
        self.create()
        err = self.code_of(self.guard.start, **kw(actor_id="autre"),
                           approval_level="plan", plan_approved=False)
        self.assertEqual(err.code, "plan_approval_required")

    def test_course_creation_concurrente_meme_requete(self):
        # Miss au peek, création concurrente pendant la consommation :
        # start (autorité) rejoue, aucun doublon.
        created = []
        def consume():
            created.append(self.create())
        out = self.guard.start(**kw(), approval_level="plan",
                               plan_approved=True,
                               consume_approval=consume)
        self.assertTrue(out["replayed"])
        self.assertEqual(out["job_id"], created[0]["job_id"])

    def test_course_creation_concurrente_autre_requete(self):
        def consume():
            self.create(params_clean={"fmt": "webm"})
        err = self.code_of(self.guard.start, **kw(),
                           approval_level="plan", plan_approved=True,
                           consume_approval=consume)
        self.assertEqual(err.code, "idempotency_conflict")


class TestConcurrence(PeekCase):
    def test_peeks_paralleles_coherents(self):
        job = self.create()
        results, errors = [], []
        def worker():
            try:
                results.append(JobsPeekSim(self.path).peek(**kw()))
            except Exception as exc:  # pragma: no cover - échec rapporté
                errors.append(exc)
        threads = [threading.Thread(target=worker) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual({r.outcome for r in results}, {"replay"})
        self.assertEqual({r.job["job_id"] for r in results},
                         {job["job_id"]})

    def test_peek_pendant_creation_miss_ou_replay_jamais_conflit(self):
        outcomes, errors = [], []
        stop = threading.Event()
        def peeker():
            while not stop.is_set():
                try:
                    outcomes.append(self.peek.peek(**kw()).outcome)
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)
                    return
        t = threading.Thread(target=peeker)
        t.start()
        job = self.create()
        stop.set()
        t.join()
        self.assertEqual(errors, [])
        self.assertLessEqual(set(outcomes), {"miss", "replay"})
        final = self.peek.peek(**kw())
        self.assertEqual(final.job["job_id"], job["job_id"])


class TestGardeSource(unittest.TestCase):
    def test_lecture_seule_et_aucun_cablage_produit(self):
        src = (Path(__file__).resolve().parents[1] / "peek.py") \
            .read_text(encoding="utf-8")
        self.assertIn("mode=ro", src)
        self.assertIn("query_only", src)
        for forbidden in ("INSERT INTO", "UPDATE jobs", "DELETE FROM",
                          "CREATE TABLE", "yourcut.mcp", "yourcut.export",
                          "agent_loop", "write_path"):
            self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
