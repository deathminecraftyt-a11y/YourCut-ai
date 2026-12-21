"""Prototype — contrat QC artefacts temporels IA (logique pure, non câblée).

QC *déclaratif* d'artefacts temporels **déjà mesurés par l'hôte** et
déclarés par segments : ``scintillement``, ``ghosting`` (images
fantômes / traînées) et ``saccades`` (à-coups de mouvement). Ce module
ne lit aucun fichier, n'analyse aucun média, ne mesure aucun artefact
réel et ne corrige **jamais** automatiquement quoi que ce soit. Il
calcule exactement, à partir des seuls segments déclarés, les durées
affectées, le pire segment, les proportions au-delà des seuils déclarés
et un verdict — puis propose une revue humaine. Même sans alerte, le
verdict dit uniquement « aucun dépassement des seuils déclarés sur les
segments fournis » — jamais « propre », jamais « sans artefact » :
l'absence de segment déclaré ne prouve pas l'absence d'artefact.

Distinction avec les zones voisines : pas d'échantillons de luminance
(flash QC), pas d'interpolation d'images, pas de stabilisation, pas
d'artefacts de compression ni de bruit image. Ici, uniquement des
segments temporels typés avec un score déclaré.

Contrat fail-closed (demande IA fermée, dict JSON-like) :

- Champs fermés à chaque niveau : champ inconnu, champ manquant, chemin
  (``path``/``url``/…), demande de correction automatique
  (``auto_correct``/``apply``/``delete``/…) = refus nommé
  (:class:`TemporalArtifactQcRefusal` avec ``code``), aucun résultat
  partiel.
- Nombres exacts uniquement : rationnels ``{"num": int, "den": int}``
  bornés. Tout flottant (même ``0.5``) est refusé comme ambigu pour une
  décision ; tout booléen déguisé en nombre est refusé.
- Segments bornés, **ordonnés** par début croissant (jamais triés en
  silence), **sans chevauchement ni doublon** (le contact
  ``fin == début suivant`` est admis), entièrement dans
  ``[0, durée totale]``, type dans l'ensemble fermé, score déclaré dans
  [0, 1]. Confiance : ``declare_non_verifie`` — l'hôte déclare, ce
  module ne vérifie rien.
- Profil fermé ``provisoire_v1`` (documenté comme provisoire, sans
  valeur normative) ; seuils exacts fournis explicitement dans chaque
  demande et cohérents entre eux, sinon refus.
- Un verdict revendiqué (``claimed_verdict``) n'est jamais cru : il est
  ignoré, signalé en avertissement, et le verdict est toujours calculé.

Calculs exacts déterministes (``fractions.Fraction``) : durée affectée
par type et au total, proportion de la durée totale affectée, durée et
proportion au-delà du seuil d'attention et du seuil critique (un score
**égal** au seuil compte comme au-delà ; une proportion **égale** au
maximum toléré ne le dépasse pas), pire segment (score maximal, le
plus précoce en cas d'égalité).

Verdict calculé :

- ``alerte_a_revoir`` si la proportion critique dépasse
  ``proportion_critique_max`` **ou** si la proportion d'attention
  dépasse ``proportion_attention_max`` ;
- sinon ``revue_recommandee`` si au moins un segment atteint le seuil
  d'attention ;
- sinon ``aucun_depassement_des_seuils_declares`` (y compris segments
  vides, avec avertissement explicite que cela ne prouve rien).

Sortie proposition seulement : segments à revoir bornés (troncature
signalée avec totaux exacts), recommandations de revue humaine, rien
n'est appliqué. Une correction future exigerait un plan exact, un
aperçu et une approbation humaine — hors de ce prototype. Idempotent,
sans mutation de l'entrée, avertissements triés.
"""
from __future__ import annotations

import re
from fractions import Fraction

PROFILE_PROVISOIRE_V1 = "provisoire_v1"
_PROFILES = frozenset({PROFILE_PROVISOIRE_V1})

ARTIFACT_TYPES = ("scintillement", "ghosting", "saccades")
_TYPES = frozenset(ARTIFACT_TYPES)

