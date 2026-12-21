#!/usr/bin/env python3
"""Migrations de schéma YourCut : pas à pas, backup, bundle atomique.

Discipline (docs/audit-craft/etape7-modele-json.md §4, failles t13-b 1-3) :

- ``schema_version`` entier, chaîne de migrations **pas à pas** vN -> vN+1,
  jamais de saut, jamais de migration livrée modifiée. Chaque migration
  ajoutée à ``MIGRATIONS`` arrive avec une fixture de l'ancien format et un
  test de chargement dans ``test_migrations.py``.
- Un fichier **plus récent** que le build est refusé avec un message clair,
  jamais lu partiellement, jamais touché (aucun backup, aucune écriture).
- Les champs inconnus sont préservés tels quels (le document reste un dict,
  on ne reconstruit pas un modèle typé qui les jetterait).
- Fichier seul : backup de l'original à côté, jamais écrasé (nom uniquifié),
  puis écriture atomique temporaire + fsync + rename.
- Bundle (dossier ``.yourcut/``) : **jamais d'état mixte**. Le nouveau bundle
  complet est construit dans un dossier frère temporaire (même système de
  fichiers, donc rename atomique), vérifié par hashes, puis échangé par deux
  renames. L'ancien bundle entier devient le backup daté, jamais écrasé.
  Un journal de transaction frère (état + hashes avant/après par document)
  permet à ``recover_bundle`` de décider de façon déterministe après un
  crash à n'importe quelle étape : ancien bundle complet **ou** nouveau
  bundle complet, rien entre les deux.

Limites assumées : le verrou d'écriture est un fichier frère best-effort
(ignoré par certains stockages synchronisés type Drive/SAF, cf. t13-b §15) ;
la copie du bundle ne préserve ni xattrs/ACL ni liens durs (les liens
symboliques sont préservés, mais un document à migrer en lien symbolique est
refusé) ; les flottants sont réécrits en repr Python aller-retour exact,
sans canonisation inter-plateformes (t13-b §5, à figer avant tout hash
d'approbation) ; seuls les documents migrés sont vérifiés par hash dans le
journal, les médias sont copiés et fsyncés sans hash (coût sur gros rushs).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import stat
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, Mapping

try:
    from .journal import JournalError, file_lock
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        from journal import JournalError, file_lock  # type: ignore
    except ImportError:
        import importlib.util as _ilu
        import sys as _sys
        _spec = _ilu.spec_from_file_location(
            "_yourcut_core_journal",
            Path(__file__).resolve().parent / "journal.py")
        _journal = _ilu.module_from_spec(_spec)
        _sys.modules.setdefault(_spec.name, _journal)
        _spec.loader.exec_module(_journal)
        JournalError, file_lock = _journal.JournalError, _journal.file_lock

try:
    from . import durability
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        import durability  # type: ignore
    except ImportError:
        import importlib.util as _ilu_d
        import sys as _sys_d
        _spec_d = _ilu_d.spec_from_file_location(
            "_yourcut_core_durability",
            Path(__file__).resolve().parent / "durability.py")
        durability = _ilu_d.module_from_spec(_spec_d)
        _sys_d.modules.setdefault(_spec_d.name, durability)
        _spec_d.loader.exec_module(durability)

FORMAT = "yourcut.project"
OVERLAY_NAME = "yourcut.json"

# Schéma courant du modèle documenté (etape7-modele-json.md §3 : v1).
# Au premier bump : passer à 2, enregistrer MIGRATIONS[1] (v1 -> v2) et
# ajouter la fixture v1 + son attendu v2 dans test_migrations.py.
CURRENT_SCHEMA_VERSION = 1


class MigrationError(Exception):
    """Base de toutes les erreurs de migration."""


class InvalidProjectError(MigrationError):
    """Document illisible ou invalide : refusé, fichier jamais touché."""


class SchemaTooNewError(MigrationError):
    """Fichier écrit par un YourCut plus récent : refus propre (downgrade)."""


class MigrationPathError(MigrationError):
    """Chaîne de migrations incomplète ou incohérente."""


class MigrationLockError(MigrationError):
    """Une autre migration (ou un crash non récupéré) tient le bundle."""


class RecoveryError(MigrationError):
    """État après crash non tranchable automatiquement : rien n'est touché."""


@dataclass(frozen=True)
class Migration:
    """Un pas de migration vN -> vN+1, pur : dict -> dict, sans I/O."""

    from_version: int
    description: str
    apply: Callable[[dict], dict]

    @property
    def to_version(self) -> int:
        return self.from_version + 1


# Registre des migrations livrées, clé = version de départ.
# Règle : une migration livrée n'est JAMAIS modifiée ; corriger = nouveau pas.
MIGRATIONS: dict[int, Migration] = {}


