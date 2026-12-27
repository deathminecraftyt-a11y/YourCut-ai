"""Sauvegarde externe du projet (lot 29, id 32, aucun nouvel outil).

Branché sur ``yourcut.project_snapshot`` étendu
(``destination="external"`` + ``destination_id`` opaque) :
l'utilisateur/hôte configure la racine externe hors MCP par
``YOURCUT_EXTERNAL_BACKUP_ROOT`` (disque externe, dossier synchronisé
choisi par lui) ; l'IA ne donne jamais de chemin, seulement un
identifiant de destination. Sans racine configurée : refus typé
avant approbation, rien n'est écrit. Copie atomique du bundle
(document + médias + historique), manifeste SHA-256 par fichier,
relecture de vérification, jamais d'écrasement (rejeu idempotent
si manifeste identique). Aucun cloud, aucun réseau.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = ["BackupError", "validate_external_backup",
           "execute_external_backup", "ENV_EXTERNAL_ROOT"]

ENV_EXTERNAL_ROOT = "YOURCUT_EXTERNAL_BACKUP_ROOT"
_DESTINATION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_MAX_FILES = 10000
_MAX_BYTES = 2 * 1024 * 1024 * 1024
_SKIP_DIRS = {".yourcut-mcp", "__pycache__"}


class BackupError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _external_root() -> Path:
    raw = os.environ.get(ENV_EXTERNAL_ROOT, "").strip()
    if not raw:
        raise BackupError(
            "destination_not_configured",
            "Sauvegarde externe : aucune destination externe "
            "configurée par l'utilisateur sur l'appareil "
            f"({ENV_EXTERNAL_ROOT}) ; rien n'est écrit, aucune "
            "approbation n'est demandée.")
    root = Path(raw)
    if not root.is_dir() or root.is_symlink():
        raise BackupError(
            "destination_not_configured",
            "Sauvegarde externe : destination externe configurée "
            "introuvable ou symbolique ; rien n'est écrit.")
    return root


def validate_external_backup(root: str | Path,
                             params: Mapping[str, Any]) -> dict:
    """Validation complète avant approbation ; paramètres figés."""
    destination_id = params.get("destination_id")
    if not isinstance(destination_id, str) or not _DESTINATION_RE.match(
            destination_id):
        raise BackupError(
            "invalid_argument",
            "destination_id : identifiant opaque requis "
            "(lettres/chiffres/-/_ , jamais un chemin).")
    label = params.get("label")
    if not isinstance(label, str) or not _LABEL_RE.match(label):
        raise BackupError(
            "invalid_argument", "label : étiquette bornée requise.")
    _external_root()
    try:
        _bundle, doc = _find_bundle(Path(root), params["project_id"])
    except CanonicalToolError as exc:
        raise BackupError(exc.code, exc.message_fr) from None
    if doc.get("revision") != params["expected_revision"]:
        raise BackupError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {params['expected_revision']} : "
            "relire le projet et refaire la demande.")
    return {
        "project_id": params["project_id"],
        "expected_revision": params["expected_revision"],
        "label": label,
        "destination": "external",
        "destination_id": destination_id,
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _bundle_files(bundle: Path) -> list[Path]:
    files = []
    total = 0
    for path in sorted(bundle.rglob("*")):
        rel = path.relative_to(bundle)
        if any(part in _SKIP_DIRS for part in rel.parts):
            continue
        if path.is_symlink():
            raise BackupError(
                "invalid_bundle",
                "Bundle avec lien symbolique : sauvegarde externe "
                "refusée plutôt que suivie.")
        if path.is_dir():
            continue
        if not path.is_file():
            continue
        files.append(path)
        total += path.stat().st_size
        if len(files) > _MAX_FILES or total > _MAX_BYTES:
            raise BackupError(
                "backup_too_large",
                "Sauvegarde externe hors bornes "
                f"({_MAX_FILES} fichiers / 2 Gio) : refusée.")
    if not any(p.name == "yourcut.json" for p in files):
        raise BackupError(
            "invalid_bundle", "Bundle sans yourcut.json : refusé.")
    return files


def execute_external_backup(root: str | Path,
                            clean: Mapping[str, Any]) -> dict:
    """Exécuteur post-approbation : copie + manifeste + vérification."""
    clean = validate_external_backup(root, clean)
    bundle, doc = _find_bundle(Path(root), clean["project_id"])
    files = _bundle_files(bundle)
    entries = {}
    total = 0
    for path in files:
        rel = path.relative_to(bundle).as_posix()
        size = path.stat().st_size
        entries[rel] = {"sha256": _sha256_file(path), "size_bytes": size}
        total += size
    manifest = {
        "format": "yourcut.external-backup/1",
        "project_id": clean["project_id"],
        "label": clean["label"],
        "revision": doc.get("revision"),
        "destination_id": clean["destination_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": entries,
        "total_bytes": total,
    }
    manifest_bytes = (json.dumps(
        {k: v for k, v in manifest.items() if k != "created_at"},
        ensure_ascii=False, sort_keys=True).encode("utf-8"))
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    backup_id = (f"{clean['label']}-rev{doc.get('revision')}"
                 f"-{manifest_sha[:12]}")
    dest_dir = _external_root() / clean["destination_id"]
    if dest_dir.is_symlink():
        raise BackupError(
            "destination_not_configured",
            "Destination externe symbolique : refusée.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / backup_id
    result = {
        "project_id": clean["project_id"],
        "revision": doc.get("revision"),
        "destination": "external",
        "destination_id": clean["destination_id"],
        "backup_id": backup_id,
        "files": len(entries),
        "total_bytes": total,
        "manifest_sha256": manifest_sha,
        "verified": True,
    }
    if final.is_dir():
        existing = final / "backup-manifest.json"
        try:
            old = json.loads(existing.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = None
        if old and old.get("manifest_sha256") == manifest_sha:
            return {**result, "replayed": True,
                    "message_fr": "Sauvegarde externe déjà présente "
                                  "(même manifeste) : aucun "
                                  "écrasement, aucun doublon."}
        raise BackupError(
            "backup_exists",
            "Sauvegarde externe déjà présente avec un autre "
            "contenu : refusée plutôt qu'écrasée.")
    tmp = Path(tempfile.mkdtemp(dir=str(dest_dir),
                                 prefix=".backup-"))
    try:
        for path in files:
            rel = path.relative_to(bundle)
            target = tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if _sha256_file(target) != entries[rel.as_posix()]["sha256"]:
                raise BackupError(
                    "backup_verify_failed",
                    "Copie externe altérée (hash différent) : "
                    "sauvegarde abandonnée, rien n'est publié.")
        manifest_out = {**manifest, "backup_id": backup_id,
                        "manifest_sha256": manifest_sha}
        (tmp / "backup-manifest.json").write_text(
            json.dumps(manifest_out, ensure_ascii=False, indent=2,
                       sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    # Vérification finale relue depuis la destination.
    for rel, meta in entries.items():
        if _sha256_file(final / rel) != meta["sha256"]:
            raise BackupError(
                "backup_verify_failed",
                "Vérification externe échouée après publication.")
    return {**result, "replayed": False,
            "message_fr": "Sauvegarde externe écrite et vérifiée "
                          "par hash (manifeste inclus), hors du "
                          "dossier des projets."}
