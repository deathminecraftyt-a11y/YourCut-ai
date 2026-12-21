"""Builder matrice v2 — logique pure, fail-closed, rendu sans perte.

Prototype du plan ``docs/catalogue/plan-build-matrix.md`` (étapes 0, 2, 3).
Aucune E/S : l'appelant fournit les textes JSON bruts (rapports agents +
``slices-150.json``) et reçoit soit un Markdown complet, soit ``None`` avec
toutes les erreurs collectées. Il ne peut donc ni écraser une bonne matrice
ni ingérer un fichier à moitié : un fichier fautif est rejeté en bloc
(ingestion tout-ou-rien), et le moindre écart interdit tout rendu.

Rendu sans perte (contrairement à ``build_matrix.py`` : troncature 160
caractères, ``|`` -> ``/``, ``created_files`` absent) :

- aucun champ tronqué, ``evidence``/``next_action``/``ai_tool`` complets ;
- échappement réversible des cellules (voir :func:`echapper_cellule` /
  :func:`decoder_cellule`) : ``\\`` -> ``\\\\``, ``|`` -> ``\\|``,
  CR/LF/TAB -> ``\\r``/``\\n``/``\\t`` littéraux, tableau toujours intact ;
- ``created_files`` complet, encodé en JSON dans la cellule (``[]`` si vide,
  jamais une cellule blanche ambiguë) ;
- déterminisme : aucun horodatage, tris explicites partout (fichiers,
  domaines par préfixe numérique, lignes par id, totaux par statut),
  l'ordre d'entrée du mapping et des lignes ne change pas la sortie ;
- provenance : SHA256 canoniques (contenu trié, insensibles à l'ordre
  d'entrée et au formatage) des tranches et des rapports ingérés.

Contrat gelé (plan §0) : noms canoniques ``agent-NNN.json`` paddés,
schéma fermé à 8 champs, ids ``int`` stricts sans coercition, vocabulaire
fermé de 5 statuts (``en_attente_agent`` réservé au générateur, interdit
dans les JSON). Conséquence assumée : sur l'arbre réel actuel, les 20
fichiers non paddés font échouer la construction (``ok=False``,
``markdown=None``) tant que le renommage coordonné du plan §0.4 n'a pas
eu lieu — aucun mode dégradé silencieux, pas d'``--allow-partial`` ici.
"""

from __future__ import annotations

import hashlib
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
STATUT_RESERVE = "en_attente_agent"
CHAMPS_LIGNE = frozenset(
    {
        "id",
        "domain",
        "name",
        "status",
        "evidence",
        "ai_tool",
        "next_action",
        "created_files",
    }
)
CHAMPS_TEXTE = ("domain", "name", "evidence", "ai_tool", "next_action")
_CHAMPS_TRANCHE = frozenset({"agent", "skill", "skill2", "features"})
_CHAMPS_FEATURE = frozenset({"id", "domain", "name"})

_RE_NOM_CANONIQUE = re.compile(r"^agent-(\d{3})\.json$")
_RE_NOM_AGENT = re.compile(r"^agent-(\d+)\.json$")
_RE_DOMAINE = re.compile(r"^(\d+)\. \S")
_RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")

_ECHEC_PARSING = object()


@dataclass(frozen=True)
class ErreurValidation:
    """Une erreur nommée : code stable + localisation quand elle existe."""

    code: str
    message: str
    fichier: Optional[str] = None
    agent: Optional[int] = None
    id: Optional[int] = None
    champ: Optional[str] = None
    provenance: tuple = ()

    def vers_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "fichier": self.fichier,
            "agent": self.agent,
            "id": self.id,
            "champ": self.champ,
            "provenance": list(self.provenance),
        }


class ConstructionMatriceError(ValueError):
    """Levée par ``ResultatConstruction.exiger_valide()`` ; porte le résultat."""

    def __init__(self, resultat: "ResultatConstruction") -> None:
        self.resultat = resultat
        codes = ", ".join(sorted({e.code for e in resultat.erreurs}))
        super().__init__(
            f"construction refusée (fail-closed) : "
            f"{len(resultat.erreurs)} erreur(s) [{codes}]"
        )


