"""Registre candidat fermé d'outils ``yourcut.*`` — prototype logique pure.

Simulation uniquement : aucun enregistrement MCP, aucun outil réel, aucune
E/S, aucun réseau. Les entrées sont **déclarées** par l'appelant (nom,
statut, palier, scope, effet, approbation, alias, propriétaire, résumé) ;
ce module ne prétend ni que ces outils existent, ni qu'un registre réel
est gelé. Il valide un ensemble candidat fermé et le sérialise de façon
déterministe avec empreinte SHA-256, pour pouvoir comparer deux candidats
et détecter toute altération.

Règles du prototype (choix explicites, à confirmer avant tout gel réel) :

- noms **plats** : exactement ``yourcut.<objet>_<action>`` en ASCII
  minuscule, un seul point, pas de niveau imbriqué, pas de double
  souligné, suffixes réservés refusés (``admin``, ``dispatch``…) ;
- statuts fermés : ``branche`` (exposé), ``candidat`` (déclaré, non
  exposé), ``propose`` (hors plafond, justification obligatoire),
  ``deprecie`` (non exposé, remplaçant obligatoire). Tout autre statut
  — dont ``alias`` et ``ui_only`` — est refusé : un alias n'est pas un
  statut, c'est un champ séparé, **jamais exposé** ;
- paliers fermés : ``socle``, ``v2``, ``maturite``, ``hors`` avec matrice
  statut × palier (voir ``MATRICE_STATUT_PALIER``) ;
- scopes requis fermés : ``quantum:yourcut:read`` / ``:write`` seulement.
  ``quantum:full`` et un hypothétique ``quantum:yourcut:enhanced`` sont
  refusés comme scope requis ; ``enhanced`` est un niveau d'approbation
  orthogonal, jamais un scope. Effet ``read`` ⇔ scope read +
  approbation ``none`` ; effet ``write`` ⇔ scope write + approbation
  ``plan`` ou ``enhanced`` (scope ≠ approbation) ;
- plafond : ``branche + candidat`` ≤ plafond (défaut et maximum
  ``PLAFOND_MAX`` = 120). Les ``propose`` sont hors plafond mais bornés
  (``MAX_PROPOSES``) pour interdire une file d'attente illimitée ; les
  ``deprecie`` non exposés ne comptent pas. Compteurs toujours rapportés,
  même en cas de refus ;
- anti-doublon : nom exact, nom normalisé (casse/séparateurs/accents),
  alias dupliqué ou masquant un canonique, alias en chaîne ;
- anti quasi-homonyme : même ensemble de jetons dans un autre ordre,
  singulier/pluriel, ou distance d'édition faible entre suffixes.
  Un alias proche de **sa propre** cible est toléré (migration
  ``publish_metrics_get`` → ``publish_metric_get``) ; proche d'un autre
  canonique, il est refusé ;
- sérialisation JSON canonique : entrées triées par nom, clés triées,
  alias triés, séparateurs fixes, UTF-8 ; empreinte SHA-256 du corps
  canonique. Le rechargement refuse les clés JSON dupliquées, les champs
  inconnus, une empreinte fausse et tout texte non canonique.

Limite assumée : le cas réel d'un dry-run en scope write sans approbation
(type ``plan_preview``) n'est pas modélisé ici ; il devra être tranché
avant tout gel. Voir ``docs/catalogue/registre-candidat-sim.md``.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

__all__ = [
    "SCHEMA", "STATUTS", "PALIERS", "MATRICE_STATUT_PALIER",
    "SCOPE_READ", "SCOPE_WRITE", "SCOPES_AUTORISES",
    "EFFETS", "APPROBATIONS", "PLAFOND_MAX", "MAX_PROPOSES",
    "MAX_ENTREES", "MAX_ALIAS_PAR_ENTREE", "SUFFIXES_RESERVES",
    "Entree", "Probleme", "Rapport", "RegistreInvalide",
    "RegistreCandidat", "valider", "construire", "depuis_dicts",
    "serialiser", "empreinte", "charger", "distance_edition",
    "cle_normalisee",
]

SCHEMA = "registre-candidat-sim/1"

STATUTS = ("branche", "candidat", "propose", "deprecie")
PALIERS = ("socle", "v2", "maturite", "hors")
MATRICE_STATUT_PALIER: Mapping[str, tuple[str, ...]] = {
    "branche": ("socle", "v2", "maturite"),
    "candidat": ("v2", "maturite"),
    "propose": ("hors",),
    "deprecie": ("hors",),
}

SCOPE_READ = "quantum:yourcut:read"
SCOPE_WRITE = "quantum:yourcut:write"
SCOPES_AUTORISES = (SCOPE_READ, SCOPE_WRITE)
EFFETS = ("read", "write")
APPROBATIONS = ("none", "plan", "enhanced")

PLAFOND_MAX = 120
MAX_PROPOSES = 30
MAX_ENTREES = 250
MAX_ALIAS_PAR_ENTREE = 3
MAX_NOM = 64
MAX_RESUME = 200

SUFFIXES_RESERVES = frozenset({
    "admin", "dispatch", "raw", "eval", "exec", "shell", "system",
    "internal", "debug", "mcp",
})

_NOM_RE = re.compile(r"^yourcut\.[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")
_CHAMPS = frozenset({
    "nom", "statut", "palier", "scope", "effet", "approbation",
    "alias", "proprietaire", "resume", "justification", "remplacant",
})
_CHAMPS_OBLIGATOIRES = (
    "nom", "statut", "palier", "scope", "effet", "approbation",
    "proprietaire", "resume",
)


@dataclass(frozen=True)
class Entree:
    """Entrée déclarée du candidat. Aucun handler : rien n'est branché."""

    nom: str
    statut: str
    palier: str
    scope: str
    effet: str
    approbation: str
    proprietaire: str
    resume: str
    alias: tuple[str, ...] = ()
    justification: Optional[str] = None
    remplacant: Optional[str] = None

    def __post_init__(self) -> None:
        # Copie défensive : une liste passée par l'appelant ne doit pas
        # pouvoir muter l'entrée après validation.
        if isinstance(self.alias, str):
            raise TypeError("alias : tuple de noms plats, pas une chaîne")
        object.__setattr__(self, "alias", tuple(self.alias or ()))

    @property
    def expose(self) -> bool:
        """Seul un outil ``branche`` serait exposé ; jamais un alias."""
        return self.statut == "branche"

    def vers_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "alias": sorted(self.alias),
            "approbation": self.approbation,
            "effet": self.effet,
            "nom": self.nom,
            "palier": self.palier,
            "proprietaire": self.proprietaire,
            "resume": self.resume,
            "scope": self.scope,
            "statut": self.statut,
        }
        if self.justification is not None:
            d["justification"] = self.justification
        if self.remplacant is not None:
            d["remplacant"] = self.remplacant
        return d


