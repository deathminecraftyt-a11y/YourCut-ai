"""Prototype — contrat détection de redondances de script IA (logique pure).

Analyse *déclarative* d'un script déjà segmenté par l'hôte : répétitions
exactes (empreinte normalisée déclarée identique) ou proches (similarités
par paires déclarées par l'hôte, en permille entier), segments/phrases
trop longs et densité d'information déclarée trop élevée.

Aucune analyse linguistique réelle n'est prétendue : ce module ne lit
aucun texte (le texte brut est refusé), ne réécrit rien, ne supprime
aucun segment et ne désigne aucun segment pour suppression automatique.
Confiance : « déclaré non vérifié ». Sortie : proposition d'alertes pour
revue humaine seulement ; toute coupe future exige un plan exact, un
aperçu et une approbation humaine, hors de ce prototype.

Fail-closed : champs inconnus, chemins, demandes de réécriture ou de
suppression automatique, booléens déguisés en entiers, flottants (même
intégraux), similarités hors bornes, paires dupliquées/conflictuelles
(asymétrie), identifiants dupliqués, ordre non monotone : refus nommés,
sans résultat partiel et sans écho des valeurs rejetées.
"""
from __future__ import annotations

import re

MAX_SEGMENTS = 200
MAX_SIMILARITIES = 5000
MAX_ALERTS = 100
MAX_GROUPS = 50
MAX_WORDS_PER_SEGMENT = 5000
MAX_DURATION_MS = 3_600_000
MAX_ORDER = 100_000
MAX_WINDOW = 50

ROLES = frozenset({
    "intro", "body", "transition", "recap", "conclusion",
    "call_to_action", "quote", "other",
})

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# Empreinte normalisée déclarée : hexadécimal minuscule, sans préfixe.
_FINGERPRINT_RE = re.compile(r"^[a-f0-9]{16,128}$")

_TOP_KEYS = frozenset({"segments", "similarities", "policy"})
_SEGMENT_REQUIRED = frozenset({
    "id", "order", "word_count", "role",
    "longest_sentence_words", "information_units",
})
_SEGMENT_OPTIONAL = frozenset({"duration_ms", "fingerprint"})
_POLICY_KEYS = frozenset({
    "similarity_threshold_permille", "comparison_window",
    "max_segment_words", "max_sentence_words",
    "max_information_density_permille", "exempt_roles",
})
_PAIR_KEYS = frozenset({"a", "b", "similarity_permille"})

# Champs interdits par nature (refus nommés spécifiques). Le nom du champ
# rejeté n'est jamais renvoyé en écho : seul le code l'est.
_FORBIDDEN_KEYS = {
    "text": "raw_text_not_accepted",
    "raw_text": "raw_text_not_accepted",
    "transcript": "raw_text_not_accepted",
    "rewrite": "auto_rewrite_forbidden",
    "auto_rewrite": "auto_rewrite_forbidden",
    "rewritten_text": "auto_rewrite_forbidden",
    "delete": "auto_delete_forbidden",
    "auto_delete": "auto_delete_forbidden",
    "remove_segments": "auto_delete_forbidden",
    "segments_to_delete": "auto_delete_forbidden",
    "apply": "auto_apply_forbidden",
    "path": "path_forbidden",
    "file": "path_forbidden",
    "file_path": "path_forbidden",
    "output_path": "path_forbidden",
    "url": "path_forbidden",
}


class Refusal(Exception):
    """Refus nommé fail-closed ; ne porte jamais la valeur rejetée."""

    def __init__(self, code: str, field: str | None = None):
        super().__init__(code)
        self.code = code
        self.field = field


def _refuse(code: str, field: str | None = None):
    raise Refusal(code, field)


def _check_keys(obj, required, optional, field):
    if type(obj) is not dict:
        _refuse("expected_object", field)
    if len(obj) > 32:  # anti-abus avant tout parcours
        _refuse("unknown_field", field)
    for key in obj:
        if type(key) is not str:
            _refuse("unknown_field", field)
        if key in _FORBIDDEN_KEYS:
            _refuse(_FORBIDDEN_KEYS[key], field)
        if key not in required and key not in optional:
            _refuse("unknown_field", field)
    for key in required:
        if key not in obj:
            _refuse("missing_field", key)


def _int(value, field, low, high):
    # type() is int exclut bool (sous-classe) et les flottants intégraux.
    if type(value) is not int:
        _refuse("expected_exact_integer", field)
    if not low <= value <= high:
        _refuse("integer_out_of_bounds", field)
    return value


def _path_like(value: str) -> bool:
    return any(c in value for c in "/\\") or ".." in value or "\x00" in value


