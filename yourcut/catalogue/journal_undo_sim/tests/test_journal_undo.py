"""Tests du prototype contrat journal undo rejouable (logique pure)."""
import copy
import inspect
import json
import threading
import unittest

from yourcut.catalogue.journal_undo_sim import (
    GENESIS_HASH, Journal, JournalRefusal, compact, compute_entry_hash,
    empty_state, hash_obj, replay, replay_compacted, state_hash,
    verify_chain,
)
from yourcut.catalogue.journal_undo_sim import journal as journal_mod

PLAN_HASH = "sha256:" + "a" * 64
PLAN_HASH_2 = "sha256:" + "b" * 64


def add(clip_id, start=0, duration=1000, track=0, label=""):
    return {"op": "clip.add", "params": {
        "clip_id": clip_id, "start_ms": start, "duration_ms": duration,
        "track": track, "label": label}}


def apply(journal, operations, plan_id="plan-1", plan_hash=PLAN_HASH, **kw):
    return journal.append_apply(actor_id="actor-1", plan_id=plan_id,
                                plan_hash=plan_hash,
                                operations=operations, **kw)


def seeded():
    """Journal : add c1, add c2, trim c1 (3 apply)."""
    journal = Journal()
    apply(journal, [add("c1", 0, 1000, label="intro")])
    apply(journal, [add("c2", 1000, 2000)], plan_id="plan-2",
          plan_hash=PLAN_HASH_2)
    apply(journal, [{"op": "clip.trim", "params": {
        "clip_id": "c1", "start_ms": 100, "duration_ms": 800}}],
        plan_id="plan-3")
    return journal


def rehash(entry):
    """Simule un attaquant qui recalcule le hash après altération."""
    entry = copy.deepcopy(entry)
    entry.pop("entry_hash")
    entry["entry_hash"] = compute_entry_hash(entry)
    return entry


