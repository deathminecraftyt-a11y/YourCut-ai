"""Prototype extraction tar sûre — tmp seulement, aucun geste dépôt.

Durcit, en module autonome, l'extraction d'essai de
``cloture_executor_sim`` (P1-S3 : anti-traversée/symlink/hardlink/
device/doublon, hash d'archive asserté, extraction manuelle ``O_EXCL``,
modes forcés) et les limites tar nommées par
``docs/catalogue/plan-corrections-qa-sauvegarde.md`` (P1-5 : xattrs/ACL
et liens durs non couverts — ici refusés/ignorés explicitement, jamais
appliqués). Points du skill ``vibe-coding-security-audit`` visés :
entrées validées côté serveur (13) et uploads bornés en type/taille
sans exécution (15) — transposés à une archive traitée comme non fiable.

Garanties codées :

- **Tmp seulement** : archive et parent de destination doivent résoudre
  sous le répertoire temporaire système ; sinon refus avant toute
  création. Ce prototype ne peut donc pas extraire dans le dépôt.
- **Hash d'archive asserté, même descripteur** : SHA-256 attendu
  obligatoire (format ``[0-9a-f]{64}``, comparaison constante),
  calculé en flux sur le fd ouvert en ``O_NOFOLLOW`` (fichier régulier
  non-symlink), puis tar lu depuis **ce même fd** rembobiné — pas de
  réouverture par chemin entre hash et lecture (TOCTOU fermé).
- **Validation complète avant création** : tous les membres sont
  validés avant le ``mkdir`` de la destination ; une archive hostile
  ne crée rien. Allowlist de types stricte : fichier régulier et
  dossier seulement — symlink, hardlink, device caractère/bloc, fifo,
  sparse, contiguous et tout autre type sont refusés.
- **Anti-traversée** : chemins absolus, ``..``, ``.``, composantes
  vides (``//``), antislash, lettre de lecteur ``C:``, caractères de
  contrôle/NUL, noms réservés Windows (``CON``, ``NUL``…), composante
  finissant par ``.`` ou espace, préfixe requis optionnel.
- **Doublons et conflits** : même chemin explicite deux fois refusé
  (dossier explicite répété inclus ; un dossier d'abord implicite puis
  explicite une fois est accepté), collision de casse refusée (FS
  insensible à la casse), conflit fichier/dossier refusé.
- **Quotas** : nombre de membres, octets d'archive, par fichier,
  total décompressé, profondeur, longueur de nom/composante — bornes
  vérifiées avant extraction et re-vérifiées en flux pendant la copie.
- **Extraction manuelle fd par fd** : destination exclusive
  (``lexists`` : symlink cassé vu, puis ``mkdir`` via ``dir_fd``),
  chaque composante ouverte en ``O_NOFOLLOW|O_DIRECTORY`` via
  ``dir_fd``, fichiers créés en ``O_EXCL|O_NOFOLLOW``, copie en flux
  (jamais le membre entier en mémoire), taille et SHA-256 du contenu
  vérifiés, ``fchmod`` avant ``fsync``.
- **Modes forcés** : dossiers ``0700``, fichiers ``0600``, quoi que
  dise l'archive (setuid/setgid/sticky/exécutable abandonnés).
  Propriétaire, groupe, mtime, ACL et xattrs de l'archive ne sont
  jamais appliqués.
- **Échec = nettoyage borné** : toute erreur après création supprime
  l'arbre de destination en fd par fd, sans suivre de symlink.
- **Manifeste retourné** : tuple trié ``(chemin, type, octets,
  sha256, mode)`` — la projection comparable à un manifeste de
  sauvegarde (cf. P0-B : chemin + hash + mode).

Limites assumées : le hash attendu doit venir d'un canal de confiance
(sinon il ne prouve rien) ; le CPU de décompression gzip n'est pas
borné (seuls les octets décompressés le sont) ; un attaquant écrivant
dans le même parent tmp peut renommer la destination après coup
(hors modèle) ; les exécutables perdent leur bit x (0600) — une
restauration qui en a besoin exige une allowlist séparée décidée.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import stat
import tarfile
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

_RE_SHA = re.compile(r"[0-9a-f]{64}\Z")
_RE_LECTEUR = re.compile(r"[A-Za-z]:")
_RESERVES_WINDOWS = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)})
_TYPES_FICHIER = (tarfile.REGTYPE, tarfile.AREGTYPE)
_CHUNK = 64 * 1024


class ExtractionRefusee(Exception):
    """Refus nommé : ``code`` stable pour les tests et le journal."""

    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code


@dataclass(frozen=True)
class Limites:
    max_membres: int = 10_000
    max_octets_archive: int = 512 * 1024 * 1024
    max_octets_fichier: int = 256 * 1024 * 1024
    max_octets_total: int = 512 * 1024 * 1024
    max_profondeur: int = 32
    max_longueur_nom: int = 1024
    max_longueur_composante: int = 255

    def __post_init__(self) -> None:
        for champ in ("max_membres", "max_octets_archive",
                      "max_octets_fichier", "max_octets_total",
                      "max_profondeur", "max_longueur_nom",
                      "max_longueur_composante"):
            if getattr(self, champ) <= 0:
                raise ValueError(f"limite non positive: {champ}")


@dataclass(frozen=True)
class EntreeExtraite:
    chemin: str
    type: str            # "fichier" | "dossier"
    octets: int
    sha256: str | None   # None pour un dossier
    mode: int            # mode forcé appliqué (0o600 / 0o700)


@dataclass(frozen=True)
class ResultatExtraction:
    destination: Path
    sha256_archive: str
    entrees: tuple[EntreeExtraite, ...]
    octets_total: int


@dataclass(frozen=True)
class _MembreValide:
    membre: tarfile.TarInfo
    parties: tuple[str, ...]
    chemin: str
    est_dossier: bool


# ------------------------------------------------------------------- gardes tmp
def _tmp_resolu() -> Path:
    return Path(tempfile.gettempdir()).resolve()


def _parent_tmp(chemin: Path, code: str) -> tuple[Path, str]:
    """Parent résolu sous tmp + nom final unique ; rien n'est créé ici."""
    chemin = Path(chemin)
    nom = chemin.name
    if nom in ("", ".", ".."):
        raise ExtractionRefusee(code, f"nom final invalide: {chemin}")
    parent = (chemin.parent if str(chemin.parent) else Path(".")).resolve()
    tmp = _tmp_resolu()
    if parent != tmp and tmp not in parent.parents:
        raise ExtractionRefusee(
            code, f"tmp seulement, parent hors {tmp}: {parent}")
    if not parent.is_dir():
        raise ExtractionRefusee(code, f"parent absent/non dossier: {parent}")
    return parent, nom


