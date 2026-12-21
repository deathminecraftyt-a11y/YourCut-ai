"""Validateur fail-closed du catalogue 1320 — logique pure, aucune E/S.

Prototype selon ``docs/catalogue/plan-build-matrix.md`` (étapes 0 et 2) :
il ne lit ni n'écrit aucun fichier, ne touche ni ``build_matrix.py`` ni les
rapports. L'appelant fournit le contenu brut (texte JSON) des fichiers
``agents/agent-*.json`` et de ``slices-150.json`` ; le validateur collecte
**toutes** les erreurs au lieu d'écraser un doublon, de coercer un id ou
d'ingérer un fichier à moitié. ``rapport.ok`` est faux dès la première
erreur (fail-closed) ; ``exiger_valide`` lève alors
:class:`ValidationCatalogueError`.

Contrat gelé (plan §0) :
- inventaire : exactement ``nb_agents_attendu`` fichiers (150 par défaut),
  noms canoniques ``agent-NNN.json`` paddés sur 3 chiffres — tout nom non
  paddé ou non conforme est signalé en erreur, jamais toléré en silence ;
- ids : ``int`` strict (``type(x) is int`` : bool, float et str rejetés,
  aucune coercition), uniques globalement avec provenance de chaque
  occurrence, exactement ``id_min..id_max`` (1..1320 par défaut) ;
- statuts : vocabulaire fermé de 5 valeurs ; ``en_attente_agent`` est
  réservé au générateur et interdit dans les JSON ;
- lignes : exactement les 8 champs connus, textes ``str`` non vides et
  sans espaces de bord, ``created_files`` liste de ``str`` non vides
  (liste vide acceptée : 2 lignes réelles) ;
- ``name``/``domain`` d'une ligne égaux à ceux des tranches, et ids d'un
  fichier exactement égaux à la tranche de l'agent de son nom ;
- JSON strict : clés dupliquées et BOM rejetés, forme unique = liste
  (``{"features": …}`` / ``{"entries": …}`` sont des erreurs explicites).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Mapping, Optional

STATUTS_AUTORISES = frozenset(
    {
        "disponible_prouvee_ia",
        "codee_non_prouvee",
        "a_creer",
        "moteur_separe",
        "materiel_cloud_licence",
    }
)
STATUT_RESERVE_GENERATEUR = "en_attente_agent"

CHAMPS_LIGNE = frozenset(
    {
        "id",
        "name",
        "domain",
        "status",
        "evidence",
        "ai_tool",
        "next_action",
        "created_files",
    }
)
CHAMPS_TEXTE = ("name", "domain", "status", "evidence", "ai_tool", "next_action")
CHAMPS_FEATURE = frozenset({"id", "name", "domain"})

_NOM_CANONIQUE = re.compile(r"^agent-(\d{3})\.json$")
_NOM_AGENT = re.compile(r"^agent-(\d+)\.json$")
_DOMAINE = re.compile(r"^\d+\. \S")
_ECHEC_PARSING = object()  # distinct du JSON null, qui est une forme invalide


@dataclass(frozen=True)
class ErreurValidation:
    """Une erreur nommée : code stable, fichier/id/champ, provenance."""

    code: str
    message: str
    fichier: Optional[str] = None
    agent: Optional[int] = None
    identifiant: Optional[int] = None
    champ: Optional[str] = None
    provenance: tuple = ()

    def vers_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "fichier": self.fichier,
            "agent": self.agent,
            "id": self.identifiant,
            "champ": self.champ,
            "provenance": list(self.provenance),
        }


@dataclass(frozen=True)
class RapportValidation:
    erreurs: tuple = ()
    nb_fichiers: int = 0
    nb_agents_tranches: int = 0
    nb_lignes: int = 0
    statuts: Mapping = field(default_factory=dict)
    ids_manquants: tuple = ()
    ids_en_trop: tuple = ()
    doublons: Mapping = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Fail-closed : la moindre erreur rend le catalogue invalide."""
        return not self.erreurs

    def erreurs_par_code(self, code: str) -> tuple:
        return tuple(e for e in self.erreurs if e.code == code)

    def resume(self) -> dict:
        return {
            "ok": self.ok,
            "nb_fichiers": self.nb_fichiers,
            "nb_agents_tranches": self.nb_agents_tranches,
            "nb_lignes": self.nb_lignes,
            "statuts": dict(sorted(self.statuts.items())),
            "ids_manquants": list(self.ids_manquants),
            "ids_en_trop": list(self.ids_en_trop),
            "doublons": {str(k): list(v) for k, v in sorted(self.doublons.items())},
            "erreurs": [e.vers_dict() for e in self.erreurs],
        }

    def exiger_valide(self) -> "RapportValidation":
        if not self.ok:
            raise ValidationCatalogueError(self)
        return self