@dataclass(frozen=True)
class FileMigrationReport:
    path: Path
    from_version: int
    to_version: int
    changed: bool
    backup_path: Path | None


@dataclass(frozen=True)
class BundleMigrationReport:
    bundle: Path
    from_version: int
    to_version: int
    changed: bool
    backup_path: Path | None
    migrated_documents: tuple[str, ...]


@dataclass(frozen=True)
class RecoveryReport:
    bundle: Path
    # "none" | "discarded-staging" | "completed" | "rolled-back"
    action: str
    backup_path: Path | None


# --------------------------------------------------------------------------
# Lecture / écriture JSON stricte
# --------------------------------------------------------------------------

def _reject_constant(value: str) -> None:
    raise InvalidProjectError(f"constante JSON interdite : {value}")


def _object_no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    obj: dict = {}
    for key, value in pairs:
        if key in obj:
            raise InvalidProjectError(f"clé JSON en double : {key!r}")
        obj[key] = value
    return obj


def parse_document(data: bytes, *, source: str = "document") -> dict:
    """Parse un document JSON objet, strictement (doublons/NaN refusés)."""
    try:
        text = data.decode("utf-8-sig")  # BOM toléré (éditeurs Windows)
    except UnicodeDecodeError as exc:
        raise InvalidProjectError(f"{source} : pas de l'UTF-8 valide") from exc
    depth = 0
    in_string = escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > 64:
                raise InvalidProjectError(f"{source} : JSON trop profond")
        elif ch in "]}":
            depth -= 1
    try:
        doc = json.loads(
            text,
            object_pairs_hook=_object_no_duplicates,
            parse_constant=_reject_constant,
        )
    except InvalidProjectError:
        raise
    except (json.JSONDecodeError, RecursionError) as exc:
        raise InvalidProjectError(f"{source} : JSON invalide ({exc})") from exc
    if not isinstance(doc, dict):
        raise InvalidProjectError(f"{source} : la racine doit être un objet JSON")
    return doc


def dump_document(doc: dict) -> bytes:
    """Sérialise en JSON UTF-8 lisible, champs inconnus et ordre préservés."""
    try:
        text = json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False)
        return (text + "\n").encode("utf-8")
    except (ValueError, TypeError, UnicodeEncodeError,
            RecursionError) as exc:
        raise InvalidProjectError(
            f"document non sérialisable en JSON UTF-8 : {exc}") from exc


def schema_version(doc: dict, *, source: str = "document",
                   require_format: bool = True) -> int:
    """Version de schéma validée (entier >= 1, booléen refusé)."""
    if require_format and doc.get("format") != FORMAT:
        raise InvalidProjectError(
            f"{source} : format {doc.get('format')!r} inconnu, "
            f"attendu {FORMAT!r}")
    version = doc.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise InvalidProjectError(
            f"{source} : schema_version invalide ({version!r}), "
            "entier >= 1 attendu")
    return version


def _check_not_newer(version: int, target: int, source: str) -> None:
    if version > target:
        raise SchemaTooNewError(
            f"{source} : schéma v{version} plus récent que ce build "
            f"(v{target} max). Mets YourCut à jour pour l'ouvrir ; "
            "le fichier n'a pas été touché.")


# --------------------------------------------------------------------------
# Chaîne de migrations pas à pas (pure, sans I/O)
# --------------------------------------------------------------------------

def validate_migrations(migrations: Mapping[int, Migration]) -> None:
    """Cohérence du registre : clés entières, pas de trou dans la chaîne."""
    for key, migration in migrations.items():
        if isinstance(key, bool) or not isinstance(key, int) or key < 1:
            raise MigrationPathError(f"clé de migration invalide : {key!r}")
        if not isinstance(migration, Migration) or migration.from_version != key:
            raise MigrationPathError(
                f"migration v{key} incohérente avec sa clé de registre")
    if migrations:
        versions = sorted(migrations)
        expected = list(range(versions[0], versions[-1] + 1))
        if versions != expected:
            raise MigrationPathError(
                f"chaîne de migrations trouée : {versions}, "
                "chaque pas vN -> vN+1 doit exister")


