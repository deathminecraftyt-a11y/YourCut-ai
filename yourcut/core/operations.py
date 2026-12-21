"""Lots atomiques typés et undo/redo branchant (YourCut, tâche 23 / t14-a).

Périmètre : le noyau en mémoire. Un lot approuvé est appliqué entièrement
ou pas du tout, et forme exactement un pas d'undo. Le journal durable,
l'approbation liée au plan et l'idempotence MCP (t14-a §4-§8) vivent dans
des modules séparés ; ce module fournit la sémantique qu'ils journaliseront.

Garanties :
- Catalogue fermé (liste blanche) : seules les opérations documentaires
  typées de ``CATALOG`` existent. Export, publication, shell, script libre,
  suppression de média source et purge d'historique (``history.clear``…)
  sont refusés avant toute mutation, où qu'ils soient dans le lot.
- Atomicité : validation complète du lot d'abord, application sur une copie
  de travail, validation de l'état final, puis commit d'un seul nœud.
  Sur échec sémantique ou panic simulé (exception inattendue d'un handler),
  le snapshot pré-lot est restauré : état, head, révision et graphe sont
  identiques à avant le lot.
- Undo/redo branchant : l'historique est un graphe d'états. Undo déplace
  ``head`` sans rien effacer ; une nouvelle édition après undo crée une
  branche sœur, l'ancien futur reste atteignable (``goto``/``redo`` ciblé).
  Un redo ambigu (plusieurs enfants, aucune branche désignée) est refusé
  plutôt que deviné (t14-a §7.1).
- ``state_id`` jamais réutilisé, ``revision`` monotone à chaque transition.

L'état documentaire est un dict JSON-sérialisable :
``{"clips": {...}, "captions": {...}, "effects": {...}}``.
Chaque clip porte ``source_in_ms`` (point d'entrée dans le média
source, tâche 8b) : ``clip.add``/``clip.trim`` l'acceptent en
paramètre optionnel et ``clip.split`` calcule celui du segment droit
(``source_in`` du parent + décalage timeline de la coupe), sinon le
rendu rejoue le début du plan. Les états journalisés avant ce champ
n'en portent pas : absence = 0, jamais une valeur inventée.
Chaque clip porte aussi ``speed`` rationnelle exacte
``{"num": …, "den": …}`` (``clip.set_speed``, bornes [1/8, 8] du
rendu) : la durée timeline ne change pas, le span source consommé
vaut ``duration_ms × speed`` (sémantique du moteur de rendu local).
``clip.split`` hérite de la vitesse et avance ``source_in_ms`` de
``décalage × speed`` — refusé si ce produit n'est pas un nombre
entier de millisecondes, jamais arrondi. Absence de ``speed`` dans
un état journalisé avant ce champ = 1/1.
Les copies profondes à chaque frontière (entrée, sortie, snapshot)
empêchent toute mutation externe de contaminer l'historique.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from fractions import Fraction
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping, Optional, Sequence

__all__ = [
    "CATALOG", "MAX_OPERATIONS", "Operation", "BatchResult", "StateInfo",
    "AtomicHistory", "OperationsError", "OperationNotAllowed",
    "OperationLimitExceeded",
    "OperationValidationError", "BatchFailed", "BatchPanic",
    "RevisionConflict", "UndoUnavailable", "RedoUnavailable",
    "RedoAmbiguous", "StateNotFound",
]

MAX_OPERATIONS = 1000          # t14-a §12
_MAX_LABEL = 200
_MAX_TEXT = 500
_MAX_MS = 24 * 3600 * 1000     # positions/durées bornées à 24 h
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_EFFECT_KINDS = frozenset({"fade_in", "fade_out", "blur", "zoom", "color"})


# ---------------------------------------------------------------- erreurs
class OperationsError(Exception):
    """Erreur typée : ``code`` stable, jamais de chemin ni de stack exposés."""
    code = "operations_error"

    def __init__(self, message: str, **details: Any):
        super().__init__(message)
        self.message = message
        self.details = details


class OperationNotAllowed(OperationsError):
    code = "operation_not_allowed"


class OperationValidationError(OperationsError):
    code = "operation_validation_failed"


class OperationLimitExceeded(OperationValidationError):
    code = "operation_limit_exceeded"


class BatchFailed(OperationsError):
    """Échec sémantique pendant l'application ; lot intégralement annulé."""
    code = "batch_failed"


