"""Prototype pur « exécuteur sauvegarde tmp » — YourCut AI by Quantum.

Simulateur local, sans aucun upload ni réseau, qui modélise les portes
décrites pour P0-1 (checkpoint consolidation 2026-12-21) :

1. gel d'un manifeste (chemins relatifs, tailles, SHA-256, bit exécutable) ;
2. archive tar sûre et déterministe construite depuis le manifeste gelé ;
3. hash SHA-256 de l'archive et du manifeste ;
4. restauration dans un dossier tmp puis comparaison à la projection
   (le manifeste) : manquants, surnuméraires et divergents sont refusés.

Refus fail-closed :
- tout chemin (source, archive, destination, racine tmp fournie) hors du
  répertoire temporaire système ;
- arbre changé entre le gel et l'archivage (ajout, suppression,
  modification), revérifié avant ET après écriture de l'archive ;
- motif de secret dans un nom de fichier ou un contenu ;
- lien symbolique (source ou membre tar), fichier spécial, membre tar
  absolu / ``..`` / dupliqué / surnuméraire / de type non régulier ;
- manifeste altéré (hash canonique incohérent, chemin non sûr).

Limites assumées du prototype (voir docs/catalogue/sauvegarde-executor-sim.md) :
projection = fichiers réguliers uniquement (dossiers vides et horodatages
non préservés), pas de protection TOCTOU par descripteurs (``openat``),
aucune décision de sauvegarde réelle n'est prise ni exécutée ici.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

__all__ = [
    "ArchiveResult",
    "ArbreChange",
    "ArchiveInvalide",
    "HorsPerimetre",
    "Manifest",
    "ManifestEntry",
    "RestoreResult",
    "RestaurationDivergente",
    "SauvegardeRefusee",
    "SecretDetecte",
    "comparer_projection",
    "creer_archive",
    "geler_manifeste",
    "restaurer_projection",
    "verifier_archive",
]

_CHUNK = 1024 * 1024
_SCAN_OVERLAP = 8192


class SauvegardeRefusee(ValueError):
    """Refus fail-closed du simulateur."""


class HorsPerimetre(SauvegardeRefusee):
    """Chemin hors du périmètre tmp autorisé, ou chevauchement interdit."""


class ArbreChange(SauvegardeRefusee):
    """L'arbre source diffère du manifeste gelé."""


class SecretDetecte(SauvegardeRefusee):
    """Motif de secret détecté (nom de fichier ou contenu)."""


class ArchiveInvalide(SauvegardeRefusee):
    """Archive tar non conforme au manifeste ou aux règles de sûreté."""


class RestaurationDivergente(SauvegardeRefusee):
    """La projection restaurée diffère du manifeste."""


@dataclass(frozen=True)
class ManifestEntry:
    path: str  # relatif, POSIX, sans « .. »
    size: int
    sha256: str
    executable: bool = False


@dataclass(frozen=True)
class Manifest:
    entries: tuple[ManifestEntry, ...]
    manifest_sha256: str


@dataclass(frozen=True)
class ArchiveResult:
    path: Path
    sha256: str
    size: int
    manifest_sha256: str
    entries: int


@dataclass(frozen=True)
class RestoreResult:
    destination: Path
    archive_sha256: str
    manifest_sha256: str
    entries: int


# --- Motifs de secrets -------------------------------------------------------
# Fragments concaténés : le code source du prototype ne contient pas lui-même
# un motif complet qu'un scan de son propre dossier signalerait.
_SECRET_CONTENT_PATTERNS: tuple[re.Pattern[bytes], ...] = tuple(
    re.compile(p)
    for p in (
        rb"BEGIN [A-Z ]*PRIVATE" + rb" KEY",
        rb"AKIA[0-9A-Z]{16}",
        rb"gh[pousr]_[A-Za-z0-9]{20,}",
        rb"github_pat_" + rb"[A-Za-z0-9_]{20,}",
        rb"sk-(?:proj-)?[A-Za-z0-9_-]{20,}",
        rb"xox[baprs]-[A-Za-z0-9-]{10,}",
        rb"(?i)bearer\s+[A-Za-z0-9._-]{20,}",
        rb"(?i)(?:api[_-]?key|password|passwd|secret|token)\s*[:=]\s*"
        rb"['\"][^'\"]{8,}['\"]",
    )
)

