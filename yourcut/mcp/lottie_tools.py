"""Outils typés Lottie ``yourcut.lottie_import`` / ``lottie_export`` (L18).

Branchement du moteur EffectCraft réel (``file.importLottie`` /
``file.exportLottie``, crate ``craft-lottie``) derrière deux outils
MCP en approbation renforcée, patron ``asset_import`` /
``export_interchange`` : aucun chemin libre côté IA.

- Import : asset déjà déposé par l'utilisateur (kind ``lottie``,
  sniff contenu JSON Lottie ou dotLottie, voir ``core.assets``),
  désigné par ``asset_id`` + ``sha256`` exacts. Le fichier est copié
  dans un répertoire de travail confiné du bundle (les images
  embarquées que le moteur écrit à côté de la source y restent),
  puis importé dans le projet EffectCraft du bundle
  (``<bundle>/effectcraft/project.ecproj``, créé au premier import,
  jamais écrasé en place : copie temporaire + remplacement atomique
  seulement si le moteur réussit). Retour : ``comp_id`` opaque
  (``comp_<id moteur>``), nombre d'items, ``warnings`` moteur.
- Export : composition du projet EffectCraft du bundle (``comp_id``
  optionnel, absent = composition active du moteur) vers
  ``<bundle>/exports/`` en JSON Lottie ou dotLottie. Retour :
  ``export_id`` + ``sha256`` + ``bytes`` + ``warnings``, jamais de
  chemin ni de contenu. Jamais d'écrasement : nom unique par export.

Binaire : ``effectcraft-cli`` explicite seulement —
``$YOURCUT_EFFECTCRAFT_CLI`` (chemin absolu, nom exact) ou PATH.
Absent = refus typé ``write_not_available`` avant toute demande
d'approbation, jamais un faux succès. Le rendu visuel d'une comp
importée dans la timeline YourCut n'est pas promis ici (chantier
compositing L17) : import/export Lottie seulement.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import io
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.core.assets import AssetError, AssetRegistry
from yourcut.mcp.agent_loop import INBOX_DIRNAME
from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = [
    "LottieToolError", "validate_lottie_import", "execute_lottie_import",
    "validate_lottie_export", "execute_lottie_export",
    "lottie_metadata",
]

_SHA_RE = re.compile(r"^(?:sha256:)?([0-9a-f]{64})$")
_COMP_RE = re.compile(r"^comp_([0-9]{1,18})$")
_TIMEOUT_S = 120
_LOCK = threading.Lock()


class LottieToolError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR, sans chemin."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _binary() -> str:
    raw = os.environ.get("YOURCUT_EFFECTCRAFT_CLI")
    if raw:
        path = Path(raw)
        if (path.is_absolute() and path.name == "effectcraft-cli"
                and path.is_file() and os.access(path, os.X_OK)):
            return str(path)
        raise LottieToolError(
            "write_not_available",
            "YOURCUT_EFFECTCRAFT_CLI ne désigne pas un binaire "
            "effectcraft-cli exécutable : rien n'est exécuté, "
            "aucune approbation n'est demandée.")
    found = shutil.which("effectcraft-cli")
    if found is None:
        raise LottieToolError(
            "write_not_available",
            "Moteur EffectCraft (effectcraft-cli) introuvable sur "
            "cette machine : import/export Lottie non branché ici, "
            "rien n'est exécuté, aucune approbation n'est demandée.")
    return found


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    try:
        return _find_bundle(root, project_id)
    except CanonicalToolError as exc:
        raise LottieToolError(exc.code, exc.message_fr) from None


def _check_revision(doc: Mapping[str, Any], params: Mapping[str, Any],
                    tool: str) -> None:
    if doc.get("revision") != params["expected_revision"]:
        raise LottieToolError(
            "revision_conflict",
            f"{tool} : révision du projet {doc.get('revision')!r} "
            f"différente de expected_revision "
            f"{params['expected_revision']} : relire le projet et "
            "refaire la demande.")


def _registry(root: Path) -> AssetRegistry:
    return AssetRegistry(root / INBOX_DIRNAME / "asset-registry")


def _project_file(bundle: Path) -> Path:
    return bundle / "effectcraft" / "project.ecproj"


def _run_engine(binary: str, args: list[str], cwd: Path) -> dict:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": str(cwd), "TMPDIR": str(cwd)}
    try:
        proc = subprocess.run(
            [binary, *args], cwd=str(cwd), env=env, shell=False,
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise LottieToolError(
            "engine_failed",
            "Moteur EffectCraft : lancement impossible ou délai "
            "dépassé ; rien n'est publié.") from None
    if proc.returncode != 0:
        raise LottieToolError(
            "engine_failed",
            "Moteur EffectCraft : la commande Lottie a échoué "
            f"(code {proc.returncode}) ; rien n'est publié, "
            "aucun succès partiel annoncé.")
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise LottieToolError(
            "engine_failed",
            "Moteur EffectCraft : sortie illisible ; rien n'est "
            "publié.") from None
    if isinstance(payload, dict) and isinstance(
            payload.get("result"), dict):
        payload = payload["result"]
    if not isinstance(payload, dict):
        raise LottieToolError(
            "engine_failed",
            "Moteur EffectCraft : résultat inattendu ; rien n'est "
            "publié.")
    return payload


def _warnings(payload: Mapping[str, Any], bundle: Path) -> list[str]:
    raw = payload.get("warnings") or []
    out = []
    for item in raw if isinstance(raw, list) else []:
        text = str(item).replace(str(bundle), "<bundle>")
        out.append(text[:500])
    return out



def lottie_metadata(data: bytes, fmt: str) -> dict:
    """Lot26 (1321) : métadonnées Lottie relues localement, bornées.

    JSON direct ou dotLottie (zip : manifest + 1re animation,
    tailles bornées, aucun chemin extrait). Refus typé si le
    contenu n'est pas une animation Lottie lisible.
    """
    if len(data) > 20 * 1024 * 1024:
        raise LottieToolError("lottie_too_large",
                              "Fichier Lottie trop gros (>20 Mio).")
    doc = None
    if fmt == "dotlottie":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = [n for n in archive.namelist()
                         if n.startswith("animations/")
                         and n.endswith(".json")]
                if not names:
                    raise LottieToolError(
                        "lottie_invalid",
                        "dotLottie sans animations/*.json.")
                info = archive.getinfo(names[0])
                if info.file_size > 20 * 1024 * 1024:
                    raise LottieToolError(
                        "lottie_too_large",
                        "Animation dotLottie trop grosse.")
                doc = json.loads(archive.read(names[0]).decode(
                    "utf-8"))
        except LottieToolError:
            raise
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile,
                KeyError) as exc:
            raise LottieToolError(
                "lottie_invalid",
                f"dotLottie illisible : {type(exc).__name__}.") from None
    else:
        try:
            doc = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise LottieToolError(
                "lottie_invalid", "Lottie JSON illisible.") from None
    if not isinstance(doc, dict) or not isinstance(
            doc.get("layers"), list):
        raise LottieToolError(
            "lottie_invalid",
            "Contenu sans layers : pas une animation Lottie.")
    fr = doc.get("fr") if isinstance(doc.get("fr"), (int, float)) \
        and not isinstance(doc.get("fr"), bool) else None
    ip, op = doc.get("ip"), doc.get("op")
    duration = None
    if fr and isinstance(ip, (int, float)) and isinstance(
            op, (int, float)) and op > ip:
        duration = round((op - ip) / fr, 6)
    return {"name": str(doc.get("nm") or "")[:120] or None,
            "version": str(doc.get("v") or "")[:32] or None,
            "width": doc.get("w"), "height": doc.get("h"),
            "frame_rate": fr, "in_frame": ip, "out_frame": op,
            "duration_s": duration,
            "layers": len(doc["layers"]),
            "assets": len(doc.get("assets") or [])
            if isinstance(doc.get("assets"), list) else 0}

# -- import ------------------------------------------------------------------

def validate_lottie_import(root: str | Path,
                           params: Mapping[str, Any]) -> dict[str, Any]:
    """Validation complète avant demande d'approbation renforcée."""
    root = Path(root)
    match = _SHA_RE.match(str(params.get("sha256") or ""))
    if match is None:
        raise LottieToolError(
            "invalid_argument", "sha256 : 64 hexadécimaux requis.")
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params, "lottie_import")
    try:
        asset = _registry(root).get(
            params["asset_id"], project_id=params["project_id"])
    except AssetError:
        raise LottieToolError(
            "asset_not_found",
            f"Asset {params['asset_id']} non déposé pour ce projet : "
            "l'utilisateur dépose d'abord le fichier Lottie via la "
            "CLI locale (yourcut import deposit --kind lottie). "
            "Rien n'est importé, aucune approbation n'est demandée."
        ) from None
    if asset.revoked or asset.kind != "lottie":
        raise LottieToolError(
            "asset_kind_mismatch",
            f"Asset {params['asset_id']} déposé en kind "
            f"{asset.kind!r}, kind 'lottie' requis : refusé.")
    if asset.sha256 != match.group(1):
        raise LottieToolError(
            "asset_hash_mismatch",
            "Hash déclaré différent du contenu déposé : refusé, "
            "rien n'est importé.")
    # Lot26 : préflight métadonnées sur le fichier déposé confiné,
    # figé dans les paramètres approuvés ; moteur vérifié ensuite
    # (refus write_not_available sans approbation s'il est absent),
    # sauf wave3-lot19 local=true (1321) : import local dans le
    # bundle, sans moteur EffectCraft.
    try:
        source = _registry(root).resolve_for_engine(
            params["asset_id"], project_id=params["project_id"])
        metadata = lottie_metadata(source.read_bytes(), asset.format)
    except LottieToolError:
        raise
    except Exception as exc:
        raise LottieToolError(
            "asset_not_found",
            f"Asset Lottie illisible ({type(exc).__name__}).") from None
    local = params.get("local") is True
    if params.get("local") is not None \
            and not isinstance(params.get("local"), bool):
        raise LottieToolError(
            "invalid_argument", "local : booléen requis.")
    if not local:
        _binary()
    return {"project_id": params["project_id"],
            "expected_revision": params["expected_revision"],
            "asset_id": params["asset_id"],
            "sha256": match.group(1), "local": local,
            "format": asset.format, "metadata": metadata}


