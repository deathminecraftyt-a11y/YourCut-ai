"""Prototype — contrat journal undo rejouable (logique pure, non câblé).

Simule le contrat du journal noyau IA (vague 3) avant branchement
produit : journal append-only à entrées hash chaînées, undo/redo
déterministes eux-mêmes journalisés, rejeu depuis snapshot donnant le
même hash d'état que le rejeu complet, refus fail-closed des entrées
altérées / ordre cassé / secrets, et compaction qui remplace les
payloads par une ancre d'audit (stubs + racine Merkle) sans perdre la
vérifiabilité ni la capacité d'undo à travers la coupure.

Aucun import produit, aucune E/S, aucune horloge murale ni aléa : la
même séquence d'opérations produit des entrées bit à bit identiques
(horloge logique = ``seq``). L'état simulé est une timeline minimale
(clips) ; le contrat porte sur le journal, pas sur le modèle produit.

Contrat simulé :

1. **Chaîne de hash** : chaque entrée porte ``prev_entry_hash`` et
   ``entry_hash = sha256(JSON canonique de l'entrée sans son hash)``.
   JSON canonique = clés triées, séparateurs fixes, UTF-8 ; les
   flottants sont refusés (non canoniques : NaN, -0.0, arrondis).
   ``seq`` contigu à partir de 1, premier ``prev`` = hash genesis
   séparé par domaine.
2. **Undo/redo journalisés** : ``apply`` pousse son ``seq`` sur la
   pile undo et vide la pile redo (la branche redo invalidée reste
   dans le journal pour l'audit, mais un redo ultérieur est refusé).
   ``undo``/``redo`` sont des entrées append-only ciblant le sommet
   de pile uniquement (sinon refus), portant les opérations inverses
   / directes exactes de la cible ; le rejeu les recroise avec
   l'entrée cible, donc un undo forgé même avec hash recalculé est
   refusé. Chaque entrée porte ``pre_state_hash`` /
   ``post_state_hash`` recroisés au rejeu.
3. **Snapshot** : état + piles + opérations des entrées encore
   undo/redo-ables + ``head_hash``, le tout hashé. Rejeu
   snapshot + suffixe == rejeu complet (état, hash d'état, head).
   Snapshot altéré (état, piles, hash) : refus.
4. **Compaction sans perte d'audit** : l'ancre conserve pour chaque
   entrée compactée un stub d'audit (``seq``, ``kind``, acteur,
   ``plan_id``/``plan_hash``, ``entry_hash``, ``prev_entry_hash``,
   hash d'état avant/après), une racine Merkle sur le contenu
   complet des stubs, l'état à la coupure et les opérations des seules
   entrées encore undo/redo-ables. La chaîne des stubs, la
   continuité des hash d'état et la racine Merkle sont revérifiées ;
   un stub altéré est refusé. Rejeu ancre + suffixe == rejeu complet,
   undo à travers la coupure compris.
5. **Aucun secret journalisé** : scan récursif des clés
   (``token``, ``secret``, ``password``, ``api_key``,
   ``credential``, ``authorization``, ``idempotency_key`` brute…)
   et de motifs de valeurs connus (``Bearer …``, ``sk-…``,
   ``ghp_…``, clé privée PEM, ``AKIA…``), à l'écriture et au rejeu.
   Les empreintes ``*_hash`` restent admises. Les refus ne rééchoent
   jamais la valeur fournie.
6. **Concurrence (simulée)** : append en compare-and-swap sur
   ``expected_head`` — deux écrivains partis du même head, le second
   est refusé ``head_conflict`` et doit relire ; un verrou interne
   sérialise les threads d'un même processus. Un suffixe divergent
   (fork) rejoué sur un snapshot étranger est refusé
   ``chain_broken``. Le WAL produit réel (fsync, multi-processus,
   crash en cours d'écriture) est hors périmètre : non vérifié.
7. **Approbation plan+hash** : chaque ``apply`` exige ``plan_id`` et
   ``plan_hash`` au format ``sha256:<64 hex>`` ; ``undo``/``redo``
   recopient ceux de leur cible (audit : quel plan approuvé est
   défait/refait). La vérification d'approbation elle-même est hors
   périmètre (prototypes approval_*).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from dataclasses import dataclass, field

JOURNAL_V = 1
GENESIS_HASH = "sha256:" + hashlib.sha256(
    b"yourcut.journal_undo_sim.genesis.v1").hexdigest()
MAX_OPS_PER_ENTRY = 1000
MAX_DEPTH = 32
MAX_TIME_MS = 7 * 24 * 3600 * 1000
MAX_TRACK = 63
MAX_LABEL = 200

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

_SECRET_KEY_PARTS = (
    "token", "secret", "password", "passwd", "api_key", "apikey",
    "credential", "authorization", "approval_key", "private_key",
    "idempotency_key", "session_key", "access_key", "proof",
)
_SECRET_VALUE_RES = tuple(re.compile(p) for p in (
    r"(?i)\bBearer\s+\S+",
    r"\bsk-[A-Za-z0-9_-]{16,}",
    r"\bghp_[A-Za-z0-9]{16,}",
    r"\bgithub_pat_\S+",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"\bAKIA[0-9A-Z]{16}\b",
))

_ENTRY_KEYS = {
    "journal_v", "seq", "kind", "actor_id", "plan_id", "plan_hash",
    "operations", "inverse_operations", "target_seq",
    "pre_state_hash", "post_state_hash", "prev_entry_hash",
    "entry_hash",
}
_KINDS = ("apply", "undo", "redo")

_OP_PARAMS = {
    "clip.add": ({"clip_id", "start_ms", "duration_ms", "track"},
                 {"clip_id", "start_ms", "duration_ms", "track", "label"}),
    "clip.remove": ({"clip_id"}, {"clip_id"}),
    "clip.trim": ({"clip_id", "start_ms", "duration_ms"},
                  {"clip_id", "start_ms", "duration_ms"}),
    "clip.move": ({"clip_id", "start_ms", "track"},
                  {"clip_id", "start_ms", "track"}),
}


class JournalRefusal(Exception):
    """Refus fail-closed ; ``code`` stable, jamais de valeur rééchoée."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(code + (f": {detail}" if detail else ""))


