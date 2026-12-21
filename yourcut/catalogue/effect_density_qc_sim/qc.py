"""Prototype — contrat QC de densité d'effets IA (logique pure, non câblée).

QC *déclaratif* : on contrôle la densité d'effets déjà décrits dans un
montage (types fermés, début/durée exacts, intensité déclarée,
simultanéité) sans analyser aucun média, sans ouvrir aucun chemin et
sans jamais modifier, supprimer ou « corriger » quoi que ce soit. La
sortie est une proposition de revue humaine seulement
(``applied=False`` toujours).

Contrat d'entrée (dict exact, fail-closed, refus nommés par ``.code``) :

.. code-block:: python

    {
      "schema": "yourcut.effect_density_qc.v1",
      "review_only": True,                      # booléen exact, obligatoire
      "timeline_duration": {"numerator": 60, "denominator": 1},
      "window": {"numerator": 10, "denominator": 1},
      "thresholds": {
        "max_simultaneous": 3,
        "max_starts_per_window": 5,
        "max_intensity_sum": {"numerator": 2, "denominator": 1},
        "max_type_share": {"numerator": 1, "denominator": 2},
      },
      "effects": [
        {"effect_id": "fx-1", "type": "blur", "target_id": "clip-a",
         "start": {"numerator": 0, "denominator": 1},
         "duration": {"numerator": 2, "denominator": 1},
         "intensity": {"numerator": 1, "denominator": 2}},
      ],
    }

Règles exactes :

- Tout nombre temporel / d'intensité est un rationnel canonique
  ``{numerator, denominator}`` (entiers exacts, dénominateur > 0,
  fraction réduite). Aucun flottant n'est accepté, même ``1.0``
  (``float_ambiguous``) ; aucun booléen déguisé en entier
  (``boolean_disguised``) ; aucune chaîne numérique.
- Types d'effets fermés (``EFFECT_TYPES``), effets bornés
  (``MAX_EFFECTS``), ordonnés par ``(start, effect_id)`` croissant,
  identifiants uniques, aucun doublon ``(type, target, start,
  duration)``, aucun effet hors durée du montage. Intervalles
  semi-ouverts ``[start, start+duration)`` : un effet qui finit
  exactement quand un autre commence n'est pas simultané avec lui.
- ``target_id`` est opaque (regex bornée) : aucun chemin, aucune URL,
  aucun secret, aucun champ inconnu, aucun champ de correction
  automatique — refus nommés, jamais devinés ni ignorés.
- Calculs exacts en ``Fraction`` (aucun flottant en sortie) : compte,
  durée cumulée et durée d'union par type, simultanéité maximale
  (compte et somme d'intensités), densité de démarrages dans la
  fenêtre déclarée ``[t, t+window)``, pire segment, verdict calculé
  contre les seuils déclarés, avertissements et violations bornés
  avec troncature signalée.
- Idempotent et non mutant : l'entrée n'est jamais modifiée, deux
  évaluations du même payload donnent des rapports égaux.

Aucun câblage produit : rien n'importe ce package hors de sa zone ;
le branchement sur un vrai montage et un vrai moteur d'effets reste à
faire et à prouver séparément. Aucun statut de matrice n'est promu.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from math import gcd
from typing import Optional

SCHEMA = "yourcut.effect_density_qc.v1"

EFFECT_TYPES = (
    "blur", "glow", "grain", "vignette", "color_grade",
    "distortion", "shake", "zoom_pulse", "chromatic_aberration",
    "sharpen",
)
_TYPE_SET = frozenset(EFFECT_TYPES)

MAX_EFFECTS = 512
MAX_TIMELINE_SECONDS = 86_400          # 24 h
MAX_DENOMINATOR = 1_000
MAX_NUMERATOR = 86_400_000             # borne anti-DoS avant Fraction
MAX_WARNINGS = 32
MAX_VIOLATIONS = 32
MAX_SUGGESTIONS = 32
MAX_SEGMENT_IDS = 32
_MAX_SCAN_NODES = 20_000
_MAX_SCAN_DEPTH = 8
_NEAR_LIMIT = Fraction(4, 5)           # avertissement dès 80 % du seuil

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")

_TOP_FIELDS = frozenset({
    "schema", "review_only", "timeline_duration", "window",
    "thresholds", "effects",
})
_THRESHOLD_FIELDS = frozenset({
    "max_simultaneous", "max_starts_per_window",
    "max_intensity_sum", "max_type_share",
})
_EFFECT_FIELDS = frozenset({
    "effect_id", "type", "target_id", "start", "duration", "intensity",
})
_RATIONAL_FIELDS = frozenset({"numerator", "denominator"})

_FORBIDDEN_AUTO = frozenset({
    "auto_fix", "autofix", "auto_correction", "apply", "applied",
    "correct", "correction", "delete", "remove", "suppress",
    "fix", "repair", "rewrite", "mutate",
})
_FORBIDDEN_PATH = frozenset({
    "path", "file", "file_path", "filepath", "url", "uri", "href",
    "media", "media_path", "source", "source_path", "input", "output",
    "directory", "folder", "filename",
})
_FORBIDDEN_SECRET = frozenset({
    "secret", "token", "password", "api_key", "apikey", "credential",
    "credentials", "authorization", "cookie",
})


class EffectDensityQCError(ValueError):
    """Refus nommé du contrat : ``code`` stable, message français."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def _refuse(code: str, message: str) -> EffectDensityQCError:
    return EffectDensityQCError(code, message)