def _save_bundle_doc(bundle: Path, doc: dict, label: str) -> int:
    revision = doc.get("revision")
    new_revision = revision + 1 if isinstance(revision, int) \
        else revision
    doc["revision"] = new_revision
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_lot19_{uuid.uuid4().hex[:8]}",
            "revision_after": new_revision, "label": label})
    target = bundle / "yourcut.json"
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, target)
    return new_revision


def _execute_lottie_import_local(root: Path,
                                 params: Mapping[str, Any]) -> dict:
    """1321 wave3-lot19 : import Lottie local dans le bundle.

    Copie confinée media/lottie-<sha>.<ext> vérifiée par hash +
    asset kind=animation (format + métadonnées mesurées) dans le
    document du projet. Aucun moteur EffectCraft, aucun rendu
    promis (timeline_render reste le rendu local 1323).
    """
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params, "lottie_import")
    registry = _registry(root)
    try:
        asset = registry.get(params["asset_id"],
                             project_id=params["project_id"])
        source = registry.resolve_for_engine(
            params["asset_id"], project_id=params["project_id"])
    except AssetError as exc:
        raise LottieToolError(
            "asset_not_found",
            f"Asset Lottie introuvable ou altéré ({exc.code}) : "
            "rien n'est importé.") from None
    if asset.kind != "lottie" or asset.sha256 != params["sha256"]:
        raise LottieToolError(
            "asset_hash_mismatch",
            "Asset Lottie différent des paramètres approuvés : "
            "refusé, rien n'est importé.")
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != params["sha256"]:
        raise LottieToolError(
            "asset_hash_mismatch",
            "Contenu déposé altéré : refusé, rien n'est importé.")
    metadata = lottie_metadata(data, asset.format)
    ext = "lottie" if asset.format == "dotlottie" else "json"
    relative = f"media/lottie-{params['sha256'][:16]}.{ext}"
    target = bundle / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or hashlib.sha256(
            target.read_bytes()).hexdigest() != params["sha256"]:
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)
    bundle_asset_id = f"asset_lottie_{params['sha256'][:16]}"
    assets = doc.setdefault("assets", [])
    entry = next((a for a in assets if isinstance(a, dict)
                  and a.get("id") == bundle_asset_id), None)
    if entry is None:
        entry = {"id": bundle_asset_id}
        assets.append(entry)
    entry.update({
        "kind": "animation", "format": asset.format,
        "display_name": metadata.get("name")
        or f"Lottie {params['asset_id']}",
        "sha256": params["sha256"], "paths": [relative],
        "probe": {"source": "lottie_import_local",
                  "lottie": metadata}})
    revision = _save_bundle_doc(
        bundle, doc, "Import Lottie local (1321)")
    return {"project_id": params["project_id"],
            "asset_id": params["asset_id"],
            "bundle_asset_id": bundle_asset_id,
            "format": asset.format, "local": True,
            "engine_used": False, "metadata": metadata,
            "sha256": params["sha256"], "bytes": len(data),
            "revision": revision,
            "message_fr": "Animation Lottie importée localement "
                          "dans le bundle (asset animation + "
                          "métadonnées mesurées), sans moteur "
                          "EffectCraft ; exporter avec "
                          "yourcut.lottie_export local=true + "
                          "bundle_asset_id, rendre dans la "
                          "timeline avec timeline_render=true."}


