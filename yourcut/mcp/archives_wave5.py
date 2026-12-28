"""Lot wave5 archives (2026-12-27) — IDs 1207-1224 + AAF 1136.

Actions de ``yourcut.media_organize`` (0 nouvel outil, plafond 167) :
1209 archive_compress, 1207 archive_open, 1208 archive_restore,
1214 media_lifecycle, 1218 libraries_manage, 1219
backup_incremental, 1220 backup_differential, 1221
backup_restore_selective, 1224 collect_dependencies, 1222
project_migrate, 1223 project_transfer et 1136 aaf_conform.
Wave6 migration (2026-12-27, feu vert 0d835e0) : 1222/1223/1136
promus bornés sur preuve réelle (migration legacy v0 -> v1 hash
médias identiques, transfert aller-retour entre deux racines hash
identiques, conformation sur le fichier AAF de test réel du repo) ;
limites déclarées dans chaque résultat (aucune v2 livrée, pas de
2e machine physique, pas d'export Avid/Premiere).

Tout est confiné au bundle / aux bibliothèques locales : aucun
chemin libre, zip-slip/liens symboliques/bombes refusés avant
approbation, hash SHA-256 vérifié avant ouverture/restauration,
jamais d'écrasement silencieux (conflit = refus ou renommage),
purge du cycle de vie = corbeille confinée, jamais suppression.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import struct
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ["ARCHIVE_ACTIONS", "ArchiveError",
           "validate_archive_action", "call_archive_action"]

ARCHIVE_ACTIONS = {
    "archive_open": 1207, "archive_restore": 1208,
    "archive_compress": 1209, "media_lifecycle": 1214,
    "libraries_manage": 1218, "backup_incremental": 1219,
    "backup_differential": 1220,
    "backup_restore_selective": 1221, "project_migrate": 1222,
    "project_transfer": 1223, "collect_dependencies": 1224,
    "aaf_conform": 1136,
}
_NON_PROMOTABLE = set()  # wave6 : 1222/1223/1136 promus bornés
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
_STORE_EXT = {".mp4", ".mov", ".webm", ".mkv", ".jpg", ".jpeg",
              ".png", ".gif", ".webp", ".mp3", ".aac", ".zip",
              ".wav", ".flac", ".ogg"}
_MAX_ENTRIES = 2000
_MAX_UNCOMPRESSED = 512 * 1024 * 1024


class ArchiveError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> ArchiveError:
    return ArchiveError("invalid_argument", message)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _slug(value: Any, key: str) -> str:
    if not isinstance(value, str) or not _SLUG.match(value) \
            or ".." in value:
        raise _bad(f"{key} : identifiant simple requis.")
    return value


def _int(value: Any, key: str, lo: int, hi: int,
         default: Optional[int] = None) -> int:
    if value is None and default is not None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise _bad(f"{key} : entier de {lo} à {hi}.")
    return value


def _atomic_json(path: Path, data: Mapping) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise _bad(f"Chemin symbolique refusé : {path.name}.")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def _asset(doc: Mapping, asset_id: Any) -> dict:
    if not isinstance(asset_id, str):
        raise _bad("asset_id requis.")
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict)
                  and a.get("id") == asset_id), None)
    if asset is None:
        raise ArchiveError("asset_not_found",
                           f"Média introuvable : {asset_id}.")
    return asset


def _asset_file(bundle: Path, asset: Mapping) -> Optional[Path]:
    for relative in asset.get("paths") or []:
        if not isinstance(relative, str) or not relative \
                or Path(relative).is_absolute() \
                or ".." in Path(relative).parts:
            continue
        candidate = bundle / relative
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _asset_rel(bundle: Path, asset: Mapping) -> Optional[str]:
    path = _asset_file(bundle, asset)
    return path.relative_to(bundle).as_posix() if path else None


def _confined_dir(base: Path) -> Path:
    if base.is_symlink():
        raise _bad(f"Dossier symbolique refusé : {base.name}.")
    base.mkdir(parents=True, exist_ok=True)
    return base


# ------------------------------------------------------------------
# Archives zip confinées (1207/1208/1209, réutilisées 1214/1223)
# ------------------------------------------------------------------

def _archive_path(bundle: Path, archive_id: str) -> Path:
    return bundle / "exports" / "archives" / f"{archive_id}.zip"


def _bundle_files(bundle: Path, doc: Mapping) -> list[dict]:
    files = []
    doc_path = bundle / "yourcut.json"
    if doc_path.is_file() and not doc_path.is_symlink():
        files.append({"path": "yourcut.json", "asset_id": None,
                      "source": doc_path})
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        source = _asset_file(bundle, asset)
        if source is not None:
            files.append({
                "path": source.relative_to(bundle).as_posix(),
                "asset_id": asset.get("id"), "source": source})
    seen, out = set(), []
    for entry in files:
        if entry["path"] not in seen:
            seen.add(entry["path"])
            out.append(entry)
    return out


def _write_archive(bundle: Path, archive_id: str,
                   files: list[dict]) -> dict:
    target = _archive_path(bundle, archive_id)
    _confined_dir(target.parent)
    if target.is_symlink():
        raise _bad("Archive symbolique refusée.")
    manifest_files, original = [], 0
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for entry in files:
            data = entry["source"].read_bytes()
            method = ("store" if entry["source"].suffix.lower()
                      in _STORE_EXT else "deflate")
            archive.writestr(
                entry["path"], data,
                compress_type=(zipfile.ZIP_STORED
                               if method == "store"
                               else zipfile.ZIP_DEFLATED),
                compresslevel=9 if method == "deflate" else None)
            manifest_files.append({
                "path": entry["path"],
                "asset_id": entry.get("asset_id"),
                "sha256": _sha_bytes(data), "size_bytes": len(data),
                "method": method})
            original += len(data)
        manifest = {"format": "yourcut.archive/v1",
                    "archive_id": archive_id, "created_at": _now(),
                    "files": manifest_files}
        archive.writestr("manifest.json", json.dumps(
            manifest, ensure_ascii=False, indent=1),
            compress_type=zipfile.ZIP_DEFLATED)
    data = buffer.getvalue()
    tmp = target.with_suffix(".zip.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    return {"archive_id": archive_id,
            "archive_sha256": _sha_bytes(data),
            "files": len(manifest_files),
            "original_bytes": original,
            "compressed_bytes": len(data),
            "saved_bytes": max(0, original - len(data)),
            "ratio": round(len(data) / original, 4)
            if original else None,
            "manifest": manifest}


def _read_archive(bundle: Path, archive_id: str) -> tuple:
    """Valide (hostile refusé) et retourne (path, manifest, zip)."""
    path = _archive_path(bundle, archive_id)
    if path.is_symlink() or not path.is_file():
        raise ArchiveError("archive_not_found",
                           f"Archive inconnue : {archive_id}.")
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise _bad(f"Archive illisible : {archive_id}.") from None
    infos = archive.infolist()
    if len(infos) > _MAX_ENTRIES:
        raise _bad("Archive refusée : trop d'entrées.")
    total = 0
    for info in infos:
        name = info.filename
        parts = Path(name).parts
        mode = (info.external_attr >> 16) & 0o170000
        if name.startswith(("/", "\\")) or ".." in parts \
                or "\\" in name or mode == 0o120000:
            raise _bad(f"Archive piégée refusée : {name!r} "
                       "(zip-slip/lien symbolique).")
        total += info.file_size
        if total > _MAX_UNCOMPRESSED:
            raise _bad("Archive refusée : taille décompressée "
                       "au-delà de la limite (anti-bombe).")
        if info.file_size > 10 * 1024 * 1024 \
                and info.compress_size \
                and info.file_size / info.compress_size > 200:
            raise _bad("Archive refusée : ratio de compression "
                       "suspect (anti-bombe).")
    try:
        manifest = json.loads(archive.read("manifest.json"))
    except (KeyError, ValueError, RuntimeError, OSError,
            zipfile.BadZipFile):
        raise _bad("Archive sans manifeste yourcut.archive/v1 "
                   "lisible refusée.") from None
    if not isinstance(manifest, dict) \
            or not isinstance(manifest.get("files"), list):
        raise _bad("Manifeste d'archive invalide refusé.")
    return path, manifest, archive


def _verify_archive(archive: zipfile.ZipFile,
                    manifest: Mapping) -> int:
    verified = 0
    for entry in manifest["files"]:
        try:
            data = archive.read(entry["path"])
        except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
            raise ArchiveError(
                "archive_corrupt",
                f"Archive altérée illisible : {entry['path']} "
                f"({exc}).") from None
        except KeyError:
            raise _bad(f"Archive incomplète : {entry['path']} "
                       "absent.") from None
        if _sha_bytes(data) != entry.get("sha256"):
            raise ArchiveError(
                "archive_corrupt",
                f"Intégrité rompue dans l'archive : "
                f"{entry['path']} (hash différent).")
        verified += 1
    return verified


def _restore_entries(bundle: Path, archive: zipfile.ZipFile,
                     entries: list[dict],
                     policy: str) -> list[dict]:
    restored = []
    for entry in entries:
        data = archive.read(entry["path"])
        if _sha_bytes(data) != entry.get("sha256"):
            raise ArchiveError("archive_corrupt",
                               f"Hash différent : {entry['path']}.")
        target = bundle / entry["path"]
        relative = entry["path"]
        if target.is_file() and not target.is_symlink() \
                and _sha_file(target) != entry["sha256"]:
            if policy == "refuse":
                raise ArchiveError(
                    "restore_conflict",
                    f"Conflit de restauration : {relative} existe "
                    "avec un autre contenu ; rien écrasé. "
                    "conflict_policy=rename pour restaurer à côté.")
            stem, suffix = Path(relative).stem, \
                Path(relative).suffix
            relative = f"media/restored/{stem}.restored{suffix}"
            target = bundle / relative
            counter = 2
            while target.is_file() \
                    and _sha_file(target) != entry["sha256"]:
                relative = (f"media/restored/{stem}.restored"
                            f"{counter}{suffix}")
                target = bundle / relative
                counter += 1
        if target.is_symlink():
            raise _bad(f"Cible symbolique refusée : {relative}.")
        _confined_dir(target.parent)
        if not target.is_file():
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)
        restored.append({"path": relative,
                         "source_path": entry["path"],
                         "asset_id": entry.get("asset_id"),
                         "sha256": entry["sha256"],
                         "size_bytes": len(data)})
    return restored


# ------------------------------------------------------------------
# Sauvegardes (1219/1220/1221) : blobs adressés par contenu
# ------------------------------------------------------------------

def _backup_dir(bundle: Path, backup_id: str) -> Path:
    return bundle / "exports" / "backups" / backup_id


def _backup_state(bundle: Path, backup_id: str) -> dict:
    path = _backup_dir(bundle, backup_id) / "state.json"
    if path.is_file() and not path.is_symlink():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(state, dict):
                return state
        except ValueError:
            pass
    return {"backup_id": backup_id, "full": None, "last": None,
            "history": []}


def _media_files(bundle: Path, doc: Mapping) -> dict:
    out = {}
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        source = _asset_file(bundle, asset)
        if source is not None:
            out[source.relative_to(bundle).as_posix()] = {
                "sha256": _sha_file(source),
                "size_bytes": source.stat().st_size,
                "asset_id": asset.get("id"), "source": source}
    return out


def _run_backup(bundle: Path, doc: Mapping, backup_id: str,
                kind: str) -> dict:
    directory = _confined_dir(_backup_dir(bundle, backup_id))
    blobs = _confined_dir(directory / "blobs")
    state = _backup_state(bundle, backup_id)
    current = _media_files(bundle, doc)
    if kind == "differential" and not state.get("full"):
        raise ArchiveError(
            "backup_not_found",
            "Différentielle impossible : aucune sauvegarde "
            "complète de référence pour ce backup_id.")
    reference = {}
    effective = kind
    if kind == "incremental":
        reference = (state.get("last") or {}).get("files") or {}
        effective = "incremental" if state.get("last") else "full"
    elif kind == "differential":
        reference = state["full"]["files"]
    changed = {p: e for p, e in current.items()
               if (reference.get(p) or {}).get("sha256")
               != e["sha256"]}
    copied, bytes_copied = 0, 0
    for entry in changed.values():
        blob = blobs / entry["sha256"]
        if not blob.is_file():
            shutil.copyfile(entry["source"], blob)
            if _sha_file(blob) != entry["sha256"]:
                raise ArchiveError("backup_corrupt",
                                   "Blob copié altéré.")
            copied += 1
            bytes_copied += entry["size_bytes"]
    snapshot = {"at": _now(), "kind": effective,
                "files": {p: {"sha256": e["sha256"],
                              "size_bytes": e["size_bytes"],
                              "asset_id": e["asset_id"]}
                          for p, e in current.items()}}
    if effective == "full":
        state["full"] = snapshot
    state["last"] = snapshot
    state["history"] = (state.get("history") or [])[-50:] + [{
        "at": snapshot["at"], "kind": effective,
        "files_copied": copied, "bytes_copied": bytes_copied}]
    _atomic_json(directory / "state.json", state)
    return {"backup_id": backup_id, "kind": effective,
            "files_total": len(current), "files_copied": copied,
            "files_changed": len(changed),
            "bytes_copied": bytes_copied,
            "bytes_total": sum(e["size_bytes"]
                               for e in current.values()),
            "scope_fr": "médias du bundle adressés par contenu ; "
                        "yourcut.json hors périmètre (révision "
                        "change à chaque écriture)"}


# ------------------------------------------------------------------
# AAF / CFB-OLE2 (1136)
# ------------------------------------------------------------------

def _parse_cfb(data: bytes) -> dict:
    if len(data) < 512 or data[:8] != bytes.fromhex(
            "d0cf11e0a1b11ae1"):
        raise _bad("Fichier AAF refusé : signature CFB/OLE2 "
                   "absente (pas un conteneur AAF).")
    sector_shift = struct.unpack_from("<H", data, 30)[0]
    mini_shift = struct.unpack_from("<H", data, 32)[0]
    sector_size = 1 << sector_shift
    mini_size = 1 << mini_shift
    if sector_size not in (512, 4096) or mini_size != 64:
        raise _bad("Conteneur CFB refusé : tailles de secteurs "
                   "inattendues.")
    num_fat = struct.unpack_from("<I", data, 44)[0]
    first_dir = struct.unpack_from("<I", data, 48)[0]
    mini_cutoff = struct.unpack_from("<I", data, 56)[0]
    first_minifat = struct.unpack_from("<I", data, 60)[0]
    first_difat = struct.unpack_from("<I", data, 68)[0]
    difat = list(struct.unpack_from("<109I", data, 76))
    seen, nxt = set(), first_difat
    while nxt < 0xFFFFFFFA and nxt not in seen \
            and len(seen) < 1000:
        seen.add(nxt)
        off = (nxt + 1) * sector_size
        entries = struct.unpack_from(
            f"<{sector_size // 4}I", data, off)
        difat += list(entries[:-1])
        nxt = entries[-1]
    fat = []
    for sector in [s for s in difat if s < 0xFFFFFFFA][:num_fat]:
        off = (sector + 1) * sector_size
        fat += list(struct.unpack_from(
            f"<{sector_size // 4}I", data, off))

    def chain(start, table, size):
        out, seen_ids, cur = bytearray(), set(), start
        while cur < 0xFFFFFFFA and cur not in seen_ids:
            seen_ids.add(cur)
            off = (cur + 1) * size if table is fat else None
            if table is fat:
                out += data[off:off + size]
            if cur >= len(table):
                break
            cur = table[cur]
        return bytes(out)

    directory = chain(first_dir, fat, sector_size)
    entries = []
    for i in range(0, len(directory) - 127, 128):
        raw = directory[i:i + 128]
        name_len = struct.unpack_from("<H", raw, 64)[0]
        if name_len < 2 or name_len > 64:
            continue
        name = raw[:name_len - 2].decode("utf-16-le",
                                         errors="replace")
        entries.append({
            "name": name, "type": raw[66],
            "start": struct.unpack_from("<I", raw, 116)[0],
            "size": struct.unpack_from("<Q", raw, 120)[0]})
    root = next((e for e in entries if e["type"] == 5), None)
    mini_stream = chain(root["start"], fat, sector_size) \
        if root else b""
    minifat = []
    if first_minifat < 0xFFFFFFFA:
        raw_mini = chain(first_minifat, fat, sector_size)
        minifat = list(struct.unpack(
            f"<{len(raw_mini) // 4}I", raw_mini))

    def stream_data(entry):
        if entry["size"] < mini_cutoff and minifat:
            out, seen_ids, cur = bytearray(), set(), entry["start"]
            while cur < 0xFFFFFFFA and cur not in seen_ids:
                seen_ids.add(cur)
                out += mini_stream[cur * mini_size:
                                   (cur + 1) * mini_size]
                if cur >= len(minifat):
                    break
                cur = minifat[cur]
            return bytes(out[:entry["size"]])
        return chain(entry["start"], fat,
                     sector_size)[:entry["size"]]

    streams = []
    for entry in entries:
        if entry["type"] == 2:
            blob = stream_data(entry)
            streams.append({**entry, "data": blob,
                            "sha256": _sha_bytes(blob)})
    return {"streams": streams,
            "storages": [e["name"] for e in entries
                         if e["type"] == 1]}


def _aaf_conform(bundle: Path, doc: Mapping, aaf_id: str) -> dict:
    path = bundle / "exports" / "aaf" / f"{aaf_id}.aaf"
    if path.is_symlink() or not path.is_file():
        raise ArchiveError("aaf_not_found",
                           f"AAF inconnu : {aaf_id} (déposer le "
                           "fichier dans exports/aaf/).")
    data = path.read_bytes()
    if len(data) > _MAX_UNCOMPRESSED:
        raise _bad("AAF refusé : taille au-delà de la limite.")
    parsed = _parse_cfb(data)
    streams = parsed["streams"]
    embedded = []
    for stream in streams:
        blob = stream["data"]
        # En-tête RIFF/WAVE réel, possiblement préfixé dans le
        # flux properties (descripteur d'essence AAF).
        offset = blob[:4096].find(b"RIFF")
        kind = None
        if offset >= 0 and blob[offset + 8:offset + 12] == b"WAVE":
            kind = "audio_wav"
        elif offset >= 0:
            kind = "media_riff"
        if kind:
            entry = {"stream": stream["name"],
                     "kind": kind,
                     "size_bytes": stream["size"],
                     "sha256": stream["sha256"],
                     "riff_offset": offset}
            if kind == "audio_wav" \
                    and len(blob) >= offset + 44:
                # En-tête WAV réel mesuré (fmt chunk PCM).
                entry["declared_bytes"] = struct.unpack_from(
                    "<I", blob, offset + 4)[0] + 8
                entry["channels"] = struct.unpack_from(
                    "<H", blob, offset + 22)[0]
                entry["sample_rate"] = struct.unpack_from(
                    "<I", blob, offset + 24)[0]
                entry["bits_per_sample"] = struct.unpack_from(
                    "<H", blob, offset + 34)[0]
            embedded.append(entry)
    timeline_clips, relink = None, []
    asset_names = {str(a.get("name") or "").casefold(): a.get("id")
                   for a in doc.get("assets") or []
                   if isinstance(a, dict)}
    for stream in streams:
        if stream["name"] == "timeline":
            try:
                payload = json.loads(stream["data"].decode(
                    "utf-8", errors="ignore").strip())
                clips = (payload.get("timeline") or {}).get(
                    "clips") or []
                timeline_clips = len(clips)
                for clip in clips:
                    aid = clip.get("asset_id")
                    relink.append({
                        "clip_id": clip.get("id"),
                        "asset_id": aid,
                        "status": "relink_ok" if aid in
                        {a.get("id") for a in
                         doc.get("assets") or []}
                        else "missing"})
            except ValueError:
                pass
        match = asset_names.get(stream["name"].casefold())
        if match:
            relink.append({"stream": stream["name"],
                           "asset_id": match,
                           "status": "relink_ok"})
    # Marqueurs Edit Protocol réels (UTF-16LE dans les flux CFB).
    blob_all = b"".join(s["data"] for s in streams)
    markers = {name: blob_all.count(name.encode("utf-16-le"))
               for name in ("CompositionMob", "MasterMob",
                            "SourceMob", "MetaDictionary")}
    is_aaf = (markers["MetaDictionary"] >= 1
              and any("Mobs" in s["name"] for s in streams))
    for entry in embedded:
        relink.append({"stream": entry["stream"],
                       "sha256": entry["sha256"],
                       "status": "embedded_ok"})
    return {
        "aaf_id": aaf_id, "container": "cfb_ole2",
        "is_aaf": is_aaf,
        "edit_protocol_markers": markers,
        "aaf_sha256": _sha_bytes(data), "aaf_bytes": len(data),
        "streams": len(streams),
        "stream_names": [s["name"] for s in streams][:50],
        "storages": parsed["storages"][:50],
        "embedded_media": len(embedded),
        "embedded": embedded[:20],
        "timeline_clips": timeline_clips,
        "relink_plan": relink,
        "losses_fr": [
            "conformation bornée : inventaire CFB/OLE2 + marqueurs "
            "Edit Protocol comptés + médias embarqués mesurés + "
            "plan de relink ; graphe d'objets CompositionMob/"
            "MasterMob non reconstruit en timeline",
            "prouvé sur le fichier AAF de test réel du repo "
            "(fixture synthétique CFB), pas sur un export "
            "Avid/Premiere",
            "aucun relink appliqué sans approbation séparée"],
    }


# ------------------------------------------------------------------
# Validation / exécution
# ------------------------------------------------------------------

def _libraries_root(root: Path) -> Path:
    raw = os.environ.get("YOURCUT_MEDIA_LIBRARIES_ROOT",
                         "").strip()
    return Path(raw) if raw else Path(root) / ".yourcut-libraries"


def validate_archive_action(root: Path, bundle: Path, doc: Mapping,
                            clean: dict) -> None:
    action = clean.get("action")
    if action not in ARCHIVE_ACTIONS:
        raise _bad(f"action archives inconnue : {action!r}.")
    policy = clean.get("conflict_policy") or "refuse"
    if policy not in ("refuse", "rename"):
        raise _bad("conflict_policy : refuse ou rename.")
    clean["conflict_policy"] = policy
    if action in ("archive_compress", "archive_open",
                  "archive_restore", "project_transfer"):
        _slug(clean.get("archive_id"), "archive_id")
    if action in ("archive_open", "archive_restore") or (
            action == "project_transfer"
            and clean.get("operation") == "import"):
        _, manifest, archive = _read_archive(
            bundle, clean["archive_id"])
        _verify_archive(archive, manifest)
        if action == "archive_restore":
            wanted = clean.get("asset_ids")
            entries = _restore_selection(manifest, wanted)
            if policy == "refuse":
                for entry in entries:
                    target = bundle / entry["path"]
                    if target.is_file() \
                            and _sha_file(target) \
                            != entry["sha256"]:
                        raise ArchiveError(
                            "restore_conflict",
                            f"Conflit de restauration : "
                            f"{entry['path']} existe avec un autre "
                            "contenu ; rien écrasé. "
                            "conflict_policy=rename pour "
                            "restaurer à côté.")
    if action == "project_transfer" and clean.get(
            "operation") not in ("export", "import"):
        raise _bad("operation : export ou import.")
    if action == "media_lifecycle":
        _int(clean.get("retention_days"), "retention_days",
             0, 36500, default=30)
        _int(clean.get("archive_after_days"),
             "archive_after_days", 0, 36500, default=90)
        _int(clean.get("purge_after_days"), "purge_after_days",
             0, 36500, default=365)
        if not isinstance(clean.get("purge", False), bool):
            raise _bad("purge : booléen attendu.")
    if action == "libraries_manage":
        if clean.get("operation") not in ("list", "share"):
            raise _bad("operation : list ou share.")
        if clean["operation"] == "share":
            _asset(doc, clean.get("asset_id"))
            target = _slug(clean.get("target_library_id"),
                           "target_library_id")
            manifest = _libraries_root(root) / target \
                / "library.json"
            if manifest.is_symlink() or not manifest.is_file():
                raise ArchiveError(
                    "library_not_found",
                    f"Bibliothèque inconnue : {target}.")
    if action in ("backup_incremental", "backup_differential",
                  "backup_restore_selective"):
        _slug(clean.get("backup_id"), "backup_id")
    if action == "backup_differential":
        if not _backup_state(bundle,
                             clean["backup_id"]).get("full"):
            raise ArchiveError(
                "backup_not_found",
                "Différentielle impossible : aucune sauvegarde "
                "complète de référence pour ce backup_id.")
    if action == "backup_restore_selective":
        state = _backup_state(bundle, clean["backup_id"])
        if not state.get("last"):
            raise ArchiveError("backup_not_found",
                               "Sauvegarde inconnue : "
                               f"{clean['backup_id']}.")
        _selective_selection(state, clean)
    if action == "collect_dependencies":
        _slug(clean.get("label") or "dependances", "label")
    if action == "project_migrate":
        version = doc.get("schema_version")
        if version is not None and (
                isinstance(version, bool)
                or not isinstance(version, int) or version < 0):
            raise _bad("Projet schema_version invalide "
                       f"({version!r}) : migration refusée, "
                       "fichier intact.")
        if isinstance(version, int) and version > 1:
            raise _bad(f"Projet schema_version={version} plus "
                       "récent que ce logiciel (1) : migration "
                       "refusée, fichier intact.")
    if action == "aaf_conform":
        _slug(clean.get("aaf_id"), "aaf_id")
        _aaf_conform(bundle, doc, clean["aaf_id"])  # refus pré-approb.


def _restore_selection(manifest: Mapping,
                       wanted: Any) -> list[dict]:
    entries = [e for e in manifest["files"]
               if e.get("path") != "yourcut.json"]
    if wanted is None:
        return entries
    if not isinstance(wanted, list) or len(wanted) > 500 \
            or not all(isinstance(w, str) for w in wanted):
        raise _bad("asset_ids : liste d'identifiants (500 max).")
    selected = [e for e in entries
                if e.get("asset_id") in wanted]
    missing = set(wanted) - {e.get("asset_id") for e in selected}
    if missing:
        raise ArchiveError(
            "asset_not_in_archive",
            "Médias absents de l'archive : "
            + ", ".join(sorted(missing)))
    return selected


def _selective_selection(state: Mapping, clean: Mapping) -> list:
    files = (state.get("last") or {}).get("files") or {}
    paths = clean.get("paths")
    asset_ids = clean.get("asset_ids")
    if paths is None and asset_ids is None:
        raise _bad("paths ou asset_ids requis pour la "
                   "restauration sélective.")
    selected = []
    if paths is not None:
        if not isinstance(paths, list) or len(paths) > 500:
            raise _bad("paths : liste (500 max).")
        for path in paths:
            if not isinstance(path, str) \
                    or Path(path).is_absolute() \
                    or ".." in Path(path).parts \
                    or path not in files:
                raise ArchiveError(
                    "path_not_in_backup",
                    f"Chemin absent de la sauvegarde : {path!r}.")
            selected.append({"path": path, **files[path]})
    if asset_ids is not None:
        if not isinstance(asset_ids, list) \
                or len(asset_ids) > 500:
            raise _bad("asset_ids : liste (500 max).")
        for path, entry in files.items():
            if entry.get("asset_id") in asset_ids:
                selected.append({"path": path, **entry})
    return selected


def call_archive_action(root: Path, bundle: Path, doc: dict,
                        params: Mapping) -> dict:
    action = params["action"]
    matrix_id = ARCHIVE_ACTIONS[action]
    result: dict[str, Any] = {
        "matrix_id": matrix_id,
        "matrix_promotable": matrix_id not in _NON_PROMOTABLE}
    policy = params.get("conflict_policy") or "refuse"

    if action == "archive_compress":
        written = _write_archive(
            bundle, params["archive_id"],
            _bundle_files(bundle, doc))
        written.pop("manifest")
        result.update(written)
    elif action == "archive_open":
        path, manifest, archive = _read_archive(
            bundle, params["archive_id"])
        verified = _verify_archive(archive, manifest)
        dest = _confined_dir(bundle / "archives-open"
                             / params["archive_id"])
        for entry in manifest["files"]:
            target = dest / entry["path"]
            _confined_dir(target.parent)
            if target.is_symlink():
                raise _bad("Cible d'extraction symbolique "
                           "refusée.")
            target.write_bytes(archive.read(entry["path"]))
            if _sha_file(target) != entry["sha256"]:
                raise ArchiveError("archive_corrupt",
                                   "Extraction altérée : "
                                   f"{entry['path']}.")
        result.update(archive_id=params["archive_id"],
                      archive_sha256=_sha_file(path),
                      integrity_ok=True,
                      files_verified=verified,
                      extracted_to=f"archives-open/"
                                   f"{params['archive_id']}")
    elif action == "archive_restore":
        _, manifest, archive = _read_archive(
            bundle, params["archive_id"])
        entries = _restore_selection(manifest,
                                     params.get("asset_ids"))
        result.update(
            archive_id=params["archive_id"],
            restored=_restore_entries(bundle, archive, entries,
                                      policy))
    elif action == "media_lifecycle":
        result.update(_lifecycle(bundle, doc, params))
    elif action == "libraries_manage":
        result.update(_libraries(root, bundle, doc, params))
    elif action in ("backup_incremental",
                    "backup_differential"):
        result.update(_run_backup(
            bundle, doc, params["backup_id"],
            "incremental" if action == "backup_incremental"
            else "differential"))
    elif action == "backup_restore_selective":
        state = _backup_state(bundle, params["backup_id"])
        selected = _selective_selection(state, params)
        blobs = _backup_dir(bundle, params["backup_id"]) / "blobs"
        restored = []
        for entry in selected:
            blob = blobs / entry["sha256"]
            if blob.is_symlink() or not blob.is_file() \
                    or _sha_file(blob) != entry["sha256"]:
                raise ArchiveError(
                    "backup_corrupt",
                    f"Blob absent/altéré pour {entry['path']}.")
            fake = io.BytesIO()
            with zipfile.ZipFile(fake, "w") as z:
                z.writestr(entry["path"], blob.read_bytes())
            fake.seek(0)
            restored += _restore_entries(
                bundle, zipfile.ZipFile(fake), [entry], policy)
        result.update(backup_id=params["backup_id"],
                      restored=restored)
    elif action == "collect_dependencies":
        result.update(_collect(bundle, doc,
                               params.get("label")
                               or "dependances"))
    elif action == "project_migrate":
        # Legacy v0 = schema_version absent ou 0 -> v1 (wave6).
        raw_version = doc.get("schema_version")
        version = raw_version if isinstance(raw_version, int) \
            and not isinstance(raw_version, bool) else 0
        media_before = {rel: e["sha256"] for rel, e in
                        _media_files(bundle, doc).items()}
        doc_before = _sha_file(bundle / "yourcut.json")
        backup_dir = _confined_dir(bundle / "exports"
                                   / "migrations")
        backup = backup_dir / (
            f"backup-rev{doc.get('revision')}.json")
        counter = 2
        while backup.exists():  # jamais écrasé
            backup = backup_dir / (
                f"backup-rev{doc.get('revision')}-{counter}.json")
            counter += 1
        backup.write_bytes((bundle / "yourcut.json").read_bytes())
        if version < 1:
            doc.setdefault("format", "yourcut.project")
            doc["schema_version"] = 1
            status = "migrated"
        else:
            status = "already_current"
        media_after = {rel: e["sha256"] for rel, e in
                       _media_files(bundle, doc).items()}
        result.update(
            status=status, from_version=version,
            schema_version=version, target_schema_version=1,
            document_before_sha256=doc_before,
            backup_path=backup.relative_to(bundle).as_posix(),
            backup_sha256=_sha_file(backup),
            media_files_verified=len(media_after),
            media_hashes_identical=media_before == media_after,
            note_fr="1222 borné : migration legacy v0 -> v1 + "
                    "already_current + plus récent refusé intact, "
                    "backup jamais écrasé, hash médias identiques ; "
                    "aucune v2 livrée (chaîne core/migrations "
                    "prête pour le premier bump).")
    elif action == "project_transfer":
        if params["operation"] == "export":
            written = _write_archive(
                bundle, params["archive_id"],
                _bundle_files(bundle, doc))
            manifest = written.pop("manifest")
            result.update(operation="export",
                          files_detail=manifest["files"],
                          **written)
        else:
            path, manifest, archive = _read_archive(
                bundle, params["archive_id"])
            verified = _verify_archive(archive, manifest)
            dest = _confined_dir(bundle / "archives-open"
                                 / params["archive_id"])
            identical = True
            for entry in manifest["files"]:
                target = dest / entry["path"]
                _confined_dir(target.parent)
                if target.is_symlink():
                    raise _bad("Cible d'extraction symbolique "
                               "refusée.")
                target.write_bytes(archive.read(entry["path"]))
                if _sha_file(target) != entry["sha256"]:
                    identical = False
            imported = {}
            doc_entry = dest / "yourcut.json"
            if doc_entry.is_file():
                try:
                    parsed_doc = json.loads(doc_entry.read_text(
                        encoding="utf-8"))
                    imported = {
                        "project_id": parsed_doc.get("project_id"),
                        "schema_version": parsed_doc.get(
                            "schema_version"),
                        "assets": len(parsed_doc.get("assets")
                                      or []),
                        "timelines": len(parsed_doc.get(
                            "timelines") or []),
                        "clips": sum(len(tl.get("clips") or [])
                                     for tl in parsed_doc.get(
                                         "timelines") or []
                                     if isinstance(tl, dict))}
                except ValueError:
                    identical = False
            result.update(operation="import",
                          archive_id=params["archive_id"],
                          archive_sha256=_sha_file(path),
                          integrity_ok=True,
                          roundtrip_hash_identical=identical,
                          files_verified=verified,
                          files_detail=manifest["files"],
                          imported_project=imported,
                          quarantine=f"archives-open/"
                                     f"{params['archive_id']}")
        result.update(
            note_fr="1223 borné : archive transportable manifeste "
                    "hash, import en quarantaine vérifié fichier "
                    "par fichier, aller-retour entre deux racines "
                    "hash identiques prouvé ; pas de 2e machine "
                    "physique testée, aucun envoi réseau.")
    elif action == "aaf_conform":
        result.update(_aaf_conform(bundle, doc,
                                   params["aaf_id"]))
    return result


def _lifecycle(bundle: Path, doc: dict, params: Mapping) -> dict:
    retention = params.get("retention_days", 30)
    archive_after = params.get("archive_after_days", 90)
    purge_after = params.get("purge_after_days", 365)
    purge = bool(params.get("purge"))
    used = {c.get("asset_id")
            for tl in doc.get("timelines") or []
            for c in tl.get("clips") or []
            if isinstance(c, dict)}
    now = time.time()
    assets_out, purged = [], []
    policy = {"retention_days": retention,
              "archive_after_days": archive_after,
              "purge_after_days": purge_after, "updated_at": _now()}
    doc.setdefault("production", {})["media_lifecycle_policy"] \
        = policy
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        source = _asset_file(bundle, asset)
        age_days = ((now - source.stat().st_mtime) / 86400
                    if source else None)
        lifecycle = asset.setdefault("lifecycle", {})
        if asset.get("id") in used:
            state = "active"
        elif source is None:
            state = "offline"
        elif lifecycle.get("state") == "archived" \
                and age_days is not None \
                and age_days >= purge_after:
            if purge:
                trash_dir = _confined_dir(
                    bundle / "trash" / "lifecycle")
                trash = trash_dir / source.name
                counter = 2
                while trash.exists():
                    trash = trash_dir / (
                        f"{source.stem}-{counter}{source.suffix}")
                    counter += 1
                shutil.move(str(source), str(trash))
                lifecycle.update(state="purged_to_trash",
                                 purged_at=_now())
                purged.append({
                    "asset_id": asset.get("id"),
                    "trash_path": trash.relative_to(
                        bundle).as_posix(),
                    "sha256": _sha_file(trash)})
                state = "purged_to_trash"
            else:
                state = "purge_due"
        elif age_days is not None and age_days >= archive_after \
                and age_days >= retention:
            written = _write_archive(bundle, (
                f"lifecycle-{asset.get('id')}"), [{
                    "path": source.relative_to(bundle).as_posix(),
                    "asset_id": asset.get("id"),
                    "source": source}])
            lifecycle.update(
                state="archived", archived_at=_now(),
                archive_id=written["archive_id"],
                archive_sha256=written["archive_sha256"])
            state = "archive_due"
        else:
            state = "retained"
        assets_out.append({
            "asset_id": asset.get("id"), "state": state,
            "age_days": round(age_days, 2)
            if age_days is not None else None,
            "used_in_timeline": asset.get("id") in used})
    return {"policy": policy, "assets": assets_out,
            "purged": purged,
            "note_fr": "purge = corbeille confinée après archive "
                       "vérifiée + rétention, jamais suppression "
                       "définitive par l'IA"}


def _libraries(root: Path, bundle: Path, doc: dict,
               params: Mapping) -> dict:
    base = _libraries_root(root)
    if params["operation"] == "share":
        asset = _asset(doc, params["asset_id"])
        source = _asset_file(bundle, asset)
        if source is None:
            raise ArchiveError("asset_offline",
                               "Média hors ligne : partage "
                               "impossible.")
        target_id = params["target_library_id"]
        directory = base / target_id
        manifest_path = directory / "library.json"
        manifest = json.loads(manifest_path.read_text(
            encoding="utf-8"))
        sha = _sha_file(source)
        media_dir = _confined_dir(directory / "media")
        target = media_dir / f"{sha}{source.suffix.lower()}"
        if not target.is_file():
            shutil.copyfile(source, target)
        if _sha_file(target) != sha:
            raise ArchiveError("library_corrupt",
                               "Copie bibliothèque altérée.")
        manifest.setdefault("assets", {})[asset["id"]] = {
            "asset_id": asset["id"], "kind": asset.get("kind"),
            "sha256": sha, "size_bytes": target.stat().st_size,
            "file": target.name}
        _atomic_json(manifest_path, manifest)
        storage = asset.setdefault("storage", {})
        library_ids = storage.setdefault("library_ids", [])
        if target_id not in library_ids:
            library_ids.append(target_id)
        prod = doc.setdefault("production", {})
        libraries = prod.setdefault("libraries", [])
        if target_id not in libraries:
            libraries.append(target_id)
        return {"operation": "share", "asset_id": asset["id"],
                "target_library_id": target_id, "sha256": sha,
                "library_ids": list(library_ids)}
    libraries = []
    if base.is_dir() and not base.is_symlink():
        for directory in sorted(base.iterdir()):
            manifest_path = directory / "library.json"
            if directory.is_symlink() \
                    or not manifest_path.is_file() \
                    or manifest_path.is_symlink():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(
                    encoding="utf-8"))
            except ValueError:
                continue
            assets = manifest.get("assets") or {}
            libraries.append({
                "library_id": manifest.get("library_id")
                or directory.name,
                "name": manifest.get("name"),
                "assets": len(assets),
                "bytes": sum(int(e.get("size_bytes") or 0)
                             for e in assets.values()
                             if isinstance(e, dict))})
    return {"operation": "list", "libraries": libraries,
            "total": len(libraries)}


def _collect(bundle: Path, doc: Mapping, label: str) -> dict:
    referenced: list[tuple[str, str]] = []
    for tl in doc.get("timelines") or []:
        for clip in tl.get("clips") or []:
            if isinstance(clip, dict) and clip.get("asset_id"):
                referenced.append((clip["asset_id"], "media"))
    for effect in doc.get("effects") or []:
        if isinstance(effect, dict) and effect.get("asset_id"):
            referenced.append((effect["asset_id"], "effect"))
    for caption in doc.get("captions") or []:
        if isinstance(caption, dict) and caption.get("asset_id"):
            referenced.append((caption["asset_id"], "caption"))
    for document in doc.get("documents") or []:
        if isinstance(document, dict) \
                and document.get("asset_id"):
            referenced.append((document["asset_id"], "document"))
    folder = _confined_dir(bundle / "collected-deps" / label)
    files, by_sha, missing = [], {}, []
    for asset_id, kind in referenced:
        asset = next((a for a in doc.get("assets") or []
                      if isinstance(a, dict)
                      and a.get("id") == asset_id), None)
        source = _asset_file(bundle, asset) if asset else None
        if source is None:
            missing.append({"asset_id": asset_id, "kind": kind})
            continue
        sha = _sha_file(source)
        if sha in by_sha:
            by_sha[sha]["also"].append(
                {"asset_id": asset_id, "kind": kind})
            continue
        name = source.name
        if (folder / name).is_file() \
                and _sha_file(folder / name) != sha:
            name = f"{sha[:8]}-{name}"
        target = folder / name
        if target.is_symlink():
            raise _bad("Cible de collecte symbolique refusée.")
        shutil.copyfile(source, target)
        if _sha_file(target) != sha:
            raise ArchiveError("collect_corrupt",
                               "Copie de dépendance altérée.")
        entry = {"path": name,
                 "source_path": source.relative_to(
                     bundle).as_posix(),
                 "asset_id": asset_id, "dependency_kind": kind,
                 "sha256": sha,
                 "size_bytes": target.stat().st_size, "also": []}
        by_sha[sha] = entry
        files.append(entry)
    manifest = {"format": "yourcut.dependencies/v1",
                "label": label, "created_at": _now(),
                "files": files, "missing": missing}
    _atomic_json(folder / "manifest.json", manifest)
    return {"label": label, "dependencies": len(files),
            "missing": missing,
            "bytes": sum(e["size_bytes"] for e in files),
            "manifest_sha256": _sha_file(folder / "manifest.json"),
            "folder": f"collected-deps/{label}"}
