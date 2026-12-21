"""QC déclaratif des transitions d'un montage — logique pure, fail-closed.

Prototype catalogue YourCut AI (non câblé, aucun produit, aucun MCP).
Contrat complet : ``docs/catalogue/transition-qc-sim.md``.

Principes :
- Entrée déclarative uniquement : aucun média analysé, aucun chemin libre,
  aucune correction automatique, aucune modification du montage.
- Temps en frames entières exactes ; cadence en fraction exacte
  (numérateur/dénominateur). Tout flottant est refusé (ambigu).
- Types de transition fermés ; champs fermés à tous les niveaux.
- Refus nommés (``TransitionQcError`` avec code) pour l'invalide structurel ;
  alertes nommées bornées pour les écarts de politique.
- Sortie = proposition de revue seulement (``applied=False`` toujours).
- Non-mutation de l'entrée, idempotence, calculs exacts (``Fraction``).
"""
from __future__ import annotations

import re
from fractions import Fraction

__all__ = [
    "TRANSITION_TYPES", "HANDLE_POLICIES", "MAX_TRANSITIONS", "MAX_WARNINGS",
    "TransitionQcError", "evaluate_transition_qc",
]

TRANSITION_TYPES = (
    "cut", "dissolve", "fade_to_black", "fade_to_white",
    "wipe", "slide", "zoom", "dip_to_color",
)
HANDLE_POLICIES = ("warn", "fail")

MAX_TRANSITIONS = 512
MAX_WARNINGS = 100
MAX_TIMELINE_FRAMES = 10_000_000
MAX_DURATION_FRAMES = 100_000
MAX_HANDLE_FRAMES = 1_000_000
MAX_FPS_PART = 100_000  # couvre les cadences NTSC exactes (30000/1001…)

_TOP_KEYS = frozenset({"timeline_duration_frames", "fps", "policy", "transitions"})
_FPS_KEYS = frozenset({"numerator", "denominator"})
_POLICY_KEYS = frozenset({
    "min_duration_frames", "max_duration_frames", "min_gap_frames",
    "max_density_per_minute", "max_same_type_permille", "handle_policy",
})
_TRANSITION_KEYS = frozenset({
    "id", "type", "start_frame", "duration_frames",
    "handle_before_frames", "handle_after_frames",
    "clip_before_id", "clip_after_id",
})
# Clés interdites où qu'elles apparaissent (avant le contrôle d'inconnu,
# pour un refus nommé explicite plutôt qu'un simple « champ inconnu »).
_FORBIDDEN_AUTO = frozenset({
    "auto_fix", "autofix", "auto_correct", "correction", "apply", "applied",
    "fix", "repair",
})
_FORBIDDEN_PATH = frozenset({
    "path", "file", "filepath", "file_path", "url", "uri", "src", "source_path",
    "secret", "token", "password", "api_key",
})
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

_SUGGESTIONS = {
    "duree_trop_courte": "Allonger manuellement la transition ou accepter l'écart.",
    "duree_trop_longue": "Raccourcir manuellement la transition ou accepter l'écart.",
    "cut_duree_non_nulle": "Un cut devrait durer 0 frame ; vérifier le type déclaré.",
    "transition_sans_duree": "Transition non-cut de durée 0 ; vérifier le type déclaré.",
    "poignee_avant_insuffisante": "Augmenter la poignée du plan précédent ou raccourcir.",
    "poignee_apres_insuffisante": "Augmenter la poignée du plan suivant ou raccourcir.",
    "ecart_trop_faible": "Espacer manuellement les transitions rapprochées.",
    "transition_en_bord": "Transition collée au début/fin de la timeline ; vérifier.",
    "densite_trop_elevee": "Réduire manuellement la fréquence des transitions.",
    "type_dominant": "Varier manuellement les types de transition.",
}