def execute_lottie_import(root: str | Path,
                          params: Mapping[str, Any]) -> dict[str, Any]:
    """Après approbation renforcée : import moteur réel, atomique."""
    root = Path(root)
    if params.get("local") is True:
        return _execute_lottie_import_local(root, params)
    binary = _binary()
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params, "lottie_import")
    registry = _registry(root)
    try:
        asset = registry.get(params["asset_id"],
                             project_id=params["project_id"])
        source = registry.resolve_for_engine(
            params["asset_id"], project_id=params["project_id"])
    except AssetError as exc:
        raise LottieToolError(
            "asset_not_found",
            f"Asset Lottie introuvable ou altéré ({exc.code}) : "
            "rien n'est importé.") from None
    if asset.kind != "lottie" or asset.sha256 != params["sha256"]:
        raise LottieToolError(
            "asset_hash_mismatch",
            "Asset Lottie différent des paramètres approuvés : "
            "refusé, rien n'est importé.")
    ext = "lottie" if asset.format == "dotlottie" else "json"
    with _LOCK:
        work_root = bundle / "effectcraft"
        work = work_root / "work" / params["sha256"][:16]
        work.mkdir(parents=True, exist_ok=True)
        staged = work / f"input.{ext}"
        shutil.copyfile(source, staged)
        project = _project_file(bundle)
        tmp_project = work_root / f".tmp-{uuid.uuid4().hex[:12]}.ecproj"
        try:
            if project.is_file():
                shutil.copyfile(project, tmp_project)
                args = ["--project", str(tmp_project), "exec",
                        "file.importLottie", "--params",
                        json.dumps({"path": str(staged)}),
                        "--save", "--json"]
            else:
                args = ["--empty", "exec", "file.importLottie",
                        "--params", json.dumps({"path": str(staged)}),
                        "--save-as", str(tmp_project), "--json"]
            payload = _run_engine(binary, args, work_root)
            comp = payload.get("comp")
            if not isinstance(comp, int) or isinstance(comp, bool):
                raise LottieToolError(
                    "engine_failed",
                    "Moteur EffectCraft : import sans composition "
                    "retournée ; projet inchangé.")
            os.replace(tmp_project, project)
        finally:
            tmp_project.unlink(missing_ok=True)
    items = payload.get("items") or []
    return {"project_id": params["project_id"],
            "asset_id": params["asset_id"],
            "format": asset.format,
            "comp_id": f"comp_{comp}",
            "metadata": params.get("metadata"),
            "items_count": len(items) if isinstance(items, list) else 0,
            "warnings": _warnings(payload, bundle),
            "message_fr": "Animation Lottie importée dans le projet "
                          "EffectCraft du bundle ; exporter avec "
                          "yourcut.lottie_export (comp_id ci-dessus)."}


