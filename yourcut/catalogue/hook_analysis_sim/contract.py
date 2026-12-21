"""Prototype logique pure : contrat d'analyse du hook d'un Short IA.

Analyse *déclarative* uniquement : l'hôte déclare les événements des
premières secondes d'un Short (accroche texte / visuelle / sonore, sujet,
promesse, preuve...) dans une fenêtre exacte, avec des scores déclarés
rationnels bornés (clarté, lisibilité). Aucun média n'est lu, aucune
détection réelle n'est prétendue, la vidéo n'est jamais modifiée.

Aucune prédiction : ce contrat ne prédit ni rétention, ni vues, ni
performance. Il calcule seulement, en entiers et rationnels exacts, des
délais déclarés (premier sujet / promesse / preuve), une densité
d'événements, des trous et un verdict prudent *par rapport aux cibles
déclarées*. La sortie est une proposition de revue seulement, jamais
appliquée ; toute modification future exige un plan exact, un aperçu et
une approbation humaine.

Contrat fail-closed : champs inconnus ou interdits (chemins, application
automatique, prédiction garantie), booléens déguisés en nombres,
flottants, événements hors fenêtre, chevauchements, doublons et ordre non
monotone sont refusés par des erreurs nommées, sans résultat partiel.
Le texte déclaré (libellés) n'est jamais échoé, ni en erreur ni en sortie.
"""

from __future__ import annotations

import json
import re
import unicodedata
from fractions import Fraction

SCHEMA = "yourcut.hook_analysis.request.v1"
RESULT_SCHEMA = "yourcut.hook_analysis.result.v1"

MAX_EVENTS = 128
MAX_ID_LEN = 64
MAX_LABEL_LEN = 80
MIN_WINDOW_MS = 500
MAX_WINDOW_MS = 30_000  # fenêtre « premières secondes » déclarée
MAX_WINDOW_START_MS = 60_000
MAX_SCORE_DENOMINATOR = 1_000
MAX_WARNINGS = 64
MAX_RECOMMENDATIONS = 64
MAX_INPUT_NODES = 10_000
MAX_OUTPUT_JSON_BYTES = 262_144

EVENT_KINDS = frozenset(
    {"sujet", "promesse", "preuve", "question", "contraste", "appel_action", "autre"}
)
CHANNELS = frozenset({"texte", "visuel", "sonore", "mixte"})

# Profils cibles fermés : bornes indicatives déclarées, à valider par Nlox.
# Ce ne sont pas des seuils de rétention : seulement des cibles de revue.
PROFILES = {
    "short_standard": {
        "sujet_max_ms": 1_500,
        "promesse_max_ms": 3_000,
        "preuve_max_ms": 5_000,
        "trou_max_ms": 1_000,
    },
    "short_rapide": {
        "sujet_max_ms": 800,
        "promesse_max_ms": 1_500,
        "preuve_max_ms": 3_000,
        "trou_max_ms": 600,
    },
    "short_pose": {
        "sujet_max_ms": 2_500,
        "promesse_max_ms": 4_500,
        "preuve_max_ms": 8_000,
        "trou_max_ms": 1_500,
    },
}
DEFAULT_PROFILE = "short_standard"

# Lisibilité déclarée minimale de revue (rationnel exact), pas une mesure.
MIN_LISIBILITE = Fraction(1, 2)
MIN_CLARTE = Fraction(1, 2)

_FORBIDDEN_KEYS = frozenset(
    {
        "path", "file", "filepath", "file_path", "url", "uri", "source",
        "chemin", "fichier", "delete", "remove", "supprimer", "suppression",
        "erase", "apply", "auto_apply", "apply_automatically", "appliquer",
        "execute", "publish", "publier",
    }
)
_PREDICTION_KEYS = frozenset(
    {
        "prediction", "prediction_retention", "retention_predite",
        "retention_garantie", "retention_guarantee", "vues_garanties",
        "vues_predites", "score_viral", "viralite", "garantie",
        "guaranteed_views", "predicted_retention",
    }
)
_REQUEST_KEYS = frozenset(
    {"schema", "asset_id", "project_id", "window", "events", "profile", "targets"}
)
_REQUIRED_REQUEST_KEYS = frozenset({"schema", "asset_id", "project_id", "window", "events"})
_WINDOW_KEYS = frozenset({"start_ms", "duration_ms"})
_EVENT_KEYS = frozenset(
    {"event_id", "kind", "channel", "start_ms", "duration_ms", "label", "scores"}
)
_REQUIRED_EVENT_KEYS = frozenset({"event_id", "kind", "channel", "start_ms", "duration_ms"})
_SCORE_KEYS = frozenset({"clarte", "lisibilite"})
_RATIONAL_KEYS = frozenset({"numerateur", "denominateur"})
_TARGET_KEYS = frozenset({"sujet_max_ms", "promesse_max_ms", "preuve_max_ms", "trou_max_ms"})
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")