@dataclass(frozen=True)
class ResultatConstruction:
    """Résultat tout-ou-rien : ``markdown`` est ``None`` dès qu'une erreur existe."""

    ok: bool
    erreurs: tuple
    markdown: Optional[str]
    total_attendu: int
    nb_fichiers: int
    nb_agents_tranches: int
    lignes_ingerees: int
    ids_manquants: tuple
    ids_en_trop: tuple
    doublons: tuple  # tuple de (id, provenance tuple), trié par id
    statuts: dict  # comptes des lignes ingérées (toutes si ok)
    created_files_total: int  # entrées des lignes ingérées

    def exiger_valide(self) -> str:
        """Retourne le Markdown ou lève ``ConstructionMatriceError``."""
        if not self.ok or self.markdown is None:
            raise ConstructionMatriceError(self)
        return self.markdown

    def resume(self) -> dict:
        """Dict sérialisable JSON, déterministe (clés et listes triées)."""
        return {
            "ok": self.ok,
            "total_attendu": self.total_attendu,
            "nb_fichiers": self.nb_fichiers,
            "nb_agents_tranches": self.nb_agents_tranches,
            "lignes_ingerees": self.lignes_ingerees,
            "ids_manquants": list(self.ids_manquants),
            "ids_en_trop": list(self.ids_en_trop),
            "doublons": [
                {"id": i, "provenance": list(p)} for i, p in self.doublons
            ],
            "statuts": {k: self.statuts[k] for k in sorted(self.statuts)},
            "created_files_total": self.created_files_total,
            "markdown_sha256": (
                hashlib.sha256(self.markdown.encode("utf-8")).hexdigest()
                if self.markdown is not None
                else None
            ),
            "erreurs": [e.vers_dict() for e in self.erreurs],
        }


# --------------------------------------------------------------------------
# Échappement réversible des cellules
# --------------------------------------------------------------------------