# -- export ------------------------------------------------------------------

def _local_lottie_entry(bundle: Path, doc: Mapping[str, Any],
                        bundle_asset_id: Any) -> tuple[dict, Path]:
    entry = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict)
                  and a.get("id") == bundle_asset_id
                  and a.get("kind") == "animation"), None)
    if entry is None:
        raise LottieToolError(
            "asset_not_found",
            "bundle_asset_id inconnu ou pas une animation Lottie "
            "importée localement : importer d'abord avec "
            "yourcut.lottie_import local=true. Rien n'est "
            "exporté, aucune approbation n'est demandée.")
    paths = entry.get("paths") or []
    relative = paths[0] if paths else ""
    if not isinstance(relative, str) or ".." in Path(
            relative).parts or Path(relative).is_absolute():
        raise LottieToolError(
            "asset_not_found",
            "Asset Lottie local sans fichier confiné valide.")
    source = bundle / relative
    if not source.is_file():
        raise LottieToolError(
            "asset_not_found",
            "Fichier Lottie local absent du bundle : rien n'est "
            "exporté.")
    return entry, source


def validate_lottie_export(root: str | Path,
                           params: Mapping[str, Any]) -> dict[str, Any]:
    root = Path(root)
    if params.get("local") is not None \
            and not isinstance(params.get("local"), bool):
        raise LottieToolError(
            "invalid_argument", "local : booléen requis.")
    if params.get("local") is True:
        # 1322 wave3-lot19 : export local depuis l'asset importé,
        # sans moteur EffectCraft.
        if params.get("format") not in ("json", "lottie"):
            raise LottieToolError(
                "invalid_argument",
                "format : 'json' ou 'lottie' requis.")
        bundle, doc = _bundle(root, params["project_id"])
        _check_revision(doc, params, "lottie_export")
        entry, source = _local_lottie_entry(
            bundle, doc, params.get("bundle_asset_id"))
        metadata = lottie_metadata(
            source.read_bytes(),
            "dotlottie" if entry.get("format") == "dotlottie"
            else "lottie-json")
        return {"project_id": params["project_id"],
                "expected_revision": params["expected_revision"],
                "format": params["format"], "local": True,
                "bundle_asset_id": entry["id"],
                "source_sha256": entry.get("sha256"),
                "metadata": metadata}
    _binary()
    fmt = params.get("format")
    if fmt not in ("json", "lottie"):
        raise LottieToolError(
            "invalid_argument",
            "format : 'json' (Lottie JSON) ou 'lottie' (dotLottie) "
            "requis.")
    comp_id: Optional[str] = params.get("comp_id")
    if comp_id is not None and not _COMP_RE.match(str(comp_id)):
        raise LottieToolError(
            "invalid_argument",
            "comp_id : identifiant opaque comp_<n> retourné par "
            "lottie_import requis.")
    for key in ("include_expressions", "text_as_shapes"):
        if key in params and not isinstance(params[key], bool):
            raise LottieToolError(
                "invalid_argument", f"{key} : booléen requis.")
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params, "lottie_export")
    if not _project_file(bundle).is_file():
        raise LottieToolError(
            "lottie_project_missing",
            "Aucun projet EffectCraft dans ce bundle : importer "
            "d'abord une animation avec yourcut.lottie_import. "
            "Rien n'est exporté, aucune approbation n'est demandée.")
    clean: dict[str, Any] = {
        "project_id": params["project_id"],
        "expected_revision": params["expected_revision"],
        "format": fmt,
        "include_expressions": bool(params.get("include_expressions",
                                               False)),
        "text_as_shapes": bool(params.get("text_as_shapes", False)),
    }
    if comp_id is not None:
        clean["comp_id"] = comp_id
    return clean