def migrate_document(doc: dict, *, target_version: int = CURRENT_SCHEMA_VERSION,
                     migrations: Mapping[int, Migration] = MIGRATIONS,
                     source: str = "document") -> dict:
    """Migre un document pas à pas jusqu'à ``target_version``.

    Pur : l'entrée n'est pas mutée, les champs inconnus traversent intacts.
    Refuse un document plus récent que la cible et tout maillon manquant.
    """
    version = schema_version(doc, source=source)
    _check_not_newer(version, target_version, source)
    validate_migrations(migrations)
    result = copy.deepcopy(doc)
    while version < target_version:
        migration = migrations.get(version)
        if migration is None:
            raise MigrationPathError(
                f"{source} : aucune migration v{version} -> v{version + 1} "
                "enregistrée, chaîne incomplète")
        result = migration.apply(copy.deepcopy(result))
        if not isinstance(result, dict):
            raise MigrationPathError(
                f"migration v{version} -> v{version + 1} : "
                "le résultat doit être un objet JSON")
        # Le moteur impose la version d'arrivée : un pas ne peut ni sauter
        # ni reculer, et le format ne peut pas changer en route.
        if result.get("format") != FORMAT:
            raise MigrationPathError(
                f"migration v{version} -> v{version + 1} : format altéré")
        declared = result.get("schema_version")
        if type(declared) is not int or declared not in (version, version + 1):
            raise MigrationPathError(
                f"migration v{version} -> v{version + 1} : schema_version "
                f"déclarée {declared!r}, pas à pas obligatoire")
        result["schema_version"] = version + 1
        version += 1
    return result


# --------------------------------------------------------------------------
# Écriture atomique + backup jamais écrasé
# --------------------------------------------------------------------------

