"""Simulateur « partition sauvegarde exhaustive » (logique pure, fixtures).

Voir ``docs/catalogue/sauvegarde-partition-sim.md``. Aucune E/S, aucun scan
de contenu réel, aucune lecture de secret : les entrées sont des fixtures
en mémoire (chemin, statut porcelain, octets, sha256, mode git).

Ce que le simulateur prouve ou refuse, nommément (fail-closed, jamais de
résultat partiel) :

- chaque chemin est classé **exactement une fois** : lot, EXCLU-PRIVÉ,
  ABANDON signé, ou ignoré-avec-verdict (régénérable / tar des exclus /
  abandon signé) — le statut porcelain et les ignorés ``!!`` sont deux
  domaines disjoints, un ignoré ne peut pas tomber dans un lot ;
- ``RELIQUAT = 0`` est prouvé (somme des classes = total, intersections
  vides) ou la partition est refusée ``RELIQUAT_NON_NUL`` avec les chemins ;
- les classes recouvrantes sont refusées, structurellement (motifs qui se
  recouvrent sans exclusion qui les sépare) et par chemin (un chemin qui
  matche deux classes) — pas de « première règle qui gagne » silencieux ;
- les dépôts git imbriqués sont détectés (composant ``.git``, gitlink
  mode ``160000``, type déclaré) et refusés ;
- manifeste en deux temps : métadonnées v1 figées au gel (manifeste
  JSON Lines, comptes, hash des règles, décisions — aucun journal, aucun
  hash d'artefact pas encore produit, son propre SHA-256 hors d'elle-même),
  puis journal append-only chaîné par hash et lié au manifeste v1 ;
- projection ``(chemin, sha256, mode_git)`` vérifiable contre une
  restauration fixture : manquants, en trop, divergents et ABANDON présent
  sont nommés.

Règles par défaut : celles de ``plan-corrections-sauvegarde.md`` (lots
L1–L11, EXCLU-PRIVÉ) réécrites en prédicats disjoints (préfixe + suffixe
insensible à la casse, exclusions explicites) et classes ignorées à
verdict de ``plan-corrections-qa-sauvegarde.md`` §3. Tout chemin hors
règles part en RELIQUAT : les attrape-tout sont bornés, pas silencieux.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")

STATUTS_PORCELAIN = frozenset({"??", " M", "M ", "MM", " D", "D ", "R ", " T", "A "})
STATUT_IGNORE = "!!"
MODES_GIT = frozenset({"100644", "100755", "120000", "160000", "040000"})
TYPES_ENTREE = frozenset({"fichier", "lien_symbolique", "dossier_vide", "depot_git", "sous_module"})

# Noms sensibles : contrôle par NOM seulement (jamais de contenu lu).
# ``.env.example`` est l'exception documentée du .gitignore réel.
_NOMS_SENSIBLES = (
    re.compile(r"^\.env($|\.)"),
    re.compile(r"\.env$"),
    re.compile(r"\.(pem|key|p12|pfx|token|keystore|jks)$", re.IGNORECASE),
    re.compile(r"^credentials"),
    re.compile(r"^id_(rsa|ed25519)"),
    re.compile(r"^service-account.*\.json$"),
    re.compile(r"^\.(netrc|npmrc|envrc)$"),
)


class RefusPartition(ValueError):
    """Refus nommé, fail-closed : aucun résultat partiel n'est retourné."""

    def __init__(self, code: str, message: str, chemins: Sequence[str] = (),
                 details: Mapping | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.chemins = tuple(chemins)
        self.details = dict(details or {})


# ---------------------------------------------------------------- entrées

@dataclass(frozen=True)
class EntreeFixture:
    """Un chemin fixture. ``sha256`` None seulement si supprimé/dossier vide."""

    chemin: str
    statut: str  # porcelain v1 ("??", " M", " D", "R ", " T"…) ou "!!" ignoré
    octets: int
    sha256: str | None
    mode_git: str = "100644"
    type_entree: str = "fichier"
    chemin_origine: str | None = None  # renommage "R " : ancien chemin

    @property
    def est_ignore(self) -> bool:
        return self.statut == STATUT_IGNORE

    @property
    def est_supprime(self) -> bool:
        return "D" in self.statut


@dataclass(frozen=True)
class EntreeRestauree:
    chemin: str
    sha256: str | None
    mode_git: str


# ---------------------------------------------------------------- règles

@dataclass(frozen=True)
class Motif:
    """Sélecteur : préfixe de chemin et/ou chemin exact et/ou composant,
    filtré par suffixes (insensibles à la casse) si présents."""

    prefixe: str = ""
    exact: str | None = None
    composant: str | None = None
    suffixes: tuple[str, ...] = ()

    def matche(self, chemin: str) -> bool:
        if self.exact is not None and chemin != self.exact:
            return False
        if self.prefixe and not chemin.startswith(self.prefixe):
            return False
        if self.composant is not None and self.composant not in chemin.split("/"):
            return False
        if self.suffixes and not chemin.lower().endswith(
                tuple(s.lower() for s in self.suffixes)):
            return False
        return True


@dataclass(frozen=True)
class RegleClasse:
    nom: str
    destination: str  # "LOT" | "EXCLU_PRIVE" | "ABANDON" | "IGNORE"
    motifs: tuple[Motif, ...]
    prefixes_exclus: tuple[str, ...] = ()
    suffixes_exclus: tuple[str, ...] = ()
    chemins_exclus: tuple[str, ...] = ()
    verdict: str | None = None  # IGNORE : regenerable|tar_exclus|abandon_signe
    justification: str = ""
    commande_regeneration: str = ""
    decision: str = ""  # référence de décision signée (ABANDON / abandon_signe)

    @property
    def domaine(self) -> str:
        return "ignore" if self.destination == "IGNORE" else "porcelain"

    def matche(self, chemin: str) -> bool:
        if chemin in self.chemins_exclus:
            return False
        if any(chemin.startswith(p) for p in self.prefixes_exclus):
            return False
        if self.suffixes_exclus and chemin.lower().endswith(
                tuple(s.lower() for s in self.suffixes_exclus)):
            return False
        return any(m.matche(chemin) for m in self.motifs)


def _lot(nom: str, motifs: tuple[Motif, ...], **kw) -> RegleClasse:
    return RegleClasse(nom=nom, destination="LOT", motifs=motifs, **kw)


def regles_par_defaut() -> tuple[RegleClasse, ...]:
    """Lots L1–L11 + EXCLU-PRIVÉ + classes ignorées à verdict, disjoints."""
    return (
        RegleClasse(
            nom="EXCLU_PRIVE", destination="EXCLU_PRIVE",
            motifs=(Motif(prefixe="docs/", suffixes=(".png",)),
                    Motif(exact="docs/mcp-quantum-yourcut-staged.patch"))),
        _lot("L1_licences_racine", (
            Motif(exact="LICENSE"), Motif(prefixe="LICENSES/"),
            Motif(exact="NOTICE"), Motif(exact="README.md"),
            Motif(exact="THIRD-PARTY.md"),
            Motif(exact="scripts/licences.sh"),
            Motif(exact="scripts/check-craft-libs.sh"))),
        _lot("L2_ci", (Motif(prefixe=".github/workflows/"),)),
        _lot("L3a_craft_filmcraft", (Motif(prefixe="craft/filmcraft/"),)),
        _lot("L3b_craft_effectcraft", (Motif(prefixe="craft/effectcraft/"),)),
        _lot("L3c_craft_soundcraft", (Motif(prefixe="craft/soundcraft/"),)),
        _lot("L4_moteurs", (Motif(prefixe="yourcut/engines/"),)),
        _lot("L5_web", (Motif(prefixe="yourcut/web/"),)),
        _lot("L6_mcp", (Motif(prefixe="yourcut/mcp/"),)),
        _lot("L8_catalogue_code", (Motif(prefixe="yourcut/catalogue/"),)),
        _lot("L7_divers_yourcut", (Motif(prefixe="yourcut/"),),
             prefixes_exclus=("yourcut/engines/", "yourcut/web/",
                              "yourcut/mcp/", "yourcut/catalogue/")),
        _lot("L9_docs_catalogue", (Motif(prefixe="docs/catalogue/"),),
             suffixes_exclus=(".png",)),
        _lot("L10_docs_restants", (Motif(prefixe="docs/"),),
             prefixes_exclus=("docs/catalogue/",), suffixes_exclus=(".png",),
             chemins_exclus=("docs/mcp-quantum-yourcut-staged.patch",)),
        _lot("L11_packaging_scripts", (
            Motif(prefixe="packaging/"), Motif(prefixe="assets/"),
            Motif(prefixe="scripts/")),
            chemins_exclus=("scripts/licences.sh", "scripts/check-craft-libs.sh")),
        # Classes ignorées : verdict obligatoire, « autre » = RELIQUAT.
        RegleClasse(nom="IGN_target", destination="IGNORE",
                    motifs=(Motif(prefixe="target/"),), verdict="regenerable",
                    justification="artefacts de build Rust",
                    commande_regeneration="cargo build (workspace craft)"),
        RegleClasse(nom="IGN_venv", destination="IGNORE",
                    motifs=(Motif(prefixe=".venv/"), Motif(prefixe="venv/")),
                    verdict="regenerable", justification="environnement Python",
                    commande_regeneration="python3 -m venv .venv"),
        RegleClasse(nom="IGN_pycache", destination="IGNORE",
                    motifs=(Motif(composant="__pycache__"),
                            Motif(suffixes=(".pyc",))),
                    # Dans target/venv/models/.cache, la classe du dossier
                    # gagne : exclusion explicite, pas de recouvrement.
                    prefixes_exclus=("target/", ".venv/", "venv/",
                                     "models/", ".cache/"),
                    verdict="regenerable", justification="bytecode Python",
                    commande_regeneration="python3 -m compileall (implicite à l'import)"),
        RegleClasse(nom="IGN_modeles", destination="IGNORE",
                    motifs=(Motif(prefixe="models/"),), verdict="tar_exclus",
                    justification="poids non épinglés SHA-256 : tar par défaut si doute"),
        RegleClasse(nom="IGN_cache", destination="IGNORE",
                    motifs=(Motif(prefixe=".cache/"),), verdict="tar_exclus",
                    justification="preuves/binaires officiels possibles : tar par défaut"),
    )


# ------------------------------------------------------- validation règles

def _motifs_se_recouvrent(a: Motif, b: Motif) -> str | None:
    """Retourne la zone de recouvrement possible, ou None si disjoints.

    Les motifs à composant sont hors analyse structurelle : le contrôle
    par chemin les rattrape (un chemin concret qui matche deux classes).
    """
    if a.composant is not None or b.composant is not None:
        return None
    if a.suffixes and b.suffixes and not (
            {s.lower() for s in a.suffixes} & {s.lower() for s in b.suffixes}):
        return None
    if a.exact is not None and b.exact is not None:
        return a.exact if a.exact == b.exact else None
    if a.exact is not None:
        return a.exact if a.exact.startswith(b.prefixe) else None
    if b.exact is not None:
        return b.exact if b.exact.startswith(a.prefixe) else None
    if a.prefixe.startswith(b.prefixe) or b.prefixe.startswith(a.prefixe):
        return max(a.prefixe, b.prefixe, key=len)
    return None


def _separee(regle: RegleClasse, zone: str, autre_motif: Motif) -> bool:
    """L'exclusion de ``regle`` couvre-t-elle toute la zone de recouvrement ?"""
    if zone in regle.chemins_exclus:
        return True
    if any(zone.startswith(p) for p in regle.prefixes_exclus):
        return True
    if regle.suffixes_exclus and autre_motif.suffixes and all(
            s.lower() in {x.lower() for x in regle.suffixes_exclus}
            for s in autre_motif.suffixes):
        return True
    return False


def valider_regles(regles: Sequence[RegleClasse]) -> None:
    """Refuse règles invalides, sans verdict, ou structurellement recouvrantes."""
    noms = [r.nom for r in regles]
    doublons = sorted({n for n in noms if noms.count(n) > 1})
    if doublons:
        raise RefusPartition("CLASSES_RECOUVRANTES",
                             "noms de classes en double", doublons)
    for r in regles:
        if r.destination not in ("LOT", "EXCLU_PRIVE", "ABANDON", "IGNORE"):
            raise RefusPartition("REGLE_INVALIDE",
                                 f"destination inconnue pour {r.nom}", [r.nom])
        if not r.motifs:
            raise RefusPartition("REGLE_INVALIDE",
                                 f"classe sans motif : {r.nom}", [r.nom])
        for m in r.motifs:
            if m.prefixe and not m.prefixe.endswith("/"):
                raise RefusPartition("REGLE_INVALIDE",
                                     f"préfixe sans / final : {r.nom} {m.prefixe!r}",
                                     [r.nom])
            if not m.prefixe and m.exact is None and m.composant is None \
                    and not m.suffixes:
                raise RefusPartition(
                    "REGLE_INVALIDE",
                    f"motif attrape-tout sans sélecteur dans {r.nom} : "
                    "il absorberait le RELIQUAT en silence", [r.nom])
            if m.exact is not None and (m.prefixe or m.composant or m.suffixes):
                raise RefusPartition(
                    "REGLE_INVALIDE",
                    f"motif exact combiné à un autre sélecteur dans {r.nom}",
                    [r.nom])
        if r.destination == "IGNORE":
            if r.verdict not in ("regenerable", "tar_exclus", "abandon_signe"):
                raise RefusPartition(
                    "CLASSE_IGNOREE_SANS_VERDICT",
                    f"classe ignorée sans verdict valide : {r.nom}", [r.nom])
            if not r.justification.strip():
                raise RefusPartition("CLASSE_IGNOREE_SANS_VERDICT",
                                     f"verdict sans justification : {r.nom}", [r.nom])
            if r.verdict == "regenerable" and not r.commande_regeneration.strip():
                raise RefusPartition(
                    "CLASSE_IGNOREE_SANS_VERDICT",
                    f"régénérable sans commande de régénération nommée : {r.nom}",
                    [r.nom])
            if r.verdict == "abandon_signe" and not r.decision.strip():
                raise RefusPartition("ABANDON_SANS_SIGNATURE",
                                     f"abandon ignoré non signé : {r.nom}", [r.nom])
        if r.destination == "ABANDON" and not r.decision.strip():
            raise RefusPartition("ABANDON_SANS_SIGNATURE",
                                 f"ABANDON sans décision signée : {r.nom}", [r.nom])
    for i, a in enumerate(regles):
        for b in regles[i + 1:]:
            if a.domaine != b.domaine:
                continue
            for ma in a.motifs:
                for mb in b.motifs:
                    zone = _motifs_se_recouvrent(ma, mb)
                    if zone is None:
                        continue
                    if _separee(a, zone, mb) or _separee(b, zone, ma):
                        continue
                    raise RefusPartition(
                        "CLASSES_RECOUVRANTES",
                        f"{a.nom} et {b.nom} se recouvrent sur {zone!r} "
                        "sans exclusion qui les sépare",
                        [a.nom, b.nom], {"zone": zone})


def hash_regles(regles: Sequence[RegleClasse]) -> str:
    """SHA-256 canonique du jeu de règles (version des règles du manifeste)."""
    def motif(m: Motif) -> dict:
        return {"prefixe": m.prefixe, "exact": m.exact,
                "composant": m.composant, "suffixes": list(m.suffixes)}
    canonique = [{
        "nom": r.nom, "destination": r.destination,
        "motifs": [motif(m) for m in r.motifs],
        "prefixes_exclus": list(r.prefixes_exclus),
        "suffixes_exclus": list(r.suffixes_exclus),
        "chemins_exclus": list(r.chemins_exclus),
        "verdict": r.verdict, "justification": r.justification,
        "commande_regeneration": r.commande_regeneration,
        "decision": r.decision,
    } for r in sorted(regles, key=lambda r: r.nom.encode())]
    octets = json.dumps(canonique, sort_keys=True, ensure_ascii=False,
                        separators=(",", ":")).encode()
    return hashlib.sha256(octets).hexdigest()


# ------------------------------------------------------------ partition

@dataclass(frozen=True)
class Affectation:
    chemin: str
    classe: str
    destination: str
    verdict: str | None


@dataclass(frozen=True)
class ResultatPartition:
    affectations: tuple[Affectation, ...]
    comptes: dict[str, int]
    total: int
    reliquat: tuple[str, ...] = ()

    @property
    def preuve(self) -> dict:
        """Preuve mécanique : exactement une fois, RELIQUAT = 0."""
        chemins = [a.chemin for a in self.affectations]
        return {
            "total": self.total,
            "somme_classes": sum(self.comptes.values()),
            "chemins_uniques": len(set(chemins)),
            "exactement_une_fois": len(chemins) == len(set(chemins)) == self.total,
            "reliquat": len(self.reliquat),
            "comptes": dict(sorted(self.comptes.items())),
        }

    def classe_de(self, chemin: str) -> Affectation:
        for a in self.affectations:
            if a.chemin == chemin:
                return a
        raise KeyError(chemin)


def _chemin_invalide(chemin: str) -> str | None:
    if not chemin or chemin != chemin.strip():
        return "chemin vide ou espaces de bord"
    if "\x00" in chemin or "\\" in chemin:
        return "NUL ou antislash"
    if chemin.startswith("/") or chemin.endswith("/"):
        return "chemin absolu ou / final"
    parties = chemin.split("/")
    if any(p in ("", ".", "..") for p in parties):
        return "composant vide, . ou .."
    return None


def _valider_entrees(entrees: Sequence[EntreeFixture]) -> None:
    invalides: list[str] = []
    for e in entrees:
        raison = _chemin_invalide(e.chemin)
        if e.chemin_origine is not None:
            raison = raison or _chemin_invalide(e.chemin_origine)
        if e.statut not in STATUTS_PORCELAIN and e.statut != STATUT_IGNORE:
            raison = raison or f"statut inconnu {e.statut!r}"
        if e.mode_git not in MODES_GIT:
            raison = raison or f"mode_git inconnu {e.mode_git!r}"
        if e.type_entree not in TYPES_ENTREE:
            raison = raison or f"type inconnu {e.type_entree!r}"
        if e.octets < 0:
            raison = raison or "octets négatifs"
        if e.est_supprime or e.type_entree == "dossier_vide":
            if e.sha256 is not None or e.octets != 0:
                raison = raison or "supprimé/dossier vide : sha256 null et 0 octet exigés"
        elif e.sha256 is None or not _HASH_RE.match(e.sha256):
            raison = raison or "sha256 absent ou mal formé (64 hex minuscules)"
        if e.type_entree == "lien_symbolique" and e.mode_git != "120000":
            raison = raison or "lien symbolique sans mode 120000"
        if e.type_entree == "dossier_vide" and e.mode_git != "040000":
            raison = raison or "dossier vide sans mode 040000"
        if e.statut == "R " and not e.chemin_origine:
            raison = raison or "renommage sans chemin_origine"
        if e.statut != "R " and e.chemin_origine:
            raison = raison or "chemin_origine hors renommage"
        if raison:
            invalides.append(f"{e.chemin} ({raison})")
    if invalides:
        raise RefusPartition("ENTREES_INVALIDES", "fixtures invalides",
                             sorted(invalides))
    chemins = [e.chemin for e in entrees]
    doublons = sorted({c for c in chemins if chemins.count(c) > 1})
    origines = [e.chemin_origine for e in entrees if e.chemin_origine]
    doublons += sorted(set(origines) & set(chemins))
    if doublons:
        raise RefusPartition(
            "DOUBLON_CHEMIN",
            "chemin présent deux fois (ou origine de renommage aussi listée)",
            sorted(set(doublons)))
    imbriques = sorted(
        e.chemin for e in entrees
        if ".git" in e.chemin.split("/")
        or (e.chemin_origine and ".git" in e.chemin_origine.split("/"))
        or e.mode_git == "160000"
        or e.type_entree in ("depot_git", "sous_module"))
    if imbriques:
        raise RefusPartition(
            "DEPOT_GIT_IMBRIQUE",
            "dépôt git imbriqué / sous-module détecté : assignation manuelle "
            "exigée, jamais absorbé dans un lot", imbriques)
    typechanges = sorted(e.chemin for e in entrees if e.statut == " T")
    if typechanges:
        raise RefusPartition("TYPECHANGE_MANUEL",
                             "typechangé : arrêt et assignation manuelle",
                             typechanges)


def _nom_sensible(chemin: str) -> bool:
    base = chemin.rsplit("/", 1)[-1]
    if base == ".env.example":
        return False
    return any(p.search(base) for p in _NOMS_SENSIBLES)


def partitionner(entrees: Sequence[EntreeFixture],
                 regles: Sequence[RegleClasse] | None = None,
                 comptes_annonces: Mapping[str, int] | None = None,
                 ) -> ResultatPartition:
    """Classe chaque chemin exactement une fois, ou refuse nommément.

    Domaines disjoints : un ignoré ``!!`` ne matche que les classes
    IGNORE à verdict ; un chemin porcelain ne matche que lot / EXCLU-PRIVÉ
    / ABANDON. Zéro match = RELIQUAT (refus), deux matchs = recouvrement
    (refus) — jamais de première-règle-qui-gagne.
    """
    regles = tuple(regles) if regles is not None else regles_par_defaut()
    valider_regles(regles)
    if not entrees:
        raise RefusPartition(
            "PERIMETRE_VIDE",
            "aucun chemin fixture : RELIQUAT = 0 sur du vide ne prouve rien")
    _valider_entrees(entrees)

    affectations: list[Affectation] = []
    reliquat: list[str] = []
    for e in entrees:
        domaine = "ignore" if e.est_ignore else "porcelain"
        matches = [r for r in regles
                   if r.domaine == domaine and r.matche(e.chemin)]
        if len(matches) > 1:
            raise RefusPartition(
                "CLASSES_RECOUVRANTES",
                f"{e.chemin} matche {len(matches)} classes : "
                + ", ".join(r.nom for r in matches),
                [e.chemin], {"classes": [r.nom for r in matches]})
        if not matches:
            reliquat.append(e.chemin)
            continue
        r = matches[0]
        if e.type_entree == "dossier_vide" and r.destination == "LOT":
            raise RefusPartition(
                "DOSSIER_VIDE_EN_LOT",
                "un dossier vide ne survit pas à un commit : tar des exclus "
                "ou placeholder décidé", [e.chemin])
        if e.est_supprime and r.destination != "LOT":
            raise RefusPartition(
                "SUPPRIME_HORS_LOT",
                "un supprimé suivi ne peut pas partir en tar/abandon",
                [e.chemin], {"classe": r.nom})
        if r.destination == "LOT" and _nom_sensible(e.chemin):
            raise RefusPartition(
                "NOM_SENSIBLE_EN_LOT",
                "nom sensible (contrôle par nom seul) classé en lot : "
                "EXCLU-PRIVÉ + investigation exigés", [e.chemin],
                {"classe": r.nom})
        affectations.append(Affectation(e.chemin, r.nom, r.destination, r.verdict))

    if reliquat:
        ignores_sans_verdict = sorted(
            e.chemin for e in entrees
            if e.chemin in reliquat and e.est_ignore)
        raise RefusPartition(
            "RELIQUAT_NON_NUL",
            f"RELIQUAT = {len(reliquat)} sur {len(entrees)} : assignation "
            "manuelle consignée ou nouveau gel, jamais d'absorption silencieuse",
            sorted(reliquat),
            {"reliquat": len(reliquat), "total": len(entrees),
             "classes": len(affectations),
             "ignores_sans_verdict": ignores_sans_verdict})

    comptes: dict[str, int] = {}
    for a in affectations:
        comptes[a.classe] = comptes.get(a.classe, 0) + 1
    annonces = ({k: v for k, v in comptes_annonces.items() if v != 0}
                if comptes_annonces is not None else None)
    if annonces is not None and annonces != comptes:
        raise RefusPartition(
            "COMPTES_ANNONCES_DIVERGENTS",
            "comptes annoncés ≠ comptes de la partition",
            [], {"annonces": dict(comptes_annonces), "reels": comptes})
    resultat = ResultatPartition(
        affectations=tuple(sorted(affectations,
                                  key=lambda a: a.chemin.encode())),
        comptes=comptes, total=len(entrees), reliquat=())
    preuve = resultat.preuve
    assert preuve["exactement_une_fois"] and preuve["reliquat"] == 0
    assert preuve["somme_classes"] == resultat.total
    return resultat


# ------------------------------------------------- manifeste deux temps

@dataclass(frozen=True)
class MetadonneesV1:
    """Temps 1 : figées au gel. Ne contient ni journal ni hash d'artefact
    futur ; son propre SHA-256 est retourné à part (hors d'elle-même)."""

    contenu: dict
    manifeste_jsonl: str
    sha256_manifeste: str
    sha256_v1: str  # à consigner hors de l'artefact (message à Nlox…)


def _canonique(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode()


def _exiger_coherence(entrees: Sequence[EntreeFixture],
                      partition: ResultatPartition) -> dict[str, EntreeFixture]:
    par_chemin = {e.chemin: e for e in entrees}
    affectes = {a.chemin for a in partition.affectations}
    if set(par_chemin) != affectes or partition.total != len(entrees):
        raise RefusPartition(
            "MANIFESTE_DIVERGENT",
            "la partition ne couvre pas exactement ces entrées",
            sorted(set(par_chemin) ^ affectes))
    return par_chemin


def projection(entrees: Sequence[EntreeFixture],
               partition: ResultatPartition) -> tuple[tuple[str, str | None, str], ...]:
    """(chemin, sha256, mode_git) des inclus + EXCLU-PRIVÉ + ignorés tar.

    Supprimés, ABANDON, ignorés régénérables/abandon-signés : absents
    attendus, hors projection (vérifiés absents par ``verifier_projection``).
    """
    par_chemin = _exiger_coherence(entrees, partition)
    lignes = []
    for a in partition.affectations:
        e = par_chemin[a.chemin]
        if e.est_supprime:
            continue
        if a.destination in ("LOT", "EXCLU_PRIVE") or (
                a.destination == "IGNORE" and a.verdict == "tar_exclus"):
            lignes.append((e.chemin, e.sha256, e.mode_git))
    return tuple(sorted(lignes, key=lambda t: t[0].encode()))


def absents_attendus(entrees: Sequence[EntreeFixture],
                     partition: ResultatPartition) -> tuple[str, ...]:
    par_chemin = _exiger_coherence(entrees, partition)
    absents = []
    for a in partition.affectations:
        e = par_chemin[a.chemin]
        if e.est_supprime or a.destination == "ABANDON" or (
                a.destination == "IGNORE" and a.verdict != "tar_exclus"):
            absents.append(e.chemin)
        if e.chemin_origine:
            absents.append(e.chemin_origine)
    return tuple(sorted(set(absents), key=lambda c: c.encode()))


def hash_projection(proj: Sequence[tuple[str, str | None, str]]) -> str:
    octets = b"".join(
        f"{c}\x00{s or '-'}\x00{m}\n".encode()
        for c, s, m in sorted(proj, key=lambda t: t[0].encode()))
    return hashlib.sha256(octets).hexdigest()


def construire_metadonnees_v1(entrees: Sequence[EntreeFixture],
                              partition: ResultatPartition,
                              regles: Sequence[RegleClasse],
                              decisions: Mapping,
                              horodatage_gel: str) -> MetadonneesV1:
    route = decisions.get("route")
    if route not in ("R1", "R2"):
        raise RefusPartition(
            "DECISION_ROUTE_MANQUANTE",
            "route R1 (privé) / R2 (publication) non décidée : les "
            "métadonnées v1 exécutables exigent la décision de Nlox")
    if route == "R2" and decisions.get("accord_publication") is not True:
        raise RefusPartition(
            "DECISION_ROUTE_MANQUANTE",
            "R2 sans accord explicite de publication sur le contenu listé")
    par_chemin = _exiger_coherence(entrees, partition)
    lignes = []
    for a in partition.affectations:  # déjà triées en ordre d'octets
        e = par_chemin[a.chemin]
        lignes.append(json.dumps({
            "chemin": e.chemin, "statut": e.statut, "octets": e.octets,
            "sha256": e.sha256, "lot": a.classe, "mode_git": e.mode_git,
            "verdict": a.verdict,
        }, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
    manifeste = "".join(l + "\n" for l in lignes)
    sha_manifeste = hashlib.sha256(manifeste.encode()).hexdigest()
    classes_ignorees = [{
        "nom": r.nom, "verdict": r.verdict,
        "justification": r.justification,
        "commande_regeneration": r.commande_regeneration,
        "decision": r.decision,
        "compte": partition.comptes.get(r.nom, 0),
    } for r in regles if r.destination == "IGNORE"]
    contenu = {
        "version": 1,
        "type": "metadonnees",
        "horodatage_gel": horodatage_gel,
        "regles_sha256": hash_regles(regles),
        "manifeste_sha256": sha_manifeste,
        "projection_sha256": hash_projection(projection(entrees, partition)),
        "comptes": dict(sorted(partition.comptes.items())),
        "total": partition.total,
        "reliquat": 0,
        "classes_ignorees": classes_ignorees,
        "decisions": dict(decisions),
    }
    return MetadonneesV1(
        contenu=contenu, manifeste_jsonl=manifeste,
        sha256_manifeste=sha_manifeste,
        sha256_v1=hashlib.sha256(_canonique(contenu)).hexdigest())


_CLES_JOURNAL = frozenset({"journal", "evenements", "bundle_sha256",
                           "tar_exclus_sha256", "artefacts", "sha256_v1"})


def verifier_metadonnees_v1(v1: MetadonneesV1,
                            sha256_v1_attendu: str | None = None) -> dict:
    """Re-prouve v1 : hash externe, manifeste, comptes, aucun journal."""
    if _CLES_JOURNAL & set(v1.contenu):
        raise RefusPartition(
            "MANIFESTE_DEUX_TEMPS_VIOLE",
            "les métadonnées v1 contiennent du journal/artefact futur : "
            + ", ".join(sorted(_CLES_JOURNAL & set(v1.contenu))))
    if v1.contenu.get("version") != 1 or v1.contenu.get("reliquat") != 0:
        raise RefusPartition("MANIFESTE_DEUX_TEMPS_VIOLE",
                             "version ≠ 1 ou RELIQUAT ≠ 0 dans v1")
    sha_manifeste = hashlib.sha256(v1.manifeste_jsonl.encode()).hexdigest()
    if sha_manifeste != v1.sha256_manifeste != v1.contenu.get("manifeste_sha256"):
        raise RefusPartition("MANIFESTE_DIVERGENT",
                             "SHA-256 du manifeste JSONL ≠ v1")
    try:
        lignes = [json.loads(l) for l in v1.manifeste_jsonl.splitlines() if l]
        chemins = [l["chemin"] for l in lignes]
        total_v1 = v1.contenu["total"]
        comptes_v1 = v1.contenu["comptes"]
    except (ValueError, KeyError, TypeError) as exc:
        raise RefusPartition("MANIFESTE_DIVERGENT",
                             f"manifeste v1 illisible : {exc}") from exc
    if chemins != sorted(chemins, key=lambda c: c.encode()):
        raise RefusPartition("MANIFESTE_DIVERGENT",
                             "manifeste non trié en ordre d'octets")
    if len(set(chemins)) != len(chemins) or len(chemins) != total_v1:
        raise RefusPartition("MANIFESTE_DIVERGENT",
                             "chemins en double ou total ≠ lignes du manifeste")
    comptes: dict[str, int] = {}
    for l in lignes:
        comptes[l["lot"]] = comptes.get(l["lot"], 0) + 1
    if comptes != comptes_v1:
        raise RefusPartition("MANIFESTE_DIVERGENT",
                             "comptes v1 ≠ lignes du manifeste",
                             [], {"v1": comptes_v1, "lignes": comptes})
    sha_v1 = hashlib.sha256(_canonique(v1.contenu)).hexdigest()
    if sha_v1 != v1.sha256_v1 or (
            sha256_v1_attendu is not None and sha_v1 != sha256_v1_attendu):
        raise RefusPartition("MANIFESTE_DIVERGENT",
                             "SHA-256 externe de v1 ≠ contenu (v1 altérée ?)")
    return {"sha256_manifeste": sha_manifeste, "sha256_v1": sha_v1,
            "lignes": len(lignes), "reliquat": 0}


# Journal (temps 2) : append-only, chaîné, lié au manifeste v1.

TYPES_EVENEMENT = frozenset({
    "gel", "scan", "commit_lot", "bundle", "tar_exclus", "metadonnees",
    "upload", "retelechargement", "restauration", "projection_verifiee",
    "push", "incident"})
_TYPES_ARTEFACT = frozenset({"bundle", "tar_exclus", "metadonnees",
                             "upload", "retelechargement"})


@dataclass(frozen=True)
class Evenement:
    seq: int
    type: str
    horodatage: str
    details: dict
    hash_precedent: str
    hash_evenement: str


@dataclass(frozen=True)
class Journal:
    manifeste_sha256: str
    evenements: tuple[Evenement, ...] = field(default_factory=tuple)


def _hash_evenement(manifeste_sha256: str, seq: int, type_: str,
                    horodatage: str, details: Mapping,
                    hash_precedent: str) -> str:
    return hashlib.sha256(_canonique({
        "manifeste_sha256": manifeste_sha256, "seq": seq, "type": type_,
        "horodatage": horodatage, "details": dict(details),
        "hash_precedent": hash_precedent})).hexdigest()


def journal_vide(v1: MetadonneesV1) -> Journal:
    verifier_metadonnees_v1(v1)
    return Journal(manifeste_sha256=v1.sha256_manifeste)


def ajouter_evenement(journal: Journal, type_: str, horodatage: str,
                      details: Mapping | None = None) -> Journal:
    details = dict(details or {})
    if type_ not in TYPES_EVENEMENT:
        raise RefusPartition("JOURNAL_INVALIDE",
                             f"type d'événement inconnu : {type_}")
    if type_ in _TYPES_ARTEFACT and not _HASH_RE.match(
            str(details.get("sha256", ""))):
        raise RefusPartition(
            "JOURNAL_INVALIDE",
            f"événement {type_} sans sha256 d'artefact valide")
    if type_ == "commit_lot" and not (
            details.get("lot") and _HASH_RE.match(
                str(details.get("arbre_sha256", "")))):
        raise RefusPartition("JOURNAL_INVALIDE",
                             "commit_lot sans lot + arbre_sha256")
    try:
        _canonique(details)
        datetime.fromisoformat(horodatage)
    except (TypeError, ValueError) as exc:
        raise RefusPartition("JOURNAL_INVALIDE",
                             f"détails/horodatage invalides : {exc}") from exc
    precedent = (journal.evenements[-1].hash_evenement if journal.evenements
                 else journal.manifeste_sha256)
    seq = len(journal.evenements) + 1
    ev = Evenement(seq=seq, type=type_, horodatage=horodatage,
                   details=details, hash_precedent=precedent,
                   hash_evenement=_hash_evenement(
                       journal.manifeste_sha256, seq, type_, horodatage,
                       details, precedent))
    nouveau = Journal(journal.manifeste_sha256, journal.evenements + (ev,))
    verifier_journal(nouveau)
    return nouveau


def verifier_journal(journal: Journal,
                     horodatage_gel: str | None = None) -> dict:
    precedent = journal.manifeste_sha256
    dernier: datetime | None = None
    if horodatage_gel is not None:
        try:
            dernier = datetime.fromisoformat(horodatage_gel)
        except ValueError as exc:
            raise RefusPartition("JOURNAL_INVALIDE",
                                 f"horodatage de gel illisible : {exc}") from exc
    for i, ev in enumerate(journal.evenements, start=1):
        if ev.seq != i or ev.hash_precedent != precedent:
            raise RefusPartition("JOURNAL_DIVERGENT",
                                 f"chaîne rompue à seq={ev.seq}")
        attendu = _hash_evenement(journal.manifeste_sha256, ev.seq, ev.type,
                                  ev.horodatage, ev.details, ev.hash_precedent)
        if attendu != ev.hash_evenement:
            raise RefusPartition("JOURNAL_DIVERGENT",
                                 f"hash d'événement altéré à seq={ev.seq}")
        try:
            instant = datetime.fromisoformat(ev.horodatage)
        except ValueError as exc:
            raise RefusPartition(
                "JOURNAL_INVALIDE",
                f"horodatage illisible à seq={ev.seq} : {exc}") from exc
        if dernier is not None and instant < dernier:
            raise RefusPartition("JOURNAL_DIVERGENT",
                                 f"horodatage non monotone à seq={ev.seq}")
        dernier = instant
        precedent = ev.hash_evenement
    return {"evenements": len(journal.evenements),
            "hash_tete": precedent,
            "manifeste_sha256": journal.manifeste_sha256}


def verifier_deux_temps(v1: MetadonneesV1, journal: Journal,
                        sha256_v1_attendu: str | None = None) -> dict:
    """v1 figée + journal lié : le journal ne réécrit jamais v1."""
    preuve_v1 = verifier_metadonnees_v1(v1, sha256_v1_attendu)
    if journal.manifeste_sha256 != v1.sha256_manifeste:
        raise RefusPartition(
            "MANIFESTE_DEUX_TEMPS_VIOLE",
            "journal lié à un autre manifeste que les métadonnées v1")
    if v1.contenu.get("decisions", {}).get("route") == "R1" and any(
            ev.type == "push" for ev in journal.evenements):
        raise RefusPartition(
            "ROUTE_VIOLEE",
            "route R1 (privé d'abord) mais le journal contient un push : "
            "la publication est une étape séparée, décidée à part")
    preuve_journal = verifier_journal(
        journal, horodatage_gel=v1.contenu["horodatage_gel"])
    return {"v1": preuve_v1, "journal": preuve_journal}


# ------------------------------------------------------------- projection

def verifier_projection(proj_attendue: Sequence[tuple[str, str | None, str]],
                        restaurees: Sequence[EntreeRestauree],
                        absents: Sequence[str] = ()) -> dict:
    """Égalité (chemin, sha256, mode_git) + ABANDON/absents vérifiés absents."""
    chemins_r = [r.chemin for r in restaurees]
    doublons = sorted({c for c in chemins_r if chemins_r.count(c) > 1})
    if doublons:
        raise RefusPartition("PROJECTION_DIVERGENTE",
                             "chemins restaurés en double", doublons)
    chemins_a = [c for c, _, _ in proj_attendue]
    doublons_a = sorted({c for c in chemins_a if chemins_a.count(c) > 1})
    if doublons_a:
        raise RefusPartition("PROJECTION_DIVERGENTE",
                             "chemins en double dans la projection attendue",
                             doublons_a)
    contradiction = sorted(set(chemins_a) & set(absents))
    if contradiction:
        raise RefusPartition(
            "PROJECTION_DIVERGENTE",
            "chemins à la fois dans la projection et les absents attendus",
            contradiction)
    attendu = {c: (s, m) for c, s, m in proj_attendue}
    restaure = {r.chemin: (r.sha256, r.mode_git) for r in restaurees}
    manquants = sorted(set(attendu) - set(restaure))
    en_trop = sorted(set(restaure) - set(attendu))
    divergents = sorted(c for c in set(attendu) & set(restaure)
                        if attendu[c] != restaure[c])
    absents_presents = sorted(set(absents) & set(restaure))
    if manquants or en_trop or divergents or absents_presents:
        raise RefusPartition(
            "PROJECTION_DIVERGENTE",
            "projection restaurée ≠ projection du manifeste",
            sorted(set(manquants + en_trop + divergents + absents_presents)),
            {"manquants": manquants, "en_trop": en_trop,
             "divergents": divergents,
             "absents_presents": absents_presents})
    return {"chemins": len(attendu),
            "projection_sha256": hash_projection(proj_attendue),
            "absents_verifies": len(set(absents))}
