"""Prototype — contrat QC clignotements IA (logique pure, non câblée).

QC *déclaratif* de clignotements / changements lumineux rapides à partir
d'échantillons **déjà mesurés par l'hôte** et fournis en entrée. Ce module
ne lit aucun fichier, n'analyse aucun pixel, ne mesure aucun clignotement
réel et ne prétend à **aucune conformité médicale ou réglementaire**
(pas de photosensibilité, pas de norme broadcast, rien). Il signale
seulement, à titre de proposition à revoir par un humain, les
dépassements de seuils *déclarés* dans la demande. Même sans alerte, le
verdict dit uniquement « aucun dépassement des seuils déclarés » — jamais
« sûr », jamais « sûr pour tous ».

Contrat fail-closed (demande IA fermée, dict JSON-like) :

- Champs fermés à chaque niveau : champ inconnu, champ manquant, chemin
  (``path``/``url``/…), demande de correction automatique
  (``auto_correct``/``apply``/``delete``/…) = refus nommé
  (:class:`FlashQcRefusal` avec ``code``), aucun résultat partiel.
- Nombres exacts uniquement : rationnels ``{"num": int, "den": int}``
  bornés. Tout flottant (même ``0.5``) est refusé comme ambigu pour une
  décision ; tout booléen déguisé en nombre est refusé.
- Échantillons bornés, instants strictement croissants (dupliqués ou non
  monotones refusés, jamais triés en silence), luminance et fraction
  d'image déclarées dans [0, 1], couleur saturée déclarée dans un
  ensemble fermé. Confiance : ``declare_non_verifie`` — l'hôte déclare,
  ce module ne vérifie rien.
- Profil fermé ``provisoire_v1`` (documenté comme provisoire, sans valeur
  normative) ; seuils exacts bornés et fenêtre temporelle exacte fournis
  explicitement dans chaque demande.
- Un verdict revendiqué (``claimed_verdict``) n'est jamais cru : il est
  ignoré, signalé en avertissement, et le verdict est toujours calculé.

Calculs exacts déterministes (``fractions.Fraction``) : une transition
entre échantillons consécutifs est *qualifiée* si |Δluminance| >= seuil
**ou** si la couleur saturée rouge apparaît/disparaît, et si la fraction
d'image concernée (max des deux extrémités, choix prudent) >= seuil de
fraction. Nombre maximal de transitions qualifiées dans toute fenêtre
glissante semi-ouverte [t, t+fenêtre) ancrée sur une transition, pire
fenêtre (la plus précoce en cas d'égalité), segments à risque fusionnés
là où le maximum dépasse le nombre autorisé.

Sortie proposition seulement : alertes horodatées bornées (troncature
signalée avec totaux), recommandations de revue humaine et d'outil
spécialisé, rien n'est appliqué, aucun segment n'est désigné pour
suppression automatique. Une correction future exigerait un plan exact,
un aperçu et une approbation humaine — hors de ce prototype.
Idempotent, sans mutation de l'entrée, avertissements triés.
"""
from __future__ import annotations

import bisect
import re
from fractions import Fraction

PROFILE_PROVISOIRE_V1 = "provisoire_v1"
_PROFILES = frozenset({PROFILE_PROVISOIRE_V1})

MAX_SAMPLES = 20_000
MAX_ALERTS_RETURNED = 200
MAX_SEGMENTS_RETURNED = 100
MAX_INSTANT_S = Fraction(86_400)          # 24 h
MAX_WINDOW_S = Fraction(60)
MAX_TRANSITIONS_ALLOWED = 10_000
_MAX_DEN = 1_000_000
_MAX_NUM_ABS = 10 ** 12

_SATURATED = frozenset({"aucune", "rouge_sature", "autre_saturee", "inconnue"})
_CLAIMED_VERDICTS = frozenset({"safe", "a_risque", "inconnu"})

_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

_PATH_FIELDS = frozenset({
    "path", "chemin", "file", "fichier", "url", "uri", "filename",
    "filepath", "source_path", "media_path",
})
_AUTO_FIELDS = frozenset({
    "auto_correct", "auto_correction", "correction_automatique",
    "apply", "appliquer", "delete", "supprimer", "remove",
    "suppression_automatique", "delete_segments", "fix", "corriger",
})

_REQUEST_FIELDS = frozenset({
    "asset_id", "profile", "thresholds", "samples", "claimed_verdict",
})
_REQUEST_REQUIRED = frozenset({"asset_id", "profile", "thresholds", "samples"})
_THRESHOLD_FIELDS = frozenset({
    "delta_luminance_min", "area_fraction_min", "window_seconds",
    "max_transitions_per_window",
})
_SAMPLE_FIELDS = frozenset({"t", "luminance", "area_fraction", "saturated_color"})

