"""Contrat simulé « structure musicale déclarative IA » — logique pure.

But : définir ce qu'une IA peut proposer à partir d'une structure
musicale DÉJÀ DÉCRITE par l'hôte (sections intro / couplet / refrain /
pont / outro, énergie et confiance déclarées, frontières déclarées),
et ce qui doit être refusé, AVANT tout branchement moteur.

Frontières strictes du prototype :
- aucun audio réel n'est lu, aucun fichier, aucun chemin : l'asset est
  référencé par un ``asset_id`` opaque, la structure est déclarée par
  l'hôte et marquée « déclaré non vérifié » dans toute sortie ;
- aucune structure n'est détectée, aucune œuvre ni artiste n'est
  identifié (les champs d'identification sont refusés nommément) ;
- aucune coupe n'est appliquée, aucune section n'est désignée pour
  suppression automatique : la sortie est une PROPOSITION (manifeste,
  points de coupe candidats aux frontières déclarées, sélection
  bornée). Une coupe future exigerait un plan exact, un aperçu et une
  approbation humaine — hors de ce prototype ;
- ne duplique pas les zones voisines : analyse audio générale,
  beat-sync, génération musique/effets, séparation stems, événements
  audio, marqueurs/chapitres.

Exactitude : durées, bornes, énergie, confiance, tempo et scores sont
des rationnels exacts ``{"num": int, "den": int}`` canoniques
(``fractions.Fraction`` en interne) ; un entier exact est aussi
accepté en entrée. Aucun float accepté (un float n'est pas exact ;
NaN/Inf refusés par construction), aucun float en sortie, aucun
booléen déguisé en nombre.

Fail-closed : schémas versionnés obligatoires, clés inconnues
refusées partout, ensembles fermés (types de section, usages,
licences, tonalités), sections ordonnées non chevauchantes dans la
durée, bornes anti-abus. Tout refus est total et nommé
(``MusicStructureError.code``) : aucun résultat partiel trompeur.
"""

from __future__ import annotations

import re
from fractions import Fraction
from math import gcd

HOST_SCHEMA = "yourcut.music-structure.host/1"
REQUEST_SCHEMA = "yourcut.music-structure.request/1"
PROPOSAL_SCHEMA = "yourcut.music-structure.proposal/1"

SECTION_TYPES = ("intro", "couplet", "refrain", "pont", "outro")
USAGES = ("montage_court", "fond", "coupe_candidate")
LICENCES = ("libre", "domaine_public", "sous_licence", "inconnue")

_RACINES = (
    "do", "do_diese", "re", "re_diese", "mi", "fa",
    "fa_diese", "sol", "sol_diese", "la", "la_diese", "si",
)
KEYS = tuple(
    f"{racine}_{mode}" for racine in _RACINES for mode in ("majeur", "mineur")
)

# Poids de type dans le score de frontière (rationnels, recalculés).
TYPE_WEIGHTS = {
    "intro": Fraction(1, 2),
    "couplet": Fraction(3, 5),
    "refrain": Fraction(1, 1),
    "pont": Fraction(4, 5),
    "outro": Fraction(1, 2),
}
# score = 1/2*confiance_moyenne + 3/10*poids_type_moyen + 1/5*delta_energie
_SCORE_W_CONFIDENCE = Fraction(1, 2)
_SCORE_W_TYPE = Fraction(3, 10)
_SCORE_W_ENERGY_DELTA = Fraction(1, 5)

MAX_SECTIONS = 64
MAX_CANDIDATES_LIMIT = 32
DEFAULT_MAX_CANDIDATES = 16
MAX_DURATION = Fraction(14400)          # 4 h
MAX_RATIONAL_PART = 1_000_000_000
TEMPO_MIN = Fraction(20)
TEMPO_MAX = Fraction(300)
LOW_CONFIDENCE = Fraction(1, 2)
VERY_SHORT_SECTION = Fraction(1)        # < 1 s : avertissement
MAX_LISTED_GAPS = 32
MAX_LISTED_SKIPPED = 16
MAX_REVIEW = 8

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

