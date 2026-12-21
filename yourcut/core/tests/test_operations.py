"""Tests lots atomiques / undo branchant (tâche 23, vague 3, spec t14-a).

Couvre : liste blanche typée (export/publish/shell/history-admin refusés),
un lot = un undo, rollback sur snapshot pré-lot (échec sémantique au milieu,
panic simulé d'un handler, état final invalide), undo/redo branchant avec
redo ambigu refusé, conflit de base, isolation par copies profondes.
Lancer : python3 -m unittest yourcut.core.tests.test_operations -v
"""
import copy
import math
import unittest
from unittest import mock

from yourcut.core import operations as ops_mod
from yourcut.core.operations import (
    MAX_OPERATIONS, AtomicHistory, BatchFailed, BatchPanic, Operation,
    OperationLimitExceeded, OperationNotAllowed, OperationValidationError,
    RedoAmbiguous, RedoUnavailable, RevisionConflict, StateNotFound,
    UndoUnavailable,
)


def add(clip_id="c1", track="V1", start=0, duration=4000, asset="asset1"):
    return Operation("clip.add", {"clip_id": clip_id, "track_id": track,
                                  "asset_id": asset, "start_ms": start,
                                  "duration_ms": duration})


def caption(cid="cap1", start=0, end=1000, text="Bonjour"):
    return Operation("caption.set", {"caption_id": cid, "start_ms": start,
                                     "end_ms": end, "text": text})


class AllowlistTyped(unittest.TestCase):
    def test_forbidden_kinds_refused(self):
        for kind in ("export.mp4", "publish.youtube", "shell.run",
                     "script.eval", "history.clear",
                     "history.deleteRedoable", "media.delete",
                     "file.write", "clip.explode", "", None, 42):
            with self.subTest(kind=kind):
                with self.assertRaises(OperationNotAllowed) as ctx:
                    Operation(kind, {})
                self.assertEqual(ctx.exception.code, "operation_not_allowed")

    def test_forbidden_inside_batch_changes_nothing(self):
        # Une opération forgée contournant __post_init__ ne passe pas :
        # apply_batch revalide chaque opération contre la liste blanche.
        forged = object.__new__(Operation)
        object.__setattr__(forged, "kind", "export.mp4")
        object.__setattr__(forged, "params", {"path": "/tmp/x.mp4"})
        hist = AtomicHistory()
        before = (hist.state, hist.head_id, hist.revision, hist.history())
        with self.assertRaises(OperationNotAllowed) as ctx:
            hist.apply_batch("piège", [add(), forged])
        self.assertEqual(ctx.exception.details["op_index"], 1)
        self.assertEqual(
            (hist.state, hist.head_id, hist.revision, hist.history()), before)

    def test_typed_validation(self):
        bad = [
            ("clip.add", {"clip_id": "c1"}),                       # manquants
            ("clip.add", {"clip_id": "c1", "track_id": "V1",
                          "asset_id": "a", "start_ms": 0,
                          "duration_ms": 10, "path": "/etc/passwd"}),  # extra
            ("clip.add", {"clip_id": "../c1", "track_id": "V1",
                          "asset_id": "a", "start_ms": 0,
                          "duration_ms": 10}),                    # chemin
            ("clip.add", {"clip_id": "c1", "track_id": "V1",
                          "asset_id": "/abs/media.mp4", "start_ms": 0,
                          "duration_ms": 10}),                    # chemin abs
            ("clip.add", {"clip_id": "c1", "track_id": "V1",
                          "asset_id": "a", "start_ms": True,
                          "duration_ms": 10}),                    # bool != int
            ("clip.add", {"clip_id": "c1", "track_id": "V1",
                          "asset_id": "a", "start_ms": -1,
                          "duration_ms": 10}),
            ("clip.add", {"clip_id": "c1", "track_id": "V1",
                          "asset_id": "a", "start_ms": 0,
                          "duration_ms": 0}),
            ("audio.set_gain", {"clip_id": "c1", "gain_db": math.nan}),
            ("audio.set_gain", {"clip_id": "c1", "gain_db": 99}),
            ("effect.add", {"effect_id": "e1", "clip_id": "c1",
                            "effect_kind": "plugin_libre", "intensity": 0.5}),
            ("effect.add", {"effect_id": "e1", "clip_id": "c1",
                            "effect_kind": "blur", "intensity": 2}),
            ("caption.set", {"caption_id": "x", "start_ms": 1000,
                             "end_ms": 1000, "text": "t"}),
            ("caption.set", {"caption_id": "x", "start_ms": 0,
                             "end_ms": 10, "text": "  "}),
            ("caption.set", {"caption_id": "x", "start_ms": 0,
                             "end_ms": 10, "text": "x" * 501}),
            ("clip.trim", {"clip_id": "c1"}),                     # rien à faire
        ]
        for kind, params in bad:
            with self.subTest(kind=kind, params=params):
                with self.assertRaises(OperationValidationError):
                    Operation(kind, params)

    def test_params_frozen_copy(self):
        params = {"clip_id": "c1", "track_id": "V1", "asset_id": "a",
                  "start_ms": 0, "duration_ms": 10}
        op = Operation("clip.add", params)
        params["duration_ms"] = 99999
        self.assertEqual(op.params["duration_ms"], 10)
        with self.assertRaises(TypeError):
            op.params["duration_ms"] = 5

    def test_empty_and_oversized_batch(self):
        hist = AtomicHistory()
        with self.assertRaises(OperationValidationError):
            hist.apply_batch("vide", [])
        with self.assertRaises(OperationValidationError):
            hist.apply_batch("  ", [add()])
        with self.assertRaises(OperationValidationError):
            hist.apply_batch("pas typé", [{"kind": "clip.add"}])
        big = [caption(f"cap{i}", i * 10, i * 10 + 5)
               for i in range(MAX_OPERATIONS + 1)]
        with self.assertRaises(OperationLimitExceeded) as ctx:
            hist.apply_batch("énorme", big)
        self.assertEqual(ctx.exception.code, "operation_limit_exceeded")
        self.assertEqual(hist.state["captions"], {})


