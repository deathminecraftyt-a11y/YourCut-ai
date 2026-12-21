"""Contrat QC déclaratif « bruit / grain image » — logique pure.

L'hôte (futur moteur séparé, hors de ce prototype) décrit des segments
où le bruit a **déjà été mesuré ailleurs** : niveau déclaré, type fermé,
intention créative déclarée. Ce prototype ne lit aucun pixel, aucun
média, aucun fichier, aucun réseau, n'expose aucun outil MCP (le MCP
Quantum unique reste la toute dernière étape) et **ne débruite ni ne
corrige rien** : la sortie est une proposition de revue humaine
seulement, jamais appliquée (``applied`` vaut toujours ``False``).

Exactitude : temps, niveaux et seuils sont des rationnels canoniques
``{"num": int, "den": int}`` (``den > 0``, fraction réduite, zéro =
``0/1``). Tout flottant est refusé (``flottant_ambigu``) : un ``0.1``
binaire ne doit jamais décider d'un seuil. Tous les calculs (durée
affectée, pire segment, écarts adjacents, proportions au-delà des
seuils selon l'intention, verdict) sont faits en ``fractions.Fraction``
et ressortent en rationnels canoniques.

Fail-closed, refus nommés (``ImageNoiseQcError.code``) : champs
inconnus/manquants, clés de chemin, clés de correction/débruitage
automatique (présentes = refus, quelle que soit leur valeur),
booléens déguisés en entiers (``True`` n'est pas ``1``), rationnels
non canoniques ou hors bornes, seuils incohérents entre intentions,
segments vides, non ordonnés, dupliqués, chevauchants ou hors durée,
type/intention hors des ensembles fermés, intention « grain créatif »
déclarée sur un type qui n'est jamais un grain créatif (impulsionnel,
motif fixe). Aucune correction, fusion, clipping ni troncature
silencieuse de l'entrée ; seule la liste de revue en sortie est bornée
par ``max_review_items``, avec troncature explicitement signalée
(``review_truncated`` + ``review_omitted_count``), et les
avertissements sont bornés (``warnings_truncated``).

Fonction pure et sans état : ``evaluate(request)`` est idempotente et
ne mute jamais son entrée.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction

SCHEMA = "yourcut.image-noise-qc/1"
REPORT_SCHEMA = "yourcut.image-noise-qc-report/1"

MAX_SEGMENTS = 512
MAX_DURATION_S = Fraction(43200)          # 12 h
MAX_RATIONAL_NUM = 10 ** 15               # anti-abus grands entiers
MAX_RATIONAL_DEN = 10 ** 9
MAX_REVIEW_ITEMS_RANGE = (1, 128)
MAX_WARNINGS = 8
_MAX_SCAN_DEPTH = 32
_MAX_OBJECT_KEYS = 64

NOISE_TYPES = (
    "luminance",          # bruit de luminance (grain clair/sombre)
    "chrominance",        # bruit de couleur
    "grain_argentique",   # grain type pellicule, potentiellement créatif
    "impulsionnel",       # points aberrants type sel-et-poivre
    "motif_fixe",         # motif fixe de capteur (pixels chauds/morts)
)
INTENTIONS = (
    "propre_attendu",     # image attendue propre : seuil le plus strict
    "inconnu",            # intention non déclarée par le créateur
    "grain_creatif",      # grain voulu : seuil le plus tolérant
)
# Types qui ne peuvent pas relever d'un « grain créatif » déclaré :
# un motif fixe ou un bruit impulsionnel est un défaut, pas un grain.
_NON_CREATIVE_TYPES = frozenset({"impulsionnel", "motif_fixe"})
# Types « défaut » signalés en avertissement même sous le seuil.
_DEFECT_TYPES = frozenset({"impulsionnel", "motif_fixe"})

VERDICTS = ("conforme", "a_revoir", "non_conforme")
# Verdict : aucun dépassement -> conforme ; dépassement modéré
# (excès max <= 1/10 ET proportion de durée au-delà <= 1/20) ->
# a_revoir ; sinon non_conforme. Constantes du contrat, pas des
# mesures : elles ne prétendent à aucune vérité perceptuelle.
MODERATE_MAX_EXCESS = Fraction(1, 10)
MODERATE_MAX_BEYOND_RATIO = Fraction(1, 20)
# Saut de niveau entre segments adjacents signalé en avertissement.
ADJACENT_JUMP = Fraction(1, 4)
# Grain créatif à moins de 1/20 sous son seuil : avertissement.
NEAR_THRESHOLD_MARGIN = Fraction(1, 20)

REVIEW_PROPOSAL = "confirmer_intention_ou_envisager_debruitage_manuel"

# Clés interdites où qu'elles apparaissent, avec refus explicite
# plutôt que « clé inconnue » : chemins/accès d'un côté, correction
# ou débruitage automatique de l'autre.
FORBIDDEN_PATH_KEYS = frozenset({
    "path", "file", "filepath", "file_path", "url", "uri", "chemin",
    "fichier", "source_path", "media_path", "input", "output",
})
FORBIDDEN_FIX_KEYS = frozenset({
    "auto_denoise", "denoise", "debruitage", "debruiter",
    "auto_fix", "fix", "correction", "corriger", "apply",
    "appliquer", "filter", "filtre", "action", "actions",
    "remove_noise", "supprimer_bruit",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REQUEST_KEYS = {"schema", "asset_id", "duration", "thresholds",
                 "max_review_items", "review_only", "segments"}
_THRESHOLD_KEYS = set(INTENTIONS)
_SEGMENT_KEYS = {"start", "end", "noise_type", "level", "intention"}
_RATIONAL_KEYS = {"num", "den"}


class ImageNoiseQcError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ImageNoiseQcError(code, message)


def _scan_forbidden(node, depth=0):
    """Refuse chemins, corrections auto, flottants, objets démesurés."""
    if depth > _MAX_SCAN_DEPTH:
        _refuse("request_too_deep", "demande imbriquée trop profondément")
    if isinstance(node, float):
        _refuse("flottant_ambigu",
                "flottant refusé : rationnel canonique {num, den} exigé")
    if isinstance(node, dict):
        if len(node) > _MAX_OBJECT_KEYS:
            _refuse("request_too_large", "objet démesuré dans la demande")
        for key, value in node.items():
            if not isinstance(key, str):
                _refuse("invalid_key", "clé non textuelle dans la demande")
            lowered = key.lower()
            if lowered in FORBIDDEN_PATH_KEYS:
                _refuse("chemin_interdit",
                        f"clé de chemin/accès interdite : {key!r} — "
                        "asset_id opaque seulement, aucun média lu")
            if lowered in FORBIDDEN_FIX_KEYS:
                _refuse("correction_automatique_interdite",
                        f"clé de correction/débruitage interdite : {key!r} — "
                        "ce QC propose une revue, il ne corrige rien")
            _scan_forbidden(value, depth + 1)
    elif isinstance(node, (list, tuple)):
        if len(node) > MAX_SEGMENTS:  # seule liste valide : segments
            _refuse("too_many_segments",
                    f"liste de {len(node)} éléments > {MAX_SEGMENTS}")
        for item in node:
            _scan_forbidden(item, depth + 1)


def _exact_keys(obj, expected, where):
    if not isinstance(obj, dict):
        _refuse("type_invalide", f"{where} : objet attendu")
    keys = set(obj)
    unknown = keys - expected
    if unknown:
        _refuse("champ_inconnu",
                f"{where} : champ(s) inconnu(s) {sorted(unknown)}")
    missing = expected - keys
    if missing:
        _refuse("champ_manquant",
                f"{where} : champ(s) manquant(s) {sorted(missing)}")


def _rational(value, where, low, high):
    """Rationnel canonique borné -> Fraction exacte, sinon refus nommé."""
    _exact_keys(value, _RATIONAL_KEYS, where)
    num, den = value["num"], value["den"]
    for name, part in (("num", num), ("den", den)):
        if type(part) is not int:  # bool est un int : refusé ici
            _refuse("entier_invalide",
                    f"{where}.{name} : entier exact exigé "
                    "(booléen déguisé refusé)")
    if den <= 0:
        _refuse("rationnel_non_canonique", f"{where} : den doit être > 0")
    if abs(num) > MAX_RATIONAL_NUM or den > MAX_RATIONAL_DEN:
        _refuse("rationnel_hors_bornes",
                f"{where} : num/den au-delà des bornes anti-abus")
    if math.gcd(num, den) != 1 or (num == 0 and den != 1):
        _refuse("rationnel_non_canonique",
                f"{where} : fraction réduite exigée (zéro = 0/1)")
    frac = Fraction(num, den)
    if frac < low or frac > high:
        _refuse("valeur_hors_bornes",
                f"{where} : {frac} hors de [{low}, {high}]")
    return frac


def _out(frac):
    return {"num": frac.numerator, "den": frac.denominator}


def evaluate(request):
    """Évalue une demande QC bruit déclarative -> rapport de revue.

    Lève ``ImageNoiseQcError`` (code stable) sur tout refus. Ne mute
    pas ``request`` ; deux appels sur la même demande donnent le même
    rapport.
    """
    if not isinstance(request, dict):
        _refuse("type_invalide", "demande : objet attendu")
    _scan_forbidden(request)
    _exact_keys(request, _REQUEST_KEYS, "demande")

    if request["schema"] != SCHEMA:
        _refuse("schema_inconnu",
                f"schema attendu {SCHEMA!r}, reçu {request['schema']!r}")
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id) \
            or ".." in asset_id:
        _refuse("asset_id_invalide",
                "asset_id opaque exigé (lettres/chiffres/._-, "
                "aucun chemin, aucun '..')")
    if request["review_only"] is not True:
        _refuse("revue_seulement_requise",
                "review_only doit valoir exactement true : "
                "aucune correction n'est jamais appliquée")
    max_items = request["max_review_items"]
    if type(max_items) is not int:
        _refuse("entier_invalide",
                "max_review_items : entier exact exigé "
                "(booléen déguisé refusé)")
    lo, hi = MAX_REVIEW_ITEMS_RANGE
    if not lo <= max_items <= hi:
        _refuse("valeur_hors_bornes",
                f"max_review_items hors de [{lo}, {hi}]")

    duration = _rational(request["duration"], "duration",
                         Fraction(0), MAX_DURATION_S)
    if duration == 0:
        _refuse("valeur_hors_bornes", "duration doit être > 0")

    _exact_keys(request["thresholds"], _THRESHOLD_KEYS, "thresholds")
    thresholds = {
        intention: _rational(request["thresholds"][intention],
                             f"thresholds.{intention}",
                             Fraction(0), Fraction(1))
        for intention in INTENTIONS
    }
    # Cohérence déclarative : propre attendu <= inconnu <= grain
    # créatif. Un seuil « créatif » plus strict que « propre » est une
    # contradiction de la demande, pas un choix à interpréter.
    if not (thresholds["propre_attendu"] <= thresholds["inconnu"]
            <= thresholds["grain_creatif"]):
        _refuse("seuils_incoherents",
                "seuils exigés : propre_attendu <= inconnu "
                "<= grain_creatif")

    raw_segments = request["segments"]
    if not isinstance(raw_segments, list):
        _refuse("type_invalide", "segments : liste exigée")
    if not raw_segments:
        _refuse("segments_vides",
                "aucun segment mesuré : absence de mesure n'est pas "
                "une conformité")
    if len(raw_segments) > MAX_SEGMENTS:
        _refuse("too_many_segments",
                f"{len(raw_segments)} segments > {MAX_SEGMENTS}")

    segments = []
    seen_spans = set()
    prev = None
    for index, raw in enumerate(raw_segments):
        where = f"segments[{index}]"
        _exact_keys(raw, _SEGMENT_KEYS, where)
        start = _rational(raw["start"], f"{where}.start",
                          Fraction(0), MAX_DURATION_S)
        end = _rational(raw["end"], f"{where}.end",
                        Fraction(0), MAX_DURATION_S)
        level = _rational(raw["level"], f"{where}.level",
                          Fraction(0), Fraction(1))
        noise_type = raw["noise_type"]
        if noise_type not in NOISE_TYPES:
            _refuse("type_bruit_inconnu",
                    f"{where}.noise_type hors ensemble fermé "
                    f"{NOISE_TYPES} : {noise_type!r}")
        intention = raw["intention"]
        if intention not in INTENTIONS:
            _refuse("intention_inconnue",
                    f"{where}.intention hors ensemble fermé "
                    f"{INTENTIONS} : {intention!r}")
        if intention == "grain_creatif" \
                and noise_type in _NON_CREATIVE_TYPES:
            _refuse("intention_incoherente",
                    f"{where} : {noise_type!r} ne peut pas être "
                    "déclaré grain créatif")
        if end <= start:
            _refuse("segment_invalide",
                    f"{where} : end doit être strictement après start")
        if end > duration:
            _refuse("segment_hors_duree",
                    f"{where} : end {end} au-delà de la durée {duration}")
        if (start, end) in seen_spans:
            _refuse("segment_duplique",
                    f"{where} : segment [{start}, {end}] déjà déclaré")
        seen_spans.add((start, end))
        if prev is not None:
            if start < prev["start"]:
                _refuse("segments_non_ordonnes",
                        f"{where} : start {start} avant le segment "
                        f"précédent ({prev['start']})")
            if start < prev["end"]:
                _refuse("segments_chevauchants",
                        f"{where} : chevauche le segment précédent "
                        f"(fin {prev['end']})")
        segment = {"index": index, "start": start, "end": end,
                   "noise_type": noise_type, "level": level,
                   "intention": intention,
                   "threshold": thresholds[intention]}
        segment["excess"] = max(Fraction(0), level - segment["threshold"])
        segment["beyond"] = level > segment["threshold"]
        segments.append(segment)
        prev = segment

    # --- Calculs exacts -------------------------------------------------
    affected = sum((s["end"] - s["start"] for s in segments), Fraction(0))
    beyond_segments = [s for s in segments if s["beyond"]]
    beyond_duration = sum((s["end"] - s["start"] for s in beyond_segments),
                          Fraction(0))
    max_excess = max((s["excess"] for s in segments), default=Fraction(0))
    # Pire segment : niveau maximal, égalité départagée par le premier
    # début (segments déjà ordonnés, donc premier rencontré).
    worst = max(segments, key=lambda s: s["level"])

    by_intention = {}
    for intention in INTENTIONS:
        own = [s for s in segments if s["intention"] == intention]
        own_duration = sum((s["end"] - s["start"] for s in own),
                           Fraction(0))
        own_beyond = [s for s in own if s["beyond"]]
        own_beyond_duration = sum(
            (s["end"] - s["start"] for s in own_beyond), Fraction(0))
        by_intention[intention] = {
            "threshold": _out(thresholds[intention]),
            "segment_count": len(own),
            "duration": _out(own_duration),
            "beyond_count": len(own_beyond),
            "beyond_duration": _out(own_beyond_duration),
            "beyond_proportion_of_total": _out(
                own_beyond_duration / duration),
            "beyond_proportion_of_intention": (
                _out(own_beyond_duration / own_duration)
                if own_duration else None),
        }

    gaps, deltas, jumps = [], [], []
    for left, right in zip(segments, segments[1:]):
        gaps.append(right["start"] - left["end"])
        delta = abs(right["level"] - left["level"])
        deltas.append(delta)
        if delta > ADJACENT_JUMP:
            jumps.append((left["index"], right["index"], delta))
    if deltas:
        worst_pair = max(range(len(deltas)), key=lambda i: deltas[i])
        adjacent = {
            "pair_count": len(deltas),
            "max_gap": _out(max(gaps)),
            "max_abs_level_delta": _out(deltas[worst_pair]),
            "max_delta_pair": [segments[worst_pair]["index"],
                               segments[worst_pair + 1]["index"]],
            "jump_count": len(jumps),
            "jump_threshold": _out(ADJACENT_JUMP),
        }
    else:
        adjacent = {
            "pair_count": 0,
            "max_gap": None,
            "max_abs_level_delta": None,
            "max_delta_pair": None,
            "jump_count": 0,
            "jump_threshold": _out(ADJACENT_JUMP),
        }

    beyond_ratio = beyond_duration / duration
    if not beyond_segments:
        verdict = "conforme"
    elif max_excess <= MODERATE_MAX_EXCESS \
            and beyond_ratio <= MODERATE_MAX_BEYOND_RATIO:
        verdict = "a_revoir"
    else:
        verdict = "non_conforme"

    # Revue : segments au-delà de leur seuil, pire excès d'abord,
    # égalité par début croissant. Proposition seulement.
    ranked = sorted(beyond_segments,
                    key=lambda s: (-s["excess"], s["start"], s["index"]))
    review_items = [{
        "segment_index": s["index"],
        "start": _out(s["start"]),
        "end": _out(s["end"]),
        "noise_type": s["noise_type"],
        "intention": s["intention"],
        "level": _out(s["level"]),
        "threshold": _out(s["threshold"]),
        "excess": _out(s["excess"]),
        "proposal": REVIEW_PROPOSAL,
        "applied": False,
    } for s in ranked[:max_items]]
    omitted = len(ranked) - len(review_items)

    warnings = []
    if any(s["intention"] == "inconnu" for s in segments):
        warnings.append("intention_inconnue_presente")
    if jumps:
        warnings.append("saut_niveau_adjacent")
    if any(s["noise_type"] in _DEFECT_TYPES for s in segments):
        warnings.append("type_defaut_present")
    if any(s["intention"] == "grain_creatif" and not s["beyond"]
           and s["threshold"] - s["level"] <= NEAR_THRESHOLD_MARGIN
           for s in segments):
        warnings.append("grain_creatif_proche_du_seuil")
    if affected < duration:
        warnings.append("mesure_partielle_de_la_duree")
    warnings_truncated = len(warnings) > MAX_WARNINGS
    warnings = warnings[:MAX_WARNINGS]

    return {
        "schema": REPORT_SCHEMA,
        "asset_id": asset_id,
        "verdict": verdict,
        "review_only": True,
        "applied": False,
        "segment_count": len(segments),
        "duration": _out(duration),
        "affected_duration": _out(affected),
        "coverage_ratio": _out(affected / duration),
        "uncovered_duration": _out(duration - affected),
        "worst_segment": {
            "segment_index": worst["index"],
            "start": _out(worst["start"]),
            "end": _out(worst["end"]),
            "noise_type": worst["noise_type"],
            "intention": worst["intention"],
            "level": _out(worst["level"]),
            "threshold": _out(worst["threshold"]),
            "excess": _out(worst["excess"]),
            "beyond_threshold": worst["beyond"],
        },
        "adjacent": adjacent,
        "by_intention": by_intention,
        "beyond": {
            "count": len(beyond_segments),
            "duration": _out(beyond_duration),
            "proportion_of_total": _out(beyond_ratio),
            "max_excess": _out(max_excess),
        },
        "review_items": review_items,
        "review_truncated": omitted > 0,
        "review_omitted_count": omitted,
        "warnings": warnings,
        "warnings_truncated": warnings_truncated,
    }
