"""Lot wave6 INTEGRATIONS2 (2026-12-27) — IDs 1304, 1310,
1311, 1312, 1313, 1314, 1015, 1065 (+ 1190 non promu).

Adaptateurs locaux réels en formats ouverts via l'outil existant
``yourcut.media_organize`` (0 nouvel outil, plafond 169) :

- 1304 ``voice_provider_package`` : paquet voix JSON/CSV confiné
  (catalogue local fermé Kokoro + demandes de synthèse), import
  du CSV édité par l'outil fournisseur ; aucun fournisseur
  externe contacté, aucune clé lue/stockée, aucune synthèse
  externe revendiquée.
- 1310 ``publish_service_package`` : paquet publication JSON/CSV
  confiné, import du statut externe déclaré ; rien n'est publié,
  aucun compte/plateforme contacté (published=false toujours,
  statut externe = déclaré non vérifié).
- 1015 ``publish_automation`` : règles de publication planifiées
  locales (cadence quotidienne/hebdomadaire), file d'occurrences
  générée et exportée JSON/CSV ; auto_publish=false, chaque
  occurrence attend le téléversement manuel approuvé.
- 1065 ``cloud_folder_sync`` : stockage « cloud » facultatif =
  dossier synchronisé local confiné (opt-in explicite
  enabled=true ; enabled=false = aucun dossier, rien copié),
  médias copiés par hash SHA-256 + manifeste, import vérifié
  par hash ; aucun fournisseur cloud contacté.
- 1311-1314 : syncs locales confinées déjà codées (lot19),
  re-prouvées par le test de ce lot, promues bornées.
- 1190 : prévisualisation casque VR NON promue sans casque réel
  (headset_connected=false), aucun changement.

Tout est confiné sous la racine du serveur : identifiants
simples, dossiers/fichiers symboliques refusés avant
approbation, écritures atomiques tmp+replace, secrets refusés
dans les entrées, aucun réseau.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

__all__ = ["INTEGRATION_ACTIONS", "IntegrationError",
           "validate_integration_action",
           "call_integration_action"]

INTEGRATION_ACTIONS = {
    "voice_provider_package": 1304,
    "publish_service_package": 1310,
    "publish_automation": 1015,
    "cloud_folder_sync": 1065,
}
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_SECRET = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization|"
    r"bearer)\s*[:=]")
_SECRET_KEYS = {"token", "password", "secret", "api_key",
                "apikey", "authorization", "credential",
                "credentials"}
_DIRS = {"voice_provider_package": "voice",
         "publish_service_package": "publish",
         "publish_automation": "automation"}
_MAX_ENTRIES = 100


class IntegrationError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> IntegrationError:
    return IntegrationError("invalid_argument", message)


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


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if tmp.is_symlink() or path.is_symlink():
        raise _bad(f"Fichier symbolique refusé : {path.name}.")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_json(path: Path, payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, indent=1,
                      sort_keys=True) + "\n"
    _atomic_write(path, text)
    return _sha_bytes(text.encode("utf-8"))


def _csv_text(rows: list[dict], fields: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields,
                            extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in fields})
    return buf.getvalue()


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    if path.is_symlink():
        raise _bad(f"Fichier symbolique refusé : {path.name}.")
    with path.open(newline="", encoding="utf-8") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def _dir(root: Path, action: str, integration_id: str) -> Path:
    if action == "cloud_folder_sync":
        base = root / "cloud-sync"
    else:
        base = root / "integrations-wave6" / _DIRS[action]
    directory = base / integration_id
    for part in (base.parent, base, directory):
        if part.is_symlink():
            raise _bad("Dossier d'intégration symbolique refusé "
                       "(confinement).")
    return directory


def _text(value: Any, key: str, maxi: int = 500) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maxi:
        raise _bad(f"{key} : texte de 1 à {maxi} caractères requis.")
    if _SECRET.search(value):
        raise _bad(f"{key} : secret refusé, aucun identifiant "
                   "d'accès n'est lu ni stocké.")
    return value.strip()


def _entries(clean: Mapping) -> list[dict]:
    entries = clean.get("entries")
    if entries is None:
        return []
    if not isinstance(entries, list) or len(entries) > _MAX_ENTRIES:
        raise _bad(f"entries : liste de {_MAX_ENTRIES} maximum.")
    for entry in entries:
        if not isinstance(entry, dict):
            raise _bad("entries[] : objet requis.")
        for key in entry:
            if str(key).lower() in _SECRET_KEYS:
                raise _bad(f"entries[].{key} : secret refusé, "
                           "aucune clé n'est lue ni stockée.")
    return entries


def _parse_dt(value: Any, key: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(
            str(value or "").replace("Z", "+00:00"))
    except ValueError:
        raise _bad(f"{key} : date ISO 8601 requise.") from None
    if parsed.tzinfo is None:
        raise _bad(f"{key} : fuseau horaire obligatoire.")
    return parsed.astimezone(timezone.utc)


def _state(doc: dict, action: str, integration_id: str) -> dict:
    prod = doc.setdefault("production", {})
    integrations = prod.setdefault("integrations_wave6", {})
    bucket = integrations.setdefault(_DIRS.get(action, "cloud"), {})
    return bucket.setdefault(integration_id, {})


# ---------------------------------------------------------------------------
# Validation avant approbation
# ---------------------------------------------------------------------------

def validate_integration_action(root: Path, bundle: Path,
                                doc: Mapping, clean: dict) -> None:
    action = clean.get("action")
    if action not in INTEGRATION_ACTIONS:
        raise _bad("action intégration wave6 inconnue.")
    integration_id = clean.get("integration_id")
    if not isinstance(integration_id, str) \
            or not _SLUG.match(integration_id):
        raise _bad("integration_id : identifiant simple "
                   "[a-z0-9_-] requis (jamais un chemin).")
    if clean.get("direction") not in (None, "both", "export",
                                      "import"):
        raise _bad("direction : both/export/import.")
    directory = _dir(Path(root), action, integration_id)
    for name in ("manifest.json", "voices.json", "requests.csv",
                 "publications.csv", "calendar.csv"):
        if (directory / name).is_symlink():
            raise _bad("Manifeste/fichier d'intégration "
                       "symbolique refusé (confinement).")
    entries = _entries(clean)
    if action == "voice_provider_package":
        from yourcut.engines.voice.catalog import KOKORO_VOICES
        for entry in entries:
            if not _ID.match(str(entry.get("request_id") or "")):
                raise _bad("entries[].request_id : identifiant "
                           "borné requis.")
            voice_id = entry.get("voice_id")
            if voice_id not in KOKORO_VOICES \
                    and not entry.get("provider_voice_label"):
                raise _bad("entries[].voice_id : voix du "
                           "catalogue local fermé ou "
                           "provider_voice_label requis.")
            if entry.get("provider_voice_label"):
                _text(entry["provider_voice_label"],
                      "provider_voice_label", 80)
            _text(entry.get("text"), "text", 2000)
            if entry.get("provider_label"):
                _text(entry["provider_label"], "provider_label", 80)
            if entry.get("language") not in (None, "fr", "en"):
                raise _bad("entries[].language : fr/en.")
    elif action == "publish_service_package":
        for entry in entries:
            if not _ID.match(str(entry.get("publication_id") or "")):
                raise _bad("entries[].publication_id : "
                           "identifiant borné requis.")
            _text(entry.get("title"), "title", 200)
            _text(entry.get("platform_label"), "platform_label", 80)
            if entry.get("description"):
                _text(entry["description"], "description", 2000)
            if entry.get("schedule_at"):
                _parse_dt(entry["schedule_at"], "schedule_at")
    elif action == "publish_automation":
        horizon = clean.get("horizon_days", 14)
        if isinstance(horizon, bool) or not isinstance(horizon, int) \
                or not 1 <= horizon <= 90:
            raise _bad("horizon_days : entier de 1 à 90.")
        for entry in entries:
            if not _ID.match(str(entry.get("rule_id") or "")):
                raise _bad("entries[].rule_id : identifiant borné.")
            _text(entry.get("title"), "title", 200)
            _text(entry.get("platform_label"), "platform_label", 80)
            if entry.get("cadence") not in ("daily", "weekly"):
                raise _bad("entries[].cadence : daily/weekly.")
            _parse_dt(entry.get("start_at"), "start_at")
    elif action == "cloud_folder_sync":
        if not isinstance(clean.get("enabled"), bool):
            raise _bad("enabled : booléen requis (opt-in "
                       "explicite du stockage facultatif).")


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def _limits(action: str) -> dict:
    base = {"network_used": False, "external_account": False,
            "matrix_id": INTEGRATION_ACTIONS[action],
            "matrix_promotable": True}
    if action == "voice_provider_package":
        base.update(external_provider_contacted=False,
                    synthesis_claimed=False,
                    limits_fr="Adaptateur local JSON/CSV confiné : "
                    "aucun fournisseur voix externe contacté, "
                    "aucune clé, synthèse externe non revendiquée ; "
                    "catalogue local fermé + demandes en file.")
    elif action == "publish_service_package":
        base.update(published=False, platform_contacted=False,
                    limits_fr="Paquet local JSON/CSV confiné : "
                    "aucune plateforme contactée, rien publié ; "
                    "statut externe importé = déclaré non vérifié.")
    elif action == "publish_automation":
        base.update(published=False, auto_publish=False,
                    platform_contacted=False,
                    limits_fr="Automatisation locale : file "
                    "planifiée exportée JSON/CSV, aucun envoi, "
                    "téléversement manuel approuvé par occurrence.")
    else:
        base.update(cloud_provider_contacted=False,
                    limits_fr="Stockage facultatif = dossier "
                    "synchronisé local confiné, opt-in explicite ; "
                    "aucun fournisseur cloud contacté, médias "
                    "vérifiés par hash SHA-256.")
    return base


def _voice(root, bundle, doc, params, directory, state) -> dict:
    from yourcut.engines.voice.catalog import KOKORO_VOICES
    direction = params.get("direction") or "both"
    requests = {r["request_id"]: r
                for r in state.get("requests") or []}
    imported = []
    if direction in ("both", "import"):
        for row in _read_csv(directory / "requests.csv"):
            rid = (row.get("request_id") or "").strip()
            status = (row.get("status") or "").strip()
            if rid in requests and status in (
                    "done_externally", "failed_externally") \
                    and requests[rid].get("status") == "queued_local":
                requests[rid]["status"] = status
                requests[rid]["result_label"] = (
                    row.get("result_label") or "").strip()[:200]
                requests[rid]["declared_not_verified"] = True
                imported.append(rid)
    exported = []
    if direction in ("both", "export"):
        for entry in _entries(params):
            rid = entry["request_id"]
            if rid not in requests:
                requests[rid] = {
                    "request_id": rid,
                    "voice_id": entry.get("voice_id"),
                    "provider_voice_label":
                        entry.get("provider_voice_label"),
                    "provider_label":
                        entry.get("provider_label") or "local",
                    "language": entry.get("language") or "fr",
                    "text": entry["text"].strip(),
                    "status": "queued_local"}
            exported.append(rid)
        voices = [{"voice_id": v.voice_id, "language": v.language,
                   "label": v.label, "provider": "local-kokoro",
                   "weights_bundled": False}
                  for v in KOKORO_VOICES.values()]
        rows = sorted(requests.values(),
                      key=lambda r: r["request_id"])
        directory.mkdir(parents=True, exist_ok=True)
        manifest = {"schema": "yourcut.voice-provider-package/1",
                    "integration_id": params["integration_id"],
                    "exported_at": _now(), "voices": voices,
                    "requests": rows, **_limits(params["action"])}
        sha = _atomic_json(directory / "voices.json", manifest)
        _atomic_write(directory / "voices.csv", _csv_text(
            voices, ["voice_id", "language", "label", "provider",
                     "weights_bundled"]))
        _atomic_write(directory / "requests.csv", _csv_text(
            rows, ["request_id", "voice_id",
                   "provider_voice_label", "provider_label",
                   "language", "text", "status", "result_label"]))
        state["manifest_sha256"] = sha
        state["voices_count"] = len(voices)
    state["requests"] = sorted(requests.values(),
                               key=lambda r: r["request_id"])
    return {"exported": exported, "imported": imported,
            "requests": state["requests"],
            "voices_count": state.get("voices_count",
                                      len(KOKORO_VOICES)),
            "manifest_sha256": state.get("manifest_sha256")}


def _publish(root, bundle, doc, params, directory, state) -> dict:
    direction = params.get("direction") or "both"
    pubs = {p["publication_id"]: p
            for p in state.get("publications") or []}
    imported = []
    if direction in ("both", "import"):
        for row in _read_csv(directory / "publications.csv"):
            pid = (row.get("publication_id") or "").strip()
            status = (row.get("status") or "").strip()
            if pid in pubs and status in (
                    "published_externally", "failed_externally") \
                    and pubs[pid].get("status") == \
                    "awaiting_manual_upload":
                pubs[pid]["status"] = status
                pubs[pid]["external_id"] = (
                    row.get("external_id") or "").strip()[:200]
                pubs[pid]["declared_not_verified"] = True
                imported.append(pid)
    exported = []
    if direction in ("both", "export"):
        for entry in _entries(params):
            pid = entry["publication_id"]
            if pid not in pubs:
                pubs[pid] = {
                    "publication_id": pid,
                    "title": entry["title"].strip(),
                    "platform_label":
                        entry["platform_label"].strip(),
                    "description":
                        (entry.get("description") or "").strip(),
                    "hashtags": entry.get("hashtags") or [],
                    "schedule_at": entry.get("schedule_at"),
                    "status": "awaiting_manual_upload",
                    "published": False}
            exported.append(pid)
        rows = sorted(pubs.values(),
                      key=lambda p: p["publication_id"])
        directory.mkdir(parents=True, exist_ok=True)
        manifest = {"schema": "yourcut.publish-service-package/1",
                    "integration_id": params["integration_id"],
                    "exported_at": _now(), "publications": rows,
                    **_limits(params["action"])}
        sha = _atomic_json(directory / "publications.json", manifest)
        _atomic_write(directory / "publications.csv", _csv_text(
            [{**r, "hashtags": " ".join(
                str(h) for h in r.get("hashtags") or [])}
             for r in rows],
            ["publication_id", "title", "platform_label",
             "description", "hashtags", "schedule_at", "status",
             "external_id"]))
        state["manifest_sha256"] = sha
    state["publications"] = sorted(
        pubs.values(), key=lambda p: p["publication_id"])
    return {"exported": exported, "imported": imported,
            "publications": state["publications"],
            "manifest_sha256": state.get("manifest_sha256")}


def _automation(root, bundle, doc, params, directory, state) -> dict:
    horizon = params.get("horizon_days", 14)
    now = datetime.now(timezone.utc)
    queue = {q["occurrence_id"]: q
             for q in state.get("queue") or []}
    generated = []
    for entry in _entries(params):
        start = _parse_dt(entry["start_at"], "start_at")
        step = timedelta(days=1 if entry["cadence"] == "daily"
                         else 7)
        when = start
        while when < now:
            when += step
        deadline = now + timedelta(days=horizon)
        while when <= deadline:
            oid = f"{entry['rule_id']}@{when.date().isoformat()}"
            if oid not in queue:
                queue[oid] = {
                    "occurrence_id": oid,
                    "rule_id": entry["rule_id"],
                    "title": entry["title"].strip(),
                    "platform_label":
                        entry["platform_label"].strip(),
                    "cadence": entry["cadence"],
                    "publish_at_utc": when.isoformat(),
                    "status": "awaiting_manual_upload",
                    "auto_publish": False, "published": False}
                generated.append(oid)
            when += step
    rows = sorted(queue.values(),
                  key=lambda q: q["publish_at_utc"])
    directory.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "yourcut.publish-automation/1",
                "integration_id": params["integration_id"],
                "exported_at": _now(), "horizon_days": horizon,
                "queue": rows, **_limits(params["action"])}
    sha = _atomic_json(directory / "calendar.json", manifest)
    _atomic_write(directory / "calendar.csv", _csv_text(
        rows, ["occurrence_id", "rule_id", "title",
               "platform_label", "cadence", "publish_at_utc",
               "status"]))
    state.update(queue=rows, manifest_sha256=sha,
                 horizon_days=horizon)
    return {"generated": generated, "queue": rows,
            "queue_count": len(rows),
            "next_due_utc": rows[0]["publish_at_utc"] if rows
            else None, "manifest_sha256": sha}


def _asset_source(bundle: Path, asset: Mapping) -> Path | None:
    for relative in asset.get("paths") or []:
        if not isinstance(relative, str) or ".." in relative:
            continue
        path = bundle / relative
        if path.is_file() and not path.is_symlink():
            return path
    return None


def _cloud(root, bundle, doc, params, directory, state) -> dict:
    if params.get("enabled") is not True:
        state.update(enabled=False, synced=0)
        return {"enabled": False, "synced": 0, "imported": [],
                "conflicts": [],
                "message_fr": "Stockage facultatif désactivé "
                "(opt-in absent) : aucun dossier créé, rien copié."}
    direction = params.get("direction") or "both"
    imported, conflicts = [], []
    manifest_path = directory / "manifest.json"
    if direction in ("both", "import") and manifest_path.is_file():
        if manifest_path.is_symlink():
            raise _bad("Manifeste cloud symbolique refusé.")
        try:
            manifest = json.loads(
                manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            raise _bad("Manifeste du dossier synchronisé "
                       "illisible.") from None
        existing = {str(a.get("id")): a
                    for a in doc.get("assets") or []
                    if isinstance(a, dict)}
        known_sha = {a.get("sha256") for a in existing.values()}
        for entry in manifest.get("assets") or []:
            if not isinstance(entry, dict):
                continue
            sha = entry.get("sha256")
            name = str(entry.get("file") or "")
            if not isinstance(sha, str) \
                    or not re.fullmatch(r"[0-9a-f]{64}", sha) \
                    or "/" in name or ".." in name:
                conflicts.append({"asset_id": entry.get("asset_id"),
                                  "reason": "entrée invalide"})
                continue
            if sha in known_sha:
                continue
            source = directory / "media" / name
            if not source.is_file() or source.is_symlink() \
                    or _sha_file(source) != sha:
                conflicts.append({"asset_id": entry.get("asset_id"),
                                  "reason": "fichier absent ou "
                                  "altéré (hash)"})
                continue
            ext = source.suffix.lower() or ".bin"
            relative = f"media/{sha}{ext}"
            target = bundle / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink():
                raise _bad("Cible média symbolique refusée.")
            data = source.read_bytes()
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)
            asset_id = entry.get("asset_id")
            if not isinstance(asset_id, str) \
                    or not _ID.match(asset_id) \
                    or asset_id in existing:
                asset_id = f"asset_{sha[:16]}"
            doc.setdefault("assets", []).append({
                "id": asset_id, "kind": entry.get("kind") or "image",
                "display_name": entry.get("display_name")
                or asset_id, "sha256": sha, "paths": [relative],
                "organization": {},
                "probe": {"source": "cloud_folder_sync"}})
            imported.append(asset_id)
            known_sha.add(sha)
    exported = []
    sha_manifest = state.get("manifest_sha256")
    if direction in ("both", "export"):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "media").mkdir(exist_ok=True)
        if (directory / "media").is_symlink():
            raise _bad("Dossier média synchronisé symbolique refusé.")
        entries = []
        for asset in doc.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            source = _asset_source(bundle, asset)
            if source is None:
                continue
            sha = _sha_file(source)
            name = f"{sha}{source.suffix.lower() or '.bin'}"
            target = directory / "media" / name
            if target.is_symlink():
                raise _bad("Fichier synchronisé symbolique refusé.")
            if not target.is_file() or _sha_file(target) != sha:
                tmp = target.with_suffix(target.suffix + ".tmp")
                if tmp.is_symlink():
                    raise _bad("Temporaire symbolique refusé.")
                tmp.write_bytes(source.read_bytes())
                os.replace(tmp, target)
            entries.append({"asset_id": asset.get("id"),
                            "kind": asset.get("kind"),
                            "display_name":
                                asset.get("display_name"),
                            "sha256": sha, "file": name,
                            "size_bytes": target.stat().st_size})
            exported.append(asset.get("id"))
        manifest = {"schema": "yourcut.cloud-folder-sync/1",
                    "integration_id": params["integration_id"],
                    "project_id": params["project_id"],
                    "synced_at": _now(), "assets": entries,
                    **_limits(params["action"])}
        sha_manifest = _atomic_json(manifest_path, manifest)
        _atomic_write(directory / "assets.csv", _csv_text(
            entries, ["asset_id", "kind", "display_name",
                      "sha256", "file", "size_bytes"]))
    state.update(enabled=True, synced=len(exported),
                 manifest_sha256=sha_manifest)
    return {"enabled": True, "exported": exported,
            "synced": len(exported), "imported": imported,
            "conflicts": conflicts,
            "manifest_sha256": sha_manifest,
            "total_bytes": sum(
                (directory / "media" / e["file"]).stat().st_size
                for e in (json.loads(manifest_path.read_text(
                    encoding="utf-8")).get("assets") or [])
                if (directory / "media" / e["file"]).is_file())
            if manifest_path.is_file() else 0}


_HANDLERS = {"voice_provider_package": _voice,
             "publish_service_package": _publish,
             "publish_automation": _automation,
             "cloud_folder_sync": _cloud}


def call_integration_action(root: Path, bundle: Path, doc: dict,
                            params: dict) -> dict:
    action = params["action"]
    validate_integration_action(root, bundle, doc, params)
    directory = _dir(Path(root), action, params["integration_id"])
    state = _state(doc, action, params["integration_id"])
    result = _HANDLERS[action](Path(root), Path(bundle), doc,
                               params, directory, state)
    result.update(_limits(action))
    result["integration_id"] = params["integration_id"]
    result["direction"] = params.get("direction") or "both"
    return result
