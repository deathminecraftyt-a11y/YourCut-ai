"""Manifeste de sauvegarde incrémental : diff hash avant/après (logique pure).

Voir ``docs/catalogue/manifest-diff-prototype.md``. Aucune E/S : les
manifestes et contenus sont fournis en mémoire, le diff et le plan
incrémental sont retournés, jamais appliqués à un disque ni à une archive.

Un manifeste associe à chaque chemin relatif POSIX l'empreinte SHA-256
(minuscules, 64 hex) et la taille en octets du fichier. Le hash agrégé
reprend exactement la convention de ``docs/catalogue/manifest-sauvegarde.md`` :
SHA-256 du texte des lignes ``<sha256>  <chemin>\\n`` (deux espaces, format
``sha256sum``), chemins triés en ordre d'octets.

Fail-closed : toute entrée invalide ou incohérente (chemin dangereux,
hash mal formé, taille absurde, doublon, même hash avec deux tailles)
produit des erreurs nommées et aucun diff partiel.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ErreurManifest:
    code: str
    chemin: str | None
    message: str

    def vers_dict(self) -> dict:
        return {"code": self.code, "chemin": self.chemin, "message": self.message}


class ManifestRefuseError(ValueError):
    """Levée par ``exiger_valide()`` quand le résultat contient des erreurs."""


@dataclass(frozen=True)
class EntreeManifeste:
    chemin: str
    sha256: str
    taille: int

    def vers_dict(self) -> dict:
        return {"chemin": self.chemin, "sha256": self.sha256, "taille": self.taille}


@dataclass(frozen=True)
class Manifeste:
    """Manifeste canonique : entrées triées en ordre d'octets du chemin."""

    entrees: tuple[EntreeManifeste, ...] = ()

    @property
    def par_chemin(self) -> dict[str, EntreeManifeste]:
        return {e.chemin: e for e in self.entrees}

    @property
    def nombre_fichiers(self) -> int:
        return len(self.entrees)

    @property
    def total_octets(self) -> int:
        return sum(e.taille for e in self.entrees)

    @property
    def hash_agrege(self) -> str:
        texte = "".join(f"{e.sha256}  {e.chemin}\n" for e in self.entrees)
        return hashlib.sha256(texte.encode("utf-8")).hexdigest()

    def vers_dict(self) -> dict:
        return {
            "fichiers": [e.vers_dict() for e in self.entrees],
            "nombre_fichiers": self.nombre_fichiers,
            "total_octets": self.total_octets,
            "hash_agrege": self.hash_agrege,
        }


