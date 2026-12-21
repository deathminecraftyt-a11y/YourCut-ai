"""Prototype — contrat QC d'intelligibilité de la parole DÉCLARÉE (logique pure).

Zone catalogue YourCut AI, non câblée : aucun code produit n'importe ce
package, aucun MCP, aucune correction. L'hôte décrit des segments de
parole et des mesures *déclarées* (rapport voix/bruit SNR, réverbération,
débit de parole, présence musique/effets, confiance de transcription
optionnelle) ; l'IA demande un profil fermé ou des seuils exacts bornés.
Le module calcule un rapport QC déterministe en arithmétique rationnelle
exacte (``fractions.Fraction``) :

- durée de parole totale, durée et proportion hors seuils ;
- pire segment hors seuils (critère de tri documenté, déterministe) ;
- chevauchements parole/musique et parole/effets déclarés (nombre, durée) ;
- verdict par segment et verdict global ;
- alertes bornées triées, troncature signalée avec total ;
- recommandations de revue bornées, jamais appliquées.

Frontières strictes (fail-closed) :

- Aucun audio réel n'est lu ni analysé, aucune intelligibilité n'est
  réellement mesurée : la confiance du rapport est toujours
  ``declare_non_verifie`` et aucun verdict ne revendique « safe »,
  « intelligible » ou « garanti ». Le meilleur verdict est
  ``dans_les_seuils_declares``.
- Aucune identification de locuteur, aucune biométrie, aucun chemin de
  fichier, aucune correction/suppression automatique : ces champs sont
  refusés nommément, et aucun segment n'est jamais désigné pour
  suppression. Une correction future exigerait plan exact + aperçu +
  approbation humaine (hors prototype).
- Entrées fermées : champs inconnus, booléens déguisés (``1`` pour un
  booléen, ``True`` pour un nombre), flottants ambigus pour toute valeur
  de décision, segments chevauchants / non monotones / dupliqués,
  mesures hors bornes : refus nommé ``RefusQC`` avec code, aucun
  résultat partiel.
- Les nombres exacts acceptés : ``int`` (jamais ``bool``), ``Fraction``
  bornée, ou chaîne exacte ``"p"``, ``"p/q"`` ou décimale ``"p.ddd"``
  (point, pas de virgule, pas de notation scientifique, pas d'espaces).
- Bornes anti-abus sur le nombre de segments, les longueurs, les
  magnitudes rationnelles et le nombre d'alertes retournées.
- Fonction pure : entrées jamais mutées, même entrée -> même sortie.
"""
from __future__ import annotations

import re
from copy import deepcopy
from fractions import Fraction

# --- Bornes anti-abus -------------------------------------------------------
MAX_SEGMENTS = 2000
MAX_ID_LEN = 64
MAX_TEMPS_S = Fraction(86400)          # 24 h, borne de timeline déclarée
MAX_DUREE_SEGMENT_S = Fraction(3600)   # 1 h par segment déclaré
SNR_MIN_DB, SNR_MAX_DB = Fraction(-30), Fraction(60)
REVERB_MIN_S, REVERB_MAX_S = Fraction(0), Fraction(10)
DEBIT_MIN_WPM, DEBIT_MAX_WPM = Fraction(30), Fraction(400)
CONFIANCE_MIN, CONFIANCE_MAX = Fraction(0), Fraction(1)
MAX_ALERTES_DEFAUT = 100
MAX_ALERTES_BORNE = 500
MAX_CHAINE_NOMBRE = 32
MAX_NUMERATEUR = 10 ** 12
MAX_DENOMINATEUR = 10 ** 9  # cohérent avec les 9 décimales du format exact

CONFIANCE_RAPPORT = "declare_non_verifie"
VERDICT_OK = "dans_les_seuils_declares"
VERDICT_REVOIR = "a_revoir"
VERDICT_CRITIQUE = "critique"

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_NOMBRE_RE = re.compile(r"^-?\d{1,12}(?:/\d{1,7}|\.\d{1,9})?$")