class ValidationCatalogueError(ValueError):
    """Levée par ``exiger_valide`` ; porte le rapport complet."""

    def __init__(self, rapport: RapportValidation):
        self.rapport = rapport
        codes = Counter(e.code for e in rapport.erreurs)
        detail = ", ".join(f"{c}×{n}" for c, n in sorted(codes.items()))
        super().__init__(
            f"catalogue invalide (fail-closed) : "
            f"{len(rapport.erreurs)} erreur(s) — {detail}"
        )


def _est_int_strict(valeur) -> bool:
    return type(valeur) is int  # rejette bool, float, str : aucune coercition


def _parser_json_strict(texte, fichier, erreurs):
    """Parse ou ajoute une erreur nommée et renvoie ``_ECHEC_PARSING``."""
    if not isinstance(texte, str):
        erreurs.append(
            ErreurValidation(
                "contenu_non_texte",
                f"contenu attendu en texte JSON (str), reçu {type(texte).__name__}",
                fichier=fichier,
            )
        )
        return _ECHEC_PARSING
    if texte.startswith("\ufeff"):
        erreurs.append(
            ErreurValidation(
                "bom_interdit",
                "BOM UTF-8 en tête de fichier : rejeté (décision plan §2.10)",
                fichier=fichier,
            )
        )
        return _ECHEC_PARSING
    cles_dupliquees = []

    def _hook(paires):
        objet = {}
        for cle, valeur in paires:
            if cle in objet:
                cles_dupliquees.append(cle)
            objet[cle] = valeur
        return objet

    def _constante(nom):
        raise ValueError(f"constante JSON interdite : {nom}")

    try:
        donnees = json.loads(
            texte, object_pairs_hook=_hook, parse_constant=_constante
        )
    except (json.JSONDecodeError, ValueError) as exc:
        erreurs.append(
            ErreurValidation(
                "json_invalide", f"JSON illisible : {exc}", fichier=fichier
            )
        )
        return _ECHEC_PARSING
    if cles_dupliquees:
        for cle in sorted(set(cles_dupliquees)):
            erreurs.append(
                ErreurValidation(
                    "cle_json_dupliquee",
                    f"clé JSON dupliquée {cle!r} : la dernière valeur "
                    "écraserait la première en silence",
                    fichier=fichier,
                    champ=cle,
                )
            )
        return _ECHEC_PARSING
    return donnees


def _valider_texte(valeur, *, fichier, agent, identifiant, champ, erreurs):
    """Texte strict : str, non vide, sans espaces de bord. Renvoie bool."""
    base = dict(fichier=fichier, agent=agent, identifiant=identifiant, champ=champ)
    if not isinstance(valeur, str):
        erreurs.append(
            ErreurValidation(
                "champ_non_texte",
                f"champ {champ!r} attendu str, reçu {type(valeur).__name__}",
                **base,
            )
        )
        return False
    if not valeur.strip():
        erreurs.append(
            ErreurValidation("champ_vide", f"champ {champ!r} vide", **base)
        )
        return False
    if valeur != valeur.strip():
        erreurs.append(
            ErreurValidation(
                "champ_espaces_bord",
                f"champ {champ!r} avec espaces de bord : {valeur!r}",
                **base,
            )
        )
        return False
    return True


def _valider_id(valeur, *, fichier, agent, id_min, id_max, erreurs):
    """Id strict dans la plage ; renvoie l'id ou ``None``."""
    if not _est_int_strict(valeur):
        erreurs.append(
            ErreurValidation(
                "id_non_entier",
                f"id attendu int strict, reçu {valeur!r} "
                f"({type(valeur).__name__}) : aucune coercition",
                fichier=fichier,
                agent=agent,
                champ="id",
            )
        )
        return None
    if not id_min <= valeur <= id_max:
        erreurs.append(
            ErreurValidation(
                "id_hors_plage",
                f"id {valeur} hors plage {id_min}..{id_max}",
                fichier=fichier,
                agent=agent,
                identifiant=valeur,
                champ="id",
            )
        )
        return None
    return valeur