class BatchPanic(BatchFailed):
    """Exception inattendue d'un handler (panic simulé) ; rollback effectué."""
    code = "batch_panic"


class RevisionConflict(OperationsError):
    code = "revision_conflict"


class UndoUnavailable(OperationsError):
    code = "undo_unavailable"


class RedoUnavailable(OperationsError):
    code = "redo_unavailable"


class RedoAmbiguous(OperationsError):
    code = "redo_ambiguous"


class StateNotFound(OperationsError):
    code = "state_not_found"


# ------------------------------------------------------- catalogue typé
# Schéma par opération : champ -> type logique. Aucun champ libre, aucun
# chemin, aucun callable : les références sont des ids, jamais des chemins.
# Types : "id", "ms" (int >= 0), "duration_ms" (int > 0), "gain_db",
# "intensity" (0..1), "effect_kind", "text",
# "speed_part" (int 1..1000, numérateur/dénominateur de la vitesse
# rationnelle ; le ratio est borné [1/8, 8] et réduit par le pgcd).
CATALOG: Mapping[str, Mapping[str, Any]] = MappingProxyType({
    "clip.add": {"required": {"clip_id": "id", "track_id": "id",
                              "asset_id": "id", "start_ms": "ms",
                              "duration_ms": "duration_ms"},
                 "optional": {"source_in_ms": "ms",
                              "speed_num": "speed_part",
                              "speed_den": "speed_part"}},
    # Vitesse constante rationnelle exacte ; durée timeline inchangée,
    # span source = duration_ms × speed (moteur de rendu local).
    "clip.set_speed": {"required": {"clip_id": "id",
                                    "speed_num": "speed_part",
                                    "speed_den": "speed_part"},
                       "optional": {}},
    "clip.split": {"required": {"clip_id": "id", "new_clip_id": "id",
                                "at_ms": "ms"}, "optional": {}},
    # clip.trim : start_ms/duration_ms déplacent les bords timeline
    # sans toucher la source (repositionnement) ; un trim de tête qui
    # doit avancer dans le média passe source_in_ms explicitement.
    "clip.trim": {"required": {"clip_id": "id"},
                  "optional": {"start_ms": "ms",
                               "duration_ms": "duration_ms",
                               "source_in_ms": "ms"}},
    "clip.move": {"required": {"clip_id": "id", "track_id": "id",
                               "start_ms": "ms"}, "optional": {}},
    # Retire le clip du document (et ses effets) ; ne touche aucun média.
    "clip.remove": {"required": {"clip_id": "id"}, "optional": {}},
    "audio.set_gain": {"required": {"clip_id": "id", "gain_db": "gain_db"},
                       "optional": {}},
    "caption.set": {"required": {"caption_id": "id", "start_ms": "ms",
                                 "end_ms": "ms", "text": "text"},
                    "optional": {}},
    "caption.remove": {"required": {"caption_id": "id"}, "optional": {}},
    "effect.add": {"required": {"effect_id": "id", "clip_id": "id",
                                "effect_kind": "effect_kind",
                                "intensity": "intensity"}, "optional": {}},
    "effect.remove": {"required": {"effect_id": "id"}, "optional": {}},
})