@dataclass(frozen=True)
class ResultatManifeste:
    manifeste: Manifeste | None
    erreurs: tuple[ErreurManifest, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.erreurs and self.manifeste is not None

    def exiger_valide(self) -> Manifeste:
        if not self.ok:
            codes = ", ".join(e.code for e in self.erreurs)
            raise ManifestRefuseError(f"manifeste refusé : {codes}")
        assert self.manifeste is not None
        return self.manifeste


def hash_contenu(contenu: bytes | str) -> str:
    """SHA-256 hex d'un contenu en mémoire (str encodée en UTF-8)."""
    if isinstance(contenu, str):
        contenu = contenu.encode("utf-8")
    return hashlib.sha256(contenu).hexdigest()


def _valider_chemin(chemin: object, erreurs: list[ErreurManifest]) -> str | None:
    if not isinstance(chemin, str) or not chemin:
        erreurs.append(ErreurManifest("chemin_invalide", None,
                                      f"chemin non textuel ou vide : {chemin!r}"))
        return None
    if chemin != chemin.strip() or "\x00" in chemin or "\\" in chemin:
        erreurs.append(ErreurManifest("chemin_invalide", chemin,
                                      "espaces de bord, NUL ou antislash interdits"))
        return None
    if chemin.startswith("/") or chemin.endswith("/"):
        erreurs.append(ErreurManifest("chemin_invalide", chemin,
                                      "chemin absolu ou terminé par '/' interdit"))
        return None
    segments = chemin.split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        erreurs.append(ErreurManifest("chemin_invalide", chemin,
                                      "segment vide, '.' ou '..' interdit"))
        return None
    return chemin


def _valider_entree(chemin: object, sha256: object, taille: object,
                    erreurs: list[ErreurManifest]) -> EntreeManifeste | None:
    chemin_ok = _valider_chemin(chemin, erreurs)
    valide = chemin_ok is not None
    if not isinstance(sha256, str) or not _HASH_RE.match(sha256):
        erreurs.append(ErreurManifest(
            "hash_invalide", chemin if isinstance(chemin, str) else None,
            "sha256 attendu : 64 caractères hexadécimaux minuscules"))
        valide = False
    if isinstance(taille, bool) or not isinstance(taille, int) or taille < 0:
        erreurs.append(ErreurManifest(
            "taille_invalide", chemin if isinstance(chemin, str) else None,
            f"taille attendue : entier >= 0, reçu {taille!r}"))
        valide = False
    if not valide:
        return None
    return EntreeManifeste(chemin_ok, sha256, taille)  # type: ignore[arg-type]


def _canoniser(entrees_brutes: list[EntreeManifeste],
               erreurs: list[ErreurManifest]) -> Manifeste | None:
    """Trie, rejette doublons de chemin et incohérences hash/taille."""
    vus: dict[str, EntreeManifeste] = {}
    taille_par_hash: dict[str, int] = {}
    for e in entrees_brutes:
        if e.chemin in vus:
            erreurs.append(ErreurManifest("doublon_chemin", e.chemin,
                                          "chemin présent deux fois dans le manifeste"))
            continue
        vus[e.chemin] = e
        connue = taille_par_hash.setdefault(e.sha256, e.taille)
        if connue != e.taille:
            erreurs.append(ErreurManifest(
                "incoherence_hash_taille", e.chemin,
                f"même sha256 avec deux tailles ({connue} et {e.taille}) : "
                "manifeste corrompu ou collision, refus"))
    if erreurs:
        return None
    triees = tuple(sorted(vus.values(), key=lambda e: e.chemin.encode("utf-8")))
    return Manifeste(triees)


def construire_manifeste(contenus: object) -> ResultatManifeste:
    """Manifeste depuis ``{chemin: contenu bytes|str}`` ou paires équivalentes.

    Le contenu n'est jamais conservé : seuls hash et taille survivent.
    """
    erreurs: list[ErreurManifest] = []
    paires = _paires(contenus, erreurs)
    entrees: list[EntreeManifeste] = []
    for chemin, contenu in paires:
        if isinstance(contenu, str):
            octets = contenu.encode("utf-8")
        elif isinstance(contenu, (bytes, bytearray)):
            octets = bytes(contenu)
        else:
            erreurs.append(ErreurManifest(
                "contenu_invalide", chemin if isinstance(chemin, str) else None,
                f"contenu bytes|str attendu, reçu {type(contenu).__name__}"))
            continue
        e = _valider_entree(chemin, hashlib.sha256(octets).hexdigest(),
                            len(octets), erreurs)
        if e is not None:
            entrees.append(e)
    manifeste = _canoniser(entrees, erreurs) if not erreurs else None
    if erreurs:
        manifeste = None
    return ResultatManifeste(manifeste, tuple(erreurs))


def normaliser_manifeste(source: object) -> ResultatManifeste:
    """Manifeste depuis une forme déjà hashée, sans contenu.

    Formes acceptées : ``Manifeste``, ``{chemin: (sha256, taille)}``,
    ``{chemin: {"sha256": ..., "taille": ...}}``, ou itérable de paires /
    de dicts ``{"chemin", "sha256", "taille"}`` / d'``EntreeManifeste``.
    """
    if isinstance(source, Manifeste):
        erreurs: list[ErreurManifest] = []
        entrees = []
        for e in source.entrees:
            validee = _valider_entree(e.chemin, e.sha256, e.taille, erreurs)
            if validee is not None:
                entrees.append(validee)
        manifeste = _canoniser(entrees, erreurs)
        return ResultatManifeste(manifeste if not erreurs else None, tuple(erreurs))

    erreurs = []
    entrees = []
    for chemin, valeur in _paires(source, erreurs):
        if isinstance(valeur, EntreeManifeste):
            sha256, taille = valeur.sha256, valeur.taille
            if chemin is None:
                chemin = valeur.chemin
        elif isinstance(valeur, Mapping):
            sha256, taille = valeur.get("sha256"), valeur.get("taille")
            if chemin is None:
                chemin = valeur.get("chemin")
        elif isinstance(valeur, (tuple, list)) and len(valeur) == 2:
            sha256, taille = valeur
        else:
            erreurs.append(ErreurManifest(
                "entree_invalide", chemin if isinstance(chemin, str) else None,
                "entrée attendue : (sha256, taille) ou dict sha256/taille"))
            continue
        e = _valider_entree(chemin, sha256, taille, erreurs)
        if e is not None:
            entrees.append(e)
    manifeste = _canoniser(entrees, erreurs) if not erreurs else None
    return ResultatManifeste(manifeste if not erreurs else None, tuple(erreurs))


def _paires(source: object, erreurs: list[ErreurManifest]) -> list[tuple]:
    """Normalise mapping / itérable de paires / itérable d'entrées en paires."""
    if isinstance(source, Mapping):
        return list(source.items())
    if isinstance(source, (str, bytes)) or source is None:
        erreurs.append(ErreurManifest("source_invalide", None,
                                      "mapping ou itérable de paires attendu"))
        return []
    try:
        items = list(source)  # type: ignore[arg-type]
    except TypeError:
        erreurs.append(ErreurManifest("source_invalide", None,
                                      "mapping ou itérable de paires attendu"))
        return []
    paires = []
    for item in items:
        if isinstance(item, (EntreeManifeste, Mapping)):
            paires.append((None, item))
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            paires.append((item[0], item[1]))
        else:
            erreurs.append(ErreurManifest("entree_invalide", None,
                                          f"paire (chemin, valeur) attendue : {item!r}"))
    return paires


@dataclass(frozen=True)
class Modification:
    chemin: str
    sha256_avant: str
    sha256_apres: str
    taille_avant: int
    taille_apres: int

    def vers_dict(self) -> dict:
        return {"chemin": self.chemin, "sha256_avant": self.sha256_avant,
                "sha256_apres": self.sha256_apres,
                "taille_avant": self.taille_avant, "taille_apres": self.taille_apres}


@dataclass(frozen=True)
class Renommage:
    de: str
    vers: str
    sha256: str
    taille: int

    def vers_dict(self) -> dict:
        return {"de": self.de, "vers": self.vers,
                "sha256": self.sha256, "taille": self.taille}


@dataclass(frozen=True)
class GroupeAmbigu:
    """Hash présent des deux côtés sans appariement 1-1 certain.

    Aucun renommage n'est deviné : les chemins restent en ajout/suppression
    (donc recopiés), ce qui est sûr mais pas optimal.
    """

    sha256: str
    taille: int
    supprimes: tuple[str, ...]
    ajoutes: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"sha256": self.sha256, "taille": self.taille,
                "supprimes": list(self.supprimes), "ajoutes": list(self.ajoutes)}