# ---------------------------------------------------------------- scan

def _scan(payload: object) -> None:
    """Balayage borné, itératif : flottants, clés interdites, profondeur.

    Refuse avant toute interprétation : un champ de correction auto,
    un chemin ou un secret n'est jamais simplement « ignoré ».
    """
    stack: list[tuple[object, int]] = [(payload, 0)]
    nodes = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if nodes > _MAX_SCAN_NODES:
            raise _refuse("payload_too_large", "payload trop grand")
        if depth > _MAX_SCAN_DEPTH:
            raise _refuse("payload_too_deep", "payload trop imbriqué")
        if type(node) is float:
            raise _refuse(
                "float_ambiguous",
                "aucun flottant accepté, utiliser un rationnel exact")
        if type(node) is dict:
            for key, value in node.items():
                if type(key) is not str or len(key) > 64:
                    raise _refuse("invalid_field_name",
                                  "les noms de champs sont des chaînes "
                                  "bornées à 64 caractères")
                lowered = key.lower()
                if lowered in _FORBIDDEN_AUTO:
                    raise _refuse(
                        "auto_correction_forbidden",
                        f"champ de correction automatique interdit : {key}")
                if lowered in _FORBIDDEN_PATH:
                    raise _refuse("path_forbidden",
                                  f"champ de chemin interdit : {key}")
                if lowered in _FORBIDDEN_SECRET:
                    raise _refuse("secret_forbidden",
                                  f"champ secret interdit : {key}")
                stack.append((value, depth + 1))
        elif type(node) is list:
            stack.extend((item, depth + 1) for item in node)
        elif type(node) is str:
            if len(node) > 256:
                raise _refuse("string_too_long",
                              "chaîne trop longue pour le contrat borné")
        elif type(node) in (int, bool) or node is None:
            continue
        else:
            raise _refuse(
                "invalid_value_type",
                f"type non admis dans le contrat : {type(node).__name__}")


# ------------------------------------------------------------ primitives

def _exact_fields(obj: object, allowed: frozenset, where: str) -> dict:
    if type(obj) is not dict:
        raise _refuse("invalid_object", f"{where} doit être un objet")
    keys = set(obj)
    unknown = keys - allowed
    if unknown:
        raise _refuse("unknown_field",
                      f"{where} : champ inconnu {sorted(unknown)[0]!r}")
    missing = allowed - keys
    if missing:
        raise _refuse("missing_field",
                      f"{where} : champ manquant {sorted(missing)[0]!r}")
    return obj


