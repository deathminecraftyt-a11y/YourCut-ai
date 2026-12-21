"""Prototype pur — contrat d'opérations sémantiques A (simulation).

Lot A (synthèse intégration v3, brouillon ; plan ``integration-a.md``) :
transitions, keyframes, texte à l'écran, vitesse de clip, côté IA.
Ce module simule le *contrat* en logique pure, sans aucun câblage :
ni moteur FilmCraft, ni bundle, ni MCP, ni persistance, ni rendu.

Contrat simulé, fail-closed :

- 4 kinds fermés : ``transition``, ``keyframe``, ``texte``, ``vitesse``.
  Paramètres typés strictement (clés exactes, aucun champ inconnu),
  bornés, enums fermés. Aucun flottant n'est accepté : les temps sont
  des rationnels ``{"num": int, "den": int}`` (secondes), les valeurs
  de keyframe des milli-entiers, la vitesse un ratio d'entiers.
  NaN/infini, durée négative, clip inconnu, paramètre hors bornes :
  refus typé, **jamais de clamp** silencieux.
- IDs stables : format fermé par rôle (``clip_…``, ``fx_…``, ``tr_…``,
  ``txt_…``, ``track_…``) ; un id d'entité omis est dérivé par hash du
  contenu canonique (même opération ⇒ même id, rejouable), l'id
  d'opération est lui aussi un hash de contenu. Aucun aléa, aucune
  horloge.
- Aperçu avant/après obligatoire : ``plan()`` ne mute rien et produit
  un ``Preview`` (snapshots avant/après, diff, ``preview_hash`` liant
  les deux hashes d'état et les ids d'opérations). ``apply()`` exige
  la présentation du ``preview_hash`` exact et un état courant égal à
  l'avant de l'aperçu ; sinon refus. Un lot sans changement visible
  est refusé (rien à approuver).
- Lot atomique : les invariants finaux (adjacence des transitions,
  non-chevauchement clips/textes, keyframes dans le clip après
  recalcul de durée par la vitesse) sont vérifiés sur l'état final ;
  tout refus laisse l'état d'origine inchangé.
- Journal rejouable : chaque application enregistre opérations
  canoniques + hashes avant/après + ``preview_hash``. ``undo()``
  restaure l'état exact, ``redo()`` ré-applique, ``replay()``
  reconstruit l'état final depuis l'état initial en re-vérifiant
  chaque maillon ; un journal altéré est refusé.

Les enums ``transition_kind``/``template_id`` ci-dessous sont des
listes fermées *de simulation* : la parité avec le catalogue réel
FilmCraft (8 kinds) et les 6 templates titres reste à prouver côté
moteur — voir ``docs/catalogue/operations-semantiques-sim.md``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "CONTRACT_VERSION",
    "DIRECTIONS",
    "INTERPOLATIONS",
    "KINDS",
    "KEYFRAME_BOUNDS_MILLI",
    "MAX_RATIONAL_DEN",
    "MAX_RATIONAL_NUM",
    "MAX_SPEED_PART",
    "MAX_TEXT_CHARS",
    "POSITIONS",
    "SPEED_RATIO_MAX",
    "SPEED_RATIO_MIN",
    "TEMPLATES_SIM",
    "TRANSITION_KINDS_SIM",
    "Journal",
    "JournalEntry",
    "OperationRefusal",
    "Preview",
    "RationalTime",
    "State",
    "apply_preview",
    "canonical_json",
    "plan",
    "replay",
    "stable_op_id",
]

CONTRACT_VERSION = "yourcut.operations-semantiques-sim/1"

KINDS = ("transition", "keyframe", "texte", "vitesse")
# Listes fermées de simulation (parité moteur non prouvée, cf. doc).
TRANSITION_KINDS_SIM = (
    "cut", "fondu", "wipe", "slide", "zoom", "flou", "dip_noir", "dip_blanc",
)
DIRECTIONS = ("gauche", "droite", "haut", "bas")
DIRECTIONS_REQUISES = ("wipe", "slide")
INTERPOLATIONS = ("linear", "hold", "bezier")
POSITIONS = ("center", "lower_third", "top")
TEMPLATES_SIM = ("titre", "lower_third", "carton")

# Bornes keyframe en milli-unités (alignées plan intégration A §2.2).
KEYFRAME_BOUNDS_MILLI = {
    "opacity": (0, 1_000),
    "intensity": (0, 1_000),
    "scale": (10, 10_000),
    "x": (-2_000, 2_000),
    "y": (-2_000, 2_000),
    "rotation": (-360_000, 360_000),
    "gain_db": (-60_000, 12_000),
}

MAX_RATIONAL_NUM = 10**9
MAX_RATIONAL_DEN = 10**6
MAX_SPEED_PART = 1_000
SPEED_RATIO_MIN = Fraction(1, 10)
SPEED_RATIO_MAX = Fraction(10, 1)
MAX_TEXT_CHARS = 500
MAX_OPS_PER_BATCH = 100

_ID_PATTERNS = {
    "clip": re.compile(r"^clip_[a-z0-9]+(?:_[a-z0-9]+)*$"),
    "fx": re.compile(r"^fx_[a-z0-9]+(?:_[a-z0-9]+)*$"),
    "tr": re.compile(r"^tr_[a-z0-9]+(?:_[a-z0-9]+)*$"),
    "txt": re.compile(r"^txt_[a-z0-9]+(?:_[a-z0-9]+)*$"),
    "track": re.compile(r"^track_[a-z0-9]+(?:_[a-z0-9]+)*$"),
}


class OperationRefusal(Exception):
    """Refus typé du contrat ; ``code`` est stable et testable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def _refuse(code: str, message: str) -> OperationRefusal:
    return OperationRefusal(code, message)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- temps

