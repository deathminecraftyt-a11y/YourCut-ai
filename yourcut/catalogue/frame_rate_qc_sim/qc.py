"""Contrat QC cadence images IA — prototype logique pure (non câblé).

Valide une *déclaration* de cadence produite par une IA : segments bornés
et ordonnés, fps rationnels exacts, compteurs d'images exacts, images
dupliquées/perdues déclarées, timestamps rationnels. Aucun média n'est lu,
aucune conversion ni correction n'est effectuée : la sortie est une
proposition de revue (``appliquee=False``), jamais appliquée.

Contrat fail-closed : tout écart de forme (champ inconnu, chemin, demande
de conversion automatique, booléen déguisé en entier, flottant ambigu,
rationnel non réduit, chevauchement, doublon, hors durée, compteur
incohérent) est un refus nommé via :class:`RefusCadenceQC`. Les calculs
sont exacts (``fractions.Fraction``), les listes de sortie bornées avec
troncature signalée, la fonction est idempotente et ne mute pas l'entrée.

Voir ``docs/catalogue/frame-rate-qc-sim.md``.
"""
from __future__ import annotations

import math
import re
from fractions import Fraction

VERSION_CONTRAT = 1

# Bornes dures (fail-closed au-delà).
MAX_SEGMENTS = 512
MAX_CONSTATS = 64
MAX_ACTIONS = 64
MAX_ID_LONGUEUR = 64
MAX_NUMERATEUR = 10**9
MAX_DENOMINATEUR = 10**6
MAX_COMPTEUR = 10**9
DUREE_TOTALE_MAX = Fraction(604_800)        # 7 jours, en secondes
FPS_MIN = Fraction(1, 10)
FPS_MAX = Fraction(1_000)

# Seuils du verdict calculé (rationnels exacts).
SEUIL_PROPORTION_AVERT = Fraction(1, 100)   # dupliquées/perdues > 1 %
SEUIL_PROPORTION_ECHEC = Fraction(5, 100)   # dupliquées/perdues > 5 %
SEUIL_ECART_FPS_CIBLE_AVERT = Fraction(1, 1_000)
SEUIL_COUVERTURE_ECHEC = Fraction(99, 100)
TOLERANCE_ECART_IMAGES = Fraction(1)        # ±1 image tolérée

_ID_RE = re.compile(rf"^[A-Za-z0-9_-]{{1,{MAX_ID_LONGUEUR}}}$")

_CHAMPS_RACINE = frozenset({"version", "duree_totale", "fps_cible", "segments"})
_CHAMPS_SEGMENT = frozenset({
    "id", "debut", "fin", "fps_declare",
    "images_declarees", "images_dupliquees", "images_perdues",
})
_CLES_CHEMIN = frozenset({
    "chemin", "path", "fichier", "file", "url", "uri", "source",
    "media", "video", "dossier", "repertoire",
})
_CLES_CONVERSION = frozenset({
    "conversion_automatique", "convertir", "correction_automatique",
    "corriger", "appliquer", "fps_sortie", "reencodage", "reencoder",
    "normaliser", "conform", "resample",
})


