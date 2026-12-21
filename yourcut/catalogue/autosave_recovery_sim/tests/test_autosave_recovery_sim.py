"""Tests du prototype pur « contrat autosave/récupération crash projet ».

Simulation fichier en répertoire temporaire uniquement (TemporaryDirectory) :
aucun projet réel, aucun crash réel, aucune coupure d'alimentation —
les chiffres prouvent le contrat, pas la durabilité matérielle.
"""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.autosave_recovery_sim import (
    AutosavePolicy,
    AutosaveRecoveryError,
    AutosaveStore,
    CandidateAssessment,
    RetentionPolicy,
    SnapshotRecord,
    compute_snapshot_hash,
    plan_recovery,
    plan_retention,
    should_autosave,
)

PROJECT = "projet-test"


def record(generation, created=1000, size=10, parent=None, digest=None):
    return SnapshotRecord(
        project_id=PROJECT,
        generation=generation,
        parent_generation=(generation - 1) if parent is None else parent,
        created_at_s=created,
        reason="autosave",
        payload_sha256=digest or hashlib.sha256(f"g{generation}".encode()).hexdigest(),
        payload_size=size,
    )


class ContractTest(unittest.TestCase):
    def test_hash_lie_metadonnees_et_payload(self):
        base = compute_snapshot_hash(PROJECT, 2, 1, 1000, "autosave", b"projet-v2")
        self.assertEqual(
            base, compute_snapshot_hash(PROJECT, 2, 1, 1000, "autosave", b"projet-v2")
        )
        for variant in (
            (PROJECT, 3, 1, 1000, "autosave", b"projet-v2"),
            (PROJECT, 2, 0, 1000, "autosave", b"projet-v2"),
            (PROJECT, 2, 1, 1001, "autosave", b"projet-v2"),
            (PROJECT, 2, 1, 1000, "manuel", b"projet-v2"),
            ("autre-projet", 2, 1, 1000, "autosave", b"projet-v2"),
            (PROJECT, 2, 1, 1000, "autosave", b"projet-v3"),
        ):
            self.assertNotEqual(base, compute_snapshot_hash(*variant))

    def test_bornes_sans_clamp(self):
        for kwargs in (
            {"interval_s": 4},
            {"interval_s": 3601},
            {"interval_s": True},
            {"interval_s": 120.0},
        ):
            with self.assertRaises(AutosaveRecoveryError):
                AutosavePolicy(**kwargs)
        for kwargs in (
            {"max_snapshots": 0},
            {"max_snapshots": 101},
            {"max_total_bytes": 512},
            {"max_age_s": 59},
            {"min_keep": 0},
            {"max_snapshots": 2, "min_keep": 3},
        ):
            with self.assertRaises(AutosaveRecoveryError):
                RetentionPolicy(**kwargs)
        with self.assertRaises(AutosaveRecoveryError) as ctx:
            AutosavePolicy.from_dict({"interval_s": 60, "path": "/etc"})
        self.assertEqual(ctx.exception.code, "champ_inconnu")
        self.assertEqual(
            AutosavePolicy.from_dict({"retention": {"max_snapshots": 5}}).retention.max_snapshots,
            5,
        )

    def test_should_autosave(self):
        policy = AutosavePolicy(interval_s=120)
        self.assertFalse(should_autosave(policy, 1000, None, None).due)
        self.assertTrue(should_autosave(policy, 1000, None, 900).due)
        self.assertFalse(should_autosave(policy, 1000, 950, 960).due)
        self.assertTrue(should_autosave(policy, 1200, 1000, 1100).due)
        # Dirty déjà capturé par le dernier autosave : pas de redéclenchement
        # même intervalle largement écoulé (bug trouvé en passe critique).
        decision = should_autosave(policy, 5000, 1000, 900)
        self.assertEqual((decision.due, decision.reason), (False, "deja_capture"))
        with self.assertRaises(AutosaveRecoveryError):
            should_autosave(policy, 1000, None, 1001)

    def test_plan_recovery_statuts(self):
        cands = [CandidateAssessment(1, record=record(1)),
                 CandidateAssessment(2, record=record(2))]
        plan = plan_recovery(cands, last_saved_generation=1)
        self.assertEqual((plan.status, plan.chosen_generation), ("recuperable", 2))
        self.assertTrue(plan.requires_confirmation)
        self.assertFalse(plan.overwrite_allowed)
        # À jour : même hash que la dernière sauvegarde.
        plan = plan_recovery(cands, 2, record(2).payload_sha256)
        self.assertEqual(plan.status, "a_jour")
        # Même génération, hash différent : conflit, pas récupération.
        plan = plan_recovery(cands, 2, hashlib.sha256(b"autre").hexdigest())
        self.assertEqual(plan.status, "conflit_generation")
        self.assertIsNone(plan.chosen_generation)
        # Plus vieux que la sauvegarde : obsolète, aucun retour arrière.
        plan = plan_recovery(cands, 5)
        self.assertEqual(plan.status, "obsolete")
        # Aucun valide.
        plan = plan_recovery([CandidateAssessment(3, error_code="hash_mismatch")], 0)
        self.assertEqual(plan.status, "aucun_candidat_valide")
        self.assertEqual(plan.skipped_corrupt_generations, (3,))
        # Corrompu plus récent sauté, valide antérieur récupérable, trou rapporté.
        plan = plan_recovery(
            cands + [CandidateAssessment(4, error_code="enveloppe_illisible")], 0
        )
        self.assertEqual(plan.chosen_generation, 2)
        self.assertEqual(plan.skipped_corrupt_generations, (4,))
        self.assertEqual(plan.gap_count, 1)
        with self.assertRaises(AutosaveRecoveryError):
            plan_recovery(cands + [CandidateAssessment(2, record=record(2))], 0)

    def test_plan_retention_bornes_et_proteges(self):
        records = [record(g, created=1000 + g, size=100) for g in range(1, 7)]
        policy = RetentionPolicy(max_snapshots=3, max_total_bytes=10**6,
                                 max_age_s=None, min_keep=1)
        plan = plan_retention(records, policy, now_s=2000)
        self.assertEqual(plan.keep_generations, (6, 5, 4))
        self.assertEqual([g for g, _ in plan.delete_generations], [3, 2, 1])
        self.assertTrue(all(r == "nombre" for _, r in plan.delete_generations))
        # Octets.
        policy = RetentionPolicy(max_snapshots=100, max_total_bytes=1024,
                                 max_age_s=None, min_keep=1)
        big = [record(g, created=1000 + g, size=400) for g in range(1, 5)]
        plan = plan_retention(big, policy, now_s=2000)
        self.assertEqual(plan.keep_generations, (4, 3))
        self.assertEqual(plan.delete_generations[0][1], "octets")
        # Âge, mais le plus récent (candidat) n'est jamais élagué par l'âge.
        policy = RetentionPolicy(max_snapshots=100, max_total_bytes=10**6,
                                 max_age_s=60, min_keep=1)
        plan = plan_retention(records, policy, now_s=100000)
        self.assertEqual(plan.keep_generations, (6,))
        # Épinglé ancien protégé même hors bornes -> over_budget rapporté.
        policy = RetentionPolicy(max_snapshots=2, max_total_bytes=10**6,
                                 max_age_s=None, min_keep=2)
        plan = plan_retention(records, policy, now_s=2000, pinned_generation=1)
        self.assertIn(1, plan.keep_generations)
        self.assertTrue(plan.over_budget)
        # min_keep > budget octets : rapporté, pas détruit.
        policy = RetentionPolicy(max_snapshots=100, max_total_bytes=1024,
                                 max_age_s=None, min_keep=3)
        plan = plan_retention(big, policy, now_s=2000)
        self.assertEqual(len(plan.keep_generations), 3)
        self.assertTrue(plan.over_budget)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def open(self, policy=None):
        return AutosaveStore(self.root, PROJECT, policy)

    def test_generation_monotone_et_reouverture(self):
        with self.open() as store:
            r1 = store.snapshot(b"v1", now_s=1000)
            r2 = store.snapshot(b"v2", now_s=1100)
            self.assertEqual((r1.generation, r2.generation, r2.parent_generation), (1, 2, 1))
            self.assertEqual(store.load_payload(2), b"v2")
        with self.open() as store:
            self.assertEqual(store.next_generation, 3)
            self.assertEqual(store.snapshot(b"v3", now_s=1200).generation, 3)

    def test_crash_partiel_generation_brulee(self):
        store = self.open()
        store.snapshot(b"v1", now_s=1000)
        burned = store.simulate_partial_write(b"v2-en-cours", now_s=1100)
        self.assertEqual(burned, 2)
        scan = AutosaveStore.scan_root(self.root, PROJECT)
        self.assertEqual(scan.partial_generations, (2,))
        self.assertEqual([c.generation for c in scan.candidates], [1])
        with self.open() as reopened:
            self.assertEqual(reopened.snapshot(b"v3", now_s=1200).generation, 3)
            plan = reopened.recovery_plan(last_saved_generation=1)
            self.assertEqual(plan.chosen_generation, 3)
            self.assertEqual(plan.gap_count, 1)

    def test_corrompu_saute_et_generation_brulee(self):
        with self.open() as store:
            store.snapshot(b"v1", now_s=1000)
            store.snapshot(b"v2", now_s=1100)
        snap2 = self.root / PROJECT / "snapshots" / "snap-000000000002.json"
        data = json.loads(snap2.read_text())
        data["payload_b64"] = "dnM="  # "vs" : hash cassé
        snap2.write_text(json.dumps(data))
        scan = AutosaveStore.scan_root(self.root, PROJECT)
        self.assertEqual(scan.candidates[1].error_code, "hash_mismatch")
        with self.open() as store:
            self.assertEqual(store.next_generation, 3)  # 2 brûlée malgré corruption
            plan = store.recovery_plan(last_saved_generation=0)
            self.assertEqual(plan.chosen_generation, 1)
            self.assertEqual(plan.skipped_corrupt_generations, (2,))

    def test_recuperation_sans_ecrasement(self):
        with self.open() as store:
            store.snapshot(b"v1", now_s=1000)
            r2 = store.snapshot(b"v2-non-sauve", now_s=1100)
            before = {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (self.root / PROJECT / "snapshots").iterdir()
            }
            with self.assertRaises(AutosaveRecoveryError) as ctx:
                store.recover(1, "copie-recuperee", confirmed=False)
            self.assertEqual(ctx.exception.code, "confirmation_requise")
            copy = store.recover(1, "copie-recuperee", confirmed=True)
            self.assertEqual((copy.generation, copy.payload_sha256),
                             (2, r2.payload_sha256))
            recovered = self.root / PROJECT / "recovered" / "copie-recuperee"
            self.assertEqual(recovered.read_bytes(), b"v2-non-sauve")
            with self.assertRaises(AutosaveRecoveryError) as ctx:
                store.recover(1, "copie-recuperee", confirmed=True)
            self.assertEqual(ctx.exception.code, "ecrasement_refuse")
            self.assertEqual(recovered.read_bytes(), b"v2-non-sauve")
            after = {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (self.root / PROJECT / "snapshots").iterdir()
            }
            self.assertEqual(before, after)  # snapshots intacts
            for bad in ("../evasion", "a/b", "..", ""):
                with self.assertRaises(AutosaveRecoveryError):
                    store.recover(1, bad, confirmed=True)

    def test_recuperation_obsolete_refusee(self):
        with self.open() as store:
            store.snapshot(b"v1", now_s=1000)
            with self.assertRaises(AutosaveRecoveryError) as ctx:
                store.recover(5, "copie", confirmed=True)
            self.assertEqual(ctx.exception.code, "recuperation_obsolete")
            self.assertFalse((self.root / PROJECT / "recovered" / "copie").exists())

    def test_hors_tmp_refuse(self):
        workspace = Path.home() / "workspace" / "YourCut-ai"
        with self.assertRaises(AutosaveRecoveryError) as ctx:
            AutosaveStore(workspace, PROJECT)
        self.assertEqual(ctx.exception.code, "hors_tmp_refuse")
        with self.assertRaises(AutosaveRecoveryError):
            AutosaveStore("relatif/tmp", PROJECT)
        with self.assertRaises(AutosaveRecoveryError):
            AutosaveStore(self.root, "../evasion")

    def test_verrou_ecrivain_unique_puis_crash(self):
        store = self.open()
        store.snapshot(b"v1", now_s=1000)
        with self.assertRaises(AutosaveRecoveryError) as ctx:
            self.open()
        self.assertEqual(ctx.exception.code, "verrou_occupe")
        store.simulate_crash()
        with self.open() as reopened:  # flock libéré par le « crash »
            self.assertEqual(reopened.next_generation, 2)
        with self.assertRaises(AutosaveRecoveryError):
            store.snapshot(b"v2", now_s=1100)

    def test_horloge_et_payload_refuses(self):
        with self.open() as store:
            store.snapshot(b"v1", now_s=1000)
            with self.assertRaises(AutosaveRecoveryError) as ctx:
                store.snapshot(b"v2", now_s=999)
            self.assertEqual(ctx.exception.code, "horloge_non_monotone")
            for bad in ("texte", b"", 123, None):
                with self.assertRaises(AutosaveRecoveryError):
                    store.snapshot(bad, now_s=1100)
            # Les refus avant écriture ne brûlent pas de génération.
            self.assertEqual(store.snapshot(b"v2", now_s=1100).generation, 2)

    def test_retention_appliquee_protege_candidat_et_epingle(self):
        policy = AutosavePolicy(retention=RetentionPolicy(
            max_snapshots=2, max_total_bytes=10**6, max_age_s=None, min_keep=1))
        with self.open(policy) as store:
            for g in range(1, 6):
                store.snapshot(f"v{g}".encode(), now_s=1000 + g)
            plan = store.apply_retention(now_s=2000, pinned_generation=2)
            self.assertEqual(set(plan.keep_generations), {5, 4, 2})
            remaining = sorted(
                c.generation for c in store.scan().candidates if c.valid
            )
            self.assertEqual(remaining, [2, 4, 5])
            self.assertEqual(store.load_payload(5), b"v5")

    def test_fichier_inconnu_rapporte_ignore(self):
        with self.open() as store:
            store.snapshot(b"v1", now_s=1000)
            (self.root / PROJECT / "snapshots" / "notes.txt").write_text("x")
            scan = store.scan()
            self.assertEqual(scan.unknown_files, ("notes.txt",))
            self.assertEqual(len(scan.candidates), 1)

    def test_gros_payload_aller_retour(self):
        payload = bytes(range(256)) * 8192  # 2 Mio, écriture bouclée
        with self.open() as store:
            rec = store.snapshot(payload, now_s=1000)
            self.assertEqual(rec.payload_size, len(payload))
            self.assertEqual(store.load_payload(1), payload)
            copy = store.recover(0, "grosse-copie", confirmed=True)
            self.assertEqual(copy.payload_size, len(payload))

    def test_lien_symbolique_snapshot_corrompu(self):
        with self.open() as store:
            store.snapshot(b"v1", now_s=1000)
        target = self.root / PROJECT / "snapshots" / "snap-000000000001.json"
        link = self.root / PROJECT / "snapshots" / "snap-000000000009.json"
        os.symlink(target, link)
        scan = AutosaveStore.scan_root(self.root, PROJECT)
        by_gen = {c.generation: c for c in scan.candidates}
        self.assertEqual(by_gen[9].error_code, "lien_symbolique_refuse")
        self.assertEqual(scan.max_generation_seen, 9)


if __name__ == "__main__":
    unittest.main()