@dataclass(frozen=True)
class RationalTime:
    """Temps rationnel exact en secondes, normalisé, jamais flottant."""

    num: int
    den: int = 1

    def __post_init__(self) -> None:
        for name, v in (("num", self.num), ("den", self.den)):
            if isinstance(v, bool) or not isinstance(v, int):
                raise _refuse("type_invalide",
                              f"temps rationnel: {name} doit être un entier")
        if self.den == 0:
            raise _refuse("denominateur_nul", "dénominateur de temps nul")
        if self.den < 0 or self.den > MAX_RATIONAL_DEN:
            raise _refuse("hors_bornes",
                          f"dénominateur hors [1, {MAX_RATIONAL_DEN}]")
        if abs(self.num) > MAX_RATIONAL_NUM:
            raise _refuse("hors_bornes", "numérateur de temps trop grand")
        frac = Fraction(self.num, self.den)
        object.__setattr__(self, "num", frac.numerator)
        object.__setattr__(self, "den", frac.denominator)

    @property
    def fraction(self) -> Fraction:
        return Fraction(self.num, self.den)

    def to_dict(self) -> dict[str, int]:
        return {"num": self.num, "den": self.den}

    @classmethod
    def from_dict(cls, value: Any, champ: str) -> "RationalTime":
        if not isinstance(value, Mapping) or set(value) != {"num", "den"}:
            raise _refuse(
                "type_invalide",
                f"{champ}: temps rationnel {{num, den}} exigé, reçu {value!r}")
        return cls(value["num"], value["den"])


def _temps(value: Any, champ: str, *, duree: bool = False,
           zero_ok: bool = False) -> RationalTime:
    t = RationalTime.from_dict(value, champ)
    if t.num < 0:
        code = "duree_negative" if duree else "temps_negatif"
        raise _refuse(code, f"{champ}: valeur négative {t.num}/{t.den} refusée")
    if duree and t.num == 0 and not zero_ok:
        raise _refuse("duree_nulle", f"{champ}: durée nulle refusée")
    return t


# ---------------------------------------------------------------- état