def _exact_int(value: object, where: str, low: int, high: int) -> int:
    if type(value) is bool:
        raise _refuse("boolean_disguised",
                      f"{where} : booléen déguisé en entier")
    if type(value) is not int:
        raise _refuse("invalid_integer",
                      f"{where} doit être un entier exact")
    if not low <= value <= high:
        raise _refuse("integer_out_of_bounds",
                      f"{where} hors bornes [{low}, {high}]")
    return value


def _rational(value: object, where: str) -> Fraction:
    obj = _exact_fields(value, _RATIONAL_FIELDS, where)
    numerator = _exact_int(obj["numerator"], f"{where}.numerator",
                           -MAX_NUMERATOR, MAX_NUMERATOR)
    denominator = _exact_int(obj["denominator"], f"{where}.denominator",
                             1, MAX_DENOMINATOR)
    if gcd(abs(numerator), denominator) != 1:
        raise _refuse("rational_not_reduced",
                      f"{where} doit être une fraction réduite canonique")
    return Fraction(numerator, denominator)


def _opaque_id(value: object, where: str) -> str:
    if type(value) is not str:
        raise _refuse("invalid_identifier", f"{where} doit être une chaîne")
    if ("/" in value or "\\" in value or "://" in value
            or value.startswith("~") or ".." in value):
        raise _refuse("path_forbidden",
                      f"{where} ressemble à un chemin, cible opaque requise")
    if not _ID_RE.match(value):
        raise _refuse("invalid_identifier",
                      f"{where} hors format opaque borné")
    return value


def _frac_dict(value: Fraction) -> dict:
    return {"numerator": value.numerator, "denominator": value.denominator}


# ---------------------------------------------------------------- modèle

@dataclass(frozen=True)
class _Effect:
    effect_id: str
    type: str
    target_id: str
    start: Fraction
    duration: Fraction
    intensity: Fraction

    @property
    def end(self) -> Fraction:
        return self.start + self.duration


@dataclass(frozen=True)
class TypeStats:
    type: str
    count: int
    total_duration: Fraction      # somme (chevauchements comptés)
    union_duration: Fraction      # union des intervalles du type
    share: Fraction               # union / durée du montage

    def to_dict(self) -> dict:
        return {
            "type": self.type, "count": self.count,
            "total_duration": _frac_dict(self.total_duration),
            "union_duration": _frac_dict(self.union_duration),
            "share": _frac_dict(self.share),
        }


@dataclass(frozen=True)
class Segment:
    start: Fraction
    end: Fraction
    count: int
    intensity_sum: Fraction
    effect_ids: tuple             # borné à MAX_SEGMENT_IDS
    effect_ids_total: int
    effect_ids_truncated: bool

    def to_dict(self) -> dict:
        return {
            "start": _frac_dict(self.start), "end": _frac_dict(self.end),
            "count": self.count,
            "intensity_sum": _frac_dict(self.intensity_sum),
            "effect_ids": list(self.effect_ids),
            "effect_ids_total": self.effect_ids_total,
            "effect_ids_truncated": self.effect_ids_truncated,
        }


@dataclass(frozen=True)
class Finding:
    code: str
    subject: str
    detail: str

    def to_dict(self) -> dict:
        return {"code": self.code, "subject": self.subject,
                "detail": self.detail}