# ---------------------------------------------------------------- canonique

def _check_canonical(obj, depth=0):
    if depth > MAX_DEPTH:
        raise JournalRefusal("too_deep")
    if obj is None or isinstance(obj, (str, bool)):
        return
    if isinstance(obj, int):
        return
    if isinstance(obj, float):
        raise JournalRefusal("non_canonical_value", "float refused")
    if isinstance(obj, list):
        for item in obj:
            _check_canonical(item, depth + 1)
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            if not isinstance(key, str):
                raise JournalRefusal("non_canonical_value", "non-str key")
            _check_canonical(value, depth + 1)
        return
    raise JournalRefusal("non_canonical_value", type(obj).__name__)


def canonical_bytes(obj) -> bytes:
    _check_canonical(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def hash_obj(obj) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(obj)).hexdigest()


def compute_entry_hash(entry_without_hash: dict) -> str:
    return hash_obj(entry_without_hash)


# ---------------------------------------------------------------- secrets

def _scan_secrets(obj, depth=0):
    if depth > MAX_DEPTH:
        raise JournalRefusal("too_deep")
    if isinstance(obj, str):
        for pattern in _SECRET_VALUE_RES:
            if pattern.search(obj):
                raise JournalRefusal("secret_in_journal")
        return
    if isinstance(obj, list):
        for item in obj:
            _scan_secrets(item, depth + 1)
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            lowered = key.lower()
            if not lowered.endswith("_hash") and any(
                    part in lowered for part in _SECRET_KEY_PARTS):
                raise JournalRefusal("secret_in_journal")
            _scan_secrets(value, depth + 1)


# ---------------------------------------------------------------- état / ops

def empty_state() -> dict:
    return {"clips": {}}


def state_hash(state: dict) -> str:
    return hash_obj(state)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_id(value, what):
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise JournalRefusal("invalid_id", what)
    return value


def _check_time(value, what, minimum):
    if not _is_int(value) or not minimum <= value <= MAX_TIME_MS:
        raise JournalRefusal("invalid_operation", what)
    return value


