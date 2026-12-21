"""Alignement queue_manager <-> catalogue : régénération pure de la queue.

Cause racine traitée (mesure 2026-12-21, lecture seule) :
``docs/catalogue/queue_manager.py`` ne cherche que les noms paddés
``agent-NNN.json`` ; les 20 rapports présents mais non paddés
(``agent-18.json`` …) lui sont invisibles et comptés « manquants », et
``docs/catalogue/managers/queue.json`` réel est en plus périmé
(88 terminés / 62 manquants alors que les 150 rapports existent et que
leur contenu est conforme à ``slices-150.json``).

Ce prototype ne corrige rien sur disque : logique pure, aucune E/S.
L'appelant fournit en mémoire l'inventaire des rapports
``{nom: contenu}`` (ou une liste de paires, seule forme où un doublon
de nom est représentable) et les tranches (forme de
``slices-150.json``). En retour, soit une queue régénérée au format
exact de ``queue_manager.py`` (10 managers, zones de 15 agents,
``done`` / ``missing_reassigned_next`` / ``invalid_to_fix``), soit un
refus total et nommé — jamais une queue partielle ou devinée.

Règles fail-closed :

- noms : seuls ``agent-NNN.json`` paddés sur 3 chiffres, numéros
  1–150, sont acceptés. Non paddé, sur-paddé, casse/extension,
  chemin, numéro hors plage = refus (le renommage préalable est le
  travail du prototype ``renommage_rapports``, pas un contournement
  silencieux ici) ;
- doublons : même nom deux fois, ou même numéro porté par deux
  fichiers (``agent-18.json`` + ``agent-018.json``) = refus ;
- tranches : exactement les agents 1–150, chacun une fois, ids de
  fonctionnalités entiers uniques (dans la tranche et globalement),
  sinon refus — on ne régénère pas une queue sur une référence
  incohérente ;
- états légitimes de la queue (pas des refus, sémantique
  ``queue_manager.py`` conservée) : rapport absent =
  ``missing_reassigned_next`` ; rapport présent mais JSON illisible,
  forme inattendue ou ids différents de la tranche =
  ``invalid_to_fix`` ; ids exactement conformes = ``done``.
  Durcissement assumé par rapport à ``queue_manager.py`` : un id
  doit être un ``int`` (pas ``"5"``, ``5.0`` ni ``True`` que
  ``int(...)`` accepterait en silence).
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass

NUMEROS_CATALOGUE = tuple(range(1, 151))
AGENTS_PAR_MANAGER = 15
NOMBRE_MANAGERS = 10

_MOTIF_NOM = re.compile(r"^agent-([0-9]+)\.json$")


def nom_canonique(numero):
    """Nom paddé sur 3 chiffres, ex. ``18 -> agent-018.json``."""
    return f"agent-{numero:03d}.json"


@dataclass(frozen=True)
class ErreurAlignement:
    code: str
    fichier: str | None
    message: str

    def vers_dict(self):
        return {"code": self.code, "fichier": self.fichier,
                "message": self.message}


class QueueAlignementRefuseError(ValueError):
    """Levée par ``exiger_valide()`` ; porte le résultat complet."""

    def __init__(self, resultat):
        self.resultat = resultat
        codes = ", ".join(sorted({e.code for e in resultat.erreurs}))
        super().__init__(f"régénération de la queue refusée : {codes}")


@dataclass(frozen=True)
class ResultatAlignement:
    erreurs: tuple
    queue: dict | None  # None dès qu'un refus existe : jamais partielle

    @property
    def ok(self):
        return not self.erreurs and self.queue is not None

    def exiger_valide(self):
        """La queue régénérée, ou lève ``QueueAlignementRefuseError``."""
        if not self.ok:
            raise QueueAlignementRefuseError(self)
        return self.queue

    def queue_sha256(self):
        """SHA-256 de la queue sérialisée comme l'écrit queue_manager."""
        if self.queue is None:
            return None
        texte = json.dumps(self.queue, ensure_ascii=False, indent=1)
        return hashlib.sha256(texte.encode("utf-8")).hexdigest()

    def resume(self):
        return {
            "ok": self.ok,
            "agents_done": None if self.queue is None
                           else self.queue["agents_done"],
            "agents_missing": None if self.queue is None
                              else self.queue["agents_missing"],
            "agents_invalid": None if self.queue is None
                              else self.queue["agents_invalid"],
            "queue_sha256": self.queue_sha256(),
            "erreurs": [e.vers_dict() for e in self.erreurs],
        }


