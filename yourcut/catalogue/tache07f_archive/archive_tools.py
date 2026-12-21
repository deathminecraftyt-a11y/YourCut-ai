"""Archivage médias réel (stdlib uniquement) — tâche 7f.

Ids matrice couverts :
- 1199 Recherche par empreinte numérique : index SHA-256 réel d'un arbre de
  fichiers, recherche exacte ou par préfixe (≥ 8 hex), doublons par empreinte.
- 1209 Compression des archives : zip réel (DEFLATED, STORED pour les formats
  déjà compressés), manifeste SHA-256 embarqué, gain mesuré, vérification
  anti zip-bomb (taille décompressée, ratio, traversée, liens symboliques).
- 1212 Contrôle de l'espace de stockage : `shutil.disk_usage` réel + taille
  de l'arbre, seuils d'alerte et verdict pour un besoin en octets donné.
- 1215 Suppression des ressources inutilisées : plan dry-run contre l'ensemble
  des chemins utilisés, exécution seulement sur confirmation explicite, avec
  re-vérification du confinement et mise en corbeille récupérable (pas de
  suppression définitive).
- 1220 Sauvegarde différentielle : complète marquée + différentielle ne
  copiant que les fichiers nouveaux/modifiés vs le manifeste de la complète,
  suppressions consignées ; chaîne complète+différentielle restaurable.
- 1221 Restauration sélective : sous-ensemble de fichiers depuis une
  sauvegarde, SHA-256 revérifié avant et après écriture atomique, refus
  d'écrasement par défaut, le reste de la destination intact.

Garde-fous : aucun shell, chemins relatifs validés (ni absolu ni ``..``),
liens symboliques jamais suivis, écritures temporaires + renommage atomique,
refus d'écrasement par défaut, bornes sur nombre/taille des fichiers.
Portée honnête : arbres de fichiers réels ; pas de branchement MCP/UI ni de
registre d'assets du bundle (zones d'autres tâches).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path, PurePosixPath

MANIFEST_NAME = "_yourcut_manifest.json"
# Formats déjà compressés : les stocker tels quels évite de brûler du CPU
# pour un gain nul ou négatif (plan agent_138 de la matrice).
STORED_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".jpg", ".jpeg", ".png",
               ".gif", ".mp3", ".aac", ".ogg", ".zip", ".gz", ".xz", ".7z"}
_MAX_FILES = 100_000
_MAX_FILE_BYTES = 64 * 1024**3
_CHUNK = 1024 * 1024


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_root(root: Path) -> Path:
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"racine absente ou non dossier : {root}")
    return root.resolve()


def _safe_rel(rel: str) -> str:
    """Valide un chemin relatif POSIX : ni absolu, ni ``..``, ni vide."""
    if not isinstance(rel, str) or not rel or "\\" in rel:
        raise ValueError(f"chemin relatif invalide : {rel!r}")
    parts = PurePosixPath(rel).parts
    if PurePosixPath(rel).is_absolute() or any(p in ("..", "") for p in parts):
        raise ValueError(f"chemin relatif invalide : {rel!r}")
    return "/".join(parts)


def _walk_files(root: Path) -> tuple[list[str], list[str]]:
    """Chemins relatifs triés des fichiers réguliers ; liens symboliques listés à part."""
    files: list[str] = []
    skipped: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames
                             if not (Path(dirpath) / d).is_symlink())
        for name in sorted(filenames):
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink() or not p.is_file():
                skipped.append(rel)
            else:
                files.append(rel)
    if len(files) > _MAX_FILES:
        raise ValueError(f"trop de fichiers : {len(files)} > {_MAX_FILES}")
    return files, skipped


def _atomic_copy(src: Path, dest: Path, expected_sha256: str | None = None) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".yourcut-tmp")
    try:
        shutil.copyfile(src, tmp)
        digest = _sha256(tmp)
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError(f"empreinte incohérente pour {src} : {digest} != {expected_sha256}")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return digest


def _write_manifest(dest_dir: Path, manifest: dict) -> None:
    tmp = dest_dir / (MANIFEST_NAME + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, dest_dir / MANIFEST_NAME)


def _read_manifest(backup_dir: Path) -> dict:
    path = Path(backup_dir) / MANIFEST_NAME
    if not path.is_file():
        raise FileNotFoundError(f"manifeste absent : {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != "yourcut-backup/1" or not isinstance(data.get("files"), dict):
        raise ValueError(f"manifeste invalide : {path}")
    for rel in data["files"]:
        _safe_rel(rel)
    return data


# ---------------------------------------------------------------- 1199
def build_fingerprint_index(root: str | Path) -> dict:
    """Index réel {chemin relatif: {sha256, size}} + liens ignorés."""
    root = _check_root(Path(root))
    files, skipped = _walk_files(root)
    index = {}
    for rel in files:
        p = root / rel
        size = p.stat().st_size
        if size > _MAX_FILE_BYTES:
            raise ValueError(f"fichier trop gros : {rel} ({size} octets)")
        index[rel] = {"sha256": _sha256(p), "size": size}
    return {"root": str(root), "files": index, "skipped_symlinks": skipped}


def search_by_fingerprint(index: dict, query: str) -> list[dict]:
    """Recherche exacte ou par préfixe hex (≥ 8 caractères) dans l'index."""
    q = str(query).strip().lower()
    if len(q) < 8 or len(q) > 64 or any(c not in "0123456789abcdef" for c in q):
        raise ValueError(f"empreinte/préfixe invalide (8-64 hex) : {query!r}")
    return [{"path": rel, **meta} for rel, meta in sorted(index["files"].items())
            if meta["sha256"].startswith(q)]