def _execute_lottie_export_local(root: Path,
                                 params: Mapping[str, Any]) -> dict:
    """1322 : réexport Lottie JSON / dotLottie mesuré, local."""
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params, "lottie_export")
    entry, source = _local_lottie_entry(
        bundle, doc, params.get("bundle_asset_id"))
    data = source.read_bytes()
    if entry.get("sha256") and hashlib.sha256(
            data).hexdigest() != entry["sha256"]:
        raise LottieToolError(
            "asset_hash_mismatch",
            "Fichier Lottie local altéré : rien n'est exporté.")
    # Document Lottie normalisé (dotLottie -> animation interne).
    if entry.get("format") == "dotlottie":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [n for n in archive.namelist()
                     if n.startswith("animations/")
                     and n.endswith(".json")]
            document = json.loads(
                archive.read(names[0]).decode("utf-8"))
    else:
        document = json.loads(data.decode("utf-8"))
    metadata = lottie_metadata(
        json.dumps(document).encode("utf-8"), "lottie-json")
    fmt = params["format"]
    export_id = "lottie_" + uuid.uuid4().hex[:16]
    exports = bundle / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    target = exports / f"{export_id}.{fmt}"
    if fmt == "json":
        payload = json.dumps(document, ensure_ascii=False,
                             indent=1).encode("utf-8")
    else:
        buffer = io.BytesIO()
        anim_id = re.sub(r"[^A-Za-z0-9_-]", "-",
                         str(metadata.get("name")
                             or "animation"))[:64] or "animation"
        with zipfile.ZipFile(buffer, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps({
                "version": "1",
                "generator": "YourCut local (1322)",
                "animations": [{"id": anim_id}]}))
            archive.writestr(f"animations/{anim_id}.json",
                             json.dumps(document,
                                        ensure_ascii=False))
        payload = buffer.getvalue()
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, target)
    # Relecture de preuve : métadonnées de l'export == source.
    reread = lottie_metadata(
        payload, "dotlottie" if fmt == "lottie" else "lottie-json")
    if reread["layers"] != metadata["layers"] \
            or reread["duration_s"] != metadata["duration_s"]:
        target.unlink(missing_ok=True)
        raise LottieToolError(
            "engine_failed",
            "Export Lottie local relu différent de la source : "
            "rien n'est publié.")
    return {"project_id": params["project_id"],
            "export_id": export_id, "format": fmt, "local": True,
            "engine_used": False,
            "bundle_asset_id": entry["id"],
            "metadata": reread, "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "warnings": [],
            "message_fr": "Composition Lottie exportée "
                          "localement dans le bundle (exports/), "
                          "contenu relu et comparé à la source, "
                          "sans moteur EffectCraft ; id + hash "
                          "ci-dessus, jamais de chemin."}