def _valider_tranches(texte, *, nb_agents, id_min, id_max, erreurs):
    """Valide slices ; renvoie (features par id, ids par agent, nb agents)."""
    donnees = _parser_json_strict(texte, "slices-150.json", erreurs)
    features, tranches = {}, {}
    if donnees is _ECHEC_PARSING:
        return features, tranches, 0
    if not isinstance(donnees, list):
        erreurs.append(
            ErreurValidation(
                "tranches_forme_invalide",
                f"tranches attendues en liste, reçu {type(donnees).__name__}",
                fichier="slices-150.json",
            )
        )
        return features, tranches, 0
    if len(donnees) != nb_agents:
        erreurs.append(
            ErreurValidation(
                "tranches_taille",
                f"{len(donnees)} agent(s) dans les tranches, "
                f"{nb_agents} attendu(s)",
                fichier="slices-150.json",
            )
        )
    provenance_agents, provenance_ids = {}, {}
    for index, entree in enumerate(donnees):
        lieu = f"slices-150.json[{index}]"
        if not isinstance(entree, dict):
            erreurs.append(
                ErreurValidation(
                    "tranche_non_objet",
                    f"tranche attendue en objet, reçu {type(entree).__name__}",
                    fichier="slices-150.json",
                    provenance=(lieu,),
                )
            )
            continue
        agent = entree.get("agent")
        if not _est_int_strict(agent) or not 1 <= agent <= nb_agents:
            erreurs.append(
                ErreurValidation(
                    "tranche_agent_invalide",
                    f"numéro d'agent attendu int 1..{nb_agents}, reçu {agent!r}",
                    fichier="slices-150.json",
                    champ="agent",
                    provenance=(lieu,),
                )
            )
            agent = None
        elif agent in provenance_agents:
            erreurs.append(
                ErreurValidation(
                    "tranche_agent_duplique",
                    f"agent {agent} en double dans les tranches",
                    fichier="slices-150.json",
                    agent=agent,
                    provenance=(provenance_agents[agent], lieu),
                )
            )
        else:
            provenance_agents[agent] = lieu
        liste = entree.get("features")
        if not isinstance(liste, list) or not liste:
            erreurs.append(
                ErreurValidation(
                    "tranche_features_invalide",
                    "features attendue en liste non vide",
                    fichier="slices-150.json",
                    agent=agent,
                    champ="features",
                    provenance=(lieu,),
                )
            )
            continue
        ids_agent = tranches.setdefault(agent, set()) if agent else set()
        for j, feature in enumerate(liste):
            flieu = f"{lieu}.features[{j}]"
            if not isinstance(feature, dict):
                erreurs.append(
                    ErreurValidation(
                        "feature_non_objet",
                        f"feature attendue en objet, reçu "
                        f"{type(feature).__name__}",
                        fichier="slices-150.json",
                        agent=agent,
                        provenance=(flieu,),
                    )
                )
                continue
            if set(feature) != CHAMPS_FEATURE:
                erreurs.append(
                    ErreurValidation(
                        "feature_champs_invalides",
                        f"champs feature attendus {sorted(CHAMPS_FEATURE)}, "
                        f"reçus {sorted(feature)}",
                        fichier="slices-150.json",
                        agent=agent,
                        provenance=(flieu,),
                    )
                )
            fid = _valider_id(
                feature.get("id"),
                fichier="slices-150.json",
                agent=agent,
                id_min=id_min,
                id_max=id_max,
                erreurs=erreurs,
            )
            for champ in ("name", "domain"):
                if champ in feature:
                    _valider_texte(
                        feature[champ],
                        fichier="slices-150.json",
                        agent=agent,
                        identifiant=fid,
                        champ=champ,
                        erreurs=erreurs,
                    )
            domaine = feature.get("domain")
            if isinstance(domaine, str) and domaine.strip() and not _DOMAINE.match(domaine):
                erreurs.append(
                    ErreurValidation(
                        "domaine_sans_prefixe",
                        f"domaine sans préfixe numérique « N. … » : {domaine!r}",
                        fichier="slices-150.json",
                        agent=agent,
                        identifiant=fid,
                        champ="domain",
                    )
                )
            if fid is None:
                continue
            if fid in provenance_ids:
                erreurs.append(
                    ErreurValidation(
                        "feature_dupliquee",
                        f"id {fid} en double dans les tranches : "
                        "nom/domaine/agent du premier seraient écrasés",
                        fichier="slices-150.json",
                        identifiant=fid,
                        provenance=(provenance_ids[fid], flieu),
                    )
                )
            else:
                provenance_ids[fid] = flieu
                features[fid] = feature
            ids_agent.add(fid)
    manquants = sorted(set(range(id_min, id_max + 1)) - set(features))
    if manquants:
        erreurs.append(
            ErreurValidation(
                "tranches_ids_manquants",
                f"{len(manquants)} id(s) absent(s) des tranches : {manquants}",
                fichier="slices-150.json",
            )
        )
    agents_manquants = sorted(set(range(1, nb_agents + 1)) - set(provenance_agents))
    if agents_manquants:
        erreurs.append(
            ErreurValidation(
                "tranches_agents_manquants",
                f"agent(s) absent(s) des tranches : {agents_manquants}",
                fichier="slices-150.json",
            )
        )
    return features, tranches, len(donnees)