def _segment_id(value, field="id"):
    if type(value) is not str:
        _refuse("expected_opaque_id", field)
    if len(value) > 64:  # bornage avant tout balayage
        _refuse("invalid_opaque_id", field)
    if _path_like(value):
        _refuse("path_like_value_refused", field)
    if not _ID_RE.match(value):
        _refuse("invalid_opaque_id", field)
    return value


def _validate_policy(policy):
    _check_keys(policy, _POLICY_KEYS, frozenset(), "policy")
    threshold = _int(policy["similarity_threshold_permille"],
                     "similarity_threshold_permille", 100, 1000)
    window = _int(policy["comparison_window"], "comparison_window",
                  1, MAX_WINDOW)
    max_segment = _int(policy["max_segment_words"], "max_segment_words",
                       10, MAX_WORDS_PER_SEGMENT)
    max_sentence = _int(policy["max_sentence_words"], "max_sentence_words",
                        5, 1000)
    max_density = _int(policy["max_information_density_permille"],
                       "max_information_density_permille", 100, 1000)
    if max_sentence > max_segment:
        _refuse("policy_incoherent", "max_sentence_words")
    exempt = policy["exempt_roles"]
    if type(exempt) is not list or len(exempt) > len(ROLES):
        _refuse("invalid_exempt_roles", "exempt_roles")
    seen = set()
    for role in exempt:
        if type(role) is not str or role not in ROLES or role in seen:
            _refuse("invalid_exempt_roles", "exempt_roles")
        seen.add(role)
    return {
        "threshold": threshold, "window": window,
        "max_segment_words": max_segment, "max_sentence_words": max_sentence,
        "max_density_permille": max_density, "exempt_roles": frozenset(seen),
    }


def _validate_segments(segments):
    if type(segments) is not list:
        _refuse("expected_segment_list", "segments")
    if not segments:
        _refuse("empty_segments", "segments")
    if len(segments) > MAX_SEGMENTS:
        _refuse("too_many_segments", "segments")
    out, seen_ids, prev_order = [], set(), None
    for seg in segments:
        _check_keys(seg, _SEGMENT_REQUIRED, _SEGMENT_OPTIONAL, "segments")
        sid = _segment_id(seg["id"])
        if sid in seen_ids:
            _refuse("duplicate_segment_id", "id")
        seen_ids.add(sid)
        order = _int(seg["order"], "order", 0, MAX_ORDER)
        if prev_order is not None and order <= prev_order:
            _refuse("order_not_monotone", "order")
        prev_order = order
        words = _int(seg["word_count"], "word_count",
                     1, MAX_WORDS_PER_SEGMENT)
        sentence = _int(seg["longest_sentence_words"],
                        "longest_sentence_words", 1, MAX_WORDS_PER_SEGMENT)
        if sentence > words:
            _refuse("sentence_longer_than_segment",
                    "longest_sentence_words")
        units = _int(seg["information_units"], "information_units",
                     0, MAX_WORDS_PER_SEGMENT)
        if units > words:
            _refuse("information_units_exceed_words", "information_units")
        role = seg["role"]
        if type(role) is not str or len(role) > 32:
            _refuse("invalid_role", "role")
        if _path_like(role):
            _refuse("path_like_value_refused", "role")
        if role not in ROLES:
            _refuse("invalid_role", "role")
        duration = None
        if "duration_ms" in seg:
            duration = _int(seg["duration_ms"], "duration_ms",
                            1, MAX_DURATION_MS)
        fingerprint = None
        if "fingerprint" in seg:
            fp = seg["fingerprint"]
            if type(fp) is not str or len(fp) > 128:
                _refuse("invalid_fingerprint", "fingerprint")
            if _path_like(fp):
                _refuse("path_like_value_refused", "fingerprint")
            if not _FINGERPRINT_RE.match(fp):
                # Couvre majuscules/espaces : empreinte non normalisée.
                _refuse("fingerprint_not_normalized", "fingerprint")
            fingerprint = fp
        out.append({
            "id": sid, "order": order, "word_count": words, "role": role,
            "longest_sentence_words": sentence, "information_units": units,
            "duration_ms": duration, "fingerprint": fingerprint,
            "position": len(out),
        })
    return out