def _fsync_dir(path: Path) -> None:
    """Fsync de dossier ; échec E/S = ``MigrationError``.

    Plateforme/support sans fsync de dossier : toléré par
    ``durability``. Un vrai échec après un rename d'échange ou un
    replace de journal ne doit pas passer pour une migration durable.
    """
    try:
        durability.fsync_dir(path)
    except OSError as exc:
        raise MigrationError(
            f"{path} : fsync de dossier échoué, durabilité de la "
            "migration non prouvée") from exc


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Tmp dans le même dossier + fsync + rename : jamais de fichier tronqué."""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent,
                                    prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            if path.exists() and not path.is_symlink():
                # Mode copié AVANT fsync : il fait partie de l'état
                # confirmé, pas d'un changement après coup.
                shutil.copymode(path, tmp)
            durability.fsync_fd(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    _fsync_dir(path.parent)


def _unique_path(candidate: Path) -> Path:
    """Premier nom libre : ``candidate``, puis suffixes -2, -3, ..."""
    if not candidate.exists() and not candidate.is_symlink():
        return candidate
    for index in range(2, 10000):
        alt = candidate.with_name(f"{candidate.name}-{index}")
        if not alt.exists() and not alt.is_symlink():
            return alt
    raise MigrationError(f"impossible de trouver un nom libre près de {candidate}")


def _write_backup_file(path: Path, data: bytes, from_version: int) -> Path:
    """Backup ``<nom> (schema vN backup)<ext>``, créé en O_EXCL, jamais écrasé."""
    base = path.with_name(f"{path.stem} (schema v{from_version} backup){path.suffix}")
    candidate = base
    for index in range(1, 10000):
        if index > 1:
            candidate = base.with_name(f"{base.stem} ({index}){base.suffix}")
        try:
            fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            durability.fsync_fd(handle.fileno())
        _fsync_dir(path.parent)
        return candidate
    raise MigrationError(f"impossible de créer un backup près de {path}")


@contextmanager
def _migrate_file_lock(path: Path):
    """Verrou d'écriture du fichier migré, partagé avec save_bundle.

    Pour ``yourcut.json`` c'est le verrou projet du bundle : un
    ``save_bundle`` concurrent attend, puis est refusé comme périmé
    (inode remplacé) au lieu d'être perdu ou d'écraser la migration.
    Si le fichier de verrou n'existait pas, il est retiré à la fin
    (sous verrou ; ``file_lock`` revérifie l'inode côté attenteurs)
    pour ne pas laisser de résidu à côté d'un fichier seul.
    """
    if path.name == OVERLAY_NAME:
        lock_path = path.parent / f".{OVERLAY_NAME}.lock"
    else:
        lock_path = path.parent / f".{path.name}.migration-file.lock"
    existed = lock_path.exists() or lock_path.is_symlink()
    try:
        with file_lock(lock_path):
            try:
                yield
            finally:
                if not existed:
                    lock_path.unlink(missing_ok=True)
                    # Au mieux : un verrou ressuscité après coupure
                    # est un fichier de verrou ordinaire, réutilisé.
                    try:
                        durability.fsync_dir(lock_path.parent)
                    except OSError:
                        pass
    except JournalError as exc:
        raise MigrationLockError(
            f"{path} : verrou d'écriture refusé ({exc})") from None


def migrate_file(path: Path, *, target_version: int = CURRENT_SCHEMA_VERSION,
                 migrations: Mapping[int, Migration] = MIGRATIONS,
                 backup: bool = True) -> FileMigrationReport:
    """Migre un ``yourcut.json`` seul : backup d'abord, écriture atomique.

    Plus récent ou invalide : refus avant toute écriture. Déjà à jour :
    aucun réécriture, aucun backup. Lecture+écriture sous le verrou
    projet : aucun écrivain concurrent perdu en silence.
    """
    path = Path(path)
    if path.is_symlink():
        raise InvalidProjectError(
            f"{path} : lien symbolique refusé (le rename le remplacerait "
            "au lieu de migrer sa cible)")
    if path.name == OVERLAY_NAME:
        if path.parent.is_symlink():
            raise InvalidProjectError(
                f"{path.parent} : racine du bundle symbolique refusée")
        bundle = path.parent
        for sibling in (_journal_path(bundle), _lock_path(bundle)):
            if sibling.is_symlink() or sibling.exists():
                raise MigrationLockError(
                    f"{bundle} : migration de bundle en cours ou "
                    "interrompue, lance recover_bundle d'abord")
    with _migrate_file_lock(path):
        return _migrate_file_locked(path, target_version=target_version,
                                    migrations=migrations, backup=backup)


def _migrate_file_locked(path: Path, *, target_version: int,
                         migrations: Mapping[int, Migration],
                         backup: bool) -> FileMigrationReport:
    original = path.read_bytes()
    doc = parse_document(original, source=str(path))
    version = schema_version(doc, source=str(path))
    _check_not_newer(version, target_version, str(path))
    if version == target_version:
        return FileMigrationReport(path, version, target_version, False, None)
    migrated = migrate_document(doc, target_version=target_version,
                                migrations=migrations, source=str(path))
    new_bytes = dump_document(migrated)  # avant le backup : aucun déchet si échec
    backup_path = _write_backup_file(path, original, version) if backup else None
    _atomic_write_bytes(path, new_bytes)
    return FileMigrationReport(path, version, target_version, True, backup_path)


# --------------------------------------------------------------------------
# Bundle atomique : staging frère + journal + échange par renames
# --------------------------------------------------------------------------

_ACTIVE_LOCK = threading.Lock()
_ACTIVE_BUNDLES: set[Path] = set()

# Étapes signalées au fault_hook (tests de crash) ; un hook qui lève simule
# une coupure brutale : aucun nettoyage n'est fait, recover_bundle tranche.
FAULT_PHASES = ("journal", "staged", "swapped-out", "swapped-in")


def _journal_path(bundle: Path) -> Path:
    return bundle.parent / f".{bundle.name}.migration.json"


def _lock_path(bundle: Path) -> Path:
    return bundle.parent / f".{bundle.name}.migration.lock"


def _fsync_tree(root: Path) -> None:
    """Fsync de chaque fichier et dossier, enfants avant parents :
    le staging survit à une coupure. Un dossier parent fsyncé avant
    ses enfants confirmerait des entrées dont le contenu/les
    sous-dossiers ne sont pas encore confirmés. Les liens symboliques
    ne sont pas suivis (leur entrée est confirmée par le fsync du
    dossier qui les contient ; leur cible externe n'est pas à nous).
    """
    for current, dirs, files in os.walk(root, topdown=False):
        for name in files:
            entry = Path(current) / name
            if entry.is_symlink():
                continue
            fd = os.open(entry, os.O_RDONLY)
            try:
                durability.fsync_fd(fd)
            finally:
                os.close(fd)
        _fsync_dir(Path(current))


def _sweep_stale_master_temps(bundle: Path) -> None:
    """Temporaires maître orphelins (save tué avant ``os.replace``) : ne
    pas les recopier dans le staging/nouveau bundle. Appelé sous le
    verrou projet interne, donc aucun écrivain actif ne les détient."""
    try:
        entries = list(bundle.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name.startswith(f".{OVERLAY_NAME}.") \
                and entry.name.endswith(".tmp") \
                and not entry.is_symlink() and entry.is_file():
            try:
                entry.unlink()
            except OSError:
                pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _acquire_lock(bundle: Path) -> str:
    token = uuid.uuid4().hex
    with _ACTIVE_LOCK:
        key = bundle.resolve()
        if key in _ACTIVE_BUNDLES:
            raise MigrationLockError(f"{bundle} : migration déjà en cours")
        _ACTIVE_BUNDLES.add(key)
    try:
        fd = os.open(_lock_path(bundle),
                     os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        with _ACTIVE_LOCK:
            _ACTIVE_BUNDLES.discard(bundle.resolve())
        raise MigrationLockError(
            f"{bundle} : verrou de migration présent "
            f"({_lock_path(bundle).name}). Si un crash a eu lieu, "
            "lance recover_bundle d'abord.") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"pid": os.getpid(), "token": token}))
            handle.flush()
            durability.fsync_fd(handle.fileno())
        # Entrée du verrou confirmée : sinon une coupure peut le
        # faire disparaître pendant que le journal, lui, survit.
        _fsync_dir(bundle.parent)
    except BaseException:
        with _ACTIVE_LOCK:
            _ACTIVE_BUNDLES.discard(bundle.resolve())
        _lock_path(bundle).unlink(missing_ok=True)
        raise
    return token


def _release_lock(bundle: Path, token: str | None) -> None:
    with _ACTIVE_LOCK:
        _ACTIVE_BUNDLES.discard(bundle.resolve())
    lock = _lock_path(bundle)
    try:
        current = json.loads(lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        current = {}
    if token is not None and current.get("token") == token:
        lock.unlink(missing_ok=True)
        # Au mieux, et surtout sans masquer l'exception en cours
        # (appelé en ``finally``) : un verrou ressuscité après
        # coupure est nettoyé par recover_bundle.
        try:
            durability.fsync_dir(bundle.parent)
        except OSError:
            pass


def _write_journal(bundle: Path, journal: dict) -> None:
    _atomic_write_bytes(_journal_path(bundle),
                        dump_document(journal))


def _validate_relpath(relpath: str) -> str:
    pure = PurePosixPath(relpath)
    if (not relpath or pure.is_absolute() or ".." in pure.parts
            or relpath == OVERLAY_NAME or "\\" in relpath
            or str(pure) != relpath):  # forme normalisée exigée (sha overlay)
        raise InvalidProjectError(
            f"chemin de document invalide dans le bundle : {relpath!r}")
    return relpath


def _check_no_symlink_components(root: Path, relpath: str) -> None:
    """Aucun composant de ``root/relpath`` (ancêtres + cible) symbolique :
    un dossier ancêtre lié écrirait le document migré hors du bundle."""
    cursor = root
    for part in PurePosixPath(relpath).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise InvalidProjectError(
                f"{relpath} : composant symbolique refusé ({part})")


def _check_bundle_tree(bundle: Path) -> None:
    """Refuse ce qu'une copie ne peut pas reproduire fidèlement (FIFO...)."""
    for root, dirs, files in os.walk(bundle):
        for name in dirs + files:
            entry = Path(root) / name
            mode = entry.lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)
                    or stat.S_ISLNK(mode)):
                raise InvalidProjectError(
                    f"{entry} : type de fichier non copiable "
                    "(FIFO/socket/périphérique), migration refusée")