class State:
    """État timeline simulé, immuable de l'extérieur (copies profondes)."""

    def __init__(self, clips: Sequence[Mapping[str, Any]],
                 effects: Sequence[Mapping[str, Any]] = ()) -> None:
        data: dict[str, Any] = {
            "revision": 0, "clips": {}, "effects": {},
            "transitions": {}, "keyframes": {}, "texts": {},
        }
        for clip in clips:
            _exact_keys(clip, {"id", "track_id", "start", "duration"},
                        "clip initial")
            cid = _check_id(clip["id"], "clip", "id")
            if cid in data["clips"]:
                raise _refuse("id_duplique", f"clip dupliqué {cid}")
            data["clips"][cid] = {
                "track_id": _check_id(clip["track_id"], "track", "track_id"),
                "start": _temps(clip["start"], "start").to_dict(),
                "duration": _temps(clip["duration"], "duration",
                                   duree=True).to_dict(),
                "speed": {"num": 1, "den": 1},
            }
        for effect in effects:
            _exact_keys(effect, {"id", "clip_id"}, "effet initial")
            eid = _check_id(effect["id"], "fx", "id")
            if eid in data["effects"]:
                raise _refuse("id_duplique", f"effet dupliqué {eid}")
            cid = _check_id(effect["clip_id"], "clip", "clip_id")
            if cid not in data["clips"]:
                raise _refuse("clip_inconnu", f"effet {eid}: clip {cid} inconnu")
            data["effects"][eid] = {"clip_id": cid}
        _validate_final(data)
        self._data = data

    @classmethod
    def _from_data(cls, data: Mapping[str, Any]) -> "State":
        obj = cls.__new__(cls)
        obj._data = copy.deepcopy(dict(data))
        return obj

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)

    @property
    def revision(self) -> int:
        return self._data["revision"]

    def hash(self) -> str:
        return _sha256({"contract": CONTRACT_VERSION, "state": self._data})


# ------------------------------------------------------------ validation

def _scan_floats(value: Any, chemin: str = "op") -> None:
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise _refuse("parametre_non_fini",
                          f"{chemin}: NaN/infini refusé, aucun clamp")
        raise _refuse("type_invalide",
                      f"{chemin}: flottant refusé (rationnel/milli exigé)")
    if isinstance(value, Mapping):
        for k, v in value.items():
            _scan_floats(v, f"{chemin}.{k}")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _scan_floats(v, f"{chemin}[{i}]")


def _exact_keys(value: Any, expected: set[str], contexte: str,
                optional: frozenset[str] = frozenset()) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _refuse("type_invalide", f"{contexte}: objet exigé")
    keys = set(value)
    manquantes = expected - keys
    inconnues = keys - expected - set(optional)
    if manquantes:
        raise _refuse("parametre_manquant",
                      f"{contexte}: {sorted(manquantes)} manquant(s)")
    if inconnues:
        raise _refuse("parametre_inconnu",
                      f"{contexte}: {sorted(inconnues)} non admis")
    return value


def _check_id(value: Any, role: str, champ: str) -> str:
    if not isinstance(value, str) or not _ID_PATTERNS[role].match(value):
        raise _refuse("id_invalide",
                      f"{champ}: id stable {role}_… exigé, reçu {value!r}")
    return value


def _check_enum(value: Any, allowed: Sequence[str], champ: str) -> str:
    if value not in allowed:
        raise _refuse("hors_bornes",
                      f"{champ}: {value!r} hors liste fermée {list(allowed)}")
    return value