# Clés dangereuses refusées nommément, avant le refus générique
# « clé inconnue », pour que l'appelant sache exactement pourquoi.
_FORBIDDEN_KEYS = {
    "auto_cut": "auto_cut_forbidden",
    "apply": "auto_cut_forbidden",
    "apply_now": "auto_cut_forbidden",
    "cut_now": "auto_cut_forbidden",
    "delete_sections": "auto_delete_forbidden",
    "remove_sections": "auto_delete_forbidden",
    "sections_to_delete": "auto_delete_forbidden",
    "identify_work": "identification_forbidden",
    "identify": "identification_forbidden",
    "artist": "identification_forbidden",
    "artiste": "identification_forbidden",
    "title": "identification_forbidden",
    "titre": "identification_forbidden",
    "work": "identification_forbidden",
    "oeuvre": "identification_forbidden",
    "path": "path_forbidden",
    "file_path": "path_forbidden",
    "audio_path": "path_forbidden",
    "file": "path_forbidden",
    "url": "path_forbidden",
    "secret": "secret_forbidden",
    "token": "secret_forbidden",
    "api_key": "secret_forbidden",
}

_HOST_KEYS = {
    "schema", "asset_id", "duration", "sections",
    "tempo_bpm", "key", "licence",
}
_SECTION_KEYS = {
    "section_id", "type", "start", "end", "energy", "confidence",
}
_REQUEST_KEYS = {
    "schema", "usage", "target_duration", "preferred_types",
    "edge_margin", "max_candidates",
}


