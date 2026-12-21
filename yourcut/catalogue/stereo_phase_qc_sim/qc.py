"""Prototype — contrat QC stéréo/phase DÉCLARÉS (logique pure).

Zone catalogue YourCut AI, non câblée : aucun code produit n'importe ce
package, aucun MCP, aucune correction. L'hôte décrit une timeline bornée
(mono ou stéréo, fermé) et des segments ordonnés portant des mesures
*déclarées* déjà mesurées par l'hôte (niveau gauche/droit en dB,
corrélation de phase dans [-1, 1]) ; l'IA demande un profil fermé ou des
seuils exacts bornés. Le module calcule un rapport QC déterministe en
arithmétique rationnelle exacte (``fractions.Fraction``) :

- écart d'équilibre signé (gauche - droit) et absolu par segment,
  direction du déséquilibre, écart absolu maximal et moyen pondéré par
  la durée couverte ;
- durées de corrélation négative (< 0), faible ([0, 1/5), convention de
  prototype) et sous le seuil demandé, hors silence total déclaré ;
- pire segment hors seuils (tri documenté, déterministe) ;
- verdict par segment et verdict global calculés ;
- alertes bornées triées, troncature signalée avec total ;
- recommandations de revue bornées, jamais appliquées.

Frontières strictes (fail-closed) :

- Aucun audio réel n'est lu ni analysé, aucun équilibre ni aucune phase
  ne sont réellement mesurés : la confiance du rapport est toujours
  ``declare_non_verifie`` et aucun verdict ne revendique « équilibré »,
  « en phase », « mono-compatible » ni « garanti ». Le meilleur verdict
  est ``dans_les_seuils_declares``.
- Aucun chemin de fichier, aucun secret, aucune correction automatique
  (recentrage, inversion de phase, normalisation, gain…) : ces champs
  sont refusés nommément, où qu'ils apparaissent dans les objets
  fermés. La sortie est une proposition de revue seulement
  (``correction_appliquee: false``) ; une correction future exigerait
  plan exact + aperçu + approbation humaine (hors prototype).
- Entrées fermées : champs inconnus/manquants, booléens déguisés,
  flottants ambigus pour toute valeur de décision, segments
  chevauchants / non monotones / dupliqués / hors durée totale,
  mesures hors bornes ou incohérentes (mono avec gauche != droit,
  corrélation non nulle sur un canal au plancher de silence…) :
  refus nommé ``RefusQC`` avec code, aucun résultat partiel.
- Les nombres exacts acceptés : ``int`` (jamais ``bool``), ``Fraction``
  bornée, ou chaîne exacte ``"p"``, ``"p/q"`` ou décimale ``"p.ddd"``
  (point, pas de virgule, pas de notation scientifique, pas d'espaces,
  pas de signe ``+``).
- Bornes anti-abus sur le nombre de segments, les longueurs, les
  magnitudes rationnelles et le nombre d'alertes retournées.
- Fonction pure : entrées jamais mutées, même entrée -> même sortie.

Convention de silence déclaré : un niveau exactement égal au plancher
``PLANCHER_SILENCE_DB`` (-120 dB) déclare un canal silencieux. La
corrélation y est indéfinie physiquement ; le contrat impose alors la
convention ``correlation == 0`` (toute autre valeur est incohérente),
exclut le silence total des durées de corrélation et de la violation de
corrélation, et signale un seul canal silencieux comme violation
propre. Un niveau sous le plancher est refusé, jamais clampé ici :
c'est à l'hôte de déclarer le plancher.
"""
from __future__ import annotations

import re
from copy import deepcopy
from fractions import Fraction

