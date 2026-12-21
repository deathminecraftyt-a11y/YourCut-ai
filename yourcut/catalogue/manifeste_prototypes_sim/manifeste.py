"""Prototype — manifeste des prototypes catalogue SIMULÉ (logique pure).

Modélise le manifeste déclaratif proposé par
``docs/catalogue/plan-archivage-prototypes.md`` (§2 statuts, §5 schéma)
**sans aucun scan réel** : l'inventaire attendu et les ``sha256_arbre``
sont des *déclarations* fournies en entrée par l'appelant. Ce module ne
lit ni le disque, ni git, ni le réseau ; il ne calcule aucun hash de
fichier réel. Il contrôle uniquement la cohérence interne des
déclarations :

1. **Statuts** — exactement quatre : ``canonique`` (retenu pour
   intégration, seul à recevoir du travail), ``gele`` (conservé en
   place, ne pas étendre), ``archive`` (gelé *et* déplacé hors du
   chemin actif), ``reservoir`` (matière première à puiser, gelé en
   bloc). Les formes accentuées (``gelé``, ``archivé``, ``réservoir``)
   sont normalisées ; tout autre statut est refusé.
2. **Couverture** — confrontation du manifeste à un inventaire déclaré :
   chaque chemin attendu classé exactement une fois (100 % exigé),
   aucun chemin fantôme, inventaire vide refusé (fail-closed : une
   couverture indéfinie n'est jamais « 100 % »).
3. **Refus des doublons** — même chemin déclaré deux fois (après
   normalisation), même ``sha256_arbre`` pour deux chemins distincts
   (copie de contenu), deux canoniques pour une même ``fonction``,
   clés JSON dupliquées à l'analyse, doublons dans l'inventaire.
4. **Hash déclarés** — format SHA-256 hexadécimal minuscule strict,
   hash tout-zéro (placeholder) refusé ; comparaison pure à des hash
   « observés » eux aussi fournis en entrée : un gelé/archivé/réservoir
   dont le hash a changé est une alerte, un canonique qui évolue est
   un avertissement, une observation manquante pour un statut figé
   est une violation (fail-closed).
5. **Cohérence des renvois** — ``remplace_par`` doit exister dans le
   manifeste, ne pas être soi-même, ne pas former de cycle et pointer
   un canonique ; un gel ``doublon-version`` exige ``remplace_par`` ;
   ``diff_requis_avant_gel=True`` interdit tout statut figé (le diff
   doit être fait et consigné d'abord) ; un archivé exige
   ``chemin_origine`` ; un canonique exige ``cible_integration`` et
   n'a pas de ``date_gel``.
6. **Transitions de statut** — graphe explicite (``valider_transition``) :
   pas d'archivage direct depuis canonique (geler d'abord), pas de
   réveil direct d'un archivé ou d'un réservoir en canonique.

Frontière erreurs / violations : un enregistrement *structurellement*
invalide (types, chemin absolu ou contenant ``..``, statut/raison
inconnus, hash illisible, date non ISO, compteur négatif ou booléen)
lève ``ValueError``/``TypeError`` à la construction — on ne devine
jamais. Un manifeste structurellement valide mais incohérent retourne
un ``ManifesteReport(passed=False, ...)`` avec violations et
avertissements triés de façon déterministe (code, chemin, détail).
Aucun câblage produit : rien n'importe ce package hors de sa zone.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Mapping, Optional

MAX_ENTREES = 20000

STATUTS = ("canonique", "gele", "archive", "reservoir")
STATUTS_FIGES = frozenset({"gele", "archive", "reservoir"})
TYPES = ("prototype", "document")

# Raisons admises par statut (fail-closed : raison inconnue = refus).
RAISONS: dict[str, frozenset[str]] = {
    "canonique": frozenset({"canonique-retenu", "reference", "garde-fou"}),
    "gele": frozenset({
        "doublon-version", "absorbe-module-reel", "absorbe-canonique",
        "variante-fusionnee", "speculatif-sans-moteur", "meta-revue",
    }),
    "archive": frozenset({
        "doublon-version", "absorbe-module-reel", "absorbe-canonique",
        "variante-fusionnee", "speculatif-sans-moteur", "meta-revue",
        "archive-physique",
    }),
    "reservoir": frozenset({"reservoir-agent", "matiere-premiere", "meta-revue"}),
}

# Transitions admises (ancien -> nouveaux possibles). L'identité est
# toujours admise (réémission du manifeste sans changement de statut).
TRANSITIONS: dict[str, frozenset[str]] = {
    "canonique": frozenset({"canonique", "gele"}),
    "gele": frozenset({"gele", "canonique", "archive"}),
    "archive": frozenset({"archive", "gele"}),
    "reservoir": frozenset({"reservoir", "gele"}),
}

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_CHAMPS = frozenset({
    "chemin", "type", "famille", "fonction", "statut", "raison",
    "remplace_par", "cible_integration", "diff_requis_avant_gel",
    "fichiers", "lignes_py", "sha256_arbre", "date_gel", "decision",
    "rollback", "chemin_origine",
})
_CHAMPS_REQUIS = _CHAMPS - {"fonction", "chemin_origine"}


def normaliser_statut(valeur: object) -> str:
    """Normalise un statut déclaré (accents/casse) ou lève ``ValueError``."""
    if not isinstance(valeur, str):
        raise TypeError(f"statut doit être une chaîne, pas {type(valeur).__name__}")
    brut = valeur.strip().lower()
    sans_accents = "".join(
        c for c in unicodedata.normalize("NFKD", brut)
        if not unicodedata.combining(c)
    )
    # « archivé » -> « archive » ; « gelé » -> « gele » ; « réservoir » -> « reservoir ».
    if sans_accents not in STATUTS:
        raise ValueError(
            f"statut inconnu : {valeur!r} (attendu : {', '.join(STATUTS)})")
    return sans_accents


def _check_texte(valeur: object, nom: str, *, requis: bool = True) -> Optional[str]:
    if valeur is None:
        if requis:
            raise ValueError(f"{nom} est requis (chaîne non vide)")
        return None
    if not isinstance(valeur, str):
        raise TypeError(f"{nom} doit être une chaîne, pas {type(valeur).__name__}")
    texte = valeur.strip()
    if requis and not texte:
        raise ValueError(f"{nom} doit être une chaîne non vide")
    return texte or None


def _check_compteur(valeur: object, nom: str, minimum: int) -> int:
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        raise TypeError(f"{nom} doit être un entier, pas {type(valeur).__name__}")
    if valeur < minimum:
        raise ValueError(f"{nom} doit être >= {minimum}, pas {valeur}")
    return valeur


def valider_chemin(chemin: object, nom: str = "chemin") -> str:
    """Valide un chemin relatif sûr et le retourne tel quel (jamais réécrit).

    Refuse : absolu, ``..``/``.``, segment vide (``//``, slash final),
    antislash, espaces, caractères de contrôle. Un chemin « presque »
    propre est refusé plutôt que normalisé en silence : deux graphies
    du même chemin sont un doublon à signaler, pas à fusionner.
    """
    if not isinstance(chemin, str):
        raise TypeError(f"{nom} doit être une chaîne, pas {type(chemin).__name__}")
    if chemin != chemin.strip() or not chemin:
        raise ValueError(f"{nom} vide ou bordé d'espaces : {chemin!r}")
    if "\\" in chemin or chemin.startswith("/") or ":" in chemin.split("/")[0]:
        raise ValueError(f"{nom} doit être relatif en notation POSIX : {chemin!r}")
    if any(ord(c) < 32 or ord(c) == 127 for c in chemin):
        raise ValueError(f"{nom} contient un caractère de contrôle : {chemin!r}")
    segments = chemin.split("/")
    for segment in segments:
        if segment in ("", ".", "..") or not _SEGMENT_RE.match(segment):
            raise ValueError(f"{nom} segment invalide {segment!r} dans {chemin!r}")
    return chemin


def _check_forme_chemin(chemin: str, type_: str, statut: str, nom: str) -> None:
    """Forme attendue selon type/statut (plan §5 : un dossier, un document)."""
    if statut == "archive":
        if not chemin.startswith("archive/") or len(chemin.split("/")) < 3:
            raise ValueError(
                f"{nom} archivé doit vivre sous archive/<famille>/<nom> : {chemin!r}")
        return
    if type_ == "prototype":
        parties = chemin.split("/")
        if len(parties) != 3 or parties[:2] != ["yourcut", "catalogue"]:
            raise ValueError(
                f"{nom} prototype doit être yourcut/catalogue/<dossier> : {chemin!r}")
    else:
        if not chemin.startswith("docs/catalogue/") or not chemin.endswith(".md"):
            raise ValueError(
                f"{nom} document doit être docs/catalogue/.../*.md : {chemin!r}")


def _check_hash(valeur: object, nom: str) -> str:
    if not isinstance(valeur, str):
        raise TypeError(f"{nom} doit être une chaîne, pas {type(valeur).__name__}")
    if not _HASH_RE.match(valeur):
        raise ValueError(
            f"{nom} doit être un SHA-256 hexadécimal minuscule (64 car.) : {valeur!r}")
    if valeur == "0" * 64:
        raise ValueError(f"{nom} tout-zéro = placeholder, hash déclaré exigé")
    return valeur


@dataclass(frozen=True)
class Entree:
    """Un enregistrement du manifeste (déclaration, jamais mesuré ici)."""

    chemin: str
    type: str
    famille: str
    statut: str
    raison: str
    sha256_arbre: str
    decision: str
    fichiers: int = 1
    lignes_py: int = 0
    fonction: Optional[str] = None
    remplace_par: Optional[str] = None
    cible_integration: Optional[str] = None
    diff_requis_avant_gel: bool = False
    date_gel: Optional[str] = None
    rollback: Optional[str] = None
    chemin_origine: Optional[str] = None

    def __post_init__(self) -> None:
        statut = normaliser_statut(self.statut)
        object.__setattr__(self, "statut", statut)
        if self.type not in TYPES:
            raise ValueError(f"type inconnu : {self.type!r} (attendu : {TYPES})")
        valider_chemin(self.chemin)
        _check_forme_chemin(self.chemin, self.type, statut, "chemin")
        for nom in ("famille", "raison"):
            valeur = getattr(self, nom)
            if not isinstance(valeur, str) or not _SLUG_RE.match(valeur):
                raise ValueError(f"{nom} doit être un slug [a-z0-9-] : {valeur!r}")
        if self.raison not in RAISONS[statut]:
            raise ValueError(
                f"raison {self.raison!r} incompatible avec le statut {statut!r} "
                f"(admises : {sorted(RAISONS[statut])})")
        if self.fonction is not None and (
                not isinstance(self.fonction, str)
                or not _SLUG_RE.match(self.fonction)):
            raise ValueError(f"fonction doit être un slug ou None : {self.fonction!r}")
        _check_hash(self.sha256_arbre, "sha256_arbre")
        # Stocker la forme nettoyée : un rollback en espaces ne doit pas
        # passer pour un rollback déclaré (contournement fail-open).
        object.__setattr__(self, "decision",
                           _check_texte(self.decision, "decision"))
        object.__setattr__(self, "rollback",
                           _check_texte(self.rollback, "rollback",
                                        requis=False))
        _check_compteur(self.fichiers, "fichiers", 1)
        _check_compteur(self.lignes_py, "lignes_py", 0)
        if not isinstance(self.diff_requis_avant_gel, bool):
            raise TypeError("diff_requis_avant_gel doit être un booléen")
        if self.remplace_par is not None:
            valider_chemin(self.remplace_par, "remplace_par")
            # Le remplaçant vit dans le chemin actif : dossier prototype
            # ou document, jamais sous archive/.
            try:
                _check_forme_chemin(self.remplace_par, "prototype",
                                    "canonique", "remplace_par")
            except ValueError:
                _check_forme_chemin(self.remplace_par, "document",
                                    "canonique", "remplace_par")
        if self.cible_integration is not None:
            valider_chemin(self.cible_integration, "cible_integration")
        if self.chemin_origine is not None:
            valider_chemin(self.chemin_origine, "chemin_origine")
            _check_forme_chemin(self.chemin_origine, self.type, "gele",
                                "chemin_origine")
        if self.date_gel is not None:
            if not isinstance(self.date_gel, str) or not _DATE_RE.match(self.date_gel):
                raise ValueError(f"date_gel doit être ISO AAAA-MM-JJ : {self.date_gel!r}")
            try:
                date.fromisoformat(self.date_gel)
            except ValueError:
                raise ValueError(f"date_gel n'est pas une date réelle : {self.date_gel!r}")
    def to_dict(self) -> dict:
        return {
            "chemin": self.chemin, "type": self.type, "famille": self.famille,
            "fonction": self.fonction, "statut": self.statut,
            "raison": self.raison, "remplace_par": self.remplace_par,
            "cible_integration": self.cible_integration,
            "diff_requis_avant_gel": self.diff_requis_avant_gel,
            "fichiers": self.fichiers, "lignes_py": self.lignes_py,
            "sha256_arbre": self.sha256_arbre, "date_gel": self.date_gel,
            "decision": self.decision, "rollback": self.rollback,
            "chemin_origine": self.chemin_origine,
        }

    @classmethod
    def from_dict(cls, brut: object) -> "Entree":
        if not isinstance(brut, Mapping):
            raise TypeError("chaque entrée du manifeste doit être un objet JSON")
        cles = set(brut)
        inconnues = cles - _CHAMPS
        if inconnues:
            raise ValueError(f"champs inconnus dans une entrée : {sorted(inconnues)}")
        manquants = _CHAMPS_REQUIS - cles
        if manquants:
            raise ValueError(f"champs requis manquants : {sorted(manquants)}")
        return cls(**{cle: brut[cle] for cle in cles})


@dataclass(frozen=True)
class Finding:
    code: str
    chemin: str
    detail: str


@dataclass(frozen=True)
class ManifesteReport:
    passed: bool
    violations: tuple[Finding, ...] = ()
    warnings: tuple[Finding, ...] = ()
    total_entrees: int = 0
    total_inventaire: int = 0
    couverture_pct: float = 0.0
    par_statut: Mapping[str, int] = field(default_factory=dict)
    par_famille: Mapping[str, int] = field(default_factory=dict)
    non_classes: tuple[str, ...] = ()
    fantomes: tuple[str, ...] = ()


def _tri(findings: list[Finding]) -> tuple[Finding, ...]:
    # Déduplication : une même incohérence portée par une ligne dupliquée
    # ne doit pas gonfler le rapport.
    uniques = {(f.code, f.chemin, f.detail): f for f in findings}
    return tuple(sorted(uniques.values(),
                        key=lambda f: (f.code, f.chemin, f.detail)))


def evaluer(entrees: Iterable[Entree],
            inventaire: Iterable[str]) -> ManifesteReport:
    """Évalue un manifeste déclaré contre un inventaire déclaré.

    Aucune lecture disque : ``inventaire`` est la liste des chemins que
    l'appelant *déclare* exister (dans le vrai usage futur, produite par
    le script d'inventaire du plan §5 — hors de ce prototype).
    """
    entrees = tuple(entrees)
    if len(entrees) > MAX_ENTREES:
        raise ValueError(f"manifeste trop grand : {len(entrees)} > {MAX_ENTREES}")
    for entree in entrees:
        if not isinstance(entree, Entree):
            raise TypeError("evaluer attend des Entree, pas "
                            f"{type(entree).__name__}")
    inventaire = tuple(inventaire)
    if len(inventaire) > MAX_ENTREES:
        raise ValueError(f"inventaire trop grand : {len(inventaire)} > {MAX_ENTREES}")
    for chemin in inventaire:
        valider_chemin(chemin, "inventaire")

    violations: list[Finding] = []
    warnings: list[Finding] = []

    # --- Doublons d'inventaire et de manifeste -------------------------
    def doublons(chemins: Iterable[str]) -> list[str]:
        vus: set[str] = set()
        dup: set[str] = set()
        for chemin in chemins:
            if chemin in vus:
                dup.add(chemin)
            vus.add(chemin)
        return sorted(dup)

    for chemin in doublons(inventaire):
        violations.append(Finding(
            "DOUBLON_INVENTAIRE", chemin,
            "chemin déclaré deux fois dans l'inventaire"))
    for chemin in doublons(e.chemin for e in entrees):
        violations.append(Finding(
            "DOUBLON_CHEMIN", chemin,
            "deux entrées du manifeste pour le même chemin : refusé, "
            "fusionner en une seule ligne classée"))

    # Collision de casse : distincts sous Linux, même chemin sous
    # Windows/macOS — refusée comme doublon.
    par_casse: dict[str, set[str]] = {}
    for entree in entrees:
        par_casse.setdefault(entree.chemin.lower(), set()).add(entree.chemin)
    for formes in sorted(par_casse.values()):
        if len(formes) > 1:
            violations.append(Finding(
                "DOUBLON_CHEMIN_CASSE", sorted(formes)[0],
                f"chemins ne différant que par la casse {sorted(formes)} : "
                "collision sous Windows/macOS"))

    par_chemin: dict[str, Entree] = {}
    for entree in entrees:
        par_chemin.setdefault(entree.chemin, entree)

    # Même hash déclaré pour deux chemins distincts = copie de contenu.
    par_hash: dict[str, list[str]] = {}
    for entree in entrees:
        par_hash.setdefault(entree.sha256_arbre, []).append(entree.chemin)
    for hash_, chemins in sorted(par_hash.items()):
        uniques = sorted(set(chemins))
        if len(uniques) > 1:
            violations.append(Finding(
                "DOUBLON_HASH", uniques[0],
                f"sha256_arbre {hash_[:12]}… partagé par {uniques} : "
                "contenus identiques déclarés, doublon à trancher"))

    # Un seul canonique par fonction déclarée.
    canoniques_par_fonction: dict[str, list[str]] = {}
    for entree in entrees:
        if entree.statut == "canonique" and entree.fonction:
            canoniques_par_fonction.setdefault(entree.fonction, []).append(
                entree.chemin)
    for fonction, chemins in sorted(canoniques_par_fonction.items()):
        if len(set(chemins)) > 1:
            violations.append(Finding(
                "DOUBLON_CANONIQUE", sorted(set(chemins))[0],
                f"fonction {fonction!r} portée par plusieurs canoniques "
                f"{sorted(set(chemins))} : un seul canonique par fonction"))

    # --- Couverture -----------------------------------------------------
    attendus = set(inventaire)
    declares = set(par_chemin)
    non_classes = tuple(sorted(attendus - declares))
    fantomes = tuple(sorted(declares - attendus))
    for chemin in non_classes:
        violations.append(Finding(
            "NON_CLASSE", chemin,
            "dans l'inventaire déclaré mais absent du manifeste : "
            "couverture 100 % exigée, aucun « inconnu »"))
    for chemin in fantomes:
        violations.append(Finding(
            "FANTOME", chemin,
            "dans le manifeste mais absent de l'inventaire déclaré"))
    if not attendus:
        violations.append(Finding(
            "INVENTAIRE_VIDE", "",
            "inventaire déclaré vide : couverture indéfinie, refusée "
            "(jamais rapportée comme 100 %)"))
        couverture = 0.0
    else:
        couverture = round(
            100.0 * len(attendus & declares) / len(attendus), 2)

    # --- Cohérence par entrée -------------------------------------------
    for entree in entrees:
        chemin, statut = entree.chemin, entree.statut
        if statut == "canonique":
            if not entree.cible_integration:
                violations.append(Finding(
                    "CANONIQUE_SANS_CIBLE", chemin,
                    "canonique sans cible_integration : retenu pour "
                    "intégrer quoi, où ?"))
            if entree.date_gel is not None:
                violations.append(Finding(
                    "CANONIQUE_AVEC_DATE_GEL", chemin,
                    "un canonique n'est pas gelé : date_gel doit être null"))
            if entree.remplace_par is not None:
                violations.append(Finding(
                    "CANONIQUE_REMPLACE", chemin,
                    "un canonique ne déclare pas remplace_par (c'est lui "
                    "le remplaçant)"))
            if not entree.fonction:
                warnings.append(Finding(
                    "CANONIQUE_SANS_FONCTION", chemin,
                    "fonction non déclarée : l'unicité du canonique par "
                    "fonction n'est pas contrôlable pour cette ligne"))
        if statut in STATUTS_FIGES:
            if entree.date_gel is None:
                violations.append(Finding(
                    "FIGE_SANS_DATE_GEL", chemin,
                    f"statut {statut} sans date_gel"))
            if not entree.rollback:
                violations.append(Finding(
                    "FIGE_SANS_ROLLBACK", chemin,
                    f"statut {statut} sans rollback déclaré"))
            if entree.diff_requis_avant_gel:
                violations.append(Finding(
                    "GEL_AVANT_DIFF", chemin,
                    "diff_requis_avant_gel=true mais statut déjà figé : "
                    "faire et consigner le diff d'abord (plan §5)"))
        if entree.raison == "doublon-version" and not entree.remplace_par:
            violations.append(Finding(
                "DOUBLON_SANS_REMPLACANT", chemin,
                "raison doublon-version sans remplace_par"))
        if statut == "archive" and not entree.chemin_origine:
            violations.append(Finding(
                "ARCHIVE_SANS_ORIGINE", chemin,
                "archivé sans chemin_origine : trace du déplacement perdue"))
        if statut != "archive" and entree.chemin_origine is not None:
            violations.append(Finding(
                "ORIGINE_SANS_ARCHIVAGE", chemin,
                "chemin_origine déclaré hors statut archive"))
        if entree.type == "document" and entree.lignes_py:
            warnings.append(Finding(
                "DOCUMENT_AVEC_LIGNES_PY", chemin,
                f"document avec lignes_py={entree.lignes_py} : suspect"))

        # Renvoi remplace_par : existence, auto-référence, statut cible.
        if entree.remplace_par is not None:
            if entree.remplace_par == chemin:
                violations.append(Finding(
                    "REMPLACE_SOI_MEME", chemin,
                    "remplace_par pointe sur l'entrée elle-même"))
            elif entree.remplace_par not in par_chemin:
                violations.append(Finding(
                    "REMPLACANT_ABSENT", chemin,
                    f"remplace_par {entree.remplace_par!r} absent du manifeste"))
            elif par_chemin[entree.remplace_par].statut != "canonique":
                violations.append(Finding(
                    "REMPLACANT_NON_CANONIQUE", chemin,
                    f"remplace_par {entree.remplace_par!r} est "
                    f"{par_chemin[entree.remplace_par].statut}, pas canonique"))

    # Cycles de remplace_par, en temps linéaire (coloration DFS
    # itérative : une chaîne de 20 000 renvois ne doit pas coûter O(n²)).
    etat: dict[str, int] = {}  # 1 = en cours, 2 = terminé
    for depart in entrees:
        if etat.get(depart.chemin) == 2:
            continue
        pile: list[Entree] = []
        courant: Optional[Entree] = depart
        while courant is not None and etat.get(courant.chemin, 0) == 0:
            etat[courant.chemin] = 1
            pile.append(courant)
            courant = (par_chemin.get(courant.remplace_par)
                       if courant.remplace_par else None)
        if courant is not None and etat.get(courant.chemin) == 1:
            violations.append(Finding(
                "CYCLE_REMPLACEMENT", courant.chemin,
                "chaîne remplace_par cyclique"))
        for noeud in pile:
            etat[noeud.chemin] = 2

    par_statut = {s: sum(1 for e in entrees if e.statut == s) for s in STATUTS}
    familles = sorted({e.famille for e in entrees})
    par_famille = {f: sum(1 for e in entrees if e.famille == f) for f in familles}

    return ManifesteReport(
        passed=not violations,
        violations=_tri(violations),
        warnings=_tri(warnings),
        total_entrees=len(entrees),
        total_inventaire=len(attendus),
        couverture_pct=couverture,
        par_statut=par_statut,
        par_famille=par_famille,
        non_classes=non_classes,
        fantomes=fantomes,
    )


def verifier_hash_declares(entrees: Iterable[Entree],
                           observes: Mapping[str, str]) -> ManifesteReport:
    """Compare les hash déclarés à des hash « observés » fournis en entrée.

    Simulation pure : ``observes`` simule ce qu'un futur script
    d'inventaire mesurerait ; rien n'est lu sur le disque ici. Un statut
    figé qui change = alerte (violation) ; un canonique qui évolue =
    avertissement ; observation manquante pour un figé = violation.
    """
    entrees = tuple(entrees)
    violations: list[Finding] = []
    warnings: list[Finding] = []
    declares = {e.chemin: e for e in entrees}
    if len(declares) != len(entrees):
        vus: set[str] = set()
        for entree in entrees:
            if entree.chemin in vus:
                violations.append(Finding(
                    "DOUBLON_CHEMIN", entree.chemin,
                    "deux entrées pour le même chemin : hash ambigu"))
            vus.add(entree.chemin)
    for chemin in sorted(set(observes) - set(declares)):
        violations.append(Finding(
            "OBSERVATION_FANTOME", chemin,
            "hash observé pour un chemin absent du manifeste"))
    conformes = 0
    for entree in entrees:
        observe = observes.get(entree.chemin)
        if observe is None:
            if entree.statut in STATUTS_FIGES:
                violations.append(Finding(
                    "HASH_NON_VERIFIE", entree.chemin,
                    f"aucun hash observé pour un {entree.statut} : "
                    "intégrité non prouvée, fail-closed"))
            else:
                warnings.append(Finding(
                    "HASH_NON_VERIFIE", entree.chemin,
                    "aucun hash observé pour ce canonique"))
            continue
        if not isinstance(observe, str) or not _HASH_RE.match(observe):
            violations.append(Finding(
                "HASH_OBSERVE_ILLISIBLE", entree.chemin,
                f"hash observé illisible : {observe!r}"))
            continue
        if observe == entree.sha256_arbre:
            conformes += 1
        else:
            if entree.statut in STATUTS_FIGES:
                violations.append(Finding(
                    "HASH_MODIFIE_ALERTE", entree.chemin,
                    f"un {entree.statut} a changé depuis le gel "
                    f"(déclaré {entree.sha256_arbre[:12]}…, "
                    f"observé {observe[:12]}…) : alerte, pas un drame — "
                    "consigner ou dégeler"))
            else:
                warnings.append(Finding(
                    "HASH_CANONIQUE_EVOLUE", entree.chemin,
                    "le canonique a évolué depuis la déclaration : "
                    "régénérer le manifeste"))
    return ManifesteReport(
        passed=not violations,
        violations=_tri(violations),
        warnings=_tri(warnings),
        total_entrees=len(entrees),
        total_inventaire=len(observes),
        # Part des entrées dont le hash observé est présent et conforme.
        couverture_pct=(round(100.0 * conformes / len(entrees), 2)
                        if entrees else 0.0),
        par_statut={s: sum(1 for e in entrees if e.statut == s) for s in STATUTS},
    )


def valider_transition(ancien: str, nouveau: str) -> bool:
    """Vrai si le changement de statut est admis par le graphe du plan."""
    return normaliser_statut(nouveau) in TRANSITIONS[normaliser_statut(ancien)]


def _sans_doublons_json(paires: list[tuple[str, object]]) -> dict:
    objet: dict[str, object] = {}
    for cle, valeur in paires:
        if cle in objet:
            raise ValueError(f"clé JSON dupliquée refusée : {cle!r}")
        objet[cle] = valeur
    return objet


def charger_json(texte: str) -> tuple[Entree, ...]:
    """Analyse un manifeste JSON déclaré (texte fourni, aucun fichier lu).

    Refuse les clés dupliquées dans tout objet (un doublon JSON écrasé
    en silence par ``json.loads`` serait un classement perdu).
    """
    if not isinstance(texte, str):
        raise TypeError("charger_json attend le texte JSON, pas un chemin")
    brut = json.loads(texte, object_pairs_hook=_sans_doublons_json)
    if isinstance(brut, Mapping):
        if set(brut) != {"entrees"}:
            raise ValueError("manifeste JSON : objet {\"entrees\": [...]} attendu")
        brut = brut["entrees"]
    if not isinstance(brut, list):
        raise ValueError("manifeste JSON : liste d'entrées attendue")
    if len(brut) > MAX_ENTREES:
        raise ValueError(f"manifeste trop grand : {len(brut)} > {MAX_ENTREES}")
    return tuple(Entree.from_dict(item) for item in brut)


def vers_json(entrees: Iterable[Entree]) -> str:
    """Sérialise de façon déterministe (tri par chemin, clés triées).

    Régénérable à l'identique : aucune date d'émission injectée, pour
    éviter le bruit de diff (plan §5).
    """
    lignes = sorted((e.to_dict() for e in entrees), key=lambda d: d["chemin"])
    return json.dumps({"entrees": lignes}, ensure_ascii=False,
                      indent=2, sort_keys=True) + "\n"