def _valider_inventaire(noms, *, nb_agents, erreurs):
    """Noms de fichiers -> {nom: numéro d'agent ou None}."""
    numeros = {}
    if len(noms) != nb_agents:
        erreurs.append(
            ErreurValidation(
                "inventaire_taille",
                f"{len(noms)} fichier(s) agent, {nb_agents} attendu(s)",
            )
        )
    provenance = {}
    for nom in noms:
        canonique = _NOM_CANONIQUE.match(nom) if isinstance(nom, str) else None
        if canonique:
            numero = int(canonique.group(1))
        else:
            brut = _NOM_AGENT.match(nom) if isinstance(nom, str) else None
            if brut:
                numero = int(brut.group(1))
                erreurs.append(
                    ErreurValidation(
                        "nom_non_padde",
                        f"nom non paddé signalé : {nom!r}, forme canonique "
                        f"attendue 'agent-{numero:03d}.json'",
                        fichier=nom if isinstance(nom, str) else None,
                        agent=numero,
                    )
                )
            else:
                numero = None
                erreurs.append(
                    ErreurValidation(
                        "nom_invalide",
                        f"nom de fichier agent non conforme : {nom!r} "
                        "(attendu 'agent-NNN.json')",
                        fichier=nom if isinstance(nom, str) else None,
                    )
                )
        numeros[nom] = numero
        if numero is None:
            continue
        if not 1 <= numero <= nb_agents:
            erreurs.append(
                ErreurValidation(
                    "agent_hors_plage",
                    f"agent {numero} hors plage 1..{nb_agents}",
                    fichier=nom,
                    agent=numero,
                )
            )
        if numero in provenance:
            erreurs.append(
                ErreurValidation(
                    "agent_duplique",
                    f"deux fichiers pour l'agent {numero} : "
                    f"{provenance[numero]!r} et {nom!r}",
                    fichier=nom,
                    agent=numero,
                    provenance=(provenance[numero], nom),
                )
            )
        else:
            provenance[numero] = nom
    manquants = sorted(set(range(1, nb_agents + 1)) - set(provenance))
    if manquants:
        erreurs.append(
            ErreurValidation(
                "agents_manquants",
                f"fichier(s) agent manquant(s) : "
                + ", ".join(f"agent-{n:03d}.json" for n in manquants),
            )
        )
    return numeros


