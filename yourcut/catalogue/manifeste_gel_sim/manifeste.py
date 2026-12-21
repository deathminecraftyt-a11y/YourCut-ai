"""Prototype manifeste de gel — logique pure, entrées déclarées seulement.

Un manifeste de gel décrit, avant un checkpoint, l'état déclaré d'un arbre :
pour chaque fichier, un chemin **relatif**, une taille et un SHA-256
**déclarés par l'appelant**, et sa classe git. Ce module ne scanne rien,
ne lit aucun fichier, ne lance pas git, n'écrit rien : il valide, classe,
empreinte et compare. Le scan réel (qui produira les déclarations) est hors
périmètre, de même que le gel-réservation de ``gel_reservation_sim`` qui,
lui, scanne un arbre /tmp ; ici on ne fait que la logique du manifeste.

Règles fail-closed :

- **Chemins relatifs canoniques seulement** : absolus POSIX/Windows/UNC,
  ``~``, URLs, ``..``, ``.``, ``//``, antislashs, caractères de contrôle,
  noms réservés Windows et chemins commençant par ``-`` sont refusés,
  jamais « corrigés » en silence (seule la normalisation Unicode NFC et
  le SHA-256 en minuscules sont appliqués, et documentés).
- **Secrets refusés** : tout chemin évoquant un secret (``.env``, clés
  privées, ``credentials``, ``*secret*``, ``.ssh/``…) est refusé à la
  construction, quelle que soit sa classe git — un manifeste de gel ne
  doit jamais transporter ni même nommer un secret. Heuristique par nom
  de fichier : elle a des faux positifs assumés et ne prouve pas
  l'absence de secret dans un contenu (voir doc des limites).
- **Cohérence taille/hash/classe** : ``supprime`` exige taille et hash
  absents (le fichier n'existe plus) ; toute autre classe les exige
  présents ; ``renomme`` exige ``ancien_chemin``, les autres l'interdisent.
- **Doublons refusés**, y compris à la casse près (``A.py``/``a.py`` :
  collision sur FS insensible à la casse) et collisions ancien/nouveau
  chemin d'un renommage.
- **Empreinte déterministe** : SHA-256 d'une sérialisation canonique
  (tri par chemin, JSON compact, préfixe de domaine versionné) des
  entrées **du gel** — les entrées ``ignore`` en sont exclues, sinon le
  bruit d'artefacts (``__pycache__``…) changerait l'identité du gel.
  Les ignorés restent listés, jugés un par un, et la comparaison de deux
  manifestes rapporte leurs écarts séparément.
- **Verdict** : ``bloque`` (conflit git, manifeste vide ou sans aucune
  entrée de gel), ``pret_avec_reserves`` (nouveaux non suivis — ils
  seraient perdus si le gel les oublie — ou ignorés « à vérifier »),
  sinon ``pret``.

Voir ``docs/catalogue/manifeste-gel-sim.md`` pour les limites.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from enum import Enum

VERSION = 1
_DOMAINE = f"yourcut-manifeste-gel-v{VERSION}\n"
_RE_SHA = re.compile(r"[0-9a-fA-F]{64}\Z")
_RE_LECTEUR = re.compile(r"[A-Za-z]:")
_NOMS_RESERVES = {"con", "prn", "aux", "nul"} | {
    f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)
}

# --- Heuristique secrets (par nom, jamais par contenu) -----------------------
_COMPOSANTS_SECRETS = {".ssh", ".aws", ".gnupg", ".kube"}
_SUFFIXES_SECRETS = (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks")
_NOMS_SECRETS = {".env", ".netrc", ".npmrc", ".pypirc", "credentials",
                 "credentials.json", "id_rsa", "id_ed25519", "id_ecdsa",
                 "id_dsa"}
_MOTS_SECRETS = ("secret", "credential", "password", "passwd",
                 "private_key", "private-key", "api_key", "apikey",
                 "api-key", "access_token", "access-token", "auth_token")

# --- Ignorés bénins connus (artefacts régénérables) --------------------------
_COMPOSANTS_BENINS = {"__pycache__", "node_modules", ".pytest_cache",
                      ".mypy_cache", ".ruff_cache", ".next", "dist",
                      "build", "coverage", "htmlcov"}
_SUFFIXES_BENINS = (".pyc", ".pyo", ".log", ".tmp", ".swp", ".swo", "~")
_NOMS_BENINS = {".ds_store", ".coverage", "thumbs.db"}


class ManifesteRefuse(ValueError):
    """Refus nommé, fail-closed : ``porte`` dit où, le message dit quoi."""

    def __init__(self, porte: str, message: str):
        super().__init__(f"[{porte}] {message}")
        self.porte = porte


class ClasseGit(str, Enum):
    """Classes git déclarables pour une entrée du manifeste."""

    SUIVI_PROPRE = "suivi_propre"          # suivi, inchangé
    SUIVI_MODIFIE = "suivi_modifie"        # suivi, modifié non indexé
    INDEXE = "indexe"                      # modifié/nouveau, indexé (staged)
    NOUVEAU_NON_SUIVI = "nouveau_non_suivi"  # untracked, non ignoré
    IGNORE = "ignore"                      # couvert par .gitignore
    SUPPRIME = "supprime"                  # suivi, absent de l'arbre
    RENOMME = "renomme"                    # suivi, déplacé (ancien_chemin)
    CONFLIT = "conflit"                    # conflit de fusion non résolu


def _raison_secret(chemin: str) -> str | None:
    composants = chemin.split("/")
    base = composants[-1].lower()
    if any(c.lower() in _COMPOSANTS_SECRETS
           or c.lower() in {".env", "credentials", "secrets", ".secrets"}
           for c in composants):
        return "dossier de secrets"
    if re.match(r"token([._-]|\Z)", base) or base == ".envrc":
        return "nom de fichier secret connu"
    if base in _NOMS_SECRETS or base.startswith(".env.") \
            or base.endswith(".env") or base.startswith("id_rsa") \
            or base.startswith("id_ed25519") or base.startswith("id_ecdsa") \
            or base.startswith("id_dsa"):
        return "nom de fichier secret connu"
    if base.endswith(_SUFFIXES_SECRETS):
        return "extension de clé/certificat"
    if any(mot in base for mot in _MOTS_SECRETS):
        return "mot évoquant un secret dans le nom"
    return None


def valider_chemin(chemin: object, *, champ: str = "chemin") -> str:
    """Valide un chemin relatif canonique ; rend sa forme NFC ou refuse."""
    if not isinstance(chemin, str) or not chemin:
        raise ManifesteRefuse(champ, f"chemin non vide exigé, reçu {chemin!r}")
    if chemin != chemin.strip() or any(ord(c) < 0x20 or ord(c) == 0x7F
                                       for c in chemin):
        raise ManifesteRefuse(champ, f"espaces de bord/contrôle refusés : {chemin!r}")
    if "\\" in chemin:
        raise ManifesteRefuse(champ, f"antislash refusé (séparateur / seul) : {chemin!r}")
    if chemin.startswith(("/", "~")) or _RE_LECTEUR.match(chemin) \
            or "://" in chemin:
        raise ManifesteRefuse(champ, f"chemin absolu/URL refusé : {chemin!r}")
    if chemin.startswith("-"):
        raise ManifesteRefuse(champ, f"chemin commençant par '-' refusé : {chemin!r}")
    normalise = unicodedata.normalize("NFC", chemin)
    for composant in normalise.split("/"):
        if composant in ("", ".", ".."):
            raise ManifesteRefuse(
                champ, f"composant {composant!r} refusé (chemin canonique exigé) : {chemin!r}")
        if composant.endswith((".", " ")):
            raise ManifesteRefuse(champ, f"composant finissant par '.'/espace refusé : {chemin!r}")
        if composant.split(".")[0].lower() in _NOMS_RESERVES:
            raise ManifesteRefuse(champ, f"nom réservé Windows refusé : {chemin!r}")
    raison = _raison_secret(normalise)
    if raison:
        raise ManifesteRefuse("secret", f"chemin secret refusé ({raison}) : {chemin!r}")
    return normalise


@dataclass(frozen=True)
class Entree:
    """Une ligne déclarée du manifeste (aucune lecture disque)."""

    chemin: str
    classe: ClasseGit
    taille: int | None = None
    sha256: str | None = None
    ancien_chemin: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "chemin", valider_chemin(self.chemin))
        try:
            classe = ClasseGit(self.classe)
        except ValueError:
            raise ManifesteRefuse(
                "classe", f"classe git inconnue : {self.classe!r} "
                f"(admises : {', '.join(c.value for c in ClasseGit)})") from None
        object.__setattr__(self, "classe", classe)

        if classe is ClasseGit.SUPPRIME:
            if self.taille is not None or self.sha256 is not None:
                raise ManifesteRefuse(
                    "coherence", f"{self.chemin} : 'supprime' exige taille et "
                    "sha256 absents (le fichier n'existe plus)")
        else:
            if isinstance(self.taille, bool) or not isinstance(self.taille, int) \
                    or self.taille < 0:
                raise ManifesteRefuse(
                    "taille", f"{self.chemin} : taille entière ≥ 0 exigée, "
                    f"reçu {self.taille!r}")
            if not isinstance(self.sha256, str) or not _RE_SHA.match(self.sha256):
                raise ManifesteRefuse(
                    "sha256", f"{self.chemin} : sha256 de 64 hex exigé, "
                    f"reçu {self.sha256!r}")
            object.__setattr__(self, "sha256", self.sha256.lower())

        if classe is ClasseGit.RENOMME:
            if self.ancien_chemin is None:
                raise ManifesteRefuse(
                    "coherence", f"{self.chemin} : 'renomme' exige ancien_chemin")
            ancien = valider_chemin(self.ancien_chemin, champ="ancien_chemin")
            if ancien.casefold() == self.chemin.casefold():
                raise ManifesteRefuse(
                    "coherence", f"{self.chemin} : ancien_chemin identique au chemin")
            object.__setattr__(self, "ancien_chemin", ancien)
        elif self.ancien_chemin is not None:
            raise ManifesteRefuse(
                "coherence", f"{self.chemin} : ancien_chemin réservé à 'renomme'")


@dataclass(frozen=True)
class VerdictIgnore:
    """Jugement porté sur une entrée ignorée (hors empreinte du gel)."""

    chemin: str
    verdict: str  # "benin" | "a_verifier"
    motif: str


def juger_ignore(chemin: str) -> VerdictIgnore:
    """``benin`` si artefact régénérable connu, sinon ``a_verifier``.

    Un ignoré non bénin (source, doc, config…) peut être un fichier de
    travail que le gel perdrait : il déclenche une réserve, pas un blocage
    — l'exclusion peut être un choix assumé du coordinateur.
    """
    composants = chemin.split("/")
    base = composants[-1].lower()
    if any(c.lower() in _COMPOSANTS_BENINS for c in composants) \
            or base in _NOMS_BENINS or base.endswith(_SUFFIXES_BENINS):
        return VerdictIgnore(chemin, "benin", "artefact régénérable connu")
    return VerdictIgnore(chemin, "a_verifier",
                         "ignoré hors artefacts connus : exclusion à confirmer")


@dataclass(frozen=True)
class Verdict:
    statut: str  # "pret" | "pret_avec_reserves" | "bloque"
    motifs: tuple[str, ...]
    ignores: tuple[VerdictIgnore, ...]


class ManifesteGel:
    """Ensemble validé d'entrées déclarées, trié, empreintable, comparable."""

    def __init__(self, entrees):
        entrees = tuple(entrees)
        for e in entrees:
            if not isinstance(e, Entree):
                raise ManifesteRefuse("entrees", f"Entree exigée, reçu {type(e).__name__}")
        vus: dict[str, str] = {}
        for e in entrees:
            cle = e.chemin.casefold()
            if cle in vus:
                raise ManifesteRefuse(
                    "doublon", f"chemin en double (casse incluse) : "
                    f"{vus[cle]!r} / {e.chemin!r}")
            vus[cle] = e.chemin
        anciens: dict[str, str] = {}
        for e in entrees:
            if e.ancien_chemin is None:
                continue
            cle = e.ancien_chemin.casefold()
            if cle in vus:
                raise ManifesteRefuse(
                    "doublon", f"ancien_chemin {e.ancien_chemin!r} encore présent "
                    f"comme chemin ({vus[cle]!r})")
            if cle in anciens:
                raise ManifesteRefuse(
                    "doublon", f"ancien_chemin en double : {e.ancien_chemin!r}")
            anciens[cle] = e.chemin
        self.entrees: tuple[Entree, ...] = tuple(
            sorted(entrees, key=lambda e: e.chemin))

    # -- vues ---------------------------------------------------------------
    @property
    def entrees_gel(self) -> tuple[Entree, ...]:
        """Entrées couvertes par le gel (tout sauf ``ignore``)."""
        return tuple(e for e in self.entrees if e.classe is not ClasseGit.IGNORE)

    @property
    def entrees_ignorees(self) -> tuple[Entree, ...]:
        return tuple(e for e in self.entrees if e.classe is ClasseGit.IGNORE)

    def resume(self) -> dict:
        comptes = Counter(e.classe.value for e in self.entrees)
        return {
            "entrees": len(self.entrees),
            "entrees_gel": len(self.entrees_gel),
            "ignorees": len(self.entrees_ignorees),
            "taille_totale_gel": sum(e.taille or 0 for e in self.entrees_gel),
            "par_classe": {c.value: comptes.get(c.value, 0) for c in ClasseGit},
        }

    # -- empreinte ------------------------------------------------------------
    def empreinte(self) -> str:
        """SHA-256 déterministe des entrées du gel (ignorés exclus).

        Indépendante de l'ordre de construction et de toute métadonnée :
        mêmes entrées de gel ⇒ même empreinte, sur toute machine.
        """
        lignes = [
            json.dumps([e.chemin, e.classe.value, e.taille, e.sha256,
                        e.ancien_chemin],
                       ensure_ascii=False, separators=(",", ":"))
            for e in self.entrees_gel
        ]
        charge = _DOMAINE + "\n".join(lignes) + ("\n" if lignes else "")
        return hashlib.sha256(charge.encode("utf-8")).hexdigest()

    # -- verdict --------------------------------------------------------------
    def verdict(self) -> Verdict:
        ignores = tuple(juger_ignore(e.chemin) for e in self.entrees_ignorees)
        blocages, reserves = [], []
        if not self.entrees:
            blocages.append("manifeste vide : rien à geler (scan probablement raté)")
        elif not self.entrees_gel:
            blocages.append("aucune entrée de gel : que des ignorés")
        conflits = [e.chemin for e in self.entrees
                    if e.classe is ClasseGit.CONFLIT]
        if conflits:
            blocages.append(f"conflit(s) git non résolu(s) : {', '.join(conflits)}")
        nouveaux = [e.chemin for e in self.entrees
                    if e.classe is ClasseGit.NOUVEAU_NON_SUIVI]
        if nouveaux:
            reserves.append(
                f"{len(nouveaux)} nouveau(x) non suivi(s) à inclure ou écarter "
                f"explicitement : {', '.join(nouveaux)}")
        a_verifier = [v.chemin for v in ignores if v.verdict == "a_verifier"]
        if a_verifier:
            reserves.append(
                f"{len(a_verifier)} ignoré(s) à vérifier avant gel : "
                f"{', '.join(a_verifier)}")
        if blocages:
            return Verdict("bloque", tuple(blocages + reserves), ignores)
        if reserves:
            return Verdict("pret_avec_reserves", tuple(reserves), ignores)
        return Verdict("pret", (), ignores)

    # -- sérialisation stricte --------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "version": VERSION,
            "empreinte": self.empreinte(),
            "entrees": [
                {"chemin": e.chemin, "classe": e.classe.value,
                 "taille": e.taille, "sha256": e.sha256,
                 **({"ancien_chemin": e.ancien_chemin}
                    if e.ancien_chemin is not None else {})}
                for e in self.entrees
            ],
        }

    @classmethod
    def from_dict(cls, data: object) -> "ManifesteGel":
        if not isinstance(data, dict):
            raise ManifesteRefuse("schema", f"objet JSON exigé, reçu {type(data).__name__}")
        inconnues = set(data) - {"version", "empreinte", "entrees"}
        if inconnues:
            raise ManifesteRefuse("schema", f"clés inconnues : {sorted(inconnues)}")
        if type(data.get("version")) is not int or data.get("version") != VERSION:
            raise ManifesteRefuse("schema", f"version {VERSION} exigée, reçu {data.get('version')!r}")
        brutes = data.get("entrees")
        if not isinstance(brutes, list):
            raise ManifesteRefuse("schema", "'entrees' : liste exigée")
        entrees = []
        for i, brute in enumerate(brutes):
            if not isinstance(brute, dict):
                raise ManifesteRefuse("schema", f"entrees[{i}] : objet exigé")
            inconnues = set(brute) - {"chemin", "classe", "taille",
                                      "sha256", "ancien_chemin"}
            if inconnues:
                raise ManifesteRefuse(
                    "schema", f"entrees[{i}] : clés inconnues {sorted(inconnues)}")
            if "chemin" not in brute or "classe" not in brute:
                raise ManifesteRefuse(
                    "schema", f"entrees[{i}] : 'chemin' et 'classe' exigés")
            entrees.append(Entree(
                chemin=brute["chemin"], classe=brute["classe"],
                taille=brute.get("taille"), sha256=brute.get("sha256"),
                ancien_chemin=brute.get("ancien_chemin")))
        manifeste = cls(entrees)
        declaree = data.get("empreinte")
        if declaree is not None and declaree != manifeste.empreinte():
            raise ManifesteRefuse(
                "empreinte", "empreinte déclarée ≠ empreinte recalculée "
                "(manifeste altéré ou incohérent)")
        return manifeste


