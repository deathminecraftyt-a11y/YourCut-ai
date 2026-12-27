"""Proxies natifs bundle ``yourcut.asset_proxy_*`` (L15, 2026-12-23).

Patron ``asset_import`` / écritures canoniques : validation complète
avant la demande d'approbation renforcée signée, exécution seulement
après approbation humaine hors MCP, aucun chemin renvoyé à l'IA.

Choix d'architecture (agent-13 cycle 2) : **natif bundle**, pas
FilmCraft. L'entrée sémantique Craft ``asset_proxy_create ->
media.createProxies`` reste une cible desktop future non branchée au
serveur (aucun pont asset_id -> ItemId, aucun binaire Craft configuré
dans le serveur) ; l'outil MCP produit transcode avec le moteur
FFmpeg déjà présent (``JobKind.PROXY``, preset fermé ``proxy-540p``
960x540). Ne jamais présenter ce lot comme « proxies FilmCraft
branchés ».

Décisions explicites de ce lot :

- **Synchrone borné** (pas de job) : un seul preset 540p, timeout
  moteur borné ; la description de l'outil l'annonce. Un job suivi
  par ``job_status`` serait un lot suivant si les médias longs
  l'exigent.
- **Révision inchangée** (comme ``asset_import``) : la révision est
  synchronisée au journal WritePath ; créer un proxy ou basculer le
  mode ne change pas l'état documentaire de montage. Journalisé dans
  ``history.operations`` à révision égale.
- **Mode projet** ``settings.proxy_mode`` (``proxy``|``original``,
  défaut ``original``), comme la préférence globale FilmCraft
  ``media.toggleProxies`` — pas par clip. Aucun fichier supprimé :
  ``media.detachProxies`` reste interdit, le retour aux originaux
  passe par ``mode=original``.
- **Export toujours original** : la résolution d'asset du rendu
  (``jobs_render._asset_file``) ne lit que ``assets[].paths`` et ne
  suit jamais ``proxy_mode``. La consommation du mode est la lecture
  (``asset_proxy_status`` + ``asset_probe.source_used``).
- Proxy publié content-addressed sous ``proxies/<sha256>.mp4``,
  jamais d'écrasement ; rejeu même source+preset = ``already_created``
  sans re-transcode. Proxy périmé = ``source_sha256`` différent du
  hash actuel de l'asset.
"""

from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.mcp.asset_import import _atomic_write_json
from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = [
    "ProxyError", "PRESETS", "MODES", "proxy_status",
    "validate_create", "execute_create",
    "validate_toggle", "execute_toggle",
]

#: Catalogue fermé du lot 1 : un seul preset réel côté FFmpeg.
#: Catalogue fermé adaptatif (986) : trois échelons réels FFmpeg.
PRESETS = ("proxy-360p", "proxy-540p", "proxy-720p")
PRESET_DIMS = {"proxy-360p": (640, 360), "proxy-540p": (960, 540),
               "proxy-720p": (1280, 720)}
MODES = ("proxy", "original", "hires", "auto")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class ProxyError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR, sans chemin."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    try:
        return _find_bundle(root, project_id)
    except CanonicalToolError as exc:
        raise ProxyError(exc.code, exc.message_fr) from None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _asset(doc: dict, asset_id: str) -> dict:
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict) and a.get("id") == asset_id),
                 None)
    if asset is None:
        raise ProxyError(
            "asset_not_found", f"Asset introuvable : {asset_id}.")
    return asset


def _mode(doc: dict) -> str:
    settings = doc.get("settings") if isinstance(
        doc.get("settings"), dict) else {}
    mode = settings.get("proxy_mode")
    # "auto" (988) est résolu à l'écriture, jamais persisté tel quel.
    return mode if mode in ("proxy", "original", "hires") \
        else "original"


def _original_file(bundle: Path, asset: dict) -> Optional[Path]:
    """Fichier original confiné de l'asset, ou None (hors ligne)."""
    base = bundle.resolve()
    for relative in asset.get("paths") or []:
        if not isinstance(relative, str) or not relative \
                or Path(relative).is_absolute():
            continue
        candidate = bundle / relative
        if candidate.is_symlink() or not candidate.is_file():
            continue
        if base not in candidate.resolve().parents:
            continue
        return candidate.resolve()
    return None