class HookAnalysisError(ValueError):
    """Refus nommé du contrat (fail-closed, aucun résultat partiel)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> None:
    raise HookAnalysisError(code, message)


def _scan_forbidden(node, budget: list, depth: int = 0) -> None:
    """Refuse clés interdites/prédictives à toute profondeur, budget borné.

    Ne cite jamais la clé ni la valeur rencontrée (texte non échoé).
    Profondeur bornée : une entrée hostile profondément imbriquée est
    refusée par un code nommé, jamais par un dépassement de récursion.
    """
    budget[0] -= 1
    if budget[0] < 0 or depth > 32:
        _fail("entree_trop_grande", "entrée trop volumineuse")
    if isinstance(node, dict):
        for key, value in node.items():
            if not isinstance(key, str):
                _fail("type_invalide", "clé non textuelle refusée")
            lowered = key.lower()
            if lowered in _PREDICTION_KEYS:
                _fail("prediction_interdite", "prédiction/garantie interdite dans ce contrat")
            if lowered in _FORBIDDEN_KEYS:
                _fail("champ_interdit", "champ interdit dans ce contrat")
            _scan_forbidden(value, budget, depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _scan_forbidden(item, budget, depth + 1)


def _check_keys(obj: dict, allowed: frozenset, required: frozenset, where: str) -> None:
    keys = set(obj)
    if keys - allowed:
        _fail("champ_inconnu", f"champ inconnu dans {where}")
    if required - keys:
        _fail("champ_manquant", f"champ requis manquant dans {where}")


def _strict_int(value, where: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        _fail("booleen_deguise", f"booléen déguisé en nombre dans {where}")
    if isinstance(value, float):
        _fail("flottant_interdit", f"flottant interdit dans {where} (entier exact requis)")
    if not isinstance(value, int):
        _fail("type_invalide", f"entier exact requis dans {where}")
    if value < minimum or value > maximum:
        _fail("entier_hors_bornes", f"entier hors bornes dans {where}")
    return value


def _identifier(value, where: str) -> str:
    if not isinstance(value, str) or not value or len(value) > MAX_ID_LEN:
        _fail("identifiant_invalide", f"identifiant invalide dans {where}")
    if not _ID_RE.fullmatch(value):
        _fail("identifiant_invalide", f"identifiant invalide dans {where}")
    return value


def _label(value, where: str) -> None:
    """Valide un libellé borné ; il n'est ni conservé ni échoé."""
    if not isinstance(value, str):
        _fail("type_invalide", f"libellé textuel requis dans {where}")
    if len(value) > MAX_LABEL_LEN:
        _fail("texte_trop_long", f"libellé trop long dans {where}")
    if "/" in value or "\\" in value or "://" in value:
        _fail("chemin_interdit", f"chemin libre interdit dans {where}")
    for char in value:
        if unicodedata.category(char) in {"Cc", "Cf", "Cs"}:
            _fail("texte_invalide", f"caractère de contrôle/format interdit dans {where}")


def _rational(value, where: str) -> Fraction:
    if not isinstance(value, dict):
        _fail("score_invalide", f"score rationnel {{numerateur, denominateur}} requis dans {where}")
    _check_keys(value, _RATIONAL_KEYS, _RATIONAL_KEYS, where)
    numerator = _strict_int(value["numerateur"], where, 0, MAX_SCORE_DENOMINATOR)
    denominator = _strict_int(value["denominateur"], where, 1, MAX_SCORE_DENOMINATOR)
    if numerator > denominator:
        _fail("score_invalide", f"score déclaré supérieur à 1 dans {where}")
    return Fraction(numerator, denominator)


def _fraction_out(value: Fraction | None):
    if value is None:
        return None
    return {"numerateur": value.numerator, "denominateur": value.denominator}