def _ouvrir_dossier(parent: Path, code: str) -> int:
    """Ouvre ``parent`` composante par composante depuis la racine tmp.

    Chaque composante en ``O_NOFOLLOW|O_DIRECTORY`` via ``dir_fd`` :
    un symlink glissé en course sur un dossier intermédiaire fait
    échouer l'ouverture au lieu d'être suivi hors tmp.
    """
    tmp = _tmp_resolu()
    try:
        parties = parent.relative_to(tmp).parts
    except ValueError:
        raise ExtractionRefusee(
            code, f"tmp seulement, parent hors {tmp}: {parent}") from None
    try:
        courant = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as e:
        raise ExtractionRefusee(code, f"tmp illisible: {tmp} ({e})") from None
    try:
        for p in parties:
            try:
                suivant = os.open(
                    p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=courant)
            except OSError as e:
                raise ExtractionRefusee(
                    "conflit", f"dossier inaccessible/symlink: {p!r} ({e})"
                ) from None
            os.close(courant)
            courant = suivant
        return courant
    except OSError as e:
        os.close(courant)
        raise ExtractionRefusee(
            code, f"parent illisible/symlink: {parent} ({e})") from None


# --------------------------------------------------------------- validation noms
def _parties_validees(nom: str, est_dossier: bool,
                      limites: Limites) -> tuple[str, ...]:
    if not nom:
        raise ExtractionRefusee("nom", "nom de membre vide")
    try:
        nom.encode("utf-8")   # surrogates d'un décodage tar refusés
    except UnicodeEncodeError:
        raise ExtractionRefusee("nom", f"nom non UTF-8 refusé: {nom!r}") from None
    if len(nom.encode("utf-8")) > limites.max_longueur_nom:
        raise ExtractionRefusee("quota", f"nom trop long: {nom[:64]!r}…")
    if any(ord(c) < 32 or ord(c) == 127 for c in nom):
        raise ExtractionRefusee("nom", f"caractère de contrôle refusé: {nom!r}")
    if "\\" in nom:
        raise ExtractionRefusee("traversee", f"antislash refusé: {nom!r}")
    if nom.startswith("/") or _RE_LECTEUR.match(nom):
        raise ExtractionRefusee("traversee", f"chemin absolu refusé: {nom!r}")
    coeur = nom
    if coeur.endswith("/"):
        if not est_dossier:
            raise ExtractionRefusee("nom", f"fichier finissant par /: {nom!r}")
        coeur = coeur[:-1]
    parties = tuple(coeur.split("/"))
    if len(parties) > limites.max_profondeur:
        raise ExtractionRefusee("quota", f"profondeur excessive: {nom!r}")
    for p in parties:
        if p in ("", ".", ".."):
            raise ExtractionRefusee(
                "traversee", f"composante {p!r} refusée: {nom!r}")
        if len(p.encode("utf-8")) > limites.max_longueur_composante:
            raise ExtractionRefusee("quota", f"composante trop longue: {nom!r}")
        if p.endswith((".", " ")):
            raise ExtractionRefusee(
                "nom", f"composante finissant par . ou espace: {nom!r}")
        if p.split(".")[0].upper() in _RESERVES_WINDOWS:
            raise ExtractionRefusee("nom", f"nom réservé Windows: {nom!r}")
    return parties


