"""Lot wave2-z15 : fallback local réel des IDs 1057, 1162,
1163, 1164, 1167, 1293 — pur stdlib, aucun secret/compte/
matériel/licence, aucun réseau, rien téléchargé/installé.

Limites honnêtes : 1057 auto-test TOTP sur vecteurs publics
RFC 6238 seulement (aucun secret utilisateur généré, accepté
ou stocké ; statut 2FA du compte inconnu sans compte, enrô-
lement par l'utilisateur seul hors IA) ; 1162/1163/1164 image
clean-feed écrite en fichier local mesuré (rien envoyé à un
moniteur de référence, une carte SDI ou HDMI) ; 1167 sidecar
de métadonnées HDR générique mesuré sur les pixels (pas un
RPU Dolby Vision, encodage refusé sans licence Dolby) ;
1293 package pont After Effects local manifeste + JSX
ExtendScript + SRT (pas un fichier .aep, application Adobe
jamais lancée, pas de Dynamic Link).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import struct
from typing import Any, Mapping

from yourcut.mcp.local_fallback_z06 import (
    FallbackError, png_decode, png_encode)

__all__ = [
    "FallbackError", "totp_self_test", "video_output_entry",
    "video_output_png", "hdr_sidecar_entry", "hdr_sidecar_bytes",
    "after_effects_bridge",
]

VIDEO_OUTPUTS = {
    "reference": (1162, ["transmit_device", "calibrated_display",
                         "clean_feed"]),
    "sdi": (1163, ["sdi_device", "driver", "clean_feed"]),
    "hdmi": (1164, ["hdmi_device", "driver", "clean_feed"]),
}
_PATTERNS = ("color_bars", "gray_ramp", "safe_area")
# Barres 75 % type SMPTE : gris, jaune, cyan, vert, magenta,
# rouge, bleu.
_BARS = [(191, 191, 191), (191, 191, 0), (0, 191, 191),
         (0, 191, 0), (191, 0, 191), (191, 0, 0), (0, 0, 191)]


# ------------------------------------------------------------------
# 1057 : auto-test TOTP RFC 6238, vecteurs publics de test
# ------------------------------------------------------------------

def _totp(secret: bytes, at: int, digits: int = 8) -> str:
    digest = hmac.new(secret, struct.pack(">Q", at // 30),
                      hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0]
            & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp_self_test() -> dict[str, Any]:
    """Vérifie le moteur TOTP local sur les vecteurs publics
    RFC 6238 annexe B (graine de test publiée, pas un secret
    utilisateur ; rien n'est généré, accepté ni stocké)."""
    seed = b"12345678901234567890"  # vecteur public RFC 6238
    vectors = [(59, "94287082"), (1111111109, "07081804"),
               (1234567890, "89005924")]
    passed = sum(1 for at, expected in vectors
                 if hmac.compare_digest(_totp(seed, at), expected))
    return {
        "matrix_id": 1057, "family": "two_factor",
        "fallback": "local", "external_call_made": False,
        "totp_self_test": {
            "standard": "RFC 6238", "algorithm": "HMAC-SHA1",
            "period_s": 30, "digits": 6,
            "test_vector_only": True,
            "vectors_checked": len(vectors),
            "vectors_passed": passed,
            "secret_generated": False, "secret_accepted": False,
            "secret_stored": False},
        "account_two_factor": {
            "connected": False,
            "status": "inconnu_sans_compte",
            "enrollment": "utilisateur_seul_hors_ia"},
        "note_fr": ("Moteur TOTP local vérifié sur vecteurs "
                    "publics RFC 6238 ; aucun secret utilisateur "
                    "généré, accepté ou stocké par l'IA. Statut "
                    "2FA du compte Quantum inconnu sans compte "
                    "connecté ; enrôlement par l'utilisateur "
                    "seul, hors IA.")}


# ------------------------------------------------------------------
# 1162/1163/1164 : image clean-feed fichier local mesurée
# ------------------------------------------------------------------

def video_output_png(width: int, height: int,
                     pattern: str) -> bytes:
    """Image de test déterministe (barres/ramp/safe area)."""
    if pattern not in _PATTERNS:
        raise FallbackError(f"video_output.pattern hors "
                            f"{_PATTERNS}.")
    if not (64 <= width <= 3840 and 64 <= height <= 2160):
        raise FallbackError("video_output : dimensions "
                            "64..3840 x 64..2160.")
    pixels = bytearray(width * height * 3)
    for y in range(height):
        for x in range(width):
            if pattern == "color_bars" and y < height * 2 // 3:
                color = _BARS[min(6, x * 7 // width)]
            elif pattern == "safe_area":
                margin_x, margin_y = width // 20, height // 20
                on_border = (x in (margin_x, width - 1 - margin_x)
                             or y in (margin_y,
                                      height - 1 - margin_y))
                color = (255, 255, 255) if on_border else (16, 16, 16)
            else:  # gray_ramp + bas des barres
                level = x * 255 // max(1, width - 1)
                color = (level, level, level)
            dst = (y * width + x) * 3
            pixels[dst:dst + 3] = bytes(color)
    # Croix centrale (repère de cadrage), 1 px blanc.
    for x in range(width):
        dst = ((height // 2) * width + x) * 3
        if pattern == "safe_area":
            pixels[dst:dst + 3] = b"\xff\xff\xff"
    return png_encode(bytes(pixels), width, height)


def video_output_entry(target: str, width: int, height: int,
                       fps: float, pattern: str) -> dict[str, Any]:
    if target not in VIDEO_OUTPUTS:
        raise FallbackError("video_output.target : "
                            "reference|sdi|hdmi.")
    if not (1 <= fps <= 120):
        raise FallbackError("video_output.fps : 1..120.")
    data = video_output_png(width, height, pattern)
    _w, _h, pixels = png_decode(data)
    count = width * height
    mean_rgb = [round(sum(pixels[c::3]) / count, 2)
                for c in range(3)]
    matrix_id, missing = VIDEO_OUTPUTS[target]
    return {
        "matrix_id": matrix_id, "target": target,
        "fallback": "local", "hardware_ready": False,
        "sent_to_hardware": False, "missing": list(missing),
        "file": (f"previews/video-output/{target}-{width}x"
                 f"{height}-{pattern}.png"),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data), "width": width,
        "height": height, "fps": fps, "pattern": pattern,
        "mean_rgb": mean_rgb, "clean_feed_file": True,
        "note_fr": ("Image clean-feed écrite en fichier local "
                    "mesuré ; rien n'est envoyé à un moniteur "
                    "de référence ni à du matériel SDI/HDMI "
                    "(matériel + pilote + sortie propre requis "
                    "pour la vraie sortie).")}


# ------------------------------------------------------------------
# 1167 : sidecar métadonnées HDR générique mesuré (pas Dolby)
# ------------------------------------------------------------------

def _linear(channel: int) -> float:
    value = channel / 255.0
    return (value / 12.92 if value <= 0.04045
            else ((value + 0.055) / 1.055) ** 2.4)


def hdr_sidecar_entry(asset_id: str, profile: int,
                      image_data: bytes) -> dict[str, Any]:
    """Mesure luminance sur pixels PNG décodés localement.

    Approximation déclarée : pixels sRGB linéarisés, référence
    mastering 1000 nits ; ce n'est ni une mesure PQ certifiée
    ni des métadonnées Dolby Vision (RPU)."""
    width, height, pixels = png_decode(image_data)
    luminances = []
    for i in range(0, len(pixels), 3):
        luminances.append(
            0.2126 * _linear(pixels[i])
            + 0.7152 * _linear(pixels[i + 1])
            + 0.0722 * _linear(pixels[i + 2]))
    count = len(luminances)
    measured = {
        "width": width, "height": height, "pixels": count,
        "max_luminance_linear": round(max(luminances), 4),
        "mean_luminance_linear": round(
            sum(luminances) / count, 4),
        "mastering_reference_nits": 1000,
        "max_cll_nits_approx": round(max(luminances) * 1000, 1),
        "max_fall_nits_approx": round(
            sum(luminances) / count * 1000, 1),
        "method_fr": ("luminance BT.709 sur pixels sRGB "
                      "linéarisés, référence 1000 nits ; "
                      "approximation, pas une mesure PQ "
                      "certifiée")}
    entry = {
        "matrix_id": 1167, "fallback": "local",
        "asset_id": asset_id, "profile": profile,
        "mode": "metadata_sidecar", "licensed": False,
        "dolby_vision_rpu": False, "encode_allowed": False,
        "sidecar_file": (f"exports/hdr-metadata/{asset_id}"
                         "-hdr10-sidecar.json"),
        "measured": measured,
        "note_fr": ("Sidecar métadonnées HDR générique mesuré "
                    "localement ; pas de métadonnées Dolby "
                    "Vision (RPU), aucun encodage Dolby Vision "
                    "sans licence Dolby vérifiée.")}
    data = hdr_sidecar_bytes(entry)
    entry["sha256"] = hashlib.sha256(data).hexdigest()
    entry["size_bytes"] = len(data)
    return entry


def hdr_sidecar_bytes(entry: Mapping[str, Any]) -> bytes:
    """Contenu déterministe du sidecar (hash stable)."""
    sidecar = {
        "format": "yourcut.hdr-metadata-sidecar/1",
        "dolby_vision": False, "licensed": False,
        "asset_id": entry["asset_id"],
        "profile_declared": entry["profile"],
        "primaries_target": "BT.2020", "white_point": "D65",
        "measured": entry["measured"],
        "note_fr": entry["note_fr"]}
    return (json.dumps(sidecar, ensure_ascii=False, indent=2,
                       sort_keys=True) + "\n").encode("utf-8")


# ------------------------------------------------------------------
# 1293 : pont After Effects local (manifeste + JSX + SRT)
# ------------------------------------------------------------------

def after_effects_bridge(doc: Mapping[str, Any],
                         timelines: list,
                         media_entries: list) -> dict[str, Any]:
    """Construit compositions/calques + JSX ExtendScript.

    Le JSX, exécuté manuellement dans After Effects par
    l'utilisateur licencié, recrée la composition et importe
    les médias du package ; YourCut ne lance jamais Adobe et
    ne produit pas de fichier .aep."""
    ticks_per_second = 254_016_000_000
    media_by_asset = {m["asset_id"]: m["file"]
                      for m in media_entries}
    settings = doc.get("settings") or {}
    fps = settings.get("fps") or {}
    frame_rate = (fps.get("num", 25) / fps.get("den", 1)
                  if isinstance(fps, dict) else 25)
    compositions = []
    layers_total = 0
    for timeline in timelines:
        if not isinstance(timeline, dict):
            continue
        layers = []
        for clip in timeline.get("clips") or []:
            if not isinstance(clip, dict):
                continue
            duration_s = round(
                (clip.get("duration_ticks") or 0)
                / ticks_per_second, 3)
            layers.append({
                "clip_id": clip.get("id"),
                "track": clip.get("track"),
                "asset_id": clip.get("asset"),
                "media_file": media_by_asset.get(
                    clip.get("asset")),
                "start_s": round((clip.get("start_ticks") or 0)
                                 / ticks_per_second, 3),
                "source_in_s": round(
                    (clip.get("source_in_ticks") or 0)
                    / ticks_per_second, 3),
                "duration_s": duration_s})
        layers_total += len(layers)
        compositions.append({
            "timeline_id": timeline.get("id"),
            "name": timeline.get("name") or "YourCut",
            "width": settings.get("width", 1920),
            "height": settings.get("height", 1080),
            "frame_rate": frame_rate,
            "duration_s": round(max(
                [layer["start_s"] + layer["duration_s"]
                 for layer in layers], default=0), 3),
            "layers": layers})
    payload = {"format": "yourcut.after-effects-bridge/1",
               "project_name": doc.get("name"),
               "compositions": compositions}
    jsx = (
        "// Pont YourCut -> After Effects (lot wave2-z15, ID 1293)\n"
        "// A executer manuellement dans After Effects (File >\n"
        "// Scripts > Run Script File) par l'utilisateur\n"
        "// licencie. YourCut ne lance jamais Adobe, ne produit\n"
        "// pas un fichier .aep et n'utilise pas Dynamic Link.\n"
        "/*YOURCUT_BRIDGE_JSON*/\n"
        "var YOURCUT_BRIDGE = "
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + ";\n/*END_YOURCUT_BRIDGE_JSON*/\n"
        "(function () {\n"
        "  app.beginUndoGroup('YourCut bridge');\n"
        "  var base = File($.fileName).parent;\n"
        "  for (var c = 0; c < YOURCUT_BRIDGE.compositions"
        ".length; c++) {\n"
        "    var spec = YOURCUT_BRIDGE.compositions[c];\n"
        "    var comp = app.project.items.addComp(spec.name,\n"
        "      spec.width, spec.height, 1,\n"
        "      Math.max(spec.duration_s, 1), spec.frame_rate);\n"
        "    for (var i = 0; i < spec.layers.length; i++) {\n"
        "      var layerSpec = spec.layers[i];\n"
        "      if (!layerSpec.media_file) { continue; }\n"
        "      var file = new File(base.fsName + '/' +\n"
        "        layerSpec.media_file);\n"
        "      if (!file.exists) { continue; }\n"
        "      var item = app.project.importFile(\n"
        "        new ImportOptions(file));\n"
        "      var layer = comp.layers.add(item);\n"
        "      layer.startTime = layerSpec.start_s;\n"
        "      layer.inPoint = layerSpec.start_s;\n"
        "      layer.outPoint = layerSpec.start_s +\n"
        "        layerSpec.duration_s;\n"
        "    }\n"
        "  }\n"
        "  app.endUndoGroup();\n"
        "})();\n")
    captions = [c for c in doc.get("captions") or []
                if isinstance(c, dict) and c.get("text")]
    srt_lines = []
    for index, caption in enumerate(captions, 1):
        def stamp(ms):
            ms = int(ms or 0)
            return (f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:"
                    f"{ms // 1000 % 60:02d},{ms % 1000:03d}")
        srt_lines += [str(index),
                      f"{stamp(caption.get('start_ms'))} --> "
                      f"{stamp(caption.get('end_ms'))}",
                      str(caption["text"]), ""]
    return {
        "payload": payload, "jsx": jsx,
        "srt": "\n".join(srt_lines),
        "compositions": len(compositions), "layers": layers_total,
        "captions": len(captions)}
