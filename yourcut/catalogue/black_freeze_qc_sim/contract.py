"""Contrat QC déclaratif « plans noirs / blancs / gelés » — logique pure.

L'hôte (futur moteur séparé) décrit des segments déjà détectés : type
fermé (``noir`` / ``blanc`` / ``gele``), début/fin exacts, luminance et
variation déclarées, intention déclarée fermée (``transition`` /
``effet`` / ``inconnu``). Ce prototype ne lit aucun pixel, aucun
média, aucun fichier, aucun réseau, n'expose aucun outil MCP (le MCP
Quantum unique reste la toute dernière étape) et **ne coupe ni ne
supprime rien** : la sortie est une proposition de revue humaine
seulement, sans aucun segment désigné pour suppression.

Exactitude : tous les temps et mesures sont des rationnels canoniques
``{"num": int, "den": int}`` (``den > 0``, fraction réduite, zéro =
``0/1``). Tout flottant est refusé (``flottant_ambigu``) : un
``0.1`` binaire ne doit jamais décider d'un seuil. Tous les calculs
(durées, excès, part de la durée totale) sont faits en
``fractions.Fraction`` et ressortent en rationnels canoniques.

Fail-closed, refus nommés (``BlackFreezeQcError.code``) : champs
inconnus/manquants, clés de chemin, clés de coupe/suppression
automatique (présentes = refus, quelle que soit leur valeur),
booléens déguisés en entiers (``True`` n'est pas ``1``), rationnels
non canoniques ou hors bornes, segments non ordonnés, dupliqués,
chevauchants ou hors durée, luminance/variation incohérentes avec le
type déclaré. Aucune correction, fusion, clipping ni troncature
silencieuse de l'entrée ; seule la liste de revue en sortie est
bornée par ``max_review_items``, avec troncature explicitement
signalée (``truncated`` + ``omitted_count``).

Fonction pure et sans état : ``evaluate(request)`` est idempotente et
ne mute jamais son entrée.
"""

from __future__ import annotations

import copy
import math
import re
from fractions import Fraction

SCHEMA = "yourcut.black-freeze-qc/1"
REPORT_SCHEMA = "yourcut.black-freeze-qc-report/1"

MAX_SEGMENTS = 512
MAX_DURATION_S = Fraction(43200)          # 12 h
MAX_RATIONAL_NUM = 10 ** 15               # anti-abus grands entiers
MAX_RATIONAL_DEN = 10 ** 9
MAX_REVIEW_ITEMS_RANGE = (1, 128)
MAX_WARNINGS = 8
_MAX_SCAN_DEPTH = 32

KINDS = ("noir", "blanc", "gele")
INTENTIONS = ("transition", "effet", "inconnu")

# Cohérence déclarative type <-> mesures (bornes inclusives, exactes).
NOIR_MAX_LUMINANCE = Fraction(1, 20)      # noir : luminance <= 0,05
BLANC_MIN_LUMINANCE = Fraction(19, 20)    # blanc : luminance >= 0,95
GELE_MAX_VARIATION = Fraction(1, 100)     # gelé : variation <= 0,01
# Au-delà de cette part de la durée totale en segments déclarés,
# avertissement (pas un verdict : seuls les seuils décident).
HIGH_COVERAGE_RATIO = Fraction(1, 10)

VERDICTS = ("conforme", "a_revoir", "non_conforme")

