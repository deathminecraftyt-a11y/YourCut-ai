"""Prototype réservation + gel catalogue — simulation /tmp seulement.

Ferme en code le reste de P2-S4 (``qa-plan-corrections-qa-cloture.md`` :
réservation consultative dans un journal partagé, pas de prise atomique,
pas d'expiration/reprise d'orpheline, plans/QA non gelés) et le gel à
quatre manifestes de ``plan-corrections-qa-index.md`` §5 :

- **Prise atomique** : ``os.mkdir`` exclusif du dossier de réservation —
  un seul gagnant, les autres sont refusés nommément. Aucune écriture
  « consultative » dans un fichier partagé.
- **Jeton propriétaire** : ``secrets.token_hex(32)`` rendu une seule fois
  à l'appelant ; seul son SHA-256 est persisté (jamais le jeton en clair
  sur disque ni au journal), comparaison ``hmac.compare_digest``.
  Prolongation, autorisation d'écriture et libération exigent le jeton.
- **Expiration orpheline jamais automatique** : l'expiration ne libère
  rien, ne transfère rien, ne modifie rien sur disque. Une réservation
  expirée (ou incomplète : crash entre ``mkdir`` et l'écriture du
  propriétaire) bloque toute nouvelle prise jusqu'à une **décision
  explicite et nommée du coordinateur** (nom + motif + phrase de
  confirmation exacte), journalisée et archivée. Même le propriétaire
  muni de son jeton ne peut ni prolonger ni libérer après expiration :
  le gel est suspect, il faut re-geler depuis zéro. Aucun thread, aucun
  balayage, aucune reprise implicite n'existe dans ce module.
- **Manifestes A–D** : A à la prise, B après un délai minimal
  (défaut 60 s, horloge injectable pour les tests) — A et B identiques
  ligne à ligne ou refus ; C après le travail simulé, comparé à B avec
  l'ensemble explicite des chemins attendus changés ; D au moment final
  (staging simulé), identique à C ou refus. Chaque manifeste est
  persisté en création exclusive, hashé au journal, relu et revalidé
  (schéma strict, hash d'arbre recalculé) avant toute comparaison.
- **Refus arbre changé** : ajout, suppression, renommage, modification
  de contenu ou de mode, symlink ou type non régulier, changement
  pendant le scan lui-même (stat avant/après) — tout écart refuse et
  **conserve** la réservation (état ``refuse_arbre_change``) pour
  diagnostic ; seule une libération d'abandon explicite au jeton, avec
  motif, la débloque avant expiration.

Garde dure : toute racine hors du répertoire temporaire système (ou
symlink, ou le tmp lui-même) est refusée avant le moindre geste. Ce
module ne peut donc pas toucher le dépôt réel. Le gel reste
*consultatif* au sens système : il ne verrouille pas le FS contre un
processus qui ignorerait la réservation — la vraie garde est le
re-hash à chaque manifeste, comme le dit le plan de corrections.
Aucune exclusion silencieuse du scan (``__pycache__`` inclus) : en réel,
toute exclusion devra être une décision explicite du coordinateur.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable

DOSSIER_RESERVATION = ".gel-reservation"
PREFIXE_PREUVES = ".gel-preuves-"
PHRASE_LIBERATION_ORPHELINE = "JE LIBERE L'ORPHELINE EN CONNAISSANCE DE CAUSE"
DELAI_MIN_AB_DEFAUT = 60.0          # plan-corrections-qa-index §5 : A/B ≥ 60 s
DUREE_MIN, DUREE_MAX = 1.0, 24 * 3600.0
GRACE_ORPHELINE_INCOMPLETE_DEFAUT = 300.0
_RE_SHA = re.compile(r"[0-9a-f]{64}\Z")


class GelRefuse(Exception):
    """Refus nommé, fail-closed : ``porte`` dit où, le message dit quoi."""

    def __init__(self, porte: str, message: str):
        super().__init__(f"[{porte}] {message}")
        self.porte = porte


def _sha256_octets(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


# ------------------------------------------------------------------ garde tmp
def _racine_tmp_sure(racine: Path) -> Path:
    racine = Path(racine)
    if racine.is_symlink():
        raise GelRefuse("racine", f"racine symlink refusée: {racine}")
    resolue = racine.resolve()
    tmp = Path(tempfile.gettempdir()).resolve()
    if resolue == tmp or tmp not in resolue.parents:
        raise GelRefuse(
            "racine",
            f"simulation tmp seulement, racine strictement sous {tmp}: {resolue}")
    if not resolue.is_dir():
        raise GelRefuse("racine", f"racine absente/non dossier: {resolue}")
    return resolue


def _fsync_dir(p: Path) -> None:
    fd = os.open(p, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _ecrire_exclusif(p: Path, contenu: bytes, porte: str) -> None:
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenu)
            f.flush()
            os.fchmod(f.fileno(), 0o600)   # fchmod avant fsync
            os.fsync(f.fileno())
    except BaseException:
        if os.path.lexists(p):
            os.unlink(p)
        raise
    _fsync_dir(p.parent)


def _ecrire_atomique(p: Path, contenu: bytes) -> None:
    """Temporaire même dossier, fchmod avant fsync, replace, fsync dossier."""
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenu)
            f.flush()
            os.fchmod(f.fileno(), 0o600)
            os.fsync(f.fileno())
        os.replace(tmp, p)
        _fsync_dir(p.parent)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


# ------------------------------------------------------------------ manifeste
@dataclass(frozen=True)
class Entree:
    chemin: str          # relatif à la racine, posix, trié
    sha256: str
    taille: int
    mode: int            # bits de permission mesurés (S_IMODE)

    def ligne(self) -> str:
        return f"{self.sha256} {self.taille} {self.mode:04o} {self.chemin}"


@dataclass(frozen=True)
class Manifeste:
    etiquette: str       # "A" | "B" | "C" | "D" | "scan"
    pris_a: float
    zones: tuple[str, ...]
    entrees: tuple[Entree, ...]

    @property
    def hash_arbre(self) -> str:
        lignes = "\n".join(e.ligne() for e in self.entrees)
        return _sha256_octets(lignes.encode("utf-8"))

    @property
    def compte(self) -> int:
        return len(self.entrees)

    def diff(self, autre: "Manifeste") -> tuple[str, ...]:
        """Écarts ``self`` -> ``autre``, nommés un par un, triés."""
        avant = {e.chemin: e for e in self.entrees}
        apres = {e.chemin: e for e in autre.entrees}
        ecarts: list[str] = []
        for chemin in sorted(set(avant) | set(apres)):
            a, b = avant.get(chemin), apres.get(chemin)
            if a is None:
                ecarts.append(f"ajout: {chemin}")
            elif b is None:
                ecarts.append(f"suppression: {chemin}")
            elif a.sha256 != b.sha256 or a.taille != b.taille:
                ecarts.append(f"contenu modifie: {chemin}")
            elif a.mode != b.mode:
                ecarts.append(f"mode modifie: {chemin} "
                              f"{a.mode:04o}->{b.mode:04o}")
        return tuple(ecarts)

    def vers_json(self) -> bytes:
        data = {
            "etiquette": self.etiquette,
            "pris_a": _iso(self.pris_a),
            "zones": list(self.zones),
            "compte": self.compte,
            "hash_arbre": self.hash_arbre,
            "entrees": [
                {"chemin": e.chemin, "sha256": e.sha256,
                 "taille": e.taille, "mode": e.mode}
                for e in self.entrees
            ],
        }
        return json.dumps(data, ensure_ascii=False, indent=1,
                          sort_keys=True).encode("utf-8")


def _valider_zones(racine: Path, zones: tuple[str, ...]) -> tuple[str, ...]:
    if not zones:
        raise GelRefuse("zones", "aucune zone à geler")
    propres: list[str] = []
    for z in zones:
        p = PurePosixPath(z)
        if p.is_absolute() or ".." in p.parts or str(p) in ("", "."):
            raise GelRefuse("zones", f"zone invalide (relative, sans ..): {z!r}")
        if p.parts[0] == DOSSIER_RESERVATION or \
                p.parts[0].startswith(PREFIXE_PREUVES):
            raise GelRefuse("zones", f"zone couvre la réservation/preuves: {z!r}")
        cible = racine.joinpath(*p.parts)
        # Aucun composant symlink sur le chemin de la zone.
        courant = racine
        for part in p.parts:
            courant = courant / part
            try:
                st = os.lstat(courant)
            except FileNotFoundError:
                raise GelRefuse("zones", f"zone absente: {z!r}") from None
            if stat.S_ISLNK(st.st_mode):
                raise GelRefuse("zones", f"zone via symlink refusée: {z!r}")
        if not (stat.S_ISDIR(os.lstat(cible).st_mode)
                or stat.S_ISREG(os.lstat(cible).st_mode)):
            raise GelRefuse("zones", f"zone ni dossier ni fichier régulier: {z!r}")
        propres.append(str(p))
    for i, a in enumerate(propres):
        for b in propres[i + 1:]:
            if a == b or b.startswith(a + "/") or a.startswith(b + "/"):
                raise GelRefuse("zones", f"zones qui se recouvrent: {a!r} / {b!r}")
    return tuple(sorted(propres))


def _scanner_fichier(racine: Path, chemin: Path) -> Entree:
    rel = chemin.relative_to(racine).as_posix()
    fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        avant = os.fstat(fd)
        if not stat.S_ISREG(avant.st_mode):
            raise GelRefuse("scan", f"type non régulier refusé: {rel}")
        h = hashlib.sha256()
        taille = 0
        while True:
            bloc = os.read(fd, 65536)
            if not bloc:
                break
            h.update(bloc)
            taille += len(bloc)
        apres = os.fstat(fd)
    finally:
        os.close(fd)
    if (avant.st_ino, avant.st_size, avant.st_mtime_ns) != \
            (apres.st_ino, apres.st_size, apres.st_mtime_ns) \
            or taille != avant.st_size:
        raise GelRefuse("scan", f"arbre changé pendant le scan: {rel}")
    return Entree(rel, h.hexdigest(), taille, stat.S_IMODE(avant.st_mode))


def scanner_arbre(racine: Path, zones: tuple[str, ...], etiquette: str,
                  maintenant: float) -> Manifeste:
    """Scan total des zones : tout fichier, aucun glob, aucune exclusion.

    Symlink (fichier ou dossier), fifo/device/socket : refus nommé,
    jamais suivi, jamais ignoré en silence.
    """
    racine = _racine_tmp_sure(racine)
    zones = _valider_zones(racine, zones)
    entrees: list[Entree] = []

    def visiter(chemin: Path) -> None:
        st = os.lstat(chemin)
        rel = chemin.relative_to(racine).as_posix()
        if stat.S_ISLNK(st.st_mode):
            raise GelRefuse("scan", f"symlink refusé dans l'arbre gelé: {rel}")
        if stat.S_ISREG(st.st_mode):
            entrees.append(_scanner_fichier(racine, chemin))
        elif stat.S_ISDIR(st.st_mode):
            # Le dossier lui-même est une entrée (chemin en "/") : l'ajout
            # d'un dossier vide pendant le gel est un changement d'arbre.
            entrees.append(Entree(rel + "/", _sha256_octets(b""), 0,
                                  stat.S_IMODE(st.st_mode)))
            for enfant in sorted(chemin.iterdir(), key=lambda p: p.name):
                visiter(enfant)
        else:
            raise GelRefuse("scan", f"type spécial refusé dans l'arbre: {rel}")

    try:
        for z in zones:
            visiter(racine.joinpath(*PurePosixPath(z).parts))
    except GelRefuse:
        raise
    except OSError as exc:
        raise GelRefuse("scan", f"arbre illisible/changé pendant le scan: "
                                f"{exc}") from None
    entrees.sort(key=lambda e: e.chemin)
    return Manifeste(etiquette, maintenant, zones, tuple(entrees))


# ------------------------------------------------------------------ état lu
@dataclass(frozen=True)
class EtatReservation:
    """Lecture seule : ne modifie jamais rien, même expirée/orpheline."""
    statut: str   # libre | active | expiree_orpheline | incomplete_orpheline
    executeur: str | None = None
    zones: tuple[str, ...] = ()
    expire_a: float | None = None
    etat_interne: str | None = None
    detail: str = ""


def _lire_proprietaire(dossier: Path) -> dict | None:
    p = dossier / "proprietaire.json"
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or not _RE_SHA.fullmatch(
            str(data.get("jeton_sha256", ""))) \
            or not isinstance(data.get("executeur"), str) \
            or not isinstance(data.get("zones"), list) \
            or not isinstance(data.get("expire_a"), (int, float)):
        return None
    return data


def etat(racine: Path, maintenant: float | None = None) -> EtatReservation:
    racine = _racine_tmp_sure(racine)
    maintenant = time.time() if maintenant is None else maintenant
    dossier = racine / DOSSIER_RESERVATION
    if not os.path.lexists(dossier):
        return EtatReservation("libre")
    st = os.lstat(dossier)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return EtatReservation(
            "incomplete_orpheline",
            detail="le chemin de réservation n'est pas un dossier régulier")
    data = _lire_proprietaire(dossier)
    if data is None:
        return EtatReservation(
            "incomplete_orpheline",
            detail="proprietaire.json absent/illisible (crash entre mkdir "
                   "et écriture ?) — jamais reprise automatiquement")
    expire_a = float(data.get("expire_a", 0))
    statut = "expiree_orpheline" if maintenant >= expire_a else "active"
    return EtatReservation(
        statut, executeur=data.get("executeur"),
        zones=tuple(data.get("zones", ())), expire_a=expire_a,
        etat_interne=data.get("etat"),
        detail=("expiration atteinte : rien n'a été libéré ni transféré, "
                "décision du coordinateur requise"
                if statut == "expiree_orpheline" else ""))


# ------------------------------------------------------------------ réservation
@dataclass
class ReservationGel:
    racine: Path
    executeur: str
    zones: tuple[str, ...]
    delai_min_ab: float
    horloge: Callable[[], float] = field(default=time.time, repr=False)
    _jeton: str = field(default="", repr=False)
    manifeste_a: Manifeste | None = None

    @property
    def dossier(self) -> Path:
        return self.racine / DOSSIER_RESERVATION

    @property
    def jeton(self) -> str:
        """Rendu une fois à l'appelant de ``reserver`` ; jamais persisté."""
        return self._jeton

    # -- interne ------------------------------------------------------
    def _journal(self, entree: str) -> None:
        chemin = self.dossier / "journal.log"
        ligne = f"{_iso(self.horloge())} {entree}\n".encode("utf-8")
        fd = os.open(chemin, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
        try:
            os.write(fd, ligne)
            os.fsync(fd)
        finally:
            os.close(fd)

    def _proprietaire(self) -> dict:
        data = _lire_proprietaire(self.dossier)
        if data is None:
            raise GelRefuse("reservation",
                            "proprietaire.json absent/illisible : orpheline, "
                            "décision du coordinateur requise")
        return data

    def _maj_proprietaire(self, **champs) -> dict:
        data = self._proprietaire()
        data.update(champs)
        _ecrire_atomique(self.dossier / "proprietaire.json",
                         json.dumps(data, ensure_ascii=False, indent=1,
                                    sort_keys=True).encode("utf-8"))
        return data

    def _exiger_jeton(self, jeton: str, porte: str) -> dict:
        data = self._proprietaire()
        fourni = _sha256_octets((jeton or "").encode("utf-8"))
        if not hmac.compare_digest(fourni, data["jeton_sha256"]):
            raise GelRefuse(porte, "jeton différent : réservation d'autrui")
        return data

    def _exiger_non_expiree(self, data: dict, porte: str) -> None:
        if self.horloge() >= float(data["expire_a"]):
            raise GelRefuse(
                porte,
                "réservation expirée : aucune prolongation ni libération "
                "automatique, même au jeton — décision explicite du "
                "coordinateur requise, puis re-gel complet")

    def _poser_manifeste(self, etiquette: str) -> Manifeste:
        manifeste = scanner_arbre(self.racine, self.zones, etiquette,
                                  self.horloge())
        contenu = manifeste.vers_json()
        _ecrire_exclusif(self.dossier / f"manifeste-{etiquette}.json",
                         contenu, f"manifeste-{etiquette}")
        self._journal(
            f"MANIFESTE {etiquette} compte={manifeste.compte} "
            f"hash_arbre={manifeste.hash_arbre} "
            f"fichier_sha256={_sha256_octets(contenu)}")
        return manifeste

    def _relire_manifeste(self, etiquette: str) -> Manifeste:
        """Relit et revalide le manifeste persisté (jamais la mémoire seule)."""
        p = self.dossier / f"manifeste-{etiquette}.json"
        st = os.lstat(p) if os.path.lexists(p) else None
        if st is None or stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise GelRefuse(f"manifeste-{etiquette}",
                            "manifeste absent ou non régulier")
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            entrees = tuple(
                Entree(str(e["chemin"]), str(e["sha256"]),
                       int(e["taille"]), int(e["mode"]))
                for e in data["entrees"])
            pris_a = datetime.fromisoformat(data["pris_a"]).timestamp()
        except (ValueError, KeyError, TypeError) as exc:
            raise GelRefuse(f"manifeste-{etiquette}",
                            f"manifeste illisible: {exc}") from None
        if data.get("etiquette") != etiquette \
                or tuple(data.get("zones", ())) != self.zones \
                or data.get("compte") != len(entrees) \
                or [e.chemin for e in entrees] != sorted(e.chemin for e in entrees) \
                or len({e.chemin for e in entrees}) != len(entrees) \
                or any(not _RE_SHA.fullmatch(e.sha256) for e in entrees):
            raise GelRefuse(f"manifeste-{etiquette}",
                            "schéma de manifeste invalide (altéré ?)")
        manifeste = Manifeste(etiquette, pris_a, self.zones, entrees)
        if manifeste.hash_arbre != data.get("hash_arbre"):
            raise GelRefuse(f"manifeste-{etiquette}",
                            "hash_arbre recalculé différent : manifeste altéré")
        return manifeste

    def _refuser_arbre_change(self, porte: str, ecarts: tuple[str, ...]):
        self._maj_proprietaire(etat="refuse_arbre_change")
        self._journal(f"REFUS {porte} arbre_change ecarts={list(ecarts)} "
                      "reservation_conservee=oui")
        raise GelRefuse(
            porte,
            "arbre changé pendant le gel, réservation conservée pour "
            "diagnostic : " + "; ".join(ecarts))

    # -- portes -------------------------------------------------------
    def confirmer_gel(self) -> Manifeste:
        """Manifeste B : délai minimal écoulé et B identique à A, ou refus."""
        data = self._proprietaire()
        if data.get("etat") != "reserve":
            raise GelRefuse("manifeste-B",
                            f"état interne {data.get('etat')!r} != 'reserve'")
        self._exiger_non_expiree(data, "manifeste-B")
        a = self._relire_manifeste("A")
        ecoule = self.horloge() - a.pris_a
        if ecoule < self.delai_min_ab:
            raise GelRefuse(
                "manifeste-B",
                f"délai A->B trop court : {ecoule:.1f}s < "
                f"{self.delai_min_ab:.1f}s (gel non prouvé stable)")
        b = self._poser_manifeste("B")
        ecarts = a.diff(b)
        if ecarts:
            self._refuser_arbre_change("manifeste-B", ecarts)
        self._maj_proprietaire(etat="confirme")
        self._journal("GEL CONFIRME A==B ligne a ligne")
        return b

    def autoriser_ecriture(self, jeton: str, chemin_relatif: str) -> None:
        """Porte consultative avant chaque écriture simulée dans les zones."""
        data = self._exiger_jeton(jeton, "ecriture")
        self._exiger_non_expiree(data, "ecriture")
        if data.get("etat") != "confirme":
            raise GelRefuse("ecriture",
                            "gel non confirmé (manifeste B) : écriture refusée")
        p = PurePosixPath(chemin_relatif)
        if p.is_absolute() or ".." in p.parts or not any(
                str(p) == z or str(p).startswith(z + "/") for z in self.zones):
            raise GelRefuse("ecriture",
                            f"chemin hors zones gelées: {chemin_relatif!r}")

    def verifier_inchange(self) -> Manifeste:
        """Checkpoint : re-scan comparé au dernier manifeste posé (B ou C)."""
        data = self._proprietaire()
        etiquette = "C" if data.get("etat") == "travail_fait" else "B"
        reference = self._relire_manifeste(etiquette)
        scan = scanner_arbre(self.racine, self.zones, "scan", self.horloge())
        ecarts = reference.diff(scan)
        if ecarts:
            self._refuser_arbre_change("checkpoint", ecarts)
        self._journal(f"CHECKPOINT inchange vs manifeste {etiquette} "
                      f"hash_arbre={scan.hash_arbre}")
        return scan

    def poser_manifeste_c(self, changements_attendus: frozenset[str]) -> Manifeste:
        """Manifeste C après travail : seuls les chemins attendus ont bougé."""
        data = self._proprietaire()
        if data.get("etat") != "confirme":
            raise GelRefuse("manifeste-C",
                            f"état interne {data.get('etat')!r} != 'confirme'")
        self._exiger_non_expiree(data, "manifeste-C")
        b = self._relire_manifeste("B")
        c = self._poser_manifeste("C")
        avant = {e.chemin: e for e in b.entrees}
        apres = {e.chemin: e for e in c.entrees}
        changes = {ch for ch in set(avant) | set(apres)
                   if avant.get(ch) != apres.get(ch)}
        inattendus_chemins = changes - set(changements_attendus)
        inattendus = tuple(
            e for e in b.diff(c)
            if any(e in (f"ajout: {ch}", f"suppression: {ch}",
                         f"contenu modifie: {ch}")
                   or e.startswith(f"mode modifie: {ch} ")
                   for ch in inattendus_chemins))
        if inattendus:
            self._refuser_arbre_change("manifeste-C", inattendus)
        self._maj_proprietaire(etat="travail_fait")
        self._journal(f"MANIFESTE C conforme, changements attendus="
                      f"{sorted(changements_attendus)}")
        return c

    def poser_manifeste_d(self) -> Manifeste:
        """Manifeste D final : identique à C ligne à ligne, ou refus."""
        data = self._proprietaire()
        if data.get("etat") != "travail_fait":
            raise GelRefuse("manifeste-D",
                            f"état interne {data.get('etat')!r} != 'travail_fait'")
        self._exiger_non_expiree(data, "manifeste-D")
        c = self._relire_manifeste("C")
        d = self._poser_manifeste("D")
        ecarts = c.diff(d)
        if ecarts:
            self._refuser_arbre_change("manifeste-D", ecarts)
        self._maj_proprietaire(etat="pret_a_liberer")
        self._journal("MANIFESTE D == C ligne a ligne")
        return d

    def prolonger(self, jeton: str, duree_secondes: float) -> float:
        """Heartbeat avant expiration uniquement ; après : jamais auto."""
        if not (DUREE_MIN <= duree_secondes <= DUREE_MAX):
            raise GelRefuse("prolongation",
                            f"durée hors bornes [{DUREE_MIN}, {DUREE_MAX}]")
        data = self._exiger_jeton(jeton, "prolongation")
        self._exiger_non_expiree(data, "prolongation")
        nouvel = self.horloge() + duree_secondes
        self._maj_proprietaire(expire_a=nouvel)
        self._journal(f"PROLONGATION expire_a={_iso(nouvel)}")
        return nouvel

    # -- libération ---------------------------------------------------
    def _archiver_et_liberer(self, liberation: dict) -> Path:
        """Écrit la libération, renomme le dossier en preuves (exclusif).

        Les manifestes A–D et le journal survivent à la libération ;
        la place ``.gel-reservation`` redevient libre pour une prise
        ultérieure explicite. Collision de preuves : refus, rien ne bouge.
        """
        suffixe = liberation["jeton_sha256"][:8] + "-" + \
            datetime.fromtimestamp(self.horloge(), timezone.utc) \
            .strftime("%Y%m%d%H%M%S")
        preuves = self.racine / (PREFIXE_PREUVES + suffixe)
        if os.path.lexists(preuves):
            raise GelRefuse("liberation",
                            f"preuves déjà présentes, refus: {preuves.name}")
        try:
            _ecrire_exclusif(self.dossier / "liberation.json",
                         json.dumps(liberation, ensure_ascii=False, indent=1,
                                    sort_keys=True).encode("utf-8"),
                             "liberation")
        except FileExistsError:
            raise GelRefuse("liberation",
                            "libération déjà en cours/faite par un autre "
                            "acteur : refus, rien n'a été déplacé") from None
        self._journal(f"LIBERATION {liberation['type']} "
                      f"par={liberation['par']} preuves={preuves.name}")
        os.rename(self.dossier, preuves)
        _fsync_dir(self.racine)
        return preuves

    def liberer_succes(self, jeton: str) -> Path:
        data = self._exiger_jeton(jeton, "liberation")
        self._exiger_non_expiree(data, "liberation")
        if data.get("etat") != "pret_a_liberer":
            raise GelRefuse("liberation",
                            "succès exige les manifestes A-D complets "
                            f"(état {data.get('etat')!r})")
        # Re-vérification finale au moment même de libérer : C == D
        # persistés ET arbre actuel == D (rien n'a bougé depuis D).
        c = self._relire_manifeste("C")
        d = self._relire_manifeste("D")
        if c.diff(d):
            self._refuser_arbre_change("liberation", c.diff(d))
        scan = scanner_arbre(self.racine, self.zones, "scan", self.horloge())
        if d.diff(scan):
            self._refuser_arbre_change("liberation", d.diff(scan))
        return self._archiver_et_liberer({
            "type": "succes", "par": self.executeur,
            "jeton_sha256": data["jeton_sha256"],
            "libere_a": _iso(self.horloge()),
            "hash_arbre_final": d.hash_arbre})

    def liberer_abandon(self, jeton: str, motif: str) -> Path:
        if not (motif or "").strip():
            raise GelRefuse("liberation", "motif d'abandon obligatoire")
        data = self._exiger_jeton(jeton, "liberation")
        self._exiger_non_expiree(data, "liberation")
        return self._archiver_et_liberer({
            "type": "abandon", "par": self.executeur, "motif": motif,
            "jeton_sha256": data["jeton_sha256"],
            "libere_a": _iso(self.horloge()),
            "etat_interne": data.get("etat")})


def reserver(racine: Path, executeur: str, zones: tuple[str, ...],
             duree_secondes: float,
             delai_min_ab: float = DELAI_MIN_AB_DEFAUT,
             horloge: Callable[[], float] = time.time) -> ReservationGel:
    """Prise atomique (mkdir exclusif) + manifeste A.

    Si le dossier existe déjà — active, expirée ou incomplète — refus
    nommé décrivant l'occupant ; **jamais** de reprise, même expirée.
    """
    racine = _racine_tmp_sure(racine)
    if not (executeur or "").strip():
        raise GelRefuse("reservation", "exécutant nommé obligatoire")
    if not (DUREE_MIN <= duree_secondes <= DUREE_MAX):
        raise GelRefuse("reservation",
                        f"durée hors bornes [{DUREE_MIN}, {DUREE_MAX}]")
    if delai_min_ab < 0 or delai_min_ab >= duree_secondes:
        raise GelRefuse("reservation",
                        "délai A->B doit être < durée de réservation")
    zones = _valider_zones(racine, zones)
    # Pré-scan avant la prise : un arbre déjà invalide (symlink, type
    # spécial) refuse sans créer d'orpheline. Le manifeste A, posé après
    # le mkdir, reste seul autoritaire pour le gel.
    scanner_arbre(racine, zones, "scan", horloge())
    dossier = racine / DOSSIER_RESERVATION
    try:
        os.mkdir(dossier, 0o700)          # prise atomique : un seul gagnant
    except FileExistsError:
        occupant = etat(racine, horloge())
        raise GelRefuse(
            "reservation",
            f"déjà réservé ({occupant.statut}"
            + (f", par {occupant.executeur}" if occupant.executeur else "")
            + (f", expire {_iso(occupant.expire_a)}" if occupant.expire_a else "")
            + ") — aucune reprise automatique, même expirée") from None
    _fsync_dir(racine)
    jeton = secrets.token_hex(32)
    reservation = ReservationGel(racine, executeur, zones, delai_min_ab,
                                 horloge, _jeton=jeton)
    maintenant = horloge()
    proprietaire = {
        "executeur": executeur,
        "zones": list(zones),
        "cree_a": _iso(maintenant),
        "expire_a": maintenant + duree_secondes,
        "jeton_sha256": _sha256_octets(jeton.encode("utf-8")),
        "etat": "reserve",
    }
    try:
        _ecrire_exclusif(dossier / "proprietaire.json",
                         json.dumps(proprietaire, ensure_ascii=False, indent=1,
                                    sort_keys=True).encode("utf-8"),
                         "reservation")
        _ecrire_exclusif(dossier / "journal.log", b"", "reservation")
        reservation._journal(
            f"RESERVATION par={executeur} zones={list(zones)} "
            f"expire_a={_iso(proprietaire['expire_a'])} "
            f"jeton_sha256={proprietaire['jeton_sha256'][:8]}...")
        reservation.manifeste_a = reservation._poser_manifeste("A")
    except BaseException:
        # Pas de nettoyage automatique : un dossier partiel est une
        # orpheline incomplète, traitée par décision du coordinateur.
        raise
    return reservation


def liberer_orpheline(racine: Path, coordinateur: str, motif: str,
                      confirmation: str,
                      horloge: Callable[[], float] = time.time,
                      grace_incomplete_secondes: float =
                      GRACE_ORPHELINE_INCOMPLETE_DEFAUT) -> Path:
    """Seule sortie d'une orpheline : décision humaine explicite et nommée.

    Exige coordinateur + motif + phrase exacte. Refuse une réservation
    encore active, et une incomplète trop jeune (course possible avec
    un gagnant en train d'écrire son propriétaire). Archive les preuves
    comme une libération normale ; ne relance aucun gel par elle-même.
    """
    racine = _racine_tmp_sure(racine)
    if not (coordinateur or "").strip() or not (motif or "").strip():
        raise GelRefuse("orpheline", "coordinateur et motif obligatoires")
    if confirmation != PHRASE_LIBERATION_ORPHELINE:
        raise GelRefuse("orpheline",
                        "phrase de confirmation exacte requise : "
                        f"{PHRASE_LIBERATION_ORPHELINE!r}")
    maintenant = horloge()
    courant = etat(racine, maintenant)
    if courant.statut == "libre":
        raise GelRefuse("orpheline", "aucune réservation à libérer")
    if courant.statut == "active":
        raise GelRefuse("orpheline",
                        f"réservation encore active (par {courant.executeur}, "
                        f"expire {_iso(courant.expire_a)}) : libération "
                        "d'orpheline refusée")
    dossier = racine / DOSSIER_RESERVATION
    st = os.lstat(dossier)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise GelRefuse("orpheline",
                        "chemin de réservation non-dossier/symlink : "
                        "inspection manuelle requise, aucun geste")
    if courant.statut == "incomplete_orpheline":
        age = maintenant - os.lstat(dossier).st_mtime
        if age < grace_incomplete_secondes:
            raise GelRefuse(
                "orpheline",
                f"incomplète âgée de {age:.0f}s < grâce "
                f"{grace_incomplete_secondes:.0f}s : un gagnant peut encore "
                "écrire son propriétaire, refus")
    data = _lire_proprietaire(dossier) or {}
    # Réutilise l'archivage, sans jeton : la décision remplace le jeton.
    pseudo = ReservationGel(racine, coordinateur, tuple(data.get("zones", ())),
                            0.0, horloge)
    if not (dossier / "journal.log").exists():
        _ecrire_exclusif(dossier / "journal.log", b"", "orpheline")
    return pseudo._archiver_et_liberer({
        "type": "liberation_orpheline_coordinateur",
        "par": coordinateur, "motif": motif,
        "statut_avant": courant.statut,
        "executeur_avant": data.get("executeur"),
        "jeton_sha256": data.get("jeton_sha256", "incomplet"),
        "libere_a": _iso(maintenant)})