def _check_value(kind: str, name: str, value: Any, logical: str) -> Any:
    def bad(why: str) -> OperationValidationError:
        return OperationValidationError(
            f"{kind}.{name}: {why}", kind=kind, field=name)

    if logical == "id":
        if not isinstance(value, str) or not _ID_RE.match(value):
            raise bad("identifiant invalide (pas de chemin, pas d'espace)")
        return value
    if logical in ("ms", "duration_ms"):
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        lo = 1 if logical == "duration_ms" else 0
        if not lo <= value <= _MAX_MS:
            raise bad(f"hors bornes [{lo}, {_MAX_MS}]")
        return value
    if logical == "speed_part":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not 1 <= value <= 1000:
            raise bad("hors bornes [1, 1000]")
        return value
    if logical in ("gain_db", "intensity"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("nombre attendu")
        value = float(value)
        if not math.isfinite(value):
            raise bad("nombre non fini")
        lo, hi = (-60.0, 12.0) if logical == "gain_db" else (0.0, 1.0)
        if not lo <= value <= hi:
            raise bad(f"hors bornes [{lo}, {hi}]")
        return value
    if logical == "effect_kind":
        if value not in _EFFECT_KINDS:
            raise bad(f"effet inconnu, autorisés: {sorted(_EFFECT_KINDS)}")
        return value
    if logical == "text":
        if (not isinstance(value, str) or not value.strip()
                or len(value) > _MAX_TEXT or "\x00" in value):
            raise bad(f"texte vide, trop long (>{_MAX_TEXT}) ou invalide")
        return value
    raise AssertionError(logical)  # pragma: no cover


@dataclass(frozen=True)
class Operation:
    """Opération typée et bornée. Construite = validée contre le catalogue.

    ``params`` est copié et gelé : muter le dict d'origine après coup ne
    change pas l'opération (l'approbation porte sur ce qui a été validé).
    """
    kind: str
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        spec = CATALOG.get(self.kind) if isinstance(self.kind, str) else None
        if spec is None:
            raise OperationNotAllowed(
                f"opération hors liste blanche: {self.kind!r}",
                kind=self.kind)
        if not isinstance(self.params, Mapping):
            raise OperationValidationError(
                f"{self.kind}: params doit être un mapping", kind=self.kind)
        required, optional = spec["required"], spec["optional"]
        keys = set(self.params)
        missing, extra = set(required) - keys, keys - set(required) - set(optional)
        if missing or extra:
            raise OperationValidationError(
                f"{self.kind}: champs manquants={sorted(missing)} "
                f"inconnus={sorted(extra)}", kind=self.kind)
        if self.kind == "clip.trim" and not keys & set(optional):
            raise OperationValidationError(
                "clip.trim: start_ms, duration_ms et/ou source_in_ms "
                "requis", kind=self.kind)
        if self.kind == "caption.set":
            start, end = self.params["start_ms"], self.params["end_ms"]
            if (isinstance(start, int) and isinstance(end, int)
                    and not isinstance(start, bool)
                    and not isinstance(end, bool) and end <= start):
                raise OperationValidationError(
                    "caption.set: end_ms doit dépasser start_ms",
                    kind=self.kind)
        if self.kind == "clip.add" and bool(
                {"speed_num", "speed_den"} & keys) and not (
                {"speed_num", "speed_den"} <= keys):
            raise OperationValidationError(
                "clip.add: speed_num et speed_den vont ensemble",
                kind=self.kind)
        normalized = {
            name: _check_value(self.kind, name, self.params[name],
                               {**required, **optional}[name])
            for name in sorted(keys)
        }
        if "speed_num" in normalized:
            # Ratio borné comme le rendu ([0,125 ; 8]) et réduit :
            # 2/2 et 1/1 sont la même opération approuvée (même hash).
            ratio = Fraction(normalized["speed_num"],
                             normalized["speed_den"])
            if not Fraction(1, 8) <= ratio <= 8:
                raise OperationValidationError(
                    f"{self.kind}: vitesse {ratio} hors bornes "
                    "[1/8, 8]", kind=self.kind)
            normalized["speed_num"] = ratio.numerator
            normalized["speed_den"] = ratio.denominator
        object.__setattr__(self, "params", MappingProxyType(normalized))

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "params": dict(self.params)}