_CHAMPS_HOTE = frozenset({"segments"})
_CHAMPS_SEGMENT = frozenset({
    "id", "debut_s", "fin_s", "snr_db", "reverberation_s",
    "debit_mots_min", "musique_presente", "effets_presents",
    "confiance_transcription",
})
_CHAMPS_SEGMENT_REQUIS = _CHAMPS_SEGMENT - {"confiance_transcription"}
_CHAMPS_DEMANDE = frozenset({"profil", "seuils", "max_alertes"})
_CHAMPS_SEUILS = frozenset({
    "snr_min_db", "reverberation_max_s", "debit_min_mots_min",
    "debit_max_mots_min", "musique_sur_parole_autorisee",
    "confiance_transcription_min",
})
_CHAMPS_SEUILS_REQUIS = _CHAMPS_SEUILS - {"confiance_transcription_min"}

# Clés interdites nommément, où qu'elles apparaissent dans les dicts fermés.
_CLES_CHEMIN = frozenset({
    "chemin", "path", "fichier", "file", "filepath", "url", "uri",
    "audio", "audio_path", "source", "dossier", "directory",
})
_CLES_CORRECTION = frozenset({
    "correction_auto", "auto_fix", "autofix", "corriger", "fix",
    "supprimer", "delete", "remove", "appliquer", "apply",
    "ducking_auto", "normaliser", "normalize",
})
_CLES_IDENTITE = frozenset({
    "locuteur", "speaker", "identite", "identity", "biometrie",
    "biometric", "voiceprint", "empreinte_vocale", "nom", "name",
    "personne", "person",
})

# Profils fermés : seuils exacts, aucune extension par l'appelant.
PROFILS = {
    "podcast": {
        "snr_min_db": Fraction(12),
        "reverberation_max_s": Fraction(4, 5),
        "debit_min_mots_min": Fraction(90),
        "debit_max_mots_min": Fraction(180),
        "musique_sur_parole_autorisee": False,
        "confiance_transcription_min": Fraction(17, 20),
    },
    "video_courte": {
        "snr_min_db": Fraction(10),
        "reverberation_max_s": Fraction(1),
        "debit_min_mots_min": Fraction(100),
        "debit_max_mots_min": Fraction(200),
        "musique_sur_parole_autorisee": True,
        "confiance_transcription_min": Fraction(4, 5),
    },
    "accessibilite_renforcee": {
        "snr_min_db": Fraction(18),
        "reverberation_max_s": Fraction(1, 2),
        "debit_min_mots_min": Fraction(80),
        "debit_max_mots_min": Fraction(160),
        "musique_sur_parole_autorisee": False,
        "confiance_transcription_min": Fraction(23, 25),
    },
}

