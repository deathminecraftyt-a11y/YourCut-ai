"""Contrat QC déclaratif « letterbox / pillarbox / ratios » — logique pure.

L'hôte (futur moteur séparé) décrit des segments déjà mesurés :
début/fin exacts, dimensions du cadre et du contenu utile, marges
déclarées (haut/bas/gauche/droite), type fermé (``aucune`` /
``letterbox`` / ``pillarbox`` / ``windowbox``) et intention fermée
(``artistique`` / ``format_source`` / ``inconnu``). Ce prototype ne
lit aucun pixel, aucun média, aucun fichier, aucun réseau, n'expose
aucun outil MCP (le MCP Quantum unique reste la toute dernière étape)
et **ne recadre rien** : la sortie est une proposition de revue
humaine seulement, sans aucun recadrage désigné ni appliqué.

Géométrie exacte, vérifiée et jamais corrigée :
``gauche + contenu.largeur + droite == cadre.largeur`` et
``haut + contenu.hauteur + bas == cadre.hauteur``, en entiers de
pixels. Le type déclaré doit correspondre aux marges (letterbox =
barres haut/bas seulement, pillarbox = gauche/droite seulement,
windowbox = les deux axes, aucune = aucune marge).

Exactitude : temps et seuils sont des rationnels canoniques
``{"num": int, "den": int}`` (``den > 0``, fraction réduite, zéro =
``0/1``). Tout flottant, où qu'il apparaisse, est refusé
(``flottant_ambigu``). Ratios cadre/contenu, part des barres
(``1 - aire_contenu / aire_cadre``, coins comptés une fois),
asymétries, durées affectées et moyennes pondérées sont calculés en
``fractions.Fraction`` et ressortent en rationnels canoniques.

Fail-closed, refus nommés (``LetterboxQcError.code``) : champs
inconnus/manquants, clés de chemin, clés de recadrage automatique
(présentes = refus, quelle que soit leur valeur), booléens déguisés
en entiers, rationnels non canoniques ou hors bornes, dimensions ou
marges hors bornes, géométrie incohérente, type incohérent avec les
marges, segments non ordonnés, dupliqués, chevauchants ou hors
durée. Aucune correction, fusion, clipping ni troncature silencieuse
de l'entrée ; seules les listes de sortie sont bornées
(``max_output_items``, avertissements), avec troncatures
explicitement signalées (``truncated`` + ``omitted_count``).

Fonction pure et sans état : ``evaluate(request)`` est idempotente et
ne mute jamais son entrée. Le verdict ne porte que sur les segments
déclarés : une couverture partielle est signalée, jamais comblée.
"""

from __future__ import annotations

import copy
import math
import re
from fractions import Fraction

SCHEMA = "yourcut.letterbox-qc/1"
REPORT_SCHEMA = "yourcut.letterbox-qc-report/1"

MAX_SEGMENTS = 512
MAX_DURATION_S = Fraction(43200)          # 12 h
MAX_DIMENSION_PX = 16384                  # cadre/contenu/marges
MAX_RATIONAL_NUM = 10 ** 15               # anti-abus grands entiers
MAX_RATIONAL_DEN = 10 ** 9
MAX_OUTPUT_ITEMS_RANGE = (1, 128)
MAX_WARNINGS = 6
_MAX_SCAN_DEPTH = 32

KINDS = ("aucune", "letterbox", "pillarbox", "windowbox")
INTENTIONS = ("artistique", "format_source", "inconnu")

# Seuils d'avertissement seulement (le verdict ne dépend que des
# seuils de part de barres par intention, fournis par l'appelant).
ASYMMETRY_WARN_RATIO = Fraction(1, 50)    # écart de marges > 2 % de l'axe
HIGH_BAR_SHARE = Fraction(1, 4)           # part pondérée des barres > 25 %
RATIO_CHANGES_WARN = 3                    # changements de ratio contenu >= 3

VERDICTS = ("conforme", "a_revoir", "non_conforme")

# Clés interdites où qu'elles apparaissent, avec refus explicite
# plutôt que « clé inconnue » : chemins/accès d'un côté, recadrage
# automatique de l'autre.
FORBIDDEN_PATH_KEYS = frozenset({
    "path", "file", "filepath", "file_path", "url", "uri", "chemin",
    "fichier", "source_path", "media_path", "input", "output",
})
FORBIDDEN_CROP_KEYS = frozenset({
    "auto_crop", "autocrop", "crop", "recadrage", "recadrer",
    "auto_reframe", "reframe", "zoom", "apply", "appliquer", "action",
})

# fullmatch obligatoire : un « $ » accepterait un saut de ligne final.
_ASSET_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_REQUEST_KEYS = {"schema", "asset_id", "duration", "thresholds",
                 "max_output_items", "review_only", "segments"}
