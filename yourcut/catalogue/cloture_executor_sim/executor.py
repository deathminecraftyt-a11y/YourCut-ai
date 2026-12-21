"""Prototype exécuteur clôture managers — dry-run shell sûr, tmp seulement.

Corrige en code (simulation /tmp uniquement, aucun geste réel dépôt) les
failles de ``docs/catalogue/qa-plan-corrections-qa-cloture.md`` :

- P1-S1 : ``plan.renommages == ()`` (tuple), jamais ``== []``.
- P1-S2 : assertions *programmées* des hash avant toute mutation
  (G4 : hash queue asserté avant ``mkdir`` ; sauvegarde : compte
  asserté ; rollback : hash fautive asserté/consigné avant restauration).
  Aucun ``sha256sum`` d'affichage seul dans le shell généré.
- P1-S3 : copies avant-G6, restauration tests/index/rapport et
  extraction tar d'essai sont codés, pas en prose ; intention de
  rollback + état cible journalisés *avant* l'étape 1 ; rapport
  préexistant refusé en G0 (tranché : interdit, pas d'écrasement) ;
  tar validé membre par membre avant extraction (anti-traversée,
  anti-symlink/hardlink/device), extraction manuelle O_EXCL sans
  owner/permissions de l'archive, suppression bornée vérifiée.
- P2-S1 : chemin manifeste sans défaut (placeholder refusé, motif
  ``.cache/cloture-managers-*.json`` asserté), fichier régulier
  non-symlink exigé partout (``lstat``), y compris renommage inverse.
- P2-S2 : ``fchmod`` avant ``fsync`` ; mode relu juste avant écriture
  et mode mesuré restauré (pas 0o660 figé). Propriétaire/ACL/xattrs
  non préservés par ``os.replace`` : dit, pas caché.
- P2-S4 : réservation atomique simulée (``mkdir`` exclusif = prise
  atomique, jeton propriétaire, aucune reprise d'orpheline sans jeton).
- P2-S5 : un seul horodatage (jour dérivé de l'horodatage), collision
  testée en ``lexists`` (symlink cassé vu), rollback reprenable si
  ``queue.json`` déjà absent, refus si c'est un dossier avant tout mv.

Garde dure : toute racine hors du répertoire temporaire système est
refusée. Ce module ne peut donc pas toucher le dépôt réel.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

NON_PADDES = (18, 22, 43, 44, 45, 51, 55, 63, 86, 87,
              88, 89, 90, 91, 92, 93, 95, 97, 98, 99)
_RE_SHA = re.compile(r"[0-9a-f]{64}\Z")
_RE_HORODATAGE = re.compile(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})-CET\Z")
_RE_MANIFESTE = re.compile(r"cloture-managers-[A-Za-z0-9_.-]+\.json\Z")


class ClotureRefusee(Exception):
    def __init__(self, porte: str, message: str):
        super().__init__(f"[{porte}] {message}")
        self.porte = porte


def sha256_octets(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _racine_tmp_sure(racine: Path) -> Path:
    racine = Path(racine)
    if racine.is_symlink():
        raise ClotureRefusee("G0", f"racine symlink refusée: {racine}")
    resolue = racine.resolve()
    tmp = Path(tempfile.gettempdir()).resolve()
    if resolue != tmp and tmp not in resolue.parents:
        raise ClotureRefusee(
            "G0", f"simulation tmp seulement, racine hors {tmp}: {resolue}")
    if not resolue.is_dir():
        raise ClotureRefusee("G0", f"racine absente/non dossier: {resolue}")
    return resolue


def _dans_racine(racine: Path, chemin: Path, porte: str) -> Path:
    p = Path(chemin)
    if not p.is_absolute():
        p = racine / p
    # Pas de resolve() sur le dernier composant (symlink cassé doit
    # rester visible) : on résout le parent et on contrôle le nom.
    parent = p.parent.resolve()
    if parent != racine and racine not in parent.parents:
        raise ClotureRefusee(porte, f"chemin hors racine tmp: {p}")
    if p.name in ("", ".", ".."):
        raise ClotureRefusee(porte, f"nom invalide: {p}")
    return parent / p.name


def _exiger_regulier_non_symlink(p: Path, porte: str) -> os.stat_result:
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        raise ClotureRefusee(porte, f"absent: {p}") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise ClotureRefusee(porte, f"pas un fichier régulier non-symlink: {p}")
    return st


def _fsync_dir(p: Path) -> None:
    fd = os.open(p, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _ecrire_exclusif(p: Path, contenu: bytes, porte: str, mode: int = 0o600) -> None:
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenu)
            f.flush()
            os.fchmod(f.fileno(), mode)   # P2-S2 : fchmod AVANT fsync
            os.fsync(f.fileno())
    except BaseException:
        if os.path.lexists(p):
            os.unlink(p)
        raise
    _fsync_dir(p.parent)


def _ecrire_atomique(cible: Path, contenu: bytes, porte: str) -> None:
    """Temporaire même dossier, fchmod avant fsync, replace, fsync dossier.

    Mode relu juste avant écriture (P2-S2). Propriétaire/ACL/xattrs du
    temporaire remplacent ceux de la cible : non préservés, assumé.
    """
    st = _exiger_regulier_non_symlink(cible, porte)
    mode_avant = stat.S_IMODE(st.st_mode)
    fd, tmp = tempfile.mkstemp(dir=cible.parent, prefix=cible.name + ".",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenu)
            f.flush()
            os.fchmod(f.fileno(), mode_avant)
            os.fsync(f.fileno())
        os.replace(tmp, cible)
        _fsync_dir(cible.parent)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def _assert_hash(p: Path, attendu: str, porte: str, quoi: str) -> str:
    """Assertion programmée (P1-S2) : lève, n'affiche pas pour l'humain."""
    if not _RE_SHA.fullmatch(attendu or ""):
        raise ClotureRefusee(porte, f"hash attendu non rempli pour {quoi}")
    _exiger_regulier_non_symlink(p, porte)
    reel = sha256_octets(p.read_bytes())
    if reel != attendu:
        raise ClotureRefusee(
            porte, f"{quoi}: hash {reel} != attendu {attendu} — arrêt avant mutation")
    return reel


class Journal:
    """Journal append-only dans la racine tmp, fsync à chaque entrée."""

    def __init__(self, racine: Path):
        self.chemin = racine / "journal-cloture.log"
        if os.path.lexists(self.chemin):
            _exiger_regulier_non_symlink(self.chemin, "G0")
        else:
            _ecrire_exclusif(self.chemin, b"", "G0")

    def consigner(self, entree: str) -> None:
        fd = os.open(self.chemin, os.O_WRONLY | os.O_APPEND)
        try:
            os.write(fd, (entree.rstrip("\n") + "\n").encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)

    def lire(self) -> str:
        return self.chemin.read_text(encoding="utf-8")


# ---------------------------------------------------------------- réservation
@dataclass
class Reservation:
    racine: Path
    dossier: Path
    jeton: str

    def liberer(self, journal: Journal, etat_final: str) -> None:
        proprietaire = self.dossier / "proprietaire.json"
        _exiger_regulier_non_symlink(proprietaire, "liberation")
        data = json.loads(proprietaire.read_text(encoding="utf-8"))
        if data.get("jeton") != self.jeton:
            raise ClotureRefusee("liberation", "jeton différent : réservation d'autrui")
        journal.consigner(f"LIBERATION etat_final={etat_final} jeton={self.jeton}")
        os.unlink(proprietaire)
        os.rmdir(self.dossier)
        _fsync_dir(self.dossier.parent)


def reserver_atomique(racine: Path, journal: Journal, executeur: str,
                      zones: tuple[str, ...]) -> Reservation:
    """Prise atomique simulée : mkdir exclusif, un seul gagnant (P2-S4).

    Une réservation orpheline n'est jamais reprise automatiquement :
    mkdir échoue, arrêt nommé (expiration/reprise = décision coordonnée).
    """
    racine = _racine_tmp_sure(racine)
    dossier = racine / ".cache" / "cloture-managers-reservation"
    dossier.parent.mkdir(exist_ok=True)
    jeton = sha256_octets(os.urandom(32))[:16]
    try:
        os.mkdir(dossier)  # atomique : FileExistsError si déjà réservé
    except FileExistsError:
        raise ClotureRefusee(
            "G0", "zones déjà réservées (ou orpheline) : arrêt, pas de reprise auto") from None
    _ecrire_exclusif(dossier / "proprietaire.json", json.dumps(
        {"executeur": executeur, "jeton": jeton, "zones": list(zones)},
        ensure_ascii=False, indent=1).encode("utf-8"), "G0")
    _fsync_dir(dossier.parent)
    journal.consigner(f"RESERVATION executeur={executeur} jeton={jeton} zones={','.join(zones)}")
    return Reservation(racine, dossier, jeton)


# --------------------------------------------------------------------- tar sûr
def valider_membres_tar(membres: list[tarfile.TarInfo], prefixe: str) -> None:
    """Anti-traversée/symlink (P1-S3) : tout valider AVANT extraction."""
    vus: set[str] = set()
    for m in membres:
        nom = m.name
        if m.issym() or m.islnk():
            raise ClotureRefusee("G0-tar", f"lien refusé: {nom!r} -> {m.linkname!r}")
        if not (m.isfile() or m.isdir()):
            raise ClotureRefusee("G0-tar", f"type refusé (device/fifo/…): {nom!r}")
        if nom.startswith("/") or "\\" in nom:
            raise ClotureRefusee("G0-tar", f"chemin absolu/antislash refusé: {nom!r}")
        parties = [p for p in nom.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parties):
            raise ClotureRefusee("G0-tar", f"traversée .. refusée: {nom!r}")
        if not parties or parties[0] != prefixe:
            raise ClotureRefusee("G0-tar", f"hors préfixe {prefixe!r}: {nom!r}")
        normalise = "/".join(parties)
        if normalise in vus:
            raise ClotureRefusee("G0-tar", f"membre dupliqué: {nom!r}")
        vus.add(normalise)


def extraire_tar_sur(archive: Path, destination: Path, prefixe: str,
                     sha_archive_attendu: str) -> list[str]:
    """Hash asserté, membres validés, extraction manuelle O_EXCL.

    Ni owner ni permissions de l'archive (--no-same-owner/permissions
    équivalent) : modes forcés 0o700/0o600. Destination exclusive.
    """
    _assert_hash(archive, sha_archive_attendu, "G0-tar", "archive sauvegarde")
    if os.path.lexists(destination):
        raise ClotureRefusee("G0-tar", f"destination déjà présente (lexists): {destination}")
    os.mkdir(destination, 0o700)
    extraits: list[str] = []
    try:
        with tarfile.open(archive, "r:*") as tf:
            membres = tf.getmembers()
            valider_membres_tar(membres, prefixe)
            for m in membres:
                parties = [p for p in m.name.split("/") if p not in ("", ".")]
                cible = destination.joinpath(*parties)
                if m.isdir():
                    cible.mkdir(parents=True, exist_ok=True)
                    if cible.is_symlink():
                        raise ClotureRefusee("G0-tar", f"dossier symlink: {cible}")
                    continue
                cible.parent.mkdir(parents=True, exist_ok=True)
                if cible.parent.is_symlink() or os.path.lexists(cible):
                    raise ClotureRefusee("G0-tar", f"cible suspecte/présente: {cible}")
                src = tf.extractfile(m)
                if src is None:
                    raise ClotureRefusee("G0-tar", f"membre illisible: {m.name!r}")
                _ecrire_exclusif(cible, src.read(), "G0-tar", mode=0o600)
                extraits.append("/".join(parties))
    except BaseException:
        supprimer_essai_borne(destination)
        raise
    return sorted(extraits)


def supprimer_essai_borne(destination: Path) -> None:
    """Suppression récursive bornée : tmp, non-symlink, aucun symlink dedans."""
    destination = Path(destination)
    if destination.is_symlink() or not destination.is_dir():
        raise ClotureRefusee("G0-tar", f"suppression refusée (symlink/non dossier): {destination}")
    tmp = Path(tempfile.gettempdir()).resolve()
    if tmp not in destination.resolve().parents:
        raise ClotureRefusee("G0-tar", f"suppression hors tmp refusée: {destination}")
    for p in sorted(destination.rglob("*"), reverse=True):
        if p.is_symlink():
            raise ClotureRefusee("G0-tar", f"symlink dans l'essai, suppression arrêtée: {p}")
        if p.is_dir():
            p.rmdir()
        else:
            p.unlink()
    destination.rmdir()


# ------------------------------------------------------------------ tuple (P1-S1)
@dataclass(frozen=True)
class PlanSimule:
    renommages: tuple[tuple[str, str], ...]  # tuple, comme PlanRenommage réel
    inchanges: tuple[str, ...]


def plan_depuis_noms(noms: list[str]) -> PlanSimule:
    renommages, inchanges = [], []
    for nom in sorted(noms):
        m = re.fullmatch(r"agent-(\d+)\.json", nom)
        if not m:
            raise ClotureRefusee("G1", f"parasite dans agents/: {nom!r}")
        canonique = f"agent-{int(m.group(1)):03d}.json"
        if nom == canonique:
            inchanges.append(nom)
        else:
            renommages.append((nom, canonique))
    return PlanSimule(tuple(renommages), tuple(inchanges))


def assert_canonique(plan: PlanSimule, total_attendu: int) -> None:
    """Édition exacte post-clôture (P1-S1) : == () , jamais == []."""
    if not isinstance(plan.renommages, tuple):
        raise ClotureRefusee("G6", f"renommages pas un tuple: {type(plan.renommages)}")
    if plan.renommages != ():
        raise ClotureRefusee("G6", f"renommages restants: {plan.renommages!r}")
    if len(plan.inchanges) != total_attendu:
        raise ClotureRefusee("G6", f"inchangés {len(plan.inchanges)} != {total_attendu}")


# ------------------------------------------------------------------- fixture tmp
@dataclass
class Fixture:
    racine: Path
    agents: Path
    queue: Path
    slices: Path
    matrice: Path
    index: Path
    tests: tuple[Path, ...]
    queue_perimee: bytes
    queue_nouvelle: bytes
    hashes_avant: dict[str, str]


def creer_fixture_tmp(racine: Path, total: int = 150,
                      non_paddes: tuple[int, ...] = NON_PADDES) -> Fixture:
    """Arbre synthétique pleine taille, dans tmp uniquement."""
    racine = _racine_tmp_sure(racine)
    cat = racine / "docs" / "catalogue"
    agents = cat / "agents"
    (cat / "managers").mkdir(parents=True)
    agents.mkdir()
    (racine / ".cache").mkdir(exist_ok=True)
    hashes: dict[str, str] = {}
    for n in range(1, total + 1):
        nom = f"agent-{n}.json" if n in non_paddes else f"agent-{n:03d}.json"
        contenu = json.dumps({"agent": n, "ids": [f"id-{n}"]},
                             ensure_ascii=False).encode("utf-8") + b"\n"
        _ecrire_exclusif(agents / nom, contenu, "fixture", mode=0o644)
        hashes[nom] = sha256_octets(contenu)
    queue_perimee = json.dumps(
        {"agents_done": 88, "agents_missing": 62, "agents_invalid": 0},
        ensure_ascii=False, indent=1).encode("utf-8")
    queue_nouvelle = json.dumps(
        {"agents_done": total, "agents_missing": 0, "agents_invalid": 0},
        ensure_ascii=False, indent=1).encode("utf-8")
    queue = cat / "managers" / "queue.json"
    _ecrire_exclusif(queue, queue_perimee, "fixture", mode=0o660)
    slices = cat / "slices-150.json"
    _ecrire_exclusif(slices, b'{"slices": []}\n', "fixture", mode=0o644)
    matrice = cat / "MATRICE-1320.md"
    _ecrire_exclusif(matrice, "# matrice simulée\n".encode("utf-8"), "fixture", mode=0o644)
    index = cat / "INDEX.md"
    _ecrire_exclusif(index, "# index simulé\n".encode("utf-8"), "fixture", mode=0o644)
    tests = []
    for nom in ("test_renommage.py", "test_queue.py", "test_validateur.py"):
        p = racine / nom
        _ecrire_exclusif(p, f"# {nom} avant G6\n".encode("utf-8"), "fixture", mode=0o644)
        tests.append(p)
    return Fixture(racine, agents, queue, slices, matrice, index,
                   tuple(tests), queue_perimee, queue_nouvelle, hashes)


# ------------------------------------------------------------------- exécuteur
@dataclass
class Resultat:
    etapes: list[str] = field(default_factory=list)
    manifeste: Path | None = None
    manifeste_sha256: str = ""
    archive_queue: Path | None = None
    sauvegarde: Path | None = None
    sauvegarde_sha256: str = ""
    copies_avant_g6: Path | None = None
    rapport: Path | None = None
    journal: Journal | None = None


class ExecuteurSimule:
    """Portes G0–G6 + rollback, mutations limitées à la racine tmp."""

    def __init__(self, fx: Fixture, horodatage: str):
        m = _RE_HORODATAGE.fullmatch(horodatage or "")
        if not m or int(m.group(4)) > 23 or int(m.group(5)) > 59 or int(m.group(6)) > 59:
            raise ClotureRefusee("G0", f"horodatage invalide: {horodatage!r}")
        self.fx = fx
        self.racine = _racine_tmp_sure(fx.racine)
        self.horodatage = horodatage
        self.jour = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"  # dérivé, 1 seul appel date (P2-S5)
        self.journal = Journal(self.racine)
        self.res = Resultat(journal=self.journal)
        self.reservation: Reservation | None = None
        self.manifeste_data: dict = {}

    # -- inventaire gardé
    def _inventaire(self, porte: str) -> dict[str, str]:
        entrees = sorted(self.fx.agents.iterdir())
        for p in entrees:
            _exiger_regulier_non_symlink(p, porte)
        return {p.name: sha256_octets(p.read_bytes()) for p in entrees}

    def g0_reserver_et_sauvegarder(self, rapport: Path) -> None:
        rapport = _dans_racine(self.racine, rapport, "G0")
        if os.path.lexists(rapport):  # tranché P1-S3 : préexistant interdit
            raise ClotureRefusee("G0", f"rapport préexistant refusé (lexists): {rapport}")
        cat_pre = self.fx.agents.parent
        for p in sorted(cat_pre.rglob("*")):  # refus avant réservation
            if p.is_symlink():
                raise ClotureRefusee("G0", f"symlink dans l'arbre: {p}")
        self.reservation = reserver_atomique(
            self.racine, self.journal, "executeur-simule",
            ("agents/", "managers/", "slices", "matrice", "INDEX", "tests"))
        # Sauvegarde tar + restauration d'essai prouvée en G0 (P1-S3).
        sauvegarde = self.racine / ".cache" / f"sauvegarde-catalogue-cloture-{self.horodatage}.tar"
        if os.path.lexists(sauvegarde):
            raise ClotureRefusee("G0", f"sauvegarde déjà présente: {sauvegarde}")
        cat = self.fx.agents.parent
        with tarfile.open(sauvegarde, "x") as tf:
            for p in sorted(cat.rglob("*")):
                if p.is_symlink():
                    raise ClotureRefusee("G0", f"symlink dans l'arbre à sauvegarder: {p}")
                tf.add(p, arcname="catalogue/" + str(p.relative_to(cat)),
                       recursive=False)
        sha = sha256_octets(sauvegarde.read_bytes())
        self.res.sauvegarde, self.res.sauvegarde_sha256 = sauvegarde, sha
        self.journal.consigner(f"G0 sauvegarde={sauvegarde.name} sha256={sha}")
        essai = self.racine / ".cache" / f"restauration-essai-{self.horodatage}"
        extraits = extraire_tar_sur(sauvegarde, essai, "catalogue", sha)
        # Compte asserté programmé (ex grep -c affiché, P1-S2) :
        nb_agents = sum(1 for e in extraits if e.startswith("catalogue/agents/"))
        if nb_agents != len(self.fx.hashes_avant):
            raise ClotureRefusee("G0", f"essai: {nb_agents} agents != {len(self.fx.hashes_avant)}")
        for nom, h in self.fx.hashes_avant.items():
            _assert_hash(essai / "catalogue" / "agents" / nom, h, "G0", f"essai {nom}")
        self.journal.consigner(f"G0 restauration-essai prouvee agents={nb_agents}")
        supprimer_essai_borne(essai)
        self.res.etapes.append("G0")

    def g1_manifeste(self, chemin_manifeste: Path) -> None:
        # P2-S1 : aucun défaut, placeholder/motif assertés.
        if "<" in str(chemin_manifeste) or not _RE_MANIFESTE.fullmatch(Path(chemin_manifeste).name):
            raise ClotureRefusee("G1", f"chemin manifeste non rempli/motif invalide: {chemin_manifeste}")
        chemin = _dans_racine(self.racine, chemin_manifeste, "G1")
        if chemin.parent.name != ".cache":
            raise ClotureRefusee("G1", "manifeste hors .cache refusé")
        hashes = self._inventaire("G1")
        plan = plan_depuis_noms(list(hashes))
        renommages = [{"source": s, "cible": c,
                       "numero": int(re.fullmatch(r"agent-(\d+)\.json", s).group(1)),
                       "sha256": hashes[s]} for s, c in plan.renommages]
        apres = {c: hashes[s] for s, c in plan.renommages}
        apres.update({n: hashes[n] for n in plan.inchanges})
        self.manifeste_data = {
            "hashes_avant": dict(sorted(hashes.items())),
            "hashes_apres_attendus": dict(sorted(apres.items())),
            "renommages": renommages,
            "queue_avant_sha256": sha256_octets(self.fx.queue_perimee),
            "slices_sha256": sha256_octets(self.fx.slices.read_bytes()),
            "matrice_sha256": sha256_octets(self.fx.matrice.read_bytes()),
        }
        brut = json.dumps(self.manifeste_data, ensure_ascii=False, indent=1,
                          sort_keys=True).encode("utf-8")
        _ecrire_exclusif(chemin, brut, "G1")
        self.res.manifeste = chemin
        self.res.manifeste_sha256 = sha256_octets(brut)
        self.journal.consigner(
            f"G1 manifeste={chemin.relative_to(self.racine)} sha256={self.res.manifeste_sha256} "
            f"renommages={len(renommages)} inchanges={len(plan.inchanges)}")
        self.res.etapes.append("G1")

    def _charger_manifeste_ancre(self, porte: str) -> dict:
        assert self.res.manifeste is not None
        _assert_hash(self.res.manifeste, self.res.manifeste_sha256, porte, "manifeste")
        return json.loads(self.res.manifeste.read_text(encoding="utf-8"))

    def _renommer_paires(self, paires: list[tuple[str, str, str]], porte: str) -> None:
        for source, cible, attendu in paires:
            src, dst = self.fx.agents / source, self.fx.agents / cible
            s, d = os.path.lexists(src), os.path.lexists(dst)
            if s and not d:
                _assert_hash(src, attendu, porte, f"source {source}")  # avant mutation
                os.link(src, dst)
                _fsync_dir(self.fx.agents)
                _assert_hash(dst, attendu, porte, f"cible {cible}")
                os.unlink(src)
                _fsync_dir(self.fx.agents)
            elif d and not s:
                _assert_hash(dst, attendu, porte, f"déjà fait {cible}")  # reprise
            elif s and d:
                _exiger_regulier_non_symlink(src, porte)
                _exiger_regulier_non_symlink(dst, porte)
                if os.lstat(src).st_ino != os.lstat(dst).st_ino:
                    raise ClotureRefusee(porte, f"deux noms, inodes différents: {source}/{cible}")
                _assert_hash(src, attendu, porte, source)
                os.unlink(src)
                _fsync_dir(self.fx.agents)
            else:
                raise ClotureRefusee(porte, f"paire absente des deux côtés: {source}/{cible}")

    def g2_renommer(self) -> None:
        m = self._charger_manifeste_ancre("G2")
        self._renommer_paires(
            [(r["source"], r["cible"], r["sha256"]) for r in m["renommages"]], "G2")
        if self._inventaire("G2") != m["hashes_apres_attendus"]:
            raise ClotureRefusee("G2", "inventaire après != manifeste")
        self.journal.consigner("G2 renommages faits, inventaire=manifeste")
        self.res.etapes.append("G2")

    def g3_verifier(self) -> None:
        m = self._charger_manifeste_ancre("G3")
        if self._inventaire("G3") != m["hashes_apres_attendus"]:
            raise ClotureRefusee("G3", "hash après != manifeste")
        for p in sorted(self.fx.agents.iterdir()):
            try:
                p.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                raise ClotureRefusee("G3", f"rapport non-UTF-8: {p.name}") from None
        self.res.etapes.append("G3")

    def g4_archiver_queue(self) -> Path:
        m = self._charger_manifeste_ancre("G4")
        # P1-S2 : assertion programmée AVANT mkdir — un refus ne mute rien.
        _assert_hash(self.fx.queue, m["queue_avant_sha256"], "G4", "queue périmée")
        compteurs = json.loads(self.fx.queue.read_text(encoding="utf-8"))
        if (compteurs.get("agents_done"), compteurs.get("agents_missing"),
                compteurs.get("agents_invalid")) != (88, 62, 0):
            raise ClotureRefusee("G4", f"compteurs périmés inattendus: {compteurs}")
        archive_dir = self.fx.queue.parent / "archive"
        archive = archive_dir / f"queue-{self.jour}-perimee-88-62-0-{self.horodatage}.json"
        if os.path.lexists(archive):  # lexists : symlink cassé vu (P2-S5)
            raise ClotureRefusee("G4", f"collision archive (lexists): {archive}")
        archive_dir.mkdir(exist_ok=True)
        if archive_dir.is_symlink():
            raise ClotureRefusee("G4", "dossier archive symlink refusé")
        _ecrire_exclusif(archive, self.fx.queue.read_bytes(), "G4", mode=0o660)
        _assert_hash(archive, m["queue_avant_sha256"], "G4", "archive queue")
        self.res.archive_queue = archive
        self.journal.consigner(f"G4 archive={archive.name} sha256={m['queue_avant_sha256']}")
        self.res.etapes.append("G4")
        return archive

    def g5_regenerer_queue(self) -> None:
        m = self._charger_manifeste_ancre("G5")
        _assert_hash(self.fx.queue, m["queue_avant_sha256"], "G5", "queue en place")
        if self._inventaire("G5") != m["hashes_apres_attendus"]:  # re-hash complet
            raise ClotureRefusee("G5", "contenu bougé depuis G3 : rien d'écrit")
        _assert_hash(self.fx.slices, m["slices_sha256"], "G5", "slices")
        _assert_hash(self.fx.matrice, m["matrice_sha256"], "G5", "matrice")
        nouvelle = json.loads(self.fx.queue_nouvelle.decode("utf-8"))
        total = len(m["hashes_apres_attendus"])
        if (nouvelle.get("agents_done"), nouvelle.get("agents_missing"),
                nouvelle.get("agents_invalid")) != (total, 0, 0):
            raise ClotureRefusee("G5", f"compteurs nouvelle queue: {nouvelle}")
        sha_nouvelle = sha256_octets(self.fx.queue_nouvelle)
        _ecrire_atomique(self.fx.queue, self.fx.queue_nouvelle, "G5")
        _assert_hash(self.fx.queue, sha_nouvelle, "G5", "queue régénérée relue")
        self.journal.consigner(f"G5 queue sha256={sha_nouvelle} compteurs={total}/0/0")
        self.res.etapes.append("G5")

    def g6_copies_editions_rapport(self, rapport: Path) -> None:
        m = self._charger_manifeste_ancre("G6")
        rapport = _dans_racine(self.racine, rapport, "G6")
        if os.path.lexists(rapport):
            raise ClotureRefusee("G6", f"rapport déjà présent, écriture exclusive refusée: {rapport}")
        # Copies avant-G6 codées (P1-S3) : dossier exclusif, hash journalisés.
        copies = self.racine / ".cache" / f"cloture-managers-avant-g6-{self.horodatage}"
        os.mkdir(copies, 0o700)
        for p in (*self.fx.tests, self.fx.index):
            _exiger_regulier_non_symlink(p, "G6")
            contenu = p.read_bytes()
            _ecrire_exclusif(copies / p.name, contenu, "G6",
                             mode=stat.S_IMODE(os.lstat(p).st_mode))
            self.journal.consigner(f"G6 copie {p.name} sha256={sha256_octets(contenu)}")
        self.res.copies_avant_g6 = copies
        # Éditions simulées + assertion tuple () exacte (P1-S1).
        for p in self.fx.tests:
            _ecrire_atomique(p, p.read_bytes() + b"# edition post-cloture: plan.renommages == ()\n", "G6")
        _ecrire_atomique(self.fx.index,
                         self.fx.index.read_bytes() + b"- cloture managers simulee\n", "G6")
        assert_canonique(plan_depuis_noms(list(self._inventaire("G6"))),
                         len(m["hashes_apres_attendus"]))
        if self._inventaire("G6") != m["hashes_apres_attendus"]:
            raise ClotureRefusee("G6", "inventaire final != manifeste")
        _ecrire_exclusif(rapport, f"# clôture simulée {self.horodatage}\n".encode("utf-8"),
                         "G6", mode=0o644)
        self.res.rapport = rapport
        self.journal.consigner("G6 copies+editions+rapport faits, renommages == () prouve")
        self.res.etapes.append("G6")

    def executer_tout(self, rapport: Path,
                      chemin_manifeste: Path | None = None) -> Resultat:
        chemin_manifeste = chemin_manifeste or (
            self.racine / ".cache" / f"cloture-managers-manifeste-{self.horodatage}.json")
        self.g0_reserver_et_sauvegarder(rapport)
        self.g1_manifeste(chemin_manifeste)
        self.g2_renommer()
        self.g3_verifier()
        self.g4_archiver_queue()
        self.g5_regenerer_queue()
        self.g6_copies_editions_rapport(rapport)
        assert self.reservation is not None
        self.reservation.liberer(self.journal, "succes_g6")
        return self.res

    # ------------------------------------------------------------- rollback
    def rollback_journalise(self, etat_cible: str = "rollback_complet") -> None:
        """Rollback codé + journalisé avant l'étape 1 (P1-S3).

        Ordre : journaliser intention/cible → préserver fautive (ou
        reprise si déjà absente) → restaurer queue atomiquement →
        restaurer tests/index (+ rapport : copie si elle existe, sinon
        renommage annulé) → inverse des renommages → hash final asserté.
        """
        m = self._charger_manifeste_ancre("rollback")
        if self.res.archive_queue is None:
            raise ClotureRefusee("rollback", "archive G4 inconnue : arrêt")
        self.journal.consigner(
            f"ROLLBACK intention etat_cible={etat_cible} avant_etape_1 horodatage={self.horodatage}")
        # 1. Préserver la fautive, reprenable (P2-S5).
        echec = self.fx.queue.parent / f"queue-echec-{self.horodatage}.json"
        if os.path.lexists(self.fx.queue):
            _exiger_regulier_non_symlink(self.fx.queue, "rollback")  # dossier refusé avant mv
            sha_fautive = sha256_octets(self.fx.queue.read_bytes())
            if os.path.lexists(echec):
                raise ClotureRefusee("rollback", f"collision fautive (lexists): {echec}")
            os.link(self.fx.queue, echec)
            _fsync_dir(self.fx.queue.parent)
            _assert_hash(echec, sha_fautive, "rollback", "queue fautive préservée")
            os.unlink(self.fx.queue)
            _fsync_dir(self.fx.queue.parent)
            self.journal.consigner(f"ROLLBACK etape1 fautive={echec.name} sha256={sha_fautive}")
        else:
            self.journal.consigner("ROLLBACK etape1 reprise: queue deja absente")
        # 2. Restaurer la périmée atomiquement, mode mesuré de l'archive.
        _assert_hash(self.res.archive_queue, m["queue_avant_sha256"],
                     "rollback", "archive G4")
        mode_archive = stat.S_IMODE(os.lstat(self.res.archive_queue).st_mode)
        _ecrire_exclusif(self.fx.queue, self.res.archive_queue.read_bytes(),
                         "rollback", mode=mode_archive)
        _assert_hash(self.fx.queue, m["queue_avant_sha256"], "rollback", "queue restaurée")
        self.journal.consigner("ROLLBACK etape2 queue perimee restauree hash conforme")
        # 3. Tests/index/rapport depuis copies avant-G6 (hash vs journal).
        if self.res.copies_avant_g6 is not None:
            journal = self.journal.lire()
            for p in (*self.fx.tests, self.fx.index):
                copie = self.res.copies_avant_g6 / p.name
                sha_copie = sha256_octets(copie.read_bytes())
                if f"G6 copie {p.name} sha256={sha_copie}" not in journal:
                    raise ClotureRefusee("rollback", f"copie {p.name} != hash journalisé")
                _ecrire_atomique(p, copie.read_bytes(), "rollback")
            self.journal.consigner("ROLLBACK etape3 tests+index restaures")
        if self.res.rapport is not None and os.path.lexists(self.res.rapport):
            copie_rapport = (self.res.copies_avant_g6 / self.res.rapport.name
                             if self.res.copies_avant_g6 else None)
            if copie_rapport is not None and copie_rapport.is_file():
                _ecrire_atomique(self.res.rapport, copie_rapport.read_bytes(), "rollback")
            else:
                annule = self.res.rapport.with_name(
                    self.res.rapport.stem + f"-annule-{self.horodatage}.md")
                if os.path.lexists(annule):
                    raise ClotureRefusee("rollback", f"collision rapport annulé: {annule}")
                os.link(self.res.rapport, annule)
                os.unlink(self.res.rapport)
                _fsync_dir(annule.parent)
            self.journal.consigner("ROLLBACK etape3 rapport annule/restaure")
        # 4. Inverse des renommages + retour exact asserté.
        self._renommer_paires(
            [(r["cible"], r["source"], r["sha256"]) for r in m["renommages"]], "rollback")
        if self._inventaire("rollback") != m["hashes_avant"]:
            raise ClotureRefusee("rollback", "retour avant non exact")
        self.journal.consigner("ROLLBACK etape4 inverse fait, hashes == hashes_avant")
        self.res.etapes.append("rollback")


def generer_shell_sur(queue_perimee_sha: str, queue_attendue_sha: str,
                      horodatage: str) -> str:
    """Shell dry-run sûr généré (non exécuté contre le dépôt).

    Chaque contrôle est une assertion programmée sous ``set -eu``
    (P1-S2) : aucun sha256sum/grep d'affichage seul, hash avant mkdir,
    lexists via ``test ! -L`` + ``test ! -e``, un seul horodatage,
    tuple ``()`` dans l'édition de test (P1-S1).
    """
    for sha in (queue_perimee_sha, queue_attendue_sha):
        if not _RE_SHA.fullmatch(sha or ""):
            raise ClotureRefusee("shell", "hash non rempli : génération refusée")
    if not _RE_HORODATAGE.fullmatch(horodatage or ""):
        raise ClotureRefusee("shell", f"horodatage invalide: {horodatage!r}")
    jour = f"{horodatage[0:4]}-{horodatage[4:6]}-{horodatage[6:8]}"
    return f"""#!/usr/bin/env bash