_SECRET_FILENAME_RE = re.compile(
    r"(?i)^(?:\.env(?:\..*)?|id_(?:rsa|dsa|ecdsa|ed25519)(?:\..*)?"
    r"|credentials(?:\..*)?|.*\.(?:pem|key|p12|pfx))$"
)


def _scan_secret_bytes(data: bytes, where: str) -> None:
    for pattern in _SECRET_CONTENT_PATTERNS:
        if pattern.search(data):
            raise SecretDetecte(f"motif de secret détecté dans {where}")


def _scan_secret_name(name: str) -> None:
    if _SECRET_FILENAME_RE.match(name):
        raise SecretDetecte(f"nom de fichier de secret refusé : {name!r}")


# --- Périmètre tmp -----------------------------------------------------------

def _tmp_base(tmp_root: Path | str | None) -> Path:
    system_tmp = Path(tempfile.gettempdir()).resolve()
    if tmp_root is None:
        return system_tmp
    candidate = Path(tmp_root)
    if candidate.is_symlink():
        raise HorsPerimetre("racine tmp fournie via un lien symbolique")
    resolved = candidate.resolve()
    if resolved != system_tmp and system_tmp not in resolved.parents:
        raise HorsPerimetre(
            f"racine tmp hors du répertoire temporaire système : {resolved}"
        )
    return resolved


def _inside_tmp(
    path: Path | str, base: Path, label: str, *, strict: bool = False
) -> Path:
    raw = Path(path)
    if raw.is_symlink():
        raise HorsPerimetre(f"{label} est un lien symbolique : {raw}")
    resolved = raw.resolve()
    if resolved != base and base not in resolved.parents:
        raise HorsPerimetre(f"{label} hors périmètre tmp : {resolved}")
    if strict and resolved == base:
        raise HorsPerimetre(f"{label} = racine tmp elle-même refusée : {resolved}")
    return resolved


def _check_no_symlink_components(path: Path, base: Path, label: str) -> None:
    """Refuse un lien symbolique dans les composants existants sous base."""
    current = base
    for part in path.relative_to(base).parts:
        current = current / part
        if current.is_symlink():
            raise HorsPerimetre(
                f"{label} traverse un lien symbolique : {current}"
            )
        if not current.exists():
            break


