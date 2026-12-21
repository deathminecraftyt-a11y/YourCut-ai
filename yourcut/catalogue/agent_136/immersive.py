"""Agent 136 — ids 1189-1196, vidéo immersive/VR + catalogue global médias.

Logique pure, aucun effet de bord (ni fichier, ni shell, ni casque) : plans
d'export VR, prévisualisation, projection équirectangulaire, conversion de
projections (chaîne filtre v360 FFmpeg *planifiée*, jamais exécutée ici),
correction d'horizon, métadonnées spatiales GSpherical, index de catalogue
global des médias. Le moteur réel (FFmpeg v360, WebXR/casque, base catalogue)
reste à brancher.
Design (design-premium) : pire moment soigné — casque absent = repli
prévisualisation plate draggable explicite, jamais écran noir silencieux ;
chaque plan porte un message_fr. Son (video-sound-design) : l'audio spatial
(ambisonique) est déclaré et préservé, jamais aplati en stéréo sans avertir.
"""
from __future__ import annotations
import math
from typing import Any, Mapping, Sequence

__all__ = ["validate_equirect", "plan_vr_export", "preview_plan",
           "convert_projection_plan", "correction_plan",
           "spatial_metadata", "build_catalogue_index", "search_catalogue"]

_PROJECTIONS = {"equirect", "cubemap", "fisheye", "flat", "eac"}
_LAYOUTS = {"mono": 2.0, "stereo_tb": 1.0, "stereo_sbs": 4.0}
_PRESETS = {"youtube360": (3840, 1920), "quest": (5760, 2880), "generic": (3840, 1920)}


def _int(v, name, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"{name}: entier dans [{lo}, {hi}] requis")
    return v


def _num(v, name, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name}: nombre fini dans [{lo}, {hi}] requis")
    return float(v)


def validate_equirect(width: Any, height: Any, layout: Any = "mono") -> dict:
    """1191 : équirectangulaire = ratio 2:1 (mono), 1:1 (stéréo haut/bas),
    4:1 (stéréo côte à côte) ; dimensions paires (encodeurs H.264/HEVC)."""
    w, h = _int(width, "width", 64, 16384), _int(height, "height", 64, 16384)
    if layout not in _LAYOUTS:
        raise ValueError(f"layout inconnu: {layout!r}")
    expected = _LAYOUTS[layout]
    ratio = w / h
    ok = abs(ratio - expected) < 0.01 and w % 2 == 0 and h % 2 == 0
    return {"ok": ok, "ratio": round(ratio, 4), "expected_ratio": expected,
            "layout": layout,
            "message_fr": "Format équirectangulaire valide." if ok else
            f"Ratio {ratio:.2f}:1 ≠ {expected:g}:1 attendu ({layout}) ou "
            "dimensions impaires : image déformée dans le casque."}


def plan_vr_export(preset: Any, width: Any, height: Any, fps: Any = 30,
                   layout: Any = "mono", spatial_audio: Any = False) -> dict:
    """1189 : plan d'export casque/plateforme 360, métadonnées sphériques
    incluses ; refuse silencieusement rien : avertissements explicites."""
    if preset not in _PRESETS:
        raise ValueError(f"preset inconnu: {preset!r}")
    if not isinstance(spatial_audio, bool):
        raise ValueError("spatial_audio: booléen requis")
    fps_v = _num(fps, "fps", 1, 120)
    check = validate_equirect(width, height, layout)
    tw, th = _PRESETS[preset]
    warnings = []
    if not check["ok"]:
        warnings.append(check["message_fr"])
    if width < tw:
        warnings.append(f"Résolution sous la cible {preset} {tw}×{th} : "
                        "netteté réduite dans le casque.")
    if fps_v < 30:
        warnings.append("Moins de 30 i/s : inconfort en VR, viser 30-60.")
    return {"preset": preset, "width": width, "height": height, "fps": fps_v,
            "layout": layout, "projection": "equirect",
            "spatial_audio": spatial_audio,
            "metadata_required": ["GSpherical:Spherical", "GSpherical:ProjectionType",
                                  "GSpherical:StereoMode"],
            "warnings": warnings, "ready": not warnings,
            "message_fr": "Export VR prêt." if not warnings else
            "Export VR possible avec avertissements (voir warnings)."}


def preview_plan(headset_connected: Any, fov_deg: Any = 90) -> dict:
    """1190 : prévisualisation casque si présent, sinon repli plat draggable
    (design-premium règle 7 : jamais d'écran noir sans explication)."""
    if not isinstance(headset_connected, bool):
        raise ValueError("headset_connected: booléen requis")
    fov = _num(fov_deg, "fov_deg", 30, 180)
    if headset_connected:
        return {"mode": "headset", "fov_deg": fov, "draggable": False,
                "message_fr": "Prévisualisation dans le casque (WebXR)."}
    return {"mode": "flat_drag", "fov_deg": fov, "draggable": True,
            "message_fr": "Aucun casque détecté : aperçu plat, glisser pour "
                          "regarder autour. Branchez un casque pour la VR."}