def _prepare_bundle_changes(
        bundle: Path, target_version: int,
        migrations: Mapping[int, Migration],
        document_migrators: Mapping[str, Callable[[dict], dict]],
) -> tuple[int, dict[str, bytes], dict[str, dict[str, str]]]:
    """Calcule tous les nouveaux contenus en mémoire, avant toute écriture.

    Retourne (version overlay, {relpath: nouveaux octets}, hashes avant/après).
    L'overlay reçoit les sha256/schema_version à jour des documents migrés.
    """
    overlay_path = bundle / OVERLAY_NAME
    if overlay_path.is_symlink() or not overlay_path.is_file():
        raise InvalidProjectError(
            f"{bundle} : {OVERLAY_NAME} absent ou lien symbolique")
    overlay_bytes = overlay_path.read_bytes()
    overlay = parse_document(overlay_bytes, source=str(overlay_path))
    from_version = schema_version(overlay, source=str(overlay_path))
    _check_not_newer(from_version, target_version, str(overlay_path))
    new_overlay = migrate_document(overlay, target_version=target_version,
                                   migrations=migrations,
                                   source=str(overlay_path))

    changed: dict[str, bytes] = {}
    hashes: dict[str, dict[str, str]] = {}
    for relpath, migrator in document_migrators.items():
        _validate_relpath(relpath)
        if not callable(migrator):
            raise InvalidProjectError(f"migrateur non appelable pour {relpath}")
        _check_no_symlink_components(bundle, relpath)
        doc_path = bundle / relpath
        if doc_path.is_symlink() or not doc_path.is_file():
            raise InvalidProjectError(
                f"{doc_path} : document absent ou lien symbolique")
        original = doc_path.read_bytes()
        doc = parse_document(original, source=str(doc_path))
        new_doc = migrator(copy.deepcopy(doc))
        if not isinstance(new_doc, dict):
            raise MigrationPathError(
                f"migrateur de {relpath} : le résultat doit être un objet JSON")
        if new_doc == doc:
            continue
        new_bytes = dump_document(new_doc)
        changed[relpath] = new_bytes
        hashes[relpath] = {"before": _sha256(original),
                           "after": _sha256(new_bytes)}
        entries = new_overlay.get("documents")
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and entry.get("path") == relpath:
                    entry["sha256"] = hashes[relpath]["after"]
                    doc_version = new_doc.get("schema_version")
                    if isinstance(doc_version, int) \
                            and not isinstance(doc_version, bool):
                        entry["schema_version"] = doc_version

    if new_overlay != overlay:
        new_bytes = dump_document(new_overlay)
        changed[OVERLAY_NAME] = new_bytes
        hashes[OVERLAY_NAME] = {"before": _sha256(overlay_bytes),
                                "after": _sha256(new_bytes)}
    return from_version, changed, hashes


