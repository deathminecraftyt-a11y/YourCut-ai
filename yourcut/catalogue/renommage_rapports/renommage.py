"""Plan dry-run du renommage des rapports catalogue (logique pure, aucune E/S).

Contexte : le validateur fail-closed (``docs/catalogue/validateur-matrice.md``)
ne trouve qu'un seul écart réel — 20 rapports nommés ``agent-NN.json`` au lieu
de la forme canonique ``agent-NNN.json`` (plan-build-matrix §0.4). Ce module
prépare ce renommage **sans jamais l'exécuter** : l'appelant fournit
l'inventaire en mémoire ``{nom: octets}``, le module rend un plan vérifié
(sources, cibles, SHA-256 avant/après simulés) ou un refus motivé.

Garanties (fail-closed, comme le validateur) :

- aucune lecture/écriture disque, aucun renommage réel : que des dicts ;
- collision = refus total : si une cible existe déjà, si deux sources visent
  la même cible ou portent le même numéro, le plan rendu est vide
  (``renommages == ()``), jamais un plan partiel applicable par erreur ;
- inventaire complet exigé par défaut (numéros 1–150, chacun une fois) ;
- hash avant/après : le plan porte le SHA-256 de chaque fichier avant et
  après simulation ; :func:`simuler_renommage` refuse un inventaire dont les
  hash ne correspondent plus au plan (plan périmé), et
  :func:`verifier_apres` prouve, après un éventuel renommage réel fait par
  l'appelant, que chaque contenu est inchangé octet pour octet ;
- aucune donnée absurde ne fait planter le planificateur : tout écart
  devient une :class:`ErreurRenommage` nommée, collectée en une passe.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Tuple, Union

__all__ = [
    "NUMEROS_CATALOGUE",
    "ErreurRenommage",
    "PlanRenommage",
    "RapportVerification",
    "Renommage",
    "RenommageRefuseError",
    "nom_canonique",
    "planifier_renommage",
    "simuler_renommage",
    "verifier_apres",
]

NUMEROS_CATALOGUE: Tuple[int, ...] = tuple(range(1, 151))

# Forme acceptée en entrée : agent-<chiffres>.json (le padding est jugé après).
_MOTIF_NOM = re.compile(r"^agent-([0-9]+)\.json$")


def nom_canonique(numero: int) -> str:
    """Nom canonique paddé sur 3 chiffres, ex. ``18 -> agent-018.json``."""
    if type(numero) is not int or not 1 <= numero <= 999:
        raise ValueError(f"numéro d'agent invalide : {numero!r}")
    return f"agent-{numero:03d}.json"


@dataclass(frozen=True)
class ErreurRenommage:
    code: str
    message: str
    fichier: Optional[str] = None
    cible: Optional[str] = None
    numero: Optional[int] = None

    def resume(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "fichier": self.fichier,
            "cible": self.cible,
            "numero": self.numero,
        }


@dataclass(frozen=True)
class Renommage:
    source: str
    cible: str
    numero: int
    sha256: str  # identique avant et après : seul le nom change

    def resume(self) -> dict:
        return {
            "source": self.source,
            "cible": self.cible,
            "numero": self.numero,
            "sha256": self.sha256,
        }


@dataclass(frozen=True)
class PlanRenommage:
    """Résultat du dry-run. Si ``erreurs`` est non vide, le plan est vide."""

    renommages: Tuple[Renommage, ...]
    inchanges: Tuple[str, ...]
    erreurs: Tuple[ErreurRenommage, ...]
    hashes_avant: Tuple[Tuple[str, str], ...]  # (nom, sha256), trié par nom
    hashes_apres_simules: Tuple[Tuple[str, str], ...]

    @property
    def ok(self) -> bool:
        return not self.erreurs

    def exiger_valide(self) -> "PlanRenommage":
        if self.erreurs:
            raise RenommageRefuseError(self)
        return self

    def resume(self) -> dict:
        return {
            "ok": self.ok,
            "nb_fichiers": len(self.hashes_avant),
            "nb_renommages": len(self.renommages),
            "nb_inchanges": len(self.inchanges),
            "renommages": [r.resume() for r in self.renommages],
            "inchanges": list(self.inchanges),
            "hashes_avant": dict(self.hashes_avant),
            "hashes_apres_simules": dict(self.hashes_apres_simules),
            "hashes_identiques": (
                Counter(h for _, h in self.hashes_avant)
                == Counter(h for _, h in self.hashes_apres_simules)
                if self.ok
                else None
            ),
            "erreurs": [e.resume() for e in self.erreurs],
        }


@dataclass(frozen=True)
class RapportVerification:
    """Preuve avant/après : mêmes contenus, seuls les noms du plan changent."""

    erreurs: Tuple[ErreurRenommage, ...]

    @property
    def ok(self) -> bool:
        return not self.erreurs

    def resume(self) -> dict:
        return {
            "ok": self.ok,
            "erreurs": [e.resume() for e in self.erreurs],
        }


class RenommageRefuseError(ValueError):
    """Levée par ``PlanRenommage.exiger_valide`` ; porte le plan refusé."""

    def __init__(self, plan: PlanRenommage) -> None:
        self.plan = plan
        codes = ", ".join(sorted({e.code for e in plan.erreurs}))
        super().__init__(f"plan de renommage refusé ({codes})")


Inventaire = Union[Mapping[str, bytes], Iterable[Tuple[str, bytes]]]


def _sha256(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()


def _normaliser_inventaire(inventaire, erreurs):
    """Rend [(nom, octets)] ou None si la forme même est inutilisable.

    Accepte un mapping ou un itérable de paires (ce dernier permet de
    détecter un nom en double, impossible dans un dict). Ne mute rien.
    """
    if isinstance(inventaire, Mapping):
        paires = list(inventaire.items())
    elif isinstance(inventaire, (str, bytes, bytearray)) or inventaire is None:
        erreurs.append(
            ErreurRenommage(
                "type_inventaire",
                "inventaire attendu : mapping {nom: octets} ou paires "
                f"(nom, octets), reçu {type(inventaire).__name__}",
            )
        )
        return None
    else:
        try:
            paires = list(inventaire)
        except TypeError:
            erreurs.append(
                ErreurRenommage(
                    "type_inventaire",
                    "inventaire non itérable : "
                    f"{type(inventaire).__name__}",
                )
            )
            return None
    entrees = []
    for paire in paires:
        if not isinstance(paire, (tuple, list)) or len(paire) != 2:
            erreurs.append(
                ErreurRenommage(
                    "type_inventaire",
                    f"entrée d'inventaire illisible : {paire!r:.80}",
                )
            )
            continue
        nom, contenu = paire
        if not isinstance(nom, str):
            erreurs.append(
                ErreurRenommage(
                    "type_nom",
                    f"nom de fichier non textuel : {nom!r:.80}",
                )
            )
            continue
        if isinstance(contenu, (bytearray, memoryview)):
            contenu = bytes(contenu)
        if not isinstance(contenu, bytes):
            erreurs.append(
                ErreurRenommage(
                    "type_contenu",
                    "contenu attendu en octets (hash sans ambiguïté "
                    f"d'encodage), reçu {type(contenu).__name__}",
                    fichier=nom,
                )
            )
            continue
        entrees.append((nom, contenu))
    return entrees


def _numeros_attendus(numeros_attendus, erreurs):
    """Ensemble attendu, ou None = pas d'exigence de complétude."""
    if numeros_attendus is None:
        return None
    try:
        numeros = list(numeros_attendus)
    except TypeError:
        erreurs.append(
            ErreurRenommage(
                "parametre_invalide", "numeros_attendus non itérable"
            )
        )
        return None
    vus = set()
    for numero in numeros:
        if type(numero) is not int or not 1 <= numero <= 150:
            erreurs.append(
                ErreurRenommage(
                    "parametre_invalide",
                    f"numéro attendu invalide : {numero!r}",
                )
            )
        elif numero in vus:
            erreurs.append(
                ErreurRenommage(
                    "parametre_invalide",
                    f"numéro attendu en double : {numero}",
                    numero=numero,
                )
            )
        else:
            # Seuls les numéros valides entrent dans l'ensemble : un
            # paramètre invalide ne doit pas fuiter dans la complétude.
            vus.add(numero)
    if not numeros:
        erreurs.append(
            ErreurRenommage(
                "parametre_invalide", "numeros_attendus vide"
            )
        )
    return vus


