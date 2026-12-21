"""Contrat QC déclaratif de dynamique loudness par segments — prototype pur.

Zone : ``yourcut/catalogue/loudness_dynamics_qc_sim/``.

Ce module ne lit aucun audio, ne mesure rien, ne normalise rien et
n'applique aucune correction. Il reçoit des segments *déjà mesurés*
ailleurs (LUFS court terme et crête déclarés, ou silence déclaré
explicitement), vérifie le contrat de façon fail-closed, calcule des
statistiques exactes (``fractions.Fraction``) et rend une *proposition
de revue* — jamais appliquée (``appliquee`` vaut toujours ``False``).

Contrat d'entrée (``yourcut.loudness-dynamics-qc.v1``) ::

    {
      "schema": "yourcut.loudness-dynamics-qc.v1",
      "duration_ms": 12000,
      "target": {
        "target_lufs": "-16",
        "tolerance_lu": "2",
        "max_adjacent_jump_lu": "6",
        "max_true_peak_dbtp": "-1"
      },
      "segments": [
        {"id": "intro", "start_ms": 0, "end_ms": 4000,
         "kind": "mesure", "short_term_lufs": "-17.5",
         "true_peak_dbtp": "-3"},
        {"id": "pause", "start_ms": 4000, "end_ms": 6000,
         "kind": "silence", "short_term_lufs": None,
         "true_peak_dbtp": None}
      ]
    }

Rationnels exacts : un nombre déclaré est un ``int``, une ``Fraction``
ou une chaîne décimale bornée (``-17.5``, 3 décimales max) ou fraction
(``-35/2``). Les ``float`` sont refusés (ambigus : 0.1 n'est pas 1/10),
les booléens déguisés aussi. Les sorties rationnelles sont des chaînes
``num/den`` réduites (ou entier seul), jamais des flottants.

Définitions documentées :
- médiane pondérée par la durée : segments mesurés triés par LUFS
  croissant, première valeur dont la durée cumulée atteint au moins la
  moitié de la durée mesurée totale (médiane basse pondérée).
- moyenne pondérée : moyenne *arithmétique* des LUFS pondérée par la
  durée. Ce n'est PAS un loudness intégré (pas de somme d'énergie, pas
  de gating) et le champ le dit dans son nom.
- saut de raccord : écart LUFS entre deux segments mesurés consécutifs
  *contigus* (``end_ms`` du premier == ``start_ms`` du suivant). Un écart
  par-dessus un trou ou un silence est rapporté comme transition, pas
  comme saut de raccord, et ne décide pas du critère sauts.
- plage cible : ``[target_lufs - tolerance_lu, target_lufs +
  tolerance_lu]``, bornes incluses.
"""

from __future__ import annotations

import re
from fractions import Fraction

SCHEMA = "yourcut.loudness-dynamics-qc.v1"

# Bornes dures du contrat.
MAX_DURATION_MS = 86_400_000          # 24 h
MAX_SEGMENTS = 512
MAX_ID_LEN = 64
LUFS_MIN, LUFS_MAX = Fraction(-80), Fraction(10)
PEAK_MIN, PEAK_MAX = Fraction(-80), Fraction(12)
TARGET_MIN, TARGET_MAX = Fraction(-60), Fraction(0)
TOLERANCE_MAX = Fraction(20)
JUMP_MAX = Fraction(40)
CEILING_MIN, CEILING_MAX = Fraction(-20), Fraction(12)
# Incohérence déclarée : une crête très inférieure au LUFS court terme
# du même segment est physiquement invraisemblable (marge de 6 dB pour
# laisser passer les écarts de pondération fréquentielle).
PEAK_BELOW_LUFS_MARGIN = Fraction(6)
SHORT_SEGMENT_MS = 3_000              # avertissement seulement
LONG_SEGMENT_MS = 60_000              # avertissement seulement