class TransitionQcError(ValueError):
    """Refus nommé du contrat (fail-closed). ``code`` est stable et testé."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


def _fail(code: str, detail: str = "") -> None:
    # Détail borné : ne jamais recopier une valeur énorme dans l'erreur.
    raise TransitionQcError(code, detail[:120])


def _scan_forbidden(node, depth: int = 0) -> None:
    """Refuse flottants, clés de correction auto et clés de chemin/secret."""
    if depth > 8:
        _fail("imbrication_trop_profonde")
    if isinstance(node, float):
        _fail("flottant_ambigu", repr(node))
    if isinstance(node, dict):
        for key, value in node.items():
            if not isinstance(key, str):
                _fail("cle_non_texte", repr(key))
            low = key.lower()
            if low in _FORBIDDEN_AUTO:
                _fail("correction_automatique_interdite", key)
            if low in _FORBIDDEN_PATH:
                _fail("chemin_ou_secret_interdit", key)
            _scan_forbidden(value, depth + 1)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _scan_forbidden(value, depth + 1)


def _exact_keys(obj, expected: frozenset, where: str) -> dict:
    if not isinstance(obj, dict):
        _fail("objet_attendu", where)
    keys = set(obj)
    unknown = keys - expected
    if unknown:
        _fail("champ_inconnu", f"{where}.{sorted(unknown)[0]}")
    missing = expected - keys
    if missing:
        _fail("champ_manquant", f"{where}.{sorted(missing)[0]}")
    return obj


def _int(value, where: str, lo: int, hi: int) -> int:
    # type() is int exclut bool (sous-classe) : booléen déguisé refusé.
    if type(value) is not int:
        _fail("entier_exact_attendu", where)
    if not lo <= value <= hi:
        _fail("valeur_hors_bornes", f"{where}={value}")
    return value


def _opaque_id(value, where: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        _fail("identifiant_opaque_invalide", where)
    return value


def _frac_str(fr: Fraction) -> str:
    return f"{fr.numerator}/{fr.denominator}"


def evaluate_transition_qc(payload) -> dict:
    """Évalue le QC déclaratif. Ne mute jamais ``payload``.

    Lève ``TransitionQcError`` (code nommé) si le contrat est violé ;
    sinon retourne une proposition de revue (jamais appliquée).
    """
    _scan_forbidden(payload)
    top = _exact_keys(payload, _TOP_KEYS, "racine")

    timeline = _int(top["timeline_duration_frames"], "timeline_duration_frames",
                    1, MAX_TIMELINE_FRAMES)
    fps_obj = _exact_keys(top["fps"], _FPS_KEYS, "fps")
    fps_num = _int(fps_obj["numerator"], "fps.numerator", 1, MAX_FPS_PART)
    fps_den = _int(fps_obj["denominator"], "fps.denominator", 1, MAX_FPS_PART)
    fps = Fraction(fps_num, fps_den)
    if not Fraction(1) <= fps <= Fraction(240):
        _fail("cadence_hors_bornes", _frac_str(fps))

    pol = _exact_keys(top["policy"], _POLICY_KEYS, "policy")
    p_min = _int(pol["min_duration_frames"], "policy.min_duration_frames",
                 0, MAX_DURATION_FRAMES)
    p_max = _int(pol["max_duration_frames"], "policy.max_duration_frames",
                 0, MAX_DURATION_FRAMES)
    p_gap = _int(pol["min_gap_frames"], "policy.min_gap_frames",
                 0, MAX_TIMELINE_FRAMES)
    p_density = _int(pol["max_density_per_minute"],
                     "policy.max_density_per_minute", 1, 10_000)
    p_permille = _int(pol["max_same_type_permille"],
                      "policy.max_same_type_permille", 1, 1000)
    handle_policy = pol["handle_policy"]
    if handle_policy not in HANDLE_POLICIES:
        _fail("politique_poignees_inconnue", repr(handle_policy))
    if p_min > p_max:
        _fail("politique_durees_incoherente", f"min={p_min} max={p_max}")

    raw = top["transitions"]
    if not isinstance(raw, list):
        _fail("liste_attendue", "transitions")
    if len(raw) > MAX_TRANSITIONS:
        _fail("trop_de_transitions", str(len(raw)))

    transitions = []
    seen_ids = set()
    prev_start = prev_end = None
    for i, item in enumerate(raw):
        where = f"transitions[{i}]"
        obj = _exact_keys(item, _TRANSITION_KEYS, where)
        tid = _opaque_id(obj["id"], f"{where}.id")
        if tid in seen_ids:
            _fail("identifiant_duplique", tid)
        seen_ids.add(tid)
        ttype = obj["type"]
        if ttype not in TRANSITION_TYPES:
            _fail("type_transition_inconnu", repr(ttype))
        start = _int(obj["start_frame"], f"{where}.start_frame",
                     0, MAX_TIMELINE_FRAMES)
        duration = _int(obj["duration_frames"], f"{where}.duration_frames",
                        0, MAX_DURATION_FRAMES)
        handle_before = _int(obj["handle_before_frames"],
                             f"{where}.handle_before_frames", 0, MAX_HANDLE_FRAMES)
        handle_after = _int(obj["handle_after_frames"],
                            f"{where}.handle_after_frames", 0, MAX_HANDLE_FRAMES)
        clip_before = _opaque_id(obj["clip_before_id"], f"{where}.clip_before_id")
        clip_after = _opaque_id(obj["clip_after_id"], f"{where}.clip_after_id")
        if clip_before == clip_after:
            _fail("plans_adjacents_identiques", tid)
        if start >= timeline or start + duration > timeline:
            _fail("transition_hors_duree", tid)
        if prev_start is not None:
            if start <= prev_start:
                _fail("transitions_non_ordonnees", tid)
            if start < prev_end:
                _fail("transitions_chevauchantes", tid)
        prev_start, prev_end = start, start + duration
        transitions.append({
            "id": tid, "type": ttype, "start": start, "duration": duration,
            "handle_before": handle_before, "handle_after": handle_after,
        })

    # --- Alertes nommées (bornées, total exact, troncature signalée) ---
    alerts: list[dict] = []

    def alert(code: str, severity: str, tid, detail: str) -> None:
        alerts.append({"code": code, "severity": severity,
                       "transition_id": tid, "detail": detail})

    counts = {t: 0 for t in TRANSITION_TYPES}
    durations = {t: 0 for t in TRANSITION_TYPES}
    for idx, tr in enumerate(transitions):
        counts[tr["type"]] += 1
        durations[tr["type"]] += tr["duration"]
        d, tid = tr["duration"], tr["id"]
        if tr["type"] == "cut":
            if d != 0:
                alert("cut_duree_non_nulle", "warn", tid, f"duree={d}")
        else:
            if d == 0:
                alert("transition_sans_duree", "warn", tid, "duree=0")
            elif d < p_min:
                alert("duree_trop_courte", "warn", tid, f"duree={d} min={p_min}")
            if d > p_max:
                sev = "fail" if d > 2 * p_max else "warn"
                alert("duree_trop_longue", sev, tid, f"duree={d} max={p_max}")
            # Poignée requise de chaque côté : moitié arrondie au supérieur.
            required = -(-d // 2)
            sev = "fail" if handle_policy == "fail" else "warn"
            if tr["handle_before"] < required:
                alert("poignee_avant_insuffisante", sev, tid,
                      f"declaree={tr['handle_before']} requise={required}")
            if tr["handle_after"] < required:
                alert("poignee_apres_insuffisante", sev, tid,
                      f"declaree={tr['handle_after']} requise={required}")
        if tr["start"] == 0 or tr["start"] + d == timeline:
            alert("transition_en_bord", "warn", tid, f"debut={tr['start']}")
        if idx > 0:
            gap = tr["start"] - (transitions[idx - 1]["start"]
                                 + transitions[idx - 1]["duration"])
            if gap < p_gap:
                alert("ecart_trop_faible", "warn", tid,
                      f"ecart={gap} min={p_gap}")

    total = len(transitions)
    timeline_minutes = Fraction(timeline, 1) / (fps * 60)
    density = Fraction(total, 1) / timeline_minutes if total else Fraction(0)
    if density > p_density:
        sev = "fail" if density > 2 * p_density else "warn"
        alert("densite_trop_elevee", sev, None,
              f"densite_par_minute={_frac_str(density)} max={p_density}")
    if total:
        for ttype in TRANSITION_TYPES:
            share_permille = counts[ttype] * 1000 // total
            if counts[ttype] and share_permille > p_permille:
                alert("type_dominant", "warn", None,
                      f"type={ttype} part_permille={share_permille} "
                      f"max={p_permille}")

    severities = {a["severity"] for a in alerts}
    if "fail" in severities:
        verdict = "non_conforme"
    elif alerts:
        verdict = "a_revoir"
    else:
        verdict = "conforme"

    total_duration = sum(durations.values())
    truncated = len(alerts) > MAX_WARNINGS
    shown = alerts[:MAX_WARNINGS]
    return {
        "kind": "transition_qc_review_proposal",
        "applied": False,
        "auto_correction": False,
        "verdict": verdict,
        "timeline_duration_frames": timeline,
        "fps": _frac_str(fps),
        "transition_count": total,
        "counts_by_type": counts,
        "duration_frames_by_type": durations,
        "duration_seconds_by_type": {
            t: _frac_str(Fraction(durations[t], 1) / fps)
            for t in TRANSITION_TYPES
        },
        "total_transition_frames": total_duration,
        "timeline_share_permille": total_duration * 1000 // timeline,
        "density_per_minute": _frac_str(density),
        "alerts": shown,
        "alerts_total": len(alerts),
        "alerts_truncated": truncated,
        "review_proposals": [
            {"code": a["code"], "transition_id": a["transition_id"],
             "action": "revoir_manuellement",
             "suggestion": _SUGGESTIONS[a["code"]], "applied": False}
            for a in shown
        ],
    }
