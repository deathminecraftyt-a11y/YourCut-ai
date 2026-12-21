"""Contrat budget stockage projet IA — prototype logique pure.

Estimation *déclarative* du stockage d'un projet YourCut : l'hôte déclare
catégories, nombres d'éléments, tailles exactes en octets, rétentions,
budget et marge ; l'IA demande un horizon et une politique d'alerte fermés.
Le module calcule totaux exacts, part du budget (rationnel), dépassement,
projection à croissance nulle documentée et verdict calculé.

Frontières strictes :
- aucune lecture du disque, aucun chemin accepté, aucune taille mesurée
  prétendue : confiance toujours « déclaré non vérifié » ;
- aucune suppression, aucun nettoyage, aucune commande émise, aucun
  élément désigné pour suppression automatique : sortie = proposition de
  revue humaine seulement, jamais appliquée ;
- fail-closed : toute entrée hors contrat lève ``StorageBudgetRefusal``
  avec un code nommé, sans résultat partiel.
"""

from __future__ import annotations

import re
from fractions import Fraction

__all__ = [
    "CATEGORIES",
    "HORIZONS_FERMES",
    "POLITIQUES_ALERTE",
    "StorageBudgetRefusal",
    "evaluer_budget_stockage",
]

CATEGORIES = ("asset", "proxy", "rendu", "cache", "sauvegarde", "autre_declare")
HORIZONS_FERMES = {"30j": 30, "90j": 90, "180j": 180, "365j": 365}
# Seuils d'alerte exacts, en fraction du budget utile (budget - marge).
POLITIQUES_ALERTE = {
    "strict": Fraction(7, 10),
    "standard": Fraction(17, 20),
    "depasse_uniquement": Fraction(1, 1),
}

MAX_OCTETS = 2**63 - 1  # borne dure : tout total au-delà est refusé
MAX_ENTREES = 2_000
MAX_NOMBRE_PAR_ENTREE = 10_000_000
MAX_RETENTION_JOURS = 36_500  # 100 ans déclarés au plus
MAX_HORIZON_JOURS = 3_650  # 10 ans au plus en horizon exact
MAX_AVERTISSEMENTS = 50
MAX_RECOMMANDATIONS = 20

_CHAMPS_HOTE = {"budget_total_octets", "marge_securite_octets", "elements"}
_CHAMPS_ELEMENT = {
    "id",
    "categorie",
    "nombre_elements",
    "taille_unitaire_octets",
    "retention_jours",
}
_CHAMPS_DEMANDE = {"horizon", "horizon_jours", "politique_alerte"}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# Jetons d'action interdite recherchés dans les clés et les valeurs
# énumérées (jamais dans les identifiants, déjà contraints par _ID_RE).
_JETONS_INTERDITS = (
    "suppr",
    "nettoy",
    "delete",
    "clean",
    "purge",
    "efface",
    "remove",
    "unlink",
    "rmdir",
)