def find_duplicate_fingerprints(index: dict) -> dict[str, list[str]]:
    """Groupes de chemins partageant la même empreinte (≥ 2 fichiers)."""
    groups: dict[str, list[str]] = {}
    for rel, meta in index["files"].items():
        groups.setdefault(meta["sha256"], []).append(rel)
    return {sha: sorted(paths) for sha, paths in sorted(groups.items()) if len(paths) > 1}


# ---------------------------------------------------------------- 1209
def compress_archive(root: str | Path, dest_zip: str | Path,
                     level: int = 6, overwrite: bool = False) -> dict:
    """Zip réel de l'arbre + manifeste embarqué ; gain mesuré, atomique."""
    root = _check_root(Path(root))
    dest = Path(dest_zip)
    if not 0 <= level <= 9:
        raise ValueError(f"niveau de compression hors [0, 9] : {level}")
    if dest.exists() and not overwrite:
        raise FileExistsError(f"destination existe déjà : {dest}")
    if dest.resolve().is_relative_to(root):
        raise ValueError("l'archive ne peut pas être créée dans l'arbre archivé")
    index = build_fingerprint_index(root)
    manifest = {"format": "yourcut-backup/1", "kind": "archive",
                "files": index["files"]}
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".yourcut-tmp")
    try:
        with zipfile.ZipFile(tmp, "w") as zf:
            for rel, meta in sorted(index["files"].items()):
                method = (zipfile.ZIP_STORED if Path(rel).suffix.lower() in STORED_EXTS
                          else zipfile.ZIP_DEFLATED)
                zf.write(root / rel, rel, compress_type=method, compresslevel=level)
            zf.writestr(MANIFEST_NAME, json.dumps(manifest, sort_keys=True),
                        compress_type=zipfile.ZIP_DEFLATED)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    raw = sum(m["size"] for m in index["files"].values())
    packed = dest.stat().st_size
    return {"archive": str(dest), "files": len(index["files"]),
            "raw_bytes": raw, "archive_bytes": packed,
            "saved_bytes": raw - packed,
            "ratio": (packed / raw) if raw else 1.0,
            "skipped_symlinks": index["skipped_symlinks"]}