def _validate_similarities(similarities, segments, window):
    if type(similarities) is not list:
        _refuse("expected_similarity_list", "similarities")
    if len(similarities) > MAX_SIMILARITIES:
        _refuse("too_many_similarities", "similarities")
    by_id = {s["id"]: s for s in segments}
    declared = {}  # (pos_a, pos_b) -> permille, pos_a < pos_b
    for pair in similarities:
        _check_keys(pair, _PAIR_KEYS, frozenset(), "similarities")
        a = _segment_id(pair["a"], "a")
        b = _segment_id(pair["b"], "b")
        if a == b:
            _refuse("self_similarity_pair", "similarities")
        if a not in by_id or b not in by_id:
            _refuse("unknown_segment_in_pair", "similarities")
        sim = _int(pair["similarity_permille"], "similarity_permille",
                   0, 1000)
        pa, pb = by_id[a]["position"], by_id[b]["position"]
        if pa > pb:
            # Forme non canonique : une seule direction admise, sinon
            # l'asymétrie déclarée devient indétectable proprement.
            _refuse("non_canonical_pair_order", "similarities")
        if pb - pa > window:
            _refuse("similarity_outside_window", "similarities")
        key = (pa, pb)
        if key in declared:
            if declared[key] == sim:
                _refuse("duplicate_similarity_pair", "similarities")
            _refuse("conflicting_similarity_pair", "similarities")
        declared[key] = sim
    return declared


def _severity_similarity(permille: int) -> str:
    if permille >= 980:
        return "high"
    if permille >= 900:
        return "medium"
    return "low"


def _severity_ratio(value: int, limit: int) -> str:
    # Comparaisons entières exactes, aucun flottant.
    if value >= 2 * limit:
        return "high"
    if 2 * value >= 3 * limit:
        return "medium"
    return "low"


def _groups(segments, edges):
    """Groupes en liaison complète, glouton déterministe, sans enchaînement.

    Un segment ne rejoint un groupe que s'il est relié (>= seuil) à
    *chaque* membre actuel : A-B et B-C sans A-C ne fusionnent jamais
    A, B, C. L'arête B-C reste visible comme alerte de paire. Le glouton
    n'est pas optimal en théorie ; il est déterministe et documenté.
    """
    neighbours = {s["position"]: set() for s in segments}
    for (pa, pb) in edges:
        neighbours[pa].add(pb)
        neighbours[pb].add(pa)
    assigned, groups = set(), []
    for seg in segments:
        pos = seg["position"]
        if pos in assigned or not neighbours[pos]:
            continue
        members = [pos]
        for cand in segments:
            cp = cand["position"]
            if cp == pos or cp in assigned:
                continue
            if all(cp in neighbours[m] for m in members):
                members.append(cp)
        if len(members) >= 2:
            assigned.update(members)
            sims = [edges[(min(x, y), max(x, y))]
                    for i, x in enumerate(members) for y in members[i + 1:]]
            fps = {segments[m]["fingerprint"] for m in members}
            groups.append({
                "segment_ids": [segments[m]["id"] for m in members],
                "min_similarity_permille": min(sims),
                "exact_fingerprint": len(fps) == 1 and None not in fps,
                "severity": _severity_similarity(min(sims)),
                "recommendation": "human_review_redundancy_group",
            })
    return groups


def analyze(request) -> dict:
    """Analyse déclarative ; retourne une proposition ou un refus nommé."""
    try:
        return _analyze(request)
    except Refusal as exc:
        # Aucun résultat partiel, aucune valeur rejetée en écho.
        return {"status": "refused", "code": exc.code, "field": exc.field,
                "applied": False}


