"""Import d'asset confiné ``yourcut.asset_import`` (lot import, 2026-12-21).

Flux en deux gestes, aucun chemin libre côté IA :

1. **Dépôt par l'utilisateur** (CLI locale ``yourcut import deposit``,
   geste équivalent au sélecteur de fichier) : le fichier choisi est
   copié par hash dans le registre confiné du noyau
   (``yourcut.core.assets.AssetRegistry``, sous
   ``<root>/.yourcut-mcp/asset-registry/``) — type sondé par contenu,
   exécutables/archives refusés, limites de taille par kind, aucun
   chemin stocké ni renvoyé. L'utilisateur reçoit ``asset_id``
   opaque + ``kind`` + ``sha256`` à transmettre à l'IA.
2. **Enregistrement dans le projet** par l'outil MCP
   ``yourcut.asset_import`` (approbation renforcée signée, comme
   ``render_create``) : validation complète **avant** le dépôt de la
   demande (projet, révision, asset déposé pour ce projet, kind et
   hash exacts), puis, après approbation humaine hors MCP, copie
   content-addressed dans ``<bundle>/media/<sha256>.<ext>`` et
   entrée ``assets[]`` du document. Le résultat ne contient aucun
   chemin.

La révision du bundle n'est **pas** incrémentée par l'enregistrement :
elle est synchronisée au journal WritePath (``agent_loop._sync``) et
l'état documentaire (clips/captions/effets) ne change pas ; incrémenter
ici rendrait toute écriture de plan ultérieure « bundle_diverged ».
L'import est journalisé dans ``history.operations`` à révision égale.
Un ré-import du même asset (même id, même hash) est un no-op honnête
``already_imported`` ; même id avec un autre contenu = refus typé.

Kinds bundle (``core.bundle``) ↔ registre : ``video``/``audio``/
``image``/``lut`` identiques, ``texte`` = ``captions`` du registre
(SRT/WebVTT). ``police`` n'a aucun sniff dans le registre : refus
typé avant approbation, jamais un faux import.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
from yourcut.mcp.agent_loop import INBOX_DIRNAME
from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = [
    "AssetImportError", "BUNDLE_KINDS", "deposit", "list_deposited",
    "validate_import", "execute_import",
]

#: Kinds du document bundle acceptés par la spec asset_import.
BUNDLE_KINDS = ("video", "audio", "image", "texte", "lut", "police")
_BUNDLE_TO_REGISTRY = {
    "video": "video", "audio": "audio", "image": "image",
    "lut": "lut", "texte": "captions",
}
_REGISTRY_TO_BUNDLE = {v: k for k, v in _BUNDLE_TO_REGISTRY.items()}
_REGISTRY_DIRNAME = "asset-registry"
_EXT_RE = re.compile(r"^\.[a-z0-9]{2,5}$")
_SHA_RE = re.compile(r"^(?:sha256:)?([0-9a-f]{64})$")


class AssetImportError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR, sans chemin."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _registry(root: str | Path) -> AssetRegistry:
    return AssetRegistry(Path(root) / INBOX_DIRNAME / _REGISTRY_DIRNAME)


def _public(asset, *, bundle_kind: Optional[str] = None) -> dict[str, Any]:
    return {
        "asset_id": asset.asset_id,
        "project_id": asset.project_id,
        "kind": bundle_kind or _REGISTRY_TO_BUNDLE.get(asset.kind),
        "format": asset.format,
        "sha256": asset.sha256,
        "size_bytes": asset.size,
        "display_name": asset.display_name,
    }


def deposit(root: str | Path, project_id: str, source: str | Path,
            *, kind: Optional[str] = None) -> dict[str, Any]:
    """Geste utilisateur local : dépose un fichier dans le registre confiné.

    ``kind`` est le kind bundle déclaré (optionnel si le contenu est
    sans ambiguïté). Retourne les métadonnées publiques à donner à
    l'IA pour ``yourcut.asset_import`` ; jamais de chemin.
    """
    registry_kind = None
    if kind is not None:
        if kind == "police":
            raise AssetImportError(
                "write_not_available",
                "Import de police non branché : aucun sniff de police "
                "dans le registre d'assets du noyau.")
        registry_kind = _BUNDLE_TO_REGISTRY.get(kind)
        if registry_kind is None:
            raise AssetImportError(
                "invalid_argument",
                f"kind inconnu : {kind!r} (attendu : "
                + "/".join(BUNDLE_KINDS) + ").")
    try:
        asset = _registry(root).import_asset(
            source, project_id=project_id,
            approval=ImportApproval.by_user(), kind=registry_kind)
    except AssetError as exc:
        raise AssetImportError(exc.code, str(exc)) from None
    if asset.kind not in _REGISTRY_TO_BUNDLE:
        raise AssetImportError(
            "kind_mismatch",
            f"Contenu de kind registre {asset.kind!r} sans équivalent "
            "asset de bundle : dépôt refusé pour asset_import.")
    payload = _public(asset)
    payload["next_step_fr"] = (
        "Transmettre asset_id, kind et sha256 à l'IA, qui appelle "
        "yourcut.asset_import (approbation renforcée signée) pour "
        "enregistrer l'asset dans le projet.")
    return payload


def list_deposited(root: str | Path,
                   project_id: str) -> list[dict[str, Any]]:
    """Assets déposés pour un projet (métadonnées publiques seulement)."""
    try:
        assets = _registry(root).list_assets(project_id=project_id)
    except AssetError as exc:
        raise AssetImportError(exc.code, str(exc)) from None
    return [_public(a) for a in assets
            if a.kind in _REGISTRY_TO_BUNDLE]


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    try:
        return _find_bundle(root, project_id)
    except CanonicalToolError as exc:
        raise AssetImportError(exc.code, exc.message_fr) from None


def validate_import(root: str | Path,
                    params: Mapping[str, Any]) -> dict[str, Any]:
    """Validation métier complète avant toute demande d'approbation.

    Retourne les paramètres exacts figés dans la demande signée.
    Lève :class:`AssetImportError` typée ; rien n'est modifié.
    """
    root = Path(root)
    project_id = params["project_id"]
    asset_id = params["asset_id"]
    kind = params["kind"]
    match = _SHA_RE.match(str(params.get("sha256") or ""))
    if match is None:
        raise AssetImportError(
            "invalid_argument", "sha256 : 64 hexadécimaux requis.")
    sha256 = match.group(1)
    if kind == "police":
        raise AssetImportError(
            "write_not_available",
            "yourcut.asset_import kind=police : aucun sniff de "
            "police dans le registre d'assets ; rien n'est importé, "
            "aucune approbation n'est demandée.")
    registry_kind = _BUNDLE_TO_REGISTRY.get(kind)
    if registry_kind is None:
        raise AssetImportError(
            "invalid_argument", f"kind inconnu : {kind!r}.")
    _bundle_dir, doc = _bundle(root, project_id)
    if doc.get("revision") != params["expected_revision"]:
        raise AssetImportError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {params['expected_revision']} : "
            "relire le projet et refaire la demande.")
    existing = next(
        (a for a in doc.get("assets") or []
         if isinstance(a, dict) and a.get("id") == asset_id), None)
    if existing is not None and (
            existing.get("kind") != kind
            or str(existing.get("sha256") or "").removeprefix(
                "sha256:") != sha256):
        raise AssetImportError(
            "asset_conflict",
            f"Asset {asset_id} déjà présent dans le projet avec un "
            "autre kind/hash : refusé plutôt qu'écrasé.")
    try:
        asset = _registry(root).get(asset_id, project_id=project_id)
    except AssetError:
        # Forgé, d'un autre projet, jamais déposé : même refus
        # générique (pas d'énumération), aucune demande déposée.
        raise AssetImportError(
            "asset_not_found",
            f"Asset {asset_id} non déposé pour ce projet : "
            "l'utilisateur dépose d'abord le fichier via la CLI "
            "locale (yourcut import deposit). Rien n'est importé, "
            "aucune approbation n'est demandée.") from None
    if asset.revoked:
        raise AssetImportError(
            "asset_not_found",
            f"Asset {asset_id} révoqué ou introuvable pour ce "
            "projet : rien n'est importé.")
    if asset.kind != registry_kind:
        raise AssetImportError(
            "asset_kind_mismatch",
            f"Asset {asset_id} déposé en kind "
            f"{_REGISTRY_TO_BUNDLE.get(asset.kind, asset.kind)!r}, "
            f"déclaré {kind!r} : refusé.")
    if asset.sha256 != sha256:
        raise AssetImportError(
            "asset_hash_mismatch",
            f"Hash déclaré différent du contenu déposé pour "
            f"{asset_id} : refusé, rien n'est importé.")
    # Pas de flag d'état ici : ces paramètres sont figés dans
    # l'empreinte d'approbation/idempotence, un rejeu après import
    # doit produire exactement les mêmes.
    return {
        "project_id": project_id,
        "asset_id": asset_id,
        "kind": kind,
        "sha256": sha256,
        "expected_revision": params["expected_revision"],
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _publish_media(bundle: Path, source: Path, sha256: str,
                   ext: str) -> str:
    """Copie content-addressed dans media/, jamais d'écrasement."""
    media_dir = bundle / "media"
    if media_dir.is_symlink():
        raise AssetImportError(
            "invalid_bundle", "Dossier media du bundle symbolique : refusé.")
    media_dir.mkdir(parents=True, exist_ok=True)
    if media_dir.is_symlink() or not media_dir.is_dir():
        raise AssetImportError(
            "invalid_bundle", "Dossier media du bundle invalide : refusé.")
    final = media_dir / f"{sha256}{ext}"
    if final.is_symlink():
        raise AssetImportError(
            "invalid_bundle", "Média cible symbolique dans le bundle : refusé.")
    if final.is_file():
        if _sha256_file(final) != sha256:
            raise AssetImportError(
                "asset_hash_mismatch",
                "Média déjà présent dans le bundle avec un hash "
                "différent de son nom : refusé plutôt qu'écrasé.")
        return f"media/{final.name}"
    fd, tmp_name = tempfile.mkstemp(dir=str(media_dir),
                                    prefix=".import-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            shutil.copyfileobj(inp, out, length=1 << 20)
            out.flush()
            os.fsync(out.fileno())
        if _sha256_file(Path(tmp_name)) != sha256:
            raise AssetImportError(
                "asset_hash_mismatch",
                "Copie d'import altérée (hash différent) : refusée.")
        try:
            os.link(tmp_name, final)  # jamais d'écrasement
        except FileExistsError:
            if _sha256_file(final) != sha256:
                raise AssetImportError(
                    "asset_hash_mismatch",
                    "Média cible apparu pendant l'import avec un "
                    "hash différent : refusé.") from None
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return f"media/{final.name}"


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    data = (json.dumps(payload, ensure_ascii=False, indent=2,
                       sort_keys=True, allow_nan=False) + "\n"
            ).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.",
                                    suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def execute_import(root: str | Path,
                   clean: Mapping[str, Any]) -> dict[str, Any]:
    """Exécuteur post-approbation signée : enregistre l'asset déposé.

    Revalide tout (l'état a pu changer entre demande et approbation),
    copie le média dans le bundle et ajoute l'entrée ``assets[]`` à
    révision égale (voir docstring du module). Aucun chemin renvoyé.
    """
    root = Path(root)
    clean = validate_import(root, clean)
    bundle, doc = _bundle(root, clean["project_id"])
    try:
        asset = _registry(root).get(
            clean["asset_id"], project_id=clean["project_id"])
        stored = _registry(root).resolve_for_engine(
            clean["asset_id"], project_id=clean["project_id"])
    except AssetError as exc:
        raise AssetImportError(
            "asset_not_found",
            f"Asset {clean['asset_id']} indisponible au moment de "
            "l'exécution : rien n'est importé.") from exc
    ext = stored.suffix.lower()
    if not _EXT_RE.match(ext):
        raise AssetImportError(
            "invalid_bundle", "Extension canonique du dépôt invalide.")
    relative = _publish_media(bundle, stored, clean["sha256"], ext)
    already_imported = any(
        isinstance(a, dict) and a.get("id") == clean["asset_id"]
        for a in doc.get("assets") or [])
    result = {
        "project_id": clean["project_id"],
        "asset_id": clean["asset_id"],
        "kind": clean["kind"],
        "format": asset.format,
        "sha256": clean["sha256"],
        "size_bytes": asset.size,
        "revision": doc.get("revision"),
        "already_imported": already_imported,
    }
    if already_imported:
        result["message_fr"] = (
            "Asset déjà enregistré dans le projet (même id, même "
            "hash) : aucun doublon créé.")
        return result
    out = copy.deepcopy(doc)
    assets = out.get("assets")
    if not isinstance(assets, list):
        assets = []
        out["assets"] = assets
    assets.append({
        "id": clean["asset_id"],
        "kind": clean["kind"],
        "sha256": clean["sha256"],
        "paths": [relative],
        "probe": {"format": asset.format, "size_bytes": asset.size,
                  "source": "asset_import"},
        "rights": {"licence": asset.licence} if asset.licence else {},
    })
    history = out.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_import_{clean['asset_id'][-12:]}",
            "revision_after": doc.get("revision"),
            "label": f"Import asset {clean['asset_id']} "
                     f"({clean['kind']})",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    _atomic_write_json(bundle / "yourcut.json", out)
    result["message_fr"] = (
        "Asset enregistré dans le projet : visible via asset_list / "
        "asset_probe, utilisable par clip.add (plan approuvé).")
    return result