def verify_archive(path: str | Path, max_uncompressed: int = 16 * 1024**3,
                   max_ratio: float = 200.0) -> dict:
    """Vérifie une archive avant extraction : traversée, liens, zip-bomb, CRC."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"archive absente : {path}")
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        if len(infos) > _MAX_FILES:
            raise ValueError(f"trop d'entrées : {len(infos)}")
        total = 0
        for info in infos:
            _safe_rel(info.filename.rstrip("/")) if not info.is_dir() else None
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError(f"lien symbolique dans l'archive : {info.filename}")
            total += info.file_size
            if total > max_uncompressed:
                raise ValueError(f"taille décompressée {total} > plafond {max_uncompressed}")
            if info.compress_size and info.file_size / info.compress_size > max_ratio:
                raise ValueError(f"ratio suspect pour {info.filename} "
                                 f"({info.file_size / info.compress_size:.0f} > {max_ratio})")
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"CRC invalide : {bad}")
    return {"archive": str(path), "entries": len(infos),
            "uncompressed_bytes": total, "archive_bytes": path.stat().st_size}


# ---------------------------------------------------------------- 1212
def storage_status(path: str | Path, required_bytes: int = 0,
                   warn_free_pct: float = 20.0) -> dict:
    """Espace réel du volume + taille de l'arbre ; verdict ok/warn/insufficient."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"chemin absent : {path}")
    if required_bytes < 0 or not 0 < warn_free_pct < 100:
        raise ValueError("required_bytes ≥ 0 et warn_free_pct dans (0, 100) exigés")
    usage = shutil.disk_usage(path if path.is_dir() else path.parent)
    tree_bytes = None
    if path.is_dir():
        files, _ = _walk_files(path.resolve())
        tree_bytes = sum((path / rel).stat().st_size for rel in files)
    free_pct = 100.0 * usage.free / usage.total if usage.total else 0.0
    if required_bytes > usage.free:
        verdict = "insufficient"
    elif free_pct < warn_free_pct:
        verdict = "warn"
    else:
        verdict = "ok"
    return {"path": str(path), "total_bytes": usage.total,
            "used_bytes": usage.used, "free_bytes": usage.free,
            "free_pct": round(free_pct, 2), "tree_bytes": tree_bytes,
            "required_bytes": required_bytes, "verdict": verdict}


# ---------------------------------------------------------------- 1215
def plan_unused_cleanup(root: str | Path, used_relpaths) -> dict:
    """Plan dry-run : fichiers de l'arbre absents de l'ensemble utilisé."""
    root = _check_root(Path(root))
    used = {_safe_rel(u) for u in used_relpaths}
    files, skipped = _walk_files(root)
    unused = [rel for rel in files if rel not in used
              and not rel.startswith(".yourcut-trash/")]
    return {"root": str(root), "unused": unused,
            "unused_bytes": sum((root / rel).stat().st_size for rel in unused),
            "used_present": sorted(used & set(files)),
            "used_missing": sorted(used - set(files)),
            "skipped_symlinks": skipped}