# --- Bornes anti-abus -------------------------------------------------------
MAX_SEGMENTS = 2000
MAX_ID_LEN = 64
MAX_DUREE_TOTALE_S = Fraction(86400)   # 24 h, borne de timeline déclarée
MAX_DUREE_SEGMENT_S = Fraction(3600)   # 1 h par segment déclaré
PLANCHER_SILENCE_DB = Fraction(-120)   # sentinelle « canal silencieux »
NIVEAU_MIN_DB, NIVEAU_MAX_DB = PLANCHER_SILENCE_DB, Fraction(12)
CORRELATION_MIN, CORRELATION_MAX = Fraction(-1), Fraction(1)
ECART_SEUIL_MIN_DB, ECART_SEUIL_MAX_DB = Fraction(0), Fraction(24)
# Bande « corrélation faible » : convention de prototype, indépendante du
# profil demandé (la durée sous le seuil demandé est rapportée à part).
CORRELATION_FAIBLE_MAX = Fraction(1, 5)
MAX_ALERTES_DEFAUT = 100
MAX_ALERTES_BORNE = 500
MAX_CHAINE_NOMBRE = 32
MAX_NUMERATEUR = 10 ** 12
MAX_DENOMINATEUR = 10 ** 9  # cohérent avec les 9 décimales du format exact
# Borne sur les agrégats exacts : sans elle, des dénominateurs premiers
# distincts feraient exploser numérateurs/dénominateurs des sommes
# (sortie démesurée, voire crash de conversion) — refus nommé à la place.
MAX_BITS_AGREGAT = 4096

CONFIANCE_RAPPORT = "declare_non_verifie"
VERDICT_OK = "dans_les_seuils_declares"
VERDICT_REVOIR = "a_revoir"
VERDICT_CRITIQUE = "critique"
CANAUX_AUTORISES = frozenset({"mono", "stereo"})

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_NOMBRE_RE = re.compile(r"^-?\d{1,12}(?:/\d{1,7}|\.\d{1,9})?$")

_CHAMPS_HOTE = frozenset({"canaux", "duree_totale_s", "segments"})
_CHAMPS_SEGMENT = frozenset({
    "id", "debut_s", "fin_s",
    "niveau_gauche_db", "niveau_droit_db", "correlation",
})
_CHAMPS_DEMANDE = frozenset({"profil", "seuils", "max_alertes"})
_CHAMPS_SEUILS = frozenset({"ecart_equilibre_max_db", "correlation_min"})

# Clés interdites nommément, où qu'elles apparaissent dans les dicts fermés.
# Sous-chaînes : toute clé les contenant est refusée sous le code nommé
# (elle serait de toute façon refusée comme champ inconnu : fail-closed).
_SOUS_CLES_CHEMIN = ("chemin", "path", "fichier", "filepath", "dossier",
                     "directory")
_SOUS_CLES_CORRECTION = ("correction", "auto_fix", "autofix", "corriger",
                         "appliquer", "apply", "inverser", "invert",
                         "recentrer", "recenter", "normalis", "normalize",
                         "supprimer", "delete", "gain_auto", "balance_auto")
_SOUS_CLES_SECRET = ("secret", "token", "password", "mot_de_passe",
                     "cle_api", "api_key")
_CLES_EXACTES_CHEMIN = frozenset({"url", "uri", "file", "source", "audio"})
_CLES_EXACTES_CORRECTION = frozenset({"fix", "remove", "phase_flip"})

# Profils fermés : seuils exacts, aucune extension par l'appelant.
# Conventions de prototype, pas des normes de diffusion validées.
PROFILS = {
    "diffusion": {
        "ecart_equilibre_max_db": Fraction(3, 2),
        "correlation_min": Fraction(0),
    },
    "podcast": {
        "ecart_equilibre_max_db": Fraction(3),
        "correlation_min": Fraction(1, 5),
    },
    "musique_large": {
        "ecart_equilibre_max_db": Fraction(6),
        "correlation_min": Fraction(-1, 4),
    },
}

# Recommandations de revue fermées, par code de violation. Jamais appliquées :
# revue humaine uniquement, aucun recentrage/inversion automatique.
_RECOMMANDATIONS = {
    "CANAL_SILENCIEUX_DECLARE": (
        "revoir_canal_silencieux",
        "Revoir manuellement le canal déclaré silencieux du segment cité."),
    "ECART_EQUILIBRE_EXCESSIF": (
        "revoir_equilibre_gauche_droit",
        "Revoir manuellement l'équilibre gauche/droit déclaré du segment cité."),
    "CORRELATION_SOUS_SEUIL": (
        "revoir_phase_declaree",
        "Revoir manuellement la corrélation de phase déclarée du segment cité."),
}
CONDITION_CORRECTION_FUTURE = "plan_exact_apercu_approbation_humaine"


class RefusQC(Exception):
    """Refus nommé, fail-closed : aucun résultat partiel n'est produit."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _refus(code: str, detail: str):
    raise RefusQC(code, detail)


def _exact(valeur) -> str:
    """Représentation exacte déterministe d'un rationnel."""
    if valeur.denominator == 1:
        return str(valeur.numerator)
    return f"{valeur.numerator}/{valeur.denominator}"