def migrate_bundle(
        bundle: Path, *, target_version: int = CURRENT_SCHEMA_VERSION,
        migrations: Mapping[int, Migration] = MIGRATIONS,
        document_migrators: Mapping[str, Callable[[dict], dict]] | None = None,
        fault_hook: Callable[[str], None] | None = None,
) -> BundleMigrationReport:
    """Migre un bundle entier atomiquement : jamais d'état mixte.

    ``document_migrators`` : {chemin relatif POSIX: dict -> dict} pour les
    documents Craft, migrés par leur moteur. Le backup est l'ancien bundle
    entier, renommé à côté avec date, jamais écrasé. ``fault_hook`` est un
    crochet de test : appelé à chaque phase (FAULT_PHASES), s'il lève, l'état
    est laissé tel quel comme après un crash, à recover_bundle de trancher.
    """
    bundle = Path(bundle)
    # Journal d'abord : après un crash en plein échange, le bundle peut être
    # absent (ancien sous le nom du backup) ; le message utile est
    # « recover_bundle », pas « introuvable ».
    if _journal_path(bundle).exists() or _journal_path(bundle).is_symlink():
        raise MigrationLockError(
            f"{bundle} : journal de migration présent, "
            "lance recover_bundle d'abord")
    if bundle.is_symlink() or not bundle.is_dir():
        raise InvalidProjectError(f"{bundle} : dossier bundle introuvable")
    token = _acquire_lock(bundle)
    # Verrou projet interne tenu pendant toute la migration : un
    # save_bundle concurrent attend l'échange puis est refusé comme
    # périmé (inode du maître remplacé), jamais perdu dans le backup
    # ni écrasant le nouveau bundle.
    from contextlib import ExitStack
    stack = ExitStack()
    try:
        stack.enter_context(
            file_lock(bundle / f".{OVERLAY_NAME}.lock"))
    except JournalError as exc:
        _release_lock(bundle, token)
        raise MigrationLockError(
            f"{bundle} : verrou projet refusé ({exc})") from None
    crashed = False
    staging: Path | None = None
    staging_created = False
    backup: Path | None = None
    swapped_out = False
    try:
        _sweep_stale_master_temps(bundle)
        _check_bundle_tree(bundle)
        from_version, changed, hashes = _prepare_bundle_changes(
            bundle, target_version, migrations, document_migrators or {})
        if not changed:
            return BundleMigrationReport(bundle, from_version, target_version,
                                         False, None, ())
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = _unique_path(bundle.parent / (
            f"{bundle.name}.backup-schema-v{from_version}-{stamp}"))
        staging = bundle.parent / f".{bundle.name}.migrating-{token[:8]}"
        journal = {
            "bundle": bundle.name,
            "staging": staging.name,
            "backup": backup.name,
            "phase": "staging",
            "from_version": from_version,
            "to_version": target_version,
            "hashes": hashes,
        }

        def hook(phase: str) -> None:
            nonlocal crashed
            if fault_hook is not None:
                try:
                    fault_hook(phase)
                except BaseException:
                    crashed = True
                    raise

        if staging.exists() or staging.is_symlink():
            raise MigrationError(
                f"{staging} existe déjà (orphelin d'un crash ?) ; "
                "migration refusée sans y toucher")
        _write_journal(bundle, journal)
        hook("journal")
        staging_created = True
        shutil.copytree(bundle, staging, symlinks=True)
        for relpath, data in changed.items():
            _check_no_symlink_components(staging, relpath)
            _atomic_write_bytes(staging / relpath, data)
        for relpath, pair in hashes.items():
            actual = _sha256((staging / relpath).read_bytes())
            if actual != pair["after"]:
                raise MigrationError(
                    f"vérification du staging échouée pour {relpath}")
        _fsync_tree(staging)
        journal["phase"] = "staged"
        _write_journal(bundle, journal)
        hook("staged")
        os.rename(bundle, backup)          # ancien bundle = backup entier
        swapped_out = True
        _fsync_dir(bundle.parent)
        journal["phase"] = "swapped-out"
        _write_journal(bundle, journal)
        hook("swapped-out")
        os.rename(staging, bundle)         # nouveau bundle complet en place
        staging = None
        _fsync_dir(bundle.parent)
        hook("swapped-in")
        journal["phase"] = "swapped-in"
        _write_journal(bundle, journal)
        _journal_path(bundle).unlink(missing_ok=True)
        _fsync_dir(bundle.parent)
        migrated = tuple(sorted(r for r in changed if r != OVERLAY_NAME))
        return BundleMigrationReport(bundle, from_version, target_version,
                                     True, backup, migrated)
    except BaseException:
        if crashed:
            raise  # crash simulé : journal/verrou/staging restent, comme en vrai
        # Erreur normale : revenir à l'ancien bundle complet si besoin.
        if swapped_out and backup is not None and not bundle.exists():
            try:
                os.rename(backup, bundle)
                swapped_out = False
                backup = None
            except OSError:
                raise  # journal conservé : recover_bundle tranchera
        if staging_created and staging is not None and staging.exists() \
                and not staging.is_symlink():
            shutil.rmtree(staging, ignore_errors=True)
        if not swapped_out:
            # Confirmer le rollback (rename backup -> bundle) AVANT de
            # retirer le journal : sinon une coupure peut persister la
            # suppression du journal sans le rename, et recover ne
            # verrait plus rien à trancher (bundle « absent »).
            try:
                durability.fsync_dir(bundle.parent)
            except OSError:
                pass  # l'erreur d'origine prime ; journal conservé
                # si ce fsync a échoué avant l'unlink ci-dessous, le
                # pire cas reste un recover idempotent.
            else:
                _journal_path(bundle).unlink(missing_ok=True)
        raise
    finally:
        stack.close()
        if not crashed:
            _release_lock(bundle, token)
        else:
            with _ACTIVE_LOCK:
                _ACTIVE_BUNDLES.discard(bundle.resolve())