def execute_unused_cleanup(root: str | Path, used_relpaths, confirm: bool = False,
                           trash_label: str = "cleanup") -> dict:
    """Déplace les inutilisés en corbeille récupérable ; confirmation exigée.

    Re-vérifie au moment de l'exécution : confinement sous la racine, fichier
    toujours inutilisé, pas de lien symbolique. Rien n'est supprimé.
    """
    if confirm is not True:
        raise PermissionError("confirmation explicite requise (confirm=True)")
    if not trash_label or "/" in trash_label or trash_label in (".", ".."):
        raise ValueError(f"étiquette de corbeille invalide : {trash_label!r}")
    root = _check_root(Path(root))
    plan = plan_unused_cleanup(root, used_relpaths)
    trash = root / ".yourcut-trash" / trash_label
    moved = []
    for rel in plan["unused"]:
        src = (root / rel).resolve()
        if not src.is_relative_to(root) or src.is_symlink() or not src.is_file():
            raise ValueError(f"refus de déplacer hors confinement : {rel}")
        dest = trash / rel
        if dest.exists():
            raise FileExistsError(f"déjà en corbeille : {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dest)
        moved.append(rel)
    return {"moved_to_trash": moved, "trash": str(trash),
            "bytes": plan["unused_bytes"]}


# ------------------------------------------------------- 1220 + 1221
def full_backup(root: str | Path, dest_dir: str | Path,
                overwrite: bool = False) -> dict:
    """Sauvegarde complète marquée (base des différentielles)."""
    root = _check_root(Path(root))
    dest = Path(dest_dir)
    if dest.exists() and any(dest.iterdir()) and not overwrite:
        raise FileExistsError(f"destination non vide : {dest}")
    if dest.resolve().is_relative_to(root):
        raise ValueError("la sauvegarde ne peut pas être dans l'arbre sauvegardé")
    index = build_fingerprint_index(root)
    dest.mkdir(parents=True, exist_ok=True)
    for rel, meta in index["files"].items():
        _atomic_copy(root / rel, dest / rel, meta["sha256"])
    manifest = {"format": "yourcut-backup/1", "kind": "full",
                "files": index["files"]}
    _write_manifest(dest, manifest)
    return {"backup": str(dest), "kind": "full", "files": len(index["files"]),
            "bytes": sum(m["size"] for m in index["files"].values())}


def differential_backup(root: str | Path, base_backup_dir: str | Path,
                        dest_dir: str | Path, overwrite: bool = False) -> dict:
    """Ne copie que les fichiers nouveaux/modifiés vs la complète de base."""
    root = _check_root(Path(root))
    base = _read_manifest(Path(base_backup_dir))
    if base.get("kind") != "full":
        raise ValueError("la base d'une différentielle doit être une sauvegarde complète")
    dest = Path(dest_dir)
    if dest.exists() and any(dest.iterdir()) and not overwrite:
        raise FileExistsError(f"destination non vide : {dest}")
    if dest.resolve().is_relative_to(root):
        raise ValueError("la sauvegarde ne peut pas être dans l'arbre sauvegardé")
    index = build_fingerprint_index(root)
    changed = {rel: meta for rel, meta in index["files"].items()
               if base["files"].get(rel, {}).get("sha256") != meta["sha256"]}
    deleted = sorted(set(base["files"]) - set(index["files"]))
    dest.mkdir(parents=True, exist_ok=True)
    for rel, meta in changed.items():
        _atomic_copy(root / rel, dest / rel, meta["sha256"])
    manifest = {"format": "yourcut-backup/1", "kind": "differential",
                "base_files": len(base["files"]), "files": changed,
                "deleted": deleted,
                "full_state": index["files"]}
    _write_manifest(dest, manifest)
    return {"backup": str(dest), "kind": "differential",
            "copied": sorted(changed), "deleted": deleted,
            "copied_bytes": sum(m["size"] for m in changed.values()),
            "unchanged": len(index["files"]) - len(changed)}


def restore_backup(full_dir: str | Path, dest_dir: str | Path,
                   differential_dir: str | Path | None = None,
                   selection=None, overwrite: bool = False) -> dict:
    """Restaure la chaîne complète (+ différentielle), entière ou sélective.

    Chaque fichier est revérifié par SHA-256 contre le manifeste avant
    écriture atomique ; refus d'écrasement par défaut. En restauration
    entière avec différentielle, les suppressions consignées sont appliquées
    dans la destination ; en sélective, seuls les fichiers choisis bougent.
    """
    full = _read_manifest(Path(full_dir))
    if full.get("kind") != "full":
        raise ValueError("la première sauvegarde doit être une complète")
    # État final : rel -> (dossier source, sha256 attendu)
    state = {rel: (Path(full_dir), m["sha256"]) for rel, m in full["files"].items()}
    deleted: list[str] = []
    if differential_dir is not None:
        diff = _read_manifest(Path(differential_dir))
        if diff.get("kind") != "differential":
            raise ValueError("la seconde sauvegarde doit être une différentielle")
        for rel, m in diff["files"].items():
            state[rel] = (Path(differential_dir), m["sha256"])
        deleted = [_safe_rel(r) for r in diff.get("deleted", [])]
        for rel in deleted:
            state.pop(rel, None)
    if selection is not None:
        wanted = [_safe_rel(s) for s in selection]
        missing = [s for s in wanted if s not in state]
        if missing:
            raise ValueError(f"sélection absente de la sauvegarde : {missing}")
        targets = wanted
    else:
        targets = sorted(state)
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    # Tout valider avant la première écriture.
    for rel in targets:
        src_dir, sha = state[rel]
        src = src_dir / rel
        if not src.is_file() or src.is_symlink():
            raise FileNotFoundError(f"fichier de sauvegarde absent : {src}")
        if _sha256(src) != sha:
            raise ValueError(f"sauvegarde corrompue (empreinte) : {rel}")
        if (dest / rel).exists() and not overwrite:
            raise FileExistsError(f"destination existe déjà : {dest / rel}")
    restored = []
    for rel in targets:
        src_dir, sha = state[rel]
        _atomic_copy(src_dir / rel, dest / rel, sha)
        restored.append(rel)
    removed = []
    if selection is None:
        for rel in deleted:
            target = dest / rel
            if target.is_file() and not target.is_symlink():
                target.unlink()
                removed.append(rel)
    return {"restored": restored, "removed_deleted": removed,
            "selective": selection is not None}