# ------------------------------------------------------------- handlers
# Chaque handler mute la copie de travail ou lève BatchFailed (sémantique).
# Toute autre exception est traitée comme un panic : rollback + BatchPanic.
def _clip(state: dict, clip_id: str) -> dict:
    try:
        return state["clips"][clip_id]
    except KeyError:
        raise BatchFailed(f"clip inconnu: {clip_id}", clip_id=clip_id) from None


def _speed_of(clip: Mapping) -> Fraction:
    """Vitesse rationnelle d'un clip d'état (absence = 1/1, legacy)."""
    speed = clip.get("speed") or {"num": 1, "den": 1}
    return Fraction(speed["num"], speed["den"])


def _h_clip_add(state: dict, p: Mapping) -> None:
    if p["clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['clip_id']}")
    state["clips"][p["clip_id"]] = {
        "track_id": p["track_id"], "asset_id": p["asset_id"],
        "start_ms": p["start_ms"], "duration_ms": p["duration_ms"],
        "source_in_ms": p.get("source_in_ms", 0),
        "speed": {"num": p.get("speed_num", 1),
                  "den": p.get("speed_den", 1)},
        "gain_db": 0.0}


def _h_clip_set_speed(state: dict, p: Mapping) -> None:
    # Durée timeline inchangée : seul le span source consommé change
    # (duration_ms × speed), comme le moteur de rendu local.
    _clip(state, p["clip_id"])["speed"] = {
        "num": p["speed_num"], "den": p["speed_den"]}