class AtomicBatch(unittest.TestCase):
    def test_one_batch_one_undo(self):
        hist = AtomicHistory()
        result = hist.apply_batch("montage", [
            add(),
            Operation("clip.split", {"clip_id": "c1", "new_clip_id": "c2",
                                     "at_ms": 1500}),
            caption(),
            Operation("audio.set_gain", {"clip_id": "c2", "gain_db": -3}),
            Operation("effect.add", {"effect_id": "e1", "clip_id": "c1",
                                     "effect_kind": "fade_in",
                                     "intensity": 0.5}),
        ])
        self.assertEqual(result.operation_count, 5)
        self.assertTrue(result.plan_hash.startswith("sha256:"))
        self.assertEqual(hist.state["clips"]["c1"]["duration_ms"], 1500)
        self.assertEqual(hist.state["clips"]["c2"]["start_ms"], 1500)
        self.assertEqual(hist.state["clips"]["c2"]["duration_ms"], 2500)
        self.assertEqual(len(hist.history()), 2)  # racine + 1 lot
        hist.undo()                                # un seul pas défait tout
        self.assertEqual(hist.state,
                         {"clips": {}, "captions": {}, "effects": {}})
        hist.redo()
        self.assertEqual(set(hist.state["clips"]), {"c1", "c2"})
        self.assertIn("cap1", hist.state["captions"])

    def test_semantic_failure_mid_batch_rolls_back(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [add()])
        before = (hist.state, hist.head_id, hist.revision, hist.history())
        with self.assertRaises(BatchFailed) as ctx:
            hist.apply_batch("cassé", [
                caption(),                                   # ok, puis…
                Operation("clip.split", {"clip_id": "c1",
                                         "new_clip_id": "c2",
                                         "at_ms": 99999}),  # hors clip
                caption("cap2"),
            ])
        self.assertEqual(ctx.exception.details["op_index"], 1)
        self.assertEqual(ctx.exception.details["kind"], "clip.split")
        self.assertEqual(
            (hist.state, hist.head_id, hist.revision, hist.history()), before)
        # Pas d'état empoisonné : un lot valide passe ensuite.
        hist.apply_batch("réparé", [caption()])
        self.assertIn("cap1", hist.state["captions"])

    def test_unknown_and_duplicate_refs_roll_back(self):
        hist = AtomicHistory()
        for ops in ([add(), add()],                                   # doublon
                    [Operation("clip.remove", {"clip_id": "ghost"})],
                    [add(), Operation("effect.add",
                                      {"effect_id": "e1", "clip_id": "ghost",
                                       "effect_kind": "blur",
                                       "intensity": 0.5})]):
            with self.subTest(ops=[o.kind for o in ops]):
                with self.assertRaises(BatchFailed):
                    hist.apply_batch("x", ops)
                self.assertEqual(hist.state["clips"], {})
                self.assertEqual(len(hist.history()), 1)

    def test_panic_simulated_rolls_back_to_pre_batch_snapshot(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [add()])
        before = (copy.deepcopy(hist.state), hist.head_id, hist.revision,
                  hist.history())

        def exploding_handler(state, params):
            # Mute la copie de travail puis « panique » comme un moteur.
            state["clips"].clear()
            state["captions"]["corrompu"] = {"start_ms": 0, "end_ms": 1,
                                             "text": "boom"}
            raise RuntimeError("panic simulé")

        with mock.patch.dict(ops_mod._HANDLERS,
                             {"clip.move": exploding_handler}):
            with self.assertRaises(BatchPanic) as ctx:
                hist.apply_batch("panic", [
                    caption(),
                    Operation("clip.move", {"clip_id": "c1",
                                            "track_id": "V2",
                                            "start_ms": 0}),
                ])
        self.assertEqual(ctx.exception.code, "batch_panic")
        self.assertEqual(ctx.exception.details["op_index"], 1)
        self.assertIsInstance(ctx.exception.__cause__, RuntimeError)
        self.assertEqual(
            (hist.state, hist.head_id, hist.revision, hist.history()), before)

    def test_final_state_invariant_rolls_back_but_swap_allowed(self):
        hist = AtomicHistory()
        with self.assertRaises(BatchFailed):  # chevauchement final
            hist.apply_batch("overlap", [add("c1", start=0, duration=2000),
                                         add("c2", start=1000, duration=2000)])
        self.assertEqual(hist.state["clips"], {})
        hist.apply_batch("deux clips", [add("c1", start=0, duration=2000),
                                        add("c2", start=2000, duration=2000)])
        # Échange de positions : chevauchement intermédiaire, final sain.
        hist.apply_batch("swap", [
            Operation("clip.move", {"clip_id": "c1", "track_id": "V1",
                                    "start_ms": 2000}),
            Operation("clip.move", {"clip_id": "c2", "track_id": "V1",
                                    "start_ms": 0}),
        ])
        self.assertEqual(hist.state["clips"]["c1"]["start_ms"], 2000)
        self.assertEqual(hist.state["clips"]["c2"]["start_ms"], 0)

    def test_clip_remove_cascades_effects_only(self):
        hist = AtomicHistory()
        hist.apply_batch("base", [
            add(),
            Operation("effect.add", {"effect_id": "e1", "clip_id": "c1",
                                     "effect_kind": "zoom", "intensity": 1}),
        ])
        hist.apply_batch("retrait",
                         [Operation("clip.remove", {"clip_id": "c1"})])
        self.assertEqual(hist.state, {"clips": {}, "captions": {},
                                      "effects": {}})
        hist.undo()
        self.assertIn("e1", hist.state["effects"])

    def test_expected_base_conflict(self):
        hist = AtomicHistory()
        first = hist.apply_batch("un", [add()])
        before = (hist.state, hist.head_id, hist.revision)
        with self.assertRaises(RevisionConflict):
            hist.apply_batch("périmé", [caption()],
                             expected_head_id="state_000001")
        with self.assertRaises(RevisionConflict):
            hist.apply_batch("périmé", [caption()],
                             expected_revision=hist.revision + 1)
        self.assertEqual((hist.state, hist.head_id, hist.revision), before)
        hist.apply_batch("à jour", [caption()],
                         expected_head_id=first.state_id,
                         expected_revision=hist.revision)
        self.assertIn("cap1", hist.state["captions"])

    def test_external_mutation_isolation(self):
        initial = {"clips": {}, "captions": {}, "effects": {}}
        hist = AtomicHistory(initial)
        initial["clips"]["injecté"] = {}
        hist.apply_batch("base", [add()])
        leaked = hist.state
        leaked["clips"]["c1"]["duration_ms"] = 1
        leaked["clips"]["injecté"] = {}
        self.assertEqual(hist.state["clips"]["c1"]["duration_ms"], 4000)
        self.assertNotIn("injecté", hist.state["clips"])
        with self.assertRaises(OperationValidationError):
            AtomicHistory({"clips": [], "captions": {}, "effects": {}})


