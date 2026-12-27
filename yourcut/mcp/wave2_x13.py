"""Lot wave2-x13 (2026-12-27) : perf + automatisation exécutée.

IDs matrice 989, 992 (déjà mesuré par include_perf), 995, 996,
997 (job_priority_set existant), 1001, 1003, 1004, 1014, 1016,
1017, 1018, 1020. Aucun nouvel outil MCP (plafond registre
inchangé, aucun manifeste touché) : extensions typées des outils
existants system_capability_list, timeline_analyze,
media_organize et automation_*.

Sécurité : jamais de code libre. Les recettes « Python » (1004)
sont analysées par ``ast`` et converties en étapes typées en
liste blanche (snapshot/organize/probe) ; tout import, attribut,
appel inconnu ou instruction autre qu'un appel simple est refusé.
L'exécution automatisée ne couvre que le sous-ensemble sûr
(project_snapshot, media_organize, asset_probe) ; render_create
et asset_import restent proposés, jamais exécutés ici.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Mapping

__all__ = ["disk_status", "network_status", "sequence_complexity",
           "parse_recipe", "execute_safe_action", "SAFE_ACTIONS",
           "RecipeError"]

SAFE_ACTIONS = ("yourcut.project_snapshot",
                "yourcut.media_organize",
                "yourcut.asset_probe")
_RECIPE_CALLS = {"snapshot": "yourcut.project_snapshot",
                 "organize": "yourcut.media_organize",
                 "probe": "yourcut.asset_probe"}


class RecipeError(ValueError):
    pass


# --- 995 disque / 996 réseau : mesures réelles confinées -----------

def _tree_bytes(path: Path, cap: int = 20000) -> tuple[int, int]:
    total, files = 0, 0
    for dirpath, _dirs, names in os.walk(path):
        for name in names:
            files += 1
            if files > cap:
                return total, files
            try:
                total += (Path(dirpath) / name).stat().st_size
            except OSError:
                continue
    return total, files


def disk_status(root: Path) -> dict:
    """995 : disque du volume hébergeant la racine YourCut.

    Mesuré par shutil.disk_usage + statvfs sur la racine confinée
    (aucun chemin libre en entrée, aucun chemin en sortie),
    taille réelle de la racine, seuils d'alerte explicites.
    """
    root = Path(root)
    usage = shutil.disk_usage(root)
    root_bytes, root_files = _tree_bytes(root)
    result = {
        "total_bytes": usage.total, "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_percent": round(100.0 * usage.used / usage.total, 1)
        if usage.total else None,
        "root_bytes": root_bytes, "root_files": root_files,
        "alert": ("critical" if usage.free < 1 << 30 else
                  "warning" if usage.free < 10 << 30 else "ok"),
        "source": "shutil.disk_usage(racine YourCut)",
        "measured_at": int(time.time()),
    }
    try:
        vfs = os.statvfs(root)
        result["inodes_total"] = vfs.f_files or None
        result["inodes_free"] = vfs.f_ffree or None
    except (OSError, AttributeError):
        result["inodes_total"] = None
        result["inodes_free"] = None
    return result


def _net_counters() -> dict[str, tuple[int, int]]:
    counters: dict[str, tuple[int, int]] = {}
    try:
        lines = Path("/proc/net/dev").read_text().splitlines()[2:]
    except OSError:
        return counters
    for line in lines:
        name, _, rest = line.partition(":")
        fields = rest.split()
        if len(fields) >= 16 and fields[0].isdigit():
            counters[name.strip()] = (int(fields[0]),
                                      int(fields[8]))
    return counters


def network_status(sample_ms: int = 200) -> dict:
    """996 : compteurs réseau OS, débit mesuré sur 2 échantillons.

    Aucun trafic généré, aucune adresse/IP exposée : compteurs
    /proc/net/dev par interface + débit rx/tx pendant la fenêtre.
    Plateforme sans /proc : interfaces=[] et débits null, dit.
    """
    sample_ms = max(50, min(2000, int(sample_ms or 200)))
    before = _net_counters()
    started = time.monotonic()
    time.sleep(sample_ms / 1000.0)
    after = _net_counters()
    elapsed = max(time.monotonic() - started, 0.001)
    interfaces = []
    for name in sorted(after):
        rx, tx = after[name]
        prev_rx, prev_tx = before.get(name, (rx, tx))
        interfaces.append({
            "name": name, "rx_bytes": rx, "tx_bytes": tx,
            "rx_bytes_per_s": round((rx - prev_rx) / elapsed, 1),
            "tx_bytes_per_s": round((tx - prev_tx) / elapsed, 1)})
    total_rx = sum(i["rx_bytes"] for i in interfaces)
    total_tx = sum(i["tx_bytes"] for i in interfaces)
    return {
        "interfaces": interfaces,
        "total_rx_bytes": total_rx, "total_tx_bytes": total_tx,
        "rx_bytes_per_s": round(sum(
            i["rx_bytes_per_s"] for i in interfaces), 1)
        if interfaces else None,
        "tx_bytes_per_s": round(sum(
            i["tx_bytes_per_s"] for i in interfaces), 1)
        if interfaces else None,
        "sample_ms": sample_ms,
        "source": "/proc/net/dev (2 échantillons)"
        if interfaces else None,
        "measured_at": int(time.time()),
    }


# --- 989 complexité de séquence mesurée -----------------------------

def sequence_complexity(timeline: Mapping[str, Any],
                        assets: Mapping[str, Any],
                        doc: Mapping[str, Any]) -> dict:
    """989 : complexité réelle d'une séquence + recommandations.

    Compte clips/pistes/effets/keyframes/transitions, clips
    simultanés max (balayage), pixels décodés estimés par les
    dimensions réelles des assets, score et actions concrètes
    (proxy pour les assets lourds, pré-rendu si effets denses).
    """
    clips = [c for c in timeline.get("clips") or []
             if isinstance(c, dict)]
    tracks = {str(c.get("track", "?")) for c in clips}
    effects = sum(len(c.get("effects") or []) for c in clips)
    keyframes = sum(len(c.get("keyframes") or []) for c in clips)
    transitions = len(doc.get("transitions") or [])
    events = []
    for clip in clips:
        start = clip.get("start_ticks") or 0
        duration = clip.get("duration_ticks") or 0
        if isinstance(start, (int, float)) and duration:
            events.append((start, 1))
            events.append((start + duration, -1))
    current = peak = 0
    for _at, delta in sorted(events, key=lambda e: (e[0], e[1])):
        current += delta
        peak = max(peak, current)
    heavy, pixels = [], 0
    seen = set()
    for clip in clips:
        asset_id = str(clip.get("asset") or "")
        asset = assets.get(asset_id) or {}
        width, height = asset.get("width"), asset.get("height")
        if isinstance(width, int) and isinstance(height, int):
            pixels += width * height
            if width * height >= 1920 * 1080 \
                    and asset_id not in seen:
                heavy.append(asset_id)
                seen.add(asset_id)
    score = (len(clips) + 4 * len(tracks) + 3 * effects
             + keyframes + 5 * transitions + 6 * peak
             + len(heavy) * 10)
    level = ("complexe" if score >= 120 else
             "moyenne" if score >= 50 else "simple")
    recommendations = []
    if heavy:
        recommendations.append({
            "action": "proxy", "asset_ids": heavy,
            "message_fr": "Activer les proxies de lecture "
                          "(media_organize action="
                          "optimize_sequence) pour les assets "
                          ">=1080p de la séquence."})
    if effects >= 10:
        recommendations.append({
            "action": "pre_render",
            "message_fr": "Effets denses : pré-rendre les "
                          "segments les plus chargés avant "
                          "l'export final."})
    if peak >= 4:
        recommendations.append({
            "action": "nest",
            "message_fr": "Beaucoup de clips simultanés : "
                          "imbriquer (nest) les pistes stables."})
    if not recommendations:
        recommendations.append({
            "action": "none",
            "message_fr": "Séquence légère : aucune "
                          "optimisation nécessaire."})
    return {
        "clips": len(clips), "tracks": len(tracks),
        "effects": effects, "keyframes": keyframes,
        "transitions": transitions,
        "max_simultaneous_clips": peak,
        "heavy_asset_ids": heavy,
        "decode_pixels_total": pixels,
        "score": score, "level": level,
        "recommendations": recommendations,
    }


# --- 1004 recette Python typée, jamais exécutée --------------------

def parse_recipe(script_text: str) -> list[dict]:
    """Convertit une recette Python simple en étapes typées.

    Seuls des appels simples snapshot()/organize()/probe() sans
    argument sont acceptés (ast, aucune exécution). Tout le reste
    (import, attribut, affectation, boucle, appel inconnu) est
    refusé : le garde-fou anti-script libre reste entier.
    """
    if not isinstance(script_text, str) \
            or not script_text.strip() or len(script_text) > 4000:
        raise RecipeError("script_text : recette courte requise.")
    try:
        tree = ast.parse(script_text)
    except SyntaxError as exc:
        raise RecipeError(f"Recette illisible : {exc.msg}.") \
            from None
    steps = []
    for node in tree.body:
        call = node.value if isinstance(node, ast.Expr) else None
        if not isinstance(call, ast.Call) \
                or not isinstance(call.func, ast.Name) \
                or call.func.id not in _RECIPE_CALLS \
                or call.args or call.keywords:
            raise RecipeError(
                "Recette refusée : seuls snapshot(), organize() "
                "et probe() sans argument sont convertibles ; "
                "aucun code Python libre n'est exécuté.")
        steps.append({"step_id": f"step_{len(steps) + 1}",
                      "action": _RECIPE_CALLS[call.func.id]})
    if not steps or len(steps) > 50:
        raise RecipeError("Recette : 1 à 50 appels requis.")
    return steps


# --- exécution sûre partagée (1001/1003/1014/1016-1018/1020) ------

def _find_bundle(root: Path, project_id: str):
    root = Path(root)
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("project_id") == project_id \
                or bundle.name == project_id:
            return bundle, doc
    return None, None


def _atomic_json(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def create_snapshot(root: Path, project_id: str,
                    label: str = "automation") -> dict:
    bundle, doc = _find_bundle(root, project_id)
    if bundle is None:
        return {"executed": False, "reason": "project_not_found"}
    stamp = int(time.time())
    digest = hashlib.sha256(json.dumps(
        doc, sort_keys=True, ensure_ascii=False).encode(
        "utf-8")).hexdigest()[:12]
    snapshot_id = f"snap_{label}_{stamp}_{digest}"
    record = {**doc, "snapshot_id": snapshot_id,
              "snapshot_label": label, "snapshot_at": stamp}
    _atomic_json(bundle / "history" / "snapshots"
                 / f"{snapshot_id}.json", record)
    return {"executed": True, "snapshot_id": snapshot_id,
            "revision": doc.get("revision"), "at": stamp}


def apply_organize(root: Path, project_id: str,
                   plan: list[dict]) -> dict:
    bundle, doc = _find_bundle(root, project_id)
    if bundle is None:
        return {"executed": False, "reason": "project_not_found"}
    targets = {p["asset_id"]: p["target_folder"] for p in plan
               if p.get("needs_move")}
    moved = 0
    for asset in doc.get("assets") or []:
        if asset.get("id") in targets:
            org = asset.get("organization") \
                if isinstance(asset.get("organization"), dict) \
                else {}
            org["folder"] = targets[asset["id"]]
            asset["organization"] = org
            moved += 1
    if moved:
        revision = doc.get("revision")
        doc["revision"] = revision + 1 \
            if isinstance(revision, int) else revision
        _atomic_json(bundle / "yourcut.json", doc)
    return {"executed": True, "moved": moved,
            "revision": doc.get("revision")}


def execute_safe_action(root: Path, project_id: str,
                        action: str) -> dict:
    """Exécute une action automatisée du sous-ensemble sûr."""
    if action == "yourcut.project_snapshot":
        return create_snapshot(root, project_id)
    if action == "yourcut.media_organize":
        _bundle, doc = _find_bundle(root, project_id)
        if doc is None:
            return {"executed": False,
                    "reason": "project_not_found"}
        plan = []
        for asset in doc.get("assets") or []:
            kind = str(asset.get("kind", "autre")).lower()
            month = str(asset.get("created_month", "sans-date"))
            target = f"{kind}/{month}"
            current = (asset.get("organization") or {}).get(
                "folder")
            plan.append({"asset_id": asset.get("id"),
                         "target_folder": target,
                         "needs_move": current != target})
        return apply_organize(root, project_id, plan)
    if action == "yourcut.asset_probe":
        _bundle, doc = _find_bundle(root, project_id)
        if doc is None:
            return {"executed": False,
                    "reason": "project_not_found"}
        assets = doc.get("assets") or []
        return {"executed": True, "assets": len(assets),
                "kinds": sorted({str(a.get("kind"))
                                  for a in assets})}
    return {"executed": False, "proposed_only": True,
            "reason_fr": "Action hors sous-ensemble sûr : "
                         "proposée, jamais exécutée par "
                         "l'automatisation."}
