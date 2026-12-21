"""Validateur matrice v2 strict — logique pure, aucune E/S.

Évolution du prototype ``validateur_matrice`` (v1) selon
``docs/catalogue/audit-queue-manager.md`` : le test réel v1 tolérait
« ≤ 20 noms non paddés », donc vert avant **et** après la clôture — vert
mais aveugle. La v2 rend la tolérance explicite et exacte sans jamais
affaiblir le verdict strict :

- **Tolérance configurable, exacte** : ``noms_non_paddes_toleres`` nomme
  les numéros d'agents dont le nom non paddé (``agent-18.json``) est
  dégradé d'erreur en *avertissement*. Tout autre nom non paddé, tout
  nom sur-paddé (``agent-0018.json``) et tout parasite restent des
  erreurs. Défaut : aucune tolérance.
- **``rapport.ok`` toujours strict** : faux dès une erreur **ou** un
  avertissement toléré. ``rapport.ok_contenu`` (aucune erreur) prouve
  séparément que le contenu est sain ; il ne doit jamais être confondu
  avec ``ok``. ``exiger_valide()`` est strict, ``exiger_contenu_valide()``
  ne tolère que les avertissements explicitement configurés.
- **Inventaire total** : l'appelant fournit *toutes* les entrées du
  dossier (mapping nom -> texte, ou séquence d':class:`EntreeInventaire`
  pour porter dossiers/symlinks et doublons de nom exact, impossibles
  en mapping). Chaque entrée est classifiée (``canonique``,
  ``non_padde_tolere``, ``non_padde``, ``sur_padde``, ``hors_plage``,
  ``parasite``, ``type_non_fichier``) ; parasites et doublons de numéro
  sont nommés avec provenance, jamais invisibles comme dans
  ``queue_manager.py``. Le contenu des parasites n'est jamais parsé.
- **Ids stricts** : ``type(x) is int`` partout (lignes, features,
  numéro d'agent des tranches) — ``true``, ``1.9``, ``"7"``, ``" 7 "``
  rejetés sans coercition (le ``int(r["id"])`` laxiste de
  ``queue_manager.py`` acceptait les trois).

Le reste du contrat est celui, déjà prouvé, de la v1 / du builder v2 :
150 agents, ids 1..1320 uniques avec provenance, égalité fichier <->
tranche, statuts en vocabulaire fermé, schéma de ligne fermé (8 champs),
JSON strict (BOM et clés dupliquées rejetés, forme unique = liste).
Ajouts v2 : schéma de tranche fermé ``{agent, skill, skill2, features}``,
ordre des tranches 1..N vérifié (les zones queue sont découpées par
position), doublons dans ``created_files`` rejetés.

Aucune E/S : l'appelant lit les fichiers (inventaire total via
``iterdir()``) et fournit les textes bruts ; le validateur ne peut donc
ni écraser une matrice ni suivre un symlink.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional, Union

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
CHAMPS_TRANCHE = frozenset({"agent", "skill", "skill2", "features"})
TYPES_ENTREE = frozenset({"fichier", "dossier", "symlink", "autre"})

_NOM_AGENT = re.compile(r"^agent-(\d+)\.json$")
_DOMAINE = re.compile(r"^\d+\. \S")
_ECHEC_PARSING = object()  # distinct du JSON null, qui est une forme invalide


@dataclass(frozen=True)
class EntreeInventaire:
    """Une entrée de l'inventaire total du dossier ``agents/``.

    ``texte`` : contenu JSON brut, seulement pour un fichier agent ;
    ignoré (jamais parsé) pour un parasite. ``type_entree`` :
    ``fichier`` (défaut), ``dossier``, ``symlink`` ou ``autre`` — tout
    type non ``fichier`` est une erreur, même sous un nom canonique :
    l'appelant ne doit pas suivre un symlink pour le faire passer.
    """

    nom: object
    texte: object = None
    type_entree: str = "fichier"


@dataclass(frozen=True)
class ClassificationEntree:
    """Verdict d'inventaire pour une entrée, doublons inclus."""

    nom: str
    type_entree: str
    classification: str
    agent: Optional[int] = None
    nom_canonique_attendu: Optional[str] = None
    doublon_numero: bool = False
    doublon_nom: bool = False
    occurrence: int = 1

    def vers_dict(self) -> dict:
        return {
            "nom": self.nom,
            "type_entree": self.type_entree,
            "classification": self.classification,
            "agent": self.agent,
            "nom_canonique_attendu": self.nom_canonique_attendu,
            "doublon_numero": self.doublon_numero,
            "doublon_nom": self.doublon_nom,
            "occurrence": self.occurrence,
        }