def _verifier_cles_interdites(mapping: dict, contexte: str) -> None:
    for cle in mapping:
        if not isinstance(cle, str):
            _refus("CLE_NON_TEXTE", f"{contexte}: clé non textuelle {cle!r}")
        bas = cle.lower()
        if bas in _CLES_EXACTES_CHEMIN or any(s in bas for s in _SOUS_CLES_CHEMIN):
            _refus("CHEMIN_INTERDIT",
                   f"{contexte}: champ de chemin/fichier interdit {cle!r}")
        if (bas in _CLES_EXACTES_CORRECTION
                or any(s in bas for s in _SOUS_CLES_CORRECTION)):
            _refus("CORRECTION_AUTO_INTERDITE",
                   f"{contexte}: correction automatique interdite {cle!r}")
        if any(s in bas for s in _SOUS_CLES_SECRET):
            _refus("SECRET_INTERDIT",
                   f"{contexte}: secret interdit {cle!r}")


def _champs_fermes(mapping, autorises, requis, contexte: str) -> None:
    if not isinstance(mapping, dict):
        _refus("TYPE_INVALIDE", f"{contexte}: objet attendu, reçu "
                                 f"{type(mapping).__name__}")
    _verifier_cles_interdites(mapping, contexte)
    inconnus = sorted(set(mapping) - autorises)
    if inconnus:
        _refus("CHAMP_INCONNU", f"{contexte}: champs inconnus {inconnus}")
    manquants = sorted(requis - set(mapping))
    if manquants:
        _refus("CHAMP_MANQUANT", f"{contexte}: champs manquants {manquants}")


def _rationnel(valeur, contexte: str) -> Fraction:
    """Nombre exact borné ; flottants et booléens déguisés refusés."""
    if isinstance(valeur, bool):
        _refus("BOOLEEN_DEGUISE", f"{contexte}: booléen refusé comme nombre")
    if isinstance(valeur, float):
        _refus("FLOTTANT_AMBIGU",
               f"{contexte}: flottant refusé pour une décision, "
               "fournir un entier, une Fraction ou une chaîne exacte")
    if isinstance(valeur, int):
        resultat = Fraction(valeur)
    elif isinstance(valeur, Fraction):
        resultat = valeur
    elif isinstance(valeur, str):
        if len(valeur) > MAX_CHAINE_NOMBRE or not _NOMBRE_RE.match(valeur):
            _refus("NOMBRE_MAL_FORME",
                   f"{contexte}: chaîne numérique exacte attendue "
                   f"('p', 'p/q' ou 'p.ddd'), reçu {valeur!r}")
        try:
            resultat = Fraction(valeur)
        except (ValueError, ZeroDivisionError):
            _refus("NOMBRE_MAL_FORME", f"{contexte}: {valeur!r} illisible")
    else:
        _refus("TYPE_INVALIDE",
               f"{contexte}: nombre exact attendu, reçu "
               f"{type(valeur).__name__}")
    if (abs(resultat.numerator) > MAX_NUMERATEUR
            or resultat.denominator > MAX_DENOMINATEUR):
        _refus("NOMBRE_HORS_BORNES",
               f"{contexte}: magnitude rationnelle excessive")
    return resultat


def _borne(valeur: Fraction, mini: Fraction, maxi: Fraction,
           contexte: str) -> Fraction:
    if not mini <= valeur <= maxi:
        _refus("MESURE_HORS_BORNES",
               f"{contexte}: {_exact(valeur)} hors "
               f"[{_exact(mini)}, {_exact(maxi)}]")
    return valeur


def _ajouter(accumulateur: Fraction, terme: Fraction) -> Fraction:
    """Somme exacte bornée : refus nommé si l'agrégat devient démesuré."""
    resultat = accumulateur + terme
    if (resultat.numerator.bit_length() > MAX_BITS_AGREGAT
            or resultat.denominator.bit_length() > MAX_BITS_AGREGAT):
        _refus("NOMBRE_HORS_BORNES",
               "agrégat rationnel exact excessif "
               f"(> {MAX_BITS_AGREGAT} bits) : dénominateurs déclarés "
               "trop hétérogènes pour un rapport borné")
    return resultat


