"""Compteur pur du cœur V2 « 72 outils » — simulation, aucun enregistrement.

Formule canonique (``docs/catalogue/plan-synthese-v3.md`` §3.1-3.2,
définition proposée, arbitrage encore à valider) :

    cœur 72 = base 38 + A–D 12 + E 19 + normalisation 1 + H 2

- A–D 12 = A 2 + B 5 + C 3 + D 2 ;
- E 19 = export/rendu/jobs 9 + publication 7 + QA 3 ;
- hors cœur, jamais absorbés dans les 72 : I (≤ 4), K (≤ 2),
  collaboration (0 en ``ui_only``, ou 13 en groupe opt-in P1-9 = B),
  système/intégration (≤ 2 : ``system_encoder_list``,
  ``integration_account_list``). Total local = 72 + hors-cœur,
  plafond dur 120 inchangé.

Refus (fail-closed, aucune exception sur entrée illisible) :
somme ≠ total annoncé, composition déviante même si la somme tombe
juste (38+13+19+1+1 = 72 est refusé : ce n'est pas la formule),
sous-décomposition A–D/E incohérente, hors-cœur au-delà de son cap ou
déclaré dans le cœur, booléen/flottant/négatif/chaîne à la place d'un
entier, clé inconnue (typo), formule textuelle avec autre chose que
des entiers, ``+`` et un seul ``=`` (pas d'``eval``, pas de ``≈``/``≤``/
parenthèses/multiplication : une approximation n'est pas un compteur).

Prototype de logique pure : aucune E/S, aucun JSON lu/écrit, aucun
outil enregistré, aucun branchement registre/MCP, aucun commit.
L'appelant fournit des nombres déjà lus ; ce module ne mesure pas
``tools/list`` et ne prouve pas que 38/12/19/1/2 existent réellement.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

__all__ = [
    "COEUR_CANONIQUE", "DETAIL_AD", "DETAIL_E", "HORS_CAPS",
    "PLAFOND_DUR", "TOTAL_COEUR", "Issue", "RapportCompteur",
    "evaluer", "evaluer_formule_texte", "compter_noms",
    "formule_canonique",
]

# Composition exacte du cœur : la somme seule ne suffit pas.
COEUR_CANONIQUE = {
    "base": 38,          # existants gelés, à re-mesurer sur tools/list
    "ad": 12,            # vagues A–D
    "e": 19,             # export 9 + publication 7 + QA 3
    "normalisation": 1,  # candidat borné, si outil nouveau
    "h": 2,              # captions_generate + candidat voice_synthesize
}
DETAIL_AD = {"a": 2, "b": 5, "c": 3, "d": 2}
DETAIL_E = {"export": 9, "publication": 7, "qa": 3}
TOTAL_COEUR = 72
assert sum(COEUR_CANONIQUE.values()) == TOTAL_COEUR
assert sum(DETAIL_AD.values()) == COEUR_CANONIQUE["ad"]
assert sum(DETAIL_E.values()) == COEUR_CANONIQUE["e"]

# Hors cœur : caps du plan §3.1. Collaboration n'admet que 0 (ui_only,
# P1-9 = A) ou 13 (groupe opt-in, P1-9 = B) : un 5 « partiel » n'existe
# dans aucune définition, il est refusé plutôt qu'arrondi.
HORS_CAPS = {"i": 4, "k": 2, "collab": 13, "systeme": 2}
COLLAB_ADMIS = (0, 13)
PLAFOND_DUR = 120

_CLES = frozenset(COEUR_CANONIQUE) | frozenset(HORS_CAPS) | {
    "total_annonce", "detail_ad", "detail_e"}
# Vagues qui ne peuvent jamais être comptées dans le cœur (par nom).
_VAGUES_HORS = {"i", "k", "collab", "collaboration", "systeme",
                "système", "integration", "intégration", "f", "j"}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    champ: str = ""


@dataclass(frozen=True)
class RapportCompteur:
    ok: bool
    coeur: int = 0
    hors_coeur: int = 0
    total_local: int = 0
    composantes: dict = field(default_factory=dict)
    erreurs: tuple = ()

    @property
    def codes(self):
        return tuple(e.code for e in self.erreurs)


def formule_canonique(hors=None):
    """Dict canonique prêt pour :func:`evaluer` (copie, jamais partagée)."""
    formule = dict(COEUR_CANONIQUE, total_annonce=TOTAL_COEUR,
                   detail_ad=dict(DETAIL_AD), detail_e=dict(DETAIL_E))
    if hors:
        formule.update(hors)
    return formule


def _entier(valeur):
    """Entier strict : ``bool`` et ``38.0`` sont refusés, pas convertis."""
    return isinstance(valeur, int) and not isinstance(valeur, bool)


def evaluer(formule):
    """Juge une formule dict. Ne lève jamais, ne mute jamais l'entrée.

    Clés cœur requises : ``base, ad, e, normalisation, h`` (exactement
    38/12/19/1/2). Optionnelles : ``i, k, collab, systeme`` (défaut 0,
    caps ci-dessus), ``total_annonce`` (doit égaler le cœur calculé),
    ``detail_ad`` / ``detail_e`` (sous-décompositions exactes).
    """
    erreurs = []

    def err(code, message, champ=""):
        erreurs.append(Issue(code, message, champ))

    if not isinstance(formule, dict):
        err("formule_illisible",
            f"dict attendu, reçu {type(formule).__name__}")
        return RapportCompteur(False, erreurs=tuple(erreurs))
    formule = copy.deepcopy(formule)

    for cle in formule:
        if cle not in _CLES:
            err("cle_inconnue", f"clé inconnue ou typo : {cle!r}", str(cle))

    valeurs = {}
    for cle, attendu in COEUR_CANONIQUE.items():
        if cle not in formule:
            err("composante_manquante", f"{cle} absent de la formule", cle)
            continue
        valeur = formule[cle]
        if not _entier(valeur):
            err("valeur_non_entiere",
                f"{cle}={valeur!r} : entier strict requis", cle)
            continue
        valeurs[cle] = valeur
        if valeur != attendu:
            err("composante_coeur_deviante",
                f"{cle}={valeur}, canonique {attendu} : même si la somme "
                f"fait 72, ce n'est pas la formule 38+12+19+1+2", cle)

    hors = {}
    for cle, cap in HORS_CAPS.items():
        valeur = formule.get(cle, 0)
        if not _entier(valeur):
            err("valeur_non_entiere",
                f"{cle}={valeur!r} : entier strict requis", cle)
            continue
        hors[cle] = valeur
        if valeur < 0 or valeur > cap:
            err("hors_coeur_hors_cap",
                f"{cle}={valeur} hors de [0, {cap}]", cle)
        elif cle == "collab" and valeur not in COLLAB_ADMIS:
            err("collab_partielle",
                f"collab={valeur} : seuls 0 (ui_only) ou 13 (opt-in "
                f"P1-9=B) existent", cle)

    for cle, detail_canon, total_cle in (
            ("detail_ad", DETAIL_AD, "ad"), ("detail_e", DETAIL_E, "e")):
        if cle not in formule:
            continue
        detail = formule[cle]
        if not isinstance(detail, dict):
            err("detail_illisible", f"{cle} : dict attendu", cle)
            continue
        for sous in detail:
            if sous not in detail_canon:
                err("cle_inconnue", f"{cle}.{sous} inconnu", cle)
        somme = 0
        lisible = True
        for sous, attendu in detail_canon.items():
            if sous not in detail:
                err("composante_manquante", f"{cle}.{sous} absent", cle)
                lisible = False
            elif not _entier(detail[sous]):
                err("valeur_non_entiere",
                    f"{cle}.{sous}={detail[sous]!r}", cle)
                lisible = False
            else:
                somme += detail[sous]
                if detail[sous] != attendu:
                    err("detail_deviant",
                        f"{cle}.{sous}={detail[sous]}, canonique {attendu} "
                        f"(ex. B=4 si lut_probe retiré => cœur 71, pas 72)",
                        cle)
        if lisible and total_cle in valeurs and somme != valeurs[total_cle]:
            err("detail_incoherent",
                f"{cle} somme {somme} != {total_cle}={valeurs[total_cle]}",
                cle)

    coeur = sum(valeurs.values()) if len(valeurs) == len(COEUR_CANONIQUE) else 0
    hors_total = sum(hors.values()) if len(hors) == len(HORS_CAPS) else 0

    if "total_annonce" in formule:
        annonce = formule["total_annonce"]
        if not _entier(annonce):
            err("valeur_non_entiere",
                f"total_annonce={annonce!r} : entier strict requis",
                "total_annonce")
        elif coeur and annonce != coeur:
            err("somme_incoherente",
                f"total annoncé {annonce} != cœur calculé {coeur} "
                f"(le hors-cœur ne s'ajoute pas au cœur annoncé)",
                "total_annonce")

    total_local = coeur + hors_total
    if total_local > PLAFOND_DUR:
        err("plafond_depasse",
            f"total local {total_local} > plafond dur {PLAFOND_DUR}")

    composantes = dict(valeurs)
    composantes.update({f"hors_{k}": v for k, v in hors.items()})
    return RapportCompteur(
        ok=not erreurs, coeur=coeur, hors_coeur=hors_total,
        total_local=total_local, composantes=composantes,
        erreurs=tuple(erreurs))


def evaluer_formule_texte(texte):
    """Juge ``"72=38+12+19+1+2"`` ou ``"38+12+19+1+2=72"`` (ordre canonique).

    Tout le reste est refusé sans ``eval`` : ``≈``, ``≤``, parenthèses,
    ``*``, décimales, négatifs, termes permutés (sans étiquettes, l'ordre
    porte le sens), hors-cœur glissé dans la somme du cœur.
    """
    erreurs = []

    def refus(code, message):
        return RapportCompteur(False, erreurs=(Issue(code, message),))

    if not isinstance(texte, str) or not texte.strip():
        return refus("formule_illisible", "chaîne non vide attendue")
    compact = texte.replace(" ", "").replace("\t", "")
    if compact.count("=") != 1:
        return refus("formule_illisible",
                     "exactement un « = » requis (pas de ≈/≤/chaîne)")
    gauche, droite = compact.split("=")
    # Le côté somme contient des « + », l'autre est le total seul.
    if "+" in gauche and "+" not in droite:
        somme_txt, total_txt = gauche, droite
    elif "+" in droite and "+" not in gauche:
        somme_txt, total_txt = droite, gauche
    else:
        return refus("formule_illisible",
                     "un côté somme « a+b+… », un côté total seul")
    termes_txt = somme_txt.split("+")
    # Longueur bornée avant int() : un terme de 5000 chiffres lève
    # ValueError (limite anti-DoS de CPython), zéro de tête refusé.
    def _terme_valide(t):
        return t.isascii() and t.isdigit() and len(t) <= 3 \
            and (t == "0" or not t.startswith("0"))
    if any(not _terme_valide(t) for t in termes_txt) \
            or not _terme_valide(total_txt):
        return refus("formule_illisible",
                     "entiers décimaux seuls (≤ 3 chiffres, sans zéro "
                     "de tête) : pas de signe, décimale, parenthèse ni "
                     "opérateur autre que +")
    termes = [int(t) for t in termes_txt]
    total = int(total_txt)
    if sum(termes) != total:
        return refus("somme_incoherente",
                     f"{'+'.join(map(str, termes))} = {sum(termes)}, "
                     f"pas {total}")
    canon = [COEUR_CANONIQUE[c] for c in
             ("base", "ad", "e", "normalisation", "h")]
    if termes != canon:
        return refus("composition_deviante",
                     f"termes {termes} != canonique {canon} "
                     f"(38+12+19+1+2, dans cet ordre) : somme juste "
                     f"ne suffit pas, hors-cœur inclus refusé")
    return evaluer(dict(zip(
        ("base", "ad", "e", "normalisation", "h"), termes),
        total_annonce=total))


def compter_noms(entrees):
    """Compte des noms étiquetés ``{nom: zone}`` ou ``[(nom, zone), …]``.

    Zones : ``coeur`` / ``hors``. Un nom de vague I/K/collab/système/F/J
    étiqueté ``coeur`` est refusé (``hors_coeur_dans_coeur``), un même
    nom dans les deux zones est un double compte refusé, une zone
    inconnue est refusée. Ne vérifie pas que le cœur fait 72 noms :
    c'est un compteur d'étiquettes, pas une mesure du registre.
    """
    erreurs = []
    paires = []
    if isinstance(entrees, dict):
        paires = list(entrees.items())
    elif isinstance(entrees, (list, tuple)):
        for entree in entrees:
            if isinstance(entree, (list, tuple)) and len(entree) == 2:
                paires.append(tuple(entree))
            else:
                erreurs.append(Issue("entree_illisible",
                                     f"paire (nom, zone) attendue : "
                                     f"{entree!r}"))
    else:
        erreurs.append(Issue("entree_illisible",
                             "dict ou liste de paires attendu"))

    zones_par_nom = {}
    for nom, zone in paires:
        if not isinstance(nom, str) or not nom.strip() \
                or not isinstance(zone, str):
            erreurs.append(Issue("entree_illisible",
                                 f"nom/zone illisibles : {nom!r}/{zone!r}"))
            continue
        nom_n = nom.strip().lower().removeprefix("yourcut.")
        zone_n = zone.strip().lower()
        # Zone peut porter la vague : "coeur:e", "hors:i", "coeur" seul.
        base_zone, _, vague = zone_n.partition(":")
        if base_zone not in ("coeur", "cœur", "hors"):
            erreurs.append(Issue("zone_inconnue",
                                 f"{nom} : zone {zone!r} inconnue", nom_n))
            continue
        if base_zone in ("coeur", "cœur") and vague in _VAGUES_HORS:
            erreurs.append(Issue(
                "hors_coeur_dans_coeur",
                f"{nom} vague {vague} compté dans le cœur : I/K/collab/"
                f"système/F/J sont hors cœur", nom_n))
        if base_zone in zones_par_nom.get(nom_n, set()):
            erreurs.append(Issue(
                "double_compte",
                f"{nom_n} listé deux fois dans la même zone", nom_n))
        zones_par_nom.setdefault(nom_n, set()).add(base_zone)

    for nom_n, zones in sorted(zones_par_nom.items()):
        if len(zones) > 1:
            erreurs.append(Issue(
                "double_compte",
                f"{nom_n} compté cœur ET hors cœur", nom_n))

    coeur = sum(1 for z in zones_par_nom.values()
                if z & {"coeur", "cœur"})
    hors = sum(1 for z in zones_par_nom.values() if "hors" in z)
    return RapportCompteur(
        ok=not erreurs, coeur=coeur, hors_coeur=hors,
        total_local=coeur + hors, erreurs=tuple(erreurs))