@dataclass(frozen=True)
class ErreurValidation:
    """Erreur ou avertissement nommé : code stable, provenance."""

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
class RapportValidationV2:
    erreurs: tuple = ()
    avertissements: tuple = ()
    inventaire: tuple = ()
    nb_entrees: int = 0
    nb_fichiers_agents: int = 0
    nb_agents_tranches: int = 0
    nb_lignes: int = 0
    statuts: Mapping = field(default_factory=dict)
    ids_manquants: tuple = ()
    ids_en_trop: tuple = ()
    doublons_ids: Mapping = field(default_factory=dict)
    doublons_numeros: Mapping = field(default_factory=dict)
    tolerance_configuree: tuple = ()
    tolerance_appliquee: tuple = ()

    @property
    def ok(self) -> bool:
        """Strict, toujours : erreur OU avertissement toléré => faux.

        C'est le verdict de clôture. Une tolérance configurée ne peut
        pas le rendre vrai ; elle ne sert qu'à prouver le contenu via
        :attr:`ok_contenu` pendant la transition.
        """
        return not self.erreurs and not self.avertissements

    @property
    def ok_strict(self) -> bool:
        """Alias explicite de :attr:`ok`, pour les appels sans ambiguïté."""
        return self.ok

    @property
    def ok_contenu(self) -> bool:
        """Aucune erreur ; les avertissements tolérés sont ignorés ici."""
        return not self.erreurs

    @property
    def classifications(self) -> dict:
        return dict(sorted(Counter(c.classification for c in self.inventaire).items()))

    def erreurs_par_code(self, code: str) -> tuple:
        return tuple(e for e in self.erreurs if e.code == code)

    def avertissements_par_code(self, code: str) -> tuple:
        return tuple(e for e in self.avertissements if e.code == code)

    def resume(self) -> dict:
        return {
            "ok": self.ok,
            "ok_strict": self.ok_strict,
            "ok_contenu": self.ok_contenu,
            "nb_entrees": self.nb_entrees,
            "nb_fichiers_agents": self.nb_fichiers_agents,
            "nb_agents_tranches": self.nb_agents_tranches,
            "nb_lignes": self.nb_lignes,
            "classifications": self.classifications,
            "statuts": dict(sorted(self.statuts.items())),
            "ids_manquants": list(self.ids_manquants),
            "ids_en_trop": list(self.ids_en_trop),
            "doublons_ids": {
                str(k): list(v) for k, v in sorted(self.doublons_ids.items())
            },
            "doublons_numeros": {
                str(k): list(v) for k, v in sorted(self.doublons_numeros.items())
            },
            "tolerance_configuree": list(self.tolerance_configuree),
            "tolerance_appliquee": list(self.tolerance_appliquee),
            "inventaire": [c.vers_dict() for c in self.inventaire],
            "avertissements": [e.vers_dict() for e in self.avertissements],
            "erreurs": [e.vers_dict() for e in self.erreurs],
        }

    def exiger_valide(self) -> "RapportValidationV2":
        """Strict : lève dès une erreur ou un avertissement toléré."""
        if not self.ok:
            raise ValidationCatalogueError(self, strict=True)
        return self

    def exiger_contenu_valide(self) -> "RapportValidationV2":
        """Contenu seul : lève dès une erreur, tolère les avertissements."""
        if not self.ok_contenu:
            raise ValidationCatalogueError(self, strict=False)
        return self


class ValidationCatalogueError(ValueError):
    """Levée par ``exiger_*`` ; porte le rapport complet."""

    def __init__(self, rapport: RapportValidationV2, *, strict: bool = True):
        self.rapport = rapport
        self.strict = strict
        codes = Counter(e.code for e in rapport.erreurs)
        detail = ", ".join(f"{c}×{n}" for c, n in sorted(codes.items()))
        avert = len(rapport.avertissements)
        super().__init__(
            f"catalogue invalide ({'strict' if strict else 'contenu'}) : "
            f"{len(rapport.erreurs)} erreur(s)"
            + (f" — {detail}" if detail else "")
            + (f", {avert} avertissement(s) toléré(s)" if avert else "")
        )


def _est_int_strict(valeur) -> bool:
    return type(valeur) is int  # rejette bool, float, str : aucune coercition


