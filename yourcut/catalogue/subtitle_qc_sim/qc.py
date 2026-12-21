"""Contrat QC déclaratif de lisibilité des sous-titres (logique pure).

Prototype catalogue YourCut AI : évalue des cues *déjà décrites* par l'hôte
(identifiants opaques, début/fin exacts en millisecondes, métriques déclarées
ou texte borné pour recalcul) contre un profil fermé ou des seuils exacts.

Ce module ne lit aucun fichier, ne mesure aucune image, ne réécrit aucun
sous-titre et ne désigne aucune cue pour suppression. La sortie est une
proposition d'alertes à relire : toute correction future exige un plan exact,
un aperçu et une approbation humaine. La confiance du rendu est toujours
« déclaré non vérifié » ; aucun verdict « safe » n'est revendiqué.

Fail-closed : champs inconnus, chemins, demandes de réécriture automatique,
booléens déguisés en entiers, flottants ambigus, cues chevauchantes, non
monotones ou dupliquées, durées nulles/négatives et texte de contrôle ou
bidi sont refusés par un code nommé, sans résultat partiel. Le texte des
cues n'est jamais renvoyé en écho, ni dans la sortie ni dans les erreurs ;
les métriques déclarées sont préférées quand elles sont disponibles.
"""
from __future__ import annotations

import re
import unicodedata
from fractions import Fraction

__all__ = [
    "LANGUES_FERMEES", "MAX_ALERTES_SORTIE", "MAX_CUES", "PROFILS",
    "STYLES_FERMES", "RefusQc", "evaluer_qc",
]

# --- Bornes anti-abus -------------------------------------------------------
MAX_CUES = 2000
MAX_ALERTES_SORTIE = 200
MAX_TEMPS_MS = 86_400_000          # 24 h
MAX_TEXTE_CARACTERES = 2000
MAX_CARACTERES_CUE = 2000
MAX_LIGNES_CUE = 10
MAX_CARACTERES_LIGNE = 500

LANGUES_FERMEES = ("ar", "de", "en", "es", "fr", "it", "ja", "ko", "nl",
                   "pt", "zh")
STYLES_FERMES = ("contraste_renforce", "grand_texte", "standard")

# Profils fermés du prototype : valeurs de travail, pas des normes certifiées.
# Le style déclaré ne modifie aucun seuil : aucun rendu n'est mesuré ici.
PROFILS = {
    "lecture_lente": {
        "max_caracteres_par_seconde": Fraction(15),
        "duree_min_ms": 1500, "duree_max_ms": 8000,
        "max_caracteres_par_ligne": 37, "max_lignes": 2,
        "ecart_min_ms": 120,
    },
    "lecture_standard": {
        "max_caracteres_par_seconde": Fraction(20),
        "duree_min_ms": 1000, "duree_max_ms": 7000,
        "max_caracteres_par_ligne": 42, "max_lignes": 2,
        "ecart_min_ms": 80,
    },
    "lecture_rapide": {
        "max_caracteres_par_seconde": Fraction(25),
        "duree_min_ms": 800, "duree_max_ms": 6000,
        "max_caracteres_par_ligne": 42, "max_lignes": 2,
        "ecart_min_ms": 40,
    },
}

_MOTIFS = ("duree_trop_courte", "duree_trop_longue", "ecart_trop_court",
           "ligne_trop_longue", "trop_de_lignes", "vitesse_lecture")

_RECOMMANDATIONS = {
    "duree_trop_courte": "Relire la cue : envisager, dans un plan exact "
        "soumis à aperçu et approbation humaine, d'allonger son affichage.",
    "duree_trop_longue": "Relire la cue : envisager, dans un plan exact "
        "soumis à aperçu et approbation humaine, de raccourcir son affichage "
        "ou de la scinder.",
    "ecart_trop_court": "Relire l'enchaînement : envisager, dans un plan "
        "exact soumis à aperçu et approbation humaine, d'augmenter l'écart "
        "entre les deux cues citées.",
    "ligne_trop_longue": "Relire la cue : envisager, dans un plan exact "
        "soumis à aperçu et approbation humaine, un retour à la ligne ou un "
        "texte plus court rédigé par un humain.",
    "trop_de_lignes": "Relire la cue : envisager, dans un plan exact soumis "
        "à aperçu et approbation humaine, de répartir le texte sur "
        "plusieurs cues.",
    "vitesse_lecture": "Relire la cue : envisager, dans un plan exact "
        "soumis à aperçu et approbation humaine, d'allonger l'affichage, de "
        "scinder la cue ou de raccourcir le texte rédigé par un humain.",
}