def _proxy_record(bundle: Path, doc: dict, asset: dict) -> Optional[dict]:
    """Enregistrement proxy public (jamais de chemin) ou None."""
    proxy = asset.get("proxy")
    if not isinstance(proxy, dict):
        return None
    source_sha = str(asset.get("sha256") or "").removeprefix("sha256:")
    stale = proxy.get("source_sha256") != source_sha
    online = False
    relative = proxy.get("path")
    if isinstance(relative, str) and relative.startswith("proxies/") \
            and ".." not in Path(relative).parts:
        candidate = bundle / relative
        if not candidate.is_symlink() and candidate.is_file() \
                and bundle.resolve() in candidate.resolve().parents:
            online = _sha256_file(candidate) == proxy.get("sha256")
    return {
        "preset": proxy.get("preset"),
        "sha256": proxy.get("sha256"),
        "source_sha256": proxy.get("source_sha256"),
        "width": proxy.get("width"),
        "height": proxy.get("height"),
        "fps": proxy.get("fps"),
        "duration_ms": proxy.get("duration_ms"),
        "size_bytes": proxy.get("size_bytes"),
        "stale": stale,
        "online": online,
    }


def _hires_record(bundle: Path, doc: dict,
                  asset: dict) -> Optional[dict]:
    """Palier hires (1139) : asset lié par media_organize
    (media_tiers.hires_asset_id), relu en ligne/hash/dimensions,
    jamais de chemin. None si aucun lien."""
    tiers = asset.get("media_tiers") \
        if isinstance(asset.get("media_tiers"), dict) else {}
    hires_id = tiers.get("hires_asset_id")
    if not isinstance(hires_id, str) or not hires_id:
        return None
    target = next((a for a in doc.get("assets") or []
                   if isinstance(a, dict) and a.get("id") == hires_id),
                  None)
    if target is None:
        return {"asset_id": hires_id, "online": False,
                "hash_verified": False, "missing": True}
    path = _original_file(bundle, target)
    sha = str(target.get("sha256") or "").removeprefix("sha256:")
    probe = target.get("probe") \
        if isinstance(target.get("probe"), dict) else {}
    return {
        "asset_id": hires_id,
        "sha256": sha or None,
        "width": probe.get("width"), "height": probe.get("height"),
        "online": path is not None,
        "hash_verified": bool(path is not None and sha
                              and _sha256_file(path) == sha),
        "missing": False,
    }


def _source_used(doc: dict, record: Optional[dict],
                 hires: Optional[dict] = None) -> tuple[str, Optional[str]]:
    """Source que la lecture sert : proxy/hires seulement si le
    mode le demande et le palier est présent et en ligne (proxy
    non périmé) ; sinon original + raison typée."""
    mode = _mode(doc)
    if mode == "hires":
        if hires is None:
            return "original", "hires_missing"
        if not hires["online"]:
            return "original", "hires_offline"
        return "hires", None
    if mode != "proxy":
        return "original", None
    if record is None:
        return "original", "proxy_missing"
    if record["stale"]:
        return "original", "proxy_stale"
    if not record["online"]:
        return "original", "proxy_offline"
    return "proxy", None


def _machine_load() -> dict:
    """Charge réelle instantanée (loadavg + RAM dispo), sans sommeil."""
    load1 = None
    try:
        load1 = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass
    mem_ratio = None
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            fields = rest.split()
            if fields and fields[0].isdigit():
                info[key] = int(fields[0])
        if info.get("MemTotal"):
            mem_ratio = round(
                info.get("MemAvailable", 0) / info["MemTotal"], 3)
    except OSError:
        pass
    cores = os.cpu_count() or 1
    return {"load_average_1m": load1, "cores_logical": cores,
            "load_per_core": round(load1 / cores, 2)
            if load1 is not None else None,
            "memory_available_ratio": mem_ratio}