def _nom_affiche(nom) -> str:
    return nom if isinstance(nom, str) else repr(nom)


def _valider_parametres(nb_agents, id_min, id_max, tolerance) -> frozenset:
    """Erreurs de programmation (config), pas de données : ValueError."""
    for nom_param, valeur in (
        ("nb_agents_attendu", nb_agents),
        ("id_min", id_min),
        ("id_max", id_max),
    ):
        if not _est_int_strict(valeur):
            raise ValueError(f"{nom_param} attendu int strict, reçu {valeur!r}")
    if nb_agents < 1 or id_max < id_min:
        raise ValueError("paramètres de contrat incohérents")
    if isinstance(tolerance, (str, bytes)) or not isinstance(tolerance, Iterable):
        raise ValueError(
            "noms_non_paddes_toleres attendu en itérable de numéros d'agents, "
            f"reçu {tolerance!r}"
        )
    vus = []
    for numero in tolerance:
        if not _est_int_strict(numero) or not 1 <= numero <= nb_agents:
            raise ValueError(
                f"tolérance : numéro d'agent int 1..{nb_agents} attendu, "
                f"reçu {numero!r}"
            )
        if numero in vus:
            raise ValueError(f"tolérance : agent {numero} configuré deux fois")
        vus.append(numero)
    return frozenset(vus)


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
                "BOM UTF-8 en tête de fichier : rejeté",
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
        donnees = json.loads(texte, object_pairs_hook=_hook, parse_constant=_constante)
    except (json.JSONDecodeError, ValueError) as exc:
        erreurs.append(
            ErreurValidation("json_invalide", f"JSON illisible : {exc}", fichier=fichier)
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
        erreurs.append(ErreurValidation("champ_vide", f"champ {champ!r} vide", **base))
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
                f"{len(donnees)} agent(s) dans les tranches, {nb_agents} attendu(s)",
                fichier="slices-150.json",
            )
        )
    provenance_agents, provenance_ids = {}, {}
    ordre_agents = []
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
        if set(entree) != CHAMPS_TRANCHE:
            erreurs.append(
                ErreurValidation(
                    "tranche_champs_invalides",
                    f"champs tranche attendus {sorted(CHAMPS_TRANCHE)}, "
                    f"reçus {sorted(entree)} (schéma fermé)",
                    fichier="slices-150.json",
                    provenance=(lieu,),
                )
            )
        agent = entree.get("agent")
        if not _est_int_strict(agent) or not 1 <= agent <= nb_agents:
            erreurs.append(
                ErreurValidation(
                    "tranche_agent_invalide",
                    f"numéro d'agent attendu int strict 1..{nb_agents}, "
                    f"reçu {agent!r} ({type(agent).__name__}) : aucune coercition",
                    fichier="slices-150.json",
                    champ="agent",
                    provenance=(lieu,),
                )
            )
            agent = None
        else:
            ordre_agents.append(agent)
            if agent in provenance_agents:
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
        for champ in ("skill", "skill2"):
            if champ in entree:
                _valider_texte(
                    entree[champ],
                    fichier="slices-150.json",
                    agent=agent,
                    identifiant=None,
                    champ=champ,
                    erreurs=erreurs,
                )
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
                        f"feature attendue en objet, reçu {type(feature).__name__}",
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
    if ordre_agents != list(range(1, nb_agents + 1)):
        # Les zones queue sont découpées par position : l'ordre fait partie
        # du contrat, un simple mélange doit être visible.
        erreurs.append(
            ErreurValidation(
                "tranches_ordre",
                f"agents des tranches attendus dans l'ordre 1..{nb_agents}, "
                f"reçus {ordre_agents}",
                fichier="slices-150.json",
            )
        )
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


def _normaliser_entrees(inventaire, erreurs):
    """Mapping ou séquence d'EntreeInventaire -> liste d'entrées.

    Toute autre forme est une erreur nommée, jamais un crash ni une
    itération silencieuse sur les caractères d'une chaîne.
    """
    if isinstance(inventaire, Mapping):
        return [
            EntreeInventaire(nom=nom, texte=texte)
            for nom, texte in inventaire.items()
        ]
    if isinstance(inventaire, (str, bytes)) or not isinstance(inventaire, Iterable):
        erreurs.append(
            ErreurValidation(
                "inventaire_forme_invalide",
                "inventaire attendu en mapping nom -> texte ou en séquence "
                f"d'EntreeInventaire, reçu {type(inventaire).__name__}",
            )
        )
        return []
    entrees = []
    for index, item in enumerate(inventaire):
        if isinstance(item, EntreeInventaire):
            entrees.append(item)
        else:
            erreurs.append(
                ErreurValidation(
                    "entree_inventaire_invalide",
                    f"entrée #{index} attendue en EntreeInventaire, "
                    f"reçue {type(item).__name__} : {item!r}",
                    provenance=(f"inventaire[{index}]",),
                )
            )
            entrees.append(
                EntreeInventaire(nom=repr(item), texte=None, type_entree="autre")
            )
    return entrees