class MusicStructureError(ValueError):
    """Refus nommé du contrat (fail-closed, aucun résultat partiel)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code: str, message: str):
    raise MusicStructureError(code, message)


def _check_keys(obj, allowed: set, where: str) -> None:
    if not isinstance(obj, dict):
        _refuse("not_an_object", f"{where} doit être un objet")
    for key in obj:
        if not isinstance(key, str):
            _refuse("invalid_key", f"{where} : clé non textuelle refusée")
        if key in _FORBIDDEN_KEYS:
            _refuse(_FORBIDDEN_KEYS[key],
                    f"{where} : champ « {key} » interdit dans ce contrat")
        if key not in allowed:
            _refuse("unknown_field", f"{where} : champ inconnu « {key} »")


def _parse_rational(value, field: str) -> Fraction:
    """Rationnel exact : entier (hors booléen) ou {num, den} canonique."""
    if isinstance(value, bool):
        _refuse("bool_not_number", f"{field} : booléen refusé comme nombre")
    if isinstance(value, float):
        _refuse("float_not_exact",
                f"{field} : flottant refusé, rationnel exact requis")
    if isinstance(value, int):
        if abs(value) > MAX_RATIONAL_PART:
            _refuse("rational_out_of_bounds", f"{field} : entier trop grand")
        return Fraction(value)
    if isinstance(value, dict):
        _check_keys(value, {"num", "den"}, field)
        if set(value) != {"num", "den"}:
            _refuse("rational_incomplete",
                    f"{field} : rationnel {{num, den}} requis")
        num, den = value["num"], value["den"]
        for part_name, part in (("num", num), ("den", den)):
            if isinstance(part, bool) or not isinstance(part, int):
                _refuse("rational_part_not_int",
                        f"{field}.{part_name} : entier requis")
            if abs(part) > MAX_RATIONAL_PART:
                _refuse("rational_out_of_bounds",
                        f"{field}.{part_name} : borne anti-abus dépassée")
        if den <= 0:
            _refuse("rational_denominator",
                    f"{field} : dénominateur strictement positif requis")
        if gcd(abs(num), den) != 1:
            _refuse("rational_not_canonical",
                    f"{field} : rationnel non réduit refusé")
        return Fraction(num, den)
    _refuse("not_a_rational", f"{field} : rationnel exact requis")


def _rat(value: Fraction) -> dict:
    return {"num": value.numerator, "den": value.denominator}


def _parse_id(value, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        _refuse("invalid_opaque_id",
                f"{field} : identifiant opaque requis "
                "(lettres/chiffres/_/-, 64 max, aucun chemin)")
    return value


def _parse_closed(value, allowed: tuple, field: str, code: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        _refuse(code, f"{field} : valeur hors ensemble fermé {list(allowed)}")
    return value


def _validate_host(host) -> dict:
    _check_keys(host, _HOST_KEYS, "hôte")
    if host.get("schema") != HOST_SCHEMA:
        _refuse("bad_host_schema", f"schema hôte requis : {HOST_SCHEMA}")
    for required in ("asset_id", "duration", "sections", "licence"):
        if required not in host:
            _refuse("missing_field", f"hôte : champ requis manquant « {required} »")

    asset_id = _parse_id(host["asset_id"], "asset_id")
    duration = _parse_rational(host["duration"], "duration")
    if duration <= 0 or duration > MAX_DURATION:
        _refuse("duration_out_of_bounds",
                "duration : strictement positive, 4 h maximum")
    licence = _parse_closed(host["licence"], LICENCES, "licence",
                            "unknown_licence")

    tempo = None
    if "tempo_bpm" in host and host["tempo_bpm"] is not None:
        tempo = _parse_rational(host["tempo_bpm"], "tempo_bpm")
        if tempo < TEMPO_MIN or tempo > TEMPO_MAX:
            _refuse("tempo_out_of_bounds", "tempo_bpm déclaré : [20, 300]")
    key = None
    if "key" in host and host["key"] is not None:
        key = _parse_closed(host["key"], KEYS, "key", "unknown_key")

    raw_sections = host["sections"]
    if not isinstance(raw_sections, list):
        _refuse("sections_not_a_list", "sections : liste requise")
    if not raw_sections:
        _refuse("no_sections", "sections : au moins une section déclarée")
    if len(raw_sections) > MAX_SECTIONS:
        _refuse("too_many_sections",
                f"sections : {MAX_SECTIONS} maximum (borne anti-abus)")

    sections = []
    seen_ids = set()
    seen_spans = set()
    prev_end = None
    prev_start = None
    for index, raw in enumerate(raw_sections):
        where = f"sections[{index}]"
        _check_keys(raw, _SECTION_KEYS, where)
        if set(raw) != _SECTION_KEYS:
            _refuse("missing_field", f"{where} : champs requis {_SECTION_KEYS}")
        section_id = _parse_id(raw["section_id"], f"{where}.section_id")
        if section_id in seen_ids:
            _refuse("duplicate_section_id",
                    f"{where} : section_id dupliqué « {section_id} »")
        seen_ids.add(section_id)
        stype = _parse_closed(raw["type"], SECTION_TYPES, f"{where}.type",
                              "unknown_section_type")
        start = _parse_rational(raw["start"], f"{where}.start")
        end = _parse_rational(raw["end"], f"{where}.end")
        energy = _parse_rational(raw["energy"], f"{where}.energy")
        confidence = _parse_rational(raw["confidence"],
                                      f"{where}.confidence")
        if end <= start:
            _refuse("section_inverted",
                    f"{where} : fin strictement après début requis")
        if start < 0 or end > duration:
            _refuse("section_outside_duration",
                    f"{where} : section hors de la durée déclarée")
        if not (0 <= energy <= 1):
            _refuse("energy_out_of_bounds", f"{where}.energy : [0, 1]")
        if not (0 <= confidence <= 1):
            _refuse("confidence_out_of_bounds",
                    f"{where}.confidence : [0, 1]")
        span = (start, end, stype)
        if span in seen_spans:
            _refuse("duplicate_section",
                    f"{where} : section dupliquée (bornes et type)")
        seen_spans.add(span)
        if prev_start is not None and start < prev_start:
            _refuse("sections_unordered",
                    "sections : ordre chronologique requis")
        if prev_end is not None and start < prev_end:
            _refuse("sections_overlapping",
                    "sections : chevauchement refusé")
        prev_start, prev_end = start, end
        sections.append({
            "section_id": section_id, "type": stype,
            "start": start, "end": end,
            "energy": energy, "confidence": confidence,
        })

    return {
        "asset_id": asset_id, "duration": duration, "licence": licence,
        "tempo_bpm": tempo, "key": key, "sections": sections,
    }


def _validate_request(request, duration: Fraction) -> dict:
    _check_keys(request, _REQUEST_KEYS, "demande")
    if request.get("schema") != REQUEST_SCHEMA:
        _refuse("bad_request_schema",
                f"schema demande requis : {REQUEST_SCHEMA}")
    if "usage" not in request:
        _refuse("missing_field", "demande : champ requis manquant « usage »")
    usage = _parse_closed(request["usage"], USAGES, "usage", "unknown_usage")

    target = None
    if "target_duration" in request and request["target_duration"] is not None:
        target = _parse_rational(request["target_duration"],
                                  "target_duration")
        if target <= 0 or target > MAX_DURATION:
            _refuse("target_out_of_bounds",
                    "target_duration : strictement positive, 4 h maximum")

    preferred = []
    if "preferred_types" in request and request["preferred_types"] is not None:
        raw_pref = request["preferred_types"]
        if not isinstance(raw_pref, list):
            _refuse("preferred_not_a_list", "preferred_types : liste requise")
        if len(raw_pref) > len(SECTION_TYPES):
            _refuse("too_many_preferred",
                    "preferred_types : borne anti-abus dépassée")
        for item in raw_pref:
            ptype = _parse_closed(item, SECTION_TYPES, "preferred_types",
                                  "unknown_section_type")
            if ptype in preferred:
                _refuse("duplicate_preferred_type",
                        f"preferred_types : doublon « {ptype} »")
            preferred.append(ptype)

    margin = Fraction(0)
    if "edge_margin" in request and request["edge_margin"] is not None:
        margin = _parse_rational(request["edge_margin"], "edge_margin")
        if margin < 0:
            _refuse("edge_margin_negative", "edge_margin : >= 0 requis")
        if margin > duration / 2:
            _refuse("edge_margin_too_large",
                    "edge_margin : au plus la moitié de la durée")

    max_candidates = DEFAULT_MAX_CANDIDATES
    if "max_candidates" in request and request["max_candidates"] is not None:
        raw_max = request["max_candidates"]
        if isinstance(raw_max, bool) or not isinstance(raw_max, int):
            _refuse("max_candidates_not_int",
                    "max_candidates : entier requis (booléen refusé)")
        if not (1 <= raw_max <= MAX_CANDIDATES_LIMIT):
            _refuse("max_candidates_out_of_bounds",
                    f"max_candidates : [1, {MAX_CANDIDATES_LIMIT}]")
        max_candidates = raw_max

    return {
        "usage": usage, "target_duration": target,
        "preferred_types": preferred, "edge_margin": margin,
        "max_candidates": max_candidates,
    }


def _section_out(section: dict) -> dict:
    return {
        "section_id": section["section_id"],
        "type": section["type"],
        "start": _rat(section["start"]),
        "end": _rat(section["end"]),
        "duration": _rat(section["end"] - section["start"]),
        "energy": _rat(section["energy"]),
        "confidence": _rat(section["confidence"]),
        "confiance_statut": "declare_non_verifie",
    }


def propose_music_structure(host, request) -> dict:
    """Proposition seulement : manifeste + candidats + sélection bornée.

    N'applique aucune coupe, ne désigne aucune section à supprimer,
    ne lit aucun audio. Idempotent et sans mutation des entrées.
    """
    h = _validate_host(host)
    r = _validate_request(request, h["duration"])
    sections = h["sections"]
    duration = h["duration"]
    warnings = []

    def warn(code, **detail):
        entry = {"code": code}
        entry.update(detail)
        warnings.append(entry)

    warn("structure_declaree_non_verifiee")
    warn("licence_declaree_non_verifiee", licence=h["licence"])
    if h["licence"] == "inconnue":
        warn("licence_inconnue_a_confirmer")

    # --- Couverture et trous (tête, entre sections, queue) ---
    covered = sum((s["end"] - s["start"] for s in sections), Fraction(0))
    gaps = []
    cursor = Fraction(0)
    for s in sections:
        if s["start"] > cursor:
            gaps.append((cursor, s["start"]))
        cursor = max(cursor, s["end"])
    if cursor < duration:
        gaps.append((cursor, duration))
    gap_total = sum((b - a for a, b in gaps), Fraction(0))
    if gaps:
        warn("trous_dans_structure", count=len(gaps),
             total_duration=_rat(gap_total))
    if covered < duration:
        warn("couverture_partielle",
             coverage_ratio=_rat(covered / duration))

    per_type = []
    for stype in SECTION_TYPES:
        of_type = [s for s in sections if s["type"] == stype]
        per_type.append({
            "type": stype,
            "count": len(of_type),
            "total_duration": _rat(
                sum((s["end"] - s["start"] for s in of_type), Fraction(0))),
        })

    low_conf = [s for s in sections if s["confidence"] < LOW_CONFIDENCE]
    if low_conf:
        warn("confiance_faible", count=len(low_conf),
             section_ids=[s["section_id"] for s in low_conf[:MAX_LISTED_SKIPPED]])
    very_short = [s for s in sections
                  if s["end"] - s["start"] < VERY_SHORT_SECTION]
    if very_short:
        warn("sections_tres_courtes", count=len(very_short),
             section_ids=[s["section_id"]
                          for s in very_short[:MAX_LISTED_SKIPPED]])

    # --- Points de coupe candidats aux frontières déclarées ---
    boundaries = {}  # temps -> {"left": section|None, "right": section|None}
    for s in sections:
        if s["end"] < duration:
            boundaries.setdefault(s["end"], {"left": None, "right": None})
            boundaries[s["end"]]["left"] = s
        if s["start"] > 0:
            boundaries.setdefault(s["start"], {"left": None, "right": None})
            boundaries[s["start"]]["right"] = s

    margin = r["edge_margin"]
    candidates = []
    excluded_edge = 0
    for time in sorted(boundaries):
        if time < margin or time > duration - margin:
            excluded_edge += 1
            continue
        left = boundaries[time]["left"]
        right = boundaries[time]["right"]
        adjacent = [s for s in (left, right) if s is not None]
        mean_conf = (sum((s["confidence"] for s in adjacent), Fraction(0))
                     / len(adjacent))
        mean_weight = (sum((TYPE_WEIGHTS[s["type"]] for s in adjacent),
                           Fraction(0)) / len(adjacent))
        if left is not None and right is not None:
            energy_delta = abs(right["energy"] - left["energy"])
        else:
            energy_delta = Fraction(0)
        score = (_SCORE_W_CONFIDENCE * mean_conf
                 + _SCORE_W_TYPE * mean_weight
                 + _SCORE_W_ENERGY_DELTA * energy_delta)
        candidates.append({
            "time": time, "score": score,
            "left": left, "right": right,
            "mean_confidence": mean_conf, "mean_type_weight": mean_weight,
            "energy_delta": energy_delta,
        })
    if excluded_edge:
        warn("candidats_exclus_bords", count=excluded_edge,
             edge_margin=_rat(margin))
    if not candidates:
        warn("aucun_point_de_coupe_candidat")

    candidates.sort(key=lambda c: (-c["score"], c["time"]))
    total_candidates = len(candidates)
    kept = candidates[:r["max_candidates"]]
    truncated_candidates = total_candidates - len(kept)
    if truncated_candidates:
        warn("candidats_tronques", total=total_candidates,
             returned=len(kept), truncated=truncated_candidates)

    candidates_out = []
    for rank, c in enumerate(kept, start=1):
        candidates_out.append({
            "rank": rank,
            "time": _rat(c["time"]),
            "score": _rat(c["score"]),
            "score_components": {
                "confiance_moyenne": _rat(c["mean_confidence"]),
                "poids_type_moyen": _rat(c["mean_type_weight"]),
                "delta_energie": _rat(c["energy_delta"]),
                "formule": "1/2*confiance + 3/10*poids_type "
                           "+ 1/5*delta_energie",
            },
            "left_section_id": c["left"]["section_id"] if c["left"] else None,
            "left_type": c["left"]["type"] if c["left"] else None,
            "right_section_id": (c["right"]["section_id"]
                                 if c["right"] else None),
            "right_type": c["right"]["type"] if c["right"] else None,
            "applied": False,
        })

    # --- Sélection bornée (proposition, jamais suppression) ---
    preferred = r["preferred_types"]
    if preferred and not any(s["type"] in preferred for s in sections):
        warn("types_preferes_absents", preferred_types=list(preferred))

    def rank_key(s):
        pref = 0 if s["type"] in preferred else 1
        if r["usage"] == "fond":
            energy_key = s["energy"]            # fond : énergie basse d'abord
        elif r["usage"] == "montage_court":
            energy_key = -s["energy"]           # court : énergie haute d'abord
        else:                                   # coupe_candidate
            energy_key = Fraction(0)            # confiance d'abord
        return (pref, energy_key, -s["confidence"],
                s["start"], s["section_id"])

    ranked = sorted(sections, key=rank_key)
    rank_of = {s["section_id"]: i + 1 for i, s in enumerate(ranked)}
    target = r["target_duration"]
    selected, skipped = [], []
    selected_total = Fraction(0)
    if target is not None and target > duration:
        warn("cible_superieure_duree", target_duration=_rat(target),
             duration=_rat(duration))
    for s in ranked:
        span = s["end"] - s["start"]
        if target is None or selected_total + span <= target:
            selected.append(s)
            selected_total += span
        else:
            skipped.append(s)
    if skipped:
        warn("sections_non_retenues_cible", count=len(skipped),
             section_ids=[s["section_id"]
                          for s in skipped[:MAX_LISTED_SKIPPED]],
             listed=min(len(skipped), MAX_LISTED_SKIPPED))
    shortfall = None
    if target is not None:
        shortfall = target - selected_total
        if shortfall > 0:
            warn("cible_non_atteinte", shortfall=_rat(shortfall),
                 selected_total=_rat(selected_total))
        if not selected:
            warn("aucune_section_ne_tient_dans_cible")

    selected_chrono = sorted(selected, key=lambda s: (s["start"],
                                                      s["section_id"]))
    selected_out = []
    for s in selected_chrono:
        entry = _section_out(s)
        entry["rank"] = rank_of[s["section_id"]]
        entry["preferred_type"] = s["type"] in preferred
        selected_out.append(entry)

    # --- Recommandations de revue bornées ---
    review = [
        {"code": "confirmer_structure_declaree", "priorite": 1},
        {"code": "confirmer_licence", "priorite": 1},
    ]
    if candidates_out:
        review.append({"code": "ecouter_points_de_coupe_candidats",
                       "priorite": 2})
    if gaps:
        review.append({"code": "verifier_trous_structure", "priorite": 2})
    if low_conf:
        review.append({"code": "verifier_sections_confiance_faible",
                       "priorite": 2})
    if h["licence"] == "inconnue":
        review.append({"code": "resoudre_licence_inconnue", "priorite": 1})
    review.sort(key=lambda item: (item["priorite"], item["code"]))
    review = review[:MAX_REVIEW]

    warnings.sort(key=lambda w: (w["code"], str(sorted(w.items()))))

    return {
        "schema": PROPOSAL_SCHEMA,
        "statut": "proposition_seulement",
        "applied": False,
        "auto_cut": False,
        "etape_suivante": "plan_exact_apercu_approbation_humaine_requis",
        "confiance_statut": "declare_non_verifie",
        "asset_id": h["asset_id"],
        "duration": _rat(duration),
        "licence": h["licence"],
        "tempo_bpm": _rat(h["tempo_bpm"]) if h["tempo_bpm"] is not None else None,
        "key": h["key"],
        "usage": r["usage"],
        "target_duration": _rat(target) if target is not None else None,
        "edge_margin": _rat(margin),
        "manifest": {
            "sections": [_section_out(s) for s in sections],
            "covered_duration": _rat(covered),
            "coverage_ratio": _rat(covered / duration),
            "gaps": {
                "total": len(gaps),
                "returned": min(len(gaps), MAX_LISTED_GAPS),
                "truncated": max(0, len(gaps) - MAX_LISTED_GAPS),
                "items": [
                    {"start": _rat(a), "end": _rat(b),
                     "duration": _rat(b - a)}
                    for a, b in gaps[:MAX_LISTED_GAPS]
                ],
            },
            "duration_per_type": per_type,
        },
        "cut_candidates": {
            "boundaries_total": total_candidates + excluded_edge,
            "total": total_candidates,
            "returned": len(candidates_out),
            "truncated": truncated_candidates,
            "excluded_edge": excluded_edge,
            "items": candidates_out,
        },
        "selection": {
            "selected_total_duration": _rat(selected_total),
            "shortfall": _rat(shortfall) if shortfall is not None else None,
            "selected": selected_out,
            "non_retenues_count": len(skipped),
        },
        "warnings": warnings,
        "review_recommendations": review,
    }
