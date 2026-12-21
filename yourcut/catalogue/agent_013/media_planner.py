"""Planificateur médias pur (agent 013, catalogue YourCut).

Logique stdlib uniquement, aucun accès disque/réseau, aucune suppression :
produit des plans typés à partir d'enregistrements d'assets déjà sondés.
Identifiants : asset_id seulement, jamais de chemin fourni par l'appelant.
Les moteurs réels (FilmCraft/FFmpeg) exécutent ensuite, après approbation.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_KINDS = {"video", "audio", "image", "other"}


def _check_asset(asset: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(asset, Mapping):
        raise ValueError("asset must be an object")
    aid = asset.get("asset_id")
    if not isinstance(aid, str) or not _ASSET_ID.match(aid):
        raise ValueError(f"invalid asset_id: {aid!r}")
    if "path" in asset or "url" in asset:
        raise ValueError("paths/urls forbidden: asset_id only")
    kind = asset.get("kind", "other")
    if kind not in _KINDS:
        raise ValueError(f"invalid kind for {aid}: {kind!r}")
    size = asset.get("size_bytes", 0)
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ValueError(f"invalid size_bytes for {aid}")
    proxy_of = asset.get("proxy_of")
    if proxy_of is not None and (not isinstance(proxy_of, str)
                                 or not _ASSET_ID.match(proxy_of)):
        raise ValueError(f"invalid proxy_of for {aid}")
    return {
        "asset_id": aid, "kind": kind, "size_bytes": size,
        "online": bool(asset.get("online", True)),
        "hash": asset.get("hash") if isinstance(asset.get("hash"), str) else None,
        "proxy_of": proxy_of,
        "temporary": bool(asset.get("temporary", False)),
        "age_days": asset.get("age_days", 0),
        "duration_s": asset.get("duration_s"),
    }


def _assets(assets: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = [_check_asset(a) for a in assets]
    ids = [a["asset_id"] for a in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate asset_id")
    return out


def _refs(referenced_ids: Iterable[str]) -> set[str]:
    refs = set()
    for r in referenced_ids:
        if not isinstance(r, str) or not _ASSET_ID.match(r):
            raise ValueError(f"invalid referenced asset_id: {r!r}")
        refs.add(r)
    return refs


def classify_usage(assets, referenced_ids):
    """111/110 : utilisés, inutilisés, hors ligne, références inconnues."""
    items, refs = _assets(assets), _refs(referenced_ids)
    known = {a["asset_id"] for a in items}
    return {
        "used": sorted(a["asset_id"] for a in items if a["asset_id"] in refs),
        "unused": sorted(a["asset_id"] for a in items
                         if a["asset_id"] not in refs and not a["temporary"]),
        "offline": sorted(a["asset_id"] for a in items if not a["online"]),
        "offline_used": sorted(a["asset_id"] for a in items
                               if not a["online"] and a["asset_id"] in refs),
        "unknown_references": sorted(refs - known),
    }


def plan_proxy_toggle(assets, mode):
    """107/109 : source effective par asset original, proxy ou original.

    mode='proxy' (lecture allégée) ou 'original' (retour pleine résolution,
    obligatoire avant export). Ne bascule rien : retourne le plan + alertes.
    """
    if mode not in ("proxy", "original"):
        raise ValueError("mode must be 'proxy' or 'original'")
    items = _assets(assets)
    proxies = {a["proxy_of"]: a for a in items if a["proxy_of"]}
    choices, warnings = [], []
    for a in items:
        if a["proxy_of"]:
            continue
        proxy = proxies.get(a["asset_id"])
        if mode == "proxy" and proxy and proxy["online"]:
            choices.append({"asset_id": a["asset_id"],
                            "effective_asset_id": proxy["asset_id"],
                            "source": "proxy"})
        else:
            choices.append({"asset_id": a["asset_id"],
                            "effective_asset_id": a["asset_id"],
                            "source": "original"})
            if mode == "proxy" and not proxy:
                warnings.append(f"no_proxy:{a['asset_id']}")
            if not a["online"]:
                warnings.append(f"original_offline:{a['asset_id']}")
    return {"mode": mode, "choices": choices, "warnings": sorted(warnings),
            "export_safe": mode == "original"}


def plan_temp_cleanup(assets, referenced_ids, min_age_days=7):
    """112 : candidats de nettoyage temporaires, DRY-RUN uniquement.

    Jamais un asset référencé, jamais un original/proxy de projet :
    seuls les temporaires non référencés assez anciens sont candidats.
    L'exécution (suppression) reste hors IA / approbation renforcée.
    """
    if not isinstance(min_age_days, (int, float)) or min_age_days < 0:
        raise ValueError("min_age_days must be >= 0")
    items, refs = _assets(assets), _refs(referenced_ids)
    candidates, kept = [], []
    for a in items:
        if not a["temporary"]:
            continue
        age = a["age_days"] if isinstance(a["age_days"], (int, float)) else 0
        if a["asset_id"] in refs:
            kept.append({"asset_id": a["asset_id"], "reason": "referenced"})
        elif age < min_age_days:
            kept.append({"asset_id": a["asset_id"], "reason": "too_recent"})
        else:
            candidates.append(a["asset_id"])
    by_id = {a["asset_id"]: a for a in items}
    return {"dry_run": True, "candidates": sorted(candidates),
            "reclaimable_bytes": sum(by_id[c]["size_bytes"] for c in candidates),
            "kept": sorted(kept, key=lambda k: k["asset_id"])}


def plan_collect(assets, referenced_ids, mode="collect",
                 exclude_unused=True, include_proxies=False, handles_frames=30):
    """113/114 : manifeste de collecte/consolidation, dédupliqué par hash.

    collect = copie des originaux ; consolidate = transcode avec handles
    (moteur FilmCraft file.projectManager, approbation renforcée).
    Les assets hors ligne utilisés bloquent le plan (blockers).
    """
    if mode not in ("collect", "consolidate"):
        raise ValueError("mode must be 'collect' or 'consolidate'")
    if not isinstance(handles_frames, int) or not 0 <= handles_frames <= 10000:
        raise ValueError("handles_frames out of range")
    items, refs = _assets(assets), _refs(referenced_ids)
    selected = []
    for a in items:
        if a["temporary"]:
            continue
        if a["proxy_of"] and not include_proxies:
            continue
        if exclude_unused and a["asset_id"] not in refs and not a["proxy_of"]:
            continue
        selected.append(a)
    blockers = sorted(a["asset_id"] for a in selected
                      if not a["online"] and a["asset_id"] in refs)
    seen_hash, manifest, duplicates = {}, [], []
    for a in sorted(selected, key=lambda x: x["asset_id"]):
        if a["hash"] and a["hash"] in seen_hash:
            duplicates.append({"asset_id": a["asset_id"],
                               "duplicate_of": seen_hash[a["hash"]]})
            continue
        if a["hash"]:
            seen_hash[a["hash"]] = a["asset_id"]
        manifest.append({"asset_id": a["asset_id"], "kind": a["kind"],
                         "size_bytes": a["size_bytes"],
                         "is_proxy": bool(a["proxy_of"])})
    return {"mode": mode, "dry_run": True,
            "handles_frames": handles_frames if mode == "consolidate" else 0,
            "manifest": manifest, "duplicates": duplicates,
            "total_bytes": sum(m["size_bytes"] for m in manifest),
            "blockers_offline": blockers, "ready": not blockers}


def plan_direct_audio(asset, start_s=0.0, end_s=None, loop=False):
    """106 : descripteur de lecture audio directe (aucun périphérique ici).

    L'exécution sonore relève du moteur desktop (cpal) ou du navigateur ;
    ce plan valide seulement asset/intervalle pour l'outil IA typé.
    """
    a = _check_asset(asset)
    if a["kind"] != "audio":
        raise ValueError("direct audio requires an audio asset")
    if not a["online"]:
        raise ValueError("audio asset offline")
    dur = a["duration_s"]
    if not isinstance(dur, (int, float)) or dur <= 0:
        raise ValueError("audio duration_s required")
    end = float(dur if end_s is None else end_s)
    if not (0 <= float(start_s) < end <= float(dur)):
        raise ValueError("invalid playback range")
    return {"asset_id": a["asset_id"], "start_s": float(start_s),
            "end_s": end, "loop": bool(loop), "engine": "filmcraft-desktop"}