def _valider_inventaire(entrees, *, nb_agents, tolerance, erreurs, avertissements):
    """Classifie chaque entrée ; renvoie (classifications, à ingérer, infos).

    À ingérer : fichiers au motif ``agent-<chiffres>.json`` canoniques ou
    non paddés (tolérés ou non — le contenu doit rester diagnosable, la
    v1 prouvait ainsi « contenu sain, seuls les noms fautifs ») et hors
    plage. Jamais : parasites, sur-paddés, dossiers/symlinks/autres.
    """
    occurrences_noms = Counter(_nom_affiche(e.nom) for e in entrees)
    compteurs_noms = Counter()
    numeros = {}  # numéro -> [noms] pour les fichiers au motif agent
    analyse = []  # (entrée, nom affiché, classification, agent, canonique, ingérer)
    tolerance_appliquee = set()
    nb_fichiers_agents = 0

    for entree in entrees:
        nom = _nom_affiche(entree.nom)
        compteurs_noms[nom] += 1
        occurrence = compteurs_noms[nom]
        type_entree = entree.type_entree
        motif = _NOM_AGENT.match(nom) if isinstance(entree.nom, str) else None
        agent = int(motif.group(1)) if motif else None
        canonique = f"agent-{agent:03d}.json" if agent is not None else None
        ingerer = False

        if type_entree not in TYPES_ENTREE:
            classification = "type_non_fichier"
            erreurs.append(
                ErreurValidation(
                    "type_entree_inconnu",
                    f"type d'entrée inconnu {type_entree!r} pour {nom!r} "
                    f"(attendus : {sorted(TYPES_ENTREE)}) : non ingéré",
                    fichier=nom,
                    agent=agent,
                )
            )
        elif type_entree != "fichier":
            classification = "type_non_fichier"
            erreurs.append(
                ErreurValidation(
                    "entree_non_fichier",
                    f"entrée {nom!r} de type {type_entree!r} dans "
                    "l'inventaire agents : seuls les fichiers réguliers "
                    "comptent, aucun symlink suivi",
                    fichier=nom,
                    agent=agent,
                )
            )
        elif motif is None:
            classification = "parasite"
            erreurs.append(
                ErreurValidation(
                    "fichier_parasite",
                    f"fichier parasite dans l'inventaire agents : {nom!r} "
                    "(attendu 'agent-NNN.json') ; contenu jamais parsé",
                    fichier=nom,
                )
            )
        else:
            nb_fichiers_agents += 1
            numeros.setdefault(agent, []).append(nom)
            chiffres = motif.group(1)
            if not 1 <= agent <= nb_agents:
                classification = "hors_plage"
                ingerer = True
                erreurs.append(
                    ErreurValidation(
                        "agent_hors_plage",
                        f"agent {agent} hors plage 1..{nb_agents} : {nom!r}",
                        fichier=nom,
                        agent=agent,
                    )
                )
                if len(chiffres) < 3:
                    erreurs.append(
                        ErreurValidation(
                            "nom_non_padde",
                            f"nom non paddé : {nom!r}, forme canonique "
                            f"attendue {canonique!r} (hors plage : "
                            "jamais tolérable)",
                            fichier=nom,
                            agent=agent,
                        )
                    )
                elif len(chiffres) > 3:
                    erreurs.append(
                        ErreurValidation(
                            "nom_sur_padde",
                            f"nom sur-paddé : {nom!r}, forme canonique "
                            f"attendue {canonique!r} (jamais tolérable)",
                            fichier=nom,
                            agent=agent,
                        )
                    )
            elif len(chiffres) == 3:
                classification = "canonique"
                ingerer = True
            elif len(chiffres) < 3:
                ingerer = True
                if agent in tolerance:
                    classification = "non_padde_tolere"
                    tolerance_appliquee.add(agent)
                    avertissements.append(
                        ErreurValidation(
                            "nom_non_padde_tolere",
                            f"nom non paddé toléré par configuration : "
                            f"{nom!r}, forme canonique attendue "
                            f"{canonique!r} ; rapport.ok reste faux "
                            "(strict) tant que le renommage n'a pas eu lieu",
                            fichier=nom,
                            agent=agent,
                        )
                    )
                else:
                    classification = "non_padde"
                    erreurs.append(
                        ErreurValidation(
                            "nom_non_padde",
                            f"nom non paddé : {nom!r}, forme canonique "
                            f"attendue {canonique!r} (agent {agent} absent "
                            "de la tolérance configurée)",
                            fichier=nom,
                            agent=agent,
                        )
                    )
            else:  # chiffres > 3, agent en plage : agent-0018.json
                classification = "sur_padde"
                erreurs.append(
                    ErreurValidation(
                        "nom_sur_padde",
                        f"nom sur-paddé : {nom!r}, forme canonique "
                        f"attendue {canonique!r} (jamais tolérable, "
                        "contenu non ingéré)",
                        fichier=nom,
                        agent=agent,
                    )
                )
        analyse.append(
            (entree, nom, classification, agent, canonique, ingerer, occurrence)
        )

    doublons_numeros = {
        numero: tuple(sorted(noms))
        for numero, noms in sorted(numeros.items())
        if len(noms) > 1
    }
    for numero, noms in doublons_numeros.items():
        erreurs.append(
            ErreurValidation(
                "doublon_numero",
                f"{len(noms)} fichiers pour l'agent {numero} : "
                + ", ".join(repr(n) for n in noms)
                + " (lequel fait foi ? aucun ne doit gagner en silence)",
                agent=numero,
                provenance=noms,
            )
        )
    for nom, compte in sorted(occurrences_noms.items()):
        if compte > 1:
            erreurs.append(
                ErreurValidation(
                    "doublon_nom_exact",
                    f"nom d'entrée présent {compte} fois dans "
                    f"l'inventaire total : {nom!r}",
                    fichier=nom,
                    provenance=tuple(f"{nom}#{i}" for i in range(1, compte + 1)),
                )
            )
    if nb_fichiers_agents != nb_agents:
        erreurs.append(
            ErreurValidation(
                "inventaire_taille",
                f"{nb_fichiers_agents} fichier(s) au motif agent, "
                f"{nb_agents} attendu(s) (parasites comptés à part)",
            )
        )
    presents = {n for n in numeros if 1 <= n <= nb_agents}
    manquants = sorted(set(range(1, nb_agents + 1)) - presents)
    if manquants:
        erreurs.append(
            ErreurValidation(
                "agents_manquants",
                "fichier(s) agent manquant(s) : "
                + ", ".join(f"agent-{n:03d}.json" for n in manquants),
            )
        )

    classifications = tuple(
        ClassificationEntree(
            nom=nom,
            type_entree=(
                entree.type_entree
                if isinstance(entree.type_entree, str)
                else repr(entree.type_entree)
            ),
            classification=classification,
            agent=agent,
            nom_canonique_attendu=canonique,
            doublon_numero=agent in doublons_numeros,
            doublon_nom=occurrences_noms[nom] > 1,
            occurrence=occurrence,
        )
        for entree, nom, classification, agent, canonique, _ing, occurrence in sorted(
            analyse, key=lambda a: (a[1], a[6])
        )
    )
    a_ingerer = [
        (entree, nom, agent, occurrence, occurrences_noms[nom] > 1)
        for entree, nom, _c, agent, _can, ingerer, occurrence in analyse
        if ingerer
    ]
    infos = {
        "nb_fichiers_agents": nb_fichiers_agents,
        "doublons_numeros": doublons_numeros,
        "tolerance_appliquee": tuple(sorted(tolerance_appliquee)),
    }
    return classifications, a_ingerer, infos


