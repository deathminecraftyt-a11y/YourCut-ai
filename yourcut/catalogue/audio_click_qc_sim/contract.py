"""Contrat QC déclaratif clics/pops/coupures — logique pure, non branchée.

Entrée : mesures *déclarées* par segments (aucun audio réel, aucune E/S).
Sortie : rapport QC + propositions de revue humaine seulement, jamais
appliquées, jamais de réparation/suppression automatique.

Fail-closed : champs exacts, types fermés, rationnels exacts en chaînes
canoniques réduites (``"3/4"``, ``"12"``), flottants et booléens déguisés
refusés, aucun chemin libre, événements/segments bornés, ordonnés,
sans chevauchement ni doublon, dans la durée et dans un segment mesuré.
Seuils de verdict fixes dans le contrat (non déclarables : pas de
verdict achetable en élargissant une fenêtre ou un seuil).
"""
from __future__ import annotations

import copy
import re
from fractions import Fraction

SCHEMA_VERSION = 1
TYPES = ("clic", "pop", "coupure")
MAX_EVENTS = 1000
MAX_SEGMENTS = 256
MAX_WARNINGS = 20
MAX_PROPOSALS = 50
MAX_RATIONAL_CHARS = 24
MAX_RATIONAL_PART = 10**12

# Bornes exactes (secondes sauf amplitude, ratio sans unité).
DURATION_MAX = Fraction(86400)          # 24 h
WINDOW_MIN, WINDOW_MAX = Fraction(1, 10), Fraction(60)
TYPE_DURATION = {                        # (min inclus, max inclus)
    "clic": (Fraction(0), Fraction(1, 20)),      # >0 et <= 50 ms (min exclusif)
    "pop": (Fraction(0), Fraction(1, 2)),        # >0 et <= 500 ms (min exclusif)
    "coupure": (Fraction(1, 100), Fraction(10)),  # 10 ms .. 10 s
}
# Seuils fixes du verdict.
AMP_ELEVEE = Fraction(4, 5)
AMP_CRITIQUE = Fraction(19, 20)
COUPURE_LONGUE = Fraction(1)
COUPURE_CRITIQUE = Fraction(5)
DENSITE_REVOIR = Fraction(1, 2)   # événements/seconde dans la pire fenêtre
DENSITE_CRITIQUE = Fraction(2)
RATIO_DUREE_REVOIR = Fraction(1, 100)   # durée totale événements / durée asset
RATIO_DUREE_CRITIQUE = Fraction(1, 20)
COUVERTURE_MINIMALE = Fraction(1, 2)    # en dessous : indéterminé

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_RATIONAL_RE = re.compile(r"^(0|-?[1-9][0-9]*)(/[1-9][0-9]*)?$")
_FORBIDDEN_KEYS = {
    "auto_fix", "autofix", "correction_automatique", "reparer", "repair",
    "supprimer", "delete", "appliquer", "apply", "declick", "restaurer",
    "chemin", "path", "fichier", "file", "url",
}
_TOP_KEYS = {"schema_version", "asset_id", "duration_s", "window_s",
             "segments", "events"}
_SEGMENT_KEYS = {"segment_id", "start_s", "end_s"}
_EVENT_KEYS = {"event_id", "type", "start_s", "duration_s", "amplitude"}
_SUGGESTION = {
    "clic": "ecouter_puis_decider_manuellement",
    "pop": "ecouter_puis_decider_manuellement",
    "coupure": "verifier_prise_ou_montage_manuellement",
}


class AudioClickQcError(ValueError):
    """Refus nommé, code stable."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


def _fail(code, detail=""):
    raise AudioClickQcError(code, detail)


def _scan_forbidden(value, where="racine"):
    """Refuse flottants, booléens déguisés et clés de correction/chemin,
    où qu'ils soient cachés (avant tout contrôle de forme)."""
    if isinstance(value, bool):
        _fail("booleen_deguise", where)
    if isinstance(value, float):
        _fail("flottant_ambigu", where)
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                _fail("cle_non_texte", where)
            if key in _FORBIDDEN_KEYS:
                _fail("correction_ou_chemin_interdit", key)
            _scan_forbidden(item, f"{where}.{key}")
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            _scan_forbidden(item, f"{where}[{i}]")


def _exact_keys(obj, expected, where):
    if not isinstance(obj, dict):
        _fail("objet_attendu", where)
    keys = set(obj)
    if keys - expected:
        _fail("champ_inconnu", f"{where}: {sorted(keys - expected)}")
    if expected - keys:
        _fail("champ_manquant", f"{where}: {sorted(expected - keys)}")