def _validate_op(op) -> dict:
    if not isinstance(op, dict) or set(op) != {"op", "params"}:
        raise JournalRefusal("invalid_operation", "shape")
    name, params = op["op"], op["params"]
    if name not in _OP_PARAMS or not isinstance(params, dict):
        raise JournalRefusal("invalid_operation", "unknown op")
    required, allowed = _OP_PARAMS[name]
    if not required <= set(params) <= allowed:
        raise JournalRefusal("invalid_operation", "params")
    out = {"clip_id": _check_id(params["clip_id"], "clip_id")}
    if "start_ms" in params:
        out["start_ms"] = _check_time(params["start_ms"], "start_ms", 0)
    if "duration_ms" in params:
        out["duration_ms"] = _check_time(params["duration_ms"],
                                         "duration_ms", 1)
    if "track" in params:
        track = params["track"]
        if not _is_int(track) or not 0 <= track <= MAX_TRACK:
            raise JournalRefusal("invalid_operation", "track")
        out["track"] = track
    if name == "clip.add":
        label = params.get("label", "")
        if (not isinstance(label, str) or len(label) > MAX_LABEL
                or any(ord(c) < 0x20 for c in label)):
            raise JournalRefusal("invalid_operation", "label")
        out["label"] = label
    return {"op": name, "params": out}


def validate_operations(operations) -> list:
    if (not isinstance(operations, list)
            or not 1 <= len(operations) <= MAX_OPS_PER_ENTRY):
        raise JournalRefusal("invalid_operation", "count")
    _scan_secrets(operations)
    return [_validate_op(op) for op in operations]


def _apply_ops(state: dict, operations: list):
    """Applique des ops validées ; retourne (nouvel état, inverses)."""
    clips = copy.deepcopy(state["clips"])
    inverses = []
    for op in operations:
        name, p = op["op"], op["params"]
        clip_id = p["clip_id"]
        if name == "clip.add":
            if clip_id in clips:
                raise JournalRefusal("invalid_operation", "duplicate clip")
            clips[clip_id] = {
                "start_ms": p["start_ms"], "duration_ms": p["duration_ms"],
                "track": p["track"], "label": p["label"],
            }
            inverses.append({"op": "clip.remove",
                             "params": {"clip_id": clip_id}})
        elif name == "clip.remove":
            old = clips.pop(clip_id, None)
            if old is None:
                raise JournalRefusal("invalid_operation", "unknown clip")
            inverses.append({"op": "clip.add",
                             "params": {"clip_id": clip_id, **old}})
        elif name == "clip.trim":
            old = clips.get(clip_id)
            if old is None:
                raise JournalRefusal("invalid_operation", "unknown clip")
            inverses.append({"op": "clip.trim", "params": {
                "clip_id": clip_id, "start_ms": old["start_ms"],
                "duration_ms": old["duration_ms"]}})
            old["start_ms"], old["duration_ms"] = (
                p["start_ms"], p["duration_ms"])
        elif name == "clip.move":
            old = clips.get(clip_id)
            if old is None:
                raise JournalRefusal("invalid_operation", "unknown clip")
            inverses.append({"op": "clip.move", "params": {
                "clip_id": clip_id, "start_ms": old["start_ms"],
                "track": old["track"]}})
            old["start_ms"], old["track"] = p["start_ms"], p["track"]
    inverses.reverse()
    return {"clips": clips}, inverses


def _validate_state(state):
    if not isinstance(state, dict) or set(state) != {"clips"} \
            or not isinstance(state["clips"], dict):
        raise JournalRefusal("malformed_state")
    for clip_id, clip in state["clips"].items():
        _check_id(clip_id, "clip_id")
        if not isinstance(clip, dict) or set(clip) != {
                "start_ms", "duration_ms", "track", "label"}:
            raise JournalRefusal("malformed_state")
        _validate_op({"op": "clip.add",
                      "params": {"clip_id": clip_id, **clip}})
    return copy.deepcopy(state)


# ---------------------------------------------------------------- rejeu

@dataclass
class _Cursor:
    state: dict = field(default_factory=empty_state)
    seq: int = 0
    head_hash: str = GENESIS_HASH
    undo_stack: list = field(default_factory=list)
    redo_stack: list = field(default_factory=list)


@dataclass(frozen=True)
class ReplayResult:
    state: dict
    state_hash: str
    head_hash: str
    seq: int
    undo_stack: tuple
    redo_stack: tuple


def _check_hash_field(value, what):
    if not isinstance(value, str) or not _HASH_RE.match(value):
        raise JournalRefusal("malformed_entry", what)
    return value