def valider_membres(membres: list[tarfile.TarInfo],
                    prefixe: str | None = None,
                    limites: Limites = Limites()) -> tuple[_MembreValide, ...]:
    """Valide TOUS les membres avant toute création sur disque."""
    if not membres:
        raise ExtractionRefusee("vide", "archive sans membre refusée")
    if len(membres) > limites.max_membres:
        raise ExtractionRefusee(
            "quota", f"{len(membres)} membres > {limites.max_membres}")
    parties_prefixe: tuple[str, ...] = ()
    if prefixe is not None:
        if not prefixe:
            raise ExtractionRefusee("prefixe", "préfixe vide refusé")
        parties_prefixe = _parties_validees(prefixe, True, limites)

    valides: list[_MembreValide] = []
    explicites: dict[str, str] = {}   # casefold -> chemin d'origine
    fichiers: set[str] = set()        # casefold
    dossiers: dict[str, str] = {}     # casefold -> origine, expl. + impl.
    octets_total = 0

    for m in membres:
        if m.issym() or m.islnk():
            raise ExtractionRefusee(
                "lien", f"lien refusé: {m.name!r} -> {m.linkname!r}")
        if m.type in _TYPES_FICHIER:
            est_dossier = False
        elif m.type == tarfile.DIRTYPE:
            est_dossier = True
        elif m.isdev():
            raise ExtractionRefusee(
                "device", f"device/fifo refusé: {m.name!r}")
        else:
            raise ExtractionRefusee(
                "type", f"type refusé ({m.type!r}): {m.name!r}")
        if m.linkname:
            raise ExtractionRefusee(
                "lien", f"linkname non vide refusé: {m.name!r}")
        if m.size < 0:
            raise ExtractionRefusee("quota", f"taille négative: {m.name!r}")
        if est_dossier and m.size != 0:
            raise ExtractionRefusee(
                "type", f"dossier avec données refusé: {m.name!r}")
        if not est_dossier:
            if m.size > limites.max_octets_fichier:
                raise ExtractionRefusee(
                    "quota", f"fichier trop gros ({m.size}): {m.name!r}")
            octets_total += m.size
            if octets_total > limites.max_octets_total:
                raise ExtractionRefusee(
                    "quota", f"total décompressé > {limites.max_octets_total}")

        parties = _parties_validees(m.name, est_dossier, limites)
        if parties_prefixe and parties[:len(parties_prefixe)] != parties_prefixe:
            raise ExtractionRefusee(
                "prefixe", f"hors préfixe {prefixe!r}: {m.name!r}")
        if parties_prefixe and parties == parties_prefixe and not est_dossier:
            raise ExtractionRefusee(
                "prefixe", f"préfixe en fichier refusé: {m.name!r}")
        chemin = "/".join(parties)
        # NFC + casefold : A/a et é NFC/NFD collisionnent sur les FS
        # insensibles (macOS/Windows) — refusés comme doublons.
        cle = unicodedata.normalize("NFC", chemin).casefold()

        if cle in explicites:
            if explicites[cle] == chemin:
                raise ExtractionRefusee("doublon", f"membre dupliqué: {chemin!r}")
            raise ExtractionRefusee(
                "doublon", f"collision de casse: {chemin!r} vs "
                           f"{explicites[cle]!r}")
        if est_dossier and cle in fichiers:
            raise ExtractionRefusee(
                "conflit", f"dossier sur fichier existant: {chemin!r}")
        if not est_dossier and cle in dossiers:
            raise ExtractionRefusee(
                "conflit", f"fichier sur dossier existant: {chemin!r}")
        if est_dossier and cle in dossiers and dossiers[cle] != chemin:
            raise ExtractionRefusee(
                "doublon", f"collision de casse dossier: {chemin!r} vs "
                           f"{dossiers[cle]!r}")
        # Ancêtres : jamais un fichier, jamais une autre casse
        # (y compris implicite contre implicite : A/b puis a/c).
        for i in range(1, len(parties)):
            ancetre = "/".join(parties[:i])
            cle_ancetre = unicodedata.normalize("NFC", ancetre).casefold()
            if cle_ancetre in fichiers:
                raise ExtractionRefusee(
                    "conflit", f"ancêtre fichier: {ancetre!r} pour {chemin!r}")
            connu = dossiers.get(cle_ancetre, explicites.get(cle_ancetre))
            if connu is not None and connu != ancetre:
                raise ExtractionRefusee(
                    "doublon", f"collision de casse ancêtre: {ancetre!r} "
                               f"vs {connu!r}")
            dossiers.setdefault(cle_ancetre, ancetre)

        explicites[cle] = chemin
        if est_dossier:
            dossiers[cle] = chemin
        else:
            fichiers.add(cle)
        valides.append(_MembreValide(m, parties, chemin, est_dossier))
    return tuple(valides)