def _check_int(value: Any, champ: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse("type_invalide", f"{champ}: entier exigé, reçu {value!r}")
    if value < lo or value > hi:
        raise _refuse("hors_bornes",
                      f"{champ}: {value} hors [{lo}, {hi}], refus sans clamp")
    return value


def _clip_connu(data: Mapping[str, Any], value: Any, champ: str) -> str:
    cid = _check_id(value, "clip", champ)
    if cid not in data["clips"]:
        raise _refuse("clip_inconnu", f"{champ}: clip {cid} inconnu")
    return cid


def _frac(d: Mapping[str, int]) -> Fraction:
    return Fraction(d["num"], d["den"])


def _frac_dict(f: Fraction) -> dict[str, int]:
    if f.denominator > MAX_RATIONAL_DEN or abs(f.numerator) > MAX_RATIONAL_NUM:
        raise _refuse("hors_bornes", "résultat rationnel hors bornes")
    return {"num": f.numerator, "den": f.denominator}


def _validate_final(data: Mapping[str, Any]) -> None:
    """Invariants de l'état final d'un lot (jamais intermédiaires)."""
    clips = data["clips"]
    par_piste: dict[str, list[tuple[Fraction, Fraction, str]]] = {}
    for cid, clip in clips.items():
        debut, duree = _frac(clip["start"]), _frac(clip["duration"])
        if duree <= 0:
            raise _refuse("duree_negative", f"clip {cid}: durée ≤ 0")
        par_piste.setdefault(clip["track_id"], []).append(
            (debut, debut + duree, cid))
    for piste, intervalles in par_piste.items():
        intervalles.sort()
        for (_, fin_a, a), (debut_b, _, b) in zip(intervalles, intervalles[1:]):
            if debut_b < fin_a:
                raise _refuse("chevauchement",
                              f"clips {a}/{b} se chevauchent sur {piste}")

    paires: set[tuple[str, str]] = set()
    for tid, tr in data["transitions"].items():
        a, b = tr["from_clip_id"], tr["to_clip_id"]
        for cid in (a, b):
            if cid not in clips:
                raise _refuse("clip_inconnu", f"transition {tid}: clip {cid}")
        if (a, b) in paires:
            raise _refuse("transition_dupliquee", f"paire {a}→{b} en double")
        paires.add((a, b))
        ca, cb = clips[a], clips[b]
        if ca["track_id"] != cb["track_id"]:
            raise _refuse("transition_non_adjacente",
                          f"transition {tid}: pistes différentes")
        if _frac(ca["start"]) + _frac(ca["duration"]) != _frac(cb["start"]):
            raise _refuse("transition_non_adjacente",
                          f"transition {tid}: clips non adjacents")
        duree = _frac(tr["duration"])
        if duree < 0:
            raise _refuse("duree_negative", f"transition {tid}: durée négative")
        if tr["transition_kind"] == "cut" and duree != 0:
            raise _refuse("hors_bornes", f"transition {tid}: cut ⇒ durée 0")
        if tr["transition_kind"] != "cut" and duree == 0:
            raise _refuse("duree_nulle", f"transition {tid}: durée 0 hors cut")
        if duree > min(_frac(ca["duration"]), _frac(cb["duration"])):
            raise _refuse("hors_bornes",
                          f"transition {tid}: durée > plus court clip")

    for cle, kf in data["keyframes"].items():
        effet = data["effects"].get(kf["effect_id"])
        if effet is None:
            raise _refuse("effet_inconnu", f"keyframe {cle}: effet inconnu")
        if effet["clip_id"] != kf["clip_id"]:
            raise _refuse("clip_incoherent",
                          f"keyframe {cle}: effet hors du clip déclaré")
        duree_clip = _frac(clips[kf["clip_id"]]["duration"])
        if _frac(kf["at"]) > duree_clip:
            raise _refuse("hors_bornes",
                          f"keyframe {cle}: at au-delà de la durée du clip")

    textes_par_piste: dict[str, list[tuple[Fraction, Fraction, str]]] = {}
    for tid, tx in data["texts"].items():
        debut, duree = _frac(tx["start"]), _frac(tx["duration"])
        if duree <= 0:
            raise _refuse("duree_negative", f"texte {tid}: durée ≤ 0")
        textes_par_piste.setdefault(tx["track_id"], []).append(
            (debut, debut + duree, tid))
    for piste, intervalles in textes_par_piste.items():
        intervalles.sort()
        for (_, fin_a, a), (debut_b, _, b) in zip(intervalles, intervalles[1:]):
            if debut_b < fin_a:
                raise _refuse("chevauchement",
                              f"textes {a}/{b} se chevauchent sur {piste}")


# ------------------------------------------------------------- opérations

def stable_op_id(op_canonique: Mapping[str, Any]) -> str:
    return "op_" + _sha256({"contract": CONTRACT_VERSION,
                            "op": dict(op_canonique)})[:16]


def _derive_id(prefix: str, contenu: Mapping[str, Any]) -> str:
    return f"{prefix}_" + _sha256({"contract": CONTRACT_VERSION,
                                   "entity": dict(contenu)})[:16]


def _apply_op(data: dict[str, Any], op: Any) -> dict[str, Any]:
    """Valide et applique une opération sur la copie de travail.

    Retourne l'opération canonique (ids dérivés résolus, rationnels
    normalisés) — c'est elle qui entre au journal et au hash.
    """
    _scan_floats(op)
    if not isinstance(op, Mapping):
        raise _refuse("type_invalide", "opération: objet exigé")
    kind = op.get("kind")
    if kind not in KINDS:
        raise _refuse("kind_inconnu", f"kind {kind!r} hors {list(KINDS)}")
    action = op.get("action")
    if (kind, action) not in _HANDLERS:
        raise _refuse("action_inconnue",
                      f"action {action!r} non admise pour kind {kind}")
    handler = _HANDLERS[(kind, action)]
    return handler(data, op)


def _op_transition_set(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "from_clip_id", "to_clip_id",
                     "transition_kind", "duration"},
                "transition.set", frozenset({"transition_id", "direction"}))
    a = _clip_connu(data, op["from_clip_id"], "from_clip_id")
    b = _clip_connu(data, op["to_clip_id"], "to_clip_id")
    if a == b:
        raise _refuse("transition_non_adjacente", "transition sur un seul clip")
    tkind = _check_enum(op["transition_kind"], TRANSITION_KINDS_SIM,
                        "transition_kind")
    duree = _temps(op["duration"], "duration", duree=True, zero_ok=True)
    direction = op.get("direction")
    if tkind in DIRECTIONS_REQUISES:
        if direction is None:
            raise _refuse("parametre_manquant",
                          f"direction requise pour {tkind}")
        direction = _check_enum(direction, DIRECTIONS, "direction")
    elif direction is not None:
        raise _refuse("parametre_inconnu",
                      f"direction interdite pour {tkind}")
    contenu = {"from_clip_id": a, "to_clip_id": b, "transition_kind": tkind,
               "duration": duree.to_dict(), "direction": direction}
    tid = (_check_id(op["transition_id"], "tr", "transition_id")
           if "transition_id" in op else _derive_id("tr", contenu))
    existante = data["transitions"].get(tid)
    if existante is not None and existante != contenu:
        # Même id, autre contenu : remplacement explicite admis seulement
        # si l'id a été fourni par l'appelant (stable, pas dérivé).
        if "transition_id" not in op:
            raise _refuse("id_collision", f"id dérivé {tid} en collision")
    data["transitions"][tid] = contenu
    return {"kind": "transition", "action": "set", "transition_id": tid,
            **contenu}