def _valider_ligne(ligne, *, fichier, lieu_prefixe, agent, index, features,
                   id_min, id_max, erreurs, statuts):
    """Valide une ligne ; renvoie son id valide ou ``None``."""
    lieu = f"{lieu_prefixe}[{index}]"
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
    for champ in sorted(CHAMPS_LIGNE - set(ligne)):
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
    for champ in sorted(set(ligne) - CHAMPS_LIGNE):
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
            vus = Counter()
            for chemin in fichiers_crees:
                if (
                    not isinstance(chemin, str)
                    or not chemin.strip()
                    or chemin != chemin.strip()
                ):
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
                else:
                    vus[chemin] += 1
            for chemin, compte in sorted(vus.items()):
                if compte > 1:
                    erreurs.append(
                        ErreurValidation(
                            "created_files_doublon",
                            f"entrée created_files en double ({compte}×) : "
                            f"{chemin!r}",
                            fichier=fichier,
                            agent=agent,
                            identifiant=identifiant,
                            champ="created_files",
                        )
                    )
    if identifiant is not None and identifiant in features:
        attendu = features[identifiant]
        for champ in ("name", "domain"):
            if (
                champ in ligne
                and isinstance(ligne[champ], str)
                and ligne[champ] != attendu.get(champ)
            ):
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