def _valider_hote(hote):
    """Retourne (canaux, duree_totale, segments validés en Fractions)."""
    _champs_fermes(hote, _CHAMPS_HOTE, _CHAMPS_HOTE, "hote")
    canaux = hote["canaux"]
    if not isinstance(canaux, str) or canaux not in CANAUX_AUTORISES:
        _refus("CANAUX_INVALIDES",
               f"hote.canaux: 'mono' ou 'stereo' attendu, reçu {canaux!r}")
    duree_totale = _rationnel(hote["duree_totale_s"], "hote.duree_totale_s")
    if not Fraction(0) < duree_totale <= MAX_DUREE_TOTALE_S:
        _refus("DUREE_TOTALE_HORS_BORNES",
               f"hote.duree_totale_s: {_exact(duree_totale)} hors "
               f"(0, {_exact(MAX_DUREE_TOTALE_S)}]")
    brut = hote["segments"]
    if not isinstance(brut, list):
        _refus("TYPE_INVALIDE", "hote.segments: liste attendue")
    if not brut:
        _refus("AUCUN_SEGMENT",
               "hote.segments: aucun segment déclaré, pas de verdict vide")
    if len(brut) > MAX_SEGMENTS:
        _refus("TROP_DE_SEGMENTS",
               f"hote.segments: {len(brut)} > {MAX_SEGMENTS}")
    segments = []
    ids_vus = set()
    fin_precedente = None
    debut_precedent = None
    for i, item in enumerate(brut):
        ctx = f"segments[{i}]"
        _champs_fermes(item, _CHAMPS_SEGMENT, _CHAMPS_SEGMENT, ctx)
        ident = item["id"]
        if not isinstance(ident, str) or not _ID_RE.match(ident):
            _refus("ID_INVALIDE",
                   f"{ctx}.id: identifiant opaque "
                   f"[A-Za-z0-9_-]{{1,{MAX_ID_LEN}}} attendu, jamais un chemin")
        if ident in ids_vus:
            _refus("ID_DUPLIQUE", f"{ctx}.id: {ident!r} déjà déclaré")
        ids_vus.add(ident)
        debut = _borne(_rationnel(item["debut_s"], f"{ctx}.debut_s"),
                       Fraction(0), MAX_DUREE_TOTALE_S, f"{ctx}.debut_s")
        fin = _borne(_rationnel(item["fin_s"], f"{ctx}.fin_s"),
                     Fraction(0), MAX_DUREE_TOTALE_S, f"{ctx}.fin_s")
        if fin <= debut:
            _refus("SEGMENT_VIDE_OU_INVERSE",
                   f"{ctx}: fin {_exact(fin)} <= début {_exact(debut)}")
        if fin - debut > MAX_DUREE_SEGMENT_S:
            _refus("SEGMENT_TROP_LONG",
                   f"{ctx}: durée {_exact(fin - debut)} s > "
                   f"{_exact(MAX_DUREE_SEGMENT_S)} s")
        if fin > duree_totale:
            _refus("SEGMENT_HORS_DUREE",
                   f"{ctx}: fin {_exact(fin)} s au-delà de la durée "
                   f"totale déclarée {_exact(duree_totale)} s")
        if debut_precedent is not None and debut < debut_precedent:
            _refus("SEGMENTS_NON_MONOTONES",
                   f"{ctx}: début {_exact(debut)} avant le début "
                   f"précédent {_exact(debut_precedent)}")
        if fin_precedente is not None and debut < fin_precedente:
            _refus("SEGMENTS_CHEVAUCHANTS",
                   f"{ctx}: début {_exact(debut)} avant la fin "
                   f"précédente {_exact(fin_precedente)}")
        debut_precedent, fin_precedente = debut, fin
        gauche = _borne(
            _rationnel(item["niveau_gauche_db"], f"{ctx}.niveau_gauche_db"),
            NIVEAU_MIN_DB, NIVEAU_MAX_DB, f"{ctx}.niveau_gauche_db")
        droit = _borne(
            _rationnel(item["niveau_droit_db"], f"{ctx}.niveau_droit_db"),
            NIVEAU_MIN_DB, NIVEAU_MAX_DB, f"{ctx}.niveau_droit_db")
        correlation = _borne(
            _rationnel(item["correlation"], f"{ctx}.correlation"),
            CORRELATION_MIN, CORRELATION_MAX, f"{ctx}.correlation")
        # Cohérences physiques des mesures déclarées (fail-closed).
        gauche_silencieux = gauche == PLANCHER_SILENCE_DB
        droit_silencieux = droit == PLANCHER_SILENCE_DB
        if (gauche_silencieux or droit_silencieux) and correlation != 0:
            _refus("MESURE_INCOHERENTE",
                   f"{ctx}: canal au plancher de silence "
                   f"({_exact(PLANCHER_SILENCE_DB)} dB) mais corrélation "
                   f"{_exact(correlation)} != 0 (convention du contrat)")
        if canaux == "mono":
            if gauche != droit:
                _refus("MESURE_INCOHERENTE",
                       f"{ctx}: mono déclaré mais niveau gauche "
                       f"{_exact(gauche)} dB != niveau droit "
                       f"{_exact(droit)} dB")
            if not gauche_silencieux and correlation != 1:
                _refus("MESURE_INCOHERENTE",
                       f"{ctx}: mono non silencieux déclaré mais "
                       f"corrélation {_exact(correlation)} != 1")
        segments.append({
            "id": ident,
            "debut_s": debut,
            "fin_s": fin,
            "niveau_gauche_db": gauche,
            "niveau_droit_db": droit,
            "correlation": correlation,
            "silence_total": gauche_silencieux and droit_silencieux,
            "canal_silencieux": gauche_silencieux != droit_silencieux,
        })
    return canaux, duree_totale, segments