@dataclass(frozen=True)
class Probleme:
    code: str
    message: str
    nom: Optional[str] = None


@dataclass(frozen=True)
class Rapport:
    erreurs: tuple[Probleme, ...] = ()
    avertissements: tuple[Probleme, ...] = ()
    compteurs: Mapping[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.erreurs

    def codes(self) -> tuple[str, ...]:
        return tuple(p.code for p in self.erreurs)


class RegistreInvalide(ValueError):
    def __init__(self, rapport: Rapport) -> None:
        self.rapport = rapport
        detail = "; ".join(f"{p.code}({p.nom or '-'})" for p in rapport.erreurs)
        super().__init__(f"registre candidat invalide : {detail}")


def cle_normalisee(nom: str) -> str:
    """Clé anti-doublon : accents retirés, casse et séparateurs unifiés."""
    sans_accent = "".join(
        c for c in unicodedata.normalize("NFKD", nom)
        if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", sans_accent.lower()).strip("_")


def _suffixe(nom: str) -> str:
    return nom[len("yourcut."):] if nom.startswith("yourcut.") else nom


def _singulier(jeton: str) -> str:
    return jeton[:-1] if len(jeton) > 3 and jeton.endswith("s") else jeton


def distance_edition(a: str, b: str) -> int:
    """Distance de Levenshtein (logique pure, entrées bornées)."""
    if a == b:
        return 0
    precedent = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        courant = [i]
        for j, cb in enumerate(b, 1):
            courant.append(min(precedent[j] + 1, courant[j - 1] + 1,
                               precedent[j - 1] + (ca != cb)))
        precedent = courant
    return precedent[-1]


def _quasi_homonymes(suffixe_a: str, suffixe_b: str) -> Optional[str]:
    """Motif de quasi-homonymie entre deux suffixes, ou None."""
    if suffixe_a == suffixe_b:
        return None  # doublon exact : autre code
    jetons_a = suffixe_a.split("_")
    jetons_b = suffixe_b.split("_")
    if sorted(jetons_a) == sorted(jetons_b):
        return "mêmes jetons dans un autre ordre"
    if [_singulier(j) for j in jetons_a] == [_singulier(j) for j in jetons_b]:
        return "singulier/pluriel"
    seuil = 2 if max(len(suffixe_a), len(suffixe_b)) >= 14 else 1
    if min(len(suffixe_a), len(suffixe_b)) >= 6 and \
            distance_edition(suffixe_a, suffixe_b) <= seuil:
        return "distance d'édition faible"
    return None


def _verifier_nom(nom: Any, erreurs: list[Probleme], *, alias: bool = False) -> bool:
    etiquette = "alias" if alias else "nom"
    if not isinstance(nom, str) or not nom:
        erreurs.append(Probleme("nom_invalide", f"{etiquette} absent ou non textuel"))
        return False
    if len(nom) > MAX_NOM or not _NOM_RE.match(nom):
        erreurs.append(Probleme(
            "nom_invalide",
            f"{etiquette} {nom!r} : forme plate yourcut.<objet>_<action> "
            "ASCII minuscule exigée", nom))
        return False
    if _suffixe(nom).split("_")[-1] in SUFFIXES_RESERVES or \
            _suffixe(nom) in SUFFIXES_RESERVES:
        erreurs.append(Probleme(
            "nom_reserve", f"{etiquette} {nom!r} : suffixe réservé", nom))
        return False
    return True


def valider(entrees: Sequence[Entree], plafond: int = PLAFOND_MAX) -> Rapport:
    """Valide un candidat fermé. Ne lève jamais sur donnée invalide."""
    erreurs: list[Probleme] = []
    avertissements: list[Probleme] = []
    entrees = list(entrees or ())

    plafond_valide = isinstance(plafond, int) and not isinstance(plafond, bool) \
        and 1 <= plafond <= PLAFOND_MAX
    if not plafond_valide:
        erreurs.append(Probleme(
            "plafond_invalide",
            f"plafond {plafond!r} : entier entre 1 et {PLAFOND_MAX} exigé"))
        plafond = PLAFOND_MAX

    compteurs = {
        "total": len(entrees),
        "branche": sum(1 for e in entrees if getattr(e, "statut", None) == "branche"),
        "candidat": sum(1 for e in entrees if getattr(e, "statut", None) == "candidat"),
        "propose": sum(1 for e in entrees if getattr(e, "statut", None) == "propose"),
        "deprecie": sum(1 for e in entrees if getattr(e, "statut", None) == "deprecie"),
        "alias": sum(len(getattr(e, "alias", ()) or ()) for e in entrees),
        "plafond": plafond,
    }
    compteurs["comptes_plafond"] = compteurs["branche"] + compteurs["candidat"]
    compteurs["restant"] = plafond - compteurs["comptes_plafond"]
    compteurs["depassement"] = max(0, -compteurs["restant"])
    compteurs["exposes"] = compteurs["branche"]

    if not entrees:
        erreurs.append(Probleme("registre_vide", "aucune entrée déclarée"))
        return Rapport(tuple(erreurs), tuple(avertissements), compteurs)
    if len(entrees) > MAX_ENTREES:
        erreurs.append(Probleme(
            "trop_entrees", f"{len(entrees)} entrées > {MAX_ENTREES} (borne prototype)"))
    if compteurs["depassement"]:
        erreurs.append(Probleme(
            "depassement_plafond",
            f"{compteurs['comptes_plafond']} comptés > plafond {plafond}"))
    if compteurs["propose"] > MAX_PROPOSES:
        erreurs.append(Probleme(
            "trop_proposes",
            f"{compteurs['propose']} propose > {MAX_PROPOSES} (file bornée)"))

    noms: dict[str, Entree] = {}
    cles: dict[str, str] = {}
    for e in entrees:
        if not isinstance(e, Entree):
            erreurs.append(Probleme("entree_invalide", f"entrée non typée : {type(e).__name__}"))
            continue
        nom_ok = _verifier_nom(e.nom, erreurs)
        if isinstance(e.nom, str):
            if e.nom in noms:
                erreurs.append(Probleme("doublon", f"nom dupliqué {e.nom!r}", e.nom))
            else:
                noms[e.nom] = e
            cle = cle_normalisee(e.nom)
            if cle in cles and cles[cle] != e.nom:
                erreurs.append(Probleme(
                    "doublon_normalise",
                    f"{e.nom!r} normalisé comme {cles[cle]!r}", e.nom))
            else:
                cles.setdefault(cle, e.nom)

        if e.statut not in STATUTS:
            erreurs.append(Probleme(
                "statut_inconnu",
                f"statut {e.statut!r} hors ensemble fermé {STATUTS} "
                "(un alias n'est pas un statut)", e.nom if isinstance(e.nom, str) else None))
        if e.palier not in PALIERS:
            erreurs.append(Probleme("palier_inconnu", f"palier {e.palier!r} inconnu", e.nom))
        elif isinstance(e.statut, str) and e.statut in MATRICE_STATUT_PALIER and \
                e.palier not in MATRICE_STATUT_PALIER[e.statut]:
            erreurs.append(Probleme(
                "matrice_statut_palier",
                f"{e.statut} n'admet pas le palier {e.palier}", e.nom))

        if e.scope not in SCOPES_AUTORISES:
            erreurs.append(Probleme(
                "scope_invalide",
                f"scope requis {e.scope!r} refusé : seuls {SCOPES_AUTORISES} "
                "(quantum:full jamais requis, enhanced n'est pas un scope)", e.nom))
        if e.effet not in EFFETS:
            erreurs.append(Probleme("effet_inconnu", f"effet {e.effet!r} inconnu", e.nom))
        if e.approbation not in APPROBATIONS:
            erreurs.append(Probleme(
                "approbation_inconnue", f"approbation {e.approbation!r} inconnue", e.nom))
        if e.effet == "read" and (e.scope != SCOPE_READ or e.approbation != "none"):
            erreurs.append(Probleme(
                "incoherence_lecture",
                "lecture ⇔ scope read + approbation none", e.nom))
        if e.effet == "write" and (e.scope != SCOPE_WRITE
                                   or e.approbation not in ("plan", "enhanced")):
            erreurs.append(Probleme(
                "incoherence_ecriture",
                "écriture ⇔ scope write + approbation plan|enhanced", e.nom))

        if not isinstance(e.proprietaire, str) or not e.proprietaire.strip() \
                or len(e.proprietaire) > 80:
            erreurs.append(Probleme("proprietaire_manquant", "propriétaire obligatoire", e.nom))
        if not isinstance(e.resume, str) or not e.resume.strip() \
                or len(e.resume) > MAX_RESUME:
            erreurs.append(Probleme(
                "resume_invalide", f"résumé non vide ≤ {MAX_RESUME} caractères", e.nom))
        if e.justification is not None and not (
                isinstance(e.justification, str) and e.justification.strip()):
            erreurs.append(Probleme(
                "justification_invalide", "justification textuelle non vide", e.nom))
        if e.remplacant is not None and not isinstance(e.remplacant, str):
            erreurs.append(Probleme(
                "remplacant_invalide", "remplacant : nom plat textuel", e.nom))
        if e.statut in ("candidat", "propose") and \
                not (isinstance(e.justification, str) and e.justification.strip()):
            erreurs.append(Probleme(
                "justification_manquante",
                f"{e.statut} exige une justification déclarée", e.nom))
        if e.statut == "deprecie":
            if not e.remplacant:
                erreurs.append(Probleme(
                    "remplacant_manquant", "deprecie exige un remplaçant", e.nom))
            elif e.remplacant == e.nom:
                erreurs.append(Probleme(
                    "remplacant_soi", "un outil ne se remplace pas lui-même", e.nom))
        elif e.remplacant is not None:
            erreurs.append(Probleme(
                "remplacant_inattendu",
                "remplacant réservé au statut deprecie", e.nom))

        if e.alias and e.statut in ("propose", "deprecie"):
            erreurs.append(Probleme(
                "alias_statut_invalide",
                "alias seulement sur branche/candidat (cible retenue)", e.nom))
        if len(e.alias) > MAX_ALIAS_PAR_ENTREE:
            erreurs.append(Probleme(
                "trop_alias", f">{MAX_ALIAS_PAR_ENTREE} alias pour une entrée", e.nom))
        for a in e.alias:
            _verifier_nom(a, erreurs, alias=True)
            if a == e.nom:
                erreurs.append(Probleme("alias_soi", "alias identique au canonique", e.nom))

    # Remplaçants : cible existante et non dépréciée (donc pas de cycle).
    for e in entrees:
        if isinstance(e, Entree) and e.statut == "deprecie" and e.remplacant \
                and e.remplacant != e.nom:
            cible = noms.get(e.remplacant) if isinstance(e.remplacant, str) else None
            if cible is None:
                erreurs.append(Probleme(
                    "remplacant_inconnu", f"remplaçant {e.remplacant!r} absent", e.nom))
            elif cible.statut == "deprecie":
                erreurs.append(Probleme(
                    "remplacant_deprecie",
                    f"remplaçant {e.remplacant!r} lui-même déprécié", e.nom))
            elif cible.statut not in ("branche", "candidat"):
                erreurs.append(Probleme(
                    "remplacant_non_retenu",
                    f"remplaçant {e.remplacant!r} ni branche ni candidat "
                    f"(statut {cible.statut!r})", e.nom))

    # Alias : jamais un canonique, jamais partagés, jamais en chaîne.
    alias_vus: dict[str, str] = {}
    for e in entrees:
        if not isinstance(e, Entree):
            continue
        for a in e.alias:
            if not isinstance(a, str):
                continue
            if a in noms and a != e.nom:
                erreurs.append(Probleme(
                    "alias_masque_canonique",
                    f"alias {a!r} masque le canonique d'une autre entrée", e.nom))
            if a in alias_vus:
                erreurs.append(Probleme(
                    "alias_duplique",
                    f"alias {a!r} déjà déclaré par {alias_vus[a]!r}", e.nom))
            else:
                alias_vus[a] = e.nom
            cle = cle_normalisee(a)
            if cle in cles and cles[cle] != a:
                erreurs.append(Probleme(
                    "alias_doublon_normalise",
                    f"alias {a!r} normalisé comme {cles[cle]!r}", e.nom))

    # Quasi-homonymes entre canoniques, puis alias vs autres canoniques.
    valides = [e for e in entrees if isinstance(e, Entree)
               and isinstance(e.nom, str) and _NOM_RE.match(e.nom)]
    for i, a in enumerate(valides):
        for b in valides[i + 1:]:
            if a.nom == b.nom:
                continue
            motif = _quasi_homonymes(_suffixe(a.nom), _suffixe(b.nom))
            if motif:
                erreurs.append(Probleme(
                    "quasi_homonyme",
                    f"{a.nom!r} ≈ {b.nom!r} ({motif})", a.nom))
            elif _suffixe(b.nom).startswith(_suffixe(a.nom) + "_") or \
                    _suffixe(a.nom).startswith(_suffixe(b.nom) + "_"):
                avertissements.append(Probleme(
                    "prefixe_partage",
                    f"{a.nom!r} est préfixe de l'autre nom : vérifier la confusion",
                    a.nom))
    for e in valides:
        for a in e.alias:
            if not isinstance(a, str) or not _NOM_RE.match(a):
                continue
            for autre in valides:
                if autre.nom in (e.nom, a):
                    continue  # proche de sa propre cible : migration tolérée
                motif = _quasi_homonymes(_suffixe(a), _suffixe(autre.nom))
                if motif:
                    erreurs.append(Probleme(
                        "alias_quasi_homonyme",
                        f"alias {a!r} de {e.nom!r} ≈ {autre.nom!r} ({motif})", e.nom))

    return Rapport(tuple(erreurs), tuple(avertissements), compteurs)


@dataclass(frozen=True)
class RegistreCandidat:
    """Ensemble fermé validé. Immuable ; aucune inscription dynamique."""

    entrees: tuple[Entree, ...]
    plafond: int = PLAFOND_MAX
    rapport: Rapport = field(default_factory=Rapport, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "entrees", tuple(self.entrees))
        rapport = valider(self.entrees, self.plafond)
        object.__setattr__(self, "rapport", rapport)
        if not rapport.ok:
            raise RegistreInvalide(rapport)

    def noms(self) -> tuple[str, ...]:
        return tuple(sorted(e.nom for e in self.entrees))

    def noms_exposes(self) -> tuple[str, ...]:
        """Noms qui seraient listés : ``branche`` seulement, zéro alias."""
        return tuple(sorted(e.nom for e in self.entrees if e.expose))

    def contient(self, nom: str) -> bool:
        """Fermé : un alias ou un inconnu n'est pas contenu comme outil."""
        return any(e.nom == nom for e in self.entrees)

    def obtenir(self, nom: str) -> Entree:
        for e in self.entrees:
            if e.nom == nom:
                return e
        raise KeyError(f"outil hors registre candidat fermé : {nom!r} "
                       "(les alias ne sont pas des outils)")

    def resoudre_alias(self, alias: str) -> Optional[str]:
        """Migration interne seulement : alias → canonique, jamais exposé."""
        for e in self.entrees:
            if alias in e.alias:
                return e.nom
        return None

    def corps(self) -> dict[str, Any]:
        return {
            "entrees": [e.vers_dict()
                        for e in sorted(self.entrees, key=lambda e: e.nom)],
            "plafond": self.plafond,
            "schema": SCHEMA,
        }


def construire(entrees: Iterable[Entree],
               plafond: int = PLAFOND_MAX) -> RegistreCandidat:
    return RegistreCandidat(tuple(entrees), plafond)


def depuis_dicts(dicts: Sequence[Mapping[str, Any]],
                 plafond: int = PLAFOND_MAX) -> RegistreCandidat:
    """Construction stricte depuis des dicts déclarés (champs fermés)."""
    erreurs: list[Probleme] = []
    entrees: list[Entree] = []
    for d in dicts or ():
        if not isinstance(d, Mapping):
            erreurs.append(Probleme("entree_invalide", "entrée non objet"))
            continue
        inconnus = set(d) - _CHAMPS
        if inconnus:
            erreurs.append(Probleme(
                "champ_inconnu", f"champs hors schéma : {sorted(inconnus)}",
                d.get("nom") if isinstance(d.get("nom"), str) else None))
        manquants = [c for c in _CHAMPS_OBLIGATOIRES if c not in d]
        if manquants:
            erreurs.append(Probleme(
                "champ_manquant", f"champs obligatoires absents : {manquants}",
                d.get("nom") if isinstance(d.get("nom"), str) else None))
            continue
        alias = d.get("alias", ())
        if not isinstance(alias, (list, tuple)) or \
                not all(isinstance(a, str) for a in alias):
            erreurs.append(Probleme("alias_invalide", "alias : liste de noms plats",
                                    d.get("nom")))
            alias = ()
        entrees.append(Entree(
            nom=d["nom"], statut=d["statut"], palier=d["palier"],
            scope=d["scope"], effet=d["effet"], approbation=d["approbation"],
            proprietaire=d["proprietaire"], resume=d["resume"],
            alias=tuple(alias), justification=d.get("justification"),
            remplacant=d.get("remplacant")))
    if erreurs:
        rapport = valider(entrees, plafond)
        raise RegistreInvalide(Rapport(
            tuple(erreurs) + rapport.erreurs, rapport.avertissements,
            rapport.compteurs))
    return construire(entrees, plafond)


def _json_canonique(objet: Any) -> str:
    return json.dumps(objet, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def empreinte(registre: RegistreCandidat) -> str:
    """SHA-256 hex du corps canonique (sans le champ empreinte)."""
    return hashlib.sha256(
        _json_canonique(registre.corps()).encode("utf-8")).hexdigest()


def serialiser(registre: RegistreCandidat) -> str:
    """JSON déterministe : même candidat ⇒ même texte, quel que soit l'ordre."""
    enveloppe = {"empreinte": empreinte(registre), "registre": registre.corps()}
    return _json_canonique(enveloppe)


def _sans_cles_dupliquees(paires: list[tuple[str, Any]]) -> dict[str, Any]:
    objet: dict[str, Any] = {}
    for cle, valeur in paires:
        if cle in objet:
            raise ValueError(f"clé JSON dupliquée : {cle!r}")
        objet[cle] = valeur
    return objet


def charger(texte: str) -> RegistreCandidat:
    """Recharge et revérifie : canonique, empreinte, schéma, validation."""
    if not isinstance(texte, str) or len(texte) > 1_000_000:
        raise RegistreInvalide(Rapport((Probleme(
            "json_invalide", "texte JSON absent ou > 1 Mo (borne prototype)"),)))
    try:
        enveloppe = json.loads(texte, object_pairs_hook=_sans_cles_dupliquees)
    except (ValueError, TypeError) as exc:
        raise RegistreInvalide(Rapport((Probleme(
            "json_invalide", f"JSON illisible ou clé dupliquée : {exc}"),))) from exc
    if not isinstance(enveloppe, dict) or set(enveloppe) != {"empreinte", "registre"}:
        raise RegistreInvalide(Rapport((Probleme(
            "enveloppe_invalide", "enveloppe {empreinte, registre} exigée"),)))
    corps = enveloppe["registre"]
    if not isinstance(corps, dict) or set(corps) != {"entrees", "plafond", "schema"} \
            or corps.get("schema") != SCHEMA \
            or not isinstance(corps.get("entrees"), list):
        raise RegistreInvalide(Rapport((Probleme(
            "schema_invalide", f"corps {SCHEMA} {{entrees, plafond, schema}} exigé"),)))
    registre = depuis_dicts(corps["entrees"], corps["plafond"])
    if enveloppe["empreinte"] != empreinte(registre):
        raise RegistreInvalide(Rapport((Probleme(
            "empreinte_invalide", "empreinte différente du corps recalculé"),)))
    if texte != serialiser(registre):
        raise RegistreInvalide(Rapport((Probleme(
            "non_canonique",
            "texte valide mais non canonique (ordre/espaces) : refusé"),)))
    return registre