def execute_lottie_export(root: str | Path,
                          params: Mapping[str, Any]) -> dict[str, Any]:
    root = Path(root)
    if params.get("local") is True:
        return _execute_lottie_export_local(root, params)
    binary = _binary()
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params, "lottie_export")
    project = _project_file(bundle)
    if not project.is_file():
        raise LottieToolError(
            "lottie_project_missing",
            "Projet EffectCraft absent du bundle : rien n'est "
            "exporté.")
    fmt = params["format"]
    export_id = "lottie_" + uuid.uuid4().hex[:16]
    with _LOCK:
        exports = bundle / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        target = exports / f"{export_id}.{fmt}"
        engine_params: dict[str, Any] = {
            "path": str(target),
            "includeExpressions": bool(params.get(
                "include_expressions", False)),
            "textAsShapes": bool(params.get("text_as_shapes", False)),
        }
        if params.get("comp_id"):
            engine_params["comp"] = int(
                _COMP_RE.match(params["comp_id"]).group(1))
        try:
            payload = _run_engine(
                binary,
                ["--project", str(project), "exec",
                 "file.exportLottie", "--params",
                 json.dumps(engine_params), "--json"],
                bundle / "effectcraft")
        except LottieToolError:
            target.unlink(missing_ok=True)
            raise
        if not target.is_file() or target.stat().st_size == 0:
            target.unlink(missing_ok=True)
            raise LottieToolError(
                "engine_failed",
                "Moteur EffectCraft : export sans fichier produit ; "
                "rien n'est publié.")
        data = target.read_bytes()
        if fmt == "lottie" and not data.startswith(b"PK\x03\x04"):
            target.unlink(missing_ok=True)
            raise LottieToolError(
                "engine_failed",
                "Export dotLottie illisible (signature zip absente) "
                ": rien n'est publié.")
        if fmt == "json":
            try:
                parsed = json.loads(data.decode("utf-8"))
                ok = isinstance(parsed, dict) and isinstance(
                    parsed.get("layers"), list)
            except (ValueError, UnicodeDecodeError):
                ok = False
            if not ok:
                target.unlink(missing_ok=True)
                raise LottieToolError(
                    "engine_failed",
                    "Export Lottie JSON illisible : rien n'est "
                    "publié.")
    metadata = None
    if fmt == "json":
        metadata = lottie_metadata(data, "lottie-json")
    return {"project_id": params["project_id"],
            "export_id": export_id, "metadata": metadata,
            "format": fmt,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "warnings": _warnings(payload, bundle),
            "message_fr": "Composition exportée dans le bundle "
                          "(exports/) ; id + hash ci-dessus, jamais "
                          "de chemin."}