class RefusCadenceQC(ValueError):
    """Refus nommé du contrat (fail-closed). ``code`` est stable."""

    def __init__(self, code: str, message: str, champ: str | None = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.champ = champ


def _refus(code: str, message: str, champ: str | None = None):
    raise RefusCadenceQC(code, message, champ)


def _verifier_cles(obj: dict, attendues: frozenset, champ: str) -> None:
    for cle in obj:
        if not isinstance(cle, str):
            _refus("cle_non_texte", f"clé non textuelle {cle!r}", champ)
        if cle in _CLES_CHEMIN:
            _refus("chemin_interdit",
                   f"aucun chemin/média admis ({cle!r})", f"{champ}.{cle}")
        if cle in _CLES_CONVERSION:
            _refus("conversion_automatique_interdite",
                   f"aucune conversion/correction automatique ({cle!r})",
                   f"{champ}.{cle}")
    inconnues = set(obj) - attendues
    if inconnues:
        _refus("champ_inconnu",
               f"champs inconnus : {sorted(inconnues)}", champ)
    manquantes = attendues - set(obj)
    if manquantes:
        _refus("champ_manquant",
               f"champs manquants : {sorted(manquantes)}", champ)


def _entier_exact(valeur, champ: str, minimum: int, maximum: int) -> int:
    if isinstance(valeur, bool):
        _refus("booleen_deguise", "booléen refusé là où un entier exact "
               "est exigé", champ)
    if isinstance(valeur, float):
        _refus("flottant_ambigu", "flottant refusé : valeur exacte exigée",
               champ)
    if not isinstance(valeur, int):
        _refus("type_invalide",
               f"entier exact exigé, reçu {type(valeur).__name__}", champ)
    if not minimum <= valeur <= maximum:
        _refus("valeur_hors_bornes",
               f"{valeur} hors [{minimum}, {maximum}]", champ)
    return valeur


def _rationnel(valeur, champ: str) -> Fraction:
    """Rationnel déclaratif {numerateur, denominateur}, réduit, borné."""
    if isinstance(valeur, bool):
        _refus("booleen_deguise", "booléen refusé comme rationnel", champ)
    if isinstance(valeur, float):
        _refus("flottant_ambigu",
               "flottant refusé (ex. 23.976) : déclarer 24000/1001", champ)
    if not isinstance(valeur, dict):
        _refus("type_invalide",
               "rationnel {numerateur, denominateur} exigé, reçu "
               f"{type(valeur).__name__}", champ)
    _verifier_cles(valeur, frozenset({"numerateur", "denominateur"}), champ)
    num = _entier_exact(valeur["numerateur"], f"{champ}.numerateur",
                        -MAX_NUMERATEUR, MAX_NUMERATEUR)
    den = _entier_exact(valeur["denominateur"], f"{champ}.denominateur",
                        1, MAX_DENOMINATEUR)
    if num == 0 and den != 1:
        _refus("rationnel_non_reduit", "zéro doit être déclaré 0/1", champ)
    if num != 0 and math.gcd(abs(num), den) != 1:
        _refus("rationnel_non_reduit",
               f"{num}/{den} non réduit : forme canonique exigée", champ)
    return Fraction(num, den)


def _fps(valeur, champ: str) -> Fraction:
    fps = _rationnel(valeur, champ)
    if not FPS_MIN <= fps <= FPS_MAX:
        _refus("fps_hors_bornes",
               f"fps {fps} hors [{FPS_MIN}, {FPS_MAX}]", champ)
    return fps


def _serialiser(frac: Fraction | None):
    if frac is None:
        return None
    return {"numerateur": frac.numerator, "denominateur": frac.denominator}


def evaluer_qc_cadence(declaration) -> dict:
    """Évalue une déclaration de cadence et rend une proposition de revue.

    Ne mute pas ``declaration``, ne lit aucun média, n'applique rien.
    Lève :class:`RefusCadenceQC` (code nommé) sur toute forme invalide.
    """
    if isinstance(declaration, bool) or not isinstance(declaration, dict):
        _refus("type_invalide", "déclaration objet exigée", "$")
    _verifier_cles(declaration, _CHAMPS_RACINE, "$")

    version = _entier_exact(declaration["version"], "$.version",
                            VERSION_CONTRAT, VERSION_CONTRAT)
    duree_totale = _rationnel(declaration["duree_totale"], "$.duree_totale")
    if not Fraction(0) < duree_totale <= DUREE_TOTALE_MAX:
        _refus("duree_hors_bornes",
               f"durée totale {duree_totale} hors (0, {DUREE_TOTALE_MAX}] s",
               "$.duree_totale")
    fps_cible = _fps(declaration["fps_cible"], "$.fps_cible")

    segments_bruts = declaration["segments"]
    if isinstance(segments_bruts, bool) or not isinstance(segments_bruts, list):
        _refus("type_invalide", "segments : liste exigée", "$.segments")
    if not segments_bruts:
        _refus("segments_vides", "au moins un segment exigé", "$.segments")
    if len(segments_bruts) > MAX_SEGMENTS:
        _refus("trop_de_segments",
               f"{len(segments_bruts)} segments > {MAX_SEGMENTS}",
               "$.segments")

    segments = []
    ids_vus: set[str] = set()
    for i, brut in enumerate(segments_bruts):
        champ = f"$.segments[{i}]"
        if isinstance(brut, bool) or not isinstance(brut, dict):
            _refus("type_invalide", "segment objet exigé", champ)
        _verifier_cles(brut, _CHAMPS_SEGMENT, champ)

        seg_id = brut["id"]
        if isinstance(seg_id, bool) or not isinstance(seg_id, str) \
                or not _ID_RE.match(seg_id):
            _refus("id_invalide",
                   "id [A-Za-z0-9_-]{1,64} exigé (aucun chemin)", f"{champ}.id")
        if seg_id in ids_vus:
            _refus("segment_duplique", f"id dupliqué {seg_id!r}", f"{champ}.id")
        ids_vus.add(seg_id)

        debut = _rationnel(brut["debut"], f"{champ}.debut")
        fin = _rationnel(brut["fin"], f"{champ}.fin")
        if debut < 0:
            _refus("timestamp_negatif", f"début {debut} < 0", f"{champ}.debut")
        if fin <= debut:
            _refus("segment_duree_nulle_ou_negative",
                   f"fin {fin} <= début {debut}", f"{champ}.fin")
        if fin > duree_totale:
            _refus("segment_hors_duree",
                   f"fin {fin} > durée totale {duree_totale}", f"{champ}.fin")

        fps = _fps(brut["fps_declare"], f"{champ}.fps_declare")
        declarees = _entier_exact(brut["images_declarees"],
                                  f"{champ}.images_declarees",
                                  0, MAX_COMPTEUR)
        dupliquees = _entier_exact(brut["images_dupliquees"],
                                   f"{champ}.images_dupliquees",
                                   0, MAX_COMPTEUR)
        perdues = _entier_exact(brut["images_perdues"],
                                f"{champ}.images_perdues", 0, MAX_COMPTEUR)
        if dupliquees > declarees:
            _refus("compteurs_incoherents",
                   f"dupliquées {dupliquees} > déclarées {declarees}",
                   f"{champ}.images_dupliquees")
        segments.append({
            "id": seg_id, "debut": debut, "fin": fin, "fps": fps,
            "declarees": declarees, "dupliquees": dupliquees,
            "perdues": perdues,
        })

    # Ordre strict + non-chevauchement (les trous sont un constat, pas un refus).
    for prec, suiv in zip(segments, segments[1:]):
        if suiv["debut"] < prec["debut"]:
            _refus("segments_non_ordonnes",
                   f"{suiv['id']!r} commence avant {prec['id']!r}",
                   "$.segments")
        if suiv["debut"] < prec["fin"]:
            _refus("chevauchement_segments",
                   f"{suiv['id']!r} chevauche {prec['id']!r}", "$.segments")

    constats: list[dict] = []

    def constat(code: str, niveau: str, seg_id, detail: Fraction | None = None):
        constats.append({"code": code, "niveau": niveau,
                         "segment_id": seg_id,
                         "detail": _serialiser(detail)})

    resultats_segments = []
    changements = []
    total_declarees = total_dupliquees = total_perdues = 0
    duree_couverte = Fraction(0)
    duree_attendue_segments = Fraction(0)

    for idx, seg in enumerate(segments):
        duree = seg["fin"] - seg["debut"]
        uniques = seg["declarees"] - seg["dupliquees"]
        attendues = duree * seg["fps"]
        ecart_images = Fraction(uniques + seg["perdues"]) - attendues
        duree_attendue = Fraction(uniques + seg["perdues"]) / seg["fps"]
        fps_effectif = Fraction(uniques + seg["perdues"]) / duree
        prop_dup = (Fraction(seg["dupliquees"], seg["declarees"])
                    if seg["declarees"] else None)
        denom_perd = uniques + seg["perdues"]
        prop_perd = (Fraction(seg["perdues"], denom_perd)
                     if denom_perd else None)
        ecart_fps_cible_relatif = abs(seg["fps"] - fps_cible) / fps_cible

        if uniques == 0:
            constat("aucune_image_unique", "echec", seg["id"])
        if prop_dup is not None and prop_dup > SEUIL_PROPORTION_AVERT:
            constat("proportion_dupliquees_elevee",
                    "echec" if prop_dup > SEUIL_PROPORTION_ECHEC
                    else "avertissement", seg["id"], prop_dup)
        if prop_perd is not None and prop_perd > SEUIL_PROPORTION_AVERT:
            constat("proportion_perdues_elevee",
                    "echec" if prop_perd > SEUIL_PROPORTION_ECHEC
                    else "avertissement", seg["id"], prop_perd)
        if abs(ecart_images) > TOLERANCE_ECART_IMAGES:
            seuil_echec = max(Fraction(2), attendues / 200)
            constat("ecart_images_duree",
                    "echec" if abs(ecart_images) > seuil_echec
                    else "avertissement", seg["id"], ecart_images)
        # Écart à la cible : avertissement au plus. Un changement de
        # cadence volontaire (ralenti, VFR) aux compteurs cohérents mérite
        # une revue, pas un verdict d'échec.
        if ecart_fps_cible_relatif > SEUIL_ECART_FPS_CIBLE_AVERT:
            constat("ecart_fps_cible", "avertissement",
                    seg["id"], seg["fps"] - fps_cible)
        if (seg["debut"] * seg["fps"]).denominator != 1 \
                or (seg["fin"] * seg["fps"]).denominator != 1:
            constat("timestamp_non_aligne_cadence", "avertissement", seg["id"])
        if idx and seg["fps"] != segments[idx - 1]["fps"]:
            changements.append({
                "a": _serialiser(seg["debut"]),
                "de": _serialiser(segments[idx - 1]["fps"]),
                "vers": _serialiser(seg["fps"]),
                "delta": _serialiser(seg["fps"] - segments[idx - 1]["fps"]),
                "segment_id": seg["id"],
            })
            constat("changement_cadence", "info", seg["id"],
                    seg["fps"] - segments[idx - 1]["fps"])

        total_declarees += seg["declarees"]
        total_dupliquees += seg["dupliquees"]
        total_perdues += seg["perdues"]
        duree_couverte += duree
        duree_attendue_segments += duree_attendue

        resultats_segments.append({
            "id": seg["id"],
            "debut": _serialiser(seg["debut"]),
            "fin": _serialiser(seg["fin"]),
            "duree_declaree": _serialiser(duree),
            "fps_declare": _serialiser(seg["fps"]),
            "fps_effectif": _serialiser(fps_effectif),
            "ecart_fps_effectif": _serialiser(fps_effectif - seg["fps"]),
            "ecart_fps_cible": _serialiser(seg["fps"] - fps_cible),
            "images_declarees": seg["declarees"],
            "images_dupliquees": seg["dupliquees"],
            "images_perdues": seg["perdues"],
            "images_uniques": uniques,
            "images_attendues": _serialiser(attendues),
            "ecart_images": _serialiser(ecart_images),
            "duree_attendue": _serialiser(duree_attendue),
            "ecart_duree": _serialiser(duree_attendue - duree),
            "proportion_dupliquees": _serialiser(prop_dup),
            "proportion_perdues": _serialiser(prop_perd),
        })

    # Trous de couverture localisés exactement (début, entre segments, fin).
    trous_liste = []
    curseur = Fraction(0)
    for seg in segments:
        if seg["debut"] > curseur:
            trous_liste.append({"debut": _serialiser(curseur),
                                "fin": _serialiser(seg["debut"]),
                                "duree": _serialiser(seg["debut"] - curseur)})
        curseur = seg["fin"]
    if curseur < duree_totale:
        trous_liste.append({"debut": _serialiser(curseur),
                            "fin": _serialiser(duree_totale),
                            "duree": _serialiser(duree_totale - curseur)})

    couverture = duree_couverte / duree_totale
    if couverture < 1:
        constat("couverture_incomplete",
                "echec" if couverture < SEUIL_COUVERTURE_ECHEC
                else "avertissement", None, couverture)
    trous = duree_totale - duree_couverte
    duree_attendue_totale = duree_attendue_segments + trous

    # Verdict calculé sur l'ensemble complet, avant toute troncature.
    niveaux = {c["niveau"] for c in constats}
    if "echec" in niveaux:
        verdict = "non_conforme"
    elif "avertissement" in niveaux:
        verdict = "a_revoir"
    else:
        verdict = "conforme"

    actions: list[str] = []
    for c in constats:
        if c["niveau"] == "info":
            continue
        cible = c["segment_id"] or "ensemble"
        action = f"revue_humaine:{cible}:{c['code']}"
        if action not in actions:
            actions.append(action)

    uniques_total = total_declarees - total_dupliquees
    return {
        "type": "proposition_revue_qc_cadence",
        "version": version,
        "appliquee": False,
        "conversion_effectuee": False,
        "verdict": verdict,
        "duree_totale_declaree": _serialiser(duree_totale),
        "duree_attendue_totale": _serialiser(duree_attendue_totale),
        "ecart_duree_totale": _serialiser(duree_attendue_totale - duree_totale),
        "fps_cible": _serialiser(fps_cible),
        "couverture": _serialiser(couverture),
        "trous": trous_liste[:MAX_CONSTATS],
        "trous_total": len(trous_liste),
        "trous_tronques": len(trous_liste) > MAX_CONSTATS,
        "totaux": {
            "segments": len(segments),
            "images_declarees": total_declarees,
            "images_dupliquees": total_dupliquees,
            "images_perdues": total_perdues,
            "images_uniques": uniques_total,
            "proportion_dupliquees": _serialiser(
                Fraction(total_dupliquees, total_declarees)
                if total_declarees else None),
            "proportion_perdues": _serialiser(
                Fraction(total_perdues, uniques_total + total_perdues)
                if uniques_total + total_perdues else None),
        },
        "changements_cadence": changements[:MAX_CONSTATS],
        "changements_cadence_total": len(changements),
        "changements_cadence_tronques": len(changements) > MAX_CONSTATS,
        "segments": resultats_segments,
        "constats": constats[:MAX_CONSTATS],
        "constats_total": len(constats),
        "constats_tronques": len(constats) > MAX_CONSTATS,
        "actions_proposees": actions[:MAX_ACTIONS],
        "actions_proposees_total": len(actions),
        "actions_proposees_tronquees": len(actions) > MAX_ACTIONS,
    }