# Dry-run généré — assertions programmées, aucun contrôle humain seul.
set -eu
horodatage="{horodatage}"   # un seul appel date en réel ; jour dérivé
jour="{jour}"
queue="docs/catalogue/managers/queue.json"
test -f "$queue" && test ! -L "$queue"
# G4 : hash asserté AVANT mkdir (P1-S2) — différent = arrêt, rien muté
test "$(sha256sum "$queue" | cut -d' ' -f1)" = "{queue_perimee_sha}"
archive="docs/catalogue/managers/archive/queue-$jour-perimee-88-62-0-$horodatage.json"
test ! -e "$archive" && test ! -L "$archive"
mkdir -p docs/catalogue/managers/archive
cp --no-clobber "$queue" "$archive"
test "$(sha256sum "$archive" | cut -d' ' -f1)" = "{queue_perimee_sha}"
# Sauvegarde G0 : compte asserté, pas affiché
test "$(tar -tf .cache/sauvegarde.tar | grep -c '^catalogue/agents/agent-')" = "150"
# G6 édition exacte : tuple () , jamais [] (P1-S1)
grep -Fq 'plan.renommages == ()' yourcut/catalogue/renommage_rapports/test_renommage_rapports.py
# Rollback : fautive hashée et assertée avant restauration
echec="docs/catalogue/managers/queue-echec-$horodatage.json"
test ! -e "$echec" && test ! -L "$echec"
test -f "$queue" && test ! -L "$queue"
sha_fautive="$(sha256sum "$queue" | cut -d' ' -f1)"
test -n "$sha_fautive"
mv --no-clobber "$queue" "$echec"
test "$(sha256sum "$echec" | cut -d' ' -f1)" = "$sha_fautive"
test ! -e "$queue"
# Queue régénérée attendue (assertée avant écriture côté Python G5)
test "{queue_attendue_sha}" != "{queue_perimee_sha}"
"""