# ------------------------------------------------------------------ suppression
def _supprimer_arbre(parent_fd: int, nom: str) -> None:
    """Supprime ``nom`` sous ``parent_fd`` sans suivre aucun symlink."""
    st = os.stat(nom, dir_fd=parent_fd, follow_symlinks=False)
    if not stat.S_ISDIR(st.st_mode):   # fichier ou symlink : délier le lien
        os.unlink(nom, dir_fd=parent_fd)
        return
    fd = os.open(nom, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                 dir_fd=parent_fd)
    try:
        for enfant in os.listdir(fd):
            _supprimer_arbre(fd, enfant)
    finally:
        os.close(fd)
    os.rmdir(nom, dir_fd=parent_fd)


def supprimer_extraction_bornee(destination: Path) -> None:
    """Suppression bornée d'une extraction : tmp, racine non-symlink.

    Un symlink intérieur est délié lui-même, jamais suivi : sa cible
    (même hors tmp) n'est pas touchée.
    """
    parent, nom = _parent_tmp(Path(destination), "suppression")
    cible = parent / nom
    if not os.path.lexists(cible):
        raise ExtractionRefusee("suppression", f"absent: {cible}")
    if cible.is_symlink() or not cible.is_dir():
        raise ExtractionRefusee(
            "suppression", f"racine symlink/non dossier refusée: {cible}")
    parent_fd = _ouvrir_dossier(parent, "suppression")
    try:
        _supprimer_arbre(parent_fd, nom)
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)