def _h_clip_split(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    if p["new_clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['new_clip_id']}")
    start, end = clip["start_ms"], clip["start_ms"] + clip["duration_ms"]
    if not start < p["at_ms"] < end:
        raise BatchFailed(
            f"clip.split hors du clip [{start}, {end}): {p['at_ms']}")
    # Le segment droit continue le média là où la coupe tombe :
    # source_in parent + décalage timeline × vitesse rationnelle.
    # Produit non entier en ms = refus, jamais un arrondi silencieux.
    source_in = clip.get("source_in_ms", 0)
    speed = _speed_of(clip)
    offset = (p["at_ms"] - start) * speed
    if offset.denominator != 1:
        raise BatchFailed(
            f"clip.split à {p['at_ms']} ms : offset source "
            f"{offset} ms non entier à vitesse {speed} ; couper à "
            "une position alignée ou changer la vitesse d'abord")
    right = dict(clip, start_ms=p["at_ms"], duration_ms=end - p["at_ms"],
                 source_in_ms=source_in + int(offset),
                 speed={"num": speed.numerator,
                        "den": speed.denominator})
    clip["source_in_ms"] = source_in
    clip["speed"] = {"num": speed.numerator, "den": speed.denominator}
    clip["duration_ms"] = p["at_ms"] - start
    state["clips"][p["new_clip_id"]] = right


def _h_clip_trim(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    if "start_ms" in p:
        clip["start_ms"] = p["start_ms"]
    if "duration_ms" in p:
        clip["duration_ms"] = p["duration_ms"]
    if "source_in_ms" in p:
        clip["source_in_ms"] = p["source_in_ms"]


def _h_clip_move(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    clip["track_id"], clip["start_ms"] = p["track_id"], p["start_ms"]


def _h_clip_remove(state: dict, p: Mapping) -> None:
    _clip(state, p["clip_id"])
    del state["clips"][p["clip_id"]]
    state["effects"] = {eid: e for eid, e in state["effects"].items()
                        if e["clip_id"] != p["clip_id"]}


def _h_set_gain(state: dict, p: Mapping) -> None:
    _clip(state, p["clip_id"])["gain_db"] = p["gain_db"]


def _h_caption_set(state: dict, p: Mapping) -> None:
    state["captions"][p["caption_id"]] = {
        "start_ms": p["start_ms"], "end_ms": p["end_ms"], "text": p["text"]}


def _h_caption_remove(state: dict, p: Mapping) -> None:
    if state["captions"].pop(p["caption_id"], None) is None:
        raise BatchFailed(f"caption inconnue: {p['caption_id']}")


def _h_effect_add(state: dict, p: Mapping) -> None:
    _clip(state, p["clip_id"])
    if p["effect_id"] in state["effects"]:
        raise BatchFailed(f"effet déjà présent: {p['effect_id']}")
    state["effects"][p["effect_id"]] = {
        "clip_id": p["clip_id"], "effect_kind": p["effect_kind"],
        "intensity": p["intensity"]}


def _h_effect_remove(state: dict, p: Mapping) -> None:
    if state["effects"].pop(p["effect_id"], None) is None:
        raise BatchFailed(f"effet inconnu: {p['effect_id']}")


_HANDLERS: dict[str, Callable[[dict, Mapping], None]] = {
    "clip.add": _h_clip_add, "clip.set_speed": _h_clip_set_speed,
    "clip.split": _h_clip_split,
    "clip.trim": _h_clip_trim, "clip.move": _h_clip_move,
    "clip.remove": _h_clip_remove, "audio.set_gain": _h_set_gain,
    "caption.set": _h_caption_set, "caption.remove": _h_caption_remove,
    "effect.add": _h_effect_add, "effect.remove": _h_effect_remove,
}
assert set(_HANDLERS) == set(CATALOG)


def _validate_state(state: dict) -> None:
    """Invariants de l'état final du lot (pas des états intermédiaires :
    un échange de positions peut se chevaucher en cours de lot)."""
    if set(state) != {"clips", "captions", "effects"} or not all(
            isinstance(state[s], dict) for s in state):
        raise BatchFailed("état: sections clips/captions/effects requises")
    for section in state.values():
        if not all(isinstance(v, dict) for v in section.values()):
            raise BatchFailed("état: entrées dict requises")
    by_track: dict[str, list[tuple[int, int, str]]] = {}
    for cid, c in state["clips"].items():
        if c["duration_ms"] <= 0 or c["start_ms"] < 0:
            raise BatchFailed(f"clip invalide: {cid}")
        source_in = c.get("source_in_ms", 0)
        if isinstance(source_in, bool) or not isinstance(source_in, int) \
                or not 0 <= source_in <= _MAX_MS:
            raise BatchFailed(f"clip invalide (source_in_ms): {cid}")
        speed = c.get("speed")
        if speed is not None:
            if not isinstance(speed, dict) \
                    or set(speed) != {"num", "den"} or any(
                        isinstance(speed[k], bool)
                        or not isinstance(speed[k], int)
                        or not 1 <= speed[k] <= 1000
                        for k in ("num", "den")) \
                    or not Fraction(1, 8) <= Fraction(
                        speed["num"], speed["den"]) <= 8:
                raise BatchFailed(f"clip invalide (speed): {cid}")
        by_track.setdefault(c["track_id"], []).append(
            (c["start_ms"], c["start_ms"] + c["duration_ms"], cid))
    for track, spans in by_track.items():
        spans.sort()
        for (_, prev_end, prev), (start, _, cid) in zip(spans, spans[1:]):
            if start < prev_end:
                raise BatchFailed(
                    f"chevauchement sur {track}: {prev} / {cid}")
    for eid, e in state["effects"].items():
        if e["clip_id"] not in state["clips"]:
            raise BatchFailed(f"effet {eid} sur clip absent {e['clip_id']}")
    for cid, cap in state["captions"].items():
        if cap["end_ms"] <= cap["start_ms"]:
            raise BatchFailed(f"caption invalide: {cid}")


def _canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


# ------------------------------------------------------------ historique
@dataclass(frozen=True)
class BatchResult:
    state_id: str
    parent_state_id: str
    revision: int
    label: str
    operation_count: int
    plan_hash: str
    state_hash: str


@dataclass(frozen=True)
class StateInfo:
    state_id: str
    parent_id: Optional[str]
    children: tuple[str, ...]
    label: str
    operation_count: int
    state_hash: str
    is_head: bool


@dataclass
class _Node:
    state_id: str
    parent_id: Optional[str]
    label: str
    operations: tuple[dict, ...]
    snapshot: dict
    children: list[str] = field(default_factory=list)


class AtomicHistory:
    """Graphe d'états : un lot commité = un nœud = un pas d'undo."""

    def __init__(self, initial_state: Optional[Mapping] = None,
                 label: str = "état initial"):
        state = ({"clips": {}, "captions": {}, "effects": {}}
                 if initial_state is None else copy.deepcopy(dict(initial_state)))
        try:
            _validate_state(state)
        except (BatchFailed, KeyError, TypeError) as exc:
            raise OperationValidationError(
                f"état initial invalide: {exc}") from exc
        self._nodes: dict[str, _Node] = {}
        self._counter = 0
        self._revision = 0
        self._preferred: dict[str, str] = {}   # parent -> enfant désigné
        root = self._new_node(None, label, (), state)
        self._head = root.state_id

    # -- lecture ------------------------------------------------------
    @property
    def head_id(self) -> str:
        return self._head

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def state(self) -> dict:
        """Copie profonde : l'appelant ne peut pas muter l'historique."""
        return copy.deepcopy(self._nodes[self._head].snapshot)

    @property
    def state_hash(self) -> str:
        return _canonical_hash(self._nodes[self._head].snapshot)

    def history(self) -> tuple[StateInfo, ...]:
        return tuple(
            StateInfo(n.state_id, n.parent_id, tuple(n.children), n.label,
                      len(n.operations), _canonical_hash(n.snapshot),
                      n.state_id == self._head)
            for n in self._nodes.values())

    def _new_node(self, parent_id, label, operations, snapshot) -> _Node:
        self._counter += 1
        node = _Node(f"state_{self._counter:06d}", parent_id, label,
                     operations, snapshot)
        self._nodes[node.state_id] = node
        if parent_id is not None:
            self._nodes[parent_id].children.append(node.state_id)
        return node

    # -- lot atomique -------------------------------------------------
    def apply_batch(self, label: str, operations: Sequence[Operation],
                    *, expected_head_id: Optional[str] = None,
                    expected_revision: Optional[int] = None) -> BatchResult:
        """Applique le lot entièrement ou pas du tout ; un seul pas d'undo.

        ``expected_head_id``/``expected_revision`` lient le lot à la base
        prévisualisée : si l'humain a édité entre-temps, refus propre
        (``revision_conflict``), aucune fusion automatique (t14-a §9.2).
        """
        if not isinstance(label, str) or not label.strip() \
                or len(label) > _MAX_LABEL:
            raise OperationValidationError("label de lot invalide")
        if operations is None or isinstance(operations, (str, bytes)):
            raise OperationValidationError("lot: séquence d'Operation requise")
        ops = list(operations)
        if not ops:
            raise OperationValidationError("lot vide refusé")
        if len(ops) > MAX_OPERATIONS:
            raise OperationLimitExceeded(
                f"lot trop grand: {len(ops)} > {MAX_OPERATIONS}")
        for i, op in enumerate(ops):
            if not isinstance(op, Operation):
                raise OperationValidationError(
                    f"opération {i} non typée: {type(op).__name__}",
                    op_index=i)
        # Revalidation défensive : un Operation forgé (object.__new__)
        # ne doit pas contourner la liste blanche.
        ops = [self._revalidate(i, op) for i, op in enumerate(ops)]

        if expected_head_id is not None and expected_head_id != self._head:
            raise RevisionConflict(
                "base du lot périmée", expected=expected_head_id,
                current=self._head, revision=self._revision)
        if expected_revision is not None \
                and expected_revision != self._revision:
            raise RevisionConflict(
                "révision du lot périmée", expected=expected_revision,
                current=self._revision)

        parent = self._nodes[self._head]
        pre_snapshot = copy.deepcopy(parent.snapshot)   # snapshot pré-lot
        pre_head, pre_revision = self._head, self._revision
        pre_preferred = dict(self._preferred)
        plan_hash = _canonical_hash({
            "base_state_id": pre_head, "label": label,
            "operations": [op.to_dict() for op in ops]})
        working = copy.deepcopy(pre_snapshot)
        try:
            for i, op in enumerate(ops):
                try:
                    _HANDLERS[op.kind](working, op.params)
                except BatchFailed as exc:
                    exc.details.setdefault("op_index", i)
                    exc.details.setdefault("kind", op.kind)
                    raise
                except Exception as exc:  # panic simulé / bug handler
                    raise BatchPanic(
                        f"panic à l'opération {i} ({op.kind}): "
                        f"{type(exc).__name__}",
                        op_index=i, kind=op.kind) from exc
            _validate_state(working)
        except BatchFailed:
            # Rollback explicite sur le snapshot pré-lot : même si un
            # handler avait contaminé l'état partagé, on restaure.
            parent.snapshot = pre_snapshot
            self._head, self._revision = pre_head, pre_revision
            self._preferred = pre_preferred
            raise

        node = self._new_node(pre_head, label,
                              tuple(op.to_dict() for op in ops), working)
        self._head = node.state_id
        self._preferred[pre_head] = node.state_id
        self._revision += 1
        return BatchResult(node.state_id, pre_head, self._revision, label,
                           len(ops), plan_hash, _canonical_hash(working))

    @staticmethod
    def _revalidate(index: int, op: Operation) -> Operation:
        try:
            return Operation(op.kind, dict(op.params))
        except OperationsError as exc:
            exc.details.setdefault("op_index", index)
            raise
        except Exception as exc:  # Operation forgée, attributs absents…
            raise OperationValidationError(
                f"opération {index} illisible: {type(exc).__name__}",
                op_index=index) from exc

    # -- undo / redo / goto branchants --------------------------------
    def undo(self) -> str:
        """Recule d'un lot entier. Le futur reste une branche atteignable."""
        node = self._nodes[self._head]
        if node.parent_id is None:
            raise UndoUnavailable("aucun lot à annuler (état initial)")
        self._preferred[node.parent_id] = node.state_id
        self._head = node.parent_id
        self._revision += 1
        return self._head

    def redo(self, target_state_id: Optional[str] = None) -> str:
        """Avance vers l'enfant désigné ; ambiguïté = refus, jamais un choix
        silencieux. ``target_state_id`` désigne explicitement la branche."""
        node = self._nodes[self._head]
        if target_state_id is not None:
            if target_state_id not in node.children:
                raise RedoUnavailable(
                    f"{target_state_id} n'est pas un enfant de {self._head}",
                    candidates=tuple(node.children))
            target = target_state_id
        elif not node.children:
            raise RedoUnavailable("aucun futur à refaire")
        elif self._preferred.get(self._head) in node.children:
            target = self._preferred[self._head]
        elif len(node.children) == 1:
            target = node.children[0]
        else:
            raise RedoAmbiguous(
                "plusieurs branches: désigner target_state_id",
                candidates=tuple(node.children))
        self._preferred[self._head] = target
        self._head = target
        self._revision += 1
        return self._head

    def goto(self, state_id: str) -> str:
        """Déplace head vers un état quelconque du graphe, sans effacer.

        Arriver par goto ne désigne aucune branche enfant : un redo
        ultérieur avec plusieurs enfants sera donc ambigu (t14-a §7.1).
        """
        if state_id not in self._nodes:
            raise StateNotFound(f"état inconnu: {state_id}",
                                state_id=state_id)
        if state_id != self._head:
            self._head = state_id
            self._preferred.pop(state_id, None)
            self._revision += 1
        return self._head