def _analyze(request) -> dict:
    _check_keys(request, _TOP_KEYS, frozenset(), None)
    policy = _validate_policy(request["policy"])
    segments = _validate_segments(request["segments"])
    declared = _validate_similarities(
        request["similarities"], segments, policy["window"])
    exempt = policy["exempt_roles"]
    threshold, window = policy["threshold"], policy["window"]

    # Cohérence empreinte/similarité, avant toute exemption de rôle.
    for (pa, pb), sim in declared.items():
        fa, fb = segments[pa]["fingerprint"], segments[pb]["fingerprint"]
        if fa is not None and fa == fb and sim != 1000:
            _refuse("fingerprint_similarity_conflict", "similarities")

    # Arêtes de redondance dans la fenêtre, hors rôles exemptés.
    edges, sources = {}, {}
    compared, possible, exempt_skipped = set(), 0, 0
    for pa, seg_a in enumerate(segments):
        for pb in range(pa + 1, min(len(segments), pa + window + 1)):
            possible += 1
            seg_b = segments[pb]
            fp_exact = (seg_a["fingerprint"] is not None
                        and seg_a["fingerprint"] == seg_b["fingerprint"])
            if (pa, pb) not in declared and not fp_exact:
                continue
            if seg_a["role"] in exempt or seg_b["role"] in exempt:
                exempt_skipped += 1
                continue
            compared.add((pa, pb))
            sim = 1000 if fp_exact else declared[(pa, pb)]
            if sim >= threshold:
                edges[(pa, pb)] = sim
                sources[(pa, pb)] = (
                    "fingerprint_and_declared" if fp_exact
                    and (pa, pb) in declared else
                    "fingerprint" if fp_exact else "declared_similarity")

    alerts = []
    for (pa, pb), sim in sorted(edges.items()):
        alerts.append({
            "type": "redundancy_pair",
            "segment_ids": [segments[pa]["id"], segments[pb]["id"]],
            "similarity_permille": sim,
            "source": sources[(pa, pb)],
            "exact": sim == 1000,
            "severity": _severity_similarity(sim),
            "recommendation": "human_review_redundancy_pair",
            "_pos": pa,
        })
    counters = {"redundancy_pairs": len(edges), "long_segments": 0,
                "long_sentences": 0, "high_density_segments": 0}
    for seg in segments:
        # L'exemption de rôle ne masque ni longueur ni densité.
        if seg["word_count"] > policy["max_segment_words"]:
            counters["long_segments"] += 1
            alerts.append({
                "type": "long_segment", "segment_ids": [seg["id"]],
                "word_count": seg["word_count"],
                "max_segment_words": policy["max_segment_words"],
                "severity": _severity_ratio(
                    seg["word_count"], policy["max_segment_words"]),
                "recommendation": "human_review_long_segment",
                "_pos": seg["position"],
            })
        if seg["longest_sentence_words"] > policy["max_sentence_words"]:
            counters["long_sentences"] += 1
            alerts.append({
                "type": "long_sentence", "segment_ids": [seg["id"]],
                "longest_sentence_words": seg["longest_sentence_words"],
                "max_sentence_words": policy["max_sentence_words"],
                "severity": _severity_ratio(
                    seg["longest_sentence_words"],
                    policy["max_sentence_words"]),
                "recommendation": "human_review_long_sentence",
                "_pos": seg["position"],
            })
        # Densité exacte par produits croisés ; permille rapporté = plancher.
        if (seg["information_units"] * 1000
                > policy["max_density_permille"] * seg["word_count"]):
            counters["high_density_segments"] += 1
            alerts.append({
                "type": "high_information_density",
                "segment_ids": [seg["id"]],
                "information_units": seg["information_units"],
                "word_count": seg["word_count"],
                "density_permille_floor": (
                    seg["information_units"] * 1000 // seg["word_count"]),
                "max_information_density_permille":
                    policy["max_density_permille"],
                "severity": _severity_ratio(
                    seg["information_units"] * 1000,
                    policy["max_density_permille"] * seg["word_count"]),
                "recommendation": "human_review_information_density",
                "_pos": seg["position"],
            })

    type_rank = {"redundancy_pair": 0, "long_segment": 1,
                 "long_sentence": 2, "high_information_density": 3}
    alerts.sort(key=lambda a: (a["_pos"], type_rank[a["type"]],
                               a["segment_ids"]))
    for alert in alerts:
        del alert["_pos"]
    groups = _groups(segments, edges)
    counters["redundancy_groups"] = len(groups)

    total_alerts, total_groups = len(alerts), len(groups)
    return {
        "status": "proposal_only",
        # Jamais « safe » : l'absence d'alerte ne vaut que sur les
        # données déclarées, dans la fenêtre, au seuil choisi.
        "verdict": ("review_required" if total_alerts
                    else "no_alert_on_declared_data"),
        "confidence": "declared_unverified",
        "applied": False,
        "auto_rewrite": False,
        "auto_delete": False,
        "segments_designated_for_deletion": [],
        "future_cut_requires": [
            "exact_plan", "preview", "human_approval"],
        "threshold_permille": threshold,
        "comparison_window": window,
        "coverage": {
            "segments": len(segments),
            "segments_without_fingerprint": sum(
                1 for s in segments if s["fingerprint"] is None),
            "possible_pairs_in_window": possible,
            "compared_pairs": len(compared),
            "exempt_pairs_skipped": exempt_skipped,
        },
        "counters": counters,
        "alerts": alerts[:MAX_ALERTS],
        "alerts_total": total_alerts,
        "alerts_truncated": total_alerts > MAX_ALERTS,
        "alerts_omitted": max(0, total_alerts - MAX_ALERTS),
        "groups": groups[:MAX_GROUPS],
        "groups_total": total_groups,
        "groups_truncated": total_groups > MAX_GROUPS,
        "groups_omitted": max(0, total_groups - MAX_GROUPS),
    }