@dataclass(frozen=True)
class Changement:
    chemin: str
    champs: tuple[str, ...]  # parmi classe/taille/sha256/ancien_chemin


@dataclass(frozen=True)
class Comparaison:
    """Écart entre deux manifestes (avant → après), gel et ignorés séparés."""

    statut: str  # "identique" | "gel_identique_ignores_differents" | "different"
    empreinte_avant: str
    empreinte_apres: str
    ajoutes: tuple[str, ...]           # entrées de gel nouvelles
    retires: tuple[str, ...]           # entrées de gel disparues
    modifies: tuple[Changement, ...]   # même chemin, champs changés
    inchanges: tuple[str, ...]
    renommages_probables: tuple[tuple[str, str], ...]  # (avant, après)
    ignores_ajoutes: tuple[str, ...]
    ignores_retires: tuple[str, ...]
    ignores_modifies: tuple[Changement, ...]


def _champs_changes(a: Entree, b: Entree) -> tuple[str, ...]:
    champs = []
    if a.classe is not b.classe:
        champs.append("classe")
    if a.taille != b.taille:
        champs.append("taille")
    if a.sha256 != b.sha256:
        champs.append("sha256")
    if a.ancien_chemin != b.ancien_chemin:
        champs.append("ancien_chemin")
    return tuple(champs)