def _replay_one(cursor: _Cursor, lookup: dict, entry) -> None:
    """Valide et applique une entrée ; mute cursor/lookup si acceptée."""
    if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS:
        raise JournalRefusal("malformed_entry", "keys")
    _scan_secrets(entry)
    if entry["journal_v"] != JOURNAL_V or not _is_int(entry["journal_v"]):
        raise JournalRefusal("malformed_entry", "journal_v")
    seq = entry["seq"]
    if not _is_int(seq):
        raise JournalRefusal("malformed_entry", "seq")
    if seq != cursor.seq + 1:
        raise JournalRefusal(
            "seq_gap" if seq > cursor.seq + 1 else "seq_out_of_order")
    if entry["prev_entry_hash"] != cursor.head_hash:
        raise JournalRefusal("chain_broken")
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    if compute_entry_hash(body) != entry["entry_hash"]:
        raise JournalRefusal("entry_hash_mismatch")
    kind = entry["kind"]
    if kind not in _KINDS:
        raise JournalRefusal("malformed_entry", "kind")
    _check_id(entry["actor_id"], "actor_id")
    _check_id(entry["plan_id"], "plan_id")
    _check_hash_field(entry["plan_hash"], "plan_hash")
    _check_hash_field(entry["pre_state_hash"], "pre_state_hash")
    _check_hash_field(entry["post_state_hash"], "post_state_hash")
    if entry["pre_state_hash"] != state_hash(cursor.state):
        raise JournalRefusal("state_hash_mismatch", "pre")
    operations = validate_operations(entry["operations"])
    inverse = validate_operations(entry["inverse_operations"])
    if operations != entry["operations"] or inverse != entry["inverse_operations"]:
        raise JournalRefusal("malformed_entry", "non-normalized operations")

    if kind == "apply":
        if entry["target_seq"] is not None:
            raise JournalRefusal("malformed_entry", "target_seq")
        new_state, computed_inverse = _apply_ops(cursor.state, operations)
        if computed_inverse != inverse:
            raise JournalRefusal("inverse_mismatch")
        if state_hash(new_state) != entry["post_state_hash"]:
            raise JournalRefusal("state_hash_mismatch", "post")
        cursor.state = new_state
        cursor.undo_stack.append(seq)
        cursor.redo_stack.clear()
        lookup[seq] = {
            "operations": operations, "inverse_operations": inverse,
            "plan_id": entry["plan_id"], "plan_hash": entry["plan_hash"],
        }
    else:
        stack = cursor.undo_stack if kind == "undo" else cursor.redo_stack
        if not stack:
            raise JournalRefusal(f"nothing_to_{kind}")
        target = entry["target_seq"]
        if not _is_int(target) or target != stack[-1]:
            raise JournalRefusal(f"{kind}_out_of_order")
        known = lookup.get(target)
        if known is None:
            raise JournalRefusal("unknown_target")
        expected_ops = (known["inverse_operations"] if kind == "undo"
                        else known["operations"])
        expected_inverse = (known["operations"] if kind == "undo"
                            else known["inverse_operations"])
        if operations != expected_ops or inverse != expected_inverse:
            raise JournalRefusal(f"{kind}_ops_mismatch")
        if (entry["plan_id"] != known["plan_id"]
                or entry["plan_hash"] != known["plan_hash"]):
            raise JournalRefusal("plan_mismatch")
        new_state, _ = _apply_ops(cursor.state, operations)
        if state_hash(new_state) != entry["post_state_hash"]:
            raise JournalRefusal("state_hash_mismatch", "post")
        cursor.state = new_state
        stack.pop()
        (cursor.redo_stack if kind == "undo"
         else cursor.undo_stack).append(target)
    cursor.seq = seq
    cursor.head_hash = entry["entry_hash"]


def _result(cursor: _Cursor) -> ReplayResult:
    return ReplayResult(
        state=copy.deepcopy(cursor.state),
        state_hash=state_hash(cursor.state),
        head_hash=cursor.head_hash, seq=cursor.seq,
        undo_stack=tuple(cursor.undo_stack),
        redo_stack=tuple(cursor.redo_stack))


def _undoable_payload(cursor: _Cursor, lookup: dict) -> dict:
    return {str(seq): copy.deepcopy(lookup[seq])
            for seq in cursor.undo_stack + cursor.redo_stack}