def playback_decision(drop_rate=None, frames_measured=None,
                      machine: Optional[dict] = None) -> dict:
    """988 : qualité de lecture automatique, seuils déclarés.

    drop_rate = part d'images perdues mesurée par le lecteur sur
    frames_measured images (>= 60 pour décider, sinon on garde et
    on le dit). Sans mesure lecteur : charge machine réelle.
    """
    machine = machine or _machine_load()
    if drop_rate is not None:
        frames = int(frames_measured or 0)
        if frames < 60:
            return {"source": "keep", "preset": None,
                    "reason_fr": f"Mesure trop courte ({frames} "
                                 "images < 60) : qualité inchangée, "
                                 "remesurer sur une fenêtre plus "
                                 "longue.",
                    "drop_rate": drop_rate,
                    "frames_measured": frames, "machine": machine}
        if drop_rate >= 0.15:
            preset, reason = "proxy-360p", \
                "≥15 % d'images perdues : descente forte."
        elif drop_rate >= 0.05:
            preset, reason = "proxy-540p", \
                "≥5 % d'images perdues : descente d'un échelon."
        elif drop_rate < 0.01:
            return {"source": "original", "preset": None,
                    "reason_fr": "<1 % d'images perdues : retour "
                                 "à la pleine qualité.",
                    "drop_rate": drop_rate,
                    "frames_measured": frames, "machine": machine}
        else:
            return {"source": "keep", "preset": None,
                    "reason_fr": "Entre 1 % et 5 % d'images "
                                 "perdues : qualité actuelle "
                                 "conservée (hystérésis).",
                    "drop_rate": drop_rate,
                    "frames_measured": frames, "machine": machine}
        return {"source": "proxy", "preset": preset,
                "reason_fr": reason, "drop_rate": drop_rate,
                "frames_measured": frames, "machine": machine}
    load = machine.get("load_per_core")
    mem = machine.get("memory_available_ratio")
    if (load is not None and load > 0.9) or \
            (mem is not None and mem < 0.15):
        return {"source": "proxy", "preset": "proxy-540p",
                "reason_fr": "Machine chargée (charge/cœur ou RAM "
                             "disponible mesurés) : lecture proxy.",
                "drop_rate": None, "frames_measured": None,
                "machine": machine}
    return {"source": "original", "preset": None,
            "reason_fr": "Machine à l'aise (mesurée) : pleine "
                         "qualité.",
            "drop_rate": None, "frames_measured": None,
            "machine": machine}


def _adaptive_plan(probe: dict, record, drop_rate,
                   frames_measured) -> dict:
    """986 : preset recommandé selon source + décision 988."""
    height = probe.get("height") or 0
    decision = playback_decision(drop_rate, frames_measured)
    if decision["source"] == "proxy":
        recommended = decision["preset"]
    elif height and height <= 540:
        recommended = None  # source déjà légère
    elif height and height <= 1080:
        recommended = "proxy-540p"
    elif height:
        recommended = "proxy-720p"
    else:
        recommended = "proxy-540p"
    return {"recommended_preset": recommended,
            "source_height": height or None,
            "current_proxy_preset": (record or {}).get("preset"),
            "needs_creation": bool(recommended and not (
                record and not record["stale"] and record["online"]
                and record["preset"] == recommended)),
            "playback_quality": decision,
            "note_fr": "Plan calculé de la résolution source "
                       "sondée, de la charge machine mesurée et, "
                       "si fourni, du taux d'images perdues du "
                       "lecteur ; créer via asset_proxy_create "
                       "avec le preset recommandé."}


def proxy_status(root: str | Path, project_id: str,
                 asset_id: str, drop_rate=None,
                 frames_measured=None) -> dict[str, Any]:
    """Lecture : état proxy d'un asset, sans aucun chemin."""
    bundle, doc = _bundle(Path(root), project_id)
    asset = _asset(doc, asset_id)
    record = _proxy_record(bundle, doc, asset)
    hires = _hires_record(bundle, doc, asset)
    used, reason = _source_used(doc, record, hires)
    probe = asset.get("probe") if isinstance(
        asset.get("probe"), dict) else {}
    original_path = _original_file(bundle, asset)
    original_sha = str(asset.get("sha256") or "").removeprefix(
        "sha256:") or None
    # Paliers 1137/1138/1139 relus sur disque : original (hash
    # revérifié), proxy, hires. Export : hires en ligne sinon
    # original, jamais le proxy ; original hors ligne = dit.
    export_source = "hires" if hires and hires["online"] \
        else "original"
    settings = doc.get("settings") if isinstance(
        doc.get("settings"), dict) else {}
    return {
        "project_id": project_id,
        "asset_id": asset_id,
        "kind": asset.get("kind"),
        "mode_actif": _mode(doc),
        "source_used": used,
        "source_fallback_reason": reason,
        "proxy": record,
        "hires": hires,
        "original": {
            "sha256": original_sha,
            "width": probe.get("width"),
            "height": probe.get("height"),
            "online": original_path is not None,
            "hash_verified": bool(
                original_path is not None and original_sha
                and _sha256_file(original_path) == original_sha),
        },
        "tiers": {
            "original": original_path is not None,
            "proxy": bool(record and record["online"]
                          and not record["stale"]),
            "hires": bool(hires and hires["online"]),
        },
        "export_source": export_source,
        "export_blocked_offline": export_source == "original"
        and original_path is None,
        "presets_disponibles": list(PRESETS),
        "adaptive_plan": _adaptive_plan(
            probe, record, drop_rate, frames_measured),
        "playback_quality_persisted":
            settings.get("playback_quality"),
        "export_toujours_original": True,
        "note_fr": "Export jamais depuis le proxy : hires lié en "
                   "ligne sinon original ; export_blocked_offline "
                   "dit si l'original est absent du bundle.",
    }