@dataclass(frozen=True)
class QCReport:
    """Proposition de revue seulement : jamais appliquée."""

    verdict: str                  # within_declared_limits | review_required
    timeline_duration: Fraction
    window: Fraction
    effect_count: int
    global_density: Fraction      # effets par seconde, exact
    per_type: tuple               # TypeStats, ordre EFFECT_TYPES présent
    max_simultaneous: int
    max_intensity_sum: Fraction
    max_starts_per_window: int
    densest_window_start: Optional[Fraction]
    worst_segment: Optional[Segment]
    violations: tuple
    violations_total: int
    violations_truncated: bool
    warnings: tuple
    warnings_total: int
    warnings_truncated: bool
    suggestions: tuple            # codes de revue manuelle, bornés
    suggestions_total: int
    suggestions_truncated: bool
    applied: bool = False
    auto_correction: bool = False

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "verdict": self.verdict,
            "review_only": True,
            "applied": self.applied,
            "auto_correction": self.auto_correction,
            "timeline_duration": _frac_dict(self.timeline_duration),
            "window": _frac_dict(self.window),
            "effect_count": self.effect_count,
            "global_density_per_second": _frac_dict(self.global_density),
            "per_type": [stats.to_dict() for stats in self.per_type],
            "max_simultaneous": self.max_simultaneous,
            "max_intensity_sum": _frac_dict(self.max_intensity_sum),
            "max_starts_per_window": self.max_starts_per_window,
            "densest_window_start": (
                None if self.densest_window_start is None
                else _frac_dict(self.densest_window_start)),
            "worst_segment": (
                None if self.worst_segment is None
                else self.worst_segment.to_dict()),
            "violations": [f.to_dict() for f in self.violations],
            "violations_total": self.violations_total,
            "violations_truncated": self.violations_truncated,
            "warnings": [f.to_dict() for f in self.warnings],
            "warnings_total": self.warnings_total,
            "warnings_truncated": self.warnings_truncated,
            "review_proposal": {
                "action": "manual_review_only",
                "applied": False,
                "suggestions": [f.to_dict() for f in self.suggestions],
                "suggestions_total": self.suggestions_total,
                "suggestions_truncated": self.suggestions_truncated,
            },
        }


# -------------------------------------------------------------- validation