@dataclass(frozen=True)
class Operation:
    """Une étape du plan incrémental (donnée pure, jamais exécutée ici)."""

    type: str  # "copier" | "renommer" | "supprimer"
    chemin: str
    sha256: str | None = None
    taille: int = 0
    source: str | None = None  # pour "renommer" : ancien chemin

    def vers_dict(self) -> dict:
        d = {"type": self.type, "chemin": self.chemin, "taille": self.taille}
        if self.sha256 is not None:
            d["sha256"] = self.sha256
        if self.source is not None:
            d["source"] = self.source
        return d


@dataclass(frozen=True)
class DiffManifestes:
    avant: Manifeste
    apres: Manifeste
    ajoutes: tuple[EntreeManifeste, ...]
    supprimes: tuple[EntreeManifeste, ...]
    modifies: tuple[Modification, ...]
    renommes: tuple[Renommage, ...]
    inchanges: tuple[EntreeManifeste, ...]
    ambigus: tuple[GroupeAmbigu, ...]

    @property
    def octets_a_copier(self) -> int:
        """Ajouts + modifications. Renommages et inchangés : 0 octet."""
        return (sum(e.taille for e in self.ajoutes)
                + sum(m.taille_apres for m in self.modifies))

    @property
    def octets_economises(self) -> int:
        """Octets de l'après-manifeste non recopiés (inchangés + renommés)."""
        return self.apres.total_octets - self.octets_a_copier

    @property
    def identiques(self) -> bool:
        return not (self.ajoutes or self.supprimes or self.modifies or self.renommes)

    def plan(self) -> tuple[Operation, ...]:
        """Ordre sûr : copier d'abord, renommer, supprimer en dernier.

        Si une copie échoue, aucune suppression n'a encore eu lieu :
        l'ancienne sauvegarde reste complète.
        """
        ops: list[Operation] = []
        copies = [(e.chemin, e.sha256, e.taille) for e in self.ajoutes]
        copies += [(m.chemin, m.sha256_apres, m.taille_apres) for m in self.modifies]
        for chemin, sha256, taille in sorted(copies, key=lambda c: c[0].encode()):
            ops.append(Operation("copier", chemin, sha256, taille))
        for r in self.renommes:
            ops.append(Operation("renommer", r.vers, r.sha256, r.taille, source=r.de))
        for e in self.supprimes:
            ops.append(Operation("supprimer", e.chemin, e.sha256, e.taille))
        return tuple(ops)

    def resume(self) -> dict:
        return {
            "identiques": self.identiques,
            "hash_agrege_avant": self.avant.hash_agrege,
            "hash_agrege_apres": self.apres.hash_agrege,
            "fichiers_avant": self.avant.nombre_fichiers,
            "fichiers_apres": self.apres.nombre_fichiers,
            "octets_avant": self.avant.total_octets,
            "octets_apres": self.apres.total_octets,
            "ajoutes": [e.vers_dict() for e in self.ajoutes],
            "supprimes": [e.vers_dict() for e in self.supprimes],
            "modifies": [m.vers_dict() for m in self.modifies],
            "renommes": [r.vers_dict() for r in self.renommes],
            "inchanges": [e.chemin for e in self.inchanges],
            "ambigus": [g.vers_dict() for g in self.ambigus],
            "octets_a_copier": self.octets_a_copier,
            "octets_economises": self.octets_economises,
            "plan": [op.vers_dict() for op in self.plan()],
        }