def _rational(value, where) -> Fraction:
    """Rationnel exact : int (non booléen, déjà scanné) ou chaîne
    canonique réduite. Décimaux, espaces, ``+``, zéros de tête, fraction
    non réduite ou démesurée : refusés (forme unique = idempotence)."""
    if isinstance(value, int):
        if abs(value) > MAX_RATIONAL_PART:
            _fail("rationnel_hors_bornes", where)
        return Fraction(value)
    if not isinstance(value, str) or len(value) > MAX_RATIONAL_CHARS \
            or not _RATIONAL_RE.match(value):
        _fail("rationnel_non_canonique", where)
    if "/" in value:
        num_s, den_s = value.split("/")
        num, den = int(num_s), int(den_s)
        if abs(num) > MAX_RATIONAL_PART or den > MAX_RATIONAL_PART:
            _fail("rationnel_hors_bornes", where)
        frac = Fraction(num, den)
        if frac.numerator != num or frac.denominator != den:
            _fail("rationnel_non_reduit", where)
        return frac
    if abs(int(value)) > MAX_RATIONAL_PART:
        _fail("rationnel_hors_bornes", where)
    return Fraction(int(value))


def _fmt(frac: Fraction) -> str:
    return str(frac.numerator) if frac.denominator == 1 \
        else f"{frac.numerator}/{frac.denominator}"


def _id(value, where) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        _fail("identifiant_invalide_ou_chemin", where)
    return value


def _bounded(frac, lo, hi, where, lo_exclusive=False):
    if frac < lo or (lo_exclusive and frac == lo) or frac > hi:
        _fail("valeur_hors_bornes", where)
    return frac