def _tri_erreurs(erreurs):
    return tuple(
        sorted(
            erreurs,
            key=lambda e: (
                e.fichier or "",
                e.code,
                e.identifiant if e.identifiant is not None else -1,
                e.champ or "",
                e.message,
            ),
        )
    )


def valider_catalogue_v2(
    inventaire: Union[Mapping, Iterable[EntreeInventaire]],
    tranches_texte,
    *,
    noms_non_paddes_toleres: Iterable[int] = (),
    nb_agents_attendu: int = 150,
    id_min: int = 1,
    id_max: int = 1320,
) -> RapportValidationV2:
    """Valide le catalogue complet, sans E/S, toutes erreurs collectées.

    ``inventaire`` : inventaire **total** du dossier agents — mapping
    ``{nom: texte JSON brut}`` ou séquence d':class:`EntreeInventaire`
    (dossiers, symlinks, parasites et doublons de nom exact inclus).
    ``tranches_texte`` : texte JSON brut de ``slices-150.json``.
    ``noms_non_paddes_toleres`` : numéros d'agents exacts dont le nom
    non paddé devient un avertissement ; ``rapport.ok`` reste strict.

    Ne lève jamais sur des données fautives ; lève ``ValueError``
    seulement sur une configuration incohérente (tolérance ou bornes).
    """
    tolerance = _valider_parametres(
        nb_agents_attendu, id_min, id_max, noms_non_paddes_toleres
    )
    erreurs, avertissements = [], []
    features, tranches, nb_tranches = _valider_tranches(
        tranches_texte,
        nb_agents=nb_agents_attendu,
        id_min=id_min,
        id_max=id_max,
        erreurs=erreurs,
    )
    entrees = _normaliser_entrees(inventaire, erreurs)
    classifications, a_ingerer, infos = _valider_inventaire(
        entrees,
        nb_agents=nb_agents_attendu,
        tolerance=tolerance,
        erreurs=erreurs,
        avertissements=avertissements,
    )

    statuts = Counter()
    nb_lignes = 0
    occurrences = {}  # id -> [provenances]
    for entree, nom, agent, occurrence, nom_duplique in sorted(
        a_ingerer, key=lambda a: (a[1], a[3])
    ):
        lieu_prefixe = f"{nom}#{occurrence}" if nom_duplique else nom
        donnees = _parser_json_strict(entree.texte, nom, erreurs)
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
                lieu_prefixe=lieu_prefixe,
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
                occurrences.setdefault(identifiant, []).append(
                    f"{lieu_prefixe}[{index}]"
                )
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

    doublons_ids = {
        identifiant: tuple(lieux)
        for identifiant, lieux in sorted(occurrences.items())
        if len(lieux) > 1
    }
    for identifiant, lieux in doublons_ids.items():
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
                f"{len(ids_manquants)} id(s) sans ligne agent ingérée : "
                f"{list(ids_manquants)}",
            )
        )
    if ids_en_trop:  # défensif : _valider_id borne déjà la plage
        erreurs.append(
            ErreurValidation(
                "ids_en_trop", f"id(s) hors contrat : {list(ids_en_trop)}"
            )
        )

    return RapportValidationV2(
        erreurs=_tri_erreurs(erreurs),
        avertissements=_tri_erreurs(avertissements),
        inventaire=classifications,
        nb_entrees=len(entrees),
        nb_fichiers_agents=infos["nb_fichiers_agents"],
        nb_agents_tranches=nb_tranches,
        nb_lignes=nb_lignes,
        statuts=dict(sorted(statuts.items())),
        ids_manquants=ids_manquants,
        ids_en_trop=ids_en_trop,
        doublons_ids=doublons_ids,
        doublons_numeros=infos["doublons_numeros"],
        tolerance_configuree=tuple(sorted(tolerance)),
        tolerance_appliquee=infos["tolerance_appliquee"],
    )