# ------------------------------------------------------------------ extraction
def _assurer_dossier(racine_fd: int, parties: tuple[str, ...]) -> int:
    """Ouvre (en créant au besoin) le dossier ``parties`` sous la racine.

    Chaque composante passe par ``dir_fd`` + ``O_NOFOLLOW`` : un
    symlink glissé en course fait échouer l'ouverture, il n'est jamais
    suivi. Retourne un fd à fermer par l'appelant (``racine_fd`` dupé
    si ``parties`` est vide).
    """
    courant = os.dup(racine_fd)
    try:
        for p in parties:
            try:
                os.mkdir(p, 0o700, dir_fd=courant)
            except FileExistsError:
                pass   # dossier déjà créé par nous ; vérifié juste après
            try:
                suivant = os.open(
                    p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=courant)
            except OSError as e:
                raise ExtractionRefusee(
                    "conflit", f"dossier inaccessible/symlink: {p!r} ({e})"
                ) from None
            os.close(courant)
            courant = suivant
            if not stat.S_ISDIR(os.fstat(courant).st_mode):
                raise ExtractionRefusee("conflit", f"non dossier: {p!r}")
            os.fchmod(courant, 0o700)   # mode forcé, archive ignorée
        return courant
    except BaseException:
        os.close(courant)
        raise


def _extraire_fichier(tf: tarfile.TarFile, valide: _MembreValide,
                      racine_fd: int) -> EntreeExtraite:
    parent_fd = _assurer_dossier(racine_fd, valide.parties[:-1])
    try:
        src = tf.extractfile(valide.membre)
        if src is None:
            raise ExtractionRefusee(
                "lecture", f"membre illisible: {valide.chemin!r}")
        try:
            fd = os.open(valide.parties[-1],
                         os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent_fd)
        except OSError as e:
            raise ExtractionRefusee(
                "conflit", f"création exclusive refusée: "
                           f"{valide.chemin!r} ({e})") from None
        h = hashlib.sha256()
        ecrits = 0
        try:
            while True:
                bloc = src.read(_CHUNK)
                if not bloc:
                    break
                ecrits += len(bloc)
                if ecrits > valide.membre.size:
                    raise ExtractionRefusee(
                        "lecture", f"flux plus long que déclaré: "
                                   f"{valide.chemin!r}")
                h.update(bloc)
                vue = memoryview(bloc)
                while vue:
                    n = os.write(fd, vue)
                    vue = vue[n:]
            if ecrits != valide.membre.size:
                raise ExtractionRefusee(
                    "lecture", f"taille {ecrits} != déclarée "
                               f"{valide.membre.size}: {valide.chemin!r}")
            os.fchmod(fd, 0o600)   # avant fsync ; mode archive ignoré
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(parent_fd)
        return EntreeExtraite(valide.chemin, "fichier", ecrits,
                              h.hexdigest(), 0o600)
    finally:
        os.close(parent_fd)