# --------------------------------------------------------------------------
# Récupération après crash : décision déterministe par hashes
# --------------------------------------------------------------------------

def _pid_alive(pid: object) -> bool:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if pid == os.getpid():
        return False  # notre propre crash simulé / verrou orphelin local
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _load_journal(bundle: Path) -> dict:
    if _journal_path(bundle).is_symlink():
        raise RecoveryError("journal de migration symbolique refusé")
    journal = parse_document(_journal_path(bundle).read_bytes(),
                             source=str(_journal_path(bundle)))
    staging = journal.get("staging")
    backup = journal.get("backup")
    phase = journal.get("phase")
    # Un journal trafiqué ne doit jamais faire renommer/supprimer autre chose
    # que les dossiers frères prévus par migrate_bundle.
    import re as _re
    if not (isinstance(staging, str)
            and _re.fullmatch(
                _re.escape(f".{bundle.name}.migrating-") + r"[0-9a-f]{8}",
                staging)):
        raise RecoveryError(f"journal de migration suspect (staging) : {staging!r}")
    if not (isinstance(backup, str)
            and _re.fullmatch(
                _re.escape(bundle.name)
                + r"\.backup-schema-v[0-9]+-[0-9]{8}T[0-9]{6}Z(-[0-9]+)?",
                backup)):
        raise RecoveryError(f"journal de migration suspect (backup) : {backup!r}")
    if phase not in ("staging", "staged", "swapped-out", "swapped-in"):
        raise RecoveryError(f"journal de migration suspect (phase) : {phase!r}")
    if journal.get("bundle") != bundle.name \
            or type(journal.get("from_version")) is not int \
            or journal["from_version"] < 1 \
            or type(journal.get("to_version")) is not int \
            or journal["to_version"] < journal["from_version"] \
            or not isinstance(journal.get("hashes"), dict) \
            or not journal["hashes"]:
        raise RecoveryError("journal de migration incomplet")
    for relpath, pair in journal["hashes"].items():
        if relpath != OVERLAY_NAME:
            _validate_relpath(relpath)
        if not isinstance(pair, dict) or set(pair) != {"before", "after"} \
                or not all(isinstance(pair[k], str)
                           and _re.fullmatch(r"[0-9a-f]{64}", pair[k])
                           for k in ("before", "after")):
            raise RecoveryError(
                f"journal de migration suspect (hashes {relpath!r})")
    return journal