def _est_entier(valeur):
    return isinstance(valeur, int) and not isinstance(valeur, bool)


def _paires_inventaire(inventaire, erreurs):
    """Normalise l'inventaire en liste de paires, ou erreurs nommées."""
    if isinstance(inventaire, Mapping):
        return list(inventaire.items())
    if isinstance(inventaire, (str, bytes)) or inventaire is None:
        erreurs.append(ErreurAlignement(
            "inventaire_invalide", None,
            "inventaire attendu : mapping {nom: contenu} ou liste de paires"))
        return []
    try:
        entrees = list(inventaire)
    except TypeError:
        erreurs.append(ErreurAlignement(
            "inventaire_invalide", None,
            "inventaire attendu : mapping {nom: contenu} ou liste de paires"))
        return []
    paires = []
    for entree in entrees:
        if (isinstance(entree, (tuple, list)) and len(entree) == 2
                and isinstance(entree[0], str)):
            paires.append((entree[0], entree[1]))
        else:
            erreurs.append(ErreurAlignement(
                "entree_invalide", None,
                f"entrée d'inventaire illisible : {entree!r:.80}"))
    return paires


def _juger_noms(paires, erreurs):
    """Valide les noms ; retourne {numero: contenu} si tout est propre."""
    par_numero = {}
    noms_vus = {}
    for nom, contenu in paires:
        if nom in noms_vus:
            erreurs.append(ErreurAlignement(
                "doublon_nom", nom,
                f"nom présent deux fois dans l'inventaire : {nom}"))
            continue
        noms_vus[nom] = contenu
        if "/" in nom or "\\" in nom:
            erreurs.append(ErreurAlignement(
                "chemin_interdit", nom,
                f"chemin interdit, nom de fichier seul attendu : {nom}"))
            continue
        motif = _MOTIF_NOM.match(nom)
        if motif is None:
            erreurs.append(ErreurAlignement(
                "nom_non_conforme", nom,
                f"nom hors convention agent-NNN.json : {nom}"))
            continue
        chiffres = motif.group(1)
        numero = int(chiffres)
        if numero not in NUMEROS_CATALOGUE:
            erreurs.append(ErreurAlignement(
                "numero_hors_plage", nom,
                f"numéro hors plage 1–150 : {nom}"))
            continue
        if len(chiffres) < 3:
            erreurs.append(ErreurAlignement(
                "nom_non_padde", nom,
                f"nom non paddé : {nom} (attendu {nom_canonique(numero)})"))
        elif len(chiffres) > 3:
            erreurs.append(ErreurAlignement(
                "nom_sur_padde", nom,
                f"nom sur-paddé ambigu : {nom} "
                f"(attendu {nom_canonique(numero)})"))
        if not isinstance(contenu, (bytes, str)):
            erreurs.append(ErreurAlignement(
                "contenu_invalide", nom,
                f"contenu attendu en bytes ou str : {nom}"))
        if numero in par_numero:
            autre = par_numero[numero][0]
            erreurs.append(ErreurAlignement(
                "doublon_numero", nom,
                f"numéro {numero} porté par deux fichiers : "
                f"{autre} et {nom}"))
        else:
            par_numero[numero] = (nom, contenu)
    return {numero: contenu for numero, (_, contenu) in par_numero.items()}


