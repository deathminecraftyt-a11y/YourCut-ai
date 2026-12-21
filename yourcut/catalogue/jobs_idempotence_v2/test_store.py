"""Tests prototype jobs idempotence v2 (store tmp uniquement)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import unittest

from yourcut.catalogue.jobs_idempotence_v2 import (
    JobIdempotenceError, JobStoreV2, canonical_json, pair_hash,
    request_hash, scoped_key_hash)


def start(store, **kw):
    base = dict(project_id="proj1", tool="template_apply", actor_id="nlox",
                idempotency_key="k1", params_clean={"template_id": "t1"})
    base.update(kw)
    return store.start(**base)


def succeed(store, job, output="asset1"):
    r = store.transition(job["job_id"], expected_revision=job["revision"],
                         new_status="running")
    return store.transition(job["job_id"], expected_revision=r["revision"],
                            new_status="succeeded", output_asset_id=output)


class HashTests(unittest.TestCase):
    def test_canonical_cite_jobs_py(self):
        # Même sérialisation que yourcut/mcp/jobs.py::_canonical.
        self.assertEqual(canonical_json({"b": 1, "a": [2]}),
                         b'{"a":[2],"b":1}')

    def test_pair_hash_deterministe_et_sensible(self):
        h = pair_hash("job_1", "asset1", "sha256:abc")
        attendu = "sha256:" + hashlib.sha256(json.dumps(
            {"job_id": "job_1", "output_asset_id": "asset1",
             "request_hash": "sha256:abc"}, sort_keys=True,
            separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        self.assertEqual(h, attendu)
        self.assertNotEqual(h, pair_hash("job_1", "asset2", "sha256:abc"))
        self.assertNotEqual(h, pair_hash("job_2", "asset1", "sha256:abc"))
        self.assertNotEqual(h, pair_hash("job_1", "asset1", "sha256:abd"))

    def test_pair_hash_refuse_vide(self):
        with self.assertRaises(JobIdempotenceError):
            pair_hash("", "asset1", "sha256:abc")

    def test_request_hash_ordre_indifferent_valeur_sensible(self):
        self.assertEqual(request_hash("t", {"a": 1, "b": 2}),
                         request_hash("t", {"b": 2, "a": 1}))
        self.assertNotEqual(request_hash("t", {"a": 1}),
                            request_hash("t", {"a": 1, "reduced_motion": False}))

    def test_cle_scopee_sensible_chaque_dimension(self):
        base = scoped_key_hash("p", "tool_a", "nlox", "k")
        for autre in [("p2", "tool_a", "nlox", "k"),
                      ("p", "tool_b", "nlox", "k"),
                      ("p", "tool_a", "autre", "k"),
                      ("p", "tool_a", "nlox", "k2")]:
            self.assertNotEqual(base, scoped_key_hash(*autre))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "jobs.sqlite3")
        self.store = JobStoreV2(self.path)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def reopen(self):
        self.store.close()
        self.store = JobStoreV2(self.path)
        return self.store

    # scope
    def test_meme_cle_autre_projet_deux_jobs(self):
        a = start(self.store)
        b = start(self.store, project_id="proj2")
        self.assertNotEqual(a["job_id"], b["job_id"])
        self.assertFalse(b["replayed"])

    def test_meme_cle_autre_acteur_ou_outil_deux_jobs(self):
        a = start(self.store)
        self.assertNotEqual(a["job_id"],
                            start(self.store, actor_id="autre")["job_id"])
        self.assertNotEqual(a["job_id"],
                            start(self.store, tool="render_create")["job_id"])

    def test_rejeu_meme_scope_meme_job(self):
        a = start(self.store)
        b = start(self.store)
        self.assertEqual(a["job_id"], b["job_id"])
        self.assertTrue(b["replayed"])

    def test_conflit_meme_scope_params_differents(self):
        start(self.store)
        with self.assertRaises(JobIdempotenceError) as cm:
            start(self.store, params_clean={"template_id": "t2"})
        self.assertEqual(cm.exception.code, "idempotency_conflict")

    def test_cle_brute_absente_du_fichier(self):
        start(self.store, idempotency_key="cle-secrete-canari")
        self.store.close()
        with open(self.path, "rb") as fh:
            self.assertNotIn(b"cle-secrete-canari", fh.read())
        self.store = JobStoreV2(self.path)

    # rejeu avant refus approbation, selon état
    def test_creation_sans_approbation_refusee_cle_non_brulee(self):
        with self.assertRaises(JobIdempotenceError) as cm:
            start(self.store, approval_level="plan", plan_approved=False)
        self.assertEqual(cm.exception.code, "plan_approval_required")
        ok = start(self.store, approval_level="plan", plan_approved=True)
        self.assertFalse(ok["replayed"])

    def test_rejeu_avant_refus_approbation_queued(self):
        a = start(self.store, approval_level="plan", plan_approved=True)
        b = start(self.store, approval_level="enhanced", plan_approved=False)
        self.assertTrue(b["replayed"])
        self.assertEqual(a["job_id"], b["job_id"])

    def test_rejeu_avant_refus_apres_failed_et_cancelled(self):
        a = start(self.store)
        r = self.store.transition(a["job_id"], expected_revision=0,
                                  new_status="running")
        self.store.transition(a["job_id"], expected_revision=r["revision"],
                              new_status="failed", error_code="boom")
        b = start(self.store, approval_level="plan", plan_approved=False)
        self.assertEqual((b["status"], b["replayed"]), ("failed", True))
        c = start(self.store, idempotency_key="k2")
        self.store.transition(c["job_id"], expected_revision=0,
                              new_status="cancelled")
        d = start(self.store, idempotency_key="k2",
                  approval_level="plan", plan_approved=False)
        self.assertEqual((d["status"], d["replayed"]), ("cancelled", True))

    def test_conflit_avant_refus_approbation(self):
        start(self.store, approval_level="plan", plan_approved=True)
        with self.assertRaises(JobIdempotenceError) as cm:
            start(self.store, params_clean={"template_id": "t2"},
                  approval_level="plan", plan_approved=False)
        self.assertEqual(cm.exception.code, "idempotency_conflict")

    def test_autre_acteur_ne_rejoue_pas_et_approbation_sapplique(self):
        start(self.store, approval_level="plan", plan_approved=True)
        with self.assertRaises(JobIdempotenceError) as cm:
            start(self.store, actor_id="autre", approval_level="plan",
                  plan_approved=False)
        self.assertEqual(cm.exception.code, "plan_approval_required")

    # transitions CAS / pair_hash
    def test_succeeded_pose_pair_hash(self):
        a = succeed(self.store, start(self.store))
        self.assertEqual(a["pair_hash"], pair_hash(
            a["job_id"], "asset1", a["request_hash"]))

    def test_cas_revision_perimee(self):
        a = start(self.store)
        self.store.transition(a["job_id"], expected_revision=0,
                              new_status="running")
        with self.assertRaises(JobIdempotenceError) as cm:
            self.store.transition(a["job_id"], expected_revision=0,
                                  new_status="cancelled")
        self.assertEqual(cm.exception.code, "stale_state")
        self.assertEqual(cm.exception.detail["current_status"], "running")

    def test_transition_illegale_et_terminal_fige(self):
        a = start(self.store)
        with self.assertRaises(JobIdempotenceError) as cm:
            self.store.transition(a["job_id"], expected_revision=0,
                                  new_status="succeeded",
                                  output_asset_id="asset1")
        self.assertEqual(cm.exception.code, "invalid_transition")

    def test_validation_fail_closed(self):
        for kw in [dict(project_id="../x"), dict(tool="Template"),
                   dict(idempotency_key=""), dict(approval_level="fort"),
                   dict(params_clean={"path": "/tmp/x"}),
                   dict(params_clean={"x": float("nan")})]:
            with self.assertRaises(JobIdempotenceError, msg=str(kw)):
                start(self.store, **kw)

    # purge tombstone
    def test_purge_tombstone_rejeu_sans_resurrection(self):
        a = succeed(self.store, start(self.store))
        out = self.store.purge(max_retained_terminal=0, now=1000.0,
                               tombstone_ttl_s=3600.0)
        self.assertEqual(out["tombstoned"], [a["job_id"]])
        b = start(self.store, approval_level="plan", plan_approved=False)
        self.assertTrue(b["replayed"] and b["tombstone"])
        self.assertEqual((b["job_id"], b["status"], b["pair_hash"]),
                         (a["job_id"], "succeeded", a["pair_hash"]))

    def test_tombstone_conflit_si_hash_different(self):
        succeed(self.store, start(self.store))
        self.store.purge(max_retained_terminal=0, now=0.0,
                         tombstone_ttl_s=10.0)
        with self.assertRaises(JobIdempotenceError) as cm:
            start(self.store, params_clean={"template_id": "t2"})
        self.assertEqual(cm.exception.code, "idempotency_conflict")

    def test_tombstone_expire_libere_la_cle(self):
        a = succeed(self.store, start(self.store))
        self.store.purge(max_retained_terminal=0, now=0.0,
                         tombstone_ttl_s=10.0)
        self.assertEqual(self.store.purge_tombstones(now=5.0)["released"], [])
        self.assertEqual(self.store.purge_tombstones(now=10.0)["released"],
                         [a["job_id"]])
        b = start(self.store)
        self.assertFalse(b["replayed"])
        self.assertNotEqual(a["job_id"], b["job_id"])

    def test_purge_ne_touche_ni_actifs_ni_prepared(self):
        start(self.store)
        start(self.store, idempotency_key="kp", mode="publish",
              tool="publish_create")
        out = self.store.purge(max_retained_terminal=0, now=0.0,
                               tombstone_ttl_s=10.0)
        self.assertEqual(out["tombstoned"], [])

    def test_purge_retention_garde_les_recents(self):
        ids = []
        for i in range(3):
            ids.append(succeed(self.store, start(
                self.store, idempotency_key=f"k{i}"))["job_id"])
        out = self.store.purge(max_retained_terminal=2, now=0.0,
                               tombstone_ttl_s=10.0)
        self.assertEqual(out["tombstoned"], [ids[0]])

    # redémarrage
    def test_redemarrage_rejeu_meme_job(self):
        a = succeed(self.store, start(self.store))
        self.reopen()
        b = start(self.store)
        self.assertEqual((b["job_id"], b["status"], b["pair_hash"]),
                         (a["job_id"], "succeeded", a["pair_hash"]))
        self.assertTrue(b["replayed"])

    def test_redemarrage_queued_survit_running_echoue_propre(self):
        q = start(self.store, idempotency_key="kq")
        r = start(self.store, idempotency_key="kr")
        self.store.transition(r["job_id"], expected_revision=0,
                              new_status="running")
        self.reopen()
        self.assertEqual(self.store.status(q["job_id"])["status"], "queued")
        st = self.store.status(r["job_id"])
        self.assertEqual((st["status"], st["error_code"],
                          st["output_asset_id"]),
                         ("failed", "interrupted_restart", None))

    # superseded consommateurs
    def test_supersede_sans_consommateur(self):
        a = succeed(self.store, start(self.store))
        b = succeed(self.store, start(self.store, idempotency_key="k2"),
                    output="asset2")
        out = self.store.supersede(a["job_id"],
                                   replacement_job_id=b["job_id"])
        self.assertEqual(out["status"], "superseded")
        self.assertEqual(out["replacement_job_id"], b["job_id"])
        self.assertFalse(out["consumer_repair_required"])
        # Rejeu de l'ancien : superseded + remplaçant, pas de recréation.
        replay = start(self.store)
        self.assertEqual((replay["status"], replay["replacement_job_id"]),
                         ("superseded", b["job_id"]))

    def test_supersede_consomme_bloque_puis_force_stale(self):
        a = succeed(self.store, start(self.store))
        self.store.register_consumer(a["job_id"], consumer_id="clip7",
                                     kind="timeline_insert")
        with self.assertRaises(JobIdempotenceError) as cm:
            self.store.supersede(a["job_id"])
        self.assertEqual(cm.exception.code,
                         "superseded_blocked_by_consumers")
        self.assertEqual(self.store.status(a["job_id"])["status"],
                         "succeeded")
        out = self.store.supersede(a["job_id"], force=True)
        self.assertTrue(out["consumer_repair_required"])
        self.assertEqual(out["consumers"],
                         [{"consumer_id": "clip7",
                           "kind": "timeline_insert", "stale": True}])

    def test_consommateur_refuse_avant_succes(self):
        a = start(self.store)
        with self.assertRaises(JobIdempotenceError):
            self.store.register_consumer(a["job_id"], consumer_id="c1",
                                         kind="timeline_insert")

    def test_cancel_batch_mixte_atomique(self):
        q = start(self.store, idempotency_key="kq")
        libre = succeed(self.store, start(self.store, idempotency_key="kl"))
        consomme = succeed(self.store, start(self.store,
                                             idempotency_key="kc"))
        self.store.register_consumer(consomme["job_id"], consumer_id="clip1",
                                     kind="timeline_insert")
        out = self.store.cancel_batch(
            [q["job_id"], libre["job_id"], consomme["job_id"], "job_absent"])
        self.assertEqual(out["cancelled"], [q["job_id"]])
        self.assertEqual(out["superseded"], [libre["job_id"]])
        self.assertEqual([b["reason"] for b in out["blocked"]],
                         ["consumed", "job_not_found"])
        self.assertEqual(self.store.status(consomme["job_id"])["status"],
                         "succeeded")

    # prepared → sent
    def test_prepared_claim_reevalue_approbation(self):
        p = start(self.store, mode="publish", tool="publish_create",
                  approval_level="enhanced", plan_approved=True)
        self.assertEqual(p["status"], "prepared")
        with self.assertRaises(JobIdempotenceError) as cm:
            self.store.claim_send(p["job_id"], expected_revision=0,
                                  approval_level_now="enhanced",
                                  plan_approved_now=False)
        self.assertEqual(cm.exception.code, "plan_approval_required")
        self.assertEqual(self.store.status(p["job_id"])["status"],
                         "prepared")

    def test_prepared_scheduled_sending_sent(self):
        p = start(self.store, mode="publish", tool="publish_create")
        s = self.store.transition(p["job_id"], expected_revision=0,
                                  new_status="scheduled")
        c = self.store.claim_send(p["job_id"],
                                  expected_revision=s["revision"],
                                  approval_level_now="none",
                                  plan_approved_now=False)
        sent = self.store.transition(p["job_id"],
                                     expected_revision=c["revision"],
                                     new_status="sent", publish_id="pub1")
        self.assertEqual((sent["status"], sent["publish_id"]),
                         ("sent", "pub1"))
        replay = start(self.store, mode="publish", tool="publish_create",
                       approval_level="enhanced", plan_approved=False)
        self.assertEqual((replay["status"], replay["publish_id"]),
                         ("sent", "pub1"))

    def test_echec_envoi_retour_prepared(self):
        p = start(self.store, mode="publish", tool="publish_create")
        c = self.store.claim_send(p["job_id"], expected_revision=0,
                                  approval_level_now="none",
                                  plan_approved_now=False)
        back = self.store.transition(p["job_id"],
                                     expected_revision=c["revision"],
                                     new_status="prepared")
        self.assertEqual(back["status"], "prepared")

    def test_redemarrage_sending_send_uncertain_pas_de_renvoi(self):
        p = start(self.store, mode="publish", tool="publish_create")
        self.store.claim_send(p["job_id"], expected_revision=0,
                              approval_level_now="none",
                              plan_approved_now=False)
        self.reopen()
        st = self.store.status(p["job_id"])
        self.assertEqual(st["status"], "send_uncertain")
        with self.assertRaises(JobIdempotenceError):
            self.store.claim_send(p["job_id"],
                                  expected_revision=st["revision"],
                                  approval_level_now="none",
                                  plan_approved_now=False)
        # Réconciliation explicite : confirmé non parti → prepared.
        back = self.store.transition(p["job_id"],
                                     expected_revision=st["revision"],
                                     new_status="prepared")
        self.assertEqual(back["status"], "prepared")

    # concurrence
    def test_concurrence_meme_cle_un_seul_createur(self):
        results, errors = [], []
        def worker():
            try:
                results.append(start(self.store))
            except JobIdempotenceError as exc:  # pragma: no cover
                errors.append(exc.code)
        threads = [threading.Thread(target=worker) for _ in range(32)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len({r["job_id"] for r in results}), 1)
        self.assertEqual(sum(1 for r in results if not r["replayed"]), 1)
        self.assertEqual(sum(1 for r in results if r["replayed"]), 31)

    def test_concurrence_params_differents_un_gagnant(self):
        results, errors = [], []
        def worker(i):
            try:
                results.append(start(
                    self.store, params_clean={"template_id": f"t{i}"}))
            except JobIdempotenceError as exc:
                errors.append(exc.code)
        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 1)
        self.assertEqual(errors, ["idempotency_conflict"] * 15)

    def test_concurrence_deux_instances_meme_fichier(self):
        autre = JobStoreV2(self.path)
        try:
            results = []
            def worker(store):
                results.append(start(store))
            threads = [threading.Thread(target=worker, args=(s,))
                       for s in [self.store, autre] * 8]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(len({r["job_id"] for r in results}), 1)
            self.assertEqual(sum(1 for r in results if not r["replayed"]), 1)
        finally:
            autre.close()

    def test_concurrence_claim_send_un_seul_gagnant(self):
        p = start(self.store, mode="publish", tool="publish_create")
        results, errors = [], []
        def worker():
            try:
                results.append(self.store.claim_send(
                    p["job_id"], expected_revision=0,
                    approval_level_now="none", plan_approved_now=False))
            except JobIdempotenceError as exc:
                errors.append(exc.code)
        threads = [threading.Thread(target=worker) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 1)
        self.assertEqual(errors, ["stale_state"] * 15)

    def test_concurrence_fin_vs_cancel_batch_un_seul_issue(self):
        a = start(self.store)
        self.store.transition(a["job_id"], expected_revision=0,
                              new_status="running")
        outcomes = []
        def finir():
            try:
                self.store.transition(a["job_id"], expected_revision=1,
                                      new_status="succeeded",
                                      output_asset_id="asset1")
                outcomes.append("succeeded")
            except JobIdempotenceError:
                outcomes.append("fin_refusee")
        def annuler():
            out = self.store.cancel_batch([a["job_id"]])
            outcomes.append("cancelled" if out["cancelled"] else "bloque")
        threads = [threading.Thread(target=finir),
                   threading.Thread(target=annuler)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        final = self.store.status(a["job_id"])["status"]
        # Fin d'abord : succeeded puis lot -> superseded (non consommé).
        # Annulation d'abord : cancelled et la fin CAS est refusée.
        self.assertIn(final, ("superseded", "cancelled"))
        if final == "superseded":
            self.assertIn("succeeded", outcomes)
        else:
            self.assertIn("cancelled", outcomes)
            self.assertIn("fin_refusee", outcomes)


if __name__ == "__main__":
    unittest.main()