def _valider_seuils(brut: dict, contexte: str) -> dict:
    _champs_fermes(brut, _CHAMPS_SEUILS, _CHAMPS_SEUILS, contexte)
    return {
        "ecart_equilibre_max_db": _borne(
            _rationnel(brut["ecart_equilibre_max_db"],
                       f"{contexte}.ecart_equilibre_max_db"),
            ECART_SEUIL_MIN_DB, ECART_SEUIL_MAX_DB,
            f"{contexte}.ecart_equilibre_max_db"),
        "correlation_min": _borne(
            _rationnel(brut["correlation_min"],
                       f"{contexte}.correlation_min"),
            CORRELATION_MIN, CORRELATION_MAX,
            f"{contexte}.correlation_min"),
    }


def _valider_demande(demande):
    _champs_fermes(demande, _CHAMPS_DEMANDE, frozenset(), "demande")
    a_profil = "profil" in demande
    a_seuils = "seuils" in demande
    if a_profil == a_seuils:
        _refus("DEMANDE_AMBIGUE",
               "demande: exactement un de 'profil' ou 'seuils' requis")
    if a_profil:
        profil = demande["profil"]
        if not isinstance(profil, str) or profil not in PROFILS:
            _refus("PROFIL_INCONNU",
                   f"demande.profil: profil fermé attendu parmi "
                   f"{sorted(PROFILS)}")
        seuils = deepcopy(PROFILS[profil])
        origine = {"type": "profil", "profil": profil}
    else:
        seuils = _valider_seuils(demande["seuils"], "demande.seuils")
        origine = {"type": "seuils_exacts"}
    max_alertes = MAX_ALERTES_DEFAUT
    if "max_alertes" in demande:
        brut = demande["max_alertes"]
        if isinstance(brut, bool) or not isinstance(brut, int):
            _refus("BOOLEEN_DEGUISE" if isinstance(brut, bool)
                   else "TYPE_INVALIDE",
                   "demande.max_alertes: entier strict attendu")
        if not 1 <= brut <= MAX_ALERTES_BORNE:
            _refus("MAX_ALERTES_HORS_BORNES",
                   f"demande.max_alertes: {brut} hors "
                   f"[1, {MAX_ALERTES_BORNE}]")
        max_alertes = brut
    return seuils, origine, max_alertes