def _juger_tranches(tranches, erreurs):
    """Valide les tranches ; retourne {agent: ids attendus triés}."""
    if isinstance(tranches, (str, bytes, Mapping)) or tranches is None:
        erreurs.append(ErreurAlignement(
            "tranches_invalides", None,
            "tranches attendues : liste de {agent, features[{id}]}"))
        return {}
    try:
        entrees = list(tranches)
    except TypeError:
        erreurs.append(ErreurAlignement(
            "tranches_invalides", None,
            "tranches attendues : liste de {agent, features[{id}]}"))
        return {}
    attendus = {}
    ids_globaux = {}
    for entree in entrees:
        if not isinstance(entree, Mapping):
            erreurs.append(ErreurAlignement(
                "tranche_invalide", None,
                f"tranche illisible : {entree!r:.80}"))
            continue
        agent = entree.get("agent")
        if not _est_entier(agent) or agent not in NUMEROS_CATALOGUE:
            erreurs.append(ErreurAlignement(
                "tranche_invalide", None,
                f"agent de tranche hors plage 1–150 : {agent!r}"))
            continue
        if agent in attendus:
            erreurs.append(ErreurAlignement(
                "doublon_tranche", nom_canonique(agent),
                f"tranche en double pour l'agent {agent}"))
            continue
        features = entree.get("features")
        if not isinstance(features, list) or not features:
            erreurs.append(ErreurAlignement(
                "tranche_invalide", nom_canonique(agent),
                f"tranche sans features pour l'agent {agent}"))
            attendus[agent] = ()
            continue
        ids = []
        for feature in features:
            fid = feature.get("id") if isinstance(feature, Mapping) else None
            if not _est_entier(fid):
                erreurs.append(ErreurAlignement(
                    "tranche_invalide", nom_canonique(agent),
                    f"id de fonctionnalité non entier (agent {agent}) : "
                    f"{fid!r}"))
                continue
            if fid in ids_globaux:
                erreurs.append(ErreurAlignement(
                    "doublon_id_tranche", nom_canonique(agent),
                    f"id {fid} présent dans les tranches des agents "
                    f"{ids_globaux[fid]} et {agent}"))
            else:
                ids_globaux[fid] = agent
            ids.append(fid)
        attendus[agent] = tuple(sorted(ids))
    manquants = [n for n in NUMEROS_CATALOGUE if n not in attendus]
    if manquants:
        erreurs.append(ErreurAlignement(
            "tranche_manquante", None,
            "tranches manquantes pour les agents : "
            + ", ".join(str(n) for n in manquants)))
    return attendus


def _ids_du_rapport(contenu):
    """Ids triés d'un rapport, ou None si illisible/non conforme de forme."""
    try:
        data = json.loads(contenu)
    except (ValueError, TypeError):
        return None
    if isinstance(data, list):
        lignes = data
    elif isinstance(data, Mapping):
        lignes = data.get("features", data.get("entries"))
        if not isinstance(lignes, list):
            return None
    else:
        return None
    ids = []
    for ligne in lignes:
        if not isinstance(ligne, Mapping) or not _est_entier(ligne.get("id")):
            return None
        ids.append(ligne["id"])
    return tuple(sorted(ids))


def regenerer_queue(inventaire, tranches):
    """Régénère la queue des 10 managers, ou refuse (fail-closed).

    ``inventaire`` : mapping ``{nom: contenu}`` ou liste de paires
    ``(nom, contenu)`` — noms ``agent-NNN.json`` uniquement.
    ``tranches`` : liste au format ``slices-150.json``.
    Aucune E/S ; les entrées ne sont pas mutées.
    """
    erreurs = []
    paires = _paires_inventaire(inventaire, erreurs)
    rapports = _juger_noms(paires, erreurs)
    attendus = _juger_tranches(tranches, erreurs)
    if erreurs:
        erreurs.sort(key=lambda e: (e.fichier or "", e.code, e.message))
        return ResultatAlignement(erreurs=tuple(erreurs), queue=None)

    managers = []
    for m in range(NOMBRE_MANAGERS):
        zone = NUMEROS_CATALOGUE[m * AGENTS_PAR_MANAGER:
                                  (m + 1) * AGENTS_PAR_MANAGER]
        done, missing, invalid = [], [], []
        for numero in zone:
            if numero not in rapports:
                missing.append(numero)
            elif _ids_du_rapport(rapports[numero]) == attendus[numero]:
                done.append(numero)
            else:
                invalid.append(numero)
        managers.append({
            "manager": m + 1,
            "zone_agents": [zone[0], zone[-1]],
            "done": done,
            "missing_reassigned_next": missing,
            "invalid_to_fix": invalid,
            "next_task": ("audit qualité" if not missing and not invalid
                          else "relancer agents manquants/invalides"),
        })
    queue = {
        "managers": managers,
        "agents_done": sum(len(m["done"]) for m in managers),
        "agents_missing": sum(len(m["missing_reassigned_next"])
                               for m in managers),
        "agents_invalid": sum(len(m["invalid_to_fix"]) for m in managers),
    }
    return ResultatAlignement(erreurs=(), queue=queue)