_CLES_CHEMIN = frozenset({"path", "chemin", "file", "fichier", "url", "uri",
                          "media", "source_path", "input", "output"})
_CLES_ACTION = frozenset({"auto_rewrite", "rewrite", "reecrire",
                          "auto_delete", "delete", "supprimer", "apply",
                          "appliquer", "fix", "corriger", "auto_fix"})
_CLES_PAYLOAD = frozenset({"cues", "profil", "seuils"})
_CLES_CUE = frozenset({"id", "debut_ms", "fin_ms", "langue", "style",
                       "nb_caracteres", "nb_lignes", "max_caracteres_ligne",
                       "texte"})
_CLES_SEUILS = frozenset({"max_caracteres_par_seconde", "duree_min_ms",
                          "duree_max_ms", "max_caracteres_par_ligne",
                          "max_lignes", "ecart_min_ms"})
_CLES_RATIONNEL = frozenset({"numerateur", "denominateur"})
_CLES_METRIQUES = ("nb_caracteres", "nb_lignes", "max_caracteres_ligne")

_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
_CLE_SURE_RE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")

# Contrôles bidi et séparateurs visuels qui fausseraient le recalcul exact.
_BIDI_ET_SEPARATEURS = frozenset(
    "\u061c\u200e\u200f\u2028\u2029\u202a\u202b\u202c\u202d\u202e"
    "\u2066\u2067\u2068\u2069\ufeff")