MAX_SEGMENTS = 5_000
MAX_REVIEW_RETURNED = 200
MAX_DURATION_S = Fraction(86_400)          # 24 h
_MAX_DEN = 1_000_000
_MAX_NUM_ABS = 10 ** 12

_CLAIMED_VERDICTS = frozenset({"propre", "a_risque", "inconnu"})

_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

_PATH_FIELDS = frozenset({
    "path", "chemin", "file", "fichier", "url", "uri", "filename",
    "filepath", "source_path", "media_path",
})
_AUTO_FIELDS = frozenset({
    "auto_correct", "auto_correction", "correction_automatique",
    "apply", "appliquer", "delete", "supprimer", "remove",
    "suppression_automatique", "delete_segments", "fix", "corriger",
    "deflicker", "deghost", "smooth_motion",
})

_REQUEST_FIELDS = frozenset({
    "asset_id", "profile", "duration_seconds", "thresholds", "segments",
    "claimed_verdict",
})
_REQUEST_REQUIRED = frozenset({
    "asset_id", "profile", "duration_seconds", "thresholds", "segments",
})
_THRESHOLD_FIELDS = frozenset({
    "score_attention_min", "score_critique_min",
    "proportion_attention_max", "proportion_critique_max",
})
_SEGMENT_FIELDS = frozenset({"debut", "fin", "type", "score"})

_RECOMMENDATIONS = (
    "revue_humaine_des_segments_signales",
    "verifier_la_mesure_hote_avant_toute_decision",
    "correction_future_uniquement_plan_exact_apercu_approbation_humaine",
)

_DISCLAIMER_FR = (
    "Prototype déclaratif : segments et scores déclarés par l'hôte, non "
    "vérifiés, aucun média analysé. L'absence d'alerte signifie seulement "
    "qu'aucun dépassement des seuils déclarés n'a été constaté sur les "
    "segments fournis, jamais que le contenu est sans artefact."
)