def _overlap(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


# --- Manifeste ---------------------------------------------------------------

def _canonical_manifest_sha256(entries: tuple[ManifestEntry, ...]) -> str:
    payload = json.dumps(
        [[e.path, e.size, e.sha256, e.executable] for e in entries],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_entry_path(path: str) -> None:
    pure = PurePosixPath(path)
    if (
        not path
        or "\x00" in path
        or "\\" in path
        or pure.is_absolute()
        or any(part in ("", ".", "..") for part in pure.parts)
        or str(pure) != path
    ):
        raise ArchiveInvalide(f"chemin de manifeste non sûr : {path!r}")


def _validate_manifest(manifest: Manifest) -> None:
    paths = [e.path for e in manifest.entries]
    for entry in manifest.entries:
        _validate_entry_path(entry.path)
        for component in PurePosixPath(entry.path).parts:
            _scan_secret_name(component)
        if entry.size < 0 or not re.fullmatch(r"[0-9a-f]{64}", entry.sha256):
            raise ArchiveInvalide(f"entrée de manifeste invalide : {entry!r}")
    if paths != sorted(paths) or len(set(paths)) != len(paths):
        raise ArchiveInvalide("manifeste non trié ou chemins dupliqués")
    if _canonical_manifest_sha256(manifest.entries) != manifest.manifest_sha256:
        raise ArchiveInvalide("hash du manifeste incohérent (altération ?)")


def _hash_and_scan_file(path: Path, rel: str) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    tail = b""
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
            _scan_secret_bytes(tail + chunk, rel)
            tail = (tail + chunk)[-_SCAN_OVERLAP:]
    return size, digest.hexdigest()


def _walk_source(source: Path) -> tuple[ManifestEntry, ...]:
    entries: list[ManifestEntry] = []
    for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames):
            child = current / name
            if child.is_symlink():
                raise HorsPerimetre(
                    f"lien symbolique refusé dans la source : {child}"
                )
            _scan_secret_name(name)
        dirnames.sort()
        for name in sorted(filenames):
            child = current / name
            rel = child.relative_to(source).as_posix()
            if child.is_symlink():
                raise HorsPerimetre(
                    f"lien symbolique refusé dans la source : {rel}"
                )
            mode = child.lstat().st_mode
            if not stat.S_ISREG(mode):
                raise HorsPerimetre(f"fichier non régulier refusé : {rel}")
            _scan_secret_name(name)
            size, sha = _hash_and_scan_file(child, rel)
            entries.append(
                ManifestEntry(
                    path=rel,
                    size=size,
                    sha256=sha,
                    executable=bool(mode & stat.S_IXUSR),
                )
            )
    entries.sort(key=lambda e: e.path)
    return tuple(entries)


def geler_manifeste(
    source: Path | str, *, tmp_root: Path | str | None = None
) -> Manifest:
    """Gèle le manifeste de ``source`` (tmp uniquement, scan secrets inclus)."""
    base = _tmp_base(tmp_root)
    src = _inside_tmp(source, base, "source", strict=True)
    _check_no_symlink_components(src, base, "source")
    if not src.is_dir():
        raise HorsPerimetre(f"source introuvable ou non dossier : {src}")
    entries = _walk_source(src)
    return Manifest(
        entries=entries,
        manifest_sha256=_canonical_manifest_sha256(entries),
    )


def _assert_tree_matches(source: Path, manifest: Manifest) -> None:
    current = _walk_source(source)
    if current != manifest.entries:
        before = {e.path: e for e in manifest.entries}
        after = {e.path: e for e in current}
        details = []
        for path in sorted(set(before) | set(after)):
            if path not in before:
                details.append(f"ajouté:{path}")
            elif path not in after:
                details.append(f"supprimé:{path}")
            elif before[path] != after[path]:
                details.append(f"modifié:{path}")
        raise ArbreChange(
            "arbre changé depuis le gel du manifeste ("
            + ", ".join(details[:10])
            + ")"
        )


# --- Archive tar sûre --------------------------------------------------------

class _HashingReader(io.RawIOBase):
    """Lit un fichier en calculant hash + scan secrets au fil de l'eau."""

    def __init__(self, handle, rel: str) -> None:
        self._handle = handle
        self._rel = rel
        self.digest = hashlib.sha256()
        self.bytes_read = 0
        self._tail = b""

    def readable(self) -> bool:  # pragma: no cover - contrat IO
        return True

    def readinto(self, buffer) -> int:
        chunk = self._handle.read(len(buffer))
        if chunk:
            buffer[: len(chunk)] = chunk
            self.digest.update(chunk)
            self.bytes_read += len(chunk)
            _scan_secret_bytes(self._tail + chunk, self._rel)
            self._tail = (self._tail + chunk)[-_SCAN_OVERLAP:]
        return len(chunk)


def _sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def creer_archive(
    source: Path | str,
    manifest: Manifest,
    archive_path: Path | str,
    *,
    tmp_root: Path | str | None = None,
) -> ArchiveResult:
    """Crée l'archive tar déterministe du manifeste gelé. Aucun upload."""
    base = _tmp_base(tmp_root)
    _validate_manifest(manifest)
    src = _inside_tmp(source, base, "source", strict=True)
    _check_no_symlink_components(src, base, "source")
    if not src.is_dir():
        raise HorsPerimetre(f"source introuvable ou non dossier : {src}")

    archive = _inside_tmp(archive_path, base, "archive")
    _check_no_symlink_components(archive, base, "archive")
    if _overlap(archive, src):
        raise HorsPerimetre("archive dans la source (ou inverse) refusée")
    if archive.exists():
        raise HorsPerimetre(f"archive déjà existante, écrasement refusé : {archive}")
    if not archive.parent.is_dir():
        raise HorsPerimetre(f"dossier parent de l'archive absent : {archive.parent}")

    _assert_tree_matches(src, manifest)

    try:
        with tarfile.open(archive, "w", format=tarfile.PAX_FORMAT) as tar:
            for entry in manifest.entries:
                info = tarfile.TarInfo(name=entry.path)
                info.size = entry.size
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mode = 0o755 if entry.executable else 0o644
                info.type = tarfile.REGTYPE
                with (src / entry.path).open("rb") as handle:
                    reader = _HashingReader(handle, entry.path)
                    tar.addfile(info, reader)
                if (
                    reader.bytes_read != entry.size
                    or reader.digest.hexdigest() != entry.sha256
                ):
                    raise ArbreChange(
                        f"fichier changé pendant l'archivage : {entry.path}"
                    )
        # Revérification après écriture : un changement concurrent invalide tout.
        _assert_tree_matches(src, manifest)
    except BaseException:
        archive.unlink(missing_ok=True)
        raise

    return ArchiveResult(
        path=archive,
        sha256=_sha256_of_file(archive),
        size=archive.stat().st_size,
        manifest_sha256=manifest.manifest_sha256,
        entries=len(manifest.entries),
    )


def _iter_verified_members(
    archive: Path, manifest: Manifest
):
    """Rend (entrée, octets lus via callback) après contrôles de sûreté.

    Implémenté en générateur de fonctions de lecture pour éviter de charger
    un membre entier en mémoire : chaque élément est ``(entry, read_all)``
    où ``read_all()`` consomme le membre en vérifiant taille/hash/secrets.
    """
    expected = {e.path: e for e in manifest.entries}
    seen: set[str] = set()
    with tarfile.open(archive, "r:*") as tar:
        for member in tar:
            name = member.name
            _validate_entry_path(name)
            if name in seen:
                raise ArchiveInvalide(f"membre tar dupliqué : {name!r}")
            seen.add(name)
            if not member.isfile():
                raise ArchiveInvalide(
                    f"membre tar non régulier refusé : {name!r} "
                    f"(type={member.type!r})"
                )
            entry = expected.get(name)
            if entry is None:
                raise ArchiveInvalide(f"membre tar surnuméraire : {name!r}")
            if member.size != entry.size:
                raise ArchiveInvalide(f"taille divergente pour {name!r}")
            if bool(member.mode & stat.S_IXUSR) != entry.executable:
                raise ArchiveInvalide(f"bit exécutable divergent pour {name!r}")
            extracted = tar.extractfile(member)
            if extracted is None:
                raise ArchiveInvalide(f"membre tar illisible : {name!r}")

            def read_all(extracted=extracted, entry=entry, keep=True) -> bytes:
                digest = hashlib.sha256()
                chunks: list[bytes] = []
                tail = b""
                total = 0
                while True:
                    chunk = extracted.read(_CHUNK)
                    if not chunk:
                        break
                    digest.update(chunk)
                    total += len(chunk)
                    _scan_secret_bytes(tail + chunk, entry.path)
                    tail = (tail + chunk)[-_SCAN_OVERLAP:]
                    if keep:
                        chunks.append(chunk)
                if total != entry.size or digest.hexdigest() != entry.sha256:
                    raise ArchiveInvalide(
                        f"contenu divergent du manifeste : {entry.path!r}"
                    )
                return b"".join(chunks)

            yield entry, read_all
    missing = set(expected) - seen
    if missing:
        raise ArchiveInvalide(
            "membres tar manquants : " + ", ".join(sorted(missing)[:10])
        )


def verifier_archive(
    archive_path: Path | str,
    manifest: Manifest,
    *,
    tmp_root: Path | str | None = None,
) -> str:
    """Vérifie l'archive contre le manifeste ; rend son SHA-256."""
    base = _tmp_base(tmp_root)
    _validate_manifest(manifest)
    archive = _inside_tmp(archive_path, base, "archive")
    _check_no_symlink_components(archive, base, "archive")
    if not archive.is_file():
        raise ArchiveInvalide(f"archive introuvable : {archive}")
    for _entry, read_all in _iter_verified_members(archive, manifest):
        read_all(keep=False)
    return _sha256_of_file(archive)


# --- Restauration comparée à la projection -----------------------------------

def comparer_projection(
    destination: Path | str,
    manifest: Manifest,
    *,
    tmp_root: Path | str | None = None,
) -> tuple[str, ...]:
    """Compare un dossier tmp à la projection (manifeste).

    Rend les divergences (``manquant:``, ``surnuméraire:``, ``modifié:``) ;
    tuple vide = projection exacte. Ne lève pas sur divergence, mais lève
    sur hors-périmètre / lien symbolique / secret.
    """
    base = _tmp_base(tmp_root)
    _validate_manifest(manifest)
    dest = _inside_tmp(destination, base, "destination", strict=True)
    _check_no_symlink_components(dest, base, "destination")
    if not dest.is_dir():
        raise HorsPerimetre(f"destination introuvable ou non dossier : {dest}")
    current = {e.path: e for e in _walk_source(dest)}
    expected = {e.path: e for e in manifest.entries}
    divergences: list[str] = []
    for path in sorted(set(expected) | set(current)):
        if path not in current:
            divergences.append(f"manquant:{path}")
        elif path not in expected:
            divergences.append(f"surnuméraire:{path}")
        elif expected[path] != current[path]:
            divergences.append(f"modifié:{path}")
    return tuple(divergences)


def restaurer_projection(
    archive_path: Path | str,
    manifest: Manifest,
    destination: Path | str,
    *,
    tmp_root: Path | str | None = None,
    expected_archive_sha256: str | None = None,
) -> RestoreResult:
    """Restaure l'archive dans ``destination`` (tmp) et compare la projection.

    Extraction manuelle membre par membre (jamais l'extraction globale
    de tarfile), après une
    vérification complète de l'archive ; le hash de l'archive est contrôlé
    avant et après pour détecter un remplacement entre les deux passes.
    """
    base = _tmp_base(tmp_root)
    _validate_manifest(manifest)
    archive = _inside_tmp(archive_path, base, "archive")
    _check_no_symlink_components(archive, base, "archive")
    if not archive.is_file():
        raise ArchiveInvalide(f"archive introuvable : {archive}")

    dest = _inside_tmp(destination, base, "destination", strict=True)
    _check_no_symlink_components(dest, base, "destination")
    if _overlap(dest, archive):
        raise HorsPerimetre("destination chevauchant l'archive refusée")
    if dest.exists():
        if not dest.is_dir() or any(dest.iterdir()):
            raise HorsPerimetre(
                f"destination existante non vide refusée : {dest}"
            )
    else:
        if not dest.parent.is_dir():
            raise HorsPerimetre(f"dossier parent de destination absent : {dest.parent}")

    archive_sha = verifier_archive(archive, manifest, tmp_root=base)
    if expected_archive_sha256 is not None and archive_sha != expected_archive_sha256:
        raise ArchiveInvalide(
            "hash d'archive différent du hash attendu "
            f"({archive_sha} != {expected_archive_sha256})"
        )

    dest.mkdir(exist_ok=True)
    for entry, read_all in _iter_verified_members(archive, manifest):
        data = read_all()
        target = dest / entry.path
        # Défense en profondeur : le chemin validé reste sous dest.
        if dest not in target.resolve().parents and target.resolve() != dest:
            raise ArchiveInvalide(f"chemin de restauration hors destination : {entry.path!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.parent.is_symlink() or target.is_symlink():
            raise ArchiveInvalide(f"lien symbolique à la restauration : {entry.path!r}")
        target.write_bytes(data)
        target.chmod(0o755 if entry.executable else 0o644)

    if _sha256_of_file(archive) != archive_sha:
        raise ArchiveInvalide("archive modifiée pendant la restauration")

    divergences = comparer_projection(dest, manifest, tmp_root=base)
    if divergences:
        raise RestaurationDivergente(
            "projection restaurée divergente : " + ", ".join(divergences[:10])
        )

    return RestoreResult(
        destination=dest,
        archive_sha256=archive_sha,
        manifest_sha256=manifest.manifest_sha256,
        entries=len(manifest.entries),
    )