def _parse(payload: object):
    _scan(payload)
    root = _exact_fields(payload, _TOP_FIELDS, "racine")
    if root["schema"] != SCHEMA or type(root["schema"]) is not str:
        raise _refuse("unknown_schema", f"schema doit valoir {SCHEMA!r}")
    if type(root["review_only"]) is not bool or root["review_only"] is not True:
        raise _refuse(
            "review_only_required",
            "review_only doit être le booléen exact true : "
            "aucune application automatique n'existe dans ce contrat")

    timeline = _rational(root["timeline_duration"], "timeline_duration")
    if not Fraction(0) < timeline <= MAX_TIMELINE_SECONDS:
        raise _refuse("timeline_out_of_bounds",
                      "timeline_duration hors (0, 86400] secondes")
    window = _rational(root["window"], "window")
    if window <= 0:
        raise _refuse("window_out_of_bounds", "window doit être > 0")
    if window > timeline:
        raise _refuse("window_exceeds_timeline",
                      "window ne peut pas dépasser la durée du montage")

    raw_thresholds = _exact_fields(root["thresholds"], _THRESHOLD_FIELDS,
                                   "thresholds")
    max_simultaneous = _exact_int(
        raw_thresholds["max_simultaneous"], "thresholds.max_simultaneous",
        1, MAX_EFFECTS)
    max_starts = _exact_int(
        raw_thresholds["max_starts_per_window"],
        "thresholds.max_starts_per_window", 1, MAX_EFFECTS)
    max_intensity = _rational(raw_thresholds["max_intensity_sum"],
                              "thresholds.max_intensity_sum")
    if not Fraction(0) < max_intensity <= MAX_EFFECTS:
        raise _refuse("threshold_out_of_bounds",
                      "max_intensity_sum hors (0, 512]")
    max_share = _rational(raw_thresholds["max_type_share"],
                          "thresholds.max_type_share")
    if not Fraction(0) < max_share <= 1:
        raise _refuse("threshold_out_of_bounds",
                      "max_type_share hors (0, 1]")

    raw_effects = root["effects"]
    if type(raw_effects) is not list:
        raise _refuse("invalid_effects", "effects doit être une liste")
    if len(raw_effects) > MAX_EFFECTS:
        raise _refuse("too_many_effects",
                      f"au plus {MAX_EFFECTS} effets déclarés")

    effects: list[_Effect] = []
    seen_ids: set = set()
    seen_tuples: set = set()
    previous_key = None
    for index, raw in enumerate(raw_effects):
        where = f"effects[{index}]"
        obj = _exact_fields(raw, _EFFECT_FIELDS, where)
        effect_id = _opaque_id(obj["effect_id"], f"{where}.effect_id")
        target_id = _opaque_id(obj["target_id"], f"{where}.target_id")
        if type(obj["type"]) is not str or obj["type"] not in _TYPE_SET:
            raise _refuse("unknown_effect_type",
                          f"{where}.type hors types fermés {list(EFFECT_TYPES)}")
        start = _rational(obj["start"], f"{where}.start")
        duration = _rational(obj["duration"], f"{where}.duration")
        intensity = _rational(obj["intensity"], f"{where}.intensity")
        if start < 0:
            raise _refuse("effect_out_of_timeline",
                          f"{where}.start ne peut pas être négatif")
        if duration <= 0:
            raise _refuse("effect_duration_invalid",
                          f"{where}.duration doit être > 0")
        if start + duration > timeline:
            raise _refuse("effect_out_of_timeline",
                          f"{where} dépasse la durée du montage")
        if not Fraction(0) < intensity <= 1:
            raise _refuse("intensity_out_of_bounds",
                          f"{where}.intensity hors (0, 1]")
        if effect_id in seen_ids:
            raise _refuse("duplicate_effect_id",
                          f"effect_id dupliqué : {effect_id}")
        seen_ids.add(effect_id)
        identity = (obj["type"], target_id, start, duration)
        if identity in seen_tuples:
            raise _refuse(
                "duplicate_effect",
                f"{where} doublon (type, cible, début, durée)")
        seen_tuples.add(identity)
        key = (start, effect_id)
        if previous_key is not None and key < previous_key:
            raise _refuse(
                "effects_unordered",
                "effects doit être trié par (start, effect_id) croissant")
        previous_key = key
        effects.append(_Effect(effect_id, obj["type"], target_id,
                               start, duration, intensity))

    thresholds = (max_simultaneous, max_starts, max_intensity, max_share)
    return timeline, window, thresholds, effects


# ---------------------------------------------------------------- calculs

def _union_duration(intervals: list) -> Fraction:
    total = Fraction(0)
    cur_start = cur_end = None
    for start, end in sorted(intervals):
        if cur_start is None:
            cur_start, cur_end = start, end
        elif start <= cur_end:
            cur_end = max(cur_end, end)
        else:
            total += cur_end - cur_start
            cur_start, cur_end = start, end
    if cur_start is not None:
        total += cur_end - cur_start
    return total


def _segments(effects: list) -> list:
    """Partition exacte par points critiques, intervalles semi-ouverts."""
    points = sorted({e.start for e in effects} | {e.end for e in effects})
    segments = []
    for start, end in zip(points, points[1:]):
        active = [e for e in effects if e.start <= start < e.end]
        if not active:
            continue
        ids = tuple(e.effect_id for e in active)
        segments.append(Segment(
            start=start, end=end, count=len(active),
            intensity_sum=sum((e.intensity for e in active), Fraction(0)),
            effect_ids=ids[:MAX_SEGMENT_IDS],
            effect_ids_total=len(ids),
            effect_ids_truncated=len(ids) > MAX_SEGMENT_IDS))
    return segments


def _bounded(findings: list, cap: int):
    ordered = sorted(findings, key=lambda f: (f.code, f.subject, f.detail))
    return tuple(ordered[:cap]), len(ordered), len(ordered) > cap