class RefusQc(ValueError):
    """Refus nommé, fail-closed. Le message ne contient jamais de texte de cue."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code


def _refus(code: str, message: str) -> RefusQc:
    return RefusQc(code, message)


def _verifier_cles(obj: object, autorisees: frozenset, contexte: str) -> dict:
    if type(obj) is not dict:
        raise _refus("type_invalide", f"{contexte} doit être un objet fermé.")
    for cle in obj:
        if type(cle) is not str:
            raise _refus("cle_invalide",
                         f"Clé non textuelle refusée dans {contexte}.")
        if cle in _CLES_CHEMIN:
            raise _refus("chemin_interdit",
                         f"Aucun chemin/fichier accepté ({contexte}) : "
                         "entrées hôte déclarées seulement.")
        if cle in _CLES_ACTION:
            raise _refus("action_interdite",
                         f"Aucune réécriture/suppression/application "
                         f"automatique ({contexte}) : proposition seulement.")
        if cle not in autorisees:
            nom = cle if _CLE_SURE_RE.match(cle) else "<clé non affichée>"
            raise _refus("champ_inconnu",
                         f"Champ inconnu refusé dans {contexte} : {nom}.")
    return obj


def _entier(valeur: object, champ: str, mini: int, maxi: int) -> int:
    # type() exact : True/False (bool) et 20.0 (float) sont refusés.
    if type(valeur) is not int:
        raise _refus("entier_exact_requis",
                     f"{champ} doit être un entier exact "
                     "(booléen, flottant et texte refusés).")
    if not mini <= valeur <= maxi:
        # Ne jamais formater un entier géant (crash/DoS sur le message).
        affiche = valeur if abs(valeur) <= 10**12 else "<trop grand>"
        raise _refus("valeur_hors_bornes",
                     f"{champ} hors bornes [{mini}, {maxi}] : {affiche}.")
    return valeur


def _rationnel_cps(valeur: object) -> Fraction:
    """Seuil caractères/seconde exact : entier ou {numerateur, denominateur}."""
    if type(valeur) is int:
        fraction = Fraction(valeur)
    elif type(valeur) is dict:
        _verifier_cles(valeur, _CLES_RATIONNEL, "seuil rationnel")
        if set(valeur) != _CLES_RATIONNEL:
            raise _refus("rationnel_incomplet",
                         "Un seuil rationnel exige numerateur et "
                         "denominateur exacts.")
        num = _entier(valeur["numerateur"], "numerateur", 1, 100_000)
        den = _entier(valeur["denominateur"], "denominateur", 1, 100_000)
        fraction = Fraction(num, den)
    else:
        raise _refus("seuil_ambigu",
                     "max_caracteres_par_seconde doit être un entier exact "
                     "ou un rationnel {numerateur, denominateur} ; "
                     "flottant refusé.")
    if not Fraction(1) <= fraction <= Fraction(60):
        raise _refus("valeur_hors_bornes",
                     "max_caracteres_par_seconde hors bornes [1, 60].")
    return fraction


def _seuils(payload: dict) -> tuple[dict, str | None]:
    a_profil = "profil" in payload
    a_seuils = "seuils" in payload
    if a_profil == a_seuils:
        raise _refus("profil_ou_seuils",
                     "Fournir exactement un de : profil fermé ou seuils "
                     "exacts.")
    if a_profil:
        profil = payload["profil"]
        if type(profil) is not str or profil not in PROFILS:
            raise _refus("profil_inconnu",
                         "Profil hors de la liste fermée refusé "
                         "(valeur non affichée).")
        return dict(PROFILS[profil]), profil
    brut = _verifier_cles(payload["seuils"], _CLES_SEUILS, "seuils")
    if set(brut) != _CLES_SEUILS:
        raise _refus("seuils_incomplets",
                     "Seuils exacts incomplets : les six seuils sont "
                     "requis, aucun défaut implicite.")
    seuils = {
        "max_caracteres_par_seconde":
            _rationnel_cps(brut["max_caracteres_par_seconde"]),
        "duree_min_ms": _entier(brut["duree_min_ms"], "duree_min_ms",
                                1, 60_000),
        "duree_max_ms": _entier(brut["duree_max_ms"], "duree_max_ms",
                                1, 120_000),
        "max_caracteres_par_ligne":
            _entier(brut["max_caracteres_par_ligne"],
                    "max_caracteres_par_ligne", 1, 200),
        "max_lignes": _entier(brut["max_lignes"], "max_lignes", 1, 10),
        "ecart_min_ms": _entier(brut["ecart_min_ms"], "ecart_min_ms",
                                0, 5_000),
    }
    if seuils["duree_min_ms"] > seuils["duree_max_ms"]:
        raise _refus("seuils_incoherents",
                     "duree_min_ms supérieur à duree_max_ms refusé.")
    return seuils, None


def _metriques_texte(texte: object, cue_id: str) -> tuple[int, int, int]:
    """Recalcule (caractères, lignes, max par ligne) depuis un texte borné.

    Comptage en points de code Unicode hors '\\n', texte NFC exigé pour que
    le recalcul soit exact et reproductible. Le texte n'est jamais renvoyé.
    """
    if type(texte) is not str:
        raise _refus("texte_invalide",
                     f"Cue {cue_id} : texte doit être une chaîne bornée.")
    if not texte or len(texte) > MAX_TEXTE_CARACTERES:
        raise _refus("texte_hors_bornes",
                     f"Cue {cue_id} : texte vide ou plus de "
                     f"{MAX_TEXTE_CARACTERES} caractères refusé.")
    for caractere in texte:
        if caractere == "\n":
            continue
        if caractere in _BIDI_ET_SEPARATEURS:
            raise _refus("texte_bidi_ou_separateur",
                         f"Cue {cue_id} : caractère bidi/séparateur "
                         "refusé (texte non affiché).")
        if caractere in ("\u200c", "\u200d"):
            continue  # ZWNJ/ZWJ : jonction légitime (persan, emoji), pas bidi
        categorie = unicodedata.category(caractere)
        if categorie in ("Cc", "Cf", "Cs"):
            raise _refus("texte_controle",
                         f"Cue {cue_id} : caractère de contrôle/format/"
                         "substitut refusé (texte non affiché).")
    if not unicodedata.is_normalized("NFC", texte):
        raise _refus("texte_non_nfc",
                     f"Cue {cue_id} : texte non NFC refusé, recalcul "
                     "exact impossible sans forme canonique.")
    lignes = texte.split("\n")
    if len(lignes) > MAX_LIGNES_CUE:
        raise _refus("texte_trop_de_lignes",
                     f"Cue {cue_id} : plus de {MAX_LIGNES_CUE} lignes "
                     "refusé.")
    for ligne in lignes:
        if not ligne or ligne != ligne.strip(" "):
            raise _refus("ligne_vide_ou_espaces_bords",
                         f"Cue {cue_id} : ligne vide ou espaces en bord "
                         "de ligne refusés.")
        if len(ligne) > MAX_CARACTERES_LIGNE:
            raise _refus("ligne_hors_bornes",
                         f"Cue {cue_id} : ligne de plus de "
                         f"{MAX_CARACTERES_LIGNE} caractères refusée.")
    nb_caracteres = sum(len(ligne) for ligne in lignes)
    return nb_caracteres, len(lignes), max(len(ligne) for ligne in lignes)


def _metriques(cue: dict, cue_id: str) -> tuple[int, int, int, str]:
    presentes = [c for c in _CLES_METRIQUES if c in cue]
    a_texte = "texte" in cue
    if presentes and len(presentes) != len(_CLES_METRIQUES):
        raise _refus("metriques_partielles",
                     f"Cue {cue_id} : métriques déclarées partielles "
                     "refusées (les trois ou aucune).")
    if not presentes and not a_texte:
        raise _refus("metriques_absentes",
                     f"Cue {cue_id} : fournir les métriques déclarées "
                     "(préférées) ou un texte borné pour recalcul.")
    declarees = None
    if presentes:
        nb = _entier(cue["nb_caracteres"], "nb_caracteres",
                     1, MAX_CARACTERES_CUE)
        lignes = _entier(cue["nb_lignes"], "nb_lignes", 1, MAX_LIGNES_CUE)
        max_ligne = _entier(cue["max_caracteres_ligne"],
                            "max_caracteres_ligne", 1, MAX_CARACTERES_LIGNE)
        # Cohérence arithmétique minimale d'une déclaration plausible.
        if max_ligne > nb or nb > lignes * max_ligne or nb < lignes:
            raise _refus("metriques_implausibles",
                         f"Cue {cue_id} : métriques déclarées "
                         "arithmétiquement incohérentes refusées.")
        declarees = (nb, lignes, max_ligne)
    if a_texte:
        recalculees = _metriques_texte(cue["texte"], cue_id)
        if declarees is not None and declarees != recalculees:
            raise _refus("metriques_incoherentes_avec_texte",
                         f"Cue {cue_id} : métriques déclarées différentes "
                         "du recalcul sur texte borné refusées "
                         "(texte non affiché).")
        if declarees is None:
            return (*recalculees, "texte_recalcule")
    return (*declarees, "metriques_declarees")


def _cue(brut: object, position: int) -> dict:
    contexte = f"cue n°{position + 1}"
    cue = _verifier_cles(brut, _CLES_CUE, contexte)
    for requis in ("id", "debut_ms", "fin_ms", "langue"):
        if requis not in cue:
            raise _refus("champ_requis_absent",
                         f"{contexte} : champ requis absent : {requis}.")
    cue_id = cue["id"]
    if type(cue_id) is not str or not _ID_RE.match(cue_id):
        raise _refus("identifiant_invalide",
                     f"{contexte} : identifiant opaque invalide refusé "
                     "(valeur non affichée).")
    debut = _entier(cue["debut_ms"], "debut_ms", 0, MAX_TEMPS_MS)
    fin = _entier(cue["fin_ms"], "fin_ms", 0, MAX_TEMPS_MS)
    if fin <= debut:
        raise _refus("duree_nulle_ou_negative",
                     f"Cue {cue_id} : fin_ms doit être strictement après "
                     "debut_ms.")
    langue = cue["langue"]
    if type(langue) is not str or langue not in LANGUES_FERMEES:
        raise _refus("langue_inconnue",
                     f"Cue {cue_id} : langue hors liste fermée refusée "
                     "(valeur non affichée).")
    style = cue.get("style", "standard")
    if type(style) is not str or style not in STYLES_FERMES:
        raise _refus("style_inconnu",
                     f"Cue {cue_id} : style hors liste fermée refusé "
                     "(valeur non affichée).")
    nb, lignes, max_ligne, source = _metriques(cue, cue_id)
    return {
        "id": cue_id, "debut_ms": debut, "fin_ms": fin,
        "duree_ms": fin - debut, "langue": langue, "style": style,
        "nb_caracteres": nb, "nb_lignes": lignes,
        "max_caracteres_ligne": max_ligne, "source_metriques": source,
        "position": position,
    }


def _rationnel_json(fraction: Fraction) -> dict:
    return {"numerateur": fraction.numerator,
            "denominateur": fraction.denominator}


def evaluer_qc(payload: object) -> dict:
    """Évalue le QC déclaratif. Proposition seulement, jamais appliquée.

    ``payload`` fermé : ``cues`` (liste bornée, ordonnée, sans
    chevauchement) plus exactement un de ``profil`` / ``seuils``.
    Lève :class:`RefusQc` (code nommé) au premier écart ; aucun résultat
    partiel. N'mute jamais l'entrée ; deux appels identiques donnent un
    résultat identique.
    """
    racine = _verifier_cles(payload, _CLES_PAYLOAD, "demande")
    if "cues" not in racine:
        raise _refus("champ_requis_absent", "Demande : cues absent.")
    seuils, profil = _seuils(racine)
    brut_cues = racine["cues"]
    if type(brut_cues) is not list:
        raise _refus("type_invalide", "cues doit être une liste bornée.")
    if not brut_cues:
        raise _refus("cues_vides",
                     "Liste de cues vide refusée : aucun verdict sur rien.")
    if len(brut_cues) > MAX_CUES:
        raise _refus("trop_de_cues",
                     f"Plus de {MAX_CUES} cues refusé (anti-abus).")

    cues = []
    ids_vus = set()
    precedente = None
    for position, brut in enumerate(brut_cues):
        cue = _cue(brut, position)
        if cue["id"] in ids_vus:
            raise _refus("identifiant_duplique",
                         f"Identifiant dupliqué refusé : {cue['id']}.")
        ids_vus.add(cue["id"])
        if precedente is not None:
            if cue["debut_ms"] < precedente["debut_ms"]:
                raise _refus("cues_non_monotones",
                             f"Cues non monotones refusées : "
                             f"{precedente['id']} puis {cue['id']}.")
            if cue["debut_ms"] < precedente["fin_ms"]:
                raise _refus("cues_chevauchantes",
                             f"Cues chevauchantes refusées : "
                             f"{precedente['id']} et {cue['id']}.")
        cues.append(cue)
        precedente = cue

    max_cps: Fraction = seuils["max_caracteres_par_seconde"]
    alertes = []          # (position, motif, alerte) pour tri déterministe
    compteurs = {motif: 0 for motif in _MOTIFS}
    pire = None           # (cps, cue), égalité -> première cue

    def ajouter(cue: dict, motif: str, valeur, seuil, depassement,
                autre_id: str | None = None) -> None:
        compteurs[motif] += 1
        alerte = {"motif": motif, "cue_id": cue["id"], "valeur": valeur,
                  "seuil": seuil, "depassement": depassement}
        if autre_id is not None:
            alerte["cue_precedente_id"] = autre_id
        alertes.append((cue["position"], motif, alerte))

    for i, cue in enumerate(cues):
        cps = Fraction(cue["nb_caracteres"] * 1000, cue["duree_ms"])
        if pire is None or cps > pire[0]:
            pire = (cps, cue)
        if cps > max_cps:
            ajouter(cue, "vitesse_lecture", _rationnel_json(cps),
                    _rationnel_json(max_cps),
                    _rationnel_json(cps - max_cps))
        if cue["duree_ms"] < seuils["duree_min_ms"]:
            ajouter(cue, "duree_trop_courte", cue["duree_ms"],
                    seuils["duree_min_ms"],
                    seuils["duree_min_ms"] - cue["duree_ms"])
        if cue["duree_ms"] > seuils["duree_max_ms"]:
            ajouter(cue, "duree_trop_longue", cue["duree_ms"],
                    seuils["duree_max_ms"],
                    cue["duree_ms"] - seuils["duree_max_ms"])
        if cue["max_caracteres_ligne"] > seuils["max_caracteres_par_ligne"]:
            ajouter(cue, "ligne_trop_longue", cue["max_caracteres_ligne"],
                    seuils["max_caracteres_par_ligne"],
                    cue["max_caracteres_ligne"]
                    - seuils["max_caracteres_par_ligne"])
        if cue["nb_lignes"] > seuils["max_lignes"]:
            ajouter(cue, "trop_de_lignes", cue["nb_lignes"],
                    seuils["max_lignes"],
                    cue["nb_lignes"] - seuils["max_lignes"])
        if i > 0:
            ecart = cue["debut_ms"] - cues[i - 1]["fin_ms"]
            if ecart < seuils["ecart_min_ms"]:
                ajouter(cue, "ecart_trop_court", ecart,
                        seuils["ecart_min_ms"],
                        seuils["ecart_min_ms"] - ecart,
                        autre_id=cues[i - 1]["id"])

    alertes.sort(key=lambda item: (item[0], item[1]))
    total_alertes = len(alertes)
    alertes_sortie = [alerte for _, _, alerte
                      in alertes[:MAX_ALERTES_SORTIE]]
    motifs_presents = sorted(m for m, n in compteurs.items() if n > 0)

    return {
        "verdict": ("alertes_a_relire" if total_alertes
                    else "conforme_declare"),
        "confiance_rendu": "declare_non_verifie",
        "rendu_mesure_sur_image": False,
        "proposition_seulement": True,
        "applique": False,
        "profil": profil,
        "seuils": {
            "max_caracteres_par_seconde": _rationnel_json(max_cps),
            "duree_min_ms": seuils["duree_min_ms"],
            "duree_max_ms": seuils["duree_max_ms"],
            "max_caracteres_par_ligne":
                seuils["max_caracteres_par_ligne"],
            "max_lignes": seuils["max_lignes"],
            "ecart_min_ms": seuils["ecart_min_ms"],
        },
        "resume": {
            "nb_cues": len(cues),
            "total_caracteres": sum(c["nb_caracteres"] for c in cues),
            "langues": sorted({c["langue"] for c in cues}),
            "sources_metriques": {
                source: sum(1 for c in cues
                            if c["source_metriques"] == source)
                for source in ("metriques_declarees", "texte_recalcule")
            },
            # Moyenne pondérée par la durée : total caractères / total durée.
            "vitesse_moyenne_ponderee_caracteres_par_seconde":
                _rationnel_json(Fraction(
                    sum(c["nb_caracteres"] for c in cues) * 1000,
                    sum(c["duree_ms"] for c in cues))),
            "pire_cue_vitesse": {
                "cue_id": pire[1]["id"],
                "caracteres_par_seconde": _rationnel_json(pire[0]),
                "duree_ms": pire[1]["duree_ms"],
                "nb_caracteres": pire[1]["nb_caracteres"],
            },
        },
        "compteurs_par_motif": compteurs,
        "total_alertes": total_alertes,
        "alertes": alertes_sortie,
        "alertes_tronquees": total_alertes > len(alertes_sortie),
        "recommandations_revue": [
            {"motif": motif, "action_revue": _RECOMMANDATIONS[motif],
             "necessite_approbation_humaine": True,
             "appliquee": False}
            for motif in motifs_presents
        ],
        "correction_future": "Plan exact + aperçu + approbation humaine "
                             "requis ; rien n'est réécrit, supprimé ni "
                             "appliqué par ce QC.",
    }