def planifier_renommage(
    inventaire: Inventaire,
    numeros_attendus: Optional[Iterable[int]] = NUMEROS_CATALOGUE,
) -> PlanRenommage:
    """Plan dry-run : noms non paddés -> ``agent-NNN.json``, ou refus total.

    ``numeros_attendus`` (défaut 1–150) exige l'inventaire complet du
    catalogue ; ``None`` ne juge que la forme, les collisions et la plage
    1–150. Aucun renommage n'est effectué, ici ni ailleurs dans ce module.
    """
    erreurs: list = []
    attendus = _numeros_attendus(numeros_attendus, erreurs)
    entrees = _normaliser_inventaire(inventaire, erreurs)
    if entrees is None:
        return PlanRenommage((), (), tuple(erreurs), (), ())

    hashes_avant = tuple(
        sorted((nom, _sha256(contenu)) for nom, contenu in entrees)
    )
    noms = [nom for nom, _ in entrees]
    ensemble_noms = set(noms)

    # Doublons de nom, exacts et insensibles à la casse (FS Windows/macOS).
    for nom, compte in Counter(noms).items():
        if compte > 1:
            erreurs.append(
                ErreurRenommage(
                    "nom_en_double",
                    f"{nom} apparaît {compte} fois dans l'inventaire",
                    fichier=nom,
                )
            )
    par_casse = {}
    for nom in ensemble_noms:
        par_casse.setdefault(nom.casefold(), set()).add(nom)
    for variantes in par_casse.values():
        if len(variantes) > 1:
            erreurs.append(
                ErreurRenommage(
                    "collision_casse",
                    "noms identiques à la casse près : "
                    + ", ".join(sorted(variantes)),
                )
            )

    # Analyse nom par nom.
    par_numero: dict = {}
    propositions = []  # (numero, source, cible, sha256)
    inchanges = []
    for nom, contenu in entrees:
        if "/" in nom or "\\" in nom or nom in (".", ".."):
            erreurs.append(
                ErreurRenommage(
                    "chemin_interdit",
                    f"nom de base attendu, pas un chemin : {nom}",
                    fichier=nom,
                )
            )
            continue
        motif = _MOTIF_NOM.match(nom)
        if motif is None:
            erreurs.append(
                ErreurRenommage(
                    "nom_non_conforme",
                    f"nom hors convention agent-<numéro>.json : {nom}",
                    fichier=nom,
                )
            )
            continue
        chiffres = motif.group(1)
        numero = int(chiffres)
        if len(chiffres) > 3:
            erreurs.append(
                ErreurRenommage(
                    "nom_sur_padde",
                    f"{nom} : plus de 3 chiffres, forme ambiguë refusée "
                    f"(canonique : {nom_canonique(numero) if numero <= 999 else 'hors plage'})",
                    fichier=nom,
                    numero=numero if numero <= 150 else None,
                )
            )
            continue
        if not 1 <= numero <= 150:
            erreurs.append(
                ErreurRenommage(
                    "numero_hors_plage",
                    f"{nom} : numéro {numero} hors plage catalogue 1–150",
                    fichier=nom,
                )
            )
            continue
        par_numero.setdefault(numero, []).append(nom)
        cible = nom_canonique(numero)
        if nom == cible:
            inchanges.append(nom)
        else:
            propositions.append((numero, nom, cible, _sha256(contenu)))

    # Même numéro porté par deux fichiers (ex. agent-18 + agent-018) :
    # la cible de l'un est le nom de l'autre -> collision, refus.
    for numero, porteurs in sorted(par_numero.items()):
        if len(porteurs) > 1:
            erreurs.append(
                ErreurRenommage(
                    "collision_numero",
                    f"numéro {numero} porté par {len(porteurs)} fichiers : "
                    + ", ".join(sorted(porteurs)),
                    cible=nom_canonique(numero),
                    numero=numero,
                )
            )

    # Collision explicite cible déjà présente / deux sources, même cible.
    cibles = Counter(cible for _, _, cible, _ in propositions)
    for numero, source, cible, _ in propositions:
        if cible in ensemble_noms:
            erreurs.append(
                ErreurRenommage(
                    "collision_cible_existante",
                    f"{source} -> {cible} écraserait le fichier existant "
                    f"{cible}",
                    fichier=source,
                    cible=cible,
                    numero=numero,
                )
            )
        if cibles[cible] > 1:
            erreurs.append(
                ErreurRenommage(
                    "collision_cible",
                    f"plusieurs sources visent {cible} (dont {source})",
                    fichier=source,
                    cible=cible,
                    numero=numero,
                )
            )

    # Complétude de l'inventaire (défaut : les 150 rapports, chacun une fois).
    if attendus is not None:
        for numero in sorted(attendus - set(par_numero)):
            erreurs.append(
                ErreurRenommage(
                    "numero_manquant",
                    f"rapport {numero} absent "
                    f"({nom_canonique(numero)} attendu)",
                    cible=nom_canonique(numero),
                    numero=numero,
                )
            )
        for numero in sorted(set(par_numero) - attendus):
            erreurs.append(
                ErreurRenommage(
                    "numero_inattendu",
                    f"rapport {numero} hors de l'ensemble attendu : "
                    + ", ".join(sorted(par_numero[numero])),
                    numero=numero,
                )
            )

    if erreurs:
        # Fail-closed : aucun plan partiel ne sort d'ici.
        return PlanRenommage((), (), tuple(erreurs), hashes_avant, ())

    renommages = tuple(
        Renommage(source=source, cible=cible, numero=numero, sha256=sha)
        for numero, source, cible, sha in sorted(propositions)
    )
    hashes_apres = tuple(
        sorted(
            [(r.cible, r.sha256) for r in renommages]
            + [
                (nom, dict(hashes_avant)[nom])
                for nom in inchanges
            ]
        )
    )
    # Invariant interne : la simulation ne crée ni ne perd aucun contenu.
    assert Counter(h for _, h in hashes_avant) == Counter(
        h for _, h in hashes_apres
    )
    return PlanRenommage(
        renommages=renommages,
        inchanges=tuple(sorted(inchanges)),
        erreurs=(),
        hashes_avant=hashes_avant,
        hashes_apres_simules=hashes_apres,
    )


