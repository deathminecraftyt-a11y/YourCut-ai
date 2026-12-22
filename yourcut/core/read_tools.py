"""Outils de lecture YourCut (``yourcut.*``, scope ``quantum:yourcut:read``).

Lot 2 de ``docs/taches20/t16-a.md`` / tableau de
``docs/audit-craft/etape8-mcp-scopes-guide.md`` §2 : les 14 outils de
lecture, sur un **bundle local** uniquement.

Bundle local attendu (modèle ``docs/audit-craft/etape7-modele-json.md``) :

.. code-block:: text

    <racine>/                      dossier passé à ReadTools
      mon-projet.yourcut/
        yourcut.json               document maître (format yourcut.project)
        documents/  media/         jamais exposés par chemin à l'appelant
        history/                   journal append-only (.json / .jsonl)
        previews/                  aperçus, planches-contact, waveforms, QA
          qa/*.json                rapports QA stockés (optionnel)
          waveform*.json           peaks stockés (optionnel)
        catalogs/                  catalogues du bundle (optionnel)
          effects.json  transitions.json

La racine peut aussi être directement un bundle (``yourcut.json`` à la
racine) ou contenir des dossiers projet sans suffixe ``.yourcut``.

Règles (spec étape 8) :

- **Lecture seule réelle** : aucun outil n'écrit, ne rend, n'exécute de
  commande. Un aperçu/waveform/QA absent donne une erreur honnête
  (``preview_unavailable``…), jamais une donnée inventée. Seule exception
  documentée : ``qa_report`` sans rapport stocké calcule des contrôles
  d'intégrité du bundle, étiquetés ``source="bundle_checks"`` avec la
  liste ``unverified`` explicite.
- **Aucun chemin libre** : ni en entrée (schémas typés fermés, pas de
  champ ``path``/``command``), ni en sortie (les clés de chemin/secret
  sont retirées récursivement ; médias et aperçus par identifiant).
- **Pagination** convention Quantum MCP : ``limit`` + ``total``
  (+ ``truncated``), sans offset/cursor.
- Temps en **ticks entiers** (254 016 000 000/s), comme les Craft.
- Annotations MCP exactes du tableau : ``readOnlyHint=true``,
  ``destructiveHint=false``, ``idempotentHint=true``,
  ``openWorldHint=false`` pour les 14 outils.

Bibliothèque standard uniquement. Aucun commit de données : ce module
ne connaît ni compte, ni réseau ; le branchement MCP (scopes, guide,
allowlist) est le lot serveur décrit dans t16-a.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "TICKS_PER_SECOND",
    "SCOPE_READ",
    "READ_ANNOTATIONS",
    "ReadToolError",
    "ReadTools",
    "TOOL_SPECS",
    "tool_specs",
]

TICKS_PER_SECOND = 254_016_000_000
SCOPE_READ = "quantum:yourcut:read"

READ_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
# Clés jamais renvoyées à l'appelant : chemins locaux et secrets.
_STRIPPED_KEYS = {
    "path", "paths", "absolute_path", "file_path", "filepath", "local_path",
    "saved_media_paths", "url", "signed_url",
    "api_key", "apikey", "token", "secret", "password", "credential",
    "credentials", "private_key",
}
_HASH_MAX_BYTES = 64 * 1024 * 1024  # au-delà, hash non recalculé (lecture)
_PREVIEW_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp",
}


class ReadToolError(Exception):
    """Erreur typée d'un outil de lecture (code stable, message FR)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message}}


# --------------------------------------------------------------------------
# Validation d'arguments (schémas fermés, aucun champ libre)
# --------------------------------------------------------------------------

def _invalid(message: str) -> ReadToolError:
    return ReadToolError("invalid_argument", message)


def _check_args(args: dict[str, Any], allowed: set[str], tool: str) -> None:
    if not isinstance(args, dict):
        raise _invalid(f"{tool} : arguments objet JSON attendus.")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise _invalid(
            f"{tool} : argument(s) non autorisé(s) : {', '.join(unknown)}.")