# Recommandations de revue fermées, par code de violation. Jamais appliquées,
# jamais de suppression : revue humaine uniquement.
_RECOMMANDATIONS = {
    "SNR_SOUS_SEUIL": (
        "revoir_equilibre_voix_bruit",
        "Revoir manuellement l'équilibre voix/bruit du segment cité."),
    "REVERBERATION_AU_DESSUS_SEUIL": (
        "revoir_reverberation_declaree",
        "Revoir manuellement la réverbération déclarée du segment cité."),
    "DEBIT_TROP_RAPIDE": (
        "revoir_debit_parole",
        "Revoir manuellement le débit de parole déclaré du segment cité."),
    "DEBIT_TROP_LENT": (
        "revoir_debit_parole",
        "Revoir manuellement le débit de parole déclaré du segment cité."),
    "MUSIQUE_SUR_PAROLE_NON_AUTORISEE": (
        "revoir_musique_sur_parole",
        "Revoir manuellement la présence de musique déclarée sur la parole."),
    "CONFIANCE_TRANSCRIPTION_BASSE": (
        "revoir_transcription",
        "Relire manuellement la transcription du segment cité."),
    "CONFIANCE_TRANSCRIPTION_NON_DECLAREE": (
        "demander_confiance_transcription",
        "Demander à l'hôte la confiance de transcription du segment cité."),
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
        if bas in _CLES_CHEMIN:
            _refus("CHEMIN_INTERDIT",
                   f"{contexte}: champ de chemin/fichier interdit {cle!r}")
        if bas in _CLES_CORRECTION:
            _refus("CORRECTION_AUTO_INTERDITE",
                   f"{contexte}: correction automatique interdite {cle!r}")
        if bas in _CLES_IDENTITE:
            _refus("IDENTITE_INTERDITE",
                   f"{contexte}: identité/biométrie interdite {cle!r}")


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


def _booleen(valeur, contexte: str) -> bool:
    if not isinstance(valeur, bool):
        _refus("BOOLEEN_DEGUISE",
               f"{contexte}: booléen strict attendu, reçu "
               f"{type(valeur).__name__}")
    return valeur


def _valider_segments(hote) -> list:
    _champs_fermes(hote, _CHAMPS_HOTE, _CHAMPS_HOTE, "hote")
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
        _champs_fermes(item, _CHAMPS_SEGMENT, _CHAMPS_SEGMENT_REQUIS, ctx)
        ident = item["id"]
        if not isinstance(ident, str) or not _ID_RE.match(ident):
            _refus("ID_INVALIDE",
                   f"{ctx}.id: identifiant opaque anonyme "
                   f"[A-Za-z0-9_-]{{1,{MAX_ID_LEN}}} attendu")
        if ident in ids_vus:
            _refus("ID_DUPLIQUE", f"{ctx}.id: {ident!r} déjà déclaré")
        ids_vus.add(ident)
        debut = _borne(_rationnel(item["debut_s"], f"{ctx}.debut_s"),
                       Fraction(0), MAX_TEMPS_S, f"{ctx}.debut_s")
        fin = _borne(_rationnel(item["fin_s"], f"{ctx}.fin_s"),
                     Fraction(0), MAX_TEMPS_S, f"{ctx}.fin_s")
        if fin <= debut:
            _refus("SEGMENT_VIDE_OU_INVERSE",
                   f"{ctx}: fin {_exact(fin)} <= début {_exact(debut)}")
        if fin - debut > MAX_DUREE_SEGMENT_S:
            _refus("SEGMENT_TROP_LONG",
                   f"{ctx}: durée {_exact(fin - debut)} s > "
                   f"{_exact(MAX_DUREE_SEGMENT_S)} s")
        if debut_precedent is not None and debut < debut_precedent:
            _refus("SEGMENTS_NON_MONOTONES",
                   f"{ctx}: début {_exact(debut)} avant le début "
                   f"précédent {_exact(debut_precedent)}")
        if fin_precedente is not None and debut < fin_precedente:
            _refus("SEGMENTS_CHEVAUCHANTS",
                   f"{ctx}: début {_exact(debut)} avant la fin "
                   f"précédente {_exact(fin_precedente)}")
        debut_precedent, fin_precedente = debut, fin
        confiance = None
        if "confiance_transcription" in item:
            confiance = _borne(
                _rationnel(item["confiance_transcription"],
                           f"{ctx}.confiance_transcription"),
                CONFIANCE_MIN, CONFIANCE_MAX,
                f"{ctx}.confiance_transcription")
        segments.append({
            "id": ident,
            "debut_s": debut,
            "fin_s": fin,
            "snr_db": _borne(_rationnel(item["snr_db"], f"{ctx}.snr_db"),
                             SNR_MIN_DB, SNR_MAX_DB, f"{ctx}.snr_db"),
            "reverberation_s": _borne(
                _rationnel(item["reverberation_s"],
                           f"{ctx}.reverberation_s"),
                REVERB_MIN_S, REVERB_MAX_S, f"{ctx}.reverberation_s"),
            "debit_mots_min": _borne(
                _rationnel(item["debit_mots_min"], f"{ctx}.debit_mots_min"),
                DEBIT_MIN_WPM, DEBIT_MAX_WPM, f"{ctx}.debit_mots_min"),
            "musique_presente": _booleen(item["musique_presente"],
                                         f"{ctx}.musique_presente"),
            "effets_presents": _booleen(item["effets_presents"],
                                        f"{ctx}.effets_presents"),
            "confiance_transcription": confiance,
        })
    return segments


def _valider_seuils(brut: dict, contexte: str) -> dict:
    _champs_fermes(brut, _CHAMPS_SEUILS, _CHAMPS_SEUILS_REQUIS, contexte)
    seuils = {
        "snr_min_db": _borne(
            _rationnel(brut["snr_min_db"], f"{contexte}.snr_min_db"),
            SNR_MIN_DB, SNR_MAX_DB, f"{contexte}.snr_min_db"),
        "reverberation_max_s": _borne(
            _rationnel(brut["reverberation_max_s"],
                       f"{contexte}.reverberation_max_s"),
            REVERB_MIN_S, REVERB_MAX_S, f"{contexte}.reverberation_max_s"),
        "debit_min_mots_min": _borne(
            _rationnel(brut["debit_min_mots_min"],
                       f"{contexte}.debit_min_mots_min"),
            DEBIT_MIN_WPM, DEBIT_MAX_WPM,
            f"{contexte}.debit_min_mots_min"),
        "debit_max_mots_min": _borne(
            _rationnel(brut["debit_max_mots_min"],
                       f"{contexte}.debit_max_mots_min"),
            DEBIT_MIN_WPM, DEBIT_MAX_WPM,
            f"{contexte}.debit_max_mots_min"),
        "musique_sur_parole_autorisee": _booleen(
            brut["musique_sur_parole_autorisee"],
            f"{contexte}.musique_sur_parole_autorisee"),
        "confiance_transcription_min": None,
    }
    if seuils["debit_min_mots_min"] >= seuils["debit_max_mots_min"]:
        _refus("SEUILS_DEBIT_INCOHERENTS",
               f"{contexte}: débit min >= débit max")
    if "confiance_transcription_min" in brut:
        seuils["confiance_transcription_min"] = _borne(
            _rationnel(brut["confiance_transcription_min"],
                       f"{contexte}.confiance_transcription_min"),
            CONFIANCE_MIN, CONFIANCE_MAX,
            f"{contexte}.confiance_transcription_min")
    return seuils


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
    """Liste de (code, valeur_déclarée|None, seuil|None), ordre fixe."""
    violations = []
    if seg["snr_db"] < seuils["snr_min_db"]:
        violations.append(("SNR_SOUS_SEUIL", seg["snr_db"],
                           seuils["snr_min_db"]))
    if seg["reverberation_s"] > seuils["reverberation_max_s"]:
        violations.append(("REVERBERATION_AU_DESSUS_SEUIL",
                           seg["reverberation_s"],
                           seuils["reverberation_max_s"]))
    if seg["debit_mots_min"] > seuils["debit_max_mots_min"]:
        violations.append(("DEBIT_TROP_RAPIDE", seg["debit_mots_min"],
                           seuils["debit_max_mots_min"]))
    if seg["debit_mots_min"] < seuils["debit_min_mots_min"]:
        violations.append(("DEBIT_TROP_LENT", seg["debit_mots_min"],
                           seuils["debit_min_mots_min"]))
    if (seg["musique_presente"]
            and not seuils["musique_sur_parole_autorisee"]):
        violations.append(("MUSIQUE_SUR_PAROLE_NON_AUTORISEE", None, None))
    seuil_conf = seuils["confiance_transcription_min"]
    if seuil_conf is not None:
        if seg["confiance_transcription"] is None:
            # Fail-closed : un seuil de confiance en vigueur ne peut pas
            # être satisfait par une confiance non déclarée.
            violations.append(("CONFIANCE_TRANSCRIPTION_NON_DECLAREE",
                               None, seuil_conf))
        elif seg["confiance_transcription"] < seuil_conf:
            violations.append(("CONFIANCE_TRANSCRIPTION_BASSE",
                               seg["confiance_transcription"], seuil_conf))
    return violations


def _verdict_segment(seg: dict, seuils: dict, violations: list) -> str:
    if not violations:
        return VERDICT_OK
    deficit_snr = seuils["snr_min_db"] - seg["snr_db"]
    exces_reverb = seg["reverberation_s"] - seuils["reverberation_max_s"]
    if len(violations) >= 2 or deficit_snr >= 10 or exces_reverb >= 2:
        return VERDICT_CRITIQUE
    return VERDICT_REVOIR


def evaluer_intelligibilite_declaree(hote, demande) -> dict:
    """Rapport QC déclaratif. Lève ``RefusQC`` (nommé) si entrée invalide.

    ``hote`` : ``{"segments": [...]}`` décrit par l'hôte.
    ``demande`` : ``{"profil": <fermé>}`` ou ``{"seuils": {...}}``,
    plus ``max_alertes`` optionnel borné. Sortie : dict JSON-sérialisable,
    rationnels en chaînes exactes, proposition seulement.
    """
    segments = _valider_segments(hote)
    seuils, origine, max_alertes = _valider_demande(demande)

    duree_totale = sum((s["fin_s"] - s["debut_s"] for s in segments),
                       Fraction(0))
    resultats = []
    alertes = []
    par_critere = {}
    duree_hors_seuils = Fraction(0)
    nb_critiques = 0
    musique_nb, musique_duree = 0, Fraction(0)
    effets_nb, effets_duree = 0, Fraction(0)
    confiance_non_declaree_nb = 0

    for seg in segments:
        duree = seg["fin_s"] - seg["debut_s"]
        violations = _violations_segment(seg, seuils)
        verdict = _verdict_segment(seg, seuils, violations)
        if violations:
            duree_hors_seuils += duree
        if verdict == VERDICT_CRITIQUE:
            nb_critiques += 1
        if seg["musique_presente"]:
            musique_nb += 1
            musique_duree += duree
        if seg["effets_presents"]:
            effets_nb += 1
            effets_duree += duree
        if seg["confiance_transcription"] is None:
            confiance_non_declaree_nb += 1
        for code, valeur, seuil in violations:
            entree = par_critere.setdefault(
                code, {"nb_segments": 0, "duree_s": Fraction(0)})
            entree["nb_segments"] += 1
            entree["duree_s"] += duree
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
            "valeurs_declarees": {
                "snr_db": _exact(seg["snr_db"]),
                "reverberation_s": _exact(seg["reverberation_s"]),
                "debit_mots_min": _exact(seg["debit_mots_min"]),
                "musique_presente": seg["musique_presente"],
                "effets_presents": seg["effets_presents"],
                "confiance_transcription": (
                    None if seg["confiance_transcription"] is None
                    else _exact(seg["confiance_transcription"])),
            },
            "_nb_violations": len(violations),
            "_snr": seg["snr_db"],
            "_reverb": seg["reverberation_s"],
            "_debut": seg["debut_s"],
        })

    proportion_hors = duree_hors_seuils / duree_totale
    if nb_critiques or proportion_hors > Fraction(1, 2):
        verdict_global = VERDICT_CRITIQUE
    elif duree_hors_seuils > 0:
        verdict_global = VERDICT_REVOIR
    else:
        verdict_global = VERDICT_OK

    hors = [r for r in resultats if r["_nb_violations"]]
    pire = None
    if hors:
        # Tri documenté : plus de violations, puis SNR déclaré le plus bas,
        # puis réverbération déclarée la plus haute, puis début, puis id.
        pire = min(hors, key=lambda r: (-r["_nb_violations"], r["_snr"],
                                        -r["_reverb"], r["_debut"],
                                        r["id"]))["id"]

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

    avertissements = [
        "aucun_audio_reel_analyse",
        "mesures_declarees_non_verifiees",
        "verdict_non_garanti_intelligibilite_reelle_non_mesuree",
    ]
    if confiance_non_declaree_nb:
        avertissements.append(
            f"confiance_transcription_non_declaree_sur_"
            f"{confiance_non_declaree_nb}_segments")
    if alertes_total > max_alertes:
        avertissements.append("alertes_tronquees_voir_total")
    avertissements.sort()

    seuils_sortie = {
        "snr_min_db": _exact(seuils["snr_min_db"]),
        "reverberation_max_s": _exact(seuils["reverberation_max_s"]),
        "debit_min_mots_min": _exact(seuils["debit_min_mots_min"]),
        "debit_max_mots_min": _exact(seuils["debit_max_mots_min"]),
        "musique_sur_parole_autorisee":
            seuils["musique_sur_parole_autorisee"],
        "confiance_transcription_min": (
            None if seuils["confiance_transcription_min"] is None
            else _exact(seuils["confiance_transcription_min"])),
    }
    origine = dict(origine)
    origine["seuils_appliques"] = seuils_sortie

    return {
        "type": "rapport_qc_intelligibilite_declaree",
        "confiance": CONFIANCE_RAPPORT,
        "audio_reel_analyse": False,
        "correction_appliquee": False,
        "demande": origine,
        "verdict_global": verdict_global,
        "totaux": {
            "nb_segments": len(segments),
            "duree_parole_totale_s": _exact(duree_totale),
            "duree_hors_seuils_s": _exact(duree_hors_seuils),
            "proportion_hors_seuils": _exact(proportion_hors),
            "nb_segments_hors_seuils": len(hors),
            "nb_segments_critiques": nb_critiques,
            "chevauchements_musique_declares": {
                "nb_segments": musique_nb,
                "duree_s": _exact(musique_duree),
            },
            "chevauchements_effets_declares": {
                "nb_segments": effets_nb,
                "duree_s": _exact(effets_duree),
            },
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