def extraire_tar_sur(archive: Path, destination: Path,
                     sha256_attendu: str, *,
                     prefixe: str | None = None,
                     limites: Limites = Limites()) -> ResultatExtraction:
    """Extrait ``archive`` (tmp) vers ``destination`` (tmp, exclusive).

    Ordre des portes, chacune avant toute création : hash attendu bien
    formé → archive régulière non-symlink sous tmp → SHA-256 asserté
    sur le fd → membres tous validés → destination absente (``lexists``)
    → ``mkdir`` exclusif → extraction fd par fd. Échec après création :
    arbre de destination supprimé sans suivre de symlink.
    """
    if not _RE_SHA.fullmatch(sha256_attendu or ""):
        raise ExtractionRefusee(
            "hash", "sha256 attendu non rempli/mal formé — arrêt")
    parent_archive, nom_archive = _parent_tmp(Path(archive), "archive")
    parent_dest, nom_dest = _parent_tmp(Path(destination), "destination")
    dest = parent_dest / nom_dest
    if os.path.lexists(dest):
        raise ExtractionRefusee(
            "destination", f"destination déjà présente (lexists): {dest}")

    parent_archive_fd = _ouvrir_dossier(parent_archive, "archive")
    try:
        try:
            archive_fd = os.open(
                nom_archive, os.O_RDONLY | os.O_NOFOLLOW,
                dir_fd=parent_archive_fd)
        except FileNotFoundError:
            raise ExtractionRefusee(
                "archive", f"archive absente: {archive}") from None
        except OSError as e:
            raise ExtractionRefusee(
                "archive", f"archive illisible/symlink: {archive} ({e})") from None
    finally:
        os.close(parent_archive_fd)

    try:
        st = os.fstat(archive_fd)
        if not stat.S_ISREG(st.st_mode):
            raise ExtractionRefusee(
                "archive", f"pas un fichier régulier: {archive}")
        if st.st_size > limites.max_octets_archive:
            raise ExtractionRefusee(
                "quota", f"archive {st.st_size} > {limites.max_octets_archive}")
        h = hashlib.sha256()
        while True:
            bloc = os.read(archive_fd, _CHUNK)
            if not bloc:
                break
            h.update(bloc)
        sha_reel = h.hexdigest()
        if not hmac.compare_digest(sha_reel, sha256_attendu):
            raise ExtractionRefusee(
                "hash", f"archive: hash {sha_reel} != attendu "
                        f"{sha256_attendu} — arrêt avant création")
        os.lseek(archive_fd, 0, os.SEEK_SET)

        # Même fd que celui hashé : aucune réouverture par chemin.
        flux = os.fdopen(os.dup(archive_fd), "rb")
        try:
            with tarfile.open(fileobj=flux, mode="r:*") as tf:
                try:
                    membres = tf.getmembers()
                except tarfile.TarError as e:
                    raise ExtractionRefusee(
                        "lecture", f"tar illisible: {e}") from None
                valides = valider_membres(membres, prefixe, limites)

                parent_dest_fd = _ouvrir_dossier(parent_dest, "destination")
                creee = False
                try:
                    if os.path.lexists(dest):   # re-contrôle avant mkdir
                        raise ExtractionRefusee(
                            "destination",
                            f"destination déjà présente (lexists): {dest}")
                    os.mkdir(nom_dest, 0o700, dir_fd=parent_dest_fd)
                    creee = True
                    racine_fd = os.open(
                        nom_dest,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=parent_dest_fd)
                    try:
                        os.fchmod(racine_fd, 0o700)
                        entrees: list[EntreeExtraite] = []
                        for valide in valides:
                            if valide.est_dossier:
                                fd = _assurer_dossier(racine_fd,
                                                      valide.parties)
                                os.close(fd)
                                entrees.append(EntreeExtraite(
                                    valide.chemin, "dossier", 0, None, 0o700))
                            else:
                                entrees.append(
                                    _extraire_fichier(tf, valide, racine_fd))
                        # Dossiers implicites créés : au manifeste aussi,
                        # une seule fois (explicite déjà listé sinon).
                        explicites = {e.chemin for e in entrees}
                        for valide in valides:
                            for i in range(1, len(valide.parties)):
                                ancetre = "/".join(valide.parties[:i])
                                if ancetre not in explicites:
                                    explicites.add(ancetre)
                                    entrees.append(EntreeExtraite(
                                        ancetre, "dossier", 0, None, 0o700))
                        os.fsync(racine_fd)
                    finally:
                        os.close(racine_fd)
                    os.fsync(parent_dest_fd)
                except BaseException:
                    if creee:
                        _supprimer_arbre(parent_dest_fd, nom_dest)
                    raise
                finally:
                    os.close(parent_dest_fd)
        finally:
            flux.close()
    finally:
        os.close(archive_fd)

    entrees_t = tuple(sorted(entrees, key=lambda e: e.chemin))
    return ResultatExtraction(
        destination=dest, sha256_archive=sha_reel, entrees=entrees_t,
        octets_total=sum(e.octets for e in entrees_t))