class JournalUndoTest(unittest.TestCase):
    def assertRefusal(self, code, fn, *args, **kwargs):
        with self.assertRaises(JournalRefusal) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    # ------------------------------------------------ chaîne / déterminisme
    def test_chain_linked_from_genesis(self):
        journal = seeded()
        entries = journal.export_entries()
        self.assertEqual([e["seq"] for e in entries], [1, 2, 3])
        self.assertEqual(entries[0]["prev_entry_hash"], GENESIS_HASH)
        for prev, cur in zip(entries, entries[1:]):
            self.assertEqual(cur["prev_entry_hash"], prev["entry_hash"])
            self.assertEqual(cur["pre_state_hash"], prev["post_state_hash"])
        self.assertEqual(verify_chain(entries), journal.head_hash)
        self.assertEqual(entries[0]["pre_state_hash"],
                         state_hash(empty_state()))

    def test_deterministic_same_sequence_same_hashes(self):
        self.assertEqual(seeded().export_entries(),
                         seeded().export_entries())

    def test_json_round_trip_replay_same_hash(self):
        journal = seeded()
        journal.undo(actor_id="actor-1")
        entries = json.loads(json.dumps(journal.export_entries()))
        result = replay(entries)
        self.assertEqual(result.state_hash, journal.state_hash)
        self.assertEqual(result.head_hash, journal.head_hash)
        restored = Journal.from_entries(entries)
        self.assertEqual(restored.state, journal.state)
        self.assertEqual(restored.undo_stack, journal.undo_stack)

    # ------------------------------------------------ undo / redo
    def test_undo_redo_round_trip_state_hashes(self):
        journal = seeded()
        full = journal.state_hash
        journal.undo(actor_id="actor-1")
        journal.undo(actor_id="actor-1")
        self.assertEqual(set(journal.state["clips"]), {"c1"})
        self.assertEqual(journal.state["clips"]["c1"]["duration_ms"], 1000)
        journal.redo(actor_id="actor-1")
        journal.redo(actor_id="actor-1")
        self.assertEqual(journal.state_hash, full)
        kinds = [e["kind"] for e in journal.export_entries()]
        self.assertEqual(kinds,
                         ["apply", "apply", "apply",
                          "undo", "undo", "redo", "redo"])
        # undo/redo recopient le plan de leur cible (audit).
        entries = journal.export_entries()
        self.assertEqual(entries[3]["target_seq"], 3)
        self.assertEqual(entries[3]["plan_id"], "plan-3")
        self.assertEqual(entries[4]["plan_hash"], PLAN_HASH_2)
        replay(journal.export_entries())  # rejeu complet sans refus

    def test_multi_op_entry_undo_restores_exact_pre_state(self):
        journal = Journal()
        apply(journal, [add("c1", 0, 1000, label="a"), add("c2", 1000, 500)])
        before = journal.state_hash
        apply(journal, [
            {"op": "clip.trim", "params": {
                "clip_id": "c1", "start_ms": 50, "duration_ms": 900}},
            {"op": "clip.remove", "params": {"clip_id": "c2"}},
            add("c3", 2000, 300, track=1),
            {"op": "clip.move", "params": {
                "clip_id": "c1", "start_ms": 0, "track": 2}},
        ])
        journal.undo(actor_id="actor-1")
        self.assertEqual(journal.state_hash, before)
        journal.redo(actor_id="actor-1")
        self.assertEqual(set(journal.state["clips"]), {"c1", "c3"})
        self.assertEqual(journal.state["clips"]["c1"]["track"], 2)

    def test_undo_redo_empty_refused(self):
        journal = Journal()
        self.assertRefusal("nothing_to_undo", journal.undo,
                           actor_id="actor-1")
        self.assertRefusal("nothing_to_redo", journal.redo,
                           actor_id="actor-1")
        apply(journal, [add("c1")])
        self.assertRefusal("nothing_to_redo", journal.redo,
                           actor_id="actor-1")

    def test_new_apply_after_undo_clears_redo_but_keeps_audit(self):
        journal = seeded()
        journal.undo(actor_id="actor-1")
        apply(journal, [add("c9", 5000, 100)], plan_id="plan-9")
        self.assertRefusal("nothing_to_redo", journal.redo,
                           actor_id="actor-1")
        entries = journal.export_entries()
        self.assertEqual(len(entries), 5)  # rien n'est tronqué
        self.assertEqual([e["kind"] for e in entries],
                         ["apply", "apply", "apply", "undo", "apply"])
        replay(entries)

    # ------------------------------------------------ altération / ordre
    def test_tampered_entry_refused(self):
        entries = seeded().export_entries()
        entries[1]["operations"][0]["params"]["start_ms"] = 42
        self.assertRefusal("entry_hash_mismatch", replay, entries)

    def test_tampered_entry_with_recomputed_hash_breaks_chain(self):
        entries = seeded().export_entries()
        entries[1]["actor_id"] = "actor-2"
        entries[1] = rehash(entries[1])
        self.assertRefusal("chain_broken", replay, entries)

    def test_tampered_last_entry_with_recomputed_hash_refused(self):
        entries = seeded().export_entries()
        entries[2]["operations"][0]["params"]["duration_ms"] = 1
        entries[2] = rehash(entries[2])
        # L'inverse d'un trim ne dépend que des anciennes valeurs :
        # c'est post_state_hash qui attrape l'altération.
        self.assertRefusal("state_hash_mismatch", replay, entries)
        entries = seeded().export_entries()
        entries[2]["inverse_operations"][0]["params"]["duration_ms"] = 1
        entries[2] = rehash(entries[2])
        self.assertRefusal("inverse_mismatch", replay, entries)

    def test_known_limitation_tail_tamper_needs_external_anchor(self):
        # Limite assumée et prouvée : une chaîne de hash seule ne
        # protège pas la queue — altérer actor_id de la dernière
        # entrée et recalculer son hash passe le rejeu. Le produit
        # devra ancrer/signer head_hash à l'extérieur du journal
        # (hors périmètre prototype, voir doc).
        entries = seeded().export_entries()
        entries[2]["actor_id"] = "actor-2"
        entries[2] = rehash(entries[2])
        result = replay(entries)
        self.assertNotEqual(result.head_hash, seeded().head_hash)

    def test_forged_undo_out_of_order_refused_even_rehashed(self):
        journal = seeded()
        entries = journal.export_entries()
        forged = {
            "journal_v": 1, "seq": 4, "kind": "undo",
            "actor_id": "actor-1", "plan_id": "plan-1",
            "plan_hash": PLAN_HASH,
            "operations": entries[0]["inverse_operations"],
            "inverse_operations": entries[0]["operations"],
            "target_seq": 1,  # sommet undo = 3, pas 1
            "pre_state_hash": journal.state_hash,
            "post_state_hash": journal.state_hash,
            "prev_entry_hash": journal.head_hash,
        }
        forged["entry_hash"] = compute_entry_hash(forged)
        self.assertRefusal("undo_out_of_order", replay, entries + [forged])

    def test_forged_undo_ops_refused_even_rehashed(self):
        journal = seeded()
        entries = journal.export_entries()
        journal.undo(actor_id="actor-1")
        undo_entry = journal.export_entries()[-1]
        undo_entry["operations"] = [add("evil", 0, 10)]
        undo_entry = rehash(undo_entry)
        self.assertRefusal("undo_ops_mismatch", replay,
                           entries + [undo_entry])

    def test_swapped_missing_duplicate_entries_refused(self):
        entries = seeded().export_entries()
        swapped = [entries[1], entries[0], entries[2]]
        self.assertRefusal("seq_gap", replay, swapped)
        self.assertRefusal("seq_gap", replay, entries[:1] + entries[2:])
        duplicated = entries[:2] + [entries[1]]
        self.assertRefusal("seq_out_of_order", replay, duplicated)
        self.assertRefusal("malformed_entry", replay, [{"seq": 1}])
        extra = copy.deepcopy(entries)
        extra[0]["comment"] = "libre"
        self.assertRefusal("malformed_entry", replay, extra)

    def test_float_in_entry_refused(self):
        entries = seeded().export_entries()
        entries[0]["operations"][0]["params"]["start_ms"] = 0.5
        with self.assertRaises(JournalRefusal) as ctx:
            replay(entries)
        self.assertIn(ctx.exception.code,
                      ("non_canonical_value", "entry_hash_mismatch",
                       "invalid_operation"))

    # ------------------------------------------------ secrets
    def test_secret_key_in_operations_refused_not_echoed(self):
        journal = Journal()
        op = add("c1")
        op["params"]["api_token"] = "valeur-tres-secrete-123"
        exc = self.assertRefusal("secret_in_journal", apply, journal, [op])
        self.assertNotIn("valeur-tres-secrete-123", str(exc))
        self.assertEqual(journal.seq, 0)

    def test_secret_value_in_label_refused_not_echoed(self):
        journal = Journal()
        secret = "sk-" + "x" * 24
        exc = self.assertRefusal(
            "secret_in_journal", apply, journal, [add("c1", label=secret)])
        self.assertNotIn(secret, str(exc))
        self.assertRefusal(
            "secret_in_journal", apply, journal,
            [add("c1", label="Bearer abcdefghij")])

    def test_secret_in_crafted_entry_refused_at_replay(self):
        entries = seeded().export_entries()
        entries[0]["operations"][0]["params"]["label"] = "ghp_" + "y" * 20
        entries[0] = rehash(entries[0])
        self.assertRefusal("secret_in_journal", replay, entries)

    def test_hash_fields_admitted(self):
        journal = seeded()  # plan_hash / *_state_hash partout
        self.assertEqual(journal.seq, 3)

    # ------------------------------------------------ snapshot
    def test_snapshot_replay_equals_full_replay(self):
        journal = seeded()
        snap = journal.snapshot()
        journal.undo(actor_id="actor-1")
        apply(journal, [add("c7", 9000, 100)], plan_id="plan-7")
        entries = journal.export_entries()
        full = replay(entries)
        from_snap = replay(entries[3:], snapshot=snap)
        self.assertEqual(from_snap.state_hash, full.state_hash)
        self.assertEqual(from_snap.head_hash, full.head_hash)
        self.assertEqual(from_snap.state, full.state)
        self.assertEqual(from_snap.undo_stack, full.undo_stack)
        # Snapshot JSON round-trip.
        snap_rt = json.loads(json.dumps(snap))
        self.assertEqual(replay(entries[3:], snapshot=snap_rt).state_hash,
                         full.state_hash)

    def test_undo_across_snapshot_boundary(self):
        journal = seeded()
        snap = journal.snapshot()
        journal.undo(actor_id="actor-1")  # défait un apply pré-snapshot
        journal.undo(actor_id="actor-1")
        entries = journal.export_entries()
        from_snap = replay(entries[3:], snapshot=snap)
        self.assertEqual(from_snap.state_hash, replay(entries).state_hash)
        self.assertEqual(from_snap.redo_stack, (3, 2))

    def test_tampered_snapshot_refused(self):
        journal = seeded()
        snap = journal.snapshot()
        tampered = copy.deepcopy(snap)
        tampered["state"]["clips"]["c1"]["duration_ms"] = 1
        self.assertRefusal("malformed_snapshot", replay, [],
                           snapshot=tampered)
        tampered = copy.deepcopy(snap)
        tampered["undo_stack"] = [1]
        self.assertRefusal("malformed_snapshot", replay, [],
                           snapshot=tampered)
        # Même avec snapshot_hash recalculé, state_hash recroise l'état.
        tampered = copy.deepcopy(snap)
        tampered["state"]["clips"]["c1"]["duration_ms"] = 1
        body = {k: v for k, v in tampered.items() if k != "snapshot_hash"}
        tampered["snapshot_hash"] = hash_obj(body)
        self.assertRefusal("malformed_snapshot", replay, [],
                           snapshot=tampered)
        self.assertRefusal("malformed_snapshot", replay, [],
                           snapshot={"snapshot_v": 1})

    def test_snapshot_wrong_suffix_refused(self):
        journal = seeded()
        snap = journal.snapshot()
        journal.undo(actor_id="actor-1")
        entries = journal.export_entries()
        # Suffixe qui repart de seq 1 sur un snapshot à seq 3.
        self.assertRefusal("seq_out_of_order", replay, entries,
                           snapshot=snap)

    # ------------------------------------------------ compaction
    def test_compaction_replay_equals_full_and_audit_kept(self):
        journal = seeded()
        journal.undo(actor_id="actor-1")
        apply(journal, [add("c7", 9000, 100)], plan_id="plan-7")
        entries = journal.export_entries()
        anchor, suffix = compact(entries, 4)
        self.assertEqual(len(suffix), 1)
        self.assertEqual(len(anchor["audit_stubs"]), 4)
        self.assertEqual([s["kind"] for s in anchor["audit_stubs"]],
                         ["apply", "apply", "apply", "undo"])
        self.assertEqual(anchor["audit_stubs"][1]["plan_hash"],
                         PLAN_HASH_2)
        self.assertEqual(anchor["audit_stubs"][3]["target_seq"], 3)
        self.assertNotIn("operations", anchor["audit_stubs"][0])
        result = replay_compacted(anchor, suffix)
        full = replay(entries)
        self.assertEqual(result.state_hash, full.state_hash)
        self.assertEqual(result.head_hash, full.head_hash)
        # Ancre JSON round-trip.
        anchor_rt = json.loads(json.dumps(anchor))
        self.assertEqual(
            replay_compacted(anchor_rt, suffix).state_hash,
            full.state_hash)

    def test_undo_across_compaction_cut(self):
        journal = seeded()
        entries_before = journal.export_entries()
        anchor, suffix = compact(entries_before, 3)
        self.assertEqual(suffix, [])
        journal.undo(actor_id="actor-1")  # cible compactée (seq 3)
        journal.undo(actor_id="actor-1")
        entries = journal.export_entries()
        result = replay_compacted(anchor, entries[3:])
        self.assertEqual(result.state_hash, replay(entries).state_hash)
        self.assertEqual(result.redo_stack, (3, 2))

    def test_tampered_anchor_refused(self):
        entries = seeded().export_entries()
        anchor, suffix = compact(entries, 2)

        def rehash_anchor(a):
            body = {k: v for k, v in a.items() if k != "anchor_hash"}
            a["anchor_hash"] = hash_obj(body)
            return a

        tampered = copy.deepcopy(anchor)
        tampered["audit_stubs"][0]["actor_id"] = "actor-2"
        self.assertRefusal("malformed_anchor", replay_compacted,
                           tampered, suffix)
        # Stub altéré + anchor_hash recalculé : la racine Merkle lie le
        # contenu complet du stub, donc l'acteur forgé est refusé.
        tampered = rehash_anchor(tampered)
        self.assertRefusal("merkle_mismatch", replay_compacted,
                           tampered, suffix)
        tampered = copy.deepcopy(anchor)
        tampered["audit_stubs"][0]["entry_hash"] = "sha256:" + "c" * 64
        tampered = rehash_anchor(tampered)
        with self.assertRaises(JournalRefusal) as ctx:
            replay_compacted(tampered, suffix)
        self.assertIn(ctx.exception.code,
                      ("anchor_chain_broken", "merkle_mismatch",
                       "malformed_anchor"))
        tampered = copy.deepcopy(anchor)
        tampered["state"]["clips"]["c1"]["duration_ms"] = 1
        tampered = rehash_anchor(tampered)
        self.assertRefusal("malformed_anchor", replay_compacted,
                           tampered, suffix)

    def test_compaction_invalid_cut_and_invalid_journal_refused(self):
        entries = seeded().export_entries()
        self.assertRefusal("invalid_compaction_cut", compact, entries, 0)
        self.assertRefusal("invalid_compaction_cut", compact, entries, 4)
        bad = copy.deepcopy(entries)
        bad[0]["actor_id"] = "actor-2"
        self.assertRefusal("entry_hash_mismatch", compact, bad, 2)

    # ------------------------------------------------ concurrence simulée
    def test_cas_stale_head_refused(self):
        journal = seeded()
        stale = journal.head_hash
        apply(journal, [add("c7", 9000, 100)], expected_head=stale)
        # Deuxième écrivain parti du même head : refusé, doit relire.
        self.assertRefusal("head_conflict", apply, journal,
                           [add("c8", 9500, 100)], expected_head=stale)
        self.assertRefusal("head_conflict", journal.undo,
                           actor_id="actor-1", expected_head=stale)
        apply(journal, [add("c8", 9500, 100)],
              expected_head=journal.head_hash)
        replay(journal.export_entries())

    def test_fork_suffix_on_foreign_snapshot_refused(self):
        base = seeded()
        snap = base.snapshot()
        fork_a = Journal.from_entries(base.export_entries())
        fork_b = Journal.from_entries(base.export_entries())
        apply(fork_a, [add("ca", 9000, 100)], plan_id="plan-a")
        apply(fork_b, [add("cb", 9000, 100)], plan_id="plan-b")
        suffix_b = fork_b.export_entries()[3:]
        # Le suffixe de B sur le snapshot commun passe (même head)…
        replay(suffix_b, snapshot=snap)
        # …mais pas après l'append divergent de A.
        snap_a = fork_a.snapshot()
        self.assertRefusal("seq_out_of_order", replay, suffix_b,
                           snapshot=snap_a)
        merged = fork_a.export_entries() + suffix_b
        self.assertRefusal("seq_out_of_order", replay, merged)

    def test_threads_cas_retry_no_lost_entries(self):
        journal = Journal()
        errors = []

        def worker(worker_id):
            try:
                for i in range(25):
                    while True:
                        head = journal.head_hash
                        try:
                            journal.append_apply(
                                actor_id=f"actor-{worker_id}",
                                plan_id=f"plan-{worker_id}-{i}",
                                plan_hash=PLAN_HASH,
                                operations=[add(f"c{worker_id}-{i}",
                                                i * 10, 5)],
                                expected_head=head)
                            break
                        except JournalRefusal as exc:
                            if exc.code != "head_conflict":
                                raise
            except Exception as exc:  # noqa: BLE001 - remonté en assert
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(w,))
                   for w in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        entries = journal.export_entries()
        self.assertEqual(len(entries), 200)
        self.assertEqual([e["seq"] for e in entries],
                         list(range(1, 201)))
        self.assertEqual(len(journal.state["clips"]), 200)
        self.assertEqual(verify_chain(entries), journal.head_hash)

    # ------------------------------------------------ entrées invalides
    def test_invalid_operations_refused(self):
        journal = Journal()
        cases = [
            [],  # vide
            [{"op": "clip.explode", "params": {"clip_id": "c1"}}],
            [{"op": "clip.remove", "params": {"clip_id": "ghost"}}],
            [add("c1", start=-1)],
            [add("c1", duration=0)],
            [add("c1", track=64)],
            [add("c1", start=True)],          # bool n'est pas un int
            [add("c1", start=1.5)],           # float refusé
            [dict(add("c1"), extra=1)],
            [{"op": "clip.add", "params": {"clip_id": "c1"}}],
            [add("bad id!")],
            [add("c1", label="x" * 201)],
        ]
        for operations in cases:
            with self.assertRaises(JournalRefusal, msg=str(operations)):
                apply(journal, operations)
        self.assertEqual(journal.seq, 0)
        apply(journal, [add("c1")])
        self.assertRefusal("invalid_operation", apply, journal, [add("c1")])
        too_many = [add(f"c{i}") for i in range(1001)]
        self.assertRefusal("invalid_operation", apply, Journal(), too_many)

    def test_invalid_plan_and_actor_refused(self):
        journal = Journal()
        self.assertRefusal("malformed_entry", apply, journal, [add("c1")],
                           plan_hash="pas-un-hash")
        self.assertRefusal("malformed_entry", apply, journal, [add("c1")],
                           plan_hash="sha256:" + "A" * 64)
        self.assertRefusal("invalid_id", journal.append_apply,
                           actor_id="", plan_id="plan-1",
                           plan_hash=PLAN_HASH, operations=[add("c1")])
        self.assertRefusal("invalid_id", apply, journal, [add("c1")],
                           plan_id="plan avec espaces")

    def test_isolation_no_product_imports(self):
        source = inspect.getsource(journal_mod)
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith(("import ", "from ")):
                self.assertNotIn("yourcut", stripped, stripped)


if __name__ == "__main__":
    unittest.main()