def _verify_bundle_state(root: Path, journal: dict, side: str) -> bool:
    """Le dossier contient-il le bundle complet ``side`` (before/after) ?"""
    if root.is_symlink() or not root.is_dir():
        return False
    try:
        overlay = parse_document((root / OVERLAY_NAME).read_bytes(),
                                 source=str(root / OVERLAY_NAME))
        expected = journal["to_version"] if side == "after" \
            else journal["from_version"]
        if schema_version(overlay, source=str(root)) != expected:
            return False
        for relpath, pair in journal["hashes"].items():
            target = root / relpath
            if target.is_symlink():
                return False
            _check_no_symlink_components(root, relpath) \
                if relpath != OVERLAY_NAME else None
            if _sha256(target.read_bytes()) != pair[side]:
                return False
    except (OSError, MigrationError, KeyError, TypeError):
        return False
    return True


def _verify_new_bundle(root: Path, journal: dict) -> bool:
    return _verify_bundle_state(root, journal, "after")


def _remove_staging(staging: Path) -> None:
    if staging.is_symlink():
        staging.unlink()
    elif staging.is_dir():
        shutil.rmtree(staging)


def recover_bundle(bundle: Path) -> RecoveryReport:
    """Tranche après un crash de migration : ancien complet ou nouveau complet.

    Sans journal : rien à faire (verrou orphelin d'un processus mort nettoyé).
    État non tranchable : RecoveryError, rien n'est touché. Pendant une
    migration en cours (même processus ou autre processus vivant) :
    refus, jamais de récupération concurrente qui supprimerait le
    staging sous les pieds du migrateur.
    """
    bundle = Path(bundle)
    if bundle.is_symlink():
        raise RecoveryError(f"{bundle} : bundle symbolique refusé")
    with _ACTIVE_LOCK:
        active = bundle.resolve() in _ACTIVE_BUNDLES
    if active:
        raise MigrationLockError(
            f"{bundle} : migration en cours dans ce processus, "
            "recover refusé pendant la migration")
    lock = _lock_path(bundle)
    if lock.is_symlink():
        raise RecoveryError("verrou de migration symbolique refusé")
    if lock.exists():
        try:
            owner = json.loads(lock.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            owner = {}
        if _pid_alive(owner.get("pid")):
            raise MigrationLockError(
                f"{bundle} : migration en cours dans un autre processus "
                f"(pid {owner.get('pid')})")
    if not _journal_path(bundle).exists() \
            and not _journal_path(bundle).is_symlink():
        lock.unlink(missing_ok=True)
        if bundle.parent.is_dir():
            _fsync_dir(bundle.parent)
        return RecoveryReport(bundle, "none", None)

    journal = _load_journal(bundle)
    staging = bundle.parent / journal["staging"]
    backup = bundle.parent / journal["backup"]
    phase = journal["phase"]

    def finish(action: str, kept_backup: Path | None) -> RecoveryReport:
        _journal_path(bundle).unlink(missing_ok=True)
        lock.unlink(missing_ok=True)
        _fsync_dir(bundle.parent)
        return RecoveryReport(bundle, action, kept_backup)

    if bundle.is_dir():
        # Bundle en place : ancien complet (échange pas commencé) ou
        # nouveau complet (échange terminé, journal pas encore retiré).
        if _verify_bundle_state(bundle, journal, "after"):
            _remove_staging(staging)
            return finish("completed", backup if backup.exists() else None)
        if phase in ("staging", "staged") \
                and _verify_bundle_state(bundle, journal, "before"):
            _remove_staging(staging)
            return finish("discarded-staging", None)
        if _verify_bundle_state(bundle, journal, "before") \
                and not backup.exists() and not backup.is_symlink():
            # Rollback déjà fait (rename backup -> bundle confirmé)
            # mais journal conservé : fsync de nettoyage échoué ou
            # coupure avant son retrait. L'ancien complet est en
            # place et c'est la seule copie : trancher par les
            # hashes, pas par la phase en retard.
            _remove_staging(staging)
            return finish("rolled-back", None)
        raise RecoveryError(
            f"{bundle} présent mais ne correspond ni à l'ancien ni au "
            "nouveau bundle attendus ; rien touché, journal conservé")

    # Bundle absent : crash pendant l'échange. La phase du journal peut
    # retarder d'un rename (crash entre os.rename(bundle, backup) et
    # l'écriture du journal "swapped-out") : on tranche par les hashes,
    # pas par la phase seule.
    if staging.is_dir() and _verify_bundle_state(staging, journal, "after"):
        os.rename(staging, bundle)
        _fsync_dir(bundle.parent)
        return finish("completed", backup if backup.exists() else None)
    if backup.is_dir() and _verify_bundle_state(backup, journal, "before"):
        os.rename(backup, bundle)
        _fsync_dir(bundle.parent)
        _remove_staging(staging)
        return finish("rolled-back", None)
    raise RecoveryError(
        f"ni staging valide ni backup valide pour {bundle} ; "
        "journal conservé, intervention manuelle requise")