def comparer(avant: ManifesteGel, apres: ManifesteGel) -> Comparaison:
    """Compare deux manifestes ; un chemin passé gel↔ignoré compte des
    deux côtés (retiré du gel + ajouté aux ignorés, ou l'inverse)."""
    if not isinstance(avant, ManifesteGel) or not isinstance(apres, ManifesteGel):
        raise ManifesteRefuse("comparaison", "deux ManifesteGel exigés")

    def ecart(entrees_avant, entrees_apres):
        par_avant = {e.chemin: e for e in entrees_avant}
        par_apres = {e.chemin: e for e in entrees_apres}
        ajoutes = tuple(sorted(par_apres.keys() - par_avant.keys()))
        retires = tuple(sorted(par_avant.keys() - par_apres.keys()))
        modifies, inchanges = [], []
        for chemin in sorted(par_avant.keys() & par_apres.keys()):
            champs = _champs_changes(par_avant[chemin], par_apres[chemin])
            if champs:
                modifies.append(Changement(chemin, champs))
            else:
                inchanges.append(chemin)
        return ajoutes, retires, tuple(modifies), tuple(inchanges), par_avant, par_apres

    ajoutes, retires, modifies, inchanges, gel_avant, gel_apres = ecart(
        avant.entrees_gel, apres.entrees_gel)
    ig_ajoutes, ig_retires, ig_modifies, _, _, _ = ecart(
        avant.entrees_ignorees, apres.entrees_ignorees)

    # Renommage probable : contenu identique (taille+hash), appariement
    # unique des deux côtés seulement — sinon on ne devine pas.
    def par_contenu(chemins, source):
        groupes: dict[tuple, list[str]] = {}
        for c in chemins:
            e = source[c]
            if e.sha256 is not None:
                groupes.setdefault((e.taille, e.sha256), []).append(c)
        return groupes

    contenus_retires = par_contenu(retires, gel_avant)
    contenus_ajoutes = par_contenu(ajoutes, gel_apres)
    renommages = tuple(sorted(
        (contenus_retires[k][0], contenus_ajoutes[k][0])
        for k in contenus_retires.keys() & contenus_ajoutes.keys()
        if len(contenus_retires[k]) == 1 and len(contenus_ajoutes[k]) == 1))

    gel_different = bool(ajoutes or retires or modifies)
    ignores_differents = bool(ig_ajoutes or ig_retires or ig_modifies)
    if gel_different:
        statut = "different"
    elif ignores_differents:
        statut = "gel_identique_ignores_differents"
    else:
        statut = "identique"
    return Comparaison(
        statut=statut,
        empreinte_avant=avant.empreinte(), empreinte_apres=apres.empreinte(),
        ajoutes=ajoutes, retires=retires, modifies=modifies,
        inchanges=inchanges, renommages_probables=renommages,
        ignores_ajoutes=ig_ajoutes, ignores_retires=ig_retires,
        ignores_modifies=ig_modifies)