# Clés interdites où qu'elles apparaissent, avec refus explicite
# plutôt que « clé inconnue » : chemins/accès d'un côté, coupe ou
# suppression automatique de l'autre.
FORBIDDEN_PATH_KEYS = frozenset({
    "path", "file", "filepath", "file_path", "url", "uri", "chemin",
    "fichier", "source_path", "media_path", "input", "output",
})
FORBIDDEN_CUT_KEYS = frozenset({
    "auto_cut", "autocut", "cut", "cuts", "delete", "deletion",
    "remove", "suppression", "supprimer", "trim", "action",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REQUEST_KEYS = {"schema", "asset_id", "duration", "thresholds",
                 "max_review_items", "review_only", "segments"}
_THRESHOLD_KEYS = set(INTENTIONS)
_SEGMENT_KEYS = {"start", "end", "kind", "luminance", "variation",
                 "intention"}
_RATIONAL_KEYS = {"num", "den"}


class BlackFreezeQcError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise BlackFreezeQcError(code, message)


def _scan_forbidden(node, depth=0):
    if depth > _MAX_SCAN_DEPTH:
        _refuse("request_too_deep", "demande imbriquée trop profondément")
    if isinstance(node, dict):
        if len(node) > 64:  # aucun objet valide n'a plus de 7 clés
            _refuse("request_too_large", "objet démesuré dans la demande")
        for key, value in node.items():
            if not isinstance(key, str):
                _refuse("invalid_key", "clé non textuelle dans la demande")
            lowered = key.lower()
            if lowered in FORBIDDEN_PATH_KEYS:
                _refuse("chemin_interdit",
                        f"clé de chemin/accès interdite : {key!r} — "
                        "asset_id opaque seulement, aucun média lu")
            if lowered in FORBIDDEN_CUT_KEYS:
                _refuse("coupe_automatique_interdite",
                        f"clé de coupe/suppression interdite : {key!r} — "
                        "ce QC propose une revue, il ne coupe rien")
            _scan_forbidden(value, depth + 1)
    elif isinstance(node, (list, tuple)):
        if len(node) > MAX_SEGMENTS:  # seule liste valide : segments
            _refuse("too_many_segments",
                    f"liste de {len(node)} éléments > {MAX_SEGMENTS} — "
                    "refus avant parcours, aucune troncature d'entrée")
        for item in node:
            _scan_forbidden(item, depth + 1)


def _closed_keys(node, expected, what):
    if not isinstance(node, dict):
        _refuse("invalid_request", f"{what} doit être un objet")
    keys = set(node)
    if keys - expected:
        _refuse("unknown_keys",
                f"{what} : clés inconnues {sorted(keys - expected)}")
    if expected - keys:
        _refuse("missing_keys",
                f"{what} : clés manquantes {sorted(expected - keys)}")


def _strict_int(value, what):
    # bool est une sous-classe de int : un booléen déguisé est refusé,
    # un flottant (même 2.0) est ambigu et refusé aussi.
    if isinstance(value, bool):
        _refuse("booleen_deguise", f"{what} : booléen refusé, entier requis")
    if isinstance(value, float):
        _refuse("flottant_ambigu",
                f"{what} : flottant refusé, rationnel/entier exact requis")
    if not isinstance(value, int):
        _refuse("invalid_type", f"{what} doit être un entier")
    return value


def _rational(value, what):
    """Rationnel canonique {"num", "den"} -> Fraction, ou refus nommé."""
    if isinstance(value, float):
        _refuse("flottant_ambigu",
                f"{what} : flottant refusé, rationnel exact requis")
    if isinstance(value, bool) or not isinstance(value, dict):
        _refuse("invalid_type",
                f"{what} doit être un rationnel {{\"num\", \"den\"}}")
    _closed_keys(value, _RATIONAL_KEYS, what)
    num = _strict_int(value["num"], f"{what}.num")
    den = _strict_int(value["den"], f"{what}.den")
    if den <= 0:
        _refuse("rationnel_non_canonique",
                f"{what} : den doit être > 0 (signe porté par num)")
    if abs(num) > MAX_RATIONAL_NUM or den > MAX_RATIONAL_DEN:
        _refuse("rationnel_hors_bornes",
                f"{what} : |num| <= {MAX_RATIONAL_NUM} et "
                f"den <= {MAX_RATIONAL_DEN} requis")
    if num == 0 and den != 1:
        _refuse("rationnel_non_canonique",
                f"{what} : zéro doit s'écrire 0/1")
    if math.gcd(abs(num), den) != 1:
        _refuse("rationnel_non_canonique",
                f"{what} : fraction non réduite ({num}/{den})")
    return Fraction(num, den)


def _out(fraction):
    return {"num": fraction.numerator, "den": fraction.denominator}


def _validate_segments(raw, duration):
    if not isinstance(raw, list):
        _refuse("invalid_type", "segments doit être une liste")
    if len(raw) > MAX_SEGMENTS:
        _refuse("too_many_segments",
                f"{len(raw)} segments > {MAX_SEGMENTS} — "
                "aucune troncature d'entrée")
    segments = []
    seen = set()
    previous = None
    for index, item in enumerate(raw):
        what = f"segments[{index}]"
        _closed_keys(item, _SEGMENT_KEYS, what)
        start = _rational(item["start"], f"{what}.start")
        end = _rational(item["end"], f"{what}.end")
        luminance = _rational(item["luminance"], f"{what}.luminance")
        variation = _rational(item["variation"], f"{what}.variation")
        kind = item["kind"]
        if kind not in KINDS:
            _refuse("invalid_kind",
                    f"{what}.kind hors vocabulaire fermé {list(KINDS)}")
        intention = item["intention"]
        if intention not in INTENTIONS:
            _refuse("invalid_intention",
                    f"{what}.intention hors vocabulaire fermé "
                    f"{list(INTENTIONS)}")
        if not (0 <= luminance <= 1):
            _refuse("luminance_hors_bornes",
                    f"{what}.luminance hors [0, 1]")
        if not (0 <= variation <= 1):
            _refuse("variation_hors_bornes",
                    f"{what}.variation hors [0, 1]")
        if kind == "noir" and luminance > NOIR_MAX_LUMINANCE:
            _refuse("luminance_incoherente_avec_type",
                    f"{what} : noir déclaré mais luminance "
                    f"{luminance} > {NOIR_MAX_LUMINANCE}")
        if kind == "blanc" and luminance < BLANC_MIN_LUMINANCE:
            _refuse("luminance_incoherente_avec_type",
                    f"{what} : blanc déclaré mais luminance "
                    f"{luminance} < {BLANC_MIN_LUMINANCE}")
        if kind == "gele" and variation > GELE_MAX_VARIATION:
            _refuse("variation_incoherente_avec_type",
                    f"{what} : gelé déclaré mais variation "
                    f"{variation} > {GELE_MAX_VARIATION}")
        if start < 0 or end > duration or start >= end:
            _refuse("segment_hors_duree",
                    f"{what} [{start}, {end}] hors [0, {duration}] "
                    "ou vide — aucun clipping")
        identity = (start, end, kind)
        if identity in seen:
            _refuse("segment_duplique",
                    f"{what} duplique un segment précédent "
                    f"[{start}, {end}] {kind}")
        seen.add(identity)
        if previous is not None:
            if start < previous["start"]:
                _refuse("segments_non_ordonnes",
                        f"{what} commence avant le segment précédent — "
                        "segments ordonnés requis, aucun tri silencieux")
            if start < previous["end"]:
                _refuse("chevauchement_segments",
                        f"{what} chevauche le segment précédent — "
                        "aucune fusion/résolution silencieuse")
        segment = {"index": index, "start": start, "end": end,
                   "kind": kind, "luminance": luminance,
                   "variation": variation, "intention": intention,
                   "duration": end - start}
        segments.append(segment)
        previous = segment
    return segments


def evaluate(request):
    """Évalue des segments déclarés et propose une revue (rien d'autre).

    Retourne un rapport JSON-sérialisable à rationnels canoniques.
    Lève ``BlackFreezeQcError`` (code stable) sur toute entrée non
    conforme. Ne mute pas ``request`` ; deux appels identiques donnent
    deux rapports égaux.
    """
    if not isinstance(request, dict):
        _refuse("invalid_request", "la demande doit être un objet")
    _scan_forbidden(request)
    _closed_keys(request, _REQUEST_KEYS, "demande")
    if request["schema"] != SCHEMA:
        _refuse("invalid_schema", f"schema doit valoir {SCHEMA}")
    if request["review_only"] is not True:
        _refuse("revue_seulement_requise",
                "review_only doit valoir true (booléen exact) : "
                "ce QC ne produit qu'une proposition de revue")
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("invalid_asset_id",
                "asset_id opaque borné requis (aucun chemin/URL)")
    duration = _rational(request["duration"], "duration")
    if duration <= 0 or duration > MAX_DURATION_S:
        _refuse("invalid_duration",
                f"duration doit être dans (0, {MAX_DURATION_S}] secondes")
    max_review_items = _strict_int(request["max_review_items"],
                                   "max_review_items")
    if not (MAX_REVIEW_ITEMS_RANGE[0] <= max_review_items
            <= MAX_REVIEW_ITEMS_RANGE[1]):
        _refuse("param_out_of_bounds",
                f"max_review_items={max_review_items} hors bornes "
                f"{MAX_REVIEW_ITEMS_RANGE}")
    _closed_keys(request["thresholds"], _THRESHOLD_KEYS, "thresholds")
    thresholds = {}
    for intention in INTENTIONS:
        seuil = _rational(request["thresholds"][intention],
                          f"thresholds.{intention}")
        if seuil <= 0 or seuil > duration:
            _refuse("seuil_hors_bornes",
                    f"thresholds.{intention}={seuil} hors (0, duration] "
                    "secondes")
        thresholds[intention] = seuil

    segments = _validate_segments(request["segments"], duration)

    # --- Calculs exacts -------------------------------------------------
    total = sum((s["duration"] for s in segments), Fraction(0))
    by_kind = {}
    for kind in KINDS:
        group = [s for s in segments if s["kind"] == kind]
        by_kind[kind] = {
            "count": len(group),
            "duration": _out(sum((s["duration"] for s in group),
                                 Fraction(0))),
        }
    longest = None
    for segment in segments:  # égalité : le premier gagne (documenté)
        if longest is None or segment["duration"] > longest["duration"]:
            longest = segment
    over = []
    for segment in segments:
        seuil = thresholds[segment["intention"]]
        if segment["duration"] > seuil:  # égalité = conforme (strict)
            over.append({
                "index": segment["index"],
                "kind": segment["kind"],
                "intention": segment["intention"],
                "start": _out(segment["start"]),
                "end": _out(segment["end"]),
                "duration": _out(segment["duration"]),
                "threshold": _out(seuil),
                "excess": _out(segment["duration"] - seuil),
                "raison": "depassement_seuil",
            })

    if not over:
        verdict = "conforme"
    elif any(item["intention"] == "inconnu" for item in over):
        verdict = "non_conforme"
    else:
        verdict = "a_revoir"

    warnings = []
    if not segments:
        warnings.append("aucun_segment_declare")
    if any(s["intention"] == "inconnu" for s in segments):
        warnings.append("intention_inconnue_presente")
    if segments and total / duration > HIGH_COVERAGE_RATIO:
        warnings.append("part_importante_de_la_duree")
    if len(segments) == MAX_SEGMENTS:
        warnings.append("plafond_segments_atteint")
    warnings_truncated = len(warnings) > MAX_WARNINGS
    warnings = warnings[:MAX_WARNINGS]

    review_items = over[:max_review_items]
    return {
        "schema": REPORT_SCHEMA,
        "asset_id": asset_id,
        "duration": _out(duration),
        "thresholds": {i: _out(thresholds[i]) for i in INTENTIONS},
        "segments_count": len(segments),
        "total_declared_duration": _out(total),
        "declared_ratio": _out(total / duration),
        "by_kind": by_kind,
        "longest_segment": None if longest is None else {
            "index": longest["index"], "kind": longest["kind"],
            "intention": longest["intention"],
            "start": _out(longest["start"]), "end": _out(longest["end"]),
            "duration": _out(longest["duration"]),
        },
        "over_threshold_count": len(over),
        "verdict": verdict,
        "warnings": warnings,
        "warnings_truncated": warnings_truncated,
        # Proposition de revue seulement : aucun segment n'est désigné
        # pour suppression, aucune coupe n'est proposée ni exécutée.
        "review_proposal": {
            "action": "revue_humaine_seulement",
            "items": copy.deepcopy(review_items),
            "items_total": len(over),
            "truncated": len(over) > len(review_items),
            "omitted_count": len(over) - len(review_items),
            "suppression_designee": False,
            "coupe_automatique": False,
        },
        "pixels_analyzed": False,
        "media_read": False,
    }