def _cursor_from_payload(payload: dict, *, seq_key: str,
                         hash_key: str, refusal: str):
    """Reconstruit (cursor, lookup) depuis un snapshot ou une ancre."""
    body = {k: v for k, v in payload.items() if k != hash_key}
    if hash_obj(body) != payload.get(hash_key):
        raise JournalRefusal(refusal, "hash")
    _scan_secrets(payload)
    seq = payload.get(seq_key)
    if not _is_int(seq) or seq < 0:
        raise JournalRefusal(refusal, "seq")
    _check_hash_field(payload.get("head_hash"), "head_hash")
    _check_hash_field(payload.get("state_hash"), "state_hash")
    state = _validate_state(payload.get("state"))
    if state_hash(state) != payload["state_hash"]:
        raise JournalRefusal(refusal, "state_hash")
    stacks = []
    for name in ("undo_stack", "redo_stack"):
        stack = payload.get(name)
        if (not isinstance(stack, list)
                or any(not _is_int(s) or not 1 <= s <= seq for s in stack)
                or len(set(stack)) != len(stack)):
            raise JournalRefusal(refusal, name)
        stacks.append(list(stack))
    if set(stacks[0]) & set(stacks[1]):
        raise JournalRefusal(refusal, "stacks overlap")
    undoable = payload.get("undoable")
    if not isinstance(undoable, dict) or set(undoable) != {
            str(s) for s in stacks[0] + stacks[1]}:
        raise JournalRefusal(refusal, "undoable keys")
    lookup = {}
    for key, item in undoable.items():
        if not isinstance(item, dict) or set(item) != {
                "operations", "inverse_operations", "plan_id", "plan_hash"}:
            raise JournalRefusal(refusal, "undoable shape")
        _check_id(item["plan_id"], "plan_id")
        _check_hash_field(item["plan_hash"], "plan_hash")
        lookup[int(key)] = {
            "operations": validate_operations(item["operations"]),
            "inverse_operations": validate_operations(
                item["inverse_operations"]),
            "plan_id": item["plan_id"], "plan_hash": item["plan_hash"],
        }
    cursor = _Cursor(state=state, seq=seq, head_hash=payload["head_hash"],
                     undo_stack=stacks[0], redo_stack=stacks[1])
    return cursor, lookup


def make_snapshot(cursor: _Cursor, lookup: dict) -> dict:
    snap = {
        "snapshot_v": 1, "seq": cursor.seq, "head_hash": cursor.head_hash,
        "state": copy.deepcopy(cursor.state),
        "state_hash": state_hash(cursor.state),
        "undo_stack": list(cursor.undo_stack),
        "redo_stack": list(cursor.redo_stack),
        "undoable": _undoable_payload(cursor, lookup),
    }
    snap["snapshot_hash"] = hash_obj(snap)
    return snap


def replay(entries, snapshot=None) -> ReplayResult:
    """Rejoue ``entries`` (depuis genesis ou depuis ``snapshot``)."""
    if not isinstance(entries, list):
        raise JournalRefusal("malformed_entry", "entries not a list")
    if snapshot is None:
        cursor, lookup = _Cursor(), {}
    else:
        if not isinstance(snapshot, dict) \
                or snapshot.get("snapshot_v") != 1 \
                or set(snapshot) != {
                    "snapshot_v", "seq", "head_hash", "state",
                    "state_hash", "undo_stack", "redo_stack",
                    "undoable", "snapshot_hash"}:
            raise JournalRefusal("malformed_snapshot", "version/keys")
        cursor, lookup = _cursor_from_payload(
            snapshot, seq_key="seq", hash_key="snapshot_hash",
            refusal="malformed_snapshot")
    for entry in entries:
        _replay_one(cursor, lookup, entry)
    return _result(cursor)


def verify_chain(entries) -> str:
    """Rejeu complet ; retourne le head_hash si la chaîne est valide."""
    return replay(entries).head_hash


# ---------------------------------------------------------------- compaction

def _merkle_root(stubs: list) -> str:
    """Racine Merkle sur le contenu complet des stubs d'audit.

    Lier le stub entier (pas seulement ``entry_hash``) fait qu'une
    altération d'acteur/plan/hash d'état dans un stub casse la
    racine, même si ``anchor_hash`` est recalculé.
    """
    if not stubs:
        return GENESIS_HASH
    level = [hashlib.sha256(canonical_bytes(stub)).digest()
             for stub in stubs]
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [hashlib.sha256(level[i] + level[i + 1]).digest()
                 for i in range(0, len(level), 2)]
    return "sha256:" + level[0].hex()