def evaluate_click_qc(payload) -> dict:
    """Évalue des mesures déclarées. Ne mute pas ``payload``."""
    _scan_forbidden(payload)
    _exact_keys(payload, _TOP_KEYS, "racine")
    version = payload["schema_version"]
    if not isinstance(version, int) or version != SCHEMA_VERSION:
        _fail("schema_version_invalide", repr(version))
    asset_id = _id(payload["asset_id"], "asset_id")
    duration = _bounded(_rational(payload["duration_s"], "duration_s"),
                         Fraction(0), DURATION_MAX, "duration_s", True)
    window = _bounded(_rational(payload["window_s"], "window_s"),
                       WINDOW_MIN, WINDOW_MAX, "window_s")
    if window > duration:
        _fail("fenetre_superieure_duree", "window_s")

    raw_segments, raw_events = payload["segments"], payload["events"]
    if not isinstance(raw_segments, list) or not 1 <= len(raw_segments) <= MAX_SEGMENTS:
        _fail("segments_hors_bornes", "1..256 segments mesurés requis")
    if not isinstance(raw_events, list) or len(raw_events) > MAX_EVENTS:
        _fail("evenements_hors_bornes", "0..1000 événements")

    segments, seg_ids = [], set()
    prev_end = None
    for i, raw in enumerate(raw_segments):
        where = f"segments[{i}]"
        _exact_keys(raw, _SEGMENT_KEYS, where)
        sid = _id(raw["segment_id"], where)
        if sid in seg_ids:
            _fail("segment_duplique", sid)
        seg_ids.add(sid)
        start = _bounded(_rational(raw["start_s"], where), Fraction(0), duration, where)
        end = _bounded(_rational(raw["end_s"], where), Fraction(0), duration, where)
        if end <= start:
            _fail("segment_vide_ou_inverse", sid)
        if prev_end is not None and start < prev_end:
            _fail("segments_desordonnes_ou_chevauchants", sid)
        prev_end = end
        segments.append((sid, start, end))

    events, event_ids, seen_signatures = [], set(), set()
    prev_start = prev_end_ev = None
    for i, raw in enumerate(raw_events):
        where = f"events[{i}]"
        _exact_keys(raw, _EVENT_KEYS, where)
        eid = _id(raw["event_id"], where)
        if eid in event_ids:
            _fail("evenement_duplique", eid)
        event_ids.add(eid)
        etype = raw["type"]
        if etype not in TYPES:
            _fail("type_inconnu", repr(etype))
        start = _rational(raw["start_s"], where)
        dur = _rational(raw["duration_s"], where)
        amp = _bounded(_rational(raw["amplitude"], where),
                       Fraction(0), Fraction(1), where, True)
        lo, hi = TYPE_DURATION[etype]
        _bounded(dur, lo, hi, where, lo_exclusive=(etype != "coupure"))
        if start < 0 or start + dur > duration:
            _fail("evenement_hors_duree", eid)
        signature = (etype, start)
        if signature in seen_signatures:
            _fail("evenement_duplique", eid)
        seen_signatures.add(signature)
        if prev_start is not None and start < prev_start:
            _fail("evenements_desordonnes", eid)
        if prev_end_ev is not None and start < prev_end_ev:
            _fail("evenements_chevauchants", eid)
        if not any(s <= start and start + dur <= e for _, s, e in segments):
            _fail("evenement_hors_segment_mesure", eid)
        prev_start, prev_end_ev = start, start + dur
        events.append({"event_id": eid, "type": etype, "start": start,
                       "duration": dur, "end": start + dur, "amplitude": amp})

    # --- Calculs exacts -------------------------------------------------
    per_type = {}
    for etype in TYPES:
        subset = [e for e in events if e["type"] == etype]
        per_type[etype] = {
            "count": len(subset),
            "duration_s": _fmt(sum((e["duration"] for e in subset), Fraction(0))),
            "max_amplitude": _fmt(max((e["amplitude"] for e in subset),
                                      default=Fraction(0))),
        }
    total_duration = sum((e["duration"] for e in events), Fraction(0))
    coverage = sum((e - s for _, s, e in segments), Fraction(0))
    coverage_ratio = coverage / duration

    # Pire fenêtre : [début d'événement, début+fenêtre), compté au début.
    worst_count, worst_window_start = 0, None
    starts = [e["start"] for e in events]
    j = 0
    for i, start in enumerate(starts):
        j = max(j, i)
        while j < len(starts) and starts[j] < start + window:
            j += 1
        if j - i > worst_count:
            worst_count, worst_window_start = j - i, start
    density = Fraction(worst_count) / window  # événements/seconde, exact

    worst = None
    if events:
        # Pire : amplitude, puis durée, puis le plus tôt, puis id.
        worst = sorted(events, key=lambda e: (-e["amplitude"], -e["duration"],
                                              e["start"], e["event_id"]))[0]

    # --- Avertissements bornés (troncature signalée) --------------------
    warnings = []
    if coverage < duration:
        warnings.append("couverture_partielle")
    if density > DENSITE_REVOIR:
        warnings.append("densite_elevee")
    for e in events:
        if e["amplitude"] >= AMP_ELEVEE:
            warnings.append(f"amplitude_elevee:{e['event_id']}")
        if e["type"] == "coupure" and e["duration"] >= COUPURE_LONGUE:
            warnings.append(f"coupure_longue:{e['event_id']}")
    for a, b in zip(events, events[1:]):
        if b["start"] == a["end"]:
            warnings.append(f"evenements_adjacents:{a['event_id']}:{b['event_id']}")

    # --- Verdict calculé (seuils fixes) ---------------------------------
    reasons = []
    critique = (
        (worst is not None and worst["amplitude"] >= AMP_CRITIQUE)
        or any(e["type"] == "coupure" and e["duration"] >= COUPURE_CRITIQUE
               for e in events)
        or density > DENSITE_CRITIQUE
        or total_duration / duration > RATIO_DUREE_CRITIQUE)
    a_revoir = bool(events) and (
        (worst is not None and worst["amplitude"] >= AMP_ELEVEE)
        or any(e["type"] == "coupure" and e["duration"] >= COUPURE_LONGUE
               for e in events)
        or density > DENSITE_REVOIR
        or total_duration / duration > RATIO_DUREE_REVOIR)
    if critique:
        verdict = "non_conforme"
        reasons.append("seuil_critique_atteint")
    elif coverage_ratio < COUVERTURE_MINIMALE:
        verdict = "indetermine"
        reasons.append("couverture_insuffisante_pour_conclure")
    elif a_revoir:
        verdict = "a_revoir"
        reasons.append("seuil_revue_atteint")
    elif coverage < duration:
        verdict = "a_revoir"
        reasons.append("couverture_partielle")
    else:
        verdict = "conforme"
        reasons.append("aucun_seuil_atteint_sur_couverture_complete")

    proposals = [{
        "action": "revue_humaine",
        "event_id": e["event_id"], "type": e["type"],
        "start_s": _fmt(e["start"]), "end_s": _fmt(e["end"]),
        "suggestion": _SUGGESTION[e["type"]],
        "appliquee": False, "automatique": False,
    } for e in events]

    return {
        "schema_version": SCHEMA_VERSION,
        "asset_id": asset_id,
        "provenance": "declaree_non_verifiee",
        "duration_s": _fmt(duration),
        "window_s": _fmt(window),
        "coverage_s": _fmt(coverage),
        "coverage_ratio": _fmt(coverage_ratio),
        "event_count": len(events),
        "per_type": per_type,
        "total_event_duration_s": _fmt(total_duration),
        "worst_window": {
            "start_s": None if worst_window_start is None else _fmt(worst_window_start),
            "event_count": worst_count,
            "density_per_s": _fmt(density),
        },
        "worst_event": None if worst is None else {
            "event_id": worst["event_id"], "type": worst["type"],
            "start_s": _fmt(worst["start"]), "duration_s": _fmt(worst["duration"]),
            "amplitude": _fmt(worst["amplitude"]),
        },
        "verdict": verdict,
        "verdict_reasons": reasons,
        "warnings": warnings[:MAX_WARNINGS],
        "warnings_total": len(warnings),
        "warnings_truncated": len(warnings) > MAX_WARNINGS,
        "review_proposals": proposals[:MAX_PROPOSALS],
        "review_proposals_total": len(proposals),
        "review_proposals_truncated": len(proposals) > MAX_PROPOSALS,
        "applied": False,
    }


def _strict_equal(a, b) -> bool:
    """Égalité typée : ``1.0``, ``1`` et ``True`` ne se confondent pas."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return set(a) == set(b) and all(_strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_strict_equal(x, y) for x, y in zip(a, b))
    return a == b


def validate_report_dict(payload, report) -> dict:
    """Relecture fail-closed : le rapport doit égaler exactement, types
    compris, le recalcul depuis l'entrée déclarée (forgé refusé)."""
    expected = evaluate_click_qc(copy.deepcopy(payload))
    if not _strict_equal(report, expected):
        _fail("rapport_non_conforme_au_recalcul")
    return report