def _violations_segment(seg: dict, seuils: dict) -> list:
    """Liste de (code, valeur_déclarée|None, seuil|None), ordre fixe.

    Bornes de seuil incluses : écart exactement au maximum ou corrélation
    exactement au minimum = conforme. Le silence total déclaré n'est pas
    une violation de corrélation (indéfinie, convention 0) ; un seul
    canal silencieux est une violation propre, sans double violation de
    corrélation pour la même cause.
    """
    violations = []
    if seg["canal_silencieux"]:
        violations.append(("CANAL_SILENCIEUX_DECLARE",
                           PLANCHER_SILENCE_DB, None))
    ecart_absolu = abs(seg["niveau_gauche_db"] - seg["niveau_droit_db"])
    if ecart_absolu > seuils["ecart_equilibre_max_db"]:
        violations.append(("ECART_EQUILIBRE_EXCESSIF", ecart_absolu,
                           seuils["ecart_equilibre_max_db"]))
    if (not seg["silence_total"] and not seg["canal_silencieux"]
            and seg["correlation"] < seuils["correlation_min"]):
        violations.append(("CORRELATION_SOUS_SEUIL", seg["correlation"],
                           seuils["correlation_min"]))
    return violations


def _verdict_segment(seg: dict, seuils: dict, violations: list) -> str:
    if not violations:
        return VERDICT_OK
    codes = {code for code, _, _ in violations}
    ecart_absolu = abs(seg["niveau_gauche_db"] - seg["niveau_droit_db"])
    exces_ecart = ecart_absolu - seuils["ecart_equilibre_max_db"]
    if (len(violations) >= 2
            or ("CORRELATION_SOUS_SEUIL" in codes
                and seg["correlation"] <= Fraction(-1, 2))
            or exces_ecart >= 12):
        return VERDICT_CRITIQUE
    return VERDICT_REVOIR


def _direction(ecart_signe: Fraction) -> str:
    if ecart_signe > 0:
        return "gauche_plus_fort"
    if ecart_signe < 0:
        return "droit_plus_fort"
    return "equilibre_exact"