def _op_transition_remove(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "transition_id"}, "transition.remove")
    tid = _check_id(op["transition_id"], "tr", "transition_id")
    if tid not in data["transitions"]:
        raise _refuse("transition_inconnue", f"transition {tid} inconnue")
    del data["transitions"][tid]
    return {"kind": "transition", "action": "remove", "transition_id": tid}


def _keyframe_cle(effect_id: str, prop: str, at: RationalTime) -> str:
    return f"{effect_id}|{prop}|{at.num}/{at.den}"


def _keyframe_base(data: dict[str, Any], op: Mapping[str, Any],
                   contexte: str) -> tuple[str, str, str, RationalTime]:
    eid = _check_id(op["effect_id"], "fx", "effect_id")
    if eid not in data["effects"]:
        raise _refuse("effet_inconnu", f"{contexte}: effet {eid} inconnu")
    cid = _clip_connu(data, op["clip_id"], "clip_id")
    if data["effects"][eid]["clip_id"] != cid:
        raise _refuse("clip_incoherent",
                      f"{contexte}: l'effet {eid} n'est pas sur {cid}")
    prop = _check_enum(op["property"], tuple(KEYFRAME_BOUNDS_MILLI),
                       "property")
    at = _temps(op["at"], "at")
    return eid, cid, prop, at