class StorageBudgetRefusal(ValueError):
    """Refus nommé, fail-closed : aucun résultat partiel n'est produit."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def _refus(code: str, message: str) -> StorageBudgetRefusal:
    return StorageBudgetRefusal(code, message)


def _verifier_cles(obj: object, champs: set[str], contexte: str) -> dict:
    if type(obj) is not dict:
        raise _refus("TYPE_INVALIDE", f"{contexte} doit être un objet (dict exact)")
    for cle in obj:
        if type(cle) is not str:
            raise _refus("CLE_INVALIDE", f"clé non textuelle dans {contexte}")
        bas = cle.lower()
        if any(jeton in bas for jeton in _JETONS_INTERDITS):
            raise _refus(
                "ACTION_INTERDITE",
                f"champ d'action de suppression/nettoyage interdit : {cle!r}",
            )
        if "/" in cle or "\\" in cle or ".." in cle:
            raise _refus("CHEMIN_INTERDIT", f"clé ressemblant à un chemin : {cle!r}")
    inconnus = set(obj) - champs
    if inconnus:
        raise _refus(
            "CHAMP_INCONNU",
            f"champs inconnus dans {contexte} : {sorted(inconnus)}",
        )
    return obj


def _entier_strict(valeur: object, champ: str) -> int:
    # type() exact : bool (sous-classe de int), float, str numérique,
    # IntEnum et None sont tous refusés.
    if type(valeur) is not int:
        raise _refus(
            "ENTIER_STRICT_REQUIS",
            f"{champ} doit être un entier strict, reçu {type(valeur).__name__}",
        )
    return valeur


def _chaine_enumeree(valeur: object, champ: str) -> str:
    if type(valeur) is not str:
        raise _refus("TYPE_INVALIDE", f"{champ} doit être une chaîne fermée")
    if "/" in valeur or "\\" in valeur or ".." in valeur or "~" in valeur:
        raise _refus("CHEMIN_INTERDIT", f"chemin interdit dans {champ}")
    if any(jeton in valeur.lower() for jeton in _JETONS_INTERDITS):
        raise _refus(
            "ACTION_INTERDITE",
            f"action de suppression/nettoyage interdite dans {champ}",
        )
    return valeur


def _rationnel(numerateur: int, denominateur: int) -> str:
    frac = Fraction(numerateur, denominateur)
    return f"{frac.numerator}/{frac.denominator}"


def _borner(elements: list, maximum: int) -> tuple[list, int, bool]:
    """Tronque en signalant : (liste bornée, total réel, tronqué ?)."""
    total = len(elements)
    return elements[:maximum], total, total > maximum


def evaluer_budget_stockage(hote: object, demande: object) -> dict:
    """Évalue le budget stockage déclaré. Ne mute ni ``hote`` ni ``demande``.

    Lève ``StorageBudgetRefusal`` (code nommé) sur toute entrée hors
    contrat ; sinon retourne une estimation déclarée, proposition
    seulement, sans aucune action appliquée.
    """
    hote = _verifier_cles(hote, _CHAMPS_HOTE, "hôte")
    demande = _verifier_cles(demande, _CHAMPS_DEMANDE, "demande")

    for champ in ("budget_total_octets", "marge_securite_octets", "elements"):
        if champ not in hote:
            raise _refus("CHAMP_MANQUANT", f"champ hôte manquant : {champ}")
    if "politique_alerte" not in demande:
        raise _refus("CHAMP_MANQUANT", "champ demande manquant : politique_alerte")
    if ("horizon" in demande) == ("horizon_jours" in demande):
        raise _refus(
            "HORIZON_AMBIGU",
            "exactement un de horizon (fermé) ou horizon_jours (exact borné)",
        )

    budget = _entier_strict(hote["budget_total_octets"], "budget_total_octets")
    marge = _entier_strict(hote["marge_securite_octets"], "marge_securite_octets")
    if budget <= 0:
        raise _refus("BUDGET_NON_POSITIF", "le budget total doit être > 0 octet")
    if budget > MAX_OCTETS:
        raise _refus("DEPASSEMENT_ARITHMETIQUE", "budget au-delà de la borne dure")
    if marge < 0:
        raise _refus("TAILLE_NEGATIVE", "la marge de sécurité ne peut être négative")
    if marge > budget:
        raise _refus(
            "MARGE_SUPERIEURE_BUDGET",
            "la marge de sécurité dépasse le budget total déclaré",
        )
    budget_utile = budget - marge

    politique = _chaine_enumeree(demande["politique_alerte"], "politique_alerte")
    if politique not in POLITIQUES_ALERTE:
        raise _refus("POLITIQUE_INCONNUE", f"politique d'alerte inconnue : {politique!r}")
    seuil = POLITIQUES_ALERTE[politique]

    if "horizon" in demande:
        horizon_nom = _chaine_enumeree(demande["horizon"], "horizon")
        if horizon_nom not in HORIZONS_FERMES:
            raise _refus("HORIZON_INCONNU", f"horizon fermé inconnu : {horizon_nom!r}")
        horizon_jours = HORIZONS_FERMES[horizon_nom]
    else:
        horizon_jours = _entier_strict(demande["horizon_jours"], "horizon_jours")
        if horizon_jours < 0 or horizon_jours > MAX_HORIZON_JOURS:
            raise _refus(
                "HORIZON_HORS_BORNES",
                f"horizon_jours doit être entre 0 et {MAX_HORIZON_JOURS}",
            )

    elements = hote["elements"]
    if type(elements) is not list:
        raise _refus("TYPE_INVALIDE", "elements doit être une liste exacte")
    if len(elements) > MAX_ENTREES:
        raise _refus(
            "TROP_ENTREES",
            f"{len(elements)} entrées déclarées, maximum {MAX_ENTREES}",
        )

    par_categorie = {
        cat: {"nombre_elements": 0, "taille_octets": 0, "entrees": 0}
        for cat in CATEGORIES
    }
    ids_vus: set[str] = set()
    total_octets = 0
    total_nombre = 0
    echus_octets = 0
    echus_nombre = 0
    echus_par_categorie = {cat: 0 for cat in CATEGORIES}
    zero_par_categorie = {cat: 0 for cat in CATEGORIES}

    for entree in elements:
        entree = _verifier_cles(entree, _CHAMPS_ELEMENT, "élément")
        manquants = _CHAMPS_ELEMENT - set(entree)
        if manquants:
            raise _refus(
                "CHAMP_MANQUANT", f"champs élément manquants : {sorted(manquants)}"
            )
        identifiant = entree["id"]
        if type(identifiant) is not str:
            raise _refus("TYPE_INVALIDE", "id doit être une chaîne")
        if "/" in identifiant or "\\" in identifiant or ".." in identifiant:
            raise _refus("CHEMIN_INTERDIT", "un identifiant ne peut être un chemin")
        if not _ID_RE.match(identifiant):
            raise _refus("IDENTIFIANT_INVALIDE", f"id hors format fermé : {identifiant!r}")
        if identifiant in ids_vus:
            raise _refus("IDENTIFIANT_DUPLIQUE", f"id dupliqué : {identifiant!r}")
        ids_vus.add(identifiant)

        categorie = _chaine_enumeree(entree["categorie"], "categorie")
        if categorie not in CATEGORIES:
            raise _refus("CATEGORIE_INCONNUE", f"catégorie inconnue : {categorie!r}")

        nombre = _entier_strict(entree["nombre_elements"], "nombre_elements")
        taille_unitaire = _entier_strict(
            entree["taille_unitaire_octets"], "taille_unitaire_octets"
        )
        retention = _entier_strict(entree["retention_jours"], "retention_jours")
        if nombre < 1:
            raise _refus(
                "NOMBRE_NON_POSITIF", "nombre_elements doit être >= 1 par entrée"
            )
        if nombre > MAX_NOMBRE_PAR_ENTREE:
            raise _refus(
                "NOMBRE_HORS_BORNES",
                f"nombre_elements au-delà de {MAX_NOMBRE_PAR_ENTREE}",
            )
        if taille_unitaire < 0:
            raise _refus("TAILLE_NEGATIVE", "taille_unitaire_octets négative")
        if taille_unitaire > MAX_OCTETS:
            raise _refus(
                "DEPASSEMENT_ARITHMETIQUE", "taille unitaire au-delà de la borne dure"
            )
        if retention < 0 or retention > MAX_RETENTION_JOURS:
            raise _refus(
                "RETENTION_HORS_BORNES",
                f"retention_jours doit être entre 0 et {MAX_RETENTION_JOURS}",
            )

        taille_entree = nombre * taille_unitaire  # exact, bornes déjà vérifiées
        if taille_entree > MAX_OCTETS or total_octets + taille_entree > MAX_OCTETS:
            raise _refus(
                "DEPASSEMENT_ARITHMETIQUE",
                "total projet déclaré au-delà de la borne dure",
            )
        total_octets += taille_entree
        total_nombre += nombre
        agg = par_categorie[categorie]
        agg["nombre_elements"] += nombre
        agg["taille_octets"] += taille_entree
        agg["entrees"] += 1
        if taille_unitaire == 0:
            zero_par_categorie[categorie] += nombre
        if retention <= horizon_jours:
            echus_octets += taille_entree
            echus_nombre += nombre
            echus_par_categorie[categorie] += taille_entree

    depassement_budget = max(0, total_octets - budget)
    depassement_utile = max(0, total_octets - budget_utile)
    seuil_atteint = (
        budget_utile > 0
        and total_octets * seuil.denominator >= seuil.numerator * budget_utile
    )
    if depassement_budget > 0:
        verdict = "depasse_budget_declare"
    elif depassement_utile > 0:
        verdict = "depasse_budget_utile_declare"
    elif seuil_atteint:
        verdict = "alerte_seuil_declare"
    else:
        # Jamais « safe » : seulement « dans le budget déclaré », non vérifié.
        verdict = "dans_budget_declare_non_verifie"

    avertissements: list[dict] = []

    def avertir(code: str, categorie: str | None = None) -> None:
        item: dict = {"code": code}
        if categorie is not None:
            item["categorie"] = categorie
        avertissements.append(item)

    if not elements:
        avertir("AUCUN_ELEMENT_DECLARE")
    if marge == 0:
        avertir("MARGE_NULLE")
    if budget_utile == 0:
        avertir("BUDGET_UTILE_NUL")
    if depassement_budget > 0:
        avertir("DEPASSEMENT_BUDGET")
    elif depassement_utile > 0:
        avertir("DEPASSEMENT_BUDGET_UTILE")
    elif seuil_atteint:
        avertir("SEUIL_ALERTE_ATTEINT")
    if par_categorie["sauvegarde"]["entrees"] == 0:
        avertir("AUCUNE_SAUVEGARDE_DECLAREE")
    if par_categorie["autre_declare"]["entrees"] > 0:
        avertir("CATEGORIE_AUTRE_DECLAREE_PRESENTE", "autre_declare")
    for cat in CATEGORIES:
        if zero_par_categorie[cat] > 0:
            avertir("TAILLE_ZERO_DECLAREE", cat)
        if echus_par_categorie[cat] > 0:
            avertir("RETENTION_ECHUE_AVANT_HORIZON", cat)
        if total_octets > 0 and par_categorie[cat]["taille_octets"] * 2 >= total_octets:
            avertir("CATEGORIE_DOMINANTE", cat)
    avertissements.sort(key=lambda a: (a["code"], a.get("categorie", "")))
    avertissements_bornes, avertissements_total, avertissements_tronques = _borner(
        avertissements, MAX_AVERTISSEMENTS
    )

    recommandations: list[str] = []
    if depassement_budget > 0:
        recommandations.append(
            "Revue humaine : le total déclaré dépasse le budget de "
            f"{depassement_budget} octets ; confirmer budget et tailles déclarées."
        )
    elif depassement_utile > 0:
        recommandations.append(
            "Revue humaine : le total déclaré entame la marge de sécurité de "
            f"{depassement_utile} octets ; confirmer marge et tailles déclarées."
        )
    elif seuil_atteint:
        recommandations.append(
            "Revue humaine : seuil d'alerte déclaré atteint ; "
            "confirmer budget et tailles déclarées."
        )
    categories_triees = sorted(
        CATEGORIES,
        key=lambda c: (-par_categorie[c]["taille_octets"], c),
    )
    for cat in categories_triees:
        if par_categorie[cat]["taille_octets"] > 0:
            recommandations.append(
                f"Revue humaine : vérifier les tailles déclarées de la "
                f"catégorie {cat} ({par_categorie[cat]['taille_octets']} octets)."
            )
    if echus_octets > 0:
        recommandations.append(
            "Revue humaine : "
            f"{echus_octets} octets ont une rétention déclarée échue à "
            "l'horizon ; décider humainement de leur sort (rien n'est "
            "soustrait ni appliqué ici)."
        )
    if par_categorie["sauvegarde"]["entrees"] == 0:
        recommandations.append(
            "Revue humaine : aucune sauvegarde déclarée ; confirmer "
            "si c'est intentionnel."
        )
    recommandations_bornees, recommandations_total, recommandations_tronquees = _borner(
        recommandations, MAX_RECOMMANDATIONS
    )

    return {
        "statut": "estimation_declaree",
        "confiance": "declare_non_verifie",
        "proposition_seulement": True,
        "aucune_action_appliquee": True,
        "categories": {
            cat: {
                "nombre_elements": par_categorie[cat]["nombre_elements"],
                "taille_octets": par_categorie[cat]["taille_octets"],
                "part_budget_rationnel": _rationnel(
                    par_categorie[cat]["taille_octets"], budget
                ),
            }
            for cat in CATEGORIES
        },
        "nombre_elements_total": total_nombre,
        "total_projet_octets": total_octets,
        "budget_total_octets": budget,
        "marge_securite_octets": marge,
        "budget_utile_octets": budget_utile,
        "solde_budget_octets": budget - total_octets,
        "depassement_budget_octets": depassement_budget,
        "depassement_budget_utile_octets": depassement_utile,
        "part_budget_rationnel": _rationnel(total_octets, budget),
        "horizon_jours": horizon_jours,
        "politique_alerte": politique,
        "seuil_alerte_rationnel": _rationnel(seuil.numerator, seuil.denominator),
        "projection": {
            "hypothese": "aucune_croissance_inventee_total_constant",
            "taille_projetee_octets": total_octets,
            "octets_retention_echue_a_horizon": echus_octets,
            "nombre_elements_retention_echue_a_horizon": echus_nombre,
            "note": (
                "les octets à rétention échue ne sont pas soustraits : "
                "aucune suppression ni aucun nettoyage n'est supposé"
            ),
        },
        "verdict": verdict,
        "avertissements": avertissements_bornes,
        "avertissements_total": avertissements_total,
        "avertissements_tronques": avertissements_tronques,
        "recommandations_revue_humaine": recommandations_bornees,
        "recommandations_total": recommandations_total,
        "recommandations_tronquees": recommandations_tronquees,
    }
