"""Cycle de vie projet (lot wave2 x01, IDs 4, 5, 6, 9, 12, 13).

Aucun nouvel outil (plafond dur 167) : extensions d'outils existants,
même patron que production_tools (validation complète avant dépôt
d'approbation, exécution approuvée renforcée, rejeu idempotent) :

- 4 enregistrement automatique : ``yourcut.workspace_set``
  action=autosave_configure (par projet : enabled + intervalle
  1..3600 s). Consommateur réel : ``AutosaveWorker``, thread
  d'arrière-plan du serveur MCP local qui, quand l'intervalle est
  écoulé et que le document a changé depuis le dernier autosave,
  écrit un instantané ``history/snapshots/autosave-*.json`` dans le
  bundle (même format que l'instantané manuel). Pas de faux flag :
  sans worker, rien ne se sauvegarde ; le statut le dit.
- 5 sauvegarde en arrière-plan : ``yourcut.workspace_get``
  section=autosave (config, worker_running, dernier save/révision/
  erreur, compteur), relu depuis le store persisté
  ``.yourcut-autosave.json``.
- 6 restauration après fermeture inattendue : ``workspace_get``
  section=recovery liste les candidats (instantanés manuels et
  autosave du bundle + état du journal bundle : queue partielle
  tronquée par le noyau Journal, transactions inconnues) ;
  ``workspace_set`` action=project_recover restaure le document du
  candidat approuvé (révision monotone +1, jamais d'écrasement
  silencieux : expected_revision exigé).
- 9 suppression : ``workspace_set`` action=project_delete =
  soft-delete approuvé : archive vérifiée d'abord (même code que
  project_snapshot destination=archive), puis bundle déplacé hors
  de la liste des projets (``.yourcut-trash/``), restaurable via
  project_create restore_archive_id. L'archivage seul reste
  project_snapshot destination=archive (existant).
- 13 exportation : ``yourcut.project_snapshot``
  destination=export écrit un zip du bundle + manifeste SHA-256
  dans le registre confiné ``.yourcut-project-exports/`` et rend
  export_id/sha256/bytes (jamais de chemin).
- 12 importation : ``yourcut.project_create`` import_id=<export_id
  ou archive déposée par l'utilisateur dans
  ``.yourcut-project-imports/``> : quarantaine zip bornée
  (yourcut.collab.import_bundle), validation du document
  (yourcut.core.bundle.validate_document), ouverture comme projet
  (id préservé s'il est libre, nouvel id sinon). Zip hostile ou
  document invalide = refus avant approbation.

Limites honnêtes : harnais local ; le worker tourne tant que le
serveur MCP local tourne (pas de service système) ; une divergence
journal/bundle préexistante reste refusée par la boucle agent
(bundle_diverged) plutôt qu'écrasée.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = [
    "LifecycleError", "AutosaveWorker", "is_lifecycle_call",
    "validate_lifecycle", "call_lifecycle", "autosave_status",
    "LIFECYCLE_READ", "WORKSPACE_ACTIONS",
]

WORKSPACE_ACTIONS = ("autosave_configure", "project_recover",
                     "project_delete")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
_LOCK = threading.RLock()
_STORE = ".yourcut-autosave.json"
_EXPORTS = ".yourcut-project-exports"
_IMPORTS = ".yourcut-project-imports"
_TRASH = ".yourcut-trash"
_SKIP_DIRS = {".yourcut-mcp", "__pycache__"}
_MAX_FILES = 10000
_MAX_BYTES = 2 * 1024 * 1024 * 1024


class LifecycleError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> LifecycleError:
    return LifecycleError("invalid_argument", message)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_id(value: Any, key: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _bad(f"{key} : identifiant borné requis.")
    return value


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    try:
        return _find_bundle(Path(root), project_id)
    except CanonicalToolError as exc:
        raise LifecycleError(exc.code, exc.message_fr) from None


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1,
                              sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _doc_hash(doc: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(
        doc, ensure_ascii=False, sort_keys=True).encode(
        "utf-8")).hexdigest()


def _check_revision(doc: Mapping[str, Any],
                    params: Mapping[str, Any]) -> None:
    expected = params.get("expected_revision")
    if expected is None:
        raise _bad("expected_revision requis pour cette action.")
    if isinstance(expected, bool) or not isinstance(expected, int) \
            or expected < 0:
        raise _bad("expected_revision : entier >= 0 requis.")
    if doc.get("revision") != expected:
        raise LifecycleError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {expected} : relire le projet "
            "puis réessayer.")


# ---------------------------------------------------------------------------
# Store autosave + worker d'arrière-plan (IDs 4 et 5)
# ---------------------------------------------------------------------------

def _load_store(root: Path) -> dict:
    path = Path(root) / _STORE
    if not path.is_file() or path.is_symlink():
        return {"version": 1, "projects": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LifecycleError(
            "autosave_store_corrupt",
            "Store d'enregistrement automatique illisible ; "
            "rien n'a été modifié.") from None
    if not isinstance(data, dict) \
            or not isinstance(data.get("projects"), dict):
        raise LifecycleError("autosave_store_corrupt",
                             "Store autosave invalide.")
    return data


def _save_store(root: Path, store: dict) -> None:
    _atomic_write_json(Path(root) / _STORE, store)


def _autosave_entry(store: dict, project_id: str) -> dict:
    entry = store["projects"].get(project_id) or {}
    return {
        "project_id": project_id,
        "enabled": bool(entry.get("enabled", False)),
        "interval_s": entry.get("interval_s", 120),
        "configured": project_id in store["projects"],
        "save_count": entry.get("save_count", 0),
        "last_save_at": entry.get("last_save_at"),
        "last_revision": entry.get("last_revision"),
        "last_snapshot_id": entry.get("last_snapshot_id"),
        "last_error": entry.get("last_error"),
    }


def autosave_status(root: Path, project_id: Optional[str],
                    worker_running: bool) -> dict:
    with _LOCK:
        store = _load_store(Path(root))
    if project_id:
        _bundle(Path(root), project_id)
        return {"autosave": {
            **_autosave_entry(store, project_id),
            "worker_running": worker_running}}
    return {"autosave": {
        "worker_running": worker_running,
        "projects": [_autosave_entry(store, pid)
                     for pid in sorted(store["projects"])]}}


class AutosaveWorker:
    """Thread d'arrière-plan : sauvegarde temporisée réelle.

    Ne crée aucun fichier tant qu'aucun projet n'est configuré
    (construction du serveur = zéro effet de bord). Quand un projet
    est activé et l'intervalle écoulé, écrit l'instantané autosave
    si le document a changé depuis le dernier ; les erreurs sont
    persistées dans le store (statut ID 5), jamais avalées.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="yourcut-autosave", daemon=True)
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread.is_alive() and not self._stop.is_set()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop.wait(0.2):
            try:
                self._tick()
            except Exception:  # le worker ne doit jamais mourir
                continue

    def _tick(self) -> None:
        if not (self.root / _STORE).is_file():
            return
        with _LOCK:
            store = _load_store(self.root)
            now = time.time()
            changed = False
            for project_id, entry in store["projects"].items():
                if not entry.get("enabled"):
                    continue
                interval = entry.get("interval_s") or 120
                last = entry.get("last_check_at") or 0
                if now - last < interval:
                    continue
                entry["last_check_at"] = now
                changed = True
                try:
                    self._save_one(project_id, entry)
                    entry["last_error"] = None
                except Exception as exc:
                    entry["last_error"] = (
                        f"{type(exc).__name__}: {exc}")[:300]
            if changed:
                _save_store(self.root, store)

    def _save_one(self, project_id: str, entry: dict) -> None:
        bundle, doc = _bundle(self.root, project_id)
        digest = _doc_hash(doc)
        if entry.get("last_state_hash") == digest:
            return  # rien n'a changé : pas de doublon d'instantané
        revision = doc.get("revision")
        snapshot_id = f"autosave-rev{revision}-{digest[:8]}"
        target = (bundle / "history" / "snapshots"
                  / f"{snapshot_id}.json")
        record = {
            "snapshot_id": snapshot_id,
            "project_id": project_id,
            "revision": revision,
            "state_hash": digest,
            "created_at": _now_iso(),
            "kind": "autosave",
            "document": doc,
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                record, ensure_ascii=False, indent=1,
                sort_keys=True) + "\n", encoding="utf-8")
            os.replace(tmp, target)
        entry["last_save_at"] = _now_iso()
        entry["last_revision"] = revision
        entry["last_snapshot_id"] = snapshot_id
        entry["last_state_hash"] = digest
        entry["save_count"] = entry.get("save_count", 0) + 1