def _milli_half_up(value: Fraction) -> int:
    """Affichage dérivé arrondi half-up ; jamais utilisé pour décider."""
    scaled = value * 1000
    return (scaled.numerator * 2 + scaled.denominator) // (2 * scaled.denominator)


def analyze_hook(request) -> dict:
    """Analyse déclarative du hook. Pure, idempotente, sans mutation."""
    if not isinstance(request, dict):
        _fail("type_invalide", "requête objet requise")
    _scan_forbidden(request, [MAX_INPUT_NODES])
    _check_keys(request, _REQUEST_KEYS, _REQUIRED_REQUEST_KEYS, "requête")
    if request["schema"] != SCHEMA:
        _fail("schema_invalide", "schéma de requête inconnu")
    asset_id = _identifier(request["asset_id"], "asset_id")
    project_id = _identifier(request["project_id"], "project_id")

    window = request["window"]
    if not isinstance(window, dict):
        _fail("type_invalide", "fenêtre objet requise")
    _check_keys(window, _WINDOW_KEYS, _WINDOW_KEYS, "window")
    window_start = _strict_int(window["start_ms"], "window.start_ms", 0, MAX_WINDOW_START_MS)
    window_duration = _strict_int(
        window["duration_ms"], "window.duration_ms", MIN_WINDOW_MS, MAX_WINDOW_MS
    )
    window_end = window_start + window_duration

    profile_name = request.get("profile", DEFAULT_PROFILE)
    if not isinstance(profile_name, str) or profile_name not in PROFILES:
        _fail("profil_inconnu", "profil cible inconnu")
    targets = dict(PROFILES[profile_name])
    if "targets" in request:
        raw_targets = request["targets"]
        if not isinstance(raw_targets, dict) or not raw_targets:
            _fail("cibles_invalides", "cibles objet non vide requises")
        _check_keys(raw_targets, _TARGET_KEYS, frozenset(), "targets")
        for key, value in raw_targets.items():
            targets[key] = _strict_int(value, f"targets.{key}", 0, MAX_WINDOW_MS)
            if targets[key] > window_duration:
                _fail("cibles_invalides", f"cible {key} supérieure à la fenêtre déclarée")
    # Les cibles par défaut d'un profil peuvent dépasser une petite fenêtre :
    # le contrôle correspondant ne se déclenche alors simplement jamais.

    raw_events = request["events"]
    if isinstance(raw_events, tuple) or not isinstance(raw_events, list):
        _fail("type_invalide", "events liste requise")
    if not raw_events:
        _fail("evenements_vides", "aucun événement déclaré dans la fenêtre du hook")
    if len(raw_events) > MAX_EVENTS:
        _fail("trop_evenements", "trop d'événements déclarés")

    events = []
    seen_ids = set()
    previous = None
    for index, raw in enumerate(raw_events):
        where = f"events[{index}]"
        if not isinstance(raw, dict):
            _fail("type_invalide", f"événement objet requis dans {where}")
        _check_keys(raw, _EVENT_KEYS, _REQUIRED_EVENT_KEYS, where)
        event_id = _identifier(raw["event_id"], where)
        if event_id in seen_ids:
            _fail("doublon_identifiant", f"identifiant d'événement en double dans {where}")
        seen_ids.add(event_id)
        kind = raw["kind"]
        if not isinstance(kind, str) or kind not in EVENT_KINDS:
            _fail("type_evenement_inconnu", f"type d'événement inconnu dans {where}")
        channel = raw["channel"]
        if not isinstance(channel, str) or channel not in CHANNELS:
            _fail("canal_inconnu", f"canal inconnu dans {where}")
        start = _strict_int(raw["start_ms"], where, 0, MAX_WINDOW_START_MS + MAX_WINDOW_MS)
        duration = _strict_int(raw["duration_ms"], where, 1, MAX_WINDOW_MS)
        if start < window_start or start + duration > window_end:
            _fail("evenement_hors_fenetre", f"événement hors de la fenêtre déclarée dans {where}")
        if previous is not None:
            if start < previous["start_ms"]:
                _fail("evenements_non_ordonnes", f"événements non ordonnés dans {where}")
            if start < previous["start_ms"] + previous["duration_ms"]:
                _fail("chevauchement", f"chevauchement d'événements dans {where}")
        if "label" in raw:
            _label(raw["label"], where)
        scores = {}
        if "scores" in raw:
            raw_scores = raw["scores"]
            if not isinstance(raw_scores, dict) or not raw_scores:
                _fail("score_invalide", f"scores objet non vide requis dans {where}")
            _check_keys(raw_scores, _SCORE_KEYS, frozenset(), where)
            for name, value in raw_scores.items():
                scores[name] = _rational(value, where)
            if "lisibilite" in scores and channel not in {"texte", "mixte"}:
                _fail(
                    "score_incoherent",
                    f"lisibilité déclarée sur un canal sans texte dans {where}",
                )
        event = {
            "event_id": event_id,
            "kind": kind,
            "channel": channel,
            "start_ms": start,
            "duration_ms": duration,
            "scores": scores,
        }
        events.append(event)
        previous = event

    # --- Calculs exacts (entiers / rationnels, aucune prédiction) ---
    def first_delay(kind=None, channel=None):
        for event in events:
            if kind is not None and event["kind"] != kind:
                continue
            if channel is not None and event["channel"] != channel:
                continue
            return event["start_ms"] - window_start
        return None

    delays = {
        "premier_sujet_ms": first_delay(kind="sujet"),
        "premiere_promesse_ms": first_delay(kind="promesse"),
        "premiere_preuve_ms": first_delay(kind="preuve"),
        "premiere_question_ms": first_delay(kind="question"),
        "premier_texte_ms": first_delay(channel="texte"),
        "premier_visuel_ms": first_delay(channel="visuel"),
        "premier_sonore_ms": first_delay(channel="sonore"),
    }
    counts_by_kind = {kind: 0 for kind in sorted(EVENT_KINDS)}
    counts_by_channel = {channel: 0 for channel in sorted(CHANNELS)}
    for event in events:
        counts_by_kind[event["kind"]] += 1
        counts_by_channel[event["channel"]] += 1

    covered_ms = sum(event["duration_ms"] for event in events)
    density = Fraction(len(events) * 1000, window_duration)  # événements / seconde
    coverage = Fraction(covered_ms, window_duration)
    head_gap = events[0]["start_ms"] - window_start
    tail_gap = window_end - (events[-1]["start_ms"] + events[-1]["duration_ms"])
    internal_gaps = [
        nxt["start_ms"] - (cur["start_ms"] + cur["duration_ms"])
        for cur, nxt in zip(events, events[1:])
    ]
    largest_internal_gap = max(internal_gaps, default=0)
    gaps_over_target = sum(1 for gap in internal_gaps if gap > targets["trou_max_ms"])

    def score_stats(name):
        values = [e["scores"][name] for e in events if name in e["scores"]]
        if not values:
            return {"declares": 0, "moyenne": None, "minimum": None}
        return {
            "declares": len(values),
            "moyenne": _fraction_out(sum(values, Fraction(0)) / len(values)),
            "minimum": _fraction_out(min(values)),
        }

    warnings = []
    recommendations = []

    def warn(code, event_id=None):
        warnings.append({"code": code, "event_id": event_id})

    def recommend(code, event_id=None):
        recommendations.append({"code": code, "event_id": event_id, "action": "a_revoir"})

    if window_start != 0:
        warn("fenetre_ne_commence_pas_a_zero")
    if delays["premier_sujet_ms"] is None:
        warn("sujet_non_declare")
        recommend("declarer_ou_avancer_le_sujet")
    elif delays["premier_sujet_ms"] > targets["sujet_max_ms"]:
        warn("sujet_apres_cible")
        recommend("avancer_le_sujet_a_revoir")
    if delays["premiere_promesse_ms"] is None:
        warn("promesse_non_declaree")
        recommend("declarer_ou_avancer_la_promesse")
    elif delays["premiere_promesse_ms"] > targets["promesse_max_ms"]:
        warn("promesse_apres_cible")
        recommend("avancer_la_promesse_a_revoir")
    if delays["premiere_preuve_ms"] is None:
        warn("preuve_non_declaree_dans_fenetre")
    elif delays["premiere_preuve_ms"] > targets["preuve_max_ms"]:
        warn("preuve_apres_cible")
        recommend("avancer_la_preuve_a_revoir")
    if head_gap > targets["trou_max_ms"]:
        warn("trou_initial_apres_cible")
        recommend("reduire_le_trou_initial_a_revoir")
    if largest_internal_gap > targets["trou_max_ms"]:
        warn("trou_interne_apres_cible")
        recommend("reduire_le_plus_grand_trou_a_revoir")
    if counts_by_channel["texte"] == 0 and counts_by_channel["mixte"] == 0:
        warn("aucune_accroche_texte_declaree")
    if counts_by_channel["visuel"] == 0 and counts_by_channel["mixte"] == 0:
        warn("aucune_accroche_visuelle_declaree")
    if counts_by_channel["sonore"] == 0 and counts_by_channel["mixte"] == 0:
        warn("aucune_accroche_sonore_declaree")
    for event in events:
        if event["channel"] in {"texte", "mixte"} and "lisibilite" not in event["scores"]:
            warn("lisibilite_non_declaree", event["event_id"])
        lisibilite = event["scores"].get("lisibilite")
        if lisibilite is not None and lisibilite < MIN_LISIBILITE:
            warn("lisibilite_declaree_faible", event["event_id"])
            recommend("ameliorer_lisibilite_a_revoir", event["event_id"])
        clarte = event["scores"].get("clarte")
        if clarte is not None and clarte < MIN_CLARTE:
            warn("clarte_declaree_faible", event["event_id"])
            recommend("clarifier_a_revoir", event["event_id"])

    # Verdict prudent, uniquement par rapport aux cibles déclarées.
    if delays["premier_sujet_ms"] is None or delays["premiere_promesse_ms"] is None:
        verdict = "donnees_insuffisantes"
    elif (
        delays["premier_sujet_ms"] > 2 * targets["sujet_max_ms"]
        or delays["premiere_promesse_ms"] > 2 * targets["promesse_max_ms"]
    ):
        verdict = "a_revoir_prioritaire"
    elif recommendations:
        verdict = "a_revoir"
    else:
        verdict = "conforme_aux_cibles_declarees"

    result = {
        "schema": RESULT_SCHEMA,
        "asset_id": asset_id,
        "project_id": project_id,
        "profile": profile_name,
        "targets": targets,
        "window": {"start_ms": window_start, "duration_ms": window_duration},
        "event_count": len(events),
        "counts_by_kind": counts_by_kind,
        "counts_by_channel": counts_by_channel,
        "delays": delays,
        "density_events_per_second": _fraction_out(density),
        "density_events_per_second_milli": _milli_half_up(density),
        "coverage": _fraction_out(coverage),
        "covered_ms": covered_ms,
        "gaps": {
            "trou_initial_ms": head_gap,
            "trou_final_ms": tail_gap,
            "plus_grand_trou_interne_ms": largest_internal_gap,
            "trous_internes_apres_cible": gaps_over_target,
        },
        "scores": {"clarte": score_stats("clarte"), "lisibilite": score_stats("lisibilite")},
        "verdict": verdict,
        "warnings": warnings[:MAX_WARNINGS],
        "warnings_total": len(warnings),
        "warnings_truncated": len(warnings) > MAX_WARNINGS,
        "recommendations": recommendations[:MAX_RECOMMENDATIONS],
        "recommendations_total": len(recommendations),
        "recommendations_truncated": len(recommendations) > MAX_RECOMMENDATIONS,
        "proposition_revue_seulement": True,
        "applique": False,
        "aucune_prediction": True,
    }
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(encoded) > MAX_OUTPUT_JSON_BYTES:
        _fail("sortie_trop_grande", "sortie bornée dépassée")
    return result


def _demo() -> dict:
    return analyze_hook(
        {
            "schema": SCHEMA,
            "asset_id": "short-demo",
            "project_id": "projet-demo",
            "window": {"start_ms": 0, "duration_ms": 5000},
            "events": [
                {
                    "event_id": "e1", "kind": "question", "channel": "texte",
                    "start_ms": 0, "duration_ms": 900, "label": "Tu connais ce truc ?",
                    "scores": {
                        "clarte": {"numerateur": 4, "denominateur": 5},
                        "lisibilite": {"numerateur": 9, "denominateur": 10},
                    },
                },
                {
                    "event_id": "e2", "kind": "sujet", "channel": "visuel",
                    "start_ms": 900, "duration_ms": 1100,
                },
                {
                    "event_id": "e3", "kind": "promesse", "channel": "sonore",
                    "start_ms": 2000, "duration_ms": 1200,
                    "scores": {"clarte": {"numerateur": 3, "denominateur": 4}},
                },
                {
                    "event_id": "e4", "kind": "preuve", "channel": "mixte",
                    "start_ms": 3200, "duration_ms": 1800,
                    "scores": {"lisibilite": {"numerateur": 2, "denominateur": 3}},
                },
            ],
        }
    )