def evaluate(payload: object) -> QCReport:
    """Évalue le contrat et retourne une proposition de revue.

    Lève ``EffectDensityQCError`` (refus nommé) si le contrat est
    invalide ; ne modifie jamais ``payload`` et n'applique rien.
    """
    timeline, window, thresholds, effects = _parse(payload)
    max_simultaneous_cap, max_starts_cap, max_intensity_cap, max_share = \
        thresholds

    per_type = []
    for effect_type in EFFECT_TYPES:
        typed = [e for e in effects if e.type == effect_type]
        if not typed:
            continue
        union = _union_duration([(e.start, e.end) for e in typed])
        per_type.append(TypeStats(
            type=effect_type, count=len(typed),
            total_duration=sum((e.duration for e in typed), Fraction(0)),
            union_duration=union, share=union / timeline))

    segments = _segments(effects)
    max_simultaneous = max((s.count for s in segments), default=0)
    max_intensity_sum = max((s.intensity_sum for s in segments),
                            default=Fraction(0))
    # Pire segment : compte, puis intensité, puis le plus tôt, puis le
    # plus long — déterministe.
    worst = max(
        segments,
        key=lambda s: (s.count, s.intensity_sum, -s.start, s.end - s.start),
        default=None)

    starts = [e.start for e in effects]
    max_starts = 0
    densest_start: Optional[Fraction] = None
    for anchor in starts:
        count = sum(1 for s in starts if anchor <= s < anchor + window)
        if count > max_starts:
            max_starts, densest_start = count, anchor

    violations: list[Finding] = []
    warnings: list[Finding] = []
    suggestions: list[Finding] = []

    def check(code: str, subject: str, value, cap, suggestion: str) -> None:
        if value > cap:
            violations.append(Finding(
                code, subject,
                f"valeur {value} > seuil déclaré {cap}"))
            suggestions.append(Finding(suggestion, subject,
                                       "revue manuelle proposée, "
                                       "aucune modification appliquée"))
        elif value >= cap * _NEAR_LIMIT and value > 0:
            warnings.append(Finding(
                "near_declared_limit", subject,
                f"valeur {value} >= 80 % du seuil déclaré {cap}"))

    check("simultaneity_exceeded", "timeline",
          max_simultaneous, max_simultaneous_cap, "review_simultaneity")
    check("intensity_sum_exceeded", "timeline",
          max_intensity_sum, max_intensity_cap, "review_intensity_sum")
    check("window_density_exceeded", "window",
          max_starts, max_starts_cap, "review_window_density")
    for stats in per_type:
        check("type_share_exceeded", stats.type,
              stats.share, max_share, "review_type_share")

    if not effects:
        warnings.append(Finding("no_effects_declared", "effects",
                                "aucun effet déclaré dans le montage"))
    for effect in effects:
        if effect.intensity == 1:
            warnings.append(Finding(
                "max_intensity_declared", effect.effect_id,
                "intensité déclarée au maximum (1)"))

    violations_b, violations_total, violations_trunc = _bounded(
        violations, MAX_VIOLATIONS)
    warnings_b, warnings_total, warnings_trunc = _bounded(
        warnings, MAX_WARNINGS)
    suggestions_b, suggestions_total, suggestions_trunc = _bounded(
        suggestions, MAX_SUGGESTIONS)

    return QCReport(
        verdict=("review_required" if violations
                 else "within_declared_limits"),
        timeline_duration=timeline, window=window,
        effect_count=len(effects),
        global_density=Fraction(len(effects), 1) / timeline,
        per_type=tuple(per_type),
        max_simultaneous=max_simultaneous,
        max_intensity_sum=max_intensity_sum,
        max_starts_per_window=max_starts,
        densest_window_start=densest_start,
        worst_segment=worst,
        violations=violations_b, violations_total=violations_total,
        violations_truncated=violations_trunc,
        warnings=warnings_b, warnings_total=warnings_total,
        warnings_truncated=warnings_trunc,
        suggestions=suggestions_b, suggestions_total=suggestions_total,
        suggestions_truncated=suggestions_trunc)