# ---------------------------------------------------------------------------
# Validation (avant approbation, rejouée à l'exécution)
# ---------------------------------------------------------------------------

_ALLOWED = {
    "yourcut.workspace_get": {"section", "workspace_id",
                              "project_id"},
    "yourcut.workspace_set": {
        "action", "project_id", "candidate_id", "expected_revision",
        "autosave_enabled", "autosave_interval_s",
        "idempotency_key", "approval_request_id"},
    "yourcut.project_snapshot": {
        "project_id", "label", "destination", "destination_id",
        "lock_holder_id", "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.project_create": {
        "name", "width", "height", "fps_num", "fps_den", "language",
        "import_id", "expected_revision", "idempotency_key",
        "approval_request_id"},
}

LIFECYCLE_READ = frozenset({"yourcut.workspace_get"})


def is_lifecycle_call(name: str, args: Mapping[str, Any]) -> bool:
    if name == "yourcut.workspace_set":
        return args.get("action") in WORKSPACE_ACTIONS
    if name == "yourcut.workspace_get":
        return args.get("section") in ("autosave", "recovery")
    if name == "yourcut.project_snapshot":
        return args.get("destination") == "export"
    if name == "yourcut.project_create":
        return args.get("import_id") is not None
    return False


def validate_lifecycle(root: Path, name: str,
                       args: Mapping[str, Any]) -> dict:
    root = Path(root)
    allowed = _ALLOWED.get(name)
    if allowed is None:
        raise LifecycleError("unknown_tool",
                             f"Outil inconnu : {name}")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise _bad(f"Paramètre(s) non autorisé(s) pour {name} : "
                   + ", ".join(unknown))
    clean = {k: copy.deepcopy(v) for k, v in args.items()
             if k != "approval_request_id"}
    validator = _VALIDATORS.get(name)
    if validator is not None:
        validator(root, clean)
    return clean


def _validate_workspace_get(root: Path, clean: dict) -> None:
    if clean.get("section") == "recovery":
        _bundle(root, _check_id(clean.get("project_id"),
                                "project_id"))
    elif clean.get("project_id") is not None:
        _bundle(root, _check_id(clean["project_id"], "project_id"))


def _validate_workspace_set(root: Path, clean: dict) -> None:
    action = clean.get("action")
    project_id = _check_id(clean.get("project_id"), "project_id")
    _bundle_path, doc = _bundle(root, project_id)
    if action == "autosave_configure":
        enabled = clean.get("autosave_enabled")
        interval = clean.get("autosave_interval_s")
        if enabled is None and interval is None:
            raise _bad("autosave_configure : autosave_enabled "
                       "et/ou autosave_interval_s requis.")
        if enabled is not None and not isinstance(enabled, bool):
            raise _bad("autosave_enabled : true ou false requis.")
        if interval is not None and (
                isinstance(interval, bool)
                or not isinstance(interval, int)
                or not 1 <= interval <= 3600):
            raise _bad("autosave_interval_s : entier de 1 à 3600 "
                       "secondes requis.")
    elif action == "project_recover":
        _check_revision(doc, clean)
        _candidate(root, project_id,
                   _check_id(clean.get("candidate_id"),
                             "candidate_id"))
    elif action == "project_delete":
        _check_revision(doc, clean)
        if (root / "yourcut.json").is_file():
            raise LifecycleError(
                "write_not_available",
                "La racine est un bundle unique : suppression "
                "refusée ici (archiver d'abord).")
    else:  # pragma: no cover - is_lifecycle_call filtre
        raise _bad(f"Action inconnue : {action}.")


def _validate_snapshot_export(root: Path, clean: dict) -> None:
    _bundle_path, doc = _bundle(
        root, _check_id(clean.get("project_id"), "project_id"))
    _check_revision(doc, clean)
    _check_id(clean.get("label"), "label")
    if clean.get("destination_id") is not None:
        raise _bad("destination_id exige destination=external.")


def _import_source(root: Path, import_id: str) -> Path:
    """Archive importable par id opaque (jamais un chemin IA)."""
    if not _SLUG_RE.match(import_id):
        raise LifecycleError(
            "import_not_found",
            f"Import introuvable : {import_id} (identifiant "
            "d'export ou d'archive déposée, jamais un chemin).")
    for folder in (_EXPORTS, _IMPORTS):
        base = root / folder
        if base.is_symlink():
            raise _bad("Dossier d'import/export symbolique refusé.")
        candidate = base / f"{import_id}.zip"
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    raise LifecycleError(
        "import_not_found",
        f"Import introuvable : {import_id}. Exporter d'abord "
        "(project_snapshot destination=export) ou déposer "
        "l'archive du projet dans le dossier d'import de "
        "l'appareil.")


def _validate_project_import(root: Path, clean: dict) -> None:
    name = clean.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        raise _bad("name : texte de 1 à 200 caractères requis.")
    if clean.get("expected_revision") not in (None, 0):
        raise _bad("project_create : expected_revision doit "
                   "valoir 0.")
    import_id = clean.get("import_id")
    if not isinstance(import_id, str):
        raise _bad("import_id requis.")
    source = _import_source(root, import_id)
    _inspect_import(source)  # quarantaine d'essai + validation doc


def _inspect_import(source: Path) -> tuple[dict, dict]:
    """Quarantaine d'essai bornée + validation du document.

    Réutilise yourcut.collab.import_bundle (zip borné, chemins
    hostiles et liens symboliques refusés) et
    yourcut.core.bundle.validate_document. Retourne (rapport,
    document). Rien n'est installé.
    """
    from yourcut.collab.import_bundle import (
        CollabError, import_shared_bundle)
    from yourcut.core.bundle import BundleError, validate_document
    with tempfile.TemporaryDirectory(prefix="yc-import-") as tmp:
        try:
            report = import_shared_bundle(source, Path(tmp) / "q")
        except CollabError as exc:
            raise LifecycleError(
                "import_invalid",
                f"Archive de projet refusée en quarantaine : "
                f"{exc}. Rien n'est ouvert.") from None
        doc_file = Path(tmp) / "q" / "yourcut.json"
        if not doc_file.is_file():
            raise LifecycleError(
                "import_invalid",
                "Archive sans yourcut.json à la racine : ce "
                "n'est pas un bundle YourCut, rien n'est ouvert.")
        try:
            doc = json.loads(doc_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise LifecycleError(
                "import_invalid",
                "yourcut.json illisible dans l'archive : "
                "rien n'est ouvert.") from None
        if not isinstance(doc, dict) \
                or doc.get("format") != "yourcut.project" \
                or not isinstance(doc.get("project_id"), str):
            raise LifecycleError(
                "import_invalid",
                "Document importé sans format yourcut.project / "
                "project_id : rien n'est ouvert.")
        try:
            validate_document(doc, allow_orphans=True)
        except BundleError as exc:
            raise LifecycleError(
                "import_invalid",
                f"Document importé invalide : {exc}. "
                "Rien n'est ouvert.") from None
        return report, doc


_VALIDATORS = {
    "yourcut.workspace_get": _validate_workspace_get,
    "yourcut.workspace_set": _validate_workspace_set,
    "yourcut.project_snapshot": _validate_snapshot_export,
    "yourcut.project_create": _validate_project_import,
}


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def call_lifecycle(root: Path, name: str, params: Mapping[str, Any],
                   *, worker_running: bool = False) -> dict:
    root = Path(root)
    handler = _HANDLERS.get(name)
    if handler is None:
        raise LifecycleError("unknown_tool",
                             f"Outil inconnu : {name}")
    with _LOCK:
        return handler(root, dict(params),
                       worker_running=worker_running)


def _call_workspace_get(root: Path, params: dict,
                        *, worker_running: bool) -> dict:
    _validate_workspace_get(root, params)
    if params.get("section") == "autosave":
        return autosave_status(root, params.get("project_id"),
                               worker_running)
    return {"recovery": _recovery_candidates(
        root, params["project_id"])}


def _recovery_candidates(root: Path, project_id: str) -> dict:
    bundle, doc = _bundle(root, project_id)
    candidates = []
    snap_dir = bundle / "history" / "snapshots"
    if snap_dir.is_dir() and not snap_dir.is_symlink():
        for path in sorted(snap_dir.glob("*.json")):
            if path.is_symlink():
                continue
            try:
                record = json.loads(path.read_text(
                    encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict) \
                    or record.get("project_id") != project_id \
                    or not isinstance(record.get("document"), dict):
                continue
            candidates.append({
                "candidate_id": record.get("snapshot_id")
                or path.stem,
                "kind": record.get("kind") or "manual",
                "revision": record.get("revision"),
                "created_at": record.get("created_at"),
                "state_hash": record.get("state_hash"),
            })
    candidates.sort(key=lambda c: c.get("created_at") or "")
    journal_info: dict[str, Any] = {"present": False,
                                    "tail_truncated": False,
                                    "unknown_transactions": 0}
    journal_path = bundle / "history" / "journal.jsonl"
    if journal_path.is_file() and not journal_path.is_symlink():
        journal_info["present"] = True
        try:
            from yourcut.core.journal import Journal
            replay = Journal(journal_path).replay()
            journal_info["tail_truncated"] = bool(
                replay["tail_truncated"])
            journal_info["unknown_transactions"] = len(
                replay["unknown"])
            journal_info["seq"] = replay["seq"]
        except Exception as exc:
            journal_info["error"] = (
                f"{type(exc).__name__}: {exc}")[:300]
    return {
        "project_id": project_id,
        "current_revision": doc.get("revision"),
        "candidates": candidates,
        "journal": journal_info,
        "message_fr": (
            "Candidats de restauration (instantanés manuels et "
            "autosave) ; restaurer avec workspace_set "
            "action=project_recover + candidate_id, approbation "
            "requise. Queue de journal partielle = fermeture "
            "inattendue détectée, tronquée proprement par le "
            "noyau."),
    }


def _candidate(root: Path, project_id: str,
               candidate_id: str) -> dict:
    bundle, _doc = _bundle(root, project_id)
    path = (bundle / "history" / "snapshots"
            / f"{candidate_id}.json")
    if path.is_symlink() or not path.is_file():
        raise LifecycleError(
            "candidate_not_found",
            f"Candidat de restauration introuvable : "
            f"{candidate_id}. Lister avec workspace_get "
            "section=recovery.")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LifecycleError(
            "candidate_invalid",
            f"Candidat illisible : {candidate_id}.") from None
    if not isinstance(record, dict) \
            or record.get("project_id") != project_id \
            or not isinstance(record.get("document"), dict) \
            or record["document"].get("project_id") != project_id:
        raise LifecycleError(
            "candidate_invalid",
            f"Candidat {candidate_id} : document d'un autre "
            "projet, restauration refusée.")
    return record


def _call_workspace_set(root: Path, params: dict,
                        *, worker_running: bool) -> dict:
    _validate_workspace_set(root, params)
    action = params["action"]
    project_id = params["project_id"]
    if action == "autosave_configure":
        store = _load_store(root)
        entry = store["projects"].setdefault(project_id, {})
        if params.get("autosave_enabled") is not None:
            entry["enabled"] = params["autosave_enabled"]
        if params.get("autosave_interval_s") is not None:
            entry["interval_s"] = params["autosave_interval_s"]
        entry.setdefault("enabled", False)
        entry.setdefault("interval_s", 120)
        entry["configured_at"] = _now_iso()
        # Premier déclenchement après un intervalle complet, sauf
        # si aucun save n'existe encore : alors dès le prochain
        # tick passé l'intervalle depuis la configuration.
        entry["last_check_at"] = time.time() - entry["interval_s"]
        _save_store(root, store)
        return {
            "action": action,
            "autosave": {**_autosave_entry(store, project_id),
                         "worker_running": worker_running},
            "message_fr": (
                "Enregistrement automatique configuré pour ce "
                "projet ; le worker d'arrière-plan du serveur "
                "écrira un instantané autosave quand l'intervalle "
                "s'écoulera et que le document aura changé. "
                "Statut : workspace_get section=autosave."),
        }
    if action == "project_recover":
        bundle, doc = _bundle(root, project_id)
        record = _candidate(root, project_id,
                            params["candidate_id"])
        restored = copy.deepcopy(record["document"])
        new_revision = (doc.get("revision") or 0) + 1
        restored["revision"] = new_revision
        history = restored.get("history")
        if isinstance(history, dict):
            operations = history.get("operations")
            if not isinstance(operations, list):
                operations = []
                history["operations"] = operations
            operations.append({
                "id": f"op_recover_{secrets.token_hex(4)}",
                "revision_after": new_revision,
                "label": f"Restauration candidat "
                         f"{params['candidate_id']}",
                "created_at": _now_iso()})
        _atomic_write_json(bundle / "yourcut.json", restored)
        # Relu depuis le disque : la réponse prouve la restauration.
        _bundle2, reread = _bundle(root, project_id)
        return {
            "action": action,
            "project_id": project_id,
            "recovered_from": params["candidate_id"],
            "candidate_revision": record.get("revision"),
            "revision": reread.get("revision"),
            "name": reread.get("name"),
            "message_fr": (
                "Projet restauré depuis le candidat approuvé "
                "(révision monotone, candidat conservé)."),
        }
    # project_delete : archive vérifiée d'abord, puis soft-delete.
    bundle, doc = _bundle(root, project_id)
    from yourcut.mcp.production_tools import (
        ProductionToolError, call_production)
    label = f"suppression-rev{doc.get('revision')}"
    try:
        archived = call_production(root, "yourcut.project_snapshot", {
            "project_id": project_id, "label": label,
            "destination": "archive",
            "expected_revision": doc.get("revision")})
    except ProductionToolError as exc:
        raise LifecycleError(exc.code, exc.message_fr) from None
    trash_base = root / _TRASH
    if trash_base.is_symlink():
        raise _bad("Dossier corbeille symbolique refusé.")
    trash_base.mkdir(parents=True, exist_ok=True)
    target = trash_base / (
        f"{archived['archive_id']}-{secrets.token_hex(3)}")
    os.replace(bundle, target)
    return {
        "action": action,
        "project_id": project_id,
        "deleted": True,
        "archive_id": archived["archive_id"],
        "message_fr": (
            "Projet supprimé en douceur : archive vérifiée "
            "d'abord, bundle retiré de la liste des projets "
            "(corbeille locale). Restaurer avec project_create "
            "restore_archive_id=<archive_id>."),
    }


def _bundle_files(bundle: Path) -> list[Path]:
    files = []
    total = 0
    for path in sorted(bundle.rglob("*")):
        rel = path.relative_to(bundle)
        if any(part in _SKIP_DIRS for part in rel.parts):
            continue
        if path.is_symlink():
            raise LifecycleError(
                "invalid_bundle",
                "Bundle avec lien symbolique : export refusé "
                "plutôt que suivi.")
        if path.is_dir() or not path.is_file():
            continue
        files.append(path)
        total += path.stat().st_size
        if len(files) > _MAX_FILES or total > _MAX_BYTES:
            raise LifecycleError(
                "export_too_large",
                "Export hors bornes (10000 fichiers / 2 Gio) : "
                "refusé.")
    if not any(p.name == "yourcut.json" and p.parent == bundle
               for p in files):
        raise LifecycleError("invalid_bundle",
                             "Bundle sans yourcut.json : refusé.")
    return files


def _call_snapshot_export(root: Path, params: dict,
                          *, worker_running: bool) -> dict:
    _validate_snapshot_export(root, params)
    bundle, doc = _bundle(root, params["project_id"])
    files = _bundle_files(bundle)
    entries = {}
    for path in files:
        rel = path.relative_to(bundle).as_posix()
        entries[rel] = {"sha256": _sha256_file(path),
                        "size_bytes": path.stat().st_size}
    manifest = {
        "format": "yourcut.project-export/1",
        "project_id": params["project_id"],
        "label": params["label"],
        "revision": doc.get("revision"),
        "created_at": _now_iso(),
        "files": entries,
        "total_bytes": sum(e["size_bytes"]
                           for e in entries.values()),
    }
    manifest_sha = hashlib.sha256(json.dumps(
        {k: v for k, v in manifest.items() if k != "created_at"},
        sort_keys=True).encode("utf-8")).hexdigest()
    export_id = (f"export-{params['label'].lower()}"
                 f"-rev{doc.get('revision')}-{manifest_sha[:12]}")
    export_id = re.sub(r"[^a-z0-9_\-]", "-", export_id)[:64]
    base = root / _EXPORTS
    if base.is_symlink():
        raise _bad("Dossier d'exports symbolique refusé.")
    base.mkdir(parents=True, exist_ok=True)
    final = base / f"{export_id}.zip"
    manifest["export_id"] = export_id
    manifest["manifest_sha256"] = manifest_sha
    if final.is_file():
        return {
            "project_id": params["project_id"],
            "export_id": export_id, "replayed": True,
            "sha256": _sha256_file(final),
            "bytes": final.stat().st_size,
            "files": len(entries),
            "manifest_sha256": manifest_sha,
            "message_fr": "Export déjà présent (même manifeste) : "
                          "aucun écrasement. Importer avec "
                          "project_create import_id=<export_id>.",
        }
    tmp = base / f".export-{secrets.token_hex(4)}.zip"
    try:
        with zipfile.ZipFile(tmp, "w",
                             zipfile.ZIP_DEFLATED) as zf:
            for path in files:
                rel = path.relative_to(bundle).as_posix()
                zf.write(path, rel)
            zf.writestr("export-manifest.json", json.dumps(
                manifest, ensure_ascii=False, indent=2,
                sort_keys=True) + "\n")
        os.replace(tmp, final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    # Vérification relue : zip ouvrable, document présent.
    with zipfile.ZipFile(final) as zf:
        if "yourcut.json" not in zf.namelist():
            raise LifecycleError(
                "export_verify_failed",
                "Export relu sans yourcut.json : abandonné.")
    return {
        "project_id": params["project_id"],
        "revision": doc.get("revision"),
        "export_id": export_id, "replayed": False,
        "sha256": _sha256_file(final),
        "bytes": final.stat().st_size,
        "files": len(entries),
        "manifest_sha256": manifest_sha,
        "message_fr": (
            "Projet exporté en archive zip vérifiée (manifeste "
            "SHA-256 inclus) dans le registre d'exports de "
            "l'appareil. Importer avec project_create "
            "import_id=<export_id>."),
    }


def _call_project_import(root: Path, params: dict,
                         *, worker_running: bool) -> dict:
    _validate_project_import(root, params)
    if (root / "yourcut.json").is_file():
        raise LifecycleError(
            "write_not_available",
            "La racine est déjà un bundle unique : import "
            "refusé ici.")
    source = _import_source(root, params["import_id"])
    from yourcut.collab.import_bundle import import_shared_bundle
    quarantine_base = root / ".yourcut-quarantine"
    if quarantine_base.is_symlink():
        raise _bad("Dossier de quarantaine symbolique refusé.")
    quarantine = quarantine_base / (
        f"{params['import_id']}-{secrets.token_hex(3)}")
    report = import_shared_bundle(source, quarantine)
    doc = json.loads((quarantine / "yourcut.json").read_text(
        encoding="utf-8"))
    # Id préservé s'il est libre, nouvel id sinon (jamais d'écrasement).
    original_id = doc["project_id"]
    try:
        _find_bundle(root, original_id)
        project_id = "yc_" + secrets.token_hex(10)
        id_preserved = False
    except CanonicalToolError:
        project_id = original_id
        id_preserved = True
    doc["project_id"] = project_id
    doc["name"] = params["name"].strip()
    doc["revision"] = 0
    prod = doc.get("production")
    if isinstance(prod, dict):
        prod["archived"] = None
        prod["imported_from"] = params["import_id"]
    (quarantine / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1,
                   sort_keys=True) + "\n", encoding="utf-8")
    (quarantine / "import-report.json").unlink(missing_ok=True)
    (quarantine / "export-manifest.json").unlink(missing_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-",
                  params["name"].lower().encode(
                      "ascii", "ignore").decode("ascii")
                  ).strip("-")[:40] or "projet"
    target = root / f"{slug}-{secrets.token_hex(4)}.yourcut"
    while target.exists():
        target = root / f"{slug}-{secrets.token_hex(4)}.yourcut"
    os.replace(quarantine, target)
    _bundle2, reread = _bundle(root, project_id)
    return {
        "project_id": project_id,
        "name": reread.get("name"),
        "revision": reread.get("revision"),
        "imported_from": params["import_id"],
        "original_project_id": original_id,
        "id_preserved": id_preserved,
        "files": len(report["files"]),
        "bundle_sha256": report["bundle_sha256"],
        "settings": reread.get("settings"),
        "message_fr": (
            "Projet importé après quarantaine et validation, "
            "ouvert dans la liste des projets"
            + (" (id d'origine préservé)." if id_preserved else
               " (nouvel id : l'original existe déjà).")),
    }


_HANDLERS = {
    "yourcut.workspace_get": _call_workspace_get,
    "yourcut.workspace_set": _call_workspace_set,
    "yourcut.project_snapshot": _call_snapshot_export,
    "yourcut.project_create": _call_project_import,
}
