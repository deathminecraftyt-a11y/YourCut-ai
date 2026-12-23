"""Tests chemin d'écriture MCP (vague 5) : plan réel, approbation, apply.

Couvre : plan_preview réel via core.plan + core.operations (dry-run,
diff/hash, zéro mutation), refus sans approbation du registre (plan et
clé d'idempotence intacts), apply idempotent journalisé (prepare →
lot atomique → commit, rejeu même clé, conflit, redémarrage depuis le
journal, préparée non résolue = outcome_unknown), échecs journal
fail-closed, concurrence.

Lancer : python3 -m unittest yourcut.mcp.tests.test_write_path -v
"""

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from yourcut.core.journal import Journal
from yourcut.mcp.write_path import (
    WritePath, WritePathError, mint_approval_proof)

PROJECT = "proj-1"
ACTOR = "quantum-mcp"
APPROVER = "user:nlox"
APPROVAL_KEY = b"test-approval-key-0123456789ab"
ADD_CLIP = [{
    "op": "clip.add",
    "params": {"clip_id": "c1", "track_id": "V1", "asset_id": "a1",
               "start_ms": 0, "duration_ms": 4000},
}]


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 12, 21, 1, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


def code_of(fn):
    try:
        fn()
    except WritePathError as exc:
        return exc.code
    raise AssertionError("WritePathError attendue, aucune levée")


class WritePathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.journal_path = Path(self.tmp.name) / "journal.jsonl"
        self.clock = FakeClock()
        self.wp = WritePath(self.journal_path, clock=self.clock,
                          approval_key=APPROVAL_KEY)
        self.wp.register_project(PROJECT, revision=7)

    def tearDown(self):
        self.tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def preview(self, operations=ADD_CLIP, revision=7, **kw):
        return self.wp.plan_preview(
            PROJECT, revision, operations, actor_id=ACTOR, **kw)

    def proof(self, preview, approver=APPROVER, wp=None, **kw):
        return mint_approval_proof(
            APPROVAL_KEY, plan_id=preview["plan_id"],
            plan_hash=preview["plan_hash"], project_id=PROJECT,
            approver_id=approver,
            expires_at=datetime.fromisoformat(preview["expires_at"]),
            approval_level=preview.get("approval_level", "plan"), **kw)

    def approve(self, preview, approver=APPROVER, wp=None, **kw):
        return (wp or self.wp).approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=approver,
            proof=self.proof(preview, approver, **kw), **kw)

    def apply(self, preview, operations=ADD_CLIP, revision=7,
              key="key-1", **kw):
        return self.wp.apply(
            PROJECT, preview["plan_id"], preview["plan_hash"], revision,
            operations, idempotency_key=key, actor_id=ACTOR, **kw)

    def journal_types(self):
        return [r["type"] for r in Journal(self.journal_path).records()]

    def approved_preview(self, operations=ADD_CLIP, revision=7, **kw):
        preview = self.preview(operations, revision, **kw)
        self.approve(preview)
        return preview

    # -- plan_preview réel -------------------------------------------------

    def test_preview_real_diff_hash_no_mutation(self):
        before = self.wp.project_state(PROJECT)
        preview = self.preview(summary="Ajouter le clip d'intro")
        self.assertTrue(preview["plan_hash"].startswith("sha256:"))
        self.assertEqual(preview["base_revision"], 7)
        self.assertEqual(preview["result_revision"], 8)
        self.assertFalse(preview["approved"])
        self.assertTrue(preview["approval_required"])
        # Diff réel : le clip proposé y apparaît, encodé sans flottant.
        paths = [tuple(c["path"]) for c in preview["diff"]["changes"]]
        self.assertIn(("clips", "c1"), paths)
        added = [c for c in preview["diff"]["changes"]
                 if tuple(c["path"]) == ("clips", "c1")][0]
        self.assertEqual(added["after"]["gain_db_milli"], 0)
        self.assertEqual(added["after"]["duration_ms"], 4000)
        # Zéro mutation : état, révision et journal inchangés
        # (seul l'enregistrement du projet est journalisé).
        after = self.wp.project_state(PROJECT)
        self.assertEqual(after["state"], before["state"])
        self.assertEqual(after["revision"], 7)
        self.assertEqual(self.journal_types(), ["event"])

    def test_preview_semantic_failure_no_plan(self):
        # clip.split sur clip absent : dry-run réel, refus typé.
        ops = [{"op": "clip.split", "params": {
            "clip_id": "absent", "new_clip_id": "c2", "at_ms": 100}}]
        self.assertEqual(code_of(lambda: self.preview(ops)), "batch_failed")
        # Chevauchement sur la même piste : refusé à l'aperçu.
        overlap = ADD_CLIP + [{
            "op": "clip.add", "params": {
                "clip_id": "c2", "track_id": "V1", "asset_id": "a1",
                "start_ms": 2000, "duration_ms": 4000}}]
        self.assertEqual(
            code_of(lambda: self.preview(overlap)), "batch_failed")
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 7)

    def test_preview_rejects_unknown_and_freeform_operations(self):
        for ops in (
            [{"op": "shell.run", "params": {"command": "rm -rf /"}}],
            [{"op": "clip.add", "params": {
                "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
                "start_ms": 0, "duration_ms": 10, "path": "/etc/passwd"}}],
            [{"op": "clip.add", "approved": True, "params": {}}],
            [],
            "clip.add",
        ):
            self.assertIn(
                code_of(lambda o=ops: self.preview(o)),
                ("operation_not_allowed", "operation_validation_failed",
                 "invalid_argument"))

    def test_preview_stale_revision_and_unknown_project(self):
        self.assertEqual(
            code_of(lambda: self.preview(revision=6)), "revision_conflict")
        self.assertEqual(
            code_of(lambda: self.wp.plan_preview(
                "inconnu", 0, ADD_CLIP, actor_id=ACTOR)),
            "project_not_found")

    def test_preview_no_change_refused(self):
        preview = self.approved_preview()
        self.apply(preview)
        same = [{"op": "clip.trim", "params": {
            "clip_id": "c1", "duration_ms": 4000}}]
        self.assertEqual(
            code_of(lambda: self.preview(same, revision=8)), "invalid_plan")

    def test_float_params_milli_encoded_exact_or_refused(self):
        preview = self.approved_preview()
        self.apply(preview)
        ops = [
            {"op": "audio.set_gain",
             "params": {"clip_id": "c1", "gain_db": -3.5}},
            {"op": "effect.add", "params": {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "fade_in", "intensity": 0.25}},
            {"op": "caption.set", "params": {
                "caption_id": "cap1", "start_ms": 0, "end_ms": 1500,
                "text": "Bonjour"}},
        ]
        preview2 = self.approved_preview(ops, revision=8)
        self.assertEqual(
            preview2["operations"][0]["params"]["gain_db_milli"], -3500)
        self.assertEqual(
            preview2["operations"][1]["params"]["intensity_milli"], 250)
        result = self.apply(preview2, ops, revision=8, key="key-2")
        self.assertEqual(result["result_revision"], 9)
        state = self.wp.project_state(PROJECT)["state"]
        self.assertEqual(state["clips"]["c1"]["gain_db"], -3.5)
        self.assertEqual(state["effects"]["e1"]["intensity"], 0.25)
        # Plus de 3 décimales : refusé, jamais arrondi en silence.
        too_precise = [{"op": "audio.set_gain", "params": {
            "clip_id": "c1", "gain_db": -3.3333}}]
        self.assertEqual(
            code_of(lambda: self.preview(too_precise, revision=9)),
            "invalid_argument")

    # -- refus sans approbation ---------------------------------------------

    def test_apply_without_approval_refused_nothing_burned(self):
        preview = self.preview()
        self.assertEqual(code_of(lambda: self.apply(preview)),
                         "plan_not_approved")
        # Rien modifié, rien journalisé, plan et clé intacts :
        # après approbation, le même apply (même clé) réussit.
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 7)
        self.assertEqual(self.journal_types(), ["event"])
        self.approve(preview)
        result = self.apply(preview)
        self.assertEqual(result["result_revision"], 8)
        self.assertFalse(result["replayed"])

    def test_apply_unknown_plan_and_wrong_hash_refused(self):
        preview = self.approved_preview()
        self.assertEqual(
            code_of(lambda: self.wp.apply(
                PROJECT, "plan-inconnu", preview["plan_hash"], 7, ADD_CLIP,
                idempotency_key="k", actor_id=ACTOR)),
            "plan_not_approved")
        wrong = dict(preview, plan_hash="sha256:" + "0" * 64)
        self.assertEqual(code_of(lambda: self.apply(wrong)),
                         "plan_hash_mismatch")
        # Le refus n'a pas consommé le plan approuvé.
        self.assertEqual(self.apply(preview)["result_revision"], 8)

    def test_apply_other_actor_refused(self):
        preview = self.approved_preview()
        self.assertEqual(
            code_of(lambda: self.wp.apply(
                PROJECT, preview["plan_id"], preview["plan_hash"], 7,
                ADD_CLIP, idempotency_key="k", actor_id="autre-ia")),
            "plan_not_approved")

    def test_approve_guards(self):
        preview = self.preview()
        # Auto-approbation : approbateur = acteur du plan.
        self.assertEqual(
            code_of(lambda: self.approve(preview, approver=ACTOR)),
            "approval_refused")
        # Hash différent de l'aperçu présenté.
        self.assertEqual(
            code_of(lambda: self.wp.approve(
                preview["plan_id"], "sha256:" + "0" * 64,
                approver_id=APPROVER)),
            "plan_hash_mismatch")
        # Plan inconnu.
        self.assertEqual(
            code_of(lambda: self.wp.approve(
                "inconnu", preview["plan_hash"], approver_id=APPROVER)),
            "plan_not_found")
        # Double approbation même approbateur : idempotente.
        first = self.approve(preview)
        second = self.approve(preview)
        self.assertEqual(first["approved_at"], second["approved_at"])
        # Autre approbateur ensuite : refusé.
        self.assertEqual(
            code_of(lambda: self.approve(preview, approver="user:autre")),
            "approval_exists")


    def test_approval_requires_authenticated_proof(self):
        preview = self.preview()
        # Identifiant déclaratif seul, sans preuve : refus.
        self.assertEqual(code_of(lambda: self.wp.approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=APPROVER)), "approval_unverified")
        # Preuve forgée (autre clé).
        forged = mint_approval_proof(
            b"forged-key-0123456789abcdef00",
            plan_id=preview["plan_id"], plan_hash=preview["plan_hash"],
            project_id=PROJECT, approver_id=APPROVER,
            expires_at=datetime.fromisoformat(preview["expires_at"]))
        self.assertEqual(code_of(lambda: self.wp.approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=APPROVER, proof=forged)), "approval_unverified")
        # Preuve liée à un autre approbateur.
        self.assertEqual(code_of(lambda: self.wp.approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=APPROVER,
            proof=self.proof(preview, approver="user:autre"))),
            "approval_unverified")
        # Preuve expirée.
        expired = mint_approval_proof(
            APPROVAL_KEY, plan_id=preview["plan_id"],
            plan_hash=preview["plan_hash"], project_id=PROJECT,
            approver_id=APPROVER,
            expires_at=self.clock.now - timedelta(seconds=1))
        self.assertEqual(code_of(lambda: self.wp.approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=APPROVER, proof=expired)), "approval_unverified")
        # Rien n'a été approuvé ni appliqué.
        self.assertEqual(code_of(lambda: self.apply(preview)),
                         "plan_not_approved")
        # Preuve valide puis rejeu du même jeton : refus anti-rejeu.
        proof = self.proof(preview)
        self.wp.approve(preview["plan_id"], preview["plan_hash"],
                        approver_id=APPROVER, proof=proof)
        self.assertEqual(code_of(lambda: self.wp.approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=APPROVER, proof=proof)), "approval_replay")

    def test_approval_fail_closed_without_verifier(self):
        bare = WritePath(Path(self.tmp.name) / "bare.jsonl",
                         clock=self.clock)
        bare.register_project(PROJECT, revision=7)
        preview = bare.plan_preview(PROJECT, 7, ADD_CLIP, actor_id=ACTOR)
        proof = mint_approval_proof(
            APPROVAL_KEY, plan_id=preview["plan_id"],
            plan_hash=preview["plan_hash"], project_id=PROJECT,
            approver_id=APPROVER,
            expires_at=datetime.fromisoformat(preview["expires_at"]))
        self.assertEqual(code_of(lambda: bare.approve(
            preview["plan_id"], preview["plan_hash"],
            approver_id=APPROVER, proof=proof)), "approval_unverified")

    def test_approval_verifier_callback(self):
        seen = []
        def verifier(claims, proof):
            seen.append(claims)
            return claims.get("approver_id") == APPROVER
        wp = WritePath(Path(self.tmp.name) / "cb.jsonl", clock=self.clock,
                       approval_verifier=verifier)
        wp.register_project(PROJECT, revision=7)
        preview = wp.plan_preview(PROJECT, 7, ADD_CLIP, actor_id=ACTOR)
        # Jeton quelconque mais claims liés : le callback décide.
        import base64 as _b64, json as _json
        claims = {"v": 1, "scope": "yourcut.mcp.write_path.approve",
                  "plan_id": preview["plan_id"],
                  "plan_hash": preview["plan_hash"],
                  "project_id": PROJECT, "approver_id": APPROVER,
                  "approval_level": "plan", "tool": None,
                  "expires_at": int(datetime.fromisoformat(
                      preview["expires_at"]).timestamp()),
                  "nonce": "nonce-callback-123"}
        body = _b64.urlsafe_b64encode(
            _json.dumps(claims).encode()).rstrip(b"=").decode()
        wp.approve(preview["plan_id"], preview["plan_hash"],
                   approver_id=APPROVER, proof=body + ".sig")
        self.assertEqual(seen[0]["plan_hash"], preview["plan_hash"])

    def test_revoked_approval_refused(self):
        preview = self.approved_preview()
        self.wp.revoke_approval(preview["plan_id"], approver_id=APPROVER)
        self.assertEqual(code_of(lambda: self.apply(preview)),
                         "plan_not_approved")
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 7)

    def test_expired_plan_refused(self):
        preview = self.approved_preview()
        self.clock.advance(601)
        self.assertEqual(code_of(lambda: self.apply(preview)), "plan_expired")
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 7)

    # -- apply idempotent journalisé -----------------------------------------

    def test_apply_journalised_and_consumed(self):
        preview = self.approved_preview(summary="Ajouter le clip")
        result = self.apply(preview)
        self.assertEqual(result["base_revision"], 7)
        self.assertEqual(result["result_revision"], 8)
        self.assertEqual(result["operation_count"], 1)
        self.assertTrue(result["journal_tx"])
        state = self.wp.project_state(PROJECT)
        self.assertEqual(state["revision"], 8)
        self.assertIn("c1", state["state"]["clips"])
        # Journal : enregistrement, approbation (audit), prepared, committed.
        records = Journal(self.journal_path).records()
        self.assertEqual(
            [r["type"] for r in records],
            ["event", "event", "tx.prepared", "tx.committed"])
        self.assertEqual(records[1]["payload"]["kind"], "plan_approved")
        self.assertEqual(records[1]["payload"]["approver_id"], APPROVER)
        prepared = records[2]["payload"]
        self.assertEqual(prepared["plan_hash"], preview["plan_hash"])
        self.assertEqual(
            prepared["operations"][0]["params"]["duration_ms"], 4000)
        # La clé brute d'idempotence n'est jamais journalisée.
        self.assertNotIn("key-1", self.journal_path.read_text())
        replay = Journal(self.journal_path).replay()
        self.assertIn(result["journal_tx"], replay["committed"])
        self.assertEqual(replay["unknown"], {})
        # Plan + approbation consommés : autre clé = plan_consumed.
        self.assertIsNone(self.wp.approval_status(preview["plan_id"]))
        self.assertEqual(
            code_of(lambda: self.apply(preview, key="key-2")),
            "plan_consumed")

    def test_idempotent_replay_same_key(self):
        preview = self.approved_preview()
        first = self.apply(preview)
        second = self.apply(preview)  # même clé, même requête
        self.assertTrue(second["replayed"])
        self.assertEqual(second["journal_tx"], first["journal_tx"])
        self.assertEqual(second["state_id"], first["state_id"])
        # Une seule application, une seule transaction.
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 8)
        self.assertEqual(self.journal_types().count("tx.prepared"), 1)
        # Rejeu même après avancée du projet (révision non re-contrôlée).
        ops = [{"op": "caption.set", "params": {
            "caption_id": "cap1", "start_ms": 0, "end_ms": 900,
            "text": "Suite"}}]
        preview2 = self.approved_preview(ops, revision=8)
        self.apply(preview2, ops, revision=8, key="key-2")
        third = self.apply(preview)
        self.assertTrue(third["replayed"])
        self.assertEqual(third["result_revision"], 8)

    def test_idempotency_conflict_and_missing_key(self):
        preview = self.approved_preview()
        self.apply(preview)
        other_ops = [{"op": "caption.set", "params": {
            "caption_id": "cap1", "start_ms": 0, "end_ms": 900,
            "text": "Autre"}}]
        preview2 = self.approved_preview(other_ops, revision=8)
        # Même clé, requête différente : conflit, zéro écriture.
        self.assertEqual(
            code_of(lambda: self.apply(
                preview2, other_ops, revision=8, key="key-1")),
            "idempotency_conflict")
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 8)
        self.assertEqual(
            code_of(lambda: self.apply(preview2, other_ops, revision=8,
                                       key="")),
            "idempotency_key_required")

    def test_apply_swapped_operations_mismatch(self):
        preview = self.approved_preview()
        swapped = [{
            "op": "clip.add", "params": {
                "clip_id": "c1", "track_id": "V1", "asset_id": "a1",
                "start_ms": 0, "duration_ms": 9999}}]
        self.assertEqual(
            code_of(lambda: self.apply(preview, swapped)),
            "plan_hash_mismatch")
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 7)
        # Plan toujours applicable avec les opérations approuvées.
        self.assertEqual(self.apply(preview)["result_revision"], 8)

    def test_revision_conflict_between_preview_and_apply(self):
        preview_a = self.approved_preview()
        ops_b = [{"op": "caption.set", "params": {
            "caption_id": "cap1", "start_ms": 0, "end_ms": 900,
            "text": "Concurrent"}}]
        preview_b = self.approved_preview(ops_b)
        self.apply(preview_b, ops_b, key="key-b")
        # La base du plan A a bougé : conflit, seul B est appliqué.
        self.assertEqual(
            code_of(lambda: self.apply(preview_a, key="key-a")),
            "revision_conflict")
        state = self.wp.project_state(PROJECT)
        self.assertEqual(state["revision"], 8)
        self.assertNotIn("c1", state["state"]["clips"])
        self.assertIn("cap1", state["state"]["captions"])

    def test_restart_rebuilds_state_and_idempotence(self):
        preview = self.approved_preview()
        first = self.apply(preview)
        restarted = WritePath(self.journal_path, clock=self.clock,
                          approval_key=APPROVAL_KEY)
        state = restarted.project_state(PROJECT)
        self.assertEqual(state["revision"], 8)
        self.assertIn("c1", state["state"]["clips"])
        # Rejeu après redémarrage : résultat stocké, rien réexécuté,
        # bien que plan et approbation aient disparu avec le processus.
        replay = restarted.apply(
            PROJECT, preview["plan_id"], preview["plan_hash"], 7, ADD_CLIP,
            idempotency_key="key-1", actor_id=ACTOR)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["journal_tx"], first["journal_tx"])
        self.assertEqual(restarted.project_state(PROJECT)["revision"], 8)
        # Projet restauré : pas de ré-enregistrement.
        self.assertEqual(
            code_of(lambda: restarted.register_project(PROJECT)),
            "project_exists")
        # Et l'écriture continue sur la révision reconstruite.
        ops = [{"op": "clip.trim", "params": {
            "clip_id": "c1", "duration_ms": 3000}}]
        preview2 = restarted.plan_preview(
            PROJECT, 8, ops, actor_id=ACTOR)
        self.approve(preview2, wp=restarted)
        result = restarted.apply(
            PROJECT, preview2["plan_id"], preview2["plan_hash"], 8, ops,
            idempotency_key="key-2", actor_id=ACTOR)
        self.assertEqual(result["result_revision"], 9)

    # -- échecs journal fail-closed ------------------------------------------

    def test_journal_prepare_failure_nothing_written_key_reusable(self):
        preview = self.approved_preview()
        journal = self.wp._journal
        original = journal.prepare
        journal.prepare = lambda payload: (_ for _ in ()).throw(
            OSError("disque plein"))
        try:
            self.assertEqual(code_of(lambda: self.apply(preview)),
                             "journal_error")
        finally:
            journal.prepare = original
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 7)
        # Plan consommé (fail-closed) mais clé réutilisable sur un
        # nouveau plan approuvé, puisqu'aucun commit n'a eu lieu.
        preview2 = self.approved_preview()
        self.assertEqual(self.apply(preview2)["result_revision"], 8)

    def test_journal_commit_failure_outcome_unknown_then_restart(self):
        preview = self.approved_preview()
        journal = self.wp._journal
        original = journal.commit
        journal.commit = lambda tx, payload=None: (_ for _ in ()).throw(
            OSError("disque plein"))
        try:
            self.assertEqual(code_of(lambda: self.apply(preview)),
                             "outcome_unknown")
        finally:
            journal.commit = original
        # Processus empoisonné : plus d'écriture sur ce projet ici.
        self.assertTrue(self.wp.project_state(PROJECT)["poisoned"])
        self.assertEqual(code_of(lambda: self.preview(revision=8)),
                         "outcome_unknown")
        # Redémarrage : état reconstruit sans la transaction non
        # commitée ; même clé = outcome_unknown, jamais deviné.
        restarted = WritePath(self.journal_path, clock=self.clock,
                          approval_key=APPROVAL_KEY)
        self.assertEqual(restarted.project_state(PROJECT)["revision"], 7)
        self.assertEqual(
            code_of(lambda: restarted.apply(
                PROJECT, preview["plan_id"], preview["plan_hash"], 7,
                ADD_CLIP, idempotency_key="key-1", actor_id=ACTOR)),
            "outcome_unknown")
        # Nouveau plan + nouvelle clé : le projet repart proprement.
        preview2 = restarted.plan_preview(
            PROJECT, 7, ADD_CLIP, actor_id=ACTOR)
        self.approve(preview2, wp=restarted)
        result = restarted.apply(
            PROJECT, preview2["plan_id"], preview2["plan_hash"], 7, ADD_CLIP,
            idempotency_key="key-2", actor_id=ACTOR)
        self.assertEqual(result["result_revision"], 8)

    # -- concurrence -----------------------------------------------------------

    def test_concurrent_apply_same_key_one_execution(self):
        preview = self.approved_preview()
        outcomes = []

        def attempt():
            try:
                outcomes.append(self.apply(preview))
            except WritePathError as exc:
                outcomes.append(exc.code)

        threads = [threading.Thread(target=attempt) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        results = [o for o in outcomes if isinstance(o, dict)]
        self.assertEqual(len(results), 6)
        self.assertEqual(
            sum(1 for r in results if not r["replayed"]), 1)
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 8)
        self.assertEqual(self.journal_types().count("tx.committed"), 1)

    def test_concurrent_apply_different_keys_one_wins(self):
        preview = self.approved_preview()
        outcomes = []

        def attempt(index):
            try:
                outcomes.append(
                    self.apply(preview, key=f"key-{index}")["replayed"])
            except WritePathError as exc:
                outcomes.append(exc.code)

        threads = [threading.Thread(target=attempt, args=(i,))
                   for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count(False), 1)
        self.assertEqual(outcomes.count("plan_consumed"), 5)
        self.assertEqual(self.wp.project_state(PROJECT)["revision"], 8)

    # -- enregistrement --------------------------------------------------------

    def test_register_duplicate_and_invalid_state(self):
        self.assertEqual(
            code_of(lambda: self.wp.register_project(PROJECT)),
            "project_exists")
        # Flottant non canonique dans l'état initial : refusé.
        bad = {"clips": {}, "captions": {}, "effects": {}, "zoom": 1.5}
        self.assertEqual(
            code_of(lambda: self.wp.register_project("p2", bad)),
            "invalid_state")
        # État initial réel avec clip : révision de départ respectée.
        initial = {"clips": {"c0": {
            "track_id": "V1", "asset_id": "a0", "start_ms": 0,
            "duration_ms": 1000, "gain_db": -1.25}},
            "captions": {}, "effects": {}}
        info = self.wp.register_project("p3", initial, revision=3)
        self.assertEqual(info["revision"], 3)
        preview = self.wp.plan_preview(
            "p3", 3,
            [{"op": "clip.trim",
              "params": {"clip_id": "c0", "duration_ms": 500}}],
            actor_id=ACTOR)
        self.assertEqual(preview["result_revision"], 4)
        # Le journal reste du JSON valide ligne par ligne.
        for line in self.journal_path.read_text().splitlines():
            json.loads(line)



class SummaryTerminalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wp = WritePath(Path(self.tmp.name) / "journal.jsonl",
                            clock=FakeClock(), approval_key=APPROVAL_KEY)
        self.wp.register_project(PROJECT, revision=7)

    def preview(self, summary):
        return self.wp.plan_preview(PROJECT, 7, ADD_CLIP,
                                    actor_id=ACTOR, summary=summary)

    def test_summary_ansi_refuse_rien_depose(self):
        for payload in ("x\x1b[2J", "x\u202ey", "x\u009b31m",
                        "ligne1\nligne2"):
            self.assertEqual(
                code_of(lambda p=payload: self.preview(summary=p)),
                "invalid_argument", repr(payload))
        # Résumé sain toujours accepté.
        preview = self.preview(summary="Résumé sain é")
        self.assertTrue(preview["plan_hash"].startswith("sha256:"))

if __name__ == "__main__":
    unittest.main()