def compact(entries, up_to_seq: int):
    """Compacte ``entries[:up_to_seq]`` en ancre d'audit.

    Retourne ``(anchor, suffix)``. Le préfixe est intégralement
    revérifié (chaîne + rejeu) avant compaction : on ne compacte
    jamais un journal invalide.
    """
    if not isinstance(entries, list) or not _is_int(up_to_seq) \
            or not 1 <= up_to_seq <= len(entries):
        raise JournalRefusal("invalid_compaction_cut")
    cursor, lookup = _Cursor(), {}
    for entry in entries[:up_to_seq]:
        _replay_one(cursor, lookup, entry)
    stubs = [{
        "seq": e["seq"], "kind": e["kind"], "actor_id": e["actor_id"],
        "plan_id": e["plan_id"], "plan_hash": e["plan_hash"],
        "target_seq": e["target_seq"], "entry_hash": e["entry_hash"],
        "prev_entry_hash": e["prev_entry_hash"],
        "pre_state_hash": e["pre_state_hash"],
        "post_state_hash": e["post_state_hash"],
    } for e in entries[:up_to_seq]]
    anchor = {
        "anchor_v": 1, "up_to_seq": up_to_seq,
        "head_hash": cursor.head_hash,
        "state": copy.deepcopy(cursor.state),
        "state_hash": state_hash(cursor.state),
        "undo_stack": list(cursor.undo_stack),
        "redo_stack": list(cursor.redo_stack),
        "undoable": _undoable_payload(cursor, lookup),
        "audit_stubs": stubs,
        "merkle_root": _merkle_root(stubs),
    }
    anchor["anchor_hash"] = hash_obj(anchor)
    return anchor, copy.deepcopy(entries[up_to_seq:])


def _verify_anchor(anchor):
    if not isinstance(anchor, dict) or anchor.get("anchor_v") != 1 \
            or set(anchor) != {
                "anchor_v", "up_to_seq", "head_hash", "state",
                "state_hash", "undo_stack", "redo_stack", "undoable",
                "audit_stubs", "merkle_root", "anchor_hash"}:
        raise JournalRefusal("malformed_anchor", "version/keys")
    cursor, lookup = _cursor_from_payload(
        anchor, seq_key="up_to_seq", hash_key="anchor_hash",
        refusal="malformed_anchor")
    stubs = anchor.get("audit_stubs")
    if not isinstance(stubs, list) or len(stubs) != anchor["up_to_seq"]:
        raise JournalRefusal("malformed_anchor", "stubs count")
    prev_hash, prev_post = GENESIS_HASH, state_hash(empty_state())
    for index, stub in enumerate(stubs, start=1):
        if not isinstance(stub, dict) or set(stub) != {
                "seq", "kind", "actor_id", "plan_id", "plan_hash",
                "target_seq", "entry_hash", "prev_entry_hash",
                "pre_state_hash", "post_state_hash"}:
            raise JournalRefusal("malformed_anchor", "stub shape")
        if stub["seq"] != index or stub["kind"] not in _KINDS:
            raise JournalRefusal("malformed_anchor", "stub seq/kind")
        _check_id(stub["actor_id"], "actor_id")
        _check_id(stub["plan_id"], "plan_id")
        for key in ("plan_hash", "entry_hash", "prev_entry_hash",
                    "pre_state_hash", "post_state_hash"):
            _check_hash_field(stub[key], key)
        if stub["prev_entry_hash"] != prev_hash:
            raise JournalRefusal("anchor_chain_broken")
        if stub["pre_state_hash"] != prev_post:
            raise JournalRefusal("anchor_state_discontinuity")
        prev_hash, prev_post = stub["entry_hash"], stub["post_state_hash"]
    if prev_hash != anchor["head_hash"] or prev_post != anchor["state_hash"]:
        raise JournalRefusal("malformed_anchor", "head/state mismatch")
    if _merkle_root(stubs) != anchor.get("merkle_root"):
        raise JournalRefusal("merkle_mismatch")
    return cursor, lookup


def replay_compacted(anchor, suffix) -> ReplayResult:
    """Vérifie l'ancre puis rejoue le suffixe ; == rejeu complet."""
    if not isinstance(suffix, list):
        raise JournalRefusal("malformed_entry", "suffix not a list")
    cursor, lookup = _verify_anchor(anchor)
    for entry in suffix:
        _replay_one(cursor, lookup, entry)
    return _result(cursor)


# ---------------------------------------------------------------- journal