_THRESHOLD_KEYS = set(INTENTIONS)
_SEGMENT_KEYS = {"start", "end", "kind", "frame", "content",
                 "margins", "intention"}
_SIZE_KEYS = {"width", "height"}
_MARGIN_KEYS = {"top", "bottom", "left", "right"}
_RATIONAL_KEYS = {"num", "den"}


class LetterboxQcError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise LetterboxQcError(code, message)


def _scan_forbidden(node, depth=0):
    if isinstance(node, float):
        _refuse("flottant_ambigu",
                "flottant refusé où qu'il apparaisse, rationnel/entier "
                "exact requis")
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
            if lowered in FORBIDDEN_CROP_KEYS:
                _refuse("recadrage_automatique_interdit",
                        f"clé de recadrage interdite : {key!r} — "
                        "ce QC propose une revue, il ne recadre rien")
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


def _size(value, what):
    _closed_keys(value, _SIZE_KEYS, what)
    width = _strict_int(value["width"], f"{what}.width")
    height = _strict_int(value["height"], f"{what}.height")
    if not (1 <= width <= MAX_DIMENSION_PX
            and 1 <= height <= MAX_DIMENSION_PX):
        _refuse("dimensions_hors_bornes",
                f"{what} : largeur/hauteur dans [1, {MAX_DIMENSION_PX}] "
                "pixels requises")
    return width, height


def _margins(value, what):
    _closed_keys(value, _MARGIN_KEYS, what)
    margins = {side: _strict_int(value[side], f"{what}.{side}")
               for side in ("top", "bottom", "left", "right")}
    if any(not (0 <= m <= MAX_DIMENSION_PX) for m in margins.values()):
        _refuse("marges_hors_bornes",
                f"{what} : chaque marge dans [0, {MAX_DIMENSION_PX}] "
                "pixels requise")
    return margins


def _derived_kind(margins):
    vertical = margins["top"] + margins["bottom"] > 0
    horizontal = margins["left"] + margins["right"] > 0
    if vertical and horizontal:
        return "windowbox"
    if vertical:
        return "letterbox"
    if horizontal:
        return "pillarbox"
    return "aucune"


def _validate_segments(raw, duration):
    if not isinstance(raw, list):
        _refuse("invalid_type", "segments doit être une liste")
    if len(raw) > MAX_SEGMENTS:
        _refuse("too_many_segments",
                f"{len(raw)} segments > {MAX_SEGMENTS} — "
                "aucune troncature d'entrée")
    segments = []
    seen_intervals = set()
    previous = None
    for index, item in enumerate(raw):
        what = f"segments[{index}]"
        _closed_keys(item, _SEGMENT_KEYS, what)
        start = _rational(item["start"], f"{what}.start")
        end = _rational(item["end"], f"{what}.end")
        kind = item["kind"]
        if kind not in KINDS:
            _refuse("invalid_kind",
                    f"{what}.kind hors vocabulaire fermé {list(KINDS)}")
        intention = item["intention"]
        if intention not in INTENTIONS:
            _refuse("invalid_intention",
                    f"{what}.intention hors vocabulaire fermé "
                    f"{list(INTENTIONS)}")
        frame_w, frame_h = _size(item["frame"], f"{what}.frame")
        content_w, content_h = _size(item["content"], f"{what}.content")
        margins = _margins(item["margins"], f"{what}.margins")
        if (margins["left"] + content_w + margins["right"] != frame_w
                or margins["top"] + content_h + margins["bottom"]
                != frame_h):
            _refuse("geometrie_incoherente",
                    f"{what} : marges + contenu != cadre "
                    f"({margins['left']}+{content_w}+{margins['right']}"
                    f" vs {frame_w}, {margins['top']}+{content_h}"
                    f"+{margins['bottom']} vs {frame_h}) — "
                    "aucune géométrie corrigée ou devinée")
        derived = _derived_kind(margins)
        if kind != derived:
            _refuse("type_incoherent_avec_geometrie",
                    f"{what} : type déclaré {kind!r} mais les marges "
                    f"décrivent {derived!r}")
        if start < 0 or end > duration or start >= end:
            _refuse("segment_hors_duree",
                    f"{what} [{start}, {end}] hors [0, {duration}] "
                    "ou vide — aucun clipping")
        if (start, end) in seen_intervals:
            _refuse("segment_duplique",
                    f"{what} duplique l'intervalle [{start}, {end}] "
                    "déjà déclaré")
        seen_intervals.add((start, end))
        if previous is not None:
            if start < previous["start"]:
                _refuse("segments_non_ordonnes",
                        f"{what} commence avant le segment précédent — "
                        "segments ordonnés requis, aucun tri silencieux")
            if start < previous["end"]:
                _refuse("chevauchement_segments",
                        f"{what} chevauche le segment précédent — "
                        "aucune fusion/résolution silencieuse")
        segment = {
            "index": index, "start": start, "end": end,
            "duration": end - start, "kind": kind,
            "intention": intention,
            "frame": (frame_w, frame_h),
            "content": (content_w, content_h),
            "margins": margins,
            "frame_ratio": Fraction(frame_w, frame_h),
            "content_ratio": Fraction(content_w, content_h),
            # Coins comptés une fois : part d'aire hors contenu.
            "bar_share": 1 - Fraction(content_w * content_h,
                                      frame_w * frame_h),
            "vertical_bar_share": Fraction(
                margins["top"] + margins["bottom"], frame_h),
            "horizontal_bar_share": Fraction(
                margins["left"] + margins["right"], frame_w),
            "vertical_asymmetry": Fraction(
                abs(margins["top"] - margins["bottom"]), frame_h),
            "horizontal_asymmetry": Fraction(
                abs(margins["left"] - margins["right"]), frame_w),
        }
        segment["max_asymmetry"] = max(segment["vertical_asymmetry"],
                                       segment["horizontal_asymmetry"])
        segments.append(segment)
        previous = segment
    return segments