# Bornes de sortie : toute troncature est signalée, jamais silencieuse.
MAX_TRANSITIONS_OUT = 100
MAX_IDS_OUT = 50
MAX_WARNINGS_OUT = 20
MAX_ACTIONS_OUT = 50

_REQUEST_KEYS = {"schema", "duration_ms", "target", "segments"}
_TARGET_KEYS = {
    "target_lufs", "tolerance_lu", "max_adjacent_jump_lu",
    "max_true_peak_dbtp",
}
_SEGMENT_KEYS = {
    "id", "start_ms", "end_ms", "kind", "short_term_lufs",
    "true_peak_dbtp",
}
_KINDS = {"mesure", "silence"}

# Clés interdites nommément, où qu'elles apparaissent (récursif).
_FORBIDDEN_PATH_KEYS = {
    "path", "chemin", "file", "fichier", "filename", "url", "uri",
    "input", "output", "source_path", "output_path",
}
_FORBIDDEN_AUTO_KEYS = {
    "apply", "appliquer", "auto_correct", "autocorrect",
    "correction", "correction_automatique", "normalize", "normaliser",
    "normalisation", "loudnorm", "gain", "gain_db", "target_gain_db",
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_DECIMAL_RE = re.compile(r"^-?\d{1,4}(?:\.\d{1,3})?$")
_FRACTION_RE = re.compile(r"^(-?\d{1,6})/(\d{1,6})$")
_PATH_VALUE_RE = re.compile(
    r"(://|^[~/]|^\.\.?/|[A-Za-z]:[\\/]|\\|\.(wav|mp3|flac|aac|m4a|ogg)$)",
    re.IGNORECASE,
)


class LoudnessDynamicsContractError(ValueError):
    """Refus nommé du contrat (fail-closed). ``code`` est stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def _refuse(code: str, message: str) -> None:
    raise LoudnessDynamicsContractError(code, message)


_MAX_SCAN_DEPTH = 8
_MAX_SCAN_NODES = 10_000


def _scan_forbidden(node: object, where: str, _depth: int = 0,
                    _budget: list | None = None) -> None:
    """Refuse chemins et demandes de correction automatique, en profondeur.

    Borné : profondeur et nombre de nœuds plafonnés, pour qu'une
    structure hostile soit refusée nommément au lieu de saturer la pile.
    """
    if _budget is None:
        _budget = [_MAX_SCAN_NODES]
    _budget[0] -= 1
    if _depth > _MAX_SCAN_DEPTH or _budget[0] < 0:
        _refuse("structure_trop_grande",
                f"{where}: profondeur ou taille au-delà des bornes")
    if type(node) is dict:
        for key, value in node.items():
            if type(key) is not str:
                _refuse("cle_non_texte", f"{where}: clé non textuelle {key!r}")
            lowered = key.lower()
            if lowered in _FORBIDDEN_PATH_KEYS:
                _refuse("chemin_interdit", f"{where}: champ chemin {key!r}")
            if lowered in _FORBIDDEN_AUTO_KEYS:
                _refuse(
                    "correction_automatique_interdite",
                    f"{where}: champ {key!r} — ce contrat ne corrige rien",
                )
            _scan_forbidden(value, f"{where}.{key}", _depth + 1, _budget)
    elif type(node) is list:
        for i, value in enumerate(node):
            _scan_forbidden(value, f"{where}[{i}]", _depth + 1, _budget)
    elif type(node) is str:
        if _PATH_VALUE_RE.search(node):
            _refuse("chemin_interdit", f"{where}: valeur ressemblant à un chemin")


def _exact_keys(obj: object, expected: set, where: str) -> dict:
    if type(obj) is not dict:
        _refuse("type_invalide", f"{where}: objet attendu, reçu {type(obj).__name__}")
    keys = set(obj)
    unknown = keys - expected
    if unknown:
        _refuse("champ_inconnu", f"{where}: champs inconnus {sorted(unknown)}")
    missing = expected - keys
    if missing:
        _refuse("champ_manquant", f"{where}: champs manquants {sorted(missing)}")
    return obj


def _int_ms(value: object, where: str) -> int:
    if type(value) is bool:
        _refuse("booleen_deguise", f"{where}: booléen refusé comme entier")
    if type(value) is not int:
        _refuse("type_invalide", f"{where}: entier ms attendu, reçu {value!r}")
    return value


def _rational(value: object, where: str) -> Fraction:
    """Rationnel exact borné ; float et booléen refusés nommément."""
    if type(value) is bool:
        _refuse("booleen_deguise", f"{where}: booléen refusé comme nombre")
    if type(value) is float:
        _refuse(
            "flottant_ambigu",
            f"{where}: float refusé, déclarer une chaîne décimale exacte",
        )
    if type(value) is int:
        if abs(value) > 10_000:
            _refuse("valeur_hors_bornes", f"{where}: entier trop grand {value}")
        return Fraction(value)
    if type(value) is Fraction:
        if abs(value.numerator) > 10**7 or value.denominator > 10**6:
            _refuse("valeur_hors_bornes", f"{where}: fraction trop grande")
        return value
    if type(value) is str:
        if _DECIMAL_RE.match(value):
            return Fraction(value)
        m = _FRACTION_RE.match(value)
        if m:
            if int(m.group(2)) == 0:
                _refuse("rationnel_invalide", f"{where}: dénominateur nul")
            return Fraction(int(m.group(1)), int(m.group(2)))
        _refuse(
            "rationnel_invalide",
            f"{where}: {value!r} n'est pas un décimal borné ni une fraction",
        )
    _refuse("type_invalide", f"{where}: nombre déclaré attendu, reçu {value!r}")


def _bounded(value: Fraction, lo: Fraction, hi: Fraction, where: str) -> Fraction:
    if not lo <= value <= hi:
        _refuse(
            "valeur_hors_bornes",
            f"{where}: {_fmt(value)} hors [{_fmt(lo)}, {_fmt(hi)}]",
        )
    return value


def _fmt(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _parse_target(raw: object) -> dict:
    target = _exact_keys(raw, _TARGET_KEYS, "target")
    parsed = {
        "target_lufs": _bounded(
            _rational(target["target_lufs"], "target.target_lufs"),
            TARGET_MIN, TARGET_MAX, "target.target_lufs"),
        "tolerance_lu": _bounded(
            _rational(target["tolerance_lu"], "target.tolerance_lu"),
            Fraction(0), TOLERANCE_MAX, "target.tolerance_lu"),
        "max_adjacent_jump_lu": _bounded(
            _rational(target["max_adjacent_jump_lu"],
                      "target.max_adjacent_jump_lu"),
            Fraction(0), JUMP_MAX, "target.max_adjacent_jump_lu"),
        "max_true_peak_dbtp": _bounded(
            _rational(target["max_true_peak_dbtp"],
                      "target.max_true_peak_dbtp"),
            CEILING_MIN, CEILING_MAX, "target.max_true_peak_dbtp"),
    }
    return parsed


def _parse_segments(raw: object, duration_ms: int) -> list:
    if type(raw) is not list:
        _refuse("type_invalide", "segments: liste attendue")
    if not raw:
        _refuse("segments_vides", "segments: au moins un segment requis")
    if len(raw) > MAX_SEGMENTS:
        _refuse(
            "trop_de_segments",
            f"segments: {len(raw)} > plafond {MAX_SEGMENTS}",
        )
    segments = []
    seen_ids = set()
    seen_intervals = set()
    prev = None
    for i, item in enumerate(raw):
        where = f"segments[{i}]"
        seg = _exact_keys(item, _SEGMENT_KEYS, where)
        seg_id = seg["id"]
        if type(seg_id) is not str or not _ID_RE.match(seg_id):
            _refuse("id_invalide", f"{where}.id: {seg_id!r}")
        if seg_id in seen_ids:
            _refuse("segment_duplique", f"{where}.id: {seg_id!r} en double")
        seen_ids.add(seg_id)
        start = _int_ms(seg["start_ms"], f"{where}.start_ms")
        end = _int_ms(seg["end_ms"], f"{where}.end_ms")
        if start < 0 or end > duration_ms:
            _refuse(
                "segment_hors_duree",
                f"{where}: [{start}, {end}] hors [0, {duration_ms}]",
            )
        if end <= start:
            _refuse(
                "mesure_incoherente",
                f"{where}: end_ms ({end}) <= start_ms ({start})",
            )
        if (start, end) in seen_intervals:
            _refuse("segment_duplique", f"{where}: intervalle en double")
        seen_intervals.add((start, end))
        if prev is not None:
            if start < prev["start_ms"]:
                _refuse(
                    "segments_non_ordonnes",
                    f"{where}: début {start} avant le segment précédent",
                )
            if start < prev["end_ms"]:
                _refuse(
                    "segments_chevauchants",
                    f"{where}: début {start} < fin précédente {prev['end_ms']}",
                )
        kind = seg["kind"]
        if type(kind) is not str or kind not in _KINDS:
            _refuse("kind_invalide", f"{where}.kind: {kind!r}")
        lufs_raw, peak_raw = seg["short_term_lufs"], seg["true_peak_dbtp"]
        if kind == "silence":
            if lufs_raw is not None or peak_raw is not None:
                _refuse(
                    "mesure_incoherente",
                    f"{where}: silence déclaré avec des valeurs numériques",
                )
            lufs = peak = None
        else:
            if lufs_raw is None or peak_raw is None:
                _refuse(
                    "mesure_absente_non_declaree",
                    f"{where}: mesure sans LUFS/crête — déclarer "
                    "kind='silence' si c'est un silence",
                )
            lufs = _bounded(
                _rational(lufs_raw, f"{where}.short_term_lufs"),
                LUFS_MIN, LUFS_MAX, f"{where}.short_term_lufs")
            peak = _bounded(
                _rational(peak_raw, f"{where}.true_peak_dbtp"),
                PEAK_MIN, PEAK_MAX, f"{where}.true_peak_dbtp")
            if peak < lufs - PEAK_BELOW_LUFS_MARGIN:
                _refuse(
                    "mesure_incoherente",
                    f"{where}: crête {_fmt(peak)} dBTP très inférieure au "
                    f"LUFS {_fmt(lufs)} du même segment",
                )
        parsed = {
            "id": seg_id, "start_ms": start, "end_ms": end,
            "duration_ms": end - start, "kind": kind,
            "lufs": lufs, "peak": peak,
        }
        segments.append(parsed)
        prev = parsed
    return segments


def _capped(items: list, cap: int) -> tuple:
    return items[:cap], len(items) > cap, len(items)


def build_review(request: object) -> dict:
    """Valide la demande et rend le rapport QC + proposition de revue.

    Fonction pure : n'écrit rien, ne mute pas ``request``, même entrée
    → même sortie. Lève ``LoudnessDynamicsContractError`` (code nommé)
    sur toute violation du contrat.
    """
    _scan_forbidden(request, "request")
    req = _exact_keys(request, _REQUEST_KEYS, "request")
    if req["schema"] != SCHEMA:
        _refuse("schema_invalide", f"schema: {req['schema']!r} != {SCHEMA!r}")
    duration_ms = _int_ms(req["duration_ms"], "duration_ms")
    if not 1 <= duration_ms <= MAX_DURATION_MS:
        _refuse(
            "valeur_hors_bornes",
            f"duration_ms: {duration_ms} hors [1, {MAX_DURATION_MS}]",
        )
    target = _parse_target(req["target"])
    segments = _parse_segments(req["segments"], duration_ms)

    measured = [s for s in segments if s["kind"] == "mesure"]
    silences = [s for s in segments if s["kind"] == "silence"]
    covered_ms = sum(s["duration_ms"] for s in segments)
    measured_ms = sum(s["duration_ms"] for s in measured)
    silence_ms = sum(s["duration_ms"] for s in silences)
    uncovered_ms = duration_ms - covered_ms

    band_lo = target["target_lufs"] - target["tolerance_lu"]
    band_hi = target["target_lufs"] + target["tolerance_lu"]

    warnings = []
    if uncovered_ms > 0:
        warnings.append({"code": "duree_non_couverte",
                         "uncovered_ms": uncovered_ms})
    if silences:
        warnings.append({"code": "silence_declare_present",
                         "silence_ms": silence_ms,
                         "segments": len(silences)})
    short = [s["id"] for s in measured if s["duration_ms"] < SHORT_SEGMENT_MS]
    if short:
        ids, trunc, total = _capped(short, MAX_IDS_OUT)
        warnings.append({"code": "segments_mesures_courts_moins_3s",
                         "segment_ids": ids, "total": total,
                         "tronque": trunc})
    long_ = [s["id"] for s in measured if s["duration_ms"] > LONG_SEGMENT_MS]
    if long_:
        ids, trunc, total = _capped(long_, MAX_IDS_OUT)
        warnings.append({"code": "segments_mesures_longs_granularite",
                         "segment_ids": ids, "total": total,
                         "tronque": trunc})

    # --- Statistiques exactes sur segments mesurés -------------------
    stats = None
    out_of_band = []
    over_peak = []
    if measured:
        by_lufs = sorted(measured, key=lambda s: (s["lufs"], s["start_ms"]))
        half = Fraction(measured_ms, 2)
        cumulative = 0
        median = by_lufs[-1]["lufs"]
        for seg in by_lufs:
            cumulative += seg["duration_ms"]
            if cumulative >= half:
                median = seg["lufs"]
                break
        weighted_mean = sum(
            (s["lufs"] * s["duration_ms"] for s in measured), Fraction(0)
        ) / measured_ms
        peak_seg = max(measured, key=lambda s: (s["peak"], -s["start_ms"]))
        # Égalités : toujours le segment le plus tôt dans le temps.
        min_seg = min(measured, key=lambda s: (s["lufs"], s["start_ms"]))
        max_seg = max(measured, key=lambda s: (s["lufs"], -s["start_ms"]))
        stats = {
            "segments_mesures": len(measured),
            "duree_mesuree_ms": measured_ms,
            "lufs_min": _fmt(min_seg["lufs"]),
            "lufs_min_segment": min_seg["id"],
            "lufs_max": _fmt(max_seg["lufs"]),
            "lufs_max_segment": max_seg["id"],
            "lufs_mediane_ponderee_duree": _fmt(median),
            "lufs_moyenne_arithmetique_ponderee_duree_pas_un_integre":
                _fmt(weighted_mean),
            "etendue_lu": _fmt(by_lufs[-1]["lufs"] - by_lufs[0]["lufs"]),
            "crete_max_dbtp": _fmt(peak_seg["peak"]),
            "crete_max_segment": peak_seg["id"],
        }
        out_of_band = [
            s for s in measured if s["lufs"] < band_lo or s["lufs"] > band_hi
        ]
        over_peak = [
            s for s in measured if s["peak"] > target["max_true_peak_dbtp"]
        ]

    out_ms = sum(s["duration_ms"] for s in out_of_band)
    over_peak_ms = sum(s["duration_ms"] for s in over_peak)

    # --- Transitions et sauts de raccord -----------------------------
    transitions = []
    raccords = []
    for prev, nxt in zip(segments, segments[1:]):
        contiguous = nxt["start_ms"] == prev["end_ms"]
        gap_ms = nxt["start_ms"] - prev["end_ms"]
        both_measured = prev["kind"] == nxt["kind"] == "mesure"
        entry = {
            "de": prev["id"], "vers": nxt["id"],
            "contigu": contiguous, "trou_ms": gap_ms,
            "delta_lu": _fmt(nxt["lufs"] - prev["lufs"])
            if both_measured else None,
            "saut_absolu_lu": _fmt(abs(nxt["lufs"] - prev["lufs"]))
            if both_measured else None,
        }
        transitions.append(entry)
        if both_measured and contiguous:
            raccords.append((abs(nxt["lufs"] - prev["lufs"]), prev, nxt))
        elif both_measured and not contiguous:
            warnings.append({
                "code": "ecart_mesure_non_contigu_pas_un_raccord",
                "de": prev["id"], "vers": nxt["id"], "trou_ms": gap_ms,
            })
    worst = max(raccords, key=lambda r: (r[0], -r[1]["start_ms"]),
                default=None)
    worst_jump = worst[0] if worst else None

    # --- Critères et verdict calculé ---------------------------------
    def criterion(name, status, detail):
        return {"critere": name, "statut": status, "detail": detail}

    criteria = [
        criterion(
            "couverture",
            "conforme" if uncovered_ms == 0 else "partiel",
            {"couvert_ms": covered_ms, "non_couvert_ms": uncovered_ms}),
        criterion(
            "plage_cible",
            "non_mesure" if not measured
            else "non_conforme" if out_of_band else "conforme",
            {"plage_lufs": [_fmt(band_lo), _fmt(band_hi)],
             "duree_hors_plage_ms": out_ms,
             "segments_hors_plage": len(out_of_band)}),
        criterion(
            "sauts_raccords",
            "non_evalue" if worst is None
            else "non_conforme"
            if worst_jump > target["max_adjacent_jump_lu"] else "conforme",
            {"raccords_mesures": len(raccords),
             "pire_saut_lu": _fmt(worst_jump) if worst else None,
             "seuil_lu": _fmt(target["max_adjacent_jump_lu"])}),
        criterion(
            "crete_max",
            "non_mesure" if not measured
            else "non_conforme" if over_peak else "conforme",
            {"plafond_dbtp": _fmt(target["max_true_peak_dbtp"]),
             "segments_au_dessus": len(over_peak),
             "duree_au_dessus_ms": over_peak_ms}),
    ]
    statuses = [c["statut"] for c in criteria]
    if "non_conforme" in statuses:
        verdict = "non_conforme"          # échec prouvé : domine tout
    elif not measured:
        verdict = "non_mesure"            # silence seul ≠ conforme
    elif "partiel" in statuses or "non_mesure" in statuses:
        verdict = "partiellement_mesure"
    else:
        verdict = "conforme"
    if measured and worst is None:
        warnings.append({"code": "aucun_raccord_mesure_contigu"})

    # --- Proposition de revue : jamais appliquée, aucun gain ---------
    actions = []
    for seg in out_of_band:
        actions.append({"code": "relire_segment_hors_plage",
                        "segment_id": seg["id"],
                        "lufs_declare": _fmt(seg["lufs"])})
    for seg in over_peak:
        actions.append({"code": "relire_segment_crete_au_dessus_plafond",
                        "segment_id": seg["id"],
                        "crete_declaree_dbtp": _fmt(seg["peak"])})
    if worst is not None and worst_jump > target["max_adjacent_jump_lu"]:
        actions.append({"code": "relire_raccord_pire_saut",
                        "de": worst[1]["id"], "vers": worst[2]["id"],
                        "saut_absolu_lu": _fmt(worst_jump)})
    if uncovered_ms > 0:
        actions.append({"code": "mesurer_ou_declarer_duree_non_couverte",
                        "non_couvert_ms": uncovered_ms})
    if not measured:
        actions.append({"code": "aucune_mesure_declaree_a_relire"})

    transitions_out, transitions_trunc, transitions_total = _capped(
        transitions, MAX_TRANSITIONS_OUT)
    out_ids, out_trunc, out_total = _capped(
        [s["id"] for s in out_of_band], MAX_IDS_OUT)
    warnings_out, warnings_trunc, warnings_total = _capped(
        warnings, MAX_WARNINGS_OUT)
    actions_out, actions_trunc, actions_total = _capped(
        actions, MAX_ACTIONS_OUT)

    return {
        "schema": SCHEMA,
        "verdict": verdict,
        "criteres": criteria,
        "couverture": {
            "duree_totale_ms": duration_ms,
            "couvert_ms": covered_ms,
            "non_couvert_ms": uncovered_ms,
            "mesure_ms": measured_ms,
            "silence_declare_ms": silence_ms,
            "ratio_couvert": _fmt(Fraction(covered_ms, duration_ms)),
        },
        "statistiques": stats,
        "hors_plage": {
            "duree_ms": out_ms,
            "ratio_duree_mesuree": _fmt(Fraction(out_ms, measured_ms))
            if measured_ms else None,
            "segment_ids": out_ids,
            "total_segments": out_total,
            "tronque": out_trunc,
        },
        "transitions": transitions_out,
        "transitions_total": transitions_total,
        "transitions_tronquees": transitions_trunc,
        "pire_saut_raccord": {
            "de": worst[1]["id"], "vers": worst[2]["id"],
            "saut_absolu_lu": _fmt(worst_jump),
        } if worst else None,
        "avertissements": warnings_out,
        "avertissements_total": warnings_total,
        "avertissements_tronques": warnings_trunc,
        "proposition": {
            "type": "revue_humaine_seulement",
            "appliquee": False,
            "actions_proposees": actions_out,
            "actions_total": actions_total,
            "actions_tronquees": actions_trunc,
        },
    }


def assert_review_honest(report: object) -> None:
    """Re-vérifie un rapport reçu d'ailleurs ; refuse les verdicts forgés.

    Cohérence seulement (verdict/critères/proposition) : les mesures
    d'origine ne sont pas revérifiées, faute de les recevoir.
    """
    _scan_forbidden(report, "report")
    if type(report) is not dict:
        _refuse("rapport_invalide", "rapport: objet attendu")
    if report.get("schema") != SCHEMA:
        _refuse("rapport_invalide", "rapport: schema absent ou inconnu")
    verdict = report.get("verdict")
    if verdict not in {"conforme", "non_conforme",
                       "partiellement_mesure", "non_mesure"}:
        _refuse("rapport_invalide", f"rapport: verdict {verdict!r}")
    criteria = report.get("criteres")
    if type(criteria) is not list or not criteria:
        _refuse("rapport_invalide", "rapport: criteres absents")
    statuses = []
    names = []
    for entry in criteria:
        if type(entry) is not dict or entry.get("statut") not in {
                "conforme", "non_conforme", "partiel",
                "non_mesure", "non_evalue"}:
            _refuse("rapport_invalide", f"rapport: critère {entry!r}")
        statuses.append(entry["statut"])
        names.append(entry.get("critere"))
    if sorted(names, key=str) != ["couverture", "crete_max",
                                   "plage_cible", "sauts_raccords"]:
        _refuse(
            "rapport_invalide",
            "rapport: les 4 critères exacts sont requis, une fois chacun",
        )
    proposition = report.get("proposition")
    if type(proposition) is not dict \
            or proposition.get("type") != "revue_humaine_seulement" \
            or proposition.get("appliquee") is not False:
        _refuse(
            "rapport_invalide",
            "rapport: proposition absente ou marquée appliquée",
        )
    if verdict == "conforme" and any(
            s in {"non_conforme", "partiel", "non_mesure"}
            for s in statuses):
        _refuse("verdict_forge", "conforme avec critère en échec/partiel")
    if verdict == "conforme" and report.get("statistiques") is None:
        _refuse("verdict_forge", "conforme sans statistiques mesurées")
    if "non_conforme" in statuses and verdict != "non_conforme":
        _refuse("verdict_forge", "échec de critère masqué par le verdict")
    if verdict == "non_mesure" and report.get("statistiques") is not None:
        _refuse("verdict_forge", "non_mesure alors que des mesures existent")