def evaluer_stereo_phase_declare(hote, demande) -> dict:
    """Rapport QC déclaratif. Lève ``RefusQC`` (nommé) si entrée invalide.

    ``hote`` : ``{"canaux", "duree_totale_s", "segments"}`` décrit par
    l'hôte. ``demande`` : ``{"profil": <fermé>}`` ou ``{"seuils": {...}}``,
    plus ``max_alertes`` optionnel borné. Sortie : dict JSON-sérialisable,
    rationnels en chaînes exactes, proposition de revue seulement.
    """
    canaux, duree_totale, segments = _valider_hote(hote)
    seuils, origine, max_alertes = _valider_demande(demande)

    duree_couverte = Fraction(0)
    for s in segments:
        duree_couverte = _ajouter(duree_couverte, s["fin_s"] - s["debut_s"])
    resultats = []
    alertes = []
    par_critere = {}
    duree_hors_seuils = Fraction(0)
    nb_critiques = 0
    duree_silence_total = Fraction(0)
    duree_canal_silencieux = Fraction(0)
    duree_correlation_negative = Fraction(0)
    duree_correlation_faible = Fraction(0)
    duree_correlation_sous_seuil = Fraction(0)
    duree_correlation_parfaite = Fraction(0)
    nb_niveau_au_dessus_0 = 0
    somme_ecart_ponderee = Fraction(0)
    somme_correlation_ponderee = Fraction(0)
    duree_correlation_evaluee = Fraction(0)
    duree_non_silence_total = Fraction(0)

    for seg in segments:
        duree = seg["fin_s"] - seg["debut_s"]
        ecart_signe = seg["niveau_gauche_db"] - seg["niveau_droit_db"]
        ecart_absolu = abs(ecart_signe)
        violations = _violations_segment(seg, seuils)
        verdict = _verdict_segment(seg, seuils, violations)
        if violations:
            duree_hors_seuils = _ajouter(duree_hors_seuils, duree)
        if verdict == VERDICT_CRITIQUE:
            nb_critiques += 1
        if seg["silence_total"]:
            duree_silence_total = _ajouter(duree_silence_total, duree)
        else:
            duree_non_silence_total = _ajouter(duree_non_silence_total, duree)
            if not seg["canal_silencieux"]:
                # Corrélation évaluée hors silence (convention 0 exclue,
                # silence total comme canal unique silencieux).
                duree_correlation_evaluee = _ajouter(duree_correlation_evaluee, duree)
                somme_correlation_ponderee = _ajouter(somme_correlation_ponderee, seg["correlation"] * duree)
            if seg["canal_silencieux"]:
                duree_canal_silencieux = _ajouter(duree_canal_silencieux, duree)
            elif seg["correlation"] < 0:
                duree_correlation_negative = _ajouter(duree_correlation_negative, duree)
            elif seg["correlation"] < CORRELATION_FAIBLE_MAX:
                duree_correlation_faible = _ajouter(duree_correlation_faible, duree)
            if (not seg["canal_silencieux"]
                    and seg["correlation"] < seuils["correlation_min"]):
                duree_correlation_sous_seuil = _ajouter(duree_correlation_sous_seuil, duree)
            if seg["correlation"] == 1 and ecart_absolu == 0:
                duree_correlation_parfaite = _ajouter(duree_correlation_parfaite, duree)
        if seg["niveau_gauche_db"] > 0 or seg["niveau_droit_db"] > 0:
            nb_niveau_au_dessus_0 += 1
        somme_ecart_ponderee = _ajouter(somme_ecart_ponderee, ecart_absolu * duree)
        for code, valeur, seuil in violations:
            entree = par_critere.setdefault(
                code, {"nb_segments": 0, "duree_s": Fraction(0)})
            entree["nb_segments"] += 1
            entree["duree_s"] = _ajouter(entree["duree_s"], duree)
            alertes.append({
                "segment_id": seg["id"],
                "code": code,
                "severite": verdict,
                "debut_s": _exact(seg["debut_s"]),
                "valeur_declaree": None if valeur is None else _exact(valeur),
                "seuil": None if seuil is None else _exact(seuil),
                "_tri": (0 if verdict == VERDICT_CRITIQUE else 1,
                         seg["debut_s"], seg["id"], code),
            })
        resultats.append({
            "id": seg["id"],
            "debut_s": _exact(seg["debut_s"]),
            "fin_s": _exact(seg["fin_s"]),
            "duree_s": _exact(duree),
            "verdict": verdict,
            "violations": [code for code, _, _ in violations],
            "ecart_equilibre_db": _exact(ecart_signe),
            "ecart_absolu_db": _exact(ecart_absolu),
            "direction": _direction(ecart_signe),
            "silence_total_declare": seg["silence_total"],
            "canal_silencieux_declare": seg["canal_silencieux"],
            "valeurs_declarees": {
                "niveau_gauche_db": _exact(seg["niveau_gauche_db"]),
                "niveau_droit_db": _exact(seg["niveau_droit_db"]),
                "correlation": _exact(seg["correlation"]),
            },
            "_nb_violations": len(violations),
            "_correlation": seg["correlation"],
            "_ecart_absolu": ecart_absolu,
            "_debut": seg["debut_s"],
            "_silence_total": seg["silence_total"],
            "_canal_silencieux": seg["canal_silencieux"],
        })

    proportion_hors = duree_hors_seuils / duree_couverte
    if nb_critiques or proportion_hors > Fraction(1, 2):
        verdict_global = VERDICT_CRITIQUE
    elif duree_hors_seuils > 0:
        verdict_global = VERDICT_REVOIR
    else:
        verdict_global = VERDICT_OK

    hors = [r for r in resultats if r["_nb_violations"]]
    pire = None
    if hors:
        # Tri documenté : plus de violations, puis corrélation déclarée la
        # plus basse, puis écart absolu le plus grand, puis début, puis id.
        pire = min(hors, key=lambda r: (-r["_nb_violations"],
                                        r["_correlation"],
                                        -r["_ecart_absolu"], r["_debut"],
                                        r["id"]))["id"]
    # Écart absolu maximal (tous segments, silence inclus : écart 0).
    ecart_max_segment = min(
        resultats,
        key=lambda r: (-r["_ecart_absolu"], r["_debut"], r["id"]))
    # Corrélation minimale hors silence (convention 0 exclue) ;
    # None si aucun segment n'a de corrélation évaluable.
    evalues = [r for r in resultats
               if not r["_silence_total"] and not r["_canal_silencieux"]]
    correlation_min_segment = None
    if evalues:
        correlation_min_segment = min(
            evalues,
            key=lambda r: (r["_correlation"], r["_debut"], r["id"]))

    alertes.sort(key=lambda a: a["_tri"])
    alertes_total = len(alertes)
    alertes_retournees = [
        {cle: val for cle, val in a.items() if cle != "_tri"}
        for a in alertes[:max_alertes]
    ]

    recommandations = []
    codes_vus = []
    for code in sorted(par_critere):
        rec_code, texte = _RECOMMANDATIONS[code]
        if rec_code not in codes_vus:
            codes_vus.append(rec_code)
            recommandations.append({
                "code": rec_code,
                "texte": texte,
                "appliquee": False,
                "condition_correction_future": CONDITION_CORRECTION_FUTURE,
            })
    recommandations.sort(key=lambda r: r["code"])

    # Avertissements bornés : codes fermés, au plus un par cause, triés.
    avertissements = [
        "aucun_audio_reel_analyse",
        "mesures_declarees_non_verifiees",
        "verdict_non_garanti_equilibre_et_phase_reels_non_mesures",
    ]
    if canaux == "mono":
        avertissements.append(
            "mono_declare_aucun_equilibre_gauche_droit_a_evaluer")
    if duree_couverte < duree_totale:
        avertissements.append("couverture_partielle_de_la_duree_totale")
    if duree_correlation_negative > 0:
        avertissements.append("correlation_negative_declaree")
    if duree_correlation_faible > 0:
        avertissements.append("correlation_faible_declaree")
    if duree_silence_total > 0:
        avertissements.append("silence_total_declare_correlation_convention_0")
    if (canaux == "stereo" and duree_non_silence_total > 0
            and duree_correlation_parfaite == duree_non_silence_total):
        avertissements.append(
            "stereo_declare_sans_difference_gauche_droit")
    if nb_niveau_au_dessus_0:
        avertissements.append(
            "niveaux_declares_au_dessus_de_0_db_hors_perimetre_distorsion")
    if alertes_total > max_alertes:
        avertissements.append("alertes_tronquees_voir_total")
    avertissements.sort()

    origine = dict(origine)
    origine["seuils_appliques"] = {
        "ecart_equilibre_max_db": _exact(seuils["ecart_equilibre_max_db"]),
        "correlation_min": _exact(seuils["correlation_min"]),
    }

    return {
        "type": "rapport_qc_stereo_phase_declare",
        "confiance": CONFIANCE_RAPPORT,
        "audio_reel_analyse": False,
        "correction_appliquee": False,
        "canaux_declares": canaux,
        "demande": origine,
        "verdict_global": verdict_global,
        "totaux": {
            "nb_segments": len(segments),
            "duree_totale_declaree_s": _exact(duree_totale),
            "duree_couverte_s": _exact(duree_couverte),
            "duree_non_couverte_s": _exact(duree_totale - duree_couverte),
            "proportion_couverture": _exact(duree_couverte / duree_totale),
            "duree_hors_seuils_s": _exact(duree_hors_seuils),
            "proportion_hors_seuils": _exact(proportion_hors),
            "nb_segments_hors_seuils": len(hors),
            "nb_segments_critiques": nb_critiques,
            "ecart_absolu_max_db": _exact(ecart_max_segment["_ecart_absolu"]),
            "segment_ecart_absolu_max": ecart_max_segment["id"],
            "ecart_absolu_moyen_pondere_duree_db": _exact(
                somme_ecart_ponderee / duree_couverte),
            "correlation_min_declaree": (
                None if correlation_min_segment is None
                else _exact(correlation_min_segment["_correlation"])),
            "segment_correlation_min": (
                None if correlation_min_segment is None
                else correlation_min_segment["id"]),
            "correlation_moyenne_ponderee_duree": (
                None if duree_correlation_evaluee == 0
                else _exact(somme_correlation_ponderee
                            / duree_correlation_evaluee)),
            "duree_silence_total_declare_s": _exact(duree_silence_total),
            "duree_canal_silencieux_declare_s": _exact(
                duree_canal_silencieux),
            "duree_correlation_negative_s": _exact(
                duree_correlation_negative),
            "duree_correlation_faible_s": _exact(duree_correlation_faible),
            "duree_correlation_sous_seuil_s": _exact(
                duree_correlation_sous_seuil),
            "nb_segments_niveau_au_dessus_0_db": nb_niveau_au_dessus_0,
            "par_critere": {
                code: {"nb_segments": v["nb_segments"],
                       "duree_s": _exact(v["duree_s"])}
                for code, v in sorted(par_critere.items())
            },
        },
        "pire_segment_hors_seuils": pire,
        "segments": [
            {cle: val for cle, val in r.items() if not cle.startswith("_")}
            for r in resultats
        ],
        "alertes": alertes_retournees,
        "alertes_total": alertes_total,
        "alertes_tronquees": alertes_total > max_alertes,
        "recommandations": recommandations,
        "avertissements": avertissements,
    }