def convert_projection_plan(src: Any, dst: Any, width: Any, height: Any,
                            spatial_audio: Any = False) -> dict:
    """1192/1193 : conversion de projections via filtre v360 FFmpeg planifié
    (non exécuté) ; flat→equirect refusé (on ne fabrique pas le hors-champ)."""
    if src not in _PROJECTIONS or dst not in _PROJECTIONS:
        raise ValueError("projection inconnue")
    if src == dst:
        raise ValueError("src et dst identiques : rien à convertir")
    if src == "flat":
        raise ValueError("flat→immersif impossible sans inventer le hors-champ")
    w, h = _int(width, "width", 64, 16384), _int(height, "height", 64, 16384)
    if not isinstance(spatial_audio, bool):
        raise ValueError("spatial_audio: booléen requis")
    return {"src": src, "dst": dst,
            "ffmpeg_filter": f"v360={src}:{dst}:w={w}:h={h}",
            "audio": "ambisonic_preserved" if spatial_audio else "stereo",
            "message_fr": f"Conversion {src} → {dst} planifiée (v360), "
                          "audio " + ("spatial préservé." if spatial_audio
                                      else "stéréo inchangé.")}


def correction_plan(yaw_deg: Any = 0, pitch_deg: Any = 0,
                    roll_deg: Any = 0) -> dict:
    """1194 : correction déformations/horizon — angles normalisés, alerte si
    correction forte (signe probable d'erreur de capture, pas de réglage)."""
    yaw = ((_num(yaw_deg, "yaw_deg", -720, 720) + 180) % 360) - 180
    pitch = _num(pitch_deg, "pitch_deg", -90, 90)
    roll = ((_num(roll_deg, "roll_deg", -720, 720) + 180) % 360) - 180
    strong = abs(pitch) > 30 or abs(roll) > 30
    return {"yaw_deg": round(yaw, 3), "pitch_deg": pitch,
            "roll_deg": round(roll, 3),
            "ffmpeg_filter": f"v360=equirect:equirect:yaw={yaw:.2f}:"
                             f"pitch={pitch:.2f}:roll={roll:.2f}",
            "warning": "Correction >30° : vérifier la capture d'origine."
                       if strong else None,
            "message_fr": "Horizon corrigé (plan v360, non exécuté)."}


def spatial_metadata(layout: Any = "mono", initial_yaw_deg: Any = 0) -> dict:
    """1195 : métadonnées spatiales GSpherical (YouTube/lecteurs 360) +
    XML prêt à injecter ; sans elles le lecteur affiche une image plate."""
    if layout not in _LAYOUTS:
        raise ValueError(f"layout inconnu: {layout!r}")
    yaw = ((_num(initial_yaw_deg, "initial_yaw_deg", -720, 720) + 180) % 360) - 180
    stereo = {"mono": "mono", "stereo_tb": "top-bottom",
              "stereo_sbs": "left-right"}[layout]
    fields = {"GSpherical:Spherical": "true",
              "GSpherical:Stitched": "true",
              "GSpherical:StitchingSoftware": "YourCut AI by Quantum",
              "GSpherical:ProjectionType": "equirectangular",
              "GSpherical:StereoMode": stereo,
              "GSpherical:InitialViewHeadingDegrees": f"{yaw:.0f}"}
    xml = "".join(f"<GSpherical:{k.split(':')[1]}>{v}</GSpherical:{k.split(':')[1]}>"
                  for k, v in fields.items())
    return {"fields": fields, "xml": xml,
            "message_fr": "Métadonnées spatiales prêtes à injecter (MP4)."}


def build_catalogue_index(entries: Any) -> dict:
    """1196 : catalogue global des médias — index dédupliqué par empreinte
    (même fichier dans plusieurs projets = une entrée, projets listés)."""
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)) \
            or len(entries) > 100000:
        raise ValueError("entries: liste requise (100000 max)")
    by_hash: dict[str, dict] = {}
    for i, e in enumerate(entries):
        if not isinstance(e, Mapping):
            raise ValueError(f"entries[{i}]: objet requis")
        h, name, kind = e.get("hash"), e.get("name"), e.get("kind")
        if not all(isinstance(x, str) and x for x in (h, name, kind)):
            raise ValueError(f"entries[{i}]: hash/name/kind requis")
        tags = e.get("tags") or []
        if not isinstance(tags, Sequence) or isinstance(tags, (str, bytes)):
            raise ValueError(f"entries[{i}].tags: liste requise")
        cur = by_hash.setdefault(h, {"hash": h, "name": name, "kind": kind,
                                     "tags": set(), "projects": set()})
        cur["tags"].update(str(t).lower() for t in tags)
        if e.get("project"):
            cur["projects"].add(str(e["project"]))
    items = [{"hash": v["hash"], "name": v["name"], "kind": v["kind"],
              "tags": sorted(v["tags"]), "projects": sorted(v["projects"])}
             for v in sorted(by_hash.values(), key=lambda x: x["name"].lower())]
    return {"items": items, "count": len(items),
            "duplicates_merged": len(entries) - len(items)}


def search_catalogue(index: Any, query: Any = "", kind: Any = None,
                     tag: Any = None) -> list:
    """1196 : recherche catalogue par texte/type/étiquette (insensible casse)."""
    if not isinstance(index, Mapping) or not isinstance(index.get("items"), list):
        raise ValueError("index: sortie de build_catalogue_index requise")
    q = str(query or "").lower()
    return [it for it in index["items"]
            if (not q or q in it["name"].lower())
            and (kind is None or it["kind"] == kind)
            and (tag is None or str(tag).lower() in it["tags"])]