_RECOMMENDATIONS = (
    "revue_humaine_des_alertes_horodatees",
    "outil_specialise_valide_pour_toute_conclusion_de_conformite",
    "correction_future_uniquement_plan_exact_apercu_approbation_humaine",
)

_DISCLAIMER_FR = (
    "Prototype déclaratif : échantillons déclarés par l'hôte, non vérifiés. "
    "Aucune conformité médicale ou réglementaire n'est établie ni garantie ; "
    "l'absence d'alerte signifie seulement qu'aucun dépassement des seuils "
    "déclarés n'a été constaté sur les échantillons fournis, jamais que le "
    "contenu est sûr pour tous."
)


class FlashQcRefusal(ValueError):
    """Refus nommé du contrat (fail-closed, aucun résultat partiel)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _refuse(code: str, detail: str) -> FlashQcRefusal:
    return FlashQcRefusal(code, detail)


def _check_closed(obj: object, allowed: frozenset, required: frozenset,
                  where: str) -> dict:
    if isinstance(obj, bool) or not isinstance(obj, dict):
        raise _refuse("TYPE_INVALIDE", f"{where} doit être un objet")
    for key in obj:
        if not isinstance(key, str):
            raise _refuse("TYPE_INVALIDE", f"{where}: clé non textuelle")
        lowered = key.lower()
        if lowered in _PATH_FIELDS:
            raise _refuse("CHEMIN_INTERDIT",
                          f"{where}.{key}: aucun chemin/fichier accepté")
        if lowered in _AUTO_FIELDS:
            raise _refuse("CORRECTION_AUTOMATIQUE_INTERDITE",
                          f"{where}.{key}: aucune correction automatique")
        if key not in allowed:
            raise _refuse("CHAMP_INCONNU", f"{where}.{key}")
    for key in sorted(required):
        if key not in obj:
            raise _refuse("CHAMP_MANQUANT", f"{where}.{key}")
    return obj


def _exact_int(value: object, where: str) -> int:
    if isinstance(value, bool):
        raise _refuse("TYPE_INVALIDE",
                      f"{where}: booléen déguisé en nombre refusé")
    if isinstance(value, float):
        raise _refuse("FLOTTANT_AMBIGU_INTERDIT",
                      f"{where}: flottant ambigu pour une décision, "
                      "rationnel exact {num, den} requis")
    if not isinstance(value, int):
        raise _refuse("TYPE_INVALIDE", f"{where} doit être un entier exact")
    return value


def _rational(value: object, where: str) -> Fraction:
    if isinstance(value, bool):
        raise _refuse("TYPE_INVALIDE",
                      f"{where}: booléen déguisé en nombre refusé")
    if isinstance(value, float):
        raise _refuse("FLOTTANT_AMBIGU_INTERDIT",
                      f"{where}: flottant ambigu pour une décision, "
                      "rationnel exact {num, den} requis")
    obj = _check_closed(value, frozenset({"num", "den"}),
                        frozenset({"num", "den"}), where)
    num = _exact_int(obj["num"], f"{where}.num")
    den = _exact_int(obj["den"], f"{where}.den")
    if den <= 0 or den > _MAX_DEN or abs(num) > _MAX_NUM_ABS:
        raise _refuse("RATIONNEL_INVALIDE",
                      f"{where}: num/den hors bornes exactes")
    return Fraction(num, den)


def _bounded(value: Fraction, low: Fraction, high: Fraction, where: str,
             low_inclusive: bool = True) -> Fraction:
    below = value < low if low_inclusive else value <= low
    if below or value > high:
        raise _refuse("VALEUR_HORS_BORNES", f"{where}={value} hors bornes")
    return value


def _rat_out(value: Fraction) -> dict:
    return {"num": value.numerator, "den": value.denominator}


def evaluate_flash_qc(request: object) -> dict:
    """Évalue une demande fermée ; lève :class:`FlashQcRefusal` sinon.

    Ne mute jamais ``request`` ; deux appels identiques donnent des
    résultats identiques.
    """
    req = _check_closed(request, _REQUEST_FIELDS, _REQUEST_REQUIRED, "demande")

    asset_id = req["asset_id"]
    if (not isinstance(asset_id, str)
            or not _ASSET_ID_RE.fullmatch(asset_id)  # fullmatch: pas de \n final
            or ".." in asset_id):
        raise _refuse("ASSET_ID_INVALIDE",
                      "asset_id opaque [A-Za-z0-9_.:-], sans chemin")
    profile = req["profile"]
    if not isinstance(profile, str) or profile not in _PROFILES:
        raise _refuse("PROFIL_INCONNU",
                      f"profil fermé, seul {PROFILE_PROVISOIRE_V1} "
                      "(provisoire, sans valeur normative) est accepté")

    warnings = {
        "aucune_conformite_medicale_ou_reglementaire",
        "clignotements_entre_echantillons_non_observables",
        "echantillons_declares_non_verifies",
    }
    if "claimed_verdict" in req:
        claimed = req["claimed_verdict"]
        if not isinstance(claimed, str) or claimed not in _CLAIMED_VERDICTS:
            raise _refuse("VERDICT_REVANDIQUE_INVALIDE",
                          "claimed_verdict hors ensemble fermé")
        warnings.add("verdict_revandique_ignore")

    thr = _check_closed(req["thresholds"], _THRESHOLD_FIELDS,
                        _THRESHOLD_FIELDS, "demande.thresholds")
    delta_min = _bounded(
        _rational(thr["delta_luminance_min"], "thresholds.delta_luminance_min"),
        Fraction(0), Fraction(1), "thresholds.delta_luminance_min",
        low_inclusive=False)
    area_min = _bounded(
        _rational(thr["area_fraction_min"], "thresholds.area_fraction_min"),
        Fraction(0), Fraction(1), "thresholds.area_fraction_min")
    window = _bounded(
        _rational(thr["window_seconds"], "thresholds.window_seconds"),
        Fraction(0), MAX_WINDOW_S, "thresholds.window_seconds",
        low_inclusive=False)
    max_allowed = _exact_int(thr["max_transitions_per_window"],
                             "thresholds.max_transitions_per_window")
    if max_allowed < 0 or max_allowed > MAX_TRANSITIONS_ALLOWED:
        raise _refuse("VALEUR_HORS_BORNES",
                      "thresholds.max_transitions_per_window hors bornes")

    raw_samples = req["samples"]
    if isinstance(raw_samples, bool) or not isinstance(raw_samples, list):
        raise _refuse("TYPE_INVALIDE", "demande.samples doit être une liste")
    if len(raw_samples) > MAX_SAMPLES:
        raise _refuse("TROP_ECHANTILLONS",
                      f"{len(raw_samples)} > {MAX_SAMPLES}")

    samples = []  # (t, luminance, area, saturated) en Fractions exactes
    previous_t = None
    for i, raw in enumerate(raw_samples):
        where = f"samples[{i}]"
        obj = _check_closed(raw, _SAMPLE_FIELDS, _SAMPLE_FIELDS, where)
        t = _bounded(_rational(obj["t"], f"{where}.t"),
                     Fraction(0), MAX_INSTANT_S, f"{where}.t")
        luminance = _bounded(_rational(obj["luminance"], f"{where}.luminance"),
                             Fraction(0), Fraction(1), f"{where}.luminance")
        area = _bounded(
            _rational(obj["area_fraction"], f"{where}.area_fraction"),
            Fraction(0), Fraction(1), f"{where}.area_fraction")
        saturated = obj["saturated_color"]
        if not isinstance(saturated, str) or saturated not in _SATURATED:
            raise _refuse("COULEUR_SATUREE_INCONNUE",
                          f"{where}.saturated_color hors ensemble fermé")
        if previous_t is not None:
            if t == previous_t:
                raise _refuse("INSTANT_DUPLIQUE", f"{where}.t dupliqué")
            if t < previous_t:
                raise _refuse("INSTANTS_NON_MONOTONES",
                              f"{where}.t non monotone (jamais trié)")
        previous_t = t
        samples.append((t, luminance, area, saturated))

    if any(s[3] == "inconnue" for s in samples):
        warnings.add("couleur_saturee_inconnue_presente")
    if any(s[3] == "autre_saturee" for s in samples):
        # Seul le rouge saturé a une règle dédiée (provisoire) ; les autres
        # couleurs saturées ne sont évaluées que via le delta de luminance.
        warnings.add("couleur_saturee_autre_non_evaluee_hors_delta")
    if any(samples[i + 1][0] - samples[i][0] > window
           for i in range(len(samples) - 1)):
        warnings.add("trou_temporel_superieur_a_la_fenetre")

    # Transitions qualifiées entre échantillons consécutifs.
    qualified = []  # dicts internes, t en Fraction
    for i in range(len(samples) - 1):
        t0, lum0, area0, sat0 = samples[i]
        t1, lum1, area1, sat1 = samples[i + 1]
        delta = abs(lum1 - lum0)
        area_max = max(area0, area1)
        reasons = []
        if delta >= delta_min:
            reasons.append("delta_luminance")
        if (sat0 == "rouge_sature") != (sat1 == "rouge_sature"):
            reasons.append("rouge_sature")
        if reasons and area_max >= area_min:
            qualified.append({
                "index": i, "t_from": t0, "t_to": t1, "delta": delta,
                "direction": ("hausse" if lum1 > lum0
                              else "baisse" if lum1 < lum0 else "stable"),
                "area_max": area_max, "reasons": sorted(reasons),
            })
    if any("rouge_sature" in q["reasons"] for q in qualified):
        warnings.add("transition_rouge_sature_qualifiee")

    # Fenêtre glissante semi-ouverte [t, t+window), ancrée sur chaque
    # transition qualifiée (instant d'arrivée t_to) ; deux pointeurs O(n).
    times = [q["t_to"] for q in qualified]
    max_in_window = 0
    worst = None  # (count, start, end_excluded)
    risk_spans = []  # (start, last_transition_t) des fenêtres en dépassement
    j = 0
    for i, start in enumerate(times):
        if j < i:
            j = i
        while j + 1 < len(times) and times[j + 1] < start + window:
            j += 1
        count = j - i + 1 if times[j] < start + window else 0
        if count > max_in_window:
            max_in_window = count
            worst = (count, start, start + window)
        if count > max_allowed:
            risk_spans.append((start, times[j]))

    # Segments à risque : fusion des fenêtres en dépassement qui se
    # chevauchent ou se touchent.
    segments = []
    for start, end in risk_spans:
        if segments and start <= segments[-1][1]:
            if end > segments[-1][1]:
                segments[-1] = (segments[-1][0], end)
        else:
            segments.append((start, end))
    segment_out = []
    for start, end in segments[:MAX_SEGMENTS_RETURNED]:
        lo = bisect.bisect_left(times, start)
        hi = bisect.bisect_right(times, end)
        segment_out.append({
            "debut": _rat_out(start), "fin": _rat_out(end),
            "transitions_qualifiees": hi - lo,
        })
    if len(segments) > MAX_SEGMENTS_RETURNED:
        warnings.add("segments_tronques")

    alerts = [{
        "index_echantillon": q["index"],
        "t_from": _rat_out(q["t_from"]), "t_to": _rat_out(q["t_to"]),
        "delta_luminance": _rat_out(q["delta"]),
        "direction": q["direction"],
        "area_fraction_max": _rat_out(q["area_max"]),
        "raisons": list(q["reasons"]),
    } for q in qualified[:MAX_ALERTS_RETURNED]]
    if len(qualified) > MAX_ALERTS_RETURNED:
        warnings.add("alertes_tronquees")

    if max_in_window > max_allowed:
        verdict = "alerte_a_revoir"
        wording = ("Dépassement des seuils déclarés : revue humaine requise "
                   "avant toute décision.")
    elif len(samples) < 2:
        verdict = "revue_requise_donnees_insuffisantes"
        wording = ("Données insuffisantes (moins de 2 échantillons) : "
                   "aucune conclusion possible, revue requise.")
        warnings.add("donnees_insuffisantes_moins_de_2_echantillons")
    else:
        verdict = "aucun_depassement_des_seuils_declares"
        wording = ("Aucun dépassement des seuils déclarés sur les "
                   "échantillons fournis — ce n'est pas une garantie "
                   "d'innocuité ni une conformité.")

    return {
        "asset_id": asset_id,
        "profile": profile,
        "confidence": "declare_non_verifie",
        "proposal_only": True,
        "applied": False,
        "auto_correction": False,
        "verdict": verdict,
        "verdict_wording_fr": wording,
        "thresholds_echo": {
            "delta_luminance_min": _rat_out(delta_min),
            "area_fraction_min": _rat_out(area_min),
            "window_seconds": _rat_out(window),
            "max_transitions_per_window": max_allowed,
        },
        "samples_total": len(samples),
        "transitions_examinees": max(0, len(samples) - 1),
        "transitions_qualifiees_total": len(qualified),
        "max_transitions_dans_fenetre": max_in_window,
        "pire_fenetre": (None if worst is None else {
            "debut": _rat_out(worst[1]), "fin_exclue": _rat_out(worst[2]),
            "nombre": worst[0],
        }),
        "alertes": alerts,
        "alertes_total": len(qualified),
        "alertes_tronquees": len(qualified) > MAX_ALERTS_RETURNED,
        "segments_a_risque": segment_out,
        "segments_total": len(segments),
        "segments_tronques": len(segments) > MAX_SEGMENTS_RETURNED,
        "warnings": sorted(warnings),
        "recommendations": list(_RECOMMENDATIONS),
        "disclaimer_fr": _DISCLAIMER_FR,
    }