def echapper_cellule(texte: str) -> str:
    """Encode une cellule sans perte : décodable par :func:`decoder_cellule`."""
    return (
        texte.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def decoder_cellule(cellule: str) -> str:
    """Inverse exact d':func:`echapper_cellule` (preuve du « sans perte »)."""
    sortie = []
    i = 0
    while i < len(cellule):
        c = cellule[i]
        if c == "\\" and i + 1 < len(cellule):
            suivant = cellule[i + 1]
            sortie.append(
                {"\\": "\\", "|": "|", "r": "\r", "n": "\n", "t": "\t"}.get(
                    suivant, "\\" + suivant
                )
            )
            i += 2
        else:
            sortie.append(c)
            i += 1
    return "".join(sortie)


# --------------------------------------------------------------------------
# Parsing JSON strict
# --------------------------------------------------------------------------

class _CleDupliquee(Exception):
    def __init__(self, cle: str) -> None:
        self.cle = cle


def _objet_sans_doublon(paires):
    objet = {}
    for cle, valeur in paires:
        if cle in objet:
            raise _CleDupliquee(cle)
        objet[cle] = valeur
    return objet


def _parser_json_strict(texte, fichier, erreurs):
    """Parse ou enregistre une erreur nommée ; retourne _ECHEC_PARSING si KO."""
    if texte.startswith("\ufeff"):
        erreurs.append(
            ErreurValidation(
                "bom_interdit",
                "BOM UTF-8 en tête de fichier (rejeté, plan §2.10)",
                fichier=fichier,
            )
        )
        return _ECHEC_PARSING
    try:
        return json.loads(texte, object_pairs_hook=_objet_sans_doublon)
    except _CleDupliquee as exc:
        erreurs.append(
            ErreurValidation(
                "cle_json_dupliquee",
                f"clé JSON dupliquée {exc.cle!r} (la dernière écraserait "
                "les précédentes en silence)",
                fichier=fichier,
                champ=exc.cle,
            )
        )
    except (ValueError, RecursionError) as exc:
        erreurs.append(
            ErreurValidation(
                "json_illisible", f"JSON illisible : {exc}", fichier=fichier
            )
        )
    return _ECHEC_PARSING


def _texte_valide(valeur) -> bool:
    return (
        isinstance(valeur, str)
        and valeur != ""
        and valeur == valeur.strip()
    )


def _decrire(valeur) -> str:
    """Description courte et déterministe d'une valeur fautive."""
    if isinstance(valeur, bool) or valeur is None or isinstance(
        valeur, (int, float)
    ):
        return f"{type(valeur).__name__} {valeur!r}"
    if isinstance(valeur, str):
        return f"str {valeur!r}"
    return type(valeur).__name__


# --------------------------------------------------------------------------
# Validation des tranches (slices)
# --------------------------------------------------------------------------

@dataclass
class _Tranches:
    # id -> {"domain": str, "name": str, "agent": int}
    attendus: dict = field(default_factory=dict)
    # agent -> set(ids)
    par_agent: dict = field(default_factory=dict)
    nb_agents: int = 0


def _valider_tranches(texte, nb_agents_attendu, id_min, id_max, erreurs):
    tranches = _Tranches()
    data = _parser_json_strict(texte, "slices-150.json", erreurs)
    if data is _ECHEC_PARSING:
        return tranches
    if not isinstance(data, list):
        erreurs.append(
            ErreurValidation(
                "forme_tranches_invalide",
                f"tranches : liste attendue, reçu {_decrire(data)}",
                fichier="slices-150.json",
            )
        )
        return tranches
    if len(data) != nb_agents_attendu:
        erreurs.append(
            ErreurValidation(
                "nb_agents_tranches",
                f"tranches : {nb_agents_attendu} agents attendus, "
                f"{len(data)} reçus",
                fichier="slices-150.json",
            )
        )
    agents_vus = {}  # agent -> provenance
    ids_vus = {}  # id -> [provenance]
    for index, tranche in enumerate(data):
        lieu = f"slices-150.json[{index}]"
        if not isinstance(tranche, dict):
            erreurs.append(
                ErreurValidation(
                    "tranche_non_objet",
                    f"tranche non-objet : {_decrire(tranche)}",
                    fichier="slices-150.json",
                    provenance=(lieu,),
                )
            )
            continue
        if set(tranche) != _CHAMPS_TRANCHE:
            erreurs.append(
                ErreurValidation(
                    "schema_tranche",
                    f"champs tranche attendus {sorted(_CHAMPS_TRANCHE)}, "
                    f"reçus {sorted(tranche)}",
                    fichier="slices-150.json",
                    provenance=(lieu,),
                )
            )
            continue
        agent = tranche["agent"]
        if type(agent) is not int or not (1 <= agent <= nb_agents_attendu):
            erreurs.append(
                ErreurValidation(
                    "agent_tranche_invalide",
                    f"agent int strict 1..{nb_agents_attendu} attendu, "
                    f"reçu {_decrire(agent)} (aucune coercition)",
                    fichier="slices-150.json",
                    champ="agent",
                    provenance=(lieu,),
                )
            )
            continue
        if agent in agents_vus:
            erreurs.append(
                ErreurValidation(
                    "doublon_agent_tranche",
                    f"agent {agent} en double dans les tranches",
                    fichier="slices-150.json",
                    agent=agent,
                    provenance=(agents_vus[agent], lieu),
                )
            )
            continue
        agents_vus[agent] = lieu
        for champ in ("skill", "skill2"):
            if not _texte_valide(tranche[champ]):
                erreurs.append(
                    ErreurValidation(
                        "champ_texte_invalide",
                        f"{champ} : str non vide sans espaces de bord "
                        f"attendue, reçu {_decrire(tranche[champ])}",
                        fichier="slices-150.json",
                        agent=agent,
                        champ=champ,
                        provenance=(lieu,),
                    )
                )
        features = tranche["features"]
        if not isinstance(features, list) or not features:
            erreurs.append(
                ErreurValidation(
                    "features_invalides",
                    f"features : liste non vide attendue, reçu "
                    f"{_decrire(features)}",
                    fichier="slices-150.json",
                    agent=agent,
                    champ="features",
                    provenance=(lieu,),
                )
            )
            tranches.par_agent[agent] = set()
            continue
        ids_agent = set()
        for j, feature in enumerate(features):
            flieu = f"{lieu}.features[{j}]"
            if not isinstance(feature, dict) or set(feature) != _CHAMPS_FEATURE:
                erreurs.append(
                    ErreurValidation(
                        "schema_feature",
                        f"feature : objet {sorted(_CHAMPS_FEATURE)} attendu, "
                        f"reçu {_decrire(feature)}"
                        + (
                            f" champs {sorted(feature)}"
                            if isinstance(feature, dict)
                            else ""
                        ),
                        fichier="slices-150.json",
                        agent=agent,
                        provenance=(flieu,),
                    )
                )
                continue
            fid = feature["id"]
            if type(fid) is not int or not (id_min <= fid <= id_max):
                erreurs.append(
                    ErreurValidation(
                        "id_tranche_invalide",
                        f"id int strict {id_min}..{id_max} attendu, reçu "
                        f"{_decrire(fid)} (aucune coercition)",
                        fichier="slices-150.json",
                        agent=agent,
                        champ="id",
                        provenance=(flieu,),
                    )
                )
                continue
            if not _texte_valide(feature["name"]):
                erreurs.append(
                    ErreurValidation(
                        "champ_texte_invalide",
                        f"name : str non vide sans espaces de bord attendue, "
                        f"reçu {_decrire(feature['name'])}",
                        fichier="slices-150.json",
                        agent=agent,
                        id=fid,
                        champ="name",
                        provenance=(flieu,),
                    )
                )
                continue
            if not _texte_valide(feature["domain"]) or not _RE_DOMAINE.match(
                feature["domain"]
            ):
                erreurs.append(
                    ErreurValidation(
                        "domaine_invalide",
                        f"domain au format 'N. …' attendu, reçu "
                        f"{_decrire(feature['domain'])}",
                        fichier="slices-150.json",
                        agent=agent,
                        id=fid,
                        champ="domain",
                        provenance=(flieu,),
                    )
                )
                continue
            ids_vus.setdefault(fid, []).append(flieu)
            ids_agent.add(fid)
            if fid not in tranches.attendus:
                tranches.attendus[fid] = {
                    "domain": feature["domain"],
                    "name": feature["name"],
                    "agent": agent,
                }
        tranches.par_agent[agent] = ids_agent
    tranches.nb_agents = len(agents_vus)
    for fid in sorted(ids_vus):
        if len(ids_vus[fid]) > 1:
            erreurs.append(
                ErreurValidation(
                    "doublon_id_tranche",
                    f"id {fid} en double dans les tranches",
                    fichier="slices-150.json",
                    id=fid,
                    provenance=tuple(sorted(ids_vus[fid])),
                )
            )
    manquants = sorted(set(range(id_min, id_max + 1)) - set(ids_vus))
    if manquants:
        erreurs.append(
            ErreurValidation(
                "ids_tranches_manquants",
                f"ids absents des tranches : {manquants}",
                fichier="slices-150.json",
            )
        )
    agents_manquants = sorted(
        set(range(1, nb_agents_attendu + 1)) - set(agents_vus)
    )
    if agents_manquants:
        erreurs.append(
            ErreurValidation(
                "agents_tranches_manquants",
                f"agents absents des tranches : {agents_manquants}",
                fichier="slices-150.json",
            )
        )
    return tranches


# --------------------------------------------------------------------------
# Validation d'un rapport agent (tout-ou-rien)
# --------------------------------------------------------------------------

def _valider_ligne(ligne, fichier, agent, index, tranches, id_min, id_max,
                   erreurs, occurrences):
    """Valide une ligne ; retourne la ligne si elle est saine, sinon None."""
    lieu = f"{fichier}[{index}]"
    avant = len(erreurs)
    if not isinstance(ligne, dict):
        erreurs.append(
            ErreurValidation(
                "ligne_non_objet",
                f"ligne non-objet : {_decrire(ligne)}",
                fichier=fichier,
                agent=agent,
                provenance=(lieu,),
            )
        )
        return None
    if set(ligne) != CHAMPS_LIGNE:
        erreurs.append(
            ErreurValidation(
                "schema_ligne",
                f"champs attendus {sorted(CHAMPS_LIGNE)}, "
                f"reçus {sorted(ligne)}",
                fichier=fichier,
                agent=agent,
                provenance=(lieu,),
            )
        )
        # On continue sur les champs présents pour collecter les autres
        # erreurs (id, statut…) au lieu de s'arrêter au premier écart.
    fid = ligne.get("id")
    id_valide = type(fid) is int and id_min <= fid <= id_max
    if "id" in ligne and not id_valide:
        erreurs.append(
            ErreurValidation(
                "id_invalide",
                f"id int strict {id_min}..{id_max} attendu, reçu "
                f"{_decrire(fid)} (aucune coercition : true/1.9/'7' rejetés)",
                fichier=fichier,
                agent=agent,
                champ="id",
                provenance=(lieu,),
            )
        )
    if id_valide:
        occurrences.setdefault(fid, []).append(lieu)
    for champ in CHAMPS_TEXTE:
        if champ in ligne and not _texte_valide(ligne[champ]):
            erreurs.append(
                ErreurValidation(
                    "champ_texte_invalide",
                    f"{champ} : str non vide sans espaces de bord attendue, "
                    f"reçu {_decrire(ligne[champ])}",
                    fichier=fichier,
                    agent=agent,
                    id=fid if id_valide else None,
                    champ=champ,
                    provenance=(lieu,),
                )
            )
    if "status" in ligne:
        statut = ligne["status"]
        if statut == STATUT_RESERVE:
            erreurs.append(
                ErreurValidation(
                    "statut_reserve",
                    f"statut {STATUT_RESERVE!r} réservé au générateur, "
                    "interdit dans les rapports",
                    fichier=fichier,
                    agent=agent,
                    id=fid if id_valide else None,
                    champ="status",
                    provenance=(lieu,),
                )
            )
        elif not isinstance(statut, str) or statut not in STATUTS_AUTORISES:
            erreurs.append(
                ErreurValidation(
                    "statut_invalide",
                    f"statut hors vocabulaire fermé "
                    f"{sorted(STATUTS_AUTORISES)} : {_decrire(statut)}",
                    fichier=fichier,
                    agent=agent,
                    id=fid if id_valide else None,
                    champ="status",
                    provenance=(lieu,),
                )
            )
    if "created_files" in ligne:
        cf = ligne["created_files"]
        if not isinstance(cf, list) or any(not _texte_valide(x) for x in cf):
            erreurs.append(
                ErreurValidation(
                    "created_files_invalide",
                    "created_files : liste de str non vides sans espaces "
                    f"de bord attendue (liste vide acceptée), reçu "
                    f"{_decrire(cf)}",
                    fichier=fichier,
                    agent=agent,
                    id=fid if id_valide else None,
                    champ="created_files",
                    provenance=(lieu,),
                )
            )
        elif len(set(cf)) != len(cf):
            erreurs.append(
                ErreurValidation(
                    "created_files_doublon",
                    "created_files contient des doublons",
                    fichier=fichier,
                    agent=agent,
                    id=fid if id_valide else None,
                    champ="created_files",
                    provenance=(lieu,),
                )
            )
    if id_valide and fid in tranches.attendus:
        attendu = tranches.attendus[fid]
        for champ in ("name", "domain"):
            if champ in ligne and ligne[champ] != attendu[champ]:
                erreurs.append(
                    ErreurValidation(
                        "divergence_tranche",
                        f"{champ} diverge des tranches : rapport "
                        f"{ligne[champ]!r} != tranches {attendu[champ]!r}",
                        fichier=fichier,
                        agent=agent,
                        id=fid,
                        champ=champ,
                        provenance=(lieu,),
                    )
                )
    return ligne if len(erreurs) == avant else None


# --------------------------------------------------------------------------
# Rendu déterministe sans perte
# --------------------------------------------------------------------------

def _sha_canonique(objet) -> str:
    """SHA256 du JSON canonique (clés triées) : insensible à l'ordre
    d'entrée et au formatage, sensible à tout changement de contenu."""
    return hashlib.sha256(
        json.dumps(
            objet, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _rendre(lignes_par_id, tranches, nb_fichiers, source_sha256, total):
    statuts = Counter(l["status"] for l in lignes_par_id.values())
    sha_tranches = _sha_canonique(
        [
            {"id": fid, **tranches.attendus[fid]}
            for fid in sorted(tranches.attendus)
        ]
    )
    condense = _sha_canonique(
        [lignes_par_id[fid] for fid in sorted(lignes_par_id)]
    )
    lignes = [
        f"# Matrice de couverture YourCut — {total} fonctionnalités",
        "",
        "Générée sans perte par `matrix_builder_v2` (logique pure, "
        "fail-closed) : aucun champ tronqué, `created_files` complet. "
        "Échappement réversible des cellules : `\\\\` = antislash, "
        "`\\|` = barre verticale, `\\r`/`\\n`/`\\t` = CR/LF/TAB ; "
        "`created_files` est du JSON dans la cellule.",
        "",
        f"- Tranches `slices-150.json` (contenu canonique) "
        f"SHA256 `{sha_tranches}`",
        f"- Condensé canonique des {nb_fichiers} rapports ingérés "
        f"SHA256 `{condense}`",
    ]
    if source_sha256 is not None:
        lignes.append(f"- Catalogue source SHA256 `{source_sha256}`")
    lignes += ["", "## Totaux", ""]
    lignes += [f"- {k} : {statuts[k]}" for k in sorted(statuts)]
    lignes.append("")
    par_domaine = {}
    for fid in sorted(lignes_par_id):
        par_domaine.setdefault(tranches.attendus[fid]["domain"], []).append(fid)
    for domaine in sorted(
        par_domaine, key=lambda d: (int(d.split(".")[0]), d)
    ):
        lignes += [
            f"## {domaine}",
            "",
            "| id | fonctionnalité | statut | outil IA | preuve | "
            "prochaine action | fichiers créés | agent |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for fid in par_domaine[domaine]:
            ligne = lignes_par_id[fid]
            attendu = tranches.attendus[fid]
            cellules = [
                str(fid),
                echapper_cellule(attendu["name"]),
                echapper_cellule(ligne["status"]),
                echapper_cellule(ligne["ai_tool"]),
                echapper_cellule(ligne["evidence"]),
                echapper_cellule(ligne["next_action"]),
                echapper_cellule(
                    json.dumps(
                        ligne["created_files"],
                        ensure_ascii=False,
                        separators=(", ", ": "),
                    )
                ),
                f"agent {attendu['agent']}",
            ]
            lignes.append("| " + " | ".join(cellules) + " |")
        lignes.append("")
    return "\n".join(lignes)


# --------------------------------------------------------------------------
# Point d'entrée
# --------------------------------------------------------------------------

def construire_matrice(
    fichiers,
    tranches_texte,
    *,
    source_sha256=None,
    nb_agents_attendu=150,
    id_min=1,
    id_max=1320,
) -> ResultatConstruction:
    """Construit la matrice ou refuse (fail-closed), sans aucune E/S.

    ``fichiers`` : mapping ``{nom: texte JSON brut}`` des rapports agents.
    ``tranches_texte`` : texte JSON brut de ``slices-150.json``.
    Toute erreur => ``ok=False`` et ``markdown=None`` ; toutes les erreurs
    sont collectées en une passe, aucune entrée fautive ne fait planter.
    """
    erreurs = []

    def _refus(nb_fichiers=0, nb_agents_tranches=0, lignes_ingerees=0,
               ids_manquants=(), ids_en_trop=(), doublons=(), statuts=None,
               created_files_total=0):
        erreurs_triees = tuple(
            sorted(
                erreurs,
                key=lambda e: (
                    e.fichier or "",
                    e.code,
                    e.id if e.id is not None else -1,
                    e.agent if e.agent is not None else -1,
                    e.champ or "",
                    e.message,
                    e.provenance,
                ),
            )
        )
        return ResultatConstruction(
            ok=False,
            erreurs=erreurs_triees,
            markdown=None,
            total_attendu=(
                id_max - id_min + 1
                if type(id_min) is int and type(id_max) is int
                else 0
            ),
            nb_fichiers=nb_fichiers,
            nb_agents_tranches=nb_agents_tranches,
            lignes_ingerees=lignes_ingerees,
            ids_manquants=tuple(ids_manquants),
            ids_en_trop=tuple(ids_en_trop),
            doublons=tuple(doublons),
            statuts=dict(statuts or {}),
            created_files_total=created_files_total,
        )

    # --- paramètres et entrées absurdes : erreur nommée, jamais de crash ---
    for nom_param, valeur in (
        ("nb_agents_attendu", nb_agents_attendu),
        ("id_min", id_min),
        ("id_max", id_max),
    ):
        if type(valeur) is not int or valeur < 1:
            erreurs.append(
                ErreurValidation(
                    "parametre_invalide",
                    f"{nom_param} : int strict >= 1 attendu, reçu "
                    f"{_decrire(valeur)}",
                    champ=nom_param,
                )
            )
    if (
        type(id_min) is int
        and type(id_max) is int
        and id_max < id_min
    ):
        erreurs.append(
            ErreurValidation(
                "parametre_invalide",
                f"id_max ({id_max}) < id_min ({id_min})",
                champ="id_max",
            )
        )
    if source_sha256 is not None and not (
        isinstance(source_sha256, str) and _RE_SHA256.match(source_sha256)
    ):
        erreurs.append(
            ErreurValidation(
                "source_sha256_invalide",
                f"source_sha256 : 64 hex minuscules attendus, reçu "
                f"{_decrire(source_sha256)}",
                champ="source_sha256",
            )
        )
    if not isinstance(fichiers, Mapping):
        erreurs.append(
            ErreurValidation(
                "entree_invalide",
                f"fichiers : mapping nom->texte attendu, reçu "
                f"{_decrire(fichiers)}",
            )
        )
        return _refus()
    for nom, texte in fichiers.items():
        if not isinstance(nom, str) or not isinstance(texte, str):
            erreurs.append(
                ErreurValidation(
                    "entree_invalide",
                    f"fichier {_decrire(nom)} : nom et texte str attendus, "
                    f"texte reçu {_decrire(texte)}",
                )
            )
    if not isinstance(tranches_texte, str):
        erreurs.append(
            ErreurValidation(
                "entree_invalide",
                f"tranches_texte : str attendu, reçu "
                f"{_decrire(tranches_texte)}",
                fichier="slices-150.json",
            )
        )
    if erreurs:
        return _refus(nb_fichiers=len(fichiers))

    # --- tranches d'abord : si elles sont fautives, rien n'est ingéré ---
    erreurs_tranches = []
    tranches = _valider_tranches(
        tranches_texte, nb_agents_attendu, id_min, id_max, erreurs_tranches
    )
    tranches_saines = not erreurs_tranches
    erreurs.extend(erreurs_tranches)

    # --- inventaire des fichiers ---
    agents_fichiers = {}  # agent -> nom canonique
    for nom in sorted(fichiers):
        canonique = _RE_NOM_CANONIQUE.match(nom)
        if canonique:
            agent = int(canonique.group(1))
            if not (1 <= agent <= nb_agents_attendu):
                erreurs.append(
                    ErreurValidation(
                        "agent_hors_plage",
                        f"agent {agent} hors 1..{nb_agents_attendu}",
                        fichier=nom,
                        agent=agent,
                    )
                )
            elif agent in agents_fichiers:
                erreurs.append(
                    ErreurValidation(
                        "doublon_agent_fichier",
                        f"agent {agent} déjà fourni par "
                        f"{agents_fichiers[agent]}",
                        fichier=nom,
                        agent=agent,
                        provenance=(agents_fichiers[agent], nom),
                    )
                )
            else:
                agents_fichiers[agent] = nom
            continue
        non_padde = _RE_NOM_AGENT.match(nom)
        if non_padde:
            agent = int(non_padde.group(1))
            erreurs.append(
                ErreurValidation(
                    "nom_non_padde",
                    f"nom non paddé : {nom} attendu sous la forme "
                    f"agent-{agent:03d}.json (renommage plan §0.4, "
                    "aucune tolérance silencieuse)",
                    fichier=nom,
                    agent=agent,
                )
            )
            # Le numéro compte pour l'inventaire (pas de faux « manquant »
            # en plus), mais le fichier ne sera pas ingéré.
            agents_fichiers.setdefault(agent, nom)
        else:
            erreurs.append(
                ErreurValidation(
                    "nom_invalide",
                    f"nom de rapport invalide : {nom!r} "
                    "(agent-NNN.json attendu)",
                    fichier=nom,
                )
            )
    if len(fichiers) != nb_agents_attendu:
        erreurs.append(
            ErreurValidation(
                "nb_fichiers",
                f"{nb_agents_attendu} rapports attendus, "
                f"{len(fichiers)} reçus",
            )
        )
    agents_manquants = sorted(
        set(range(1, nb_agents_attendu + 1)) - set(agents_fichiers)
    )
    if agents_manquants:
        erreurs.append(
            ErreurValidation(
                "agents_manquants",
                f"rapports manquants pour les agents : {agents_manquants}",
            )
        )

    # --- rapports : validation complète, ingestion tout-ou-rien par fichier ---
    occurrences = {}  # id -> [lieux] (toutes, même fichiers rejetés)
    lignes_ingerees = {}  # id -> ligne, fichiers sains uniquement
    for nom in sorted(fichiers):
        canonique = _RE_NOM_CANONIQUE.match(nom)
        if not canonique:
            continue  # déjà signalé ; jamais ingéré
        agent = int(canonique.group(1))
        if not (1 <= agent <= nb_agents_attendu):
            continue
        if agents_fichiers.get(agent) != nom:
            continue  # doublon d'agent déjà signalé
        erreurs_fichier = []
        data = _parser_json_strict(fichiers[nom], nom, erreurs_fichier)
        lignes_saines = []
        ids_fichier = []
        if data is not _ECHEC_PARSING:
            if not isinstance(data, list):
                erreurs_fichier.append(
                    ErreurValidation(
                        "forme_fichier_invalide",
                        f"liste JSON attendue (formes features/entries "
                        f"refusées), reçu {_decrire(data)}",
                        fichier=nom,
                        agent=agent,
                    )
                )
            else:
                for index, ligne in enumerate(data):
                    saine = _valider_ligne(
                        ligne, nom, agent, index, tranches, id_min, id_max,
                        erreurs_fichier, occurrences,
                    )
                    if isinstance(ligne, dict) and type(ligne.get("id")) is int \
                            and id_min <= ligne["id"] <= id_max:
                        ids_fichier.append(ligne["id"])
                    if saine is not None:
                        lignes_saines.append(saine)
                if len(ids_fichier) != len(set(ids_fichier)):
                    erreurs_fichier.append(
                        ErreurValidation(
                            "doublon_id_fichier",
                            "ids en double dans le fichier : "
                            f"{sorted(i for i in set(ids_fichier) if ids_fichier.count(i) > 1)}",
                            fichier=nom,
                            agent=agent,
                        )
                    )
                # Affectation exacte à la tranche de l'agent du nom de fichier.
                if tranches_saines and agent in tranches.par_agent:
                    attendus = tranches.par_agent[agent]
                    recus = set(ids_fichier)
                    if recus != attendus:
                        erreurs_fichier.append(
                            ErreurValidation(
                                "affectation_tranche",
                                f"ids du fichier != tranche agent {agent} : "
                                f"manquants {sorted(attendus - recus)}, "
                                f"en trop {sorted(recus - attendus)}",
                                fichier=nom,
                                agent=agent,
                            )
                        )
        erreurs.extend(erreurs_fichier)
        # Tout-ou-rien : un fichier avec la moindre erreur n'ingère rien,
        # et si les tranches sont fautives, rien n'est ingéré du tout.
        if tranches_saines and not erreurs_fichier:
            for ligne in lignes_saines:
                lignes_ingerees[ligne["id"]] = ligne

    doublons = tuple(
        (fid, tuple(sorted(lieux)))
        for fid, lieux in sorted(occurrences.items())
        if len(lieux) > 1
    )
    for fid, provenance in doublons:
        erreurs.append(
            ErreurValidation(
                "doublon_id",
                f"id {fid} en double : {list(provenance)} "
                "(aucun écrasement silencieux)",
                id=fid,
                provenance=provenance,
            )
        )
    ids_recus = set(occurrences)
    ids_manquants = sorted(set(range(id_min, id_max + 1)) - ids_recus)
    ids_en_trop = sorted(ids_recus - set(range(id_min, id_max + 1)))

    statuts = Counter(l["status"] for l in lignes_ingerees.values())
    created_total = sum(len(l["created_files"]) for l in lignes_ingerees.values())

    if erreurs:
        return _refus(
            nb_fichiers=len(fichiers),
            nb_agents_tranches=tranches.nb_agents,
            lignes_ingerees=len(lignes_ingerees),
            ids_manquants=ids_manquants,
            ids_en_trop=ids_en_trop,
            doublons=doublons,
            statuts=statuts,
            created_files_total=created_total,
        )

    markdown = _rendre(
        lignes_ingerees, tranches, len(fichiers), source_sha256,
        id_max - id_min + 1,
    )
    return ResultatConstruction(
        ok=True,
        erreurs=(),
        markdown=markdown,
        total_attendu=id_max - id_min + 1,
        nb_fichiers=len(fichiers),
        nb_agents_tranches=tranches.nb_agents,
        lignes_ingerees=len(lignes_ingerees),
        ids_manquants=(),
        ids_en_trop=(),
        doublons=(),
        statuts=dict(statuts),
        created_files_total=created_total,
    )