class TemporalArtifactQcRefusal(ValueError):
    """Refus nommé du contrat (fail-closed, aucun résultat partiel)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _refuse(code: str, detail: str) -> TemporalArtifactQcRefusal:
    return TemporalArtifactQcRefusal(code, detail)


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


def evaluate_temporal_artifact_qc(request: object) -> dict:
    """Évalue une demande fermée ; lève le refus nommé sinon.

    Ne mute jamais ``request`` ; deux appels identiques donnent des
    résultats identiques.
    """
    req = _check_closed(request, _REQUEST_FIELDS, _REQUEST_REQUIRED,
                        "demande")

    asset_id = req["asset_id"]
    if (not isinstance(asset_id, str)
            or not _ASSET_ID_RE.fullmatch(asset_id)  # pas de \n final
            or ".." in asset_id):
        raise _refuse("ASSET_ID_INVALIDE",
                      "asset_id opaque [A-Za-z0-9_.:-], sans chemin")
    profile = req["profile"]
    if not isinstance(profile, str) or profile not in _PROFILES:
        raise _refuse("PROFIL_INCONNU",
                      f"profil fermé, seul {PROFILE_PROVISOIRE_V1} "
                      "(provisoire, sans valeur normative) est accepté")

    warnings = {
        "artefacts_declares_non_verifies",
        "aucun_media_analyse_par_ce_prototype",
        "seuils_provisoires_sans_valeur_normative",
    }
    if "claimed_verdict" in req:
        claimed = req["claimed_verdict"]
        if not isinstance(claimed, str) or claimed not in _CLAIMED_VERDICTS:
            raise _refuse("VERDICT_REVANDIQUE_INVALIDE",
                          "claimed_verdict hors ensemble fermé")
        warnings.add("verdict_revandique_ignore")

    duration = _bounded(
        _rational(req["duration_seconds"], "demande.duration_seconds"),
        Fraction(0), MAX_DURATION_S, "demande.duration_seconds",
        low_inclusive=False)

    thr = _check_closed(req["thresholds"], _THRESHOLD_FIELDS,
                        _THRESHOLD_FIELDS, "demande.thresholds")
    score_attention = _bounded(
        _rational(thr["score_attention_min"], "thresholds.score_attention_min"),
        Fraction(0), Fraction(1), "thresholds.score_attention_min",
        low_inclusive=False)
    score_critique = _bounded(
        _rational(thr["score_critique_min"], "thresholds.score_critique_min"),
        Fraction(0), Fraction(1), "thresholds.score_critique_min",
        low_inclusive=False)
    prop_attention_max = _bounded(
        _rational(thr["proportion_attention_max"],
                  "thresholds.proportion_attention_max"),
        Fraction(0), Fraction(1), "thresholds.proportion_attention_max")
    prop_critique_max = _bounded(
        _rational(thr["proportion_critique_max"],
                  "thresholds.proportion_critique_max"),
        Fraction(0), Fraction(1), "thresholds.proportion_critique_max")
    if score_critique <= score_attention:
        raise _refuse("SEUILS_INCOHERENTS",
                      "score_critique_min doit dépasser strictement "
                      "score_attention_min")
    if prop_critique_max > prop_attention_max:
        raise _refuse("SEUILS_INCOHERENTS",
                      "proportion_critique_max ne peut dépasser "
                      "proportion_attention_max")

    raw_segments = req["segments"]
    if isinstance(raw_segments, bool) or not isinstance(raw_segments, list):
        raise _refuse("TYPE_INVALIDE", "demande.segments doit être une liste")
    if len(raw_segments) > MAX_SEGMENTS:
        raise _refuse("TROP_SEGMENTS",
                      f"{len(raw_segments)} > {MAX_SEGMENTS}")

    segments = []  # (debut, fin, type, score) Fractions exactes
    seen_keys = set()
    previous = None
    for i, raw in enumerate(raw_segments):
        where = f"segments[{i}]"
        obj = _check_closed(raw, _SEGMENT_FIELDS, _SEGMENT_FIELDS, where)
        debut = _rational(obj["debut"], f"{where}.debut")
        fin = _rational(obj["fin"], f"{where}.fin")
        seg_type = obj["type"]
        if not isinstance(seg_type, str) or seg_type not in _TYPES:
            raise _refuse("TYPE_ARTEFACT_INCONNU",
                          f"{where}.type hors ensemble fermé "
                          f"{list(ARTIFACT_TYPES)}")
        score = _bounded(_rational(obj["score"], f"{where}.score"),
                         Fraction(0), Fraction(1), f"{where}.score")
        if fin <= debut:
            raise _refuse("SEGMENT_DUREE_INVALIDE",
                          f"{where}: fin doit dépasser strictement debut")
        if debut < 0 or fin > duration:
            raise _refuse("SEGMENT_HORS_DUREE",
                          f"{where} hors [0, durée totale]")
        key = (debut, fin, seg_type)
        if key in seen_keys:
            raise _refuse("SEGMENT_DUPLIQUE",
                          f"{where}: même debut/fin/type déjà déclaré")
        seen_keys.add(key)
        if previous is not None:
            prev_debut, prev_fin = previous
            if debut < prev_debut:
                raise _refuse("SEGMENTS_NON_ORDONNES",
                              f"{where}.debut non monotone (jamais trié)")
            if debut < prev_fin:
                raise _refuse("SEGMENTS_CHEVAUCHANTS",
                              f"{where} chevauche le segment précédent "
                              "(contact fin == debut admis)")
        previous = (debut, fin)
        segments.append((debut, fin, seg_type, score))

    if not segments:
        warnings.add("aucun_segment_declare_ne_prouve_rien")

    # Calculs exacts, une passe. Sans chevauchement, les durées s'additionnent.
    per_type = {t: {
        "nombre_segments": 0,
        "duree_affectee": Fraction(0),
        "pire_score": None,
        "nombre_attention": 0,
        "nombre_critique": 0,
        "duree_attention": Fraction(0),
        "duree_critique": Fraction(0),
    } for t in ARTIFACT_TYPES}
    duree_affectee = Fraction(0)
    duree_attention = Fraction(0)
    duree_critique = Fraction(0)
    nombre_attention = 0
    nombre_critique = 0
    worst = None  # (score, debut, fin, type), plus précoce en cas d'égalité
    review = []
    for debut, fin, seg_type, score in segments:
        seg_duration = fin - debut
        stats = per_type[seg_type]
        stats["nombre_segments"] += 1
        stats["duree_affectee"] += seg_duration
        if stats["pire_score"] is None or score > stats["pire_score"]:
            stats["pire_score"] = score
        duree_affectee += seg_duration
        if worst is None or score > worst[0]:
            worst = (score, debut, fin, seg_type)
        if score >= score_attention:
            nombre_attention += 1
            duree_attention += seg_duration
            stats["nombre_attention"] += 1
            stats["duree_attention"] += seg_duration
            niveau = "attention"
            if score >= score_critique:
                nombre_critique += 1
                duree_critique += seg_duration
                stats["nombre_critique"] += 1
                stats["duree_critique"] += seg_duration
                niveau = "critique"
            review.append((score, debut, fin, seg_type, niveau))

    proportion_affectee = duree_affectee / duration
    proportion_attention = duree_attention / duration
    proportion_critique = duree_critique / duration

    # Segments à revoir : pire score d'abord, puis début croissant (borné).
    review.sort(key=lambda item: (-item[0], item[1]))
    review_out = [{
        "debut": _rat_out(debut), "fin": _rat_out(fin), "type": seg_type,
        "score": _rat_out(score), "niveau": niveau,
    } for score, debut, fin, seg_type, niveau
        in review[:MAX_REVIEW_RETURNED]]
    if len(review) > MAX_REVIEW_RETURNED:
        warnings.add("segments_a_revoir_tronques")

    if (proportion_critique > prop_critique_max
            or proportion_attention > prop_attention_max):
        verdict = "alerte_a_revoir"
        wording = ("Proportion au-delà des seuils déclarés supérieure au "
                   "maximum toléré déclaré : revue humaine requise avant "
                   "toute décision.")
    elif nombre_attention > 0:
        verdict = "revue_recommandee"
        wording = ("Au moins un segment déclaré atteint le seuil "
                   "d'attention, proportions dans les maxima tolérés "
                   "déclarés : revue humaine recommandée.")
    else:
        verdict = "aucun_depassement_des_seuils_declares"
        wording = ("Aucun dépassement des seuils déclarés sur les segments "
                   "fournis — ce n'est pas une preuve d'absence "
                   "d'artefact.")

    par_type_out = {}
    for seg_type in ARTIFACT_TYPES:
        stats = per_type[seg_type]
        par_type_out[seg_type] = {
            "nombre_segments": stats["nombre_segments"],
            "duree_affectee": _rat_out(stats["duree_affectee"]),
            "proportion_duree_totale": _rat_out(
                stats["duree_affectee"] / duration),
            "pire_score": (None if stats["pire_score"] is None
                           else _rat_out(stats["pire_score"])),
            "nombre_attention": stats["nombre_attention"],
            "nombre_critique": stats["nombre_critique"],
            "duree_attention": _rat_out(stats["duree_attention"]),
            "duree_critique": _rat_out(stats["duree_critique"]),
        }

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
            "score_attention_min": _rat_out(score_attention),
            "score_critique_min": _rat_out(score_critique),
            "proportion_attention_max": _rat_out(prop_attention_max),
            "proportion_critique_max": _rat_out(prop_critique_max),
        },
        "duree_totale": _rat_out(duration),
        "segments_total": len(segments),
        "duree_affectee_totale": _rat_out(duree_affectee),
        "proportion_affectee": _rat_out(proportion_affectee),
        "segments_attention_total": nombre_attention,
        "duree_attention": _rat_out(duree_attention),
        "proportion_attention": _rat_out(proportion_attention),
        "segments_critique_total": nombre_critique,
        "duree_critique": _rat_out(duree_critique),
        "proportion_critique": _rat_out(proportion_critique),
        "par_type": par_type_out,
        "pire_segment": (None if worst is None else {
            "debut": _rat_out(worst[1]), "fin": _rat_out(worst[2]),
            "type": worst[3], "score": _rat_out(worst[0]),
        }),
        "segments_a_revoir": review_out,
        "segments_a_revoir_total": len(review),
        "segments_a_revoir_tronques": len(review) > MAX_REVIEW_RETURNED,
        "warnings": sorted(warnings),
        "recommendations": list(_RECOMMENDATIONS),
        "disclaimer_fr": _DISCLAIMER_FR,
    }