class Journal:
    """Journal append-only en mémoire (prototype, aucune E/S)."""

    def __init__(self):
        self._entries: list = []
        self._cursor = _Cursor()
        self._lookup: dict = {}
        self._lock = threading.Lock()

    @classmethod
    def from_entries(cls, entries) -> "Journal":
        journal = cls()
        if not isinstance(entries, list):
            raise JournalRefusal("malformed_entry", "entries not a list")
        for entry in entries:
            _replay_one(journal._cursor, journal._lookup, entry)
        journal._entries = copy.deepcopy(entries)
        return journal

    @property
    def seq(self) -> int:
        return self._cursor.seq

    @property
    def head_hash(self) -> str:
        return self._cursor.head_hash

    @property
    def state(self) -> dict:
        return copy.deepcopy(self._cursor.state)

    @property
    def state_hash(self) -> str:
        return state_hash(self._cursor.state)

    @property
    def undo_stack(self) -> tuple:
        return tuple(self._cursor.undo_stack)

    @property
    def redo_stack(self) -> tuple:
        return tuple(self._cursor.redo_stack)

    def export_entries(self) -> list:
        return copy.deepcopy(self._entries)

    def snapshot(self) -> dict:
        with self._lock:
            return make_snapshot(self._cursor, self._lookup)

    def _append(self, *, kind, actor_id, plan_id, plan_hash, operations,
                inverse_operations, target_seq, expected_head) -> dict:
        # Appelé sous verrou. Le candidat est validé par le même chemin
        # que le rejeu (sur copies) avant commit : écriture et relecture
        # ne peuvent pas diverger.
        if expected_head is not None and expected_head != self.head_hash:
            raise JournalRefusal("head_conflict")
        new_state, _ = _apply_ops(self._cursor.state, operations)
        entry = {
            "journal_v": JOURNAL_V, "seq": self._cursor.seq + 1,
            "kind": kind, "actor_id": actor_id, "plan_id": plan_id,
            "plan_hash": plan_hash, "operations": operations,
            "inverse_operations": inverse_operations,
            "target_seq": target_seq,
            "pre_state_hash": state_hash(self._cursor.state),
            "post_state_hash": state_hash(new_state),
            "prev_entry_hash": self.head_hash,
        }
        entry["entry_hash"] = compute_entry_hash(entry)
        cursor = copy.deepcopy(self._cursor)
        lookup = copy.deepcopy(self._lookup)
        _replay_one(cursor, lookup, entry)
        self._cursor, self._lookup = cursor, lookup
        self._entries.append(entry)
        return copy.deepcopy(entry)

    def append_apply(self, *, actor_id, plan_id, plan_hash, operations,
                     expected_head=None) -> dict:
        _check_id(actor_id, "actor_id")
        _check_id(plan_id, "plan_id")
        _check_hash_field(plan_hash, "plan_hash")
        normalized = validate_operations(operations)
        with self._lock:
            _, inverse = _apply_ops(self._cursor.state, normalized)
            return self._append(
                kind="apply", actor_id=actor_id, plan_id=plan_id,
                plan_hash=plan_hash, operations=normalized,
                inverse_operations=inverse, target_seq=None,
                expected_head=expected_head)

    def _undo_redo(self, kind, actor_id, expected_head) -> dict:
        _check_id(actor_id, "actor_id")
        with self._lock:
            if expected_head is not None \
                    and expected_head != self.head_hash:
                raise JournalRefusal("head_conflict")
            stack = (self._cursor.undo_stack if kind == "undo"
                     else self._cursor.redo_stack)
            if not stack:
                raise JournalRefusal(f"nothing_to_{kind}")
            target = stack[-1]
            known = self._lookup[target]
            operations = copy.deepcopy(
                known["inverse_operations"] if kind == "undo"
                else known["operations"])
            inverse = copy.deepcopy(
                known["operations"] if kind == "undo"
                else known["inverse_operations"])
            return self._append(
                kind=kind, actor_id=actor_id, plan_id=known["plan_id"],
                plan_hash=known["plan_hash"], operations=operations,
                inverse_operations=inverse, target_seq=target,
                expected_head=expected_head)

    def undo(self, *, actor_id, expected_head=None) -> dict:
        return self._undo_redo("undo", actor_id, expected_head)

    def redo(self, *, actor_id, expected_head=None) -> dict:
        return self._undo_redo("redo", actor_id, expected_head)
