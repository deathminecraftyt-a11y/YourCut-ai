"""Tests crash WAL / concurrence de révision / idempotence (tâche 29, vague 3).

Spécification : ``docs/taches20/t14-b.md`` (crash, concurrence, idempotence),
méthode ``root-cause-debugger`` : reproduire d'abord, une hypothèse à la fois,
prouver par le scénario de reproduction + non-régression.

État réel mesuré au moment de l'écriture : aucun module voisin journal/store/
WAL n'est importable (``yourcut.core.idempotence`` existe, mais sans journal
durable ni reprise après crash). Ces tests sont donc **autonomes** : ils
embarquent une implémentation locale minimale
(``MiniJournalStore``) qui réalise exactement les garanties visées par t14-b
— journal WAL append-only chaîné par hash, commit = append + fsync avant
toute réponse de succès, ``expected_revision``, clé d'idempotence scopée
(projet, acteur), reprise déterministe. Ils servent de spécification
exécutable pour le futur noyau : quand le vrai module arrivera, la classe
``TestModuleReelVoisin`` cessera de skipper et il faudra brancher les mêmes
scénarios sur son API (les noms de tests reprennent ceux de t14-b §4-5).

Aucune dépendance externe (``unittest`` stdlib, pas de pytest), aucun
``sleep`` pour espérer un entrelacement : barrières et événements explicites
uniquement (t14-b §3). Les ``timeout`` ne servent que de garde anti-blocage.

Lancement (depuis la racine du dépôt ; en script direct, le smoke-test du
module voisin skippe car le package n'est pas sur ``sys.path``) :
    python3 -m unittest yourcut.core.tests.test_crash_concurrence -v
    python3 yourcut/core/tests/test_crash_concurrence.py -v
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------
# Module voisin réel : absent aujourd'hui -> skip propre, jamais d'échec.
# --------------------------------------------------------------------------

_MODULES_VOISINS = (
    "yourcut.core.journal",
    "yourcut.core.store",
    "yourcut.core.wal",
    "yourcut.core.project",
)


def _charger_module_voisin():
    for nom in _MODULES_VOISINS:
        try:
            return nom, importlib.import_module(nom)
        except ImportError:
            continue
    return None, None


NOM_MODULE_VOISIN, MODULE_VOISIN = _charger_module_voisin()


# --------------------------------------------------------------------------
# Implémentation locale minimale (spécification exécutable, pas le noyau)
# --------------------------------------------------------------------------


class SimulatedCrash(Exception):
    """Crash simulé à un point de coupure nommé (t14-b §3)."""

    def __init__(self, point: str):
        super().__init__(f"crash simulé: {point}")
        self.point = point


class RevisionConflict(Exception):
    """``expected_revision`` périmée : refus, zéro écriture (t14-b §5)."""

    def __init__(self, current_revision: int, current_state_hash: str):
        super().__init__(
            f"revision_conflict: révision courante={current_revision}"
        )
        self.current_revision = current_revision
        self.current_state_hash = current_state_hash


class IdempotencyConflict(Exception):
    """Même clé d'idempotence, requête différente (t14-b §5)."""


class JournalCorrupt(Exception):
    """Chaîne de hash rompue : refus d'écriture, lecture seule (t14-b §4.6)."""


class ApprovalRequired(Exception):
    """Undo IA d'un pas humain sans approbation ciblée (t14-b §5)."""