def _valider_ligne(ligne, *, fichier, agent, index, features, id_min, id_max, erreurs, statuts):
    """Valide une ligne ; renvoie son id valide ou ``None``."""
    lieu = f"{fichier}[{index}]"
    if not isinstance(ligne, dict):
        erreurs.append(
            ErreurValidation(
                "ligne_non_objet",
                f"ligne attendue en objet, reçu {type(ligne).__name__}",
                fichier=fichier,
                agent=agent,
                provenance=(lieu,),
            )
        )
        return None
    manquants = sorted(CHAMPS_LIGNE - set(ligne))
    inconnus = sorted(set(ligne) - CHAMPS_LIGNE)
    for champ in manquants:
        erreurs.append(
            ErreurValidation(
                "champ_manquant",
                f"champ obligatoire absent : {champ!r}",
                fichier=fichier,
                agent=agent,
                champ=champ,
                provenance=(lieu,),
            )
        )
    for champ in inconnus:
        erreurs.append(
            ErreurValidation(
                "champ_inconnu",
                f"champ inconnu rejeté (schéma fermé) : {champ!r}",
                fichier=fichier,
                agent=agent,
                champ=champ,
                provenance=(lieu,),
            )
        )
    identifiant = None
    if "id" in ligne:
        identifiant = _valider_id(
            ligne["id"],
            fichier=fichier,
            agent=agent,
            id_min=id_min,
            id_max=id_max,
            erreurs=erreurs,
        )
    for champ in CHAMPS_TEXTE:
        if champ in ligne:
            _valider_texte(
                ligne[champ],
                fichier=fichier,
                agent=agent,
                identifiant=identifiant,
                champ=champ,
                erreurs=erreurs,
            )
    statut = ligne.get("status")
    if isinstance(statut, str) and statut.strip() and statut == statut.strip():
        if statut in STATUTS_AUTORISES:
            statuts[statut] += 1
        elif statut == STATUT_RESERVE_GENERATEUR:
            erreurs.append(
                ErreurValidation(
                    "statut_reserve",
                    f"statut {statut!r} réservé au générateur, "
                    "interdit dans les JSON agents",
                    fichier=fichier,
                    agent=agent,
                    identifiant=identifiant,
                    champ="status",
                )
            )
        else:
            erreurs.append(
                ErreurValidation(
                    "statut_inconnu",
                    f"statut hors vocabulaire fermé {sorted(STATUTS_AUTORISES)}"
                    f" : {statut!r}",
                    fichier=fichier,
                    agent=agent,
                    identifiant=identifiant,
                    champ="status",
                )
            )
    if "created_files" in ligne:
        fichiers_crees = ligne["created_files"]
        if not isinstance(fichiers_crees, list):
            erreurs.append(
                ErreurValidation(
                    "created_files_non_liste",
                    f"created_files attendu en liste, reçu "
                    f"{type(fichiers_crees).__name__}",
                    fichier=fichier,
                    agent=agent,
                    identifiant=identifiant,
                    champ="created_files",
                )
            )
        else:
            for chemin in fichiers_crees:
                if not isinstance(chemin, str) or not chemin.strip() or chemin != chemin.strip():
                    erreurs.append(
                        ErreurValidation(
                            "created_files_entree_invalide",
                            f"entrée created_files attendue str non vide "
                            f"sans espaces de bord, reçue {chemin!r}",
                            fichier=fichier,
                            agent=agent,
                            identifiant=identifiant,
                            champ="created_files",
                        )
                    )
    if identifiant is not None and identifiant in features:
        attendu = features[identifiant]
        for champ in ("name", "domain"):
            if champ in ligne and ligne[champ] != attendu.get(champ):
                erreurs.append(
                    ErreurValidation(
                        "divergence_tranche",
                        f"{champ} diverge des tranches pour l'id "
                        f"{identifiant} : {ligne[champ]!r} != "
                        f"{attendu.get(champ)!r}",
                        fichier=fichier,
                        agent=agent,
                        identifiant=identifiant,
                        champ=champ,
                    )
                )
    return identifiant