def _summary(segment):
    return {
        "index": segment["index"],
        "start": _out(segment["start"]),
        "end": _out(segment["end"]),
        "duration": _out(segment["duration"]),
        "kind": segment["kind"],
        "intention": segment["intention"],
        "frame": {"width": segment["frame"][0],
                  "height": segment["frame"][1]},
        "content": {"width": segment["content"][0],
                    "height": segment["content"][1]},
        "margins": dict(segment["margins"]),
        "frame_ratio": _out(segment["frame_ratio"]),
        "content_ratio": _out(segment["content_ratio"]),
        "bar_share": _out(segment["bar_share"]),
        "vertical_bar_share": _out(segment["vertical_bar_share"]),
        "horizontal_bar_share": _out(segment["horizontal_bar_share"]),
        "vertical_asymmetry": _out(segment["vertical_asymmetry"]),
        "horizontal_asymmetry": _out(segment["horizontal_asymmetry"]),
    }


def _bounded(items, cap):
    kept = items[:cap]
    return kept, len(items) > len(kept), len(items) - len(kept)


def evaluate(request):
    """Évalue des segments déclarés et propose une revue (rien d'autre).

    Retourne un rapport JSON-sérialisable à rationnels canoniques.
    Lève ``LetterboxQcError`` (code stable) sur toute entrée non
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
    if not isinstance(asset_id, str) or not _ASSET_RE.fullmatch(asset_id):
        _refuse("invalid_asset_id",
                "asset_id opaque borné requis (aucun chemin/URL)")
    duration = _rational(request["duration"], "duration")
    if duration <= 0 or duration > MAX_DURATION_S:
        _refuse("invalid_duration",
                f"duration doit être dans (0, {MAX_DURATION_S}] secondes")
    max_output_items = _strict_int(request["max_output_items"],
                                   "max_output_items")
    if not (MAX_OUTPUT_ITEMS_RANGE[0] <= max_output_items
            <= MAX_OUTPUT_ITEMS_RANGE[1]):
        _refuse("param_out_of_bounds",
                f"max_output_items={max_output_items} hors bornes "
                f"{MAX_OUTPUT_ITEMS_RANGE}")
    _closed_keys(request["thresholds"], _THRESHOLD_KEYS, "thresholds")
    thresholds = {}
    for intention in INTENTIONS:
        seuil = _rational(request["thresholds"][intention],
                          f"thresholds.{intention}")
        if seuil < 0 or seuil > 1:
            _refuse("seuil_hors_bornes",
                    f"thresholds.{intention}={seuil} hors [0, 1] "
                    "(part maximale des barres)")
        thresholds[intention] = seuil

    segments = _validate_segments(request["segments"], duration)

    # --- Calculs exacts -------------------------------------------------
    total = sum((s["duration"] for s in segments), Fraction(0))
    affected = sum((s["duration"] for s in segments
                    if s["kind"] != "aucune"), Fraction(0))
    # Part des barres pondérée par la durée déclarée (0 si rien déclaré).
    weighted_bar_share = (
        sum((s["duration"] * s["bar_share"] for s in segments),
            Fraction(0)) / total if total else Fraction(0))
    by_kind = {}
    for kind in KINDS:
        group = [s for s in segments if s["kind"] == kind]
        by_kind[kind] = {
            "count": len(group),
            "duration": _out(sum((s["duration"] for s in group),
                                 Fraction(0))),
        }
    worst = None
    for segment in segments:  # égalité : le premier gagne (documenté)
        if worst is None or segment["bar_share"] > worst["bar_share"]:
            worst = segment
    max_asymmetry = max((s["max_asymmetry"] for s in segments),
                        default=Fraction(0))
    asymmetric_count = sum(1 for s in segments
                           if s["max_asymmetry"] > 0)

    ratio_changes = []
    frame_ratio_changes = 0
    kind_changes = 0
    for prev, cur in zip(segments, segments[1:]):
        if cur["frame_ratio"] != prev["frame_ratio"]:
            frame_ratio_changes += 1
        if cur["kind"] != prev["kind"]:
            kind_changes += 1
        if cur["content_ratio"] != prev["content_ratio"]:
            ratio_changes.append({
                "from_index": prev["index"],
                "to_index": cur["index"],
                "at": _out(cur["start"]),
                "adjacent": cur["start"] == prev["end"],
                "from_content_ratio": _out(prev["content_ratio"]),
                "to_content_ratio": _out(cur["content_ratio"]),
                "from_kind": prev["kind"],
                "to_kind": cur["kind"],
            })

    over = []
    for segment in segments:
        seuil = thresholds[segment["intention"]]
        if segment["bar_share"] > seuil:  # égalité = conforme (strict)
            item = _summary(segment)
            item["threshold"] = _out(seuil)
            item["excess"] = _out(segment["bar_share"] - seuil)
            item["raison"] = "part_barres_au_dela_du_seuil"
            over.append(item)

    if any(item["intention"] == "inconnu" for item in over):
        verdict = "non_conforme"
    elif over or not segments:
        # Rien de déclaré n'est pas « conforme » : rien n'a été évalué.
        verdict = "a_revoir"
    else:
        verdict = "conforme"

    warnings = []
    if not segments:
        warnings.append("aucun_segment_declare")
    if any(s["intention"] == "inconnu" for s in segments):
        warnings.append("intention_inconnue_presente")
    if segments and total < duration:
        warnings.append("couverture_partielle")
    if max_asymmetry > ASYMMETRY_WARN_RATIO:
        warnings.append("barres_asymetriques")
    if weighted_bar_share > HIGH_BAR_SHARE:
        warnings.append("part_barres_elevee")
    if len(ratio_changes) >= RATIO_CHANGES_WARN:
        warnings.append("changements_de_ratio_multiples")
    if any(s["kind"] == "windowbox" for s in segments):
        warnings.append("windowbox_present")
    if len(segments) == MAX_SEGMENTS:
        warnings.append("plafond_segments_atteint")
    warnings, warnings_truncated, warnings_omitted = _bounded(
        warnings, MAX_WARNINGS)

    summaries, summaries_truncated, summaries_omitted = _bounded(
        [_summary(s) for s in segments], max_output_items)
    changes, changes_truncated, changes_omitted = _bounded(
        ratio_changes, max_output_items)
    review_items, review_truncated, review_omitted = _bounded(
        over, max_output_items)

    return {
        "schema": REPORT_SCHEMA,
        "asset_id": asset_id,
        "duration": _out(duration),
        "thresholds": {i: _out(thresholds[i]) for i in INTENTIONS},
        "segments_count": len(segments),
        "total_declared_duration": _out(total),
        "declared_ratio": _out(total / duration),
        "affected_duration": _out(affected),
        "affected_ratio": _out(affected / duration),
        "weighted_bar_share": _out(weighted_bar_share),
        "by_kind": by_kind,
        "distinct_frame_ratios": len({s["frame_ratio"]
                                      for s in segments}),
        "distinct_content_ratios": len({s["content_ratio"]
                                        for s in segments}),
        "content_ratio_changes": len(ratio_changes),
        "frame_ratio_changes": frame_ratio_changes,
        "kind_changes": kind_changes,
        "asymmetric_segments": asymmetric_count,
        "max_asymmetry": _out(max_asymmetry),
        "worst_segment": None if worst is None else _summary(worst),
        "over_threshold_count": len(over),
        "verdict": verdict,
        "warnings": warnings,
        "warnings_truncated": warnings_truncated,
        "warnings_omitted_count": warnings_omitted,
        "segment_summaries": summaries,
        "segment_summaries_truncated": summaries_truncated,
        "segment_summaries_omitted_count": summaries_omitted,
        "ratio_changes": changes,
        "ratio_changes_truncated": changes_truncated,
        "ratio_changes_omitted_count": changes_omitted,
        # Proposition de revue seulement : aucun recadrage n'est
        # désigné, proposé comme action, ni appliqué.
        "review_proposal": {
            "action": "revue_humaine_seulement",
            "items": copy.deepcopy(review_items),
            "items_total": len(over),
            "truncated": review_truncated,
            "omitted_count": review_omitted,
            "recadrage_designe": False,
            "recadrage_automatique": False,
        },
        "pixels_analyzed": False,
        "media_read": False,
    }