def _op_keyframe_set(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "effect_id", "clip_id", "property",
                     "at", "value_milli"}, "keyframe.set",
                frozenset({"interpolation"}))
    eid, cid, prop, at = _keyframe_base(data, op, "keyframe.set")
    lo, hi = KEYFRAME_BOUNDS_MILLI[prop]
    valeur = _check_int(op["value_milli"], "value_milli", lo, hi)
    interp = _check_enum(op.get("interpolation", "linear"),
                         INTERPOLATIONS, "interpolation")
    contenu = {"effect_id": eid, "clip_id": cid, "property": prop,
               "at": at.to_dict(), "value_milli": valeur,
               "interpolation": interp}
    data["keyframes"][_keyframe_cle(eid, prop, at)] = contenu
    return {"kind": "keyframe", "action": "set", **contenu}


def _op_keyframe_remove(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "effect_id", "clip_id", "property",
                     "at"}, "keyframe.remove")
    eid, cid, prop, at = _keyframe_base(data, op, "keyframe.remove")
    cle = _keyframe_cle(eid, prop, at)
    if cle not in data["keyframes"]:
        raise _refuse("keyframe_inconnu", f"keyframe {cle} inconnu")
    del data["keyframes"][cle]
    return {"kind": "keyframe", "action": "remove", "effect_id": eid,
            "clip_id": cid, "property": prop, "at": at.to_dict()}


def _op_texte_set(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "track_id", "start", "duration",
                     "text"}, "texte.set",
                frozenset({"text_id", "position", "template_id"}))
    track = _check_id(op["track_id"], "track", "track_id")
    debut = _temps(op["start"], "start")
    duree = _temps(op["duration"], "duration", duree=True)
    texte = op["text"]
    if not isinstance(texte, str) or not texte.strip():
        raise _refuse("type_invalide", "text: chaîne non vide exigée")
    if len(texte) > MAX_TEXT_CHARS:
        raise _refuse("hors_bornes",
                      f"text: {len(texte)} > {MAX_TEXT_CHARS} caractères")
    if any(ord(c) < 0x20 and c != "\n" for c in texte):
        raise _refuse("type_invalide", "text: caractères de contrôle refusés")
    position = _check_enum(op.get("position", "lower_third"), POSITIONS,
                           "position")
    template = op.get("template_id")
    if template is not None:
        template = _check_enum(template, TEMPLATES_SIM, "template_id")
    contenu = {"track_id": track, "start": debut.to_dict(),
               "duration": duree.to_dict(), "text": texte,
               "position": position, "template_id": template}
    tid = (_check_id(op["text_id"], "txt", "text_id")
           if "text_id" in op else _derive_id("txt", contenu))
    existant = data["texts"].get(tid)
    if existant is not None and existant != contenu and "text_id" not in op:
        raise _refuse("id_collision", f"id dérivé {tid} en collision")
    data["texts"][tid] = contenu
    return {"kind": "texte", "action": "set", "text_id": tid, **contenu}


def _op_texte_remove(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "text_id"}, "texte.remove")
    tid = _check_id(op["text_id"], "txt", "text_id")
    if tid not in data["texts"]:
        raise _refuse("texte_inconnu", f"texte {tid} inconnu")
    del data["texts"][tid]
    return {"kind": "texte", "action": "remove", "text_id": tid}


def _op_vitesse_set(data: dict[str, Any], op: Mapping[str, Any]) -> dict:
    _exact_keys(op, {"kind", "action", "clip_id", "speed_num", "speed_den"},
                "vitesse.set")
    cid = _clip_connu(data, op["clip_id"], "clip_id")
    num = _check_int(op["speed_num"], "speed_num", 1, MAX_SPEED_PART)
    den = _check_int(op["speed_den"], "speed_den", 1, MAX_SPEED_PART)
    nouvelle = Fraction(num, den)
    if nouvelle < SPEED_RATIO_MIN or nouvelle > SPEED_RATIO_MAX:
        raise _refuse("hors_bornes",
                      f"vitesse {num}/{den} hors [1/10, 10], refus sans clamp")
    clip = data["clips"][cid]
    ancienne = _frac(clip["speed"])
    # Durée timeline recalculée en rationnel exact, sans ripple ni arrondi.
    clip["duration"] = _frac_dict(_frac(clip["duration"]) * ancienne
                                  / nouvelle)
    clip["speed"] = {"num": nouvelle.numerator, "den": nouvelle.denominator}
    return {"kind": "vitesse", "action": "set", "clip_id": cid,
            "speed_num": nouvelle.numerator,
            "speed_den": nouvelle.denominator}