class BranchingUndoRedo(unittest.TestCase):
    def _abc(self):
        hist = AtomicHistory()
        a = hist.head_id
        b = hist.apply_batch("B", [add("c1")]).state_id
        c = hist.apply_batch("C", [caption()]).state_id
        return hist, a, b, c

    def test_undo_then_new_edit_keeps_old_future_as_branch(self):
        hist, a, b, c = self._abc()
        self.assertEqual(hist.undo(), b)
        d = hist.apply_batch("D", [add("c9", track="V2")]).state_id
        self.assertNotIn(d, (a, b, c))            # state_id jamais réutilisé
        infos = {i.state_id: i for i in hist.history()}
        self.assertEqual(set(infos[b].children), {c, d})   # C conservé
        self.assertEqual(infos[c].parent_id, b)
        self.assertIn("cap1", self._state_at(hist, c)["captions"])
        # Undo de D puis redo : la branche désignée est D.
        self.assertEqual(hist.undo(), b)
        self.assertEqual(hist.redo(), d)
        self.assertIn("c9", hist.state["clips"])

    def _state_at(self, hist, state_id):
        head = hist.head_id
        hist.goto(state_id)
        state = hist.state
        hist.goto(head)
        return state

    def test_redo_ambiguous_after_goto_then_targeted_redo(self):
        hist, a, b, c = self._abc()
        hist.undo()
        d = hist.apply_batch("D", [add("c9", track="V2")]).state_id
        hist.goto(b)  # arrivée sans branche désignée
        with self.assertRaises(RedoAmbiguous) as ctx:
            hist.redo()
        self.assertEqual(set(ctx.exception.details["candidates"]), {c, d})
        self.assertEqual(hist.head_id, b)         # refus sans déplacement
        self.assertEqual(hist.redo(target_state_id=c), c)
        self.assertEqual(hist.undo(), b)
        self.assertEqual(hist.redo(target_state_id=d), d)
        with self.assertRaises(RedoUnavailable):
            hist.redo(target_state_id=c)          # c n'est pas enfant de d

    def test_undo_redo_bounds_and_goto(self):
        hist, a, b, c = self._abc()
        with self.assertRaises(RedoUnavailable):
            hist.redo()
        hist.goto(a)
        with self.assertRaises(UndoUnavailable):
            hist.undo()
        self.assertEqual(hist.redo(), b)          # enfant unique
        with self.assertRaises(StateNotFound):
            hist.goto("state_999999")
        rev = hist.revision
        self.assertEqual(hist.goto(b), b)         # goto sur place : no-op
        self.assertEqual(hist.revision, rev)

    def test_revision_monotone_across_transitions(self):
        hist, a, b, c = self._abc()
        seen = [hist.revision]
        for action in (hist.undo, hist.redo, hist.undo,
                       lambda: hist.goto(c)):
            action()
            seen.append(hist.revision)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(len(set(seen)), len(seen))


if __name__ == "__main__":
    unittest.main()