def validate_create(root: str | Path,
                    params: Mapping[str, Any]) -> dict[str, Any]:
    """Validation avant demande : rien n'est transcodé ni demandé
    pour un asset non vidéo, hors ligne ou au hash divergent."""
    root = Path(root)
    preset = params.get("preset", "proxy-540p")
    if preset not in PRESETS:
        raise ProxyError(
            "invalid_argument",
            f"preset hors catalogue fermé : {preset!r} "
            f"(disponible : {', '.join(PRESETS)}).")
    bundle, doc = _bundle(root, params["project_id"])
    asset = _asset(doc, params["asset_id"])
    if asset.get("kind") != "video" or asset.get("audio_only"):
        raise ProxyError(
            "proxy_not_applicable",
            f"Asset {params['asset_id']} de kind "
            f"{asset.get('kind')!r} : un proxy ne s'applique qu'à "
            "une vidéo. Rien n'est créé, aucune approbation "
            "n'est demandée.")
    source = _original_file(bundle, asset)
    if source is None:
        raise ProxyError(
            "asset_offline",
            f"Asset {params['asset_id']} absent du bundle "
            "(hors ligne) : proxy impossible.")
    declared = str(asset.get("sha256") or "").removeprefix("sha256:")
    if not _SHA_RE.match(declared) or _sha256_file(source) != declared:
        raise ProxyError(
            "asset_hash_mismatch",
            f"Hash de l'asset {params['asset_id']} différent du "
            "hash déclaré dans le bundle : refusé plutôt que "
            "transcoder un média substitué.")
    from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
    try:
        probe = FfmpegEngine(bundle, bundle, {}).probe(source)
    except FfmpegError as exc:
        raise ProxyError(
            "media_unreadable",
            f"Média illisible par ffprobe : {exc}") from None
    if not probe.video_codec or not probe.width:
        raise ProxyError(
            "proxy_not_applicable",
            "Asset sans piste vidéo mesurable : proxy impossible, "
            "aucune approbation n'est demandée.")
    return {
        "project_id": params["project_id"],
        "asset_id": params["asset_id"],
        "preset": preset,
        "expected_revision": params["expected_revision"],
        "source_sha256": declared,
    }


def _publish_proxy(bundle: Path, produced: Path, sha256: str) -> str:
    """Publication content-addressed sous proxies/, sans écrasement."""
    proxies = bundle / "proxies"
    if proxies.is_symlink():
        raise ProxyError(
            "invalid_bundle",
            "Dossier proxies du bundle symbolique : refusé.")
    proxies.mkdir(parents=True, exist_ok=True)
    if proxies.is_symlink() or not proxies.is_dir():
        raise ProxyError(
            "invalid_bundle", "Dossier proxies du bundle invalide.")
    final = proxies / f"{sha256}.mp4"
    if final.is_symlink():
        raise ProxyError(
            "invalid_bundle",
            "Proxy cible symbolique dans le bundle : refusé.")
    if final.is_file():
        if _sha256_file(final) != sha256:
            raise ProxyError(
                "asset_hash_mismatch",
                "Proxy déjà présent avec un hash différent de son "
                "nom : refusé plutôt qu'écrasé.")
        return f"proxies/{final.name}"
    fd, tmp_name = tempfile.mkstemp(
        dir=str(proxies), prefix=".proxy-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out, produced.open("rb") as inp:
            shutil.copyfileobj(inp, out, length=1 << 20)
            out.flush()
            os.fsync(out.fileno())
        if _sha256_file(Path(tmp_name)) != sha256:
            raise ProxyError(
                "asset_hash_mismatch",
                "Copie du proxy altérée (hash différent) : refusée.")
        try:
            os.link(tmp_name, final)  # jamais d'écrasement
        except FileExistsError:
            if _sha256_file(final) != sha256:
                raise ProxyError(
                    "asset_hash_mismatch",
                    "Proxy cible apparu pendant la création avec un "
                    "hash différent : refusé.") from None
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return f"proxies/{final.name}"


def _journal(doc: dict, op_id: str, label: str) -> None:
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": op_id,
            "revision_after": doc.get("revision"),
            "label": label,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })


def execute_create(root: str | Path,
                   clean: Mapping[str, Any]) -> dict[str, Any]:
    """Exécuteur post-approbation : transcode synchrone borné,
    probe de sortie, publication atomique, écriture du maître à
    révision égale. Rejeu même source+preset = already_created."""
    root = Path(root)
    frozen = clean.get("source_sha256")
    clean = validate_create(root, clean)
    if frozen is not None and frozen != clean["source_sha256"]:
        raise ProxyError(
            "asset_hash_mismatch",
            "La source a changé depuis l'approbation : refusé, "
            "refaire la demande sur la source actuelle.")
    bundle, doc = _bundle(root, clean["project_id"])
    asset = _asset(doc, clean["asset_id"])
    existing = _proxy_record(bundle, doc, asset)
    if existing is not None and not existing["stale"] \
            and existing["online"] \
            and existing["preset"] == clean["preset"]:
        return {
            "project_id": clean["project_id"],
            "asset_id": clean["asset_id"],
            "preset": clean["preset"],
            "already_created": True,
            "proxy": existing,
            "mode_actif": _mode(doc),
            "revision": doc.get("revision"),
            "message_fr": "Proxy déjà créé pour cette source et ce "
                          "preset : aucun re-transcode.",
        }
    source = _original_file(bundle, asset)
    relative_source = source.relative_to(bundle.resolve()).as_posix()
    jobs_root = root / ".yourcut-mcp" / "engine-jobs"
    jobs_root.mkdir(parents=True, exist_ok=True)
    from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
    from yourcut.engines.ffmpeg.types import FfmpegJob, JobKind
    engine = FfmpegEngine(
        bundle, jobs_root, {clean["asset_id"]: relative_source})
    try:
        result = engine.run(FfmpegJob(
            kind=JobKind.PROXY, input_asset_id=clean["asset_id"],
            preset_id=clean["preset"], output_name="proxy"))
    except FfmpegError as exc:
        raise ProxyError(
            "engine_failed",
            f"Création du proxy échouée : {exc}") from None
    produced = Path(result.output_path)
    try:
        expected_dims = PRESET_DIMS[clean["preset"]]
        if (result.probe.width, result.probe.height) != expected_dims:
            raise ProxyError(
                "engine_failed",
                "Proxy produit hors dimensions du preset "
                f"({result.probe.width}x{result.probe.height} "
                f"au lieu de {expected_dims[0]}x"
                f"{expected_dims[1]}) : refusé.")
        digest = _sha256_file(produced)
        relative = _publish_proxy(bundle, produced, digest)
    finally:
        shutil.rmtree(produced.parent, ignore_errors=True)
    record = {
        "preset": clean["preset"],
        "path": relative,
        "sha256": digest,
        "source_sha256": clean["source_sha256"],
        "width": result.probe.width,
        "height": result.probe.height,
        "fps": result.probe.fps,
        "duration_ms": int(round(result.probe.duration_s * 1000)),
        "size_bytes": result.size_bytes,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    out = copy.deepcopy(doc)
    for entry in out.get("assets") or []:
        if isinstance(entry, dict) and entry.get("id") == clean["asset_id"]:
            entry["proxy"] = record
    _journal(out, f"op_proxy_{clean['asset_id'][-12:]}",
             f"Création proxy {clean['preset']} "
             f"({clean['asset_id']})")
    _atomic_write_json(bundle / "yourcut.json", out)
    return {
        "project_id": clean["project_id"],
        "asset_id": clean["asset_id"],
        "preset": clean["preset"],
        "already_created": False,
        "proxy": {k: v for k, v in record.items() if k != "path"}
                 | {"stale": False, "online": True},
        "mode_actif": _mode(doc),
        "revision": doc.get("revision"),
        "message_fr": "Proxy créé et publié dans le bundle ; "
                      "asset_proxy_status le relit, "
                      "asset_proxy_toggle mode=proxy l'active "
                      "pour la lecture (export toujours original).",
    }


def validate_toggle(root: str | Path,
                    params: Mapping[str, Any]) -> dict[str, Any]:
    """Validation avant demande : mode=proxy exige au moins un proxy
    non périmé en ligne dans le projet (sinon refus typé nommant
    l'action à faire) ; mode=original toujours accepté."""
    mode = params.get("mode")
    if mode not in MODES:
        raise ProxyError(
            "invalid_argument",
            f"mode hors catalogue fermé : {mode!r} "
            "(proxy|original|hires|auto).")
    bundle, doc = _bundle(Path(root), params["project_id"])
    decision = None
    if mode == "auto":  # 988 : décision mesurée, puis même garde
        decision = playback_decision(params.get("drop_rate"),
                                     params.get("frames_measured"))
        if decision["source"] == "keep":
            decision = {**decision, "source": _mode(doc)}
        mode = decision["source"]
    if mode == "hires":
        records = [
            _hires_record(bundle, doc, a)
            for a in doc.get("assets") or [] if isinstance(a, dict)]
        if not any(r and r["online"] for r in records):
            if any(records):
                raise ProxyError(
                    "hires_offline",
                    "Palier hires lié mais hors ligne : reconnecter "
                    "le média haute résolution avant de basculer "
                    "en mode hires. Rien n'est modifié.")
            raise ProxyError(
                "hires_missing",
                "Aucun palier hires lié dans le projet : lier "
                "d'abord avec media_organize hires_asset_id, "
                "puis basculer en mode hires. Rien n'est modifié.")
    if mode == "proxy":
        records = [
            _proxy_record(bundle, doc, a)
            for a in doc.get("assets") or [] if isinstance(a, dict)]
        usable = [r for r in records
                  if r is not None and not r["stale"] and r["online"]]
        if not usable:
            if any(r is not None and r["stale"] for r in records):
                raise ProxyError(
                    "proxy_stale",
                    "Tous les proxies du projet sont périmés "
                    "(source changée) : recréer avec "
                    "asset_proxy_create avant de basculer en "
                    "mode proxy. Rien n'est modifié.")
            raise ProxyError(
                "proxy_missing",
                "Aucun proxy utilisable dans le projet : créer "
                "d'abord avec asset_proxy_create, puis basculer "
                "en mode proxy. Rien n'est modifié.")
    return {
        "project_id": params["project_id"],
        "mode": mode,
        "mode_demande": params.get("mode"),
        "drop_rate": params.get("drop_rate"),
        "frames_measured": params.get("frames_measured"),
        "decision": decision,
        "expected_revision": params["expected_revision"],
    }


def execute_toggle(root: str | Path,
                   clean: Mapping[str, Any]) -> dict[str, Any]:
    """Exécuteur post-approbation : écrit settings.proxy_mode à
    révision égale, ne supprime aucun fichier."""
    root = Path(root)
    clean = validate_toggle(root, clean)
    bundle, doc = _bundle(root, clean["project_id"])
    previous = _mode(doc)
    out = copy.deepcopy(doc)
    settings = out.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        out["settings"] = settings
    settings["proxy_mode"] = clean["mode"]
    playback_quality = None
    if clean.get("mode_demande") == "auto":  # 988 persisté
        decision = clean.get("decision") or {}
        playback_quality = {
            "mode": "auto", "source": clean["mode"],
            "preset": decision.get("preset"),
            "drop_rate": clean.get("drop_rate"),
            "frames_measured": clean.get("frames_measured"),
            "reason_fr": decision.get("reason_fr"),
            "machine": decision.get("machine"),
            "decided_at": datetime.now(timezone.utc).isoformat()}
        settings["playback_quality"] = playback_quality
    _journal(out, "op_proxy_toggle",
             f"Bascule lecture proxies : {previous} -> "
             f"{clean['mode']}")
    _atomic_write_json(bundle / "yourcut.json", out)
    return {
        "project_id": clean["project_id"],
        "mode_actif": clean["mode"],
        "mode_demande": clean.get("mode_demande") or clean["mode"],
        "mode_precedent": previous,
        "playback_quality": playback_quality,
        "revision": doc.get("revision"),
        "export_toujours_original": True,
        "message_fr": (
            "Lecture en mode proxy (assets avec proxy non périmé) ; "
            "l'export/rendu final reste toujours en pleine "
            "résolution originale."
            if clean["mode"] == "proxy" else
            "Lecture en mode hires (assets avec palier haute "
            "résolution lié en ligne, repli original sinon) ; "
            "l'export part du hires ou de l'original, jamais du "
            "proxy."
            if clean["mode"] == "hires" else
            "Lecture revenue aux originaux ; aucun proxy supprimé, "
            "l'export reste en pleine résolution."),
    }