@dataclass(frozen=True)
class ResultatDiff:
    diff: DiffManifestes | None
    erreurs: tuple[ErreurManifest, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.erreurs and self.diff is not None

    def exiger_valide(self) -> DiffManifestes:
        if not self.ok:
            codes = ", ".join(e.code for e in self.erreurs)
            raise ManifestRefuseError(f"diff refusé : {codes}")
        assert self.diff is not None
        return self.diff

    def resume(self) -> dict:
        if self.diff is None:
            return {"ok": False,
                    "erreurs": [e.vers_dict() for e in self.erreurs]}
        return {"ok": True, **self.diff.resume()}


def comparer_manifestes(avant: object, apres: object) -> ResultatDiff:
    """Diff incrémental entre deux manifestes (formes de ``normaliser_manifeste``).

    Renommage détecté uniquement si un hash supprimé et un hash ajouté
    s'apparient en 1-1 certain. Un renommage accompagné d'une modification
    du contenu change le hash : il apparaît en suppression + ajout (recopie),
    jamais en renommage deviné.
    """
    r_avant = normaliser_manifeste(avant)
    r_apres = normaliser_manifeste(apres)
    erreurs = list(r_avant.erreurs) + list(r_apres.erreurs)
    if erreurs:
        return ResultatDiff(None, tuple(erreurs))
    m_avant, m_apres = r_avant.exiger_valide(), r_apres.exiger_valide()

    # Cohérence croisée : un même hash ne peut pas changer de taille.
    taille_par_hash = {e.sha256: e.taille for e in m_avant.entrees}
    for e in m_apres.entrees:
        connue = taille_par_hash.setdefault(e.sha256, e.taille)
        if connue != e.taille:
            erreurs.append(ErreurManifest(
                "incoherence_hash_taille", e.chemin,
                f"sha256 connu avec {connue} octets avant, {e.taille} après"))
    if erreurs:
        return ResultatDiff(None, tuple(erreurs))

    par_avant, par_apres = m_avant.par_chemin, m_apres.par_chemin
    inchanges, modifies = [], []
    for chemin in sorted(par_avant.keys() & par_apres.keys(),
                         key=lambda c: c.encode("utf-8")):
        a, b = par_avant[chemin], par_apres[chemin]
        if a.sha256 == b.sha256:
            inchanges.append(b)
        else:
            modifies.append(Modification(chemin, a.sha256, b.sha256,
                                         a.taille, b.taille))

    supprimes_bruts = [par_avant[c] for c in par_avant.keys() - par_apres.keys()]
    ajoutes_bruts = [par_apres[c] for c in par_apres.keys() - par_avant.keys()]

    def par_hash(entrees: list[EntreeManifeste]) -> dict[str, list[EntreeManifeste]]:
        groupes: dict[str, list[EntreeManifeste]] = {}
        for e in entrees:
            groupes.setdefault(e.sha256, []).append(e)
        return groupes

    sup_par_hash, aj_par_hash = par_hash(supprimes_bruts), par_hash(ajoutes_bruts)
    renommes, ambigus = [], []
    chemins_renommes_de, chemins_renommes_vers = set(), set()
    for sha256 in sorted(sup_par_hash.keys() & aj_par_hash.keys()):
        sup = sorted(sup_par_hash[sha256], key=lambda e: e.chemin.encode())
        aj = sorted(aj_par_hash[sha256], key=lambda e: e.chemin.encode())
        if len(sup) == 1 and len(aj) == 1:
            renommes.append(Renommage(sup[0].chemin, aj[0].chemin, sha256, sup[0].taille))
            chemins_renommes_de.add(sup[0].chemin)
            chemins_renommes_vers.add(aj[0].chemin)
        else:
            ambigus.append(GroupeAmbigu(
                sha256, sup[0].taille,
                tuple(e.chemin for e in sup), tuple(e.chemin for e in aj)))

    tri = lambda entrees: tuple(sorted(entrees, key=lambda e: e.chemin.encode()))  # noqa: E731
    diff = DiffManifestes(
        avant=m_avant, apres=m_apres,
        ajoutes=tri([e for e in ajoutes_bruts if e.chemin not in chemins_renommes_vers]),
        supprimes=tri([e for e in supprimes_bruts if e.chemin not in chemins_renommes_de]),
        modifies=tuple(modifies),
        renommes=tuple(sorted(renommes, key=lambda r: r.de.encode())),
        inchanges=tri(inchanges),
        ambigus=tuple(ambigus),
    )
    return ResultatDiff(diff)


def appliquer_diff(avant: object, diff: DiffManifestes) -> ResultatManifeste:
    """Reconstruit l'après-manifeste en mémoire (preuve de cohérence du diff).

    Ne touche à aucun fichier : sert à vérifier que
    ``appliquer_diff(avant, diff).hash_agrege == diff.apres.hash_agrege``.
    Refuse si ``avant`` ne correspond pas au manifeste d'origine du diff.
    """
    r_avant = normaliser_manifeste(avant)
    if not r_avant.ok:
        return r_avant
    m_avant = r_avant.exiger_valide()
    if m_avant.hash_agrege != diff.avant.hash_agrege:
        return ResultatManifeste(None, (ErreurManifest(
            "avant_incoherent", None,
            "le manifeste fourni n'est pas celui d'origine du diff "
            f"({m_avant.hash_agrege} != {diff.avant.hash_agrege})"),))

    entrees = dict(m_avant.par_chemin)
    for e in diff.supprimes:
        entrees.pop(e.chemin, None)
    for r in diff.renommes:
        entrees.pop(r.de, None)
        entrees[r.vers] = EntreeManifeste(r.vers, r.sha256, r.taille)
    for e in diff.ajoutes:
        entrees[e.chemin] = e
    for m in diff.modifies:
        entrees[m.chemin] = EntreeManifeste(m.chemin, m.sha256_apres, m.taille_apres)

    erreurs: list[ErreurManifest] = []
    reconstruit = _canoniser(list(entrees.values()), erreurs)
    if erreurs or reconstruit is None:
        return ResultatManifeste(None, tuple(erreurs))
    if reconstruit.hash_agrege != diff.apres.hash_agrege:
        return ResultatManifeste(None, (ErreurManifest(
            "reconstruction_incoherente", None,
            f"hash reconstruit {reconstruit.hash_agrege} "
            f"!= hash après {diff.apres.hash_agrege}"),))
    return ResultatManifeste(reconstruit)