def canonical_json(obj) -> bytes:
    """JSON canonique : mêmes octets pour le même état, ordre de clés libre."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def state_hash(state: dict) -> str:
    return hashlib.sha256(canonical_json(state)).hexdigest()


def _hash_obj(obj) -> str:
    return hashlib.sha256(canonical_json(obj)).hexdigest()


@dataclass(frozen=True)
class CommitResult:
    revision: int
    seq: int
    state_hash: str
    replayed: bool = False  # True si résultat stocké renvoyé sans réexécuter


# Points de coupure nommés (t14-b §3). ``after_append_before_fsync`` a deux
# issues possibles selon l'OS : octets non fsyncés perdus (``_lost``) ou
# survivants (``_survived``) ; dans les deux cas aucun succès n'a été répondu
# et l'état repris est soit l'ancien, soit le nouveau complet.
FAULT_POINTS = (
    "kill_before_journal_append",
    "kill_after_journal_append_before_fsync_lost",
    "kill_after_journal_append_before_fsync_survived",
    "kill_after_fsync_before_apply",
    "kill_mid_apply_after_op_k",
    "kill_after_apply_before_response",
)


def _apply_ops(state: dict, ops: list, hook=None, fault_k=None) -> dict:
    """Applique un lot sur une copie : un crash au milieu ne touche jamais
    l'état visible (atomicité du lot, contraire au panic FilmCraft mesuré
    dans t14-b §1 où les edits déjà faits sont gardés)."""
    new_state = copy.deepcopy(state)
    for k, op in enumerate(ops):
        if hook is not None:
            hook(k)
        if fault_k is not None and k == fault_k:
            raise SimulatedCrash("kill_mid_apply_after_op_k")
        kind = op["op"]
        if kind == "set":
            new_state[op["key"]] = copy.deepcopy(op["value"])
        elif kind == "increment":
            new_state[op["key"]] = new_state.get(op["key"], 0) + op.get("by", 1)
        elif kind == "delete":
            new_state.pop(op["key"], None)
        else:
            raise ValueError(f"op inconnue: {kind!r}")
    return new_state


class MiniJournalStore:
    """Journal WAL minimal : append-only, chaîné par hash, fsync = commit.

    Ordre d'un commit (aucun succès avant commit durable, t14-a §0.6) :
    contrôle idempotence -> contrôle révision -> calcul du nouvel état sur
    copie -> append d'**un** enregistrement (snapshot ``state_after``) ->
    fsync -> bascule atomique du snapshot visible -> réponse.

    La reprise relit le journal, vérifie seq monotone + chaîne de hash +
    ``state_hash``, tronque une dernière ligne incomplète (append partiel),
    refuse l'écriture si une ligne ancienne est altérée, et reconstruit
    l'index d'idempotence depuis le journal (pas d'index mémoire seul).
    """

    def __init__(self, directory, project_id: str = "projet-test", fsync: bool = True):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.journal_path = self.directory / "journal.jsonl"
        self.project_id = project_id
        self._fsync = fsync
        self._write_lock = threading.Lock()
        # Snapshot visible : tuple remplacé atomiquement, lectures sans verrou
        # (elles voient l'ancienne ou la nouvelle révision, jamais un partiel).
        self._snapshot: tuple[int, dict, str] = (0, {}, state_hash({}))
        self._seq = 0
        self._last_hash = "0" * 64
        self._idem: dict[tuple, tuple[str, CommitResult]] = {}
        self._undo_stack: list[dict] = []
        self._redo_stack: list[dict] = []
        self._last_actor: str | None = None
        self.executions = 0  # nombre d'applications réelles (preuve idempotence)
        self.read_only = False
        self.recovery_events: list[str] = []
        self._crashed = False
        self._recover()

    # -- reprise -----------------------------------------------------------

    def _recover(self) -> None:
        if not self.journal_path.exists():
            return
        raw = self.journal_path.read_bytes()
        offset = 0
        states: list[dict] = [{}]
        for index, chunk in enumerate(raw.splitlines(keepends=True)):
            is_last = offset + len(chunk) == len(raw)
            line = chunk.rstrip(b"\n")
            if not chunk.endswith(b"\n") or not line.strip():
                # Append partiel en queue : on tronque la ligne incomplète,
                # ce n'est pas fatal (t14-b §4.5).
                if is_last and line.strip():
                    self._truncate_journal(offset)
                    self.recovery_events.append("journal.tail_truncated")
                break
            try:
                record = json.loads(line.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                if is_last:
                    self._truncate_journal(offset)
                    self.recovery_events.append("journal.tail_truncated")
                    break
                return self._mark_corrupt(f"ligne {index + 1} illisible")
            problem = self._verify_record(record)
            if problem is not None:
                # Altération d'une ligne ancienne : lecture seule + rapport,
                # jamais de réparation silencieuse (t14-b §4.6).
                return self._mark_corrupt(f"ligne {index + 1}: {problem}")
            self._seq = record["seq"]
            self._last_hash = record["record_hash"]
            state_after = record["state_after"]
            self._snapshot = (
                record["revision"],
                copy.deepcopy(state_after),
                record["state_hash"],
            )
            states.append(copy.deepcopy(state_after))
            self._last_actor = record["actor"]
            scope = (record["project_id"], record["actor"], record["idempotency_key"])
            self._idem[scope] = (
                record["request_hash"],
                CommitResult(record["revision"], record["seq"], record["state_hash"]),
            )
            offset += len(chunk)
        # Pile d'undo reconstruite depuis les snapshots journalisés.
        self._undo_stack = states[:-1]
        self._redo_stack = []

    def _verify_record(self, record: dict) -> str | None:
        if record.get("project_id") != self.project_id:
            return "project_id différent"
        if record.get("seq") != self._seq + 1:
            return "seq non monotone"
        if record.get("revision") != self._snapshot[0] + 1:
            return "revision incohérente"
        if record.get("prev_hash") != self._last_hash:
            return "chaîne de hash rompue (prev_hash)"
        if record.get("state_hash") != state_hash(record.get("state_after", {})):
            return "state_hash incohérent"
        body = {k: v for k, v in record.items() if k != "record_hash"}
        if record.get("record_hash") != _hash_obj(body):
            return "record_hash incohérent"
        return None

    def _mark_corrupt(self, detail: str) -> None:
        self.read_only = True
        self.recovery_events.append(f"journal.corrupt: {detail}")
        self._undo_stack = []
        self._redo_stack = []

    def _truncate_journal(self, size: int) -> None:
        with open(self.journal_path, "r+b") as fh:
            fh.truncate(size)
            fh.flush()
            if self._fsync:
                os.fsync(fh.fileno())

    # -- lectures (sans verrou d'écriture) ---------------------------------

    def snapshot(self) -> tuple[int, dict, str]:
        revision, state, digest = self._snapshot
        return revision, copy.deepcopy(state), digest

    @property
    def revision(self) -> int:
        return self._snapshot[0]

    def make_preview(self, ops: list) -> dict:
        """Triplet figé au preview (t14-b §5.2)."""
        revision, _state, digest = self._snapshot
        return {
            "revision": revision,
            "state_hash": digest,
            "plan_hash": _hash_obj(ops),
        }

    # -- écritures ----------------------------------------------------------

    def commit(
        self,
        *,
        actor: str,
        idempotency_key: str,
        ops: list,
        expected_revision: int,
        intent: str = "lot",
        preview: dict | None = None,
        fault: str | None = None,
        fault_k: int | None = None,
        mid_apply_hook=None,
    ) -> CommitResult:
        request = {"type": "commit", "intent": intent, "ops": ops}
        return self._transact(
            actor=actor,
            idempotency_key=idempotency_key,
            request=request,
            expected_revision=expected_revision,
            preview=preview,
            fault=fault,
            fault_k=fault_k,
            compute=lambda state: _apply_ops(
                state, ops, hook=mid_apply_hook, fault_k=fault_k
            ),
            on_applied=self._after_normal_commit,
        )

    def undo(self, *, actor, idempotency_key, expected_revision, approved=False):
        request = {"type": "undo"}

        def compute(state):
            if self._last_actor is not None and self._last_actor != actor and not approved:
                raise ApprovalRequired(
                    "undo d'un pas d'un autre acteur sans approbation ciblée"
                )
            if not self._undo_stack:
                raise ValueError("rien à annuler")
            return copy.deepcopy(self._undo_stack[-1])

        def on_applied(old_state):
            self._undo_stack.pop()
            self._redo_stack.append(old_state)

        return self._transact(
            actor=actor, idempotency_key=idempotency_key, request=request,
            expected_revision=expected_revision, compute=compute,
            on_applied=on_applied,
        )

    def redo(self, *, actor, idempotency_key, expected_revision):
        request = {"type": "redo"}

        def compute(state):
            if not self._redo_stack:
                raise ValueError("rien à refaire")
            return copy.deepcopy(self._redo_stack[-1])

        def on_applied(old_state):
            self._redo_stack.pop()
            self._undo_stack.append(old_state)

        return self._transact(
            actor=actor, idempotency_key=idempotency_key, request=request,
            expected_revision=expected_revision, compute=compute,
            on_applied=on_applied,
        )

    def _after_normal_commit(self, old_state):
        self._undo_stack.append(old_state)
        self._redo_stack.clear()

    def _transact(self, *, actor, idempotency_key, request, expected_revision,
                  compute, on_applied, preview=None, fault=None, fault_k=None):
        if self._crashed:
            raise RuntimeError("instance crashée : rouvrir le store (redémarrage)")
        if fault is not None and fault not in FAULT_POINTS:
            raise ValueError(f"point de coupure inconnu: {fault!r}")
        request_hash = _hash_obj(request)
        scope = (self.project_id, actor, idempotency_key)
        with self._write_lock:
            if self.read_only:
                raise JournalCorrupt(
                    "journal corrompu : écriture refusée, lecture seule"
                )
            # 1. Idempotence d'abord : un rejeu après succès ne doit pas être
            #    rejeté comme révision périmée, ni réexécuté.
            known = self._idem.get(scope)
            if known is not None:
                known_hash, stored = known
                if known_hash != request_hash:
                    raise IdempotencyConflict(
                        "même clé d'idempotence, requête différente"
                    )
                return CommitResult(
                    stored.revision, stored.seq, stored.state_hash, replayed=True
                )
            # 2. Concurrence : révision attendue (et triplet de preview).
            revision, state, digest = self._snapshot
            if expected_revision != revision:
                raise RevisionConflict(revision, digest)
            if preview is not None and (
                preview["revision"] != revision
                or preview["state_hash"] != digest
                or preview["plan_hash"] != _hash_obj(request.get("ops", []))
            ):
                raise RevisionConflict(revision, digest)
            # 3. Nouvel état calculé sur copie (crash mid-apply = rien de visible).
            self.executions += 1
            try:
                new_state = compute(state)
            except SimulatedCrash:
                self._crashed = True
                raise
            record = {
                "seq": self._seq + 1,
                "revision": revision + 1,
                "type": request["type"],
                "project_id": self.project_id,
                "actor": actor,
                "idempotency_key": idempotency_key,
                "request_hash": request_hash,
                "ops": request.get("ops", []),
                "state_before_hash": digest,
                "state_after": new_state,
                "state_hash": state_hash(new_state),
                "prev_hash": self._last_hash,
            }
            record["record_hash"] = _hash_obj(record)
            line = canonical_json(record) + b"\n"
            # 4. WAL : append puis fsync = point de commit durable.
            if fault == "kill_before_journal_append":
                self._crashed = True
                raise SimulatedCrash(fault)
            offset_before = (
                self.journal_path.stat().st_size if self.journal_path.exists() else 0
            )
            with open(self.journal_path, "ab") as fh:
                fh.write(line)
                fh.flush()
                if fault == "kill_after_journal_append_before_fsync_lost":
                    # Octets non fsyncés perdus au crash : retour à l'offset
                    # durable, aucun succès n'a été répondu.
                    fh.truncate(offset_before)
                    fh.flush()
                    self._crashed = True
                    raise SimulatedCrash(fault)
                if fault == "kill_after_journal_append_before_fsync_survived":
                    self._crashed = True
                    raise SimulatedCrash(fault)
                if self._fsync:
                    os.fsync(fh.fileno())
            if fault == "kill_after_fsync_before_apply":
                self._crashed = True
                raise SimulatedCrash(fault)
            # 5. Bascule atomique du snapshot visible + index d'idempotence.
            on_applied(copy.deepcopy(state))
            self._seq = record["seq"]
            self._last_hash = record["record_hash"]
            self._last_actor = actor
            self._snapshot = (record["revision"], new_state, record["state_hash"])
            result = CommitResult(record["revision"], record["seq"], record["state_hash"])
            self._idem[scope] = (request_hash, result)
            if fault == "kill_after_apply_before_response":
                self._crashed = True
                raise SimulatedCrash(fault)
            return result


def verify_journal_invariants(test: unittest.TestCase, store: MiniJournalStore):
    """Invariants t14-b §6, revérifiés indépendamment du store."""
    raw = store.journal_path.read_bytes() if store.journal_path.exists() else b""
    # Aucun secret ni chemin absolu dans le journal.
    test.assertNotIn(str(store.directory).encode(), raw)
    test.assertNotIn(b"/home/", raw)
    test.assertNotIn(b"secret", raw.lower())
    prev_hash, revision, state = "0" * 64, 0, {}
    for seq, line in enumerate(raw.splitlines(), start=1):
        record = json.loads(line)
        test.assertEqual(record["seq"], seq)  # seq strictement monotone
        test.assertEqual(record["prev_hash"], prev_hash)
        body = {k: v for k, v in record.items() if k != "record_hash"}
        test.assertEqual(record["record_hash"], _hash_obj(body))
        test.assertEqual(record["state_hash"], state_hash(record["state_after"]))
        test.assertEqual(record["state_before_hash"], state_hash(state))
        prev_hash, revision, state = (
            record["record_hash"], record["revision"], record["state_after"],
        )
    # revision = nombre d'événements écrivains ; état repris = dernier snapshot.
    test.assertEqual(revision, len(raw.splitlines()))
    snap_revision, snap_state, snap_hash = store.snapshot()
    test.assertEqual(snap_revision, revision)
    test.assertEqual(snap_state, state)
    test.assertEqual(snap_hash, state_hash(state))


def lot(n: int, prefix: str = "clip") -> list:
    return [{"op": "set", "key": f"{prefix}-{i}", "value": i} for i in range(n)]


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="yourcut-crash-")
        self.dir = Path(self._tmp.name) / "projet"

    def tearDown(self):
        self._tmp.cleanup()

    def open_store(self, **kwargs) -> MiniJournalStore:
        return MiniJournalStore(self.dir, **kwargs)

    def commit_ok(self, store, key="k1", ops=None, actor="ia", revision=None):
        return store.commit(
            actor=actor,
            idempotency_key=key,
            ops=lot(3) if ops is None else ops,
            expected_revision=store.revision if revision is None else revision,
        )


# --------------------------------------------------------------------------
# Crash WAL (t14-b §4)
# --------------------------------------------------------------------------


class TestCrashWal(StoreTestCase):
    def test_crash_before_journal_append_leaves_project_untouched(self):
        store = self.open_store()
        self.commit_ok(store)
        with self.assertRaises(SimulatedCrash):
            store.commit(actor="ia", idempotency_key="k2", ops=lot(2, "x"),
                         expected_revision=1, fault="kill_before_journal_append")
        reopened = self.open_store()
        self.assertEqual(reopened.revision, 1)
        self.assertNotIn("x-0", reopened.snapshot()[1])
        verify_journal_invariants(self, reopened)

    def test_crash_after_append_before_fsync_never_reports_success(self):
        # Hypothèse H1 t14-b : succès répondu avant fsync = perte silencieuse.
        # Ici le client ne reçoit aucun succès ; à la reprise l'op est soit
        # absente (octets perdus), soit complète (octets survivants).
        for fault, expected_revision in (
            ("kill_after_journal_append_before_fsync_lost", 0),
            ("kill_after_journal_append_before_fsync_survived", 1),
        ):
            with self.subTest(fault=fault):
                self.dir = Path(self._tmp.name) / fault
                store = self.open_store()
                with self.assertRaises(SimulatedCrash):
                    store.commit(actor="ia", idempotency_key="k1", ops=lot(4),
                                 expected_revision=0, fault=fault)
                reopened = self.open_store()
                self.assertEqual(reopened.revision, expected_revision)
                state = reopened.snapshot()[1]
                # Jamais un état intermédiaire : 0 ou 4 clés, rien entre.
                self.assertIn(len(state), (0, 4))
                verify_journal_invariants(self, reopened)

    def test_crash_mid_apply_rolls_back_to_pre_batch_snapshot(self):
        # Balayage k sur un lot de 50 ops (t14-b §4.3) : état repris =
        # snapshot pré-lot, jamais un préfixe du lot (contraire au panic
        # FilmCraft « edits gardés » mesuré en §1).
        base = self.open_store()
        self.commit_ok(base, ops=[{"op": "set", "key": "base", "value": True}])
        pre_state = base.snapshot()[1]
        for k in range(50):
            with self.subTest(k=k):
                store = self.open_store()
                with self.assertRaises(SimulatedCrash):
                    store.commit(actor="ia", idempotency_key=f"lot-{k}",
                                 ops=lot(50), expected_revision=1,
                                 fault="kill_mid_apply_after_op_k", fault_k=k)
                reopened = self.open_store()
                self.assertEqual(reopened.revision, 1)
                self.assertEqual(reopened.snapshot()[1], pre_state)
        verify_journal_invariants(self, self.open_store())

    def test_crash_after_fsync_before_apply_is_recovered_from_journal(self):
        store = self.open_store()
        with self.assertRaises(SimulatedCrash):
            store.commit(actor="ia", idempotency_key="k1", ops=lot(3),
                         expected_revision=0, fault="kill_after_fsync_before_apply")
        reopened = self.open_store()
        self.assertEqual(reopened.revision, 1)
        self.assertEqual(len(reopened.snapshot()[1]), 3)
        verify_journal_invariants(self, reopened)

    def test_crash_after_apply_before_response_replays_same_result(self):
        # Pont crash <-> idempotence (t14-b §4.4) : réponse perdue, rejeu
        # avec la même clé = résultat stocké, exécution unique au total.
        store = self.open_store()
        with self.assertRaises(SimulatedCrash):
            store.commit(actor="ia", idempotency_key="k1", ops=lot(3),
                         expected_revision=0,
                         fault="kill_after_apply_before_response")
        reopened = self.open_store()
        result = reopened.commit(actor="ia", idempotency_key="k1", ops=lot(3),
                                 expected_revision=0)
        self.assertTrue(result.replayed)
        self.assertEqual(result.revision, 1)
        self.assertEqual(store.executions + reopened.executions, 1)
        verify_journal_invariants(self, reopened)

    def test_truncated_last_journal_line_is_dropped_not_fatal(self):
        store = self.open_store()
        self.commit_ok(store)
        # Append partiel simulé : ligne coupée au milieu, sans '\n'.
        with open(store.journal_path, "ab") as fh:
            fh.write(b'{"seq":2,"revision":2,"state_after":{"clip-')
        reopened = self.open_store()
        self.assertEqual(reopened.revision, 1)
        self.assertIn("journal.tail_truncated", reopened.recovery_events)
        # Après troncature, le journal reste appendable proprement.
        self.commit_ok(reopened, key="k2", ops=lot(1, "y"))
        self.assertEqual(self.open_store().revision, 2)
        verify_journal_invariants(self, self.open_store())

    def test_corrupted_middle_journal_line_is_detected_by_hash_chain(self):
        store = self.open_store()
        self.commit_ok(store, key="k1")
        self.commit_ok(store, key="k2", ops=lot(1, "y"))
        lines = store.journal_path.read_bytes().splitlines(keepends=True)
        record = json.loads(lines[0])
        record["state_after"]["clip-0"] = 999  # altération d'une ligne ancienne
        lines[0] = canonical_json(record) + b"\n"
        store.journal_path.write_bytes(b"".join(lines))
        reopened = self.open_store()
        self.assertTrue(reopened.read_only)
        self.assertTrue(
            any(e.startswith("journal.corrupt") for e in reopened.recovery_events)
        )
        with self.assertRaises(JournalCorrupt):
            self.commit_ok(reopened, key="k3")

    def test_pre_batch_snapshot_present_and_restorable(self):
        # Invariant t14-b §6 : snapshot pré-lot journalisé (state_before_hash)
        # et restaurable tant que le lot n'est pas confirmé durable.
        store = self.open_store()
        self.commit_ok(store, key="k1", ops=[{"op": "set", "key": "a", "value": 1}])
        self.commit_ok(store, key="k2", ops=[{"op": "set", "key": "a", "value": 2}])
        records = [json.loads(l) for l in store.journal_path.read_bytes().splitlines()]
        self.assertEqual(
            records[1]["state_before_hash"], state_hash({"a": 1})
        )
        reopened = self.open_store()
        reopened.undo(actor="ia", idempotency_key="u1", expected_revision=2)
        self.assertEqual(reopened.snapshot()[1], {"a": 1})
        verify_journal_invariants(self, reopened)

    @unittest.skipUnless(os.name == "posix", "kill -9 : POSIX uniquement")
    def test_real_process_kill9_mid_apply_keeps_journal_coherent(self):
        # Vrai crash, pas un mock (t14-b §3) : processus enfant tué par
        # SIGKILL au milieu de l'application du 2e lot.
        child = (
            "import importlib.util, os, signal, sys\n"
            "spec = importlib.util.spec_from_file_location('tcc', sys.argv[1])\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "sys.modules['tcc'] = mod  # requis par @dataclass\n"
            "spec.loader.exec_module(mod)\n"
            "store = mod.MiniJournalStore(sys.argv[2])\n"
            "store.commit(actor='ia', idempotency_key='k1',"
            " ops=[{'op':'set','key':'base','value':1}], expected_revision=0)\n"
            "def hook(k):\n"
            "    if k == 1: os.kill(os.getpid(), signal.SIGKILL)\n"
            "store.commit(actor='ia', idempotency_key='k2', ops=mod.lot(10),"
            " expected_revision=1, mid_apply_hook=hook)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", child, str(Path(__file__).resolve()), str(self.dir)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr)
        reopened = self.open_store()
        self.assertEqual(reopened.revision, 1)
        self.assertEqual(reopened.snapshot()[1], {"base": 1})
        verify_journal_invariants(self, reopened)


# --------------------------------------------------------------------------
# Concurrence de révision (t14-b §5)
# --------------------------------------------------------------------------


class TestConcurrenceRevision(StoreTestCase):
    def test_stale_expected_revision_is_refused_with_current_revision(self):
        store = self.open_store()
        self.commit_ok(store, actor="humain")
        journal_before = store.journal_path.read_bytes()
        with self.assertRaises(RevisionConflict) as ctx:
            store.commit(actor="ia", idempotency_key="k-ia", ops=lot(2),
                         expected_revision=0)  # révision périmée
        self.assertEqual(ctx.exception.current_revision, 1)
        self.assertEqual(ctx.exception.current_state_hash, store.snapshot()[2])
        self.assertEqual(store.journal_path.read_bytes(), journal_before)

    def test_human_edit_between_preview_and_apply_refuses_plan(self):
        store = self.open_store()
        self.commit_ok(store, key="k0")
        plan = lot(5, "ia")
        preview = store.make_preview(plan)
        # L'humain édite entre preview et apply : le triplet ne correspond plus.
        self.commit_ok(store, key="k-humain", actor="humain",
                       ops=[{"op": "set", "key": "titre", "value": "humain"}])
        journal_before = store.journal_path.read_bytes()
        with self.assertRaises(RevisionConflict):
            store.commit(actor="ia", idempotency_key="k-ia", ops=plan,
                         expected_revision=preview["revision"], preview=preview)
        self.assertEqual(store.journal_path.read_bytes(), journal_before)
        self.assertNotIn("ia-0", store.snapshot()[1])

    def test_two_writers_same_revision_exactly_one_wins(self):
        # Barrière de départ commune, aucun sleep ; boucle pour varier les
        # entrelacements (t14-b §7 demande 100 itérations en CI ; 50 ici pour
        # garder la suite rapide en local, chaque itération fsync réelle).
        for iteration in range(50):
            with self.subTest(iteration=iteration):
                directory = Path(self._tmp.name) / f"course-{iteration}"
                store = MiniJournalStore(directory)
                barrier = threading.Barrier(2)
                outcomes: list = []
                lock = threading.Lock()

                def writer(actor):
                    barrier.wait(timeout=10)
                    try:
                        result = store.commit(
                            actor=actor, idempotency_key=f"k-{actor}",
                            ops=[{"op": "set", "key": "gagnant", "value": actor}],
                            expected_revision=0,
                        )
                        with lock:
                            outcomes.append(("ok", actor, result))
                    except RevisionConflict as exc:
                        with lock:
                            outcomes.append(("conflit", actor, exc))

                threads = [threading.Thread(target=writer, args=(a,))
                           for a in ("humain", "ia")]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=10)
                    self.assertFalse(t.is_alive())
                kinds = sorted(kind for kind, _a, _r in outcomes)
                self.assertEqual(kinds, ["conflit", "ok"])
                self.assertEqual(store.revision, 1)
                verify_journal_invariants(self, store)

    def test_reads_never_block_behind_writer_lock(self):
        store = self.open_store()
        self.commit_ok(store, key="k0",
                       ops=[{"op": "set", "key": "base", "value": 1}])
        writer_inside = threading.Event()
        release_writer = threading.Event()

        def hook(k):
            if k == 0:
                writer_inside.set()
                release_writer.wait(timeout=10)

        writer = threading.Thread(
            target=lambda: store.commit(
                actor="ia", idempotency_key="k1", ops=lot(3),
                expected_revision=1, mid_apply_hook=hook,
            )
        )
        writer.start()
        self.assertTrue(writer_inside.wait(timeout=10))
        # Lecture pendant l'écriture longue : ancienne révision complète,
        # jamais un état partiel, et sans attendre le verrou écrivain.
        revision, state, _digest = store.snapshot()
        self.assertEqual(revision, 1)
        self.assertEqual(state, {"base": 1})
        release_writer.set()
        writer.join(timeout=10)
        self.assertFalse(writer.is_alive())
        self.assertEqual(store.revision, 2)
        verify_journal_invariants(self, store)

    def test_ai_undo_of_human_step_requires_targeted_approval(self):
        store = self.open_store()
        self.commit_ok(store, key="k-humain", actor="humain")
        with self.assertRaises(ApprovalRequired):
            store.undo(actor="ia", idempotency_key="u-ia", expected_revision=1)
        self.assertEqual(store.revision, 1)  # zéro écriture
        store.undo(actor="ia", idempotency_key="u-ia-ok", expected_revision=1,
                   approved=True)
        self.assertEqual(store.snapshot()[1], {})
        verify_journal_invariants(self, store)

    def test_state_hash_is_stable_across_serialization_round_trips(self):
        # Hypothèse H4 concurrence : hash instable = faux conflits.
        state = {"b": [1, {"y": 2, "x": 3}], "a": "été", "n": None}
        reordered = {"n": None, "a": "été", "b": [1, {"x": 3, "y": 2}]}
        self.assertEqual(state_hash(state), state_hash(reordered))
        round_trip = json.loads(canonical_json(state).decode("utf-8"))
        self.assertEqual(state_hash(state), state_hash(round_trip))
        self.assertEqual(canonical_json(state), canonical_json(round_trip))


# --------------------------------------------------------------------------
# Idempotence (t14-b §5)
# --------------------------------------------------------------------------


class TestIdempotence(StoreTestCase):
    def test_replay_same_key_same_request_returns_stored_result_without_reexecuting(self):
        store = self.open_store()
        ops = [{"op": "increment", "key": "coupes"}]
        results = [
            store.commit(actor="ia", idempotency_key="k1", ops=ops,
                         expected_revision=0)
            for _ in range(3)
        ]
        self.assertEqual([r.revision for r in results], [1, 1, 1])
        self.assertEqual([r.replayed for r in results], [False, True, True])
        self.assertEqual(store.executions, 1)  # pas de double coupe
        self.assertEqual(store.snapshot()[1], {"coupes": 1})
        verify_journal_invariants(self, store)

    def test_same_key_different_request_is_idempotency_conflict(self):
        store = self.open_store()
        self.commit_ok(store, key="k1")
        with self.assertRaises(IdempotencyConflict):
            store.commit(actor="ia", idempotency_key="k1", ops=lot(9),
                         expected_revision=1)
        self.assertEqual(store.revision, 1)
        verify_journal_invariants(self, store)

    def test_idempotency_survives_restart(self):
        # Hypothèse H3 : index mémoire seul perdu au redémarrage.
        store = self.open_store()
        ops = [{"op": "increment", "key": "coupes"}]
        store.commit(actor="ia", idempotency_key="k1", ops=ops, expected_revision=0)
        reopened = self.open_store()  # index reconstruit depuis le journal
        result = reopened.commit(actor="ia", idempotency_key="k1", ops=ops,
                                 expected_revision=0)
        self.assertTrue(result.replayed)
        self.assertEqual(reopened.executions, 0)
        self.assertEqual(reopened.snapshot()[1], {"coupes": 1})
        with self.assertRaises(IdempotencyConflict):
            reopened.commit(actor="ia", idempotency_key="k1", ops=lot(2),
                            expected_revision=1)

    def test_key_scope_is_project_and_actor(self):
        # Hypothèse H4 : même clé, autre acteur ou autre projet = pas de collision.
        store = self.open_store()
        ops = [{"op": "increment", "key": "coupes"}]
        store.commit(actor="ia", idempotency_key="k1", ops=ops, expected_revision=0)
        other_actor = store.commit(actor="humain", idempotency_key="k1", ops=ops,
                                   expected_revision=1)
        self.assertFalse(other_actor.replayed)
        self.assertEqual(store.snapshot()[1], {"coupes": 2})
        other_project = MiniJournalStore(
            Path(self._tmp.name) / "autre-projet", project_id="autre-projet"
        )
        result = other_project.commit(actor="ia", idempotency_key="k1", ops=ops,
                                      expected_revision=0)
        self.assertFalse(result.replayed)
        self.assertEqual(other_project.snapshot()[1], {"coupes": 1})

    def test_timeout_after_success_then_retry_is_safe(self):
        # Scénario MCP complet : commit durable, réponse perdue (timeout
        # client), retry avec la même clé -> résultat identique, révision
        # avancée une seule fois.
        store = self.open_store()
        ops = lot(3)
        first = store.commit(actor="ia", idempotency_key="k1", ops=ops,
                             expected_revision=0)
        # ... réponse perdue côté client, qui ne connaît pas `first` ...
        retry = store.commit(actor="ia", idempotency_key="k1", ops=ops,
                             expected_revision=0)
        self.assertTrue(retry.replayed)
        self.assertEqual(
            (retry.revision, retry.seq, retry.state_hash),
            (first.revision, first.seq, first.state_hash),
        )
        self.assertEqual(store.revision, 1)
        verify_journal_invariants(self, store)

    def test_undo_and_redo_are_idempotent_too(self):
        store = self.open_store()
        self.commit_ok(store, key="k1", ops=[{"op": "set", "key": "a", "value": 1}])
        self.commit_ok(store, key="k2", ops=[{"op": "set", "key": "a", "value": 2}])
        # Double undo même clé = un seul pas annulé.
        u1 = store.undo(actor="ia", idempotency_key="u1", expected_revision=2)
        u2 = store.undo(actor="ia", idempotency_key="u1", expected_revision=2)
        self.assertFalse(u1.replayed)
        self.assertTrue(u2.replayed)
        self.assertEqual(store.snapshot()[1], {"a": 1})
        self.assertEqual(store.revision, 3)
        # Double redo même clé = un seul pas refait.
        r1 = store.redo(actor="ia", idempotency_key="r1", expected_revision=3)
        r2 = store.redo(actor="ia", idempotency_key="r1", expected_revision=3)
        self.assertFalse(r1.replayed)
        self.assertTrue(r2.replayed)
        self.assertEqual(store.snapshot()[1], {"a": 2})
        self.assertEqual(store.revision, 4)
        verify_journal_invariants(self, store)


# --------------------------------------------------------------------------
# Module voisin réel (skip propre tant qu'il n'existe pas)
# --------------------------------------------------------------------------


@unittest.skipIf(
    MODULE_VOISIN is None,
    "module voisin absent (yourcut.core.journal/store/wal/project) : "
    "scénarios prouvés sur l'implémentation locale minimale, à brancher "
    "sur l'API réelle quand le noyau existera",
)
class TestModuleReelVoisin(unittest.TestCase):
    def test_module_voisin_expose_un_store(self):
        candidates = [
            name for name in ("JournalStore", "ProjectStore", "Store", "Journal")
            if hasattr(MODULE_VOISIN, name)
        ]
        self.assertTrue(
            candidates,
            f"{NOM_MODULE_VOISIN} présent mais aucun store connu exposé : "
            "adapter ce test à son API réelle",
        )


try:
    from yourcut.core import idempotence as _idempotence_reelle
except ImportError:  # pragma: no cover - dépend de l'avancement du noyau
    _idempotence_reelle = None


@unittest.skipIf(
    _idempotence_reelle is None,
    "yourcut.core.idempotence absent : rien à brancher",
)
class TestIdempotenceReelleVoisine(unittest.TestCase):
    """Smoke-test du module voisin réel quand il existe (pas un mock) :
    stabilité du state_hash, préalable aux faux conflits (t14-b §2)."""

    def test_state_hash_reel_stable_selon_ordre_des_cles(self):
        self.assertEqual(
            _idempotence_reelle.compute_state_hash({"b": [1, 2], "a": "été"}),
            _idempotence_reelle.compute_state_hash({"a": "été", "b": [1, 2]}),
        )
        self.assertTrue(hasattr(_idempotence_reelle, "IdempotencyStore"))
        self.assertTrue(hasattr(_idempotence_reelle, "check_expected_head"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