_HANDLERS = {
    ("transition", "set"): _op_transition_set,
    ("transition", "remove"): _op_transition_remove,
    ("keyframe", "set"): _op_keyframe_set,
    ("keyframe", "remove"): _op_keyframe_remove,
    ("texte", "set"): _op_texte_set,
    ("texte", "remove"): _op_texte_remove,
    ("vitesse", "set"): _op_vitesse_set,
    # vitesse.remove n'existe pas : revenir à 1/1 est un set explicite.
}


# ------------------------------------------------------- aperçu / apply

@dataclass(frozen=True)
class Preview:
    """Aperçu avant/après obligatoire avant toute application."""

    before: dict[str, Any]
    after: dict[str, Any]
    before_hash: str
    after_hash: str
    ops: tuple[dict[str, Any], ...]
    op_ids: tuple[str, ...]
    diff: tuple[dict[str, Any], ...]
    preview_hash: str


def _diff(avant: Mapping[str, Any], apres: Mapping[str, Any]
          ) -> tuple[dict[str, Any], ...]:
    entrees = []
    for section in ("clips", "effects", "transitions", "keyframes", "texts"):
        a, b = avant[section], apres[section]
        for cle in sorted(set(a) | set(b)):
            if a.get(cle) != b.get(cle):
                entrees.append({"section": section, "id": cle,
                                "before": copy.deepcopy(a.get(cle)),
                                "after": copy.deepcopy(b.get(cle))})
    return tuple(entrees)


def plan(state: State, ops: Sequence[Mapping[str, Any]]) -> Preview:
    """Simule un lot sans muter ``state`` ; refus typé si invalide."""
    if isinstance(ops, (str, bytes)) or not isinstance(ops, Sequence):
        raise _refuse("type_invalide", "ops: liste d'opérations exigée")
    if not ops:
        raise _refuse("lot_vide", "aucune opération à prévisualiser")
    if len(ops) > MAX_OPS_PER_BATCH:
        raise _refuse("hors_bornes",
                      f"lot de {len(ops)} > {MAX_OPS_PER_BATCH} opérations")
    avant = state.snapshot()
    travail = copy.deepcopy(avant)
    canoniques = tuple(_apply_op(travail, op) for op in ops)
    _validate_final(travail)
    travail["revision"] = avant["revision"] + 1
    diff = _diff(avant, travail)
    if not diff:
        raise _refuse("aucun_changement",
                      "lot sans changement visible : rien à approuver")
    before_hash = state.hash()
    after_hash = _sha256({"contract": CONTRACT_VERSION, "state": travail})
    op_ids = tuple(stable_op_id(op) for op in canoniques)
    preview_hash = _sha256({
        "contract": CONTRACT_VERSION, "before_hash": before_hash,
        "after_hash": after_hash, "op_ids": list(op_ids),
        "diff": list(diff),
    })
    return Preview(before=avant, after=travail, before_hash=before_hash,
                   after_hash=after_hash, ops=canoniques, op_ids=op_ids,
                   diff=diff, preview_hash=preview_hash)


def apply_preview(state: State, preview: Preview,
                  presented_preview_hash: Optional[str]) -> State:
    """Applique seulement si l'aperçu exact a été présenté et vu."""
    if not presented_preview_hash:
        raise _refuse("apercu_obligatoire",
                      "application sans aperçu avant/après présenté refusée")
    if presented_preview_hash != preview.preview_hash:
        raise _refuse("apercu_divergent",
                      "preview_hash présenté ≠ aperçu calculé")
    # Intégrité : un aperçu muté après calcul ne doit pas s'appliquer.
    if (_sha256({"contract": CONTRACT_VERSION, "state": preview.before})
            != preview.before_hash
            or _sha256({"contract": CONTRACT_VERSION,
                        "state": preview.after}) != preview.after_hash
            or _sha256({"contract": CONTRACT_VERSION,
                        "before_hash": preview.before_hash,
                        "after_hash": preview.after_hash,
                        "op_ids": list(preview.op_ids),
                        "diff": list(preview.diff)})
            != preview.preview_hash):
        raise _refuse("apercu_divergent", "aperçu altéré après calcul")
    if state.hash() != preview.before_hash:
        raise _refuse("etat_divergent",
                      "état courant ≠ avant de l'aperçu (aperçu périmé)")
    return State._from_data(preview.after)