def valider_catalogue(
    fichiers: Mapping,
    tranches_texte,
    *,
    nb_agents_attendu: int = 150,
    id_min: int = 1,
    id_max: int = 1320,
) -> RapportValidation:
    """Valide le catalogue complet, sans E/S, en collectant toutes les erreurs.

    ``fichiers`` : ``{nom de fichier: texte JSON brut}`` des rapports agents.
    ``tranches_texte`` : texte JSON brut de ``slices-150.json``.
    Ne lève jamais sur des données fautives : le verdict est dans le rapport
    (``ok`` faux = fail-closed, rien ne doit être généré/écrit).
    """
    if nb_agents_attendu < 1 or id_max < id_min:
        raise ValueError("paramètres de contrat incohérents")
    erreurs = []
    features, tranches, nb_tranches = _valider_tranches(
        tranches_texte,
        nb_agents=nb_agents_attendu,
        id_min=id_min,
        id_max=id_max,
        erreurs=erreurs,
    )
    if not isinstance(fichiers, Mapping):
        erreurs.append(
            ErreurValidation(
                "inventaire_forme_invalide",
                f"inventaire attendu en mapping nom -> texte JSON, reçu "
                f"{type(fichiers).__name__}",
            )
        )
        fichiers = {}
    noms = sorted(fichiers, key=lambda n: n if isinstance(n, str) else repr(n))
    numeros = _valider_inventaire(noms, nb_agents=nb_agents_attendu, erreurs=erreurs)

    statuts = Counter()
    nb_lignes = 0
    occurrences = {}  # id -> [provenances]
    for nom in noms:
        agent = numeros.get(nom)
        donnees = _parser_json_strict(fichiers[nom], nom, erreurs)
        if donnees is _ECHEC_PARSING:
            continue  # fichier rejeté en bloc, jamais ingéré à moitié
        if not isinstance(donnees, list):
            erreurs.append(
                ErreurValidation(
                    "forme_fichier_invalide",
                    f"forme unique attendue : liste de lignes, reçu "
                    f"{type(donnees).__name__} ({{'features': …}} et "
                    "{'entries': …} sont rejetés explicitement)",
                    fichier=nom,
                    agent=agent,
                )
            )
            continue
        ids_fichier = []
        for index, ligne in enumerate(donnees):
            nb_lignes += 1
            identifiant = _valider_ligne(
                ligne,
                fichier=nom,
                agent=agent,
                index=index,
                features=features,
                id_min=id_min,
                id_max=id_max,
                erreurs=erreurs,
                statuts=statuts,
            )
            if identifiant is not None:
                ids_fichier.append(identifiant)
                occurrences.setdefault(identifiant, []).append(f"{nom}[{index}]")
        if agent is not None and agent in tranches:
            attendus = tranches[agent]
            for identifiant in sorted(attendus - set(ids_fichier)):
                erreurs.append(
                    ErreurValidation(
                        "affectation_id_manquant",
                        f"id {identifiant} de la tranche de l'agent {agent} "
                        f"absent de {nom!r}",
                        fichier=nom,
                        agent=agent,
                        identifiant=identifiant,
                    )
                )
            for identifiant in sorted(set(ids_fichier) - attendus):
                erreurs.append(
                    ErreurValidation(
                        "affectation_id_inattendu",
                        f"id {identifiant} présent dans {nom!r} mais hors "
                        f"de la tranche de l'agent {agent}",
                        fichier=nom,
                        agent=agent,
                        identifiant=identifiant,
                    )
                )

    doublons = {
        identifiant: tuple(lieux)
        for identifiant, lieux in sorted(occurrences.items())
        if len(lieux) > 1
    }
    for identifiant, lieux in doublons.items():
        erreurs.append(
            ErreurValidation(
                "id_duplique",
                f"id {identifiant} présent {len(lieux)} fois : "
                + ", ".join(lieux)
                + " (aucune occurrence n'écrase les autres)",
                identifiant=identifiant,
                provenance=lieux,
            )
        )
    ids_vus = set(occurrences)
    ids_manquants = tuple(sorted(set(range(id_min, id_max + 1)) - ids_vus))
    ids_en_trop = tuple(sorted(ids_vus - set(range(id_min, id_max + 1))))
    if ids_manquants:
        erreurs.append(
            ErreurValidation(
                "ids_manquants",
                f"{len(ids_manquants)} id(s) sans ligne agent : "
                f"{list(ids_manquants)}",
            )
        )
    if ids_en_trop:  # défensif : _valider_id borne déjà la plage
        erreurs.append(
            ErreurValidation(
                "ids_en_trop", f"id(s) hors contrat : {list(ids_en_trop)}"
            )
        )

    erreurs.sort(
        key=lambda e: (
            e.fichier or "",
            e.code,
            e.identifiant if e.identifiant is not None else -1,
            e.champ or "",
            e.message,
        )
    )
    return RapportValidation(
        erreurs=tuple(erreurs),
        nb_fichiers=len(noms),
        nb_agents_tranches=nb_tranches,
        nb_lignes=nb_lignes,
        statuts=dict(sorted(statuts.items())),
        ids_manquants=ids_manquants,
        ids_en_trop=ids_en_trop,
        doublons=doublons,
    )