def simuler_renommage(
    inventaire: Inventaire, plan: PlanRenommage
) -> dict:
    """Inventaire après renommage, en mémoire seulement (dry-run).

    Refuse (``RenommageRefuseError``) un plan en erreur ou un inventaire
    dont les noms/hash ne sont plus ceux du plan : on ne simule pas sur
    un état qui a bougé depuis la planification.
    """
    plan.exiger_valide()
    erreurs: list = []
    entrees = _normaliser_inventaire(inventaire, erreurs)
    if entrees is None or erreurs:
        raise RenommageRefuseError(
            PlanRenommage((), (), tuple(erreurs), (), ())
        )
    hashes = tuple(sorted((nom, _sha256(c)) for nom, c in entrees))
    if hashes != plan.hashes_avant:
        raise RenommageRefuseError(
            PlanRenommage(
                (),
                (),
                (
                    ErreurRenommage(
                        "plan_perime",
                        "l'inventaire ne correspond plus aux hash du plan",
                    ),
                ),
                hashes,
                (),
            )
        )
    cibles = {r.source: r.cible for r in plan.renommages}
    return {cibles.get(nom, nom): contenu for nom, contenu in entrees}


def verifier_apres(
    inventaire_avant: Inventaire,
    inventaire_apres: Inventaire,
    plan: PlanRenommage,
) -> RapportVerification:
    """Prouve qu'``apres`` = ``avant`` renommé selon le plan, hash identiques.

    À utiliser par l'appelant après un éventuel renommage réel (hors de ce
    module) : chaque cible doit porter le SHA-256 exact de sa source, les
    inchangés le leur, et aucun fichier ne doit manquer ni s'ajouter.
    """
    erreurs: list = []
    if not plan.ok:
        return RapportVerification(
            (
                ErreurRenommage(
                    "plan_invalide",
                    "vérification impossible sur un plan refusé",
                ),
            )
        )
    avant = _normaliser_inventaire(inventaire_avant, erreurs)
    apres = _normaliser_inventaire(inventaire_apres, erreurs)
    if avant is None or apres is None:
        return RapportVerification(tuple(erreurs))
    hashes_avant = {nom: _sha256(c) for nom, c in avant}
    hashes_apres = {nom: _sha256(c) for nom, c in apres}
    if len(hashes_avant) != len(avant) or len(hashes_apres) != len(apres):
        erreurs.append(
            ErreurRenommage(
                "nom_en_double", "nom en double dans un inventaire"
            )
        )
    if tuple(sorted(hashes_avant.items())) != plan.hashes_avant:
        erreurs.append(
            ErreurRenommage(
                "plan_perime",
                "l'inventaire « avant » ne correspond pas aux hash du plan",
            )
        )

    attendus_apres = dict(plan.hashes_apres_simules)
    for nom in sorted(set(attendus_apres) - set(hashes_apres)):
        erreurs.append(
            ErreurRenommage(
                "fichier_manquant_apres",
                f"{nom} absent après renommage",
                fichier=nom,
            )
        )
    for nom in sorted(set(hashes_apres) - set(attendus_apres)):
        erreurs.append(
            ErreurRenommage(
                "fichier_en_trop_apres",
                f"{nom} présent après renommage mais hors plan",
                fichier=nom,
            )
        )
    for nom in sorted(set(attendus_apres) & set(hashes_apres)):
        if hashes_apres[nom] != attendus_apres[nom]:
            erreurs.append(
                ErreurRenommage(
                    "hash_different",
                    f"{nom} : contenu modifié (SHA-256 avant "
                    f"{attendus_apres[nom][:12]}…, après "
                    f"{hashes_apres[nom][:12]}…)",
                    fichier=nom,
                )
            )
    return RapportVerification(tuple(erreurs))