# ---------------------------------------------------------------- journal

@dataclass(frozen=True)
class JournalEntry:
    seq: int
    ops: tuple[dict[str, Any], ...]
    op_ids: tuple[str, ...]
    before_hash: str
    after_hash: str
    preview_hash: str
    before: dict[str, Any] = field(repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "ops": [dict(o) for o in self.ops],
                "op_ids": list(self.op_ids),
                "before_hash": self.before_hash,
                "after_hash": self.after_hash,
                "preview_hash": self.preview_hash,
                "before": copy.deepcopy(self.before)}


class Journal:
    """Journal d'undo rejouable ; redo invalidé par toute nouvelle entrée."""

    def __init__(self) -> None:
        self._entries: list[JournalEntry] = []
        self._redo: list[JournalEntry] = []

    @property
    def entries(self) -> tuple[JournalEntry, ...]:
        return tuple(self._entries)

    def record_apply(self, state: State, preview: Preview,
                     presented_preview_hash: Optional[str]) -> State:
        nouvel = apply_preview(state, preview, presented_preview_hash)
        self._entries.append(JournalEntry(
            seq=len(self._entries) + 1, ops=preview.ops,
            op_ids=preview.op_ids, before_hash=preview.before_hash,
            after_hash=preview.after_hash,
            preview_hash=preview.preview_hash, before=preview.before))
        self._redo.clear()
        return nouvel

    def undo(self, current: State) -> State:
        if not self._entries:
            raise _refuse("journal_vide", "undo sans entrée de journal")
        entree = self._entries[-1]
        if current.hash() != entree.after_hash:
            raise _refuse("journal_divergent",
                          "état courant ≠ après de la dernière entrée")
        self._entries.pop()
        self._redo.append(entree)
        return State._from_data(entree.before)

    def redo(self, current: State) -> State:
        if not self._redo:
            raise _refuse("journal_vide", "redo sans undo préalable")
        entree = self._redo[-1]
        apercu = plan(current, list(entree.ops))
        nouvel = apply_preview(current, apercu, entree.preview_hash)
        if nouvel.hash() != entree.after_hash:
            raise _refuse("journal_divergent", "redo ≠ état journalisé")
        self._redo.pop()
        self._entries.append(entree)
        return nouvel

    def export(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._entries]


def replay(initial: State, exported: Sequence[Mapping[str, Any]]) -> State:
    """Rejoue un journal exporté en re-vérifiant chaque maillon."""
    courant = initial
    for attendu, brut in enumerate(exported, start=1):
        _scan_floats(brut, "journal")
        _exact_keys(brut, {"seq", "ops", "op_ids", "before_hash",
                           "after_hash", "preview_hash", "before"},
                    "entrée de journal")
        if brut["seq"] != attendu:
            raise _refuse("journal_divergent",
                          f"seq {brut['seq']!r} ≠ {attendu}")
        if courant.hash() != brut["before_hash"]:
            raise _refuse("journal_divergent",
                          f"maillon {attendu}: before_hash divergent")
        if brut["before"] != courant.snapshot():
            raise _refuse("journal_divergent",
                          f"maillon {attendu}: snapshot avant divergent")
        apercu = plan(courant, brut["ops"])
        if apercu.preview_hash != brut["preview_hash"]:
            raise _refuse("journal_divergent",
                          f"maillon {attendu}: preview_hash divergent")
        if list(apercu.op_ids) != list(brut["op_ids"]):
            raise _refuse("journal_divergent",
                          f"maillon {attendu}: op_ids divergents")
        courant = apply_preview(courant, apercu, brut["preview_hash"])
        if courant.hash() != brut["after_hash"]:
            raise _refuse("journal_divergent",
                          f"maillon {attendu}: after_hash divergent")
    return courant