def _req_id(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not _ID_RE.match(value) or ".." in value:
        raise _invalid(f"{key} : identifiant stable attendu.")
    return value


def _opt_id(args: dict[str, Any], key: str) -> str | None:
    if args.get(key) is None:
        return None
    return _req_id(args, key)


def _limit(args: dict[str, Any], default: int = 50, maximum: int = 200) -> int:
    value = args.get("limit", default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid("limit : entier attendu.")
    if not 1 <= value <= maximum:
        raise _invalid(f"limit : entre 1 et {maximum}.")
    return value


def _opt_ticks(args: dict[str, Any], key: str) -> int | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _invalid(f"{key} : ticks entiers >= 0 attendus.")
    return value


def _opt_bool(args: dict[str, Any], key: str, default: bool = False) -> bool:
    value = args.get(key, default)
    if not isinstance(value, bool):
        raise _invalid(f"{key} : booléen attendu.")
    return value


def _opt_str(args: dict[str, Any], key: str, max_len: int = 64) -> str | None:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > max_len:
        raise _invalid(f"{key} : chaîne courte attendue.")
    return value


def _page(items: list[Any], limit: int) -> tuple[list[Any], dict[str, Any]]:
    return items[:limit], {
        "total": len(items),
        "limit": limit,
        "truncated": len(items) > limit,
    }


def _sanitize(value: Any) -> Any:
    """Copie profonde sans chemins locaux ni secrets (récursif)."""
    if isinstance(value, dict):
        return {
            k: _sanitize(v) for k, v in value.items()
            if k.lower() not in _STRIPPED_KEYS
        }
    if isinstance(value, list):
        return [_sanitize(v) for v in value]
    return copy.deepcopy(value)


def _as_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


def _sha256_file(path: Path) -> str | None:
    try:
        if path.stat().st_size > _HASH_MAX_BYTES:
            return None
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


# --------------------------------------------------------------------------
# Catalogues par défaut (sémantique YourCut ; un bundle peut les remplacer
# via catalogs/effects.json / catalogs/transitions.json)
# --------------------------------------------------------------------------

def _param(name: str, kind: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "type": kind, **extra}


_FINE_PARAMS = {
    "shake": [_param("preset", "enum", values=[
                  "nlox_shake_medium", "nlox_shake_small"]),
              _param("amplitude_px", "number", min=0.5, max=120),
              _param("frequency_hz", "number", min=1, max=30),
              _param("decay", "number", min=0, max=30),
              _param("seed", "integer", min=0, max=999999)],
    "punch_zoom": [_param("preset", "enum", values=[
                       "nlox_punch_drop", "nlox_punch_small"]),
                   _param("peak_pct", "number", min=0.5, max=150),
                   _param("decay", "number", min=0.5, max=30)],
    "velocity_curve": [_param("preset", "enum",
                              values=["nlox_velocity_u"]),
                       _param("speed_from", "number",
                              min=0.125, max=4),
                       _param("speed_to", "number", min=0.125, max=4),
                       _param("speed_mid", "number",
                              min=0.125, max=4),
                       _param("curve", "enum", values=[
                           "linear", "u", "ease_in", "ease_out",
                           "ease_in_out"])],
    "reframe_fill": [_param("preset", "enum",
                            values=["nlox_reframe_blur"]),
                     _param("reframe_mode", "enum",
                            values=["fill", "blur_fill"]),
                     _param("blur_sigma", "number", min=1, max=100),
                     _param("focal_x", "number", min=0, max=1),
                     _param("focal_y", "number", min=0, max=1)],
}

DEFAULT_EFFECT_CATALOG: list[dict[str, Any]] = [
    # Kinds posables par plan IA (core.operations.EFFECT_KINDS) et
    # rendus par le moteur local ; intensity 0..1 pilote l'effet.
    *[{"id": kind, "name_fr": name, "category": "montage_ia",
       "params": [_param("intensity", "number", min=0, max=1,
                         default=0.5),
                  *_FINE_PARAMS.get(kind, [])]}
      for kind, name in (
          ("fade_in", "Fondu entrant"), ("fade_out", "Fondu sortant"),
          ("zoom", "Zoom"), ("color", "Couleur"),
          ("shake", "Shake sur accent"), ("punch_zoom", "Punch zoom"),
          ("rotation", "Rotation"), ("velocity_curve", "Velocity"),
          ("flash", "Flash"), ("whip", "Whip pan"),
          ("reframe_fill", "Reframe plein cadre"),
          ("subject_track", "Tracking sujet"))],
    {"id": "blur", "name_fr": "Flou", "category": "image",
     "params": [_param("radius", "number", min=0, max=100, default=8)]},
    {"id": "brightness_contrast", "name_fr": "Luminosité / contraste",
     "category": "couleur",
     "params": [_param("brightness", "number", min=-1, max=1, default=0),
                _param("contrast", "number", min=-1, max=1, default=0)]},
    {"id": "saturation", "name_fr": "Saturation", "category": "couleur",
     "params": [_param("amount", "number", min=0, max=3, default=1)]},
    {"id": "crop", "name_fr": "Recadrage", "category": "image",
     "params": [_param("left", "number", min=0, max=1, default=0),
                _param("top", "number", min=0, max=1, default=0),
                _param("right", "number", min=0, max=1, default=0),
                _param("bottom", "number", min=0, max=1, default=0)]},
    {"id": "scale_position", "name_fr": "Échelle / position",
     "category": "image",
     "params": [_param("scale", "number", min=0.01, max=10, default=1),
                _param("x", "number", default=0),
                _param("y", "number", default=0)]},
    {"id": "opacity", "name_fr": "Opacité", "category": "image",
     "params": [_param("amount", "number", min=0, max=1, default=1)]},
    {"id": "chroma_key", "name_fr": "Incrustation chroma",
     "category": "image",
     "params": [_param("similarity", "number", min=0, max=1, default=0.3),
                _param("blend", "number", min=0, max=1, default=0.1)]},
    {"id": "audio_gain", "name_fr": "Gain audio", "category": "audio",
     "params": [_param("gain_db", "number", min=-60, max=24, default=0)]},
    {"id": "audio_fade", "name_fr": "Fondu audio", "category": "audio",
     "params": [_param("in_ticks", "integer", min=0, default=0),
                _param("out_ticks", "integer", min=0, default=0)]},
    {"id": "loudness_normalize", "name_fr": "Normalisation loudness",
     "category": "audio",
     "params": [_param("target_lufs", "number", min=-40, max=-6,
                       default=-14)]},
]

DEFAULT_TRANSITION_CATALOG: list[dict[str, Any]] = [
    {"id": "cut", "name_fr": "Coupe franche", "category": "base",
     "params": []},
    {"id": "crossfade", "name_fr": "Fondu enchaîné", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "fade_to_black", "name_fr": "Fondu au noir", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "fade_to_white", "name_fr": "Fondu au blanc", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "dip_to_color", "name_fr": "Fondu couleur", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "wipe", "name_fr": "Balayage", "category": "mouvement",
     "params": [_param("duration_ticks", "integer", min=0),
                _param("direction", "string",
                       enum=["left", "right", "up", "down"],
                       default="left")]},
    {"id": "slide", "name_fr": "Glissement", "category": "mouvement",
     "params": [_param("duration_ticks", "integer", min=0),
                _param("direction", "string",
                       enum=["left", "right", "up", "down"],
                       default="left")]},
    {"id": "zoom", "name_fr": "Zoom", "category": "mouvement",
     "params": [_param("duration_ticks", "integer", min=0)]},
]


# --------------------------------------------------------------------------
# Bundle local
# --------------------------------------------------------------------------

class _Bundle:
    """Un projet ``*.yourcut/`` lu depuis le disque (jamais écrit)."""

    def __init__(self, root: Path):
        self.root = root
        doc_path = root / "yourcut.json"
        try:
            raw = json.loads(doc_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ReadToolError(
                "invalid_bundle",
                f"Bundle illisible ({root.name}) : yourcut.json invalide.",
            ) from exc
        if not isinstance(raw, dict) or raw.get("format") != "yourcut.project":
            raise ReadToolError(
                "invalid_bundle",
                f"Bundle invalide ({root.name}) : format yourcut.project "
                "attendu.")
        self.doc: dict[str, Any] = raw
        project_id = raw.get("project_id")
        self.project_id = (
            project_id if isinstance(project_id, str) and _ID_RE.match(project_id)
            else root.name.removesuffix(".yourcut"))

    def section(self, name: str) -> list[dict[str, Any]]:
        return _as_list(self.doc.get(name))

    def inside(self, relative: Any) -> Path | None:
        """Résout un chemin relatif du bundle, confiné à sa racine.

        Refuse absolus, ``..`` et symlinks sortants. Le chemin résolu
        n'est jamais renvoyé à l'appelant (usage interne seulement).
        """
        if not isinstance(relative, str) or not relative:
            return None
        candidate = Path(relative)
        if candidate.is_absolute():
            return None
        try:
            resolved = (self.root / candidate).resolve()
            resolved.relative_to(self.root.resolve())
        except (OSError, ValueError, RuntimeError):
            return None
        return resolved

    def read_json_file(self, relative: str) -> Any | None:
        path = self.inside(relative)
        if path is None or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None


class ReadTools:
    """Les 14 outils de lecture sur une racine de bundles locale.

    ``root`` : dossier contenant des bundles ``*.yourcut/`` (ou un bundle
    unique). Racine absente/vide → ``yourcut_not_linked`` honnête.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)

    # -- découverte ------------------------------------------------------

    def _bundle_dirs(self) -> list[Path]:
        if not self.root.is_dir():
            raise ReadToolError(
                "yourcut_not_linked",
                "Aucun bundle YourCut lié : racine locale introuvable.")
        if (self.root / "yourcut.json").is_file():
            return [self.root]
        dirs = [
            child for child in sorted(self.root.iterdir(), key=lambda p: p.name)
            if child.is_dir() and (child / "yourcut.json").is_file()
            and not child.is_symlink()
        ]
        if not dirs:
            raise ReadToolError(
                "yourcut_not_linked",
                "Aucun projet YourCut lié dans la racine locale.")
        return dirs

    def _bundles(self) -> list[_Bundle]:
        return [_Bundle(d) for d in self._bundle_dirs()]

    def _project(self, project_id: str) -> _Bundle:
        for bundle in self._bundles():
            if bundle.project_id == project_id:
                return bundle
        raise ReadToolError(
            "project_not_found", f"Projet introuvable : {project_id}.")

    # -- résumés ---------------------------------------------------------

    @staticmethod
    def _project_summary(bundle: _Bundle) -> dict[str, Any]:
        doc = bundle.doc
        return {
            "project_id": bundle.project_id,
            "name": doc.get("name") or bundle.project_id,
            "schema_version": doc.get("schema_version"),
            "revision": doc.get("revision"),
            "settings": _sanitize(doc.get("settings") or {}),
            "counts": {
                "documents": len(bundle.section("documents")),
                "assets": len(bundle.section("assets")),
                "timelines": len(bundle.section("timelines")),
                "effects": len(bundle.section("effects")),
                "caption_tracks": len(bundle.section("captions")),
            },
        }

    # -- 1-2. projets ------------------------------------------------------

    def project_list(self, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = args or {}
        _check_args(args, {"limit"}, "yourcut.project_list")
        limit = _limit(args)
        summaries = [self._project_summary(b) for b in self._bundles()]
        page, meta = _page(summaries, limit)
        return {"projects": page, **meta}

    def project_get(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id"}, "yourcut.project_get")
        bundle = self._project(_req_id(args, "project_id"))
        summary = self._project_summary(bundle)
        summary["documents"] = _sanitize(bundle.section("documents"))
        summary["history_head"] = (bundle.doc.get("history") or {}).get("head")
        summary["generator"] = bundle.doc.get("generator")
        return summary

    # -- 3. timeline -------------------------------------------------------

    def timeline_get(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "timeline_id", "limit"},
                    "yourcut.timeline_get")
        bundle = self._project(_req_id(args, "project_id"))
        timelines = bundle.section("timelines")
        if not timelines:
            raise ReadToolError(
                "timeline_not_found",
                f"Aucune timeline dans le projet {bundle.project_id}.")
        wanted = _opt_id(args, "timeline_id")
        timeline = next(
            (t for t in timelines if t.get("id") == wanted), None) \
            if wanted else timelines[0]
        if timeline is None:
            raise ReadToolError(
                "timeline_not_found", f"Timeline introuvable : {wanted}.")
        clips = _as_list(timeline.get("clips"))
        clips = sorted(
            clips,
            key=lambda c: (str(c.get("track", "")),
                           c.get("start_ticks") or 0))
        duration = 0
        tracks: dict[str, int] = {}
        for clip in clips:
            start = clip.get("start_ticks") or 0
            end = start + (clip.get("duration_ticks") or 0)
            if isinstance(end, (int, float)):
                duration = max(duration, int(end))
            track = str(clip.get("track", "?"))
            tracks[track] = tracks.get(track, 0) + 1
        page, meta = _page(_sanitize(clips), _limit(args, default=100))
        return {
            "project_id": bundle.project_id,
            "revision": bundle.doc.get("revision"),
            "timeline_id": timeline.get("id"),
            "name": timeline.get("name"),
            "duration_ticks": duration,
            "duration_s": duration / TICKS_PER_SECOND,
            "tracks": [{"track": t, "clips": n}
                       for t, n in sorted(tracks.items())],
            "clips": page,
            **meta,
        }

    # -- 4-5. assets -------------------------------------------------------

    @staticmethod
    def _asset_online(bundle: _Bundle, asset: dict[str, Any]) -> bool:
        for relative in asset.get("paths") or []:
            path = bundle.inside(relative)
            if path is not None and path.is_file():
                return True
        return False

    def asset_list(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "kind", "limit"},
                    "yourcut.asset_list")
        bundle = self._project(_req_id(args, "project_id"))
        kind = _opt_str(args, "kind")
        assets = bundle.section("assets")
        if kind:
            assets = [a for a in assets if a.get("kind") == kind]
        items = []
        for asset in assets:
            item = _sanitize({k: asset.get(k) for k in
                              ("id", "kind", "sha256", "probe", "rights",
                               "craft_refs", "audio_only")
                              if k in asset})
            item["online"] = self._asset_online(bundle, asset)
            items.append(item)
        page, meta = _page(items, _limit(args))
        return {"project_id": bundle.project_id, "assets": page, **meta}

    def asset_probe(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "asset_id"}, "yourcut.asset_probe")
        bundle = self._project(_req_id(args, "project_id"))
        asset_id = _req_id(args, "asset_id")
        asset = next((a for a in bundle.section("assets")
                      if a.get("id") == asset_id), None)
        if asset is None:
            raise ReadToolError(
                "asset_not_found", f"Asset introuvable : {asset_id}.")
        online_path = None
        for relative in asset.get("paths") or []:
            path = bundle.inside(relative)
            if path is not None and path.is_file():
                online_path = path
                break
        probe = asset.get("probe")
        result: dict[str, Any] = {
            "project_id": bundle.project_id,
            "asset_id": asset_id,
            "kind": asset.get("kind"),
            "audio_only": asset.get("audio_only") is True,
            "online": online_path is not None,
            "probe": _sanitize(probe) if isinstance(probe, dict) else None,
            "probe_status": "stored" if isinstance(probe, dict)
                            else "unavailable",
            "sha256": asset.get("sha256"),
            "size_bytes": online_path.stat().st_size if online_path else None,
            "hash_verified": None,
        }
        if online_path is not None and isinstance(asset.get("sha256"), str):
            digest = _sha256_file(online_path)
            if digest is not None:
                result["hash_verified"] = (
                    digest == asset["sha256"].removeprefix("sha256:"))
        return result

    # -- 6-7. catalogues ---------------------------------------------------

    def _catalog(self, args: dict[str, Any], tool: str, filename: str,
                 default: list[dict[str, Any]]) -> dict[str, Any]:
        _check_args(args, {"project_id", "category", "limit"}, tool)
        entries, source = default, "builtin"
        project_id = _opt_id(args, "project_id")
        if project_id:
            bundle = self._project(project_id)
            stored = bundle.read_json_file(f"catalogs/{filename}")
            stored_list = stored.get("entries") if isinstance(stored, dict) \
                else stored
            if isinstance(stored_list, list) and stored_list:
                entries = _as_list(stored_list)
                source = "bundle"
        category = _opt_str(args, "category")
        if category:
            entries = [e for e in entries if e.get("category") == category]
        page, meta = _page(_sanitize(entries), _limit(args, default=100))
        return {"source": source, "entries": page, **meta}

    def effect_catalog(self, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._catalog(args or {}, "yourcut.effect_catalog",
                             "effects.json", DEFAULT_EFFECT_CATALOG)

    def transition_catalog(self, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._catalog(args or {}, "yourcut.transition_catalog",
                             "transitions.json", DEFAULT_TRANSITION_CATALOG)

    # -- 8. historique -------------------------------------------------------

    def history_list(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "limit"}, "yourcut.history_list")
        bundle = self._project(_req_id(args, "project_id"))
        history = bundle.doc.get("history") or {}
        operations: list[dict[str, Any]] = _as_list(history.get("operations"))
        seen = {op.get("id") for op in operations if op.get("id")}
        history_dir = bundle.inside("history")
        if history_dir is not None and history_dir.is_dir():
            for file in sorted(history_dir.iterdir(), key=lambda p: p.name):
                if file.is_symlink() or not file.is_file():
                    continue
                entries: list[Any] = []
                try:
                    if file.suffix == ".jsonl":
                        entries = [json.loads(line) for line in
                                   file.read_text(encoding="utf-8").splitlines()
                                   if line.strip()]
                    elif file.suffix == ".json":
                        data = json.loads(file.read_text(encoding="utf-8"))
                        entries = data if isinstance(data, list) else [data]
                except (OSError, ValueError):
                    continue  # entrée illisible ignorée, jamais inventée
                for entry in entries:
                    if isinstance(entry, dict) and entry.get("id") not in seen:
                        operations.append(entry)
                        if entry.get("id"):
                            seen.add(entry["id"])
        operations.sort(key=lambda op: (
            op.get("revision_after") or op.get("revision") or 0,
            str(op.get("created_at") or "")))
        page, meta = _page(_sanitize(operations),
                           _limit(args, default=50, maximum=500))
        return {"project_id": bundle.project_id,
                "head": history.get("head"),
                "operations": page, **meta}

    # -- 9. rendus -----------------------------------------------------------

    def render_status(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "render_id", "limit"},
                    "yourcut.render_status")
        bundle = self._project(_req_id(args, "project_id"))
        renders = (bundle.section("renders")
                   or bundle.section("render_jobs")
                   or _as_list((bundle.doc.get("render") or {}).get("jobs")))
        wanted = _opt_id(args, "render_id")
        if wanted:
            render = next((r for r in renders if r.get("id") == wanted), None)
            if render is None:
                raise ReadToolError(
                    "render_not_found", f"Rendu introuvable : {wanted}.")
            return {"project_id": bundle.project_id,
                    "render": _sanitize(render)}
        page, meta = _page(_sanitize(renders), _limit(args))
        return {"project_id": bundle.project_id,
                "status": "none" if not renders else "listed",
                "renders": page, **meta}

    # -- 10. QA ---------------------------------------------------------------

    def qa_report(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "render_id", "report_id"},
                    "yourcut.qa_report")
        bundle = self._project(_req_id(args, "project_id"))
        render_id = _opt_id(args, "render_id")
        report_id = _opt_id(args, "report_id")
        stored = bundle.section("qa_reports")
        qa_dir = bundle.inside("previews/qa")
        if qa_dir is not None and qa_dir.is_dir():
            for file in sorted(qa_dir.glob("*.json"), key=lambda p: p.name):
                if file.is_symlink():
                    continue
                data = bundle.read_json_file(f"previews/qa/{file.name}")
                if isinstance(data, dict):
                    stored.append(data)
        match = None
        for report in stored:
            if report_id and report.get("id") != report_id \
                    and report.get("report_id") != report_id:
                continue
            if render_id and report.get("render_id") != render_id \
                    and report.get("render_artifact") != render_id:
                continue
            match = report  # dernier correspondant = plus récent (trié)
        if match is not None:
            return {"project_id": bundle.project_id, "source": "stored",
                    "report": _sanitize(match)}
        if report_id or render_id:
            raise ReadToolError(
                "qa_unavailable",
                "Aucun rapport QA stocké pour cette demande.")
        return {"project_id": bundle.project_id, "source": "bundle_checks",
                "report": self._bundle_qa_checks(bundle)}

    def _bundle_qa_checks(self, bundle: _Bundle) -> dict[str, Any]:
        """Contrôles d'intégrité du bundle (pas une analyse de rendu)."""
        checks: list[dict[str, Any]] = []
        asset_ids = {a.get("id") for a in bundle.section("assets")}
        missing, offline = [], []
        for asset in bundle.section("assets"):
            if not self._asset_online(bundle, asset):
                offline.append(asset.get("id"))
        for timeline in bundle.section("timelines"):
            for clip in _as_list(timeline.get("clips")):
                if clip.get("asset") and clip["asset"] not in asset_ids:
                    missing.append(clip.get("id"))
                if (clip.get("duration_ticks") or 0) <= 0:
                    checks.append({
                        "code": "clip_duration_invalid", "severity": "warn",
                        "detail": f"Clip {clip.get('id')} sans durée positive."})
        if missing:
            checks.append({
                "code": "clip_asset_missing", "severity": "fail",
                "detail": f"Clips référençant un asset absent : {missing}."})
        if offline:
            checks.append({
                "code": "asset_offline", "severity": "warn",
                "detail": f"Assets hors ligne dans le bundle : {offline}."})
        for track in bundle.section("captions"):
            cues = sorted(_as_list(track.get("cues")),
                          key=lambda c: c.get("start_ticks") or 0)
            for prev, cue in zip(cues, cues[1:]):
                if (cue.get("start_ticks") or 0) < (prev.get("end_ticks") or 0):
                    checks.append({
                        "code": "caption_overlap", "severity": "warn",
                        "detail": f"Sous-titres chevauchants "
                                  f"({track.get('id')})."})
                    break
            for cue in cues:
                span = (cue.get("end_ticks") or 0) - (cue.get("start_ticks") or 0)
                text = str(cue.get("text") or "")
                if span > 0 and len(text) / (span / TICKS_PER_SECOND) > 20:
                    checks.append({
                        "code": "caption_reading_speed", "severity": "warn",
                        "detail": f"Sous-titre > 20 caractères/s "
                                  f"({cue.get('id')})."})
                    break
        # Garde QA audio-only (P1-7) : preuve de séparation V1/A1,
        # aucune frame d'un asset son-seul à l'écran.
        try:
            from .audio_only import audit_document as _ao_audit
        except ImportError:  # chargement top-level (tests)
            from audio_only import audit_document as _ao_audit  # type: ignore
        audio_only_audit = _ao_audit(bundle.doc)
        if audio_only_audit["audio_only_assets"]:
            checks.append({
                "code": "audio_only_separation",
                "severity": "ok" if audio_only_audit["ok"] else "fail",
                "detail": audio_only_audit["proof_fr"]})
        if not checks:
            checks.append({"code": "bundle_integrity", "severity": "ok",
                           "detail": "Aucun problème d'intégrité détecté."})
        status = "fail" if any(c["severity"] == "fail" for c in checks) else \
            "warn" if any(c["severity"] == "warn" for c in checks) else "pass"
        return {
            "status": status,
            "checks": checks,
            "audio_only": audio_only_audit,
            "unverified": [
                "Rendu réel non analysé (aucun rapport QA stocké)",
                "Loudness, plans noirs et silences non mesurés",
                "Visionnage complet humain",
            ],
        }

    # -- 11-12. aperçus (références seulement, jamais le média) -------------

    def _preview_refs(self, bundle: _Bundle) -> list[dict[str, Any]]:
        """Références d'aperçus stockés : index JSON + fichiers previews/.

        Sortie : identifiant d'artefact + hash + métadonnées. Jamais de
        chemin, jamais de contenu image (le rendu d'un aperçu manquant
        serait une écriture, hors périmètre lecture).
        """
        refs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in bundle.section("previews"):
            ref_id = entry.get("id") or entry.get("artifact_id") \
                or entry.get("ref")
            if not isinstance(ref_id, str) or ref_id in seen:
                continue
            seen.add(ref_id)
            raw_kind = entry.get("kind") or "frame"
            refs.append({
                "artifact_id": ref_id,
                "kind": "contact_sheet" if "contact" in str(raw_kind)
                        else "frame",
                "raw_kind": raw_kind,
                "timeline_id": entry.get("timeline_id"),
                "at_ticks": entry.get("at_ticks"),
                "sha256": entry.get("sha256"),
                "media_type": entry.get("media_type"),
                "width": entry.get("width"),
                "height": entry.get("height"),
                "size_bytes": entry.get("size_bytes"),
                "source": "index",
            })
        previews_dir = bundle.inside("previews")
        if previews_dir is not None and previews_dir.is_dir():
            for file in sorted(previews_dir.rglob("*"),
                               key=lambda p: str(p)):
                if file.is_symlink() or not file.is_file() \
                        or file.suffix.lower() not in _PREVIEW_SUFFIXES:
                    continue
                # Confinement : aucun lien sortant, même via sous-dossier.
                try:
                    file.resolve().relative_to(previews_dir.resolve())
                except ValueError:
                    continue
                stem = re.sub(r"[^A-Za-z0-9_.\-]", "_", file.stem)
                ref_id = f"preview_{stem}"
                if ref_id in seen:
                    continue
                seen.add(ref_id)
                lower = file.stem.lower()
                kind = "contact_sheet" if "contact" in lower else "frame"
                at_ticks = None
                # Borné : art_<hex> ne doit pas donner un at_ticks inventé.
                match = re.search(
                    r"(?:^|[_\-])(?:at|t)[_\-]?(\d+)(?:[_\-]|$)", lower)
                if match:
                    at_ticks = int(match.group(1))
                refs.append({
                    "artifact_id": ref_id,
                    "kind": kind,
                    "timeline_id": None,
                    "at_ticks": at_ticks,
                    "sha256": _sha256_file(file),
                    "media_type": _MEDIA_TYPES[file.suffix.lower()],
                    "width": None,
                    "height": None,
                    "size_bytes": file.stat().st_size,
                    "source": "file",
                })
        return refs

    def preview_frame(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "timeline_id", "at_ticks"},
                    "yourcut.preview_frame")
        bundle = self._project(_req_id(args, "project_id"))
        timeline_id = _opt_id(args, "timeline_id")
        at_ticks = _opt_ticks(args, "at_ticks")
        frames = [r for r in self._preview_refs(bundle)
                  if r["kind"] == "frame"
                  and (timeline_id is None
                       or r["timeline_id"] in (None, timeline_id))]
        if not frames:
            raise ReadToolError(
                "preview_unavailable",
                "Aucun aperçu stocké dans le bundle ; la lecture ne rend "
                "pas d'image.")
        if at_ticks is not None:
            timed = [r for r in frames if isinstance(r["at_ticks"], int)]
            if timed:
                chosen = min(timed, key=lambda r: abs(r["at_ticks"] - at_ticks))
                return {"project_id": bundle.project_id,
                        "requested_at_ticks": at_ticks,
                        "exact": chosen["at_ticks"] == at_ticks,
                        "preview": chosen}
        return {"project_id": bundle.project_id,
                "requested_at_ticks": at_ticks,
                "exact": at_ticks is None,
                "preview": frames[0]}

    def preview_contact_sheet(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "timeline_id", "limit"},
                    "yourcut.preview_contact_sheet")
        bundle = self._project(_req_id(args, "project_id"))
        timeline_id = _opt_id(args, "timeline_id")
        refs = self._preview_refs(bundle)
        sheets = [r for r in refs if r["kind"] == "contact_sheet"
                  and (timeline_id is None
                       or r["timeline_id"] in (None, timeline_id))]
        frames = [r for r in refs if r["kind"] == "frame"]
        if not sheets and not frames:
            raise ReadToolError(
                "preview_unavailable",
                "Aucune planche-contact ni aperçu stocké dans le bundle.")
        page, meta = _page(frames, _limit(args, default=60, maximum=200))
        return {"project_id": bundle.project_id,
                "contact_sheet": sheets[-1] if sheets else None,
                "frames": page, **meta}

    # -- 13. forme d'onde -----------------------------------------------------

    def audio_waveform(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "asset_id", "timeline_id",
                           "buckets", "limit"},
                    "yourcut.audio_waveform")
        bundle = self._project(_req_id(args, "project_id"))
        asset_id = _opt_id(args, "asset_id")
        timeline_id = _opt_id(args, "timeline_id")
        buckets = args.get("buckets", 200)
        if isinstance(buckets, bool) or not isinstance(buckets, int) \
                or not 1 <= buckets <= 2000:
            raise _invalid("buckets : entier entre 1 et 2000.")
        limit = _limit(args, default=2000, maximum=2000)

        peaks: list[float] | None = None
        source = None
        # 1. waveform portée par l'asset / la timeline dans yourcut.json
        holders: list[dict[str, Any]] = []
        if asset_id:
            asset = next((a for a in bundle.section("assets")
                          if a.get("id") == asset_id), None)
            if asset is None:
                raise ReadToolError(
                    "asset_not_found", f"Asset introuvable : {asset_id}.")
            holders.append(asset)
        if timeline_id:
            timeline = next((t for t in bundle.section("timelines")
                             if t.get("id") == timeline_id), None)
            if timeline is None:
                raise ReadToolError(
                    "timeline_not_found",
                    f"Timeline introuvable : {timeline_id}.")
            holders.append(timeline)
        for holder in holders:
            waveform = holder.get("waveform")
            if isinstance(waveform, dict) and isinstance(
                    waveform.get("peaks"), list):
                peaks, source = waveform["peaks"], "index"
                break
        # 2. fichier previews/waveform*.json stocké
        if peaks is None:
            previews_dir = bundle.inside("previews")
            if previews_dir is not None and previews_dir.is_dir():
                for file in sorted(previews_dir.glob("waveform*.json"),
                                   key=lambda p: p.name):
                    if file.is_symlink():
                        continue
                    if asset_id and asset_id not in file.stem \
                            and file.stem != "waveform":
                        continue
                    data = bundle.read_json_file(f"previews/{file.name}")
                    raw = data.get("peaks") if isinstance(data, dict) else data
                    if isinstance(raw, list) and raw:
                        peaks, source = raw, "file"
                        break
        if not peaks:
            raise ReadToolError(
                "waveform_unavailable",
                "Aucune forme d'onde stockée dans le bundle ; la lecture "
                "ne décode pas l'audio.")
        values: list[float] = []
        for peak in peaks:
            if isinstance(peak, (int, float)) and not isinstance(peak, bool) \
                    and math.isfinite(peak):
                values.append(float(peak))
            elif isinstance(peak, dict):  # {min, max} -> amplitude
                lo, hi = peak.get("min"), peak.get("max")
                if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
                    values.append(max(abs(float(lo)), abs(float(hi))))
        if not values:
            raise ReadToolError(
                "waveform_unavailable", "Forme d'onde stockée illisible.")
        if len(values) > buckets:  # réduction par max absolu, déterministe
            step = len(values) / buckets
            values = [
                max(values[int(i * step):max(int((i + 1) * step),
                                             int(i * step) + 1)],
                    key=abs)
                for i in range(buckets)
            ]
        page, meta = _page(values, limit)
        return {"project_id": bundle.project_id, "asset_id": asset_id,
                "timeline_id": timeline_id, "source": source,
                "peaks": page, **meta}

    # -- 14. sous-titres -------------------------------------------------------

    def captions_get(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "track_id", "language",
                           "include_words", "limit"},
                    "yourcut.captions_get")
        bundle = self._project(_req_id(args, "project_id"))
        track_id = _opt_id(args, "track_id")
        language = _opt_str(args, "language", max_len=35)
        include_words = _opt_bool(args, "include_words")
        tracks = bundle.section("captions")
        if track_id:
            tracks = [t for t in tracks if t.get("id") == track_id]
        if language:
            tracks = [t for t in tracks if t.get("language") == language]
        if not tracks:
            raise ReadToolError(
                "captions_not_found",
                "Aucune piste de sous-titres correspondante dans le bundle.")
        limit = _limit(args, default=200, maximum=1000)
        out_tracks, total_cues = [], 0
        for track in tracks:
            cues = sorted(_as_list(track.get("cues")),
                          key=lambda c: c.get("start_ticks") or 0)
            total_cues += len(cues)
            clean_cues = []
            for cue in cues[:limit]:
                clean = {k: cue.get(k) for k in
                         ("id", "start_ticks", "end_ticks", "text")
                         if k in cue}
                if include_words and isinstance(cue.get("words"), list):
                    clean["words"] = _sanitize(cue["words"])
                clean_cues.append(clean)
            out_tracks.append({
                "track_id": track.get("id"),
                "language": track.get("language"),
                "name": track.get("name"),
                "cues": clean_cues,
                "total": len(cues),
                "limit": limit,
                "truncated": len(cues) > limit,
            })
        return {"project_id": bundle.project_id, "tracks": out_tracks,
                "total": total_cues, "limit": limit,
                "truncated": any(t["truncated"] for t in out_tracks)}

    # -- dispatch ---------------------------------------------------------------

    def call(self, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Appelle un outil par son nom ``yourcut.*`` (args validés)."""
        handler = _HANDLERS.get(tool)
        if handler is None:
            raise ReadToolError("unknown_tool", f"Outil inconnu : {tool}.")
        return handler(self, args or {})


_HANDLERS: dict[str, Callable[[ReadTools, dict[str, Any]], dict[str, Any]]] = {
    "yourcut.project_list": ReadTools.project_list,
    "yourcut.project_get": ReadTools.project_get,
    "yourcut.timeline_get": ReadTools.timeline_get,
    "yourcut.asset_list": ReadTools.asset_list,
    "yourcut.asset_probe": ReadTools.asset_probe,
    "yourcut.effect_catalog": ReadTools.effect_catalog,
    "yourcut.transition_catalog": ReadTools.transition_catalog,
    "yourcut.history_list": ReadTools.history_list,
    "yourcut.render_status": ReadTools.render_status,
    "yourcut.qa_report": ReadTools.qa_report,
    "yourcut.preview_frame": ReadTools.preview_frame,
    "yourcut.preview_contact_sheet": ReadTools.preview_contact_sheet,
    "yourcut.audio_waveform": ReadTools.audio_waveform,
    "yourcut.captions_get": ReadTools.captions_get,
}


# --------------------------------------------------------------------------
# Spécifications MCP (inputSchema fermé typé, outputSchema, annotations)
# --------------------------------------------------------------------------

_ID_SCHEMA = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}


def _limit_schema(default: int, maximum: int) -> dict[str, Any]:
    return {"type": "integer", "minimum": 1, "maximum": maximum,
            "default": default}


def _input(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties,
            "required": required, "additionalProperties": False}


def _output(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties,
            "additionalProperties": True}


_PAGE_PROPS = {
    "total": {"type": "integer"}, "limit": {"type": "integer"},
    "truncated": {"type": "boolean"},
}
_PROJECT_PROPS = {"project_id": _ID_SCHEMA, **_PAGE_PROPS}


def _spec(name: str, description: str, input_schema: dict[str, Any],
          output_schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "scope": SCOPE_READ,
        "annotations": dict(READ_ANNOTATIONS),
        "inputSchema": input_schema,
        "outputSchema": output_schema,
    }


TOOL_SPECS: list[dict[str, Any]] = [
    _spec("yourcut.project_list",
          "Liste les projets YourCut liés (bundle local).",
          _input({"limit": _limit_schema(50, 200)}, []),
          _output({"projects": {"type": "array"}, **_PAGE_PROPS})),
    _spec("yourcut.project_get",
          "Détail d'un projet : réglages, documents, compteurs, révision.",
          _input({"project_id": _ID_SCHEMA}, ["project_id"]),
          _output({"project_id": _ID_SCHEMA, "name": {"type": "string"},
                   "revision": {"type": ["integer", "null"]},
                   "settings": {"type": "object"},
                   "documents": {"type": "array"},
                   "counts": {"type": "object"}})),
    _spec("yourcut.timeline_get",
          "Timeline d'un projet : pistes et clips en ticks, paginés.",
          _input({"project_id": _ID_SCHEMA, "timeline_id": _ID_SCHEMA,
                  "limit": _limit_schema(100, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "timeline_id": _ID_SCHEMA,
                   "duration_ticks": {"type": "integer"},
                   "tracks": {"type": "array"},
                   "clips": {"type": "array"}})),
    _spec("yourcut.asset_list",
          "Assets d'un projet (par asset_id, jamais par chemin).",
          _input({"project_id": _ID_SCHEMA,
                  "kind": {"type": "string", "maxLength": 64},
                  "limit": _limit_schema(50, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "assets": {"type": "array"}})),
    _spec("yourcut.asset_probe",
          "Probe stocké d'un asset, présence locale et hash vérifié.",
          _input({"project_id": _ID_SCHEMA, "asset_id": _ID_SCHEMA},
                 ["project_id", "asset_id"]),
          _output({"project_id": _ID_SCHEMA, "asset_id": _ID_SCHEMA,
                   "online": {"type": "boolean"},
                   "probe": {"type": ["object", "null"]},
                   "probe_status": {"enum": ["stored", "unavailable"]},
                   "hash_verified": {"type": ["boolean", "null"]}})),
    _spec("yourcut.effect_catalog",
          "Catalogue des effets (bundle si présent, sinon intégré).",
          _input({"project_id": _ID_SCHEMA,
                  "category": {"type": "string", "maxLength": 64},
                  "limit": _limit_schema(100, 200)}, []),
          _output({"source": {"enum": ["builtin", "bundle"]},
                   "entries": {"type": "array"}, **_PAGE_PROPS})),
    _spec("yourcut.transition_catalog",
          "Catalogue des transitions (bundle si présent, sinon intégré).",
          _input({"project_id": _ID_SCHEMA,
                  "category": {"type": "string", "maxLength": 64},
                  "limit": _limit_schema(100, 200)}, []),
          _output({"source": {"enum": ["builtin", "bundle"]},
                   "entries": {"type": "array"}, **_PAGE_PROPS})),
    _spec("yourcut.history_list",
          "Journal d'opérations du projet (append-only, lecture).",
          _input({"project_id": _ID_SCHEMA,
                  "limit": _limit_schema(50, 500)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "operations": {"type": "array"}})),
    _spec("yourcut.render_status",
          "État des rendus connus du bundle (aucun rendu lancé).",
          _input({"project_id": _ID_SCHEMA, "render_id": _ID_SCHEMA,
                  "limit": _limit_schema(50, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "renders": {"type": "array"}})),
    _spec("yourcut.qa_report",
          "Rapport QA stocké, sinon contrôles d'intégrité du bundle "
          "étiquetés avec unverified explicite.",
          _input({"project_id": _ID_SCHEMA, "render_id": _ID_SCHEMA,
                  "report_id": _ID_SCHEMA}, ["project_id"]),
          _output({"project_id": _ID_SCHEMA,
                   "source": {"enum": ["stored", "bundle_checks"]},
                   "report": {"type": "object"}})),
    _spec("yourcut.preview_frame",
          "Référence (id + hash) de l'aperçu stocké le plus proche ; "
          "preview_unavailable si aucun, jamais de rendu en lecture.",
          _input({"project_id": _ID_SCHEMA, "timeline_id": _ID_SCHEMA,
                  "at_ticks": {"type": "integer", "minimum": 0}},
                 ["project_id"]),
          _output({"project_id": _ID_SCHEMA, "exact": {"type": "boolean"},
                   "preview": {"type": "object"}})),
    _spec("yourcut.preview_contact_sheet",
          "Référence de planche-contact stockée et aperçus paginés.",
          _input({"project_id": _ID_SCHEMA, "timeline_id": _ID_SCHEMA,
                  "limit": _limit_schema(60, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS,
                   "contact_sheet": {"type": ["object", "null"]},
                   "frames": {"type": "array"}})),
    _spec("yourcut.audio_waveform",
          "Peaks de forme d'onde stockés, réduits à buckets ; "
          "waveform_unavailable si aucun, jamais de décodage en lecture.",
          _input({"project_id": _ID_SCHEMA, "asset_id": _ID_SCHEMA,
                  "timeline_id": _ID_SCHEMA,
                  "buckets": {"type": "integer", "minimum": 1,
                              "maximum": 2000, "default": 200},
                  "limit": _limit_schema(2000, 2000)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "peaks": {"type": "array"}})),
    _spec("yourcut.captions_get",
          "Pistes de sous-titres et cues en ticks, paginés par piste.",
          _input({"project_id": _ID_SCHEMA, "track_id": _ID_SCHEMA,
                  "language": {"type": "string", "maxLength": 35},
                  "include_words": {"type": "boolean", "default": False},
                  "limit": _limit_schema(200, 1000)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "tracks": {"type": "array"}})),
]


def tool_specs() -> list[dict[str, Any]]:
    """Copie profonde des 14 spécifications (annotations readOnly)."""
    return copy.deepcopy(TOOL_SPECS)
