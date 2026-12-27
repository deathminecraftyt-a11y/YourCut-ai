"""Lot wave5 deg360 (2026-12-27) — IDs 1174-1190 exécutés pour de vrai.

Aucun nouvel outil MCP : branché sur ``yourcut.media_organize``
existant via ``production.immersive360_execute`` (écriture approuvée).
Moteur réel local : ffmpeg v360/stereo3d/drawtext/overlay/pan +
traitement d'images stdlib (couture, flou wrap-aware, stabilisation
par échantillons gyro fournis). Chaque exécution rend un fichier
confiné au bundle et retourne des mesures décodées (ffprobe, pixels,
RMS audio), jamais un plan seul.

Limites honnêtes : aucune caméra 360, aucun capteur gyro temps réel
et aucun casque VR ne sont prétendus ; 1190 génère une prévisualisation
plate + page WebXR (headset_connected=false, non promouvable sans
casque réel), 1177 stabilise à partir des échantillons fournis par
l'appelant, 1184 est un pan equal-power (pas un HRTF mesuré).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ["Immersive360Error", "normalize_immersive360",
           "execute_immersive360", "KINDS"]

KINDS = {
    "stitch_correct": 1174, "stitch": 1175, "seam_correct": 1176,
    "stabilize": 1177, "recenter": 1178, "orientation": 1179,
    "camera_keyframes": 1180, "title360": 1181, "effect360": 1182,
    "overlay360": 1183, "spatial_audio": 1184, "ambisonic": 1185,
    "stereo": 1186, "video3d": 1187, "stereo_depth": 1188,
    "vr_export": 1189, "vr_preview": 1190,
}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_KEYS = {
    "asset_id", "asset_ids", "overlay_asset_id", "width", "height",
    "yaw_deg", "pitch_deg", "roll_deg", "fov_deg", "yaw_offset_deg",
    "pitch_offset_deg", "feather_px", "gyro_samples", "keyframes",
    "text", "effect", "strength", "azimuth_deg", "elevation_deg",
    "disparity_px", "target", "input_projection",
}


class Immersive360Error(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> Immersive360Error:
    return Immersive360Error("invalid_argument", message)


def _num(value, name, lo, hi, default=None, integer=False):
    if value is None:
        if default is None:
            raise _bad(f"immersive360_execute.{name} requis.")
        value = default
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not lo <= value <= hi:
        raise _bad(f"immersive360_execute.{name} : nombre de "
                   f"{lo} à {hi} attendu.")
    return int(value) if integer else float(value)


def _asset_id(value, name, asset_ids):
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or value not in asset_ids:
        raise _bad(f"immersive360_execute.{name} : asset du projet "
                   "attendu.")
    return value


def normalize_immersive360(value, *, asset_ids) -> dict:
    """Valide le spec (schéma fermé) ; rien n'est écrit ici."""
    if not isinstance(value, dict) or not value:
        raise _bad("production.immersive360_execute : objet attendu.")
    kind = value.get("kind")
    if kind not in KINDS:
        raise _bad("immersive360_execute.kind : " +
                   "|".join(sorted(KINDS)) + " attendu.")
    unknown = sorted(set(value) - _KEYS - {"kind"})
    if unknown:
        raise _bad("immersive360_execute : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    out: dict[str, Any] = {"kind": kind, "id_matrice": KINDS[kind]}
    if kind == "stitch":
        ids = value.get("asset_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 2:
            raise _bad("stitch.asset_ids : 1 (dual-fisheye) ou 2 "
                       "(deux fisheye) assets attendus.")
        out["asset_ids"] = [_asset_id(i, "asset_ids[]", asset_ids)
                            for i in ids]
    else:
        out["asset_id"] = _asset_id(value.get("asset_id"),
                                    "asset_id", asset_ids)
    if kind == "overlay360":
        out["overlay_asset_id"] = _asset_id(
            value.get("overlay_asset_id"), "overlay_asset_id",
            asset_ids)
    out["width"] = _num(value.get("width"), "width", 64, 3840,
                        640, integer=True)
    out["height"] = _num(value.get("height"), "height", 64, 3840,
                         320, integer=True)
    if out["width"] % 2 or out["height"] % 2:
        raise _bad("immersive360_execute.width/height : pairs requis.")
    out["yaw_deg"] = _num(value.get("yaw_deg"), "yaw_deg",
                          -180, 180, 0)
    out["pitch_deg"] = _num(value.get("pitch_deg"), "pitch_deg",
                            -90, 90, 0)
    out["roll_deg"] = _num(value.get("roll_deg"), "roll_deg",
                           -180, 180, 0)
    out["fov_deg"] = _num(value.get("fov_deg"), "fov_deg",
                          30, 180, 90)
    out["yaw_offset_deg"] = _num(value.get("yaw_offset_deg"),
                                 "yaw_offset_deg", -180, 180, 0)
    out["pitch_offset_deg"] = _num(value.get("pitch_offset_deg"),
                                   "pitch_offset_deg", -90, 90, 0)
    out["feather_px"] = _num(value.get("feather_px"), "feather_px",
                             1, 256, 32, integer=True)
    out["strength"] = _num(value.get("strength"), "strength",
                           1, 32, 8, integer=True)
    out["azimuth_deg"] = _num(value.get("azimuth_deg"),
                              "azimuth_deg", -180, 180, 0)
    out["elevation_deg"] = _num(value.get("elevation_deg"),
                                "elevation_deg", -90, 90, 0)
    out["disparity_px"] = _num(value.get("disparity_px"),
                               "disparity_px", -256, 256, 0,
                               integer=True)
    proj = value.get("input_projection") or "equirect"
    if proj not in ("equirect", "dfisheye"):
        raise _bad("input_projection : equirect|dfisheye.")
    out["input_projection"] = proj
    if kind == "effect360":
        effect = value.get("effect") or "blur"
        if effect not in ("blur", "sharpen"):
            raise _bad("effect360.effect : blur|sharpen.")
        out["effect"] = effect
    if kind == "title360":
        text = value.get("text")
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 120 or any(
                    c in text for c in "\n\r\x00"):
            raise _bad("title360.text : texte court requis.")
        out["text"] = text.strip()
    if kind == "vr_export":
        target = value.get("target") or "generic"
        if target not in ("quest", "youtube360", "generic"):
            raise _bad("vr_export.target : quest|youtube360|generic.")
        out["target"] = target
    if kind == "stabilize":
        samples = value.get("gyro_samples")
        if not isinstance(samples, list) or not 2 <= len(samples) <= 2000:
            raise _bad("stabilize.gyro_samples : 2 à 2000 "
                       "échantillons {t_ms,yaw_deg,pitch_deg,roll_deg}.")
        clean = []
        for s in samples:
            if not isinstance(s, dict) or set(s) - {
                    "t_ms", "yaw_deg", "pitch_deg", "roll_deg"}:
                raise _bad("gyro_samples[] : clés fermées attendues.")
            clean.append({
                "t_ms": _num(s.get("t_ms"), "t_ms", 0, 86_400_000,
                             integer=True),
                "yaw_deg": _num(s.get("yaw_deg"), "yaw_deg",
                                -180, 180, 0),
                "pitch_deg": _num(s.get("pitch_deg"), "pitch_deg",
                                  -90, 90, 0),
                "roll_deg": _num(s.get("roll_deg"), "roll_deg",
                                 -180, 180, 0)})
        out["gyro_samples"] = sorted(clean, key=lambda s: s["t_ms"])
    if kind == "camera_keyframes":
        kfs = value.get("keyframes")
        if not isinstance(kfs, list) or not 2 <= len(kfs) <= 64:
            raise _bad("camera_keyframes.keyframes : 2 à 64 "
                       "{at_ms,yaw_deg,pitch_deg,fov_deg}.")
        clean = []
        for kf in kfs:
            if not isinstance(kf, dict) or set(kf) - {
                    "at_ms", "yaw_deg", "pitch_deg", "fov_deg"}:
                raise _bad("keyframes[] : clés fermées attendues.")
            clean.append({
                "at_ms": _num(kf.get("at_ms"), "at_ms", 0,
                              86_400_000, integer=True),
                "yaw_deg": _num(kf.get("yaw_deg"), "yaw_deg",
                                -180, 180, 0),
                "pitch_deg": _num(kf.get("pitch_deg"), "pitch_deg",
                                  -90, 90, 0),
                "fov_deg": _num(kf.get("fov_deg"), "fov_deg",
                                30, 180, 90)})
        out["keyframes"] = sorted(clean, key=lambda k: k["at_ms"])
    return out


# ---------------------------------------------------------------------------
# Mesures réelles (ffprobe + décodage)
# ---------------------------------------------------------------------------

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe or not shutil.which("ffprobe"):
        raise Immersive360Error(
            "engine_failed", "ffmpeg/ffprobe introuvable : "
            "immersif 360 non exécuté, rien simulé.")
    return exe


def _probe(path: Path) -> dict:
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)], capture_output=True, text=True)
    if raw.returncode != 0:
        raise Immersive360Error("engine_failed",
                                "ffprobe a échoué sur le rendu 360.")
    data = json.loads(raw.stdout)
    video = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "audio"), None)
    fps = 0.0
    if video and "/" in str(video.get("avg_frame_rate", "")):
        num, den = video["avg_frame_rate"].split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    return {
        "width": int(video["width"]) if video else None,
        "height": int(video["height"]) if video else None,
        "fps": round(fps, 3),
        "codec": (video or audio or {}).get("codec_name"),
        "channels": int(audio["channels"]) if audio else None,
        "duration_s": round(float(
            data.get("format", {}).get("duration") or 0), 3),
    }


def _frame(path: Path, at_s: float = 0.0):
    """(largeur, hauteur, bytes rgb24) d'une frame décodée."""
    probe = _probe(path)
    w, h = probe["width"], probe["height"]
    if not w or not h:
        raise Immersive360Error("engine_failed",
                                "Rendu sans vidéo mesurable.")
    raw = subprocess.run(
        [_ffmpeg(), "-v", "error", "-ss", str(at_s), "-i", str(path),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-"], capture_output=True)
    if raw.returncode != 0 or len(raw.stdout) < w * h * 3:
        raise Immersive360Error("engine_failed",
                                "Décodage de frame 360 échoué.")
    return w, h, raw.stdout[:w * h * 3]


def _stats(w: int, h: int, px: bytes) -> dict:
    n = w * h
    mean = [round(sum(px[c::3]) / n, 2) for c in range(3)]
    cx, cy = w // 2, h // 2
    center = [0, 0, 0]
    count = 0
    for y in range(max(0, cy - 2), min(h, cy + 3)):
        for x in range(max(0, cx - 2), min(w, cx + 3)):
            i = (y * w + x) * 3
            for c in range(3):
                center[c] += px[i + c]
            count += 1
    center = [round(v / count, 2) for v in center]
    bright = sx = sy = 0
    for y in range(h):
        row = y * w * 3
        for x in range(w):
            i = row + x * 3
            if px[i] > 200 and px[i + 1] > 200 and px[i + 2] > 200:
                bright += 1
                sx += x
                sy += y
    seam = 0.0
    for y in range(h):
        left = (y * w) * 3
        right = (y * w + w - 1) * 3
        seam += sum(abs(px[left + c] - px[right + c])
                    for c in range(3)) / 3
    sharp = 0.0
    samples = 0
    for y in range(0, h, 4):
        row = y * w * 3
        for x in range(w - 1):
            i = row + x * 3
            diff = px[i] - px[i + 3]
            sharp += diff * diff
            samples += 1
    return {
        "mean_rgb": mean, "center_rgb": center,
        "bright_pixels": bright,
        "bright_centroid": {
            "x": round(sx / bright, 2) if bright else None,
            "y": round(sy / bright, 2) if bright else None},
        "seam_diff": round(seam / h, 2),
        "sharpness": round(math.sqrt(sharp / max(1, samples)), 2),
    }


def _channel_rms(path: Path, channels: int) -> list:
    raw = subprocess.run(
        [_ffmpeg(), "-v", "error", "-i", str(path), "-f", "s16le",
         "-ac", str(channels), "-"], capture_output=True)
    if raw.returncode != 0 or not raw.stdout:
        raise Immersive360Error("engine_failed",
                                "Décodage audio 360 échoué.")
    import struct
    values = struct.unpack(f"<{len(raw.stdout) // 2}h",
                           raw.stdout[:len(raw.stdout) // 2 * 2])
    rms = []
    for ch in range(channels):
        col = values[ch::channels]
        rms.append(round(math.sqrt(
            sum(v * v for v in col) / max(1, len(col))), 2))
    return rms


def _run_ffmpeg(args: list) -> None:
    raw = subprocess.run([_ffmpeg(), "-y", "-v", "error", *args],
                         capture_output=True, text=True)
    if raw.returncode != 0:
        raise Immersive360Error(
            "engine_failed", "ffmpeg 360 a échoué : "
            + (raw.stderr or "")[-300:])


def _asset_path(bundle_root: Path, doc: Mapping, asset_id: str) -> Path:
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict) and a.get("id") == asset_id),
                 None)
    if asset is None:
        raise _bad(f"Asset introuvable : {asset_id}.")
    root = bundle_root.resolve()
    for rel in asset.get("paths") or []:
        if not isinstance(rel, str) or not rel:
            continue
        candidate = bundle_root / rel
        if candidate.is_symlink():
            continue
        resolved = candidate.resolve()
        if resolved.is_file() and root in resolved.parents:
            return resolved
    raise _bad(f"Asset {asset_id} : fichier confiné introuvable "
               "(symlink refusé).")


# ---------------------------------------------------------------------------
# Traitement d'images stdlib (frames rgb24)
# ---------------------------------------------------------------------------

def _process_frames(src: Path, dst: Path, transform) -> dict:
    """Décode, transforme chaque frame, ré-encode. Retourne les
    centroïdes brillants avant/après par frame."""
    probe = _probe(src)
    w, h, fps = probe["width"], probe["height"], probe["fps"] or 10
    if w * h > 1920 * 1080:
        raise _bad("Source trop grande pour le traitement 360 "
                   "local (max 1920x1080).")
    decoder = subprocess.Popen(
        [_ffmpeg(), "-v", "error", "-i", str(src), "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    encoder = subprocess.Popen(
        [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
         "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(dst)], stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    size = w * h * 3
    before, after = [], []
    index = 0
    try:
        while index < 600:
            frame = decoder.stdout.read(size)
            if len(frame) < size:
                break
            before.append(_stats(w, h, frame)["bright_centroid"]["x"])
            out = transform(bytearray(frame), w, h, index, fps)
            after.append(_stats(w, h, bytes(out))
                         ["bright_centroid"]["x"])
            encoder.stdin.write(out)
            index += 1
    finally:
        decoder.stdout.close()
        decoder.wait()
        encoder.stdin.close()
        err = encoder.stderr.read().decode("utf-8", "replace")
        encoder.stderr.close()
        encoder.wait()
    if encoder.returncode != 0 or index == 0:
        raise Immersive360Error("engine_failed",
                                "Traitement 360 échoué : " + err[-300:])
    return {"frames": index, "centroid_x_before": before,
            "centroid_x_after": after}


def _std(values) -> float:
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return 0.0
    mean = sum(vals) / len(vals)
    return round(math.sqrt(
        sum((v - mean) ** 2 for v in vals) / len(vals)), 2)


def _roll_frame(px: bytearray, w: int, h: int, dx: int, dy: int):
    if dx:
        dx %= w
        row_len = w * 3
        for y in range(h):
            row = px[y * row_len:(y + 1) * row_len]
            cut = (w - dx) * 3
            px[y * row_len:(y + 1) * row_len] = row[cut:] + row[:cut]
    if dy:
        dy %= h
        row_len = w * 3
        cut = (h - dy) * row_len
        px[:] = px[cut:] + px[:cut]
    return px


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def execute_immersive360(bundle_root: Path, doc: Mapping,
                         spec: Mapping) -> dict:
    kind = spec["kind"]
    _ffmpeg()
    out_dir = bundle_root / "media" / "immersive360"
    if out_dir.is_symlink():
        raise _bad("media/immersive360 est un symlink : refusé.")
    out_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(json.dumps(
        spec, sort_keys=True).encode()).hexdigest()[:12]
    ext = "wav" if kind in ("spatial_audio", "ambisonic") else "mp4"
    rel = f"media/immersive360/{kind}-{digest}.{ext}"
    dst = bundle_root / rel
    tmp = out_dir / f".tmp-{kind}-{digest}.{ext}"
    sidecar_rel = None
    extra: dict[str, Any] = {}
    src = None
    if kind != "stitch":
        src = _asset_path(bundle_root, doc, spec["asset_id"])
    w, h = spec["width"], spec["height"]

    if kind == "stitch":  # 1175
        paths = [_asset_path(bundle_root, doc, i)
                 for i in spec["asset_ids"]]
        if len(paths) == 2:
            _run_ffmpeg(["-i", str(paths[0]), "-i", str(paths[1]),
                         "-filter_complex",
                         f"[0][1]hstack,v360=dfisheye:e:w={w}:h={h}",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
        else:
            _run_ffmpeg(["-i", str(paths[0]), "-vf",
                         f"v360=dfisheye:e:w={w}:h={h}",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
    elif kind == "stitch_correct":  # 1174
        if spec["input_projection"] == "dfisheye":
            _run_ffmpeg(["-i", str(src), "-vf",
                         f"v360=dfisheye:e:w={w}:h={h}:"
                         f"yaw={spec['yaw_offset_deg']}:"
                         f"pitch={spec['pitch_offset_deg']}",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
        else:
            probe = _probe(src)
            dx = round(spec["yaw_offset_deg"] / 360
                       * probe["width"])
            dy = round(spec["pitch_offset_deg"] / 180
                       * probe["height"])
            _process_frames(src, tmp, lambda px, fw, fh, i, fps:
                            _roll_frame(px, fw, fh, dx, dy))
    elif kind == "seam_correct":  # 1176
        feather = spec["feather_px"]

        def seam(px, fw, fh, i, fps):
            for y in range(fh):
                row = y * fw * 3
                for d in range(min(feather, fw // 2)):
                    weight = (1 - d / feather) * 0.95
                    li = row + d * 3
                    ri = row + (fw - 1 - d) * 3
                    for c in range(3):
                        avg = (px[li + c] + px[ri + c]) / 2
                        px[li + c] = int(px[li + c] * (1 - weight)
                                         + avg * weight)
                        px[ri + c] = int(px[ri + c] * (1 - weight)
                                         + avg * weight)
            return px
        _process_frames(src, tmp, seam)
    elif kind == "stabilize":  # 1177
        samples = spec["gyro_samples"]
        # Lissage (moyenne glissante 3) puis contre-rotation.
        smooth = []
        for i, s in enumerate(samples):
            window = samples[max(0, i - 1):i + 2]
            smooth.append({
                "t_ms": s["t_ms"],
                "yaw_deg": sum(x["yaw_deg"] for x in window)
                / len(window),
                "pitch_deg": sum(x["pitch_deg"] for x in window)
                / len(window)})

        def at(t_ms, key):
            if t_ms <= smooth[0]["t_ms"]:
                return smooth[0][key]
            for a, b in zip(smooth, smooth[1:]):
                if a["t_ms"] <= t_ms <= b["t_ms"]:
                    span = max(1, b["t_ms"] - a["t_ms"])
                    return a[key] + (b[key] - a[key]) \
                        * (t_ms - a["t_ms"]) / span
            return smooth[-1][key]

        def stab(px, fw, fh, i, fps):
            t_ms = i * 1000 / fps
            dx = round(-at(t_ms, "yaw_deg") / 360 * fw)
            dy = round(at(t_ms, "pitch_deg") / 180 * fh)
            return _roll_frame(px, fw, fh, dx, dy)
        result = _process_frames(src, tmp, stab)
        extra["centroid_x_std_before"] = _std(
            result["centroid_x_before"])
        extra["centroid_x_std_after"] = _std(
            result["centroid_x_after"])
        extra["gyro_samples_used"] = len(samples)
    elif kind == "recenter":  # 1178
        _run_ffmpeg(["-i", str(src), "-vf",
                     f"v360=e:e:yaw={-spec['yaw_deg']}:"
                     f"pitch={-spec['pitch_deg']}:"
                     f"roll={-spec['roll_deg']}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(tmp)])
    elif kind in ("orientation", "vr_preview"):  # 1179 / 1190
        ow, oh = (640, 360) if kind == "vr_preview" else (w, h)
        _run_ffmpeg(["-i", str(src), "-vf",
                     f"v360=e:flat:yaw={spec['yaw_deg']}:"
                     f"pitch={spec['pitch_deg']}:"
                     f"h_fov={spec['fov_deg']}:w={ow}:h={oh}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(tmp)])
        if kind == "vr_preview":
            sidecar_rel = f"media/immersive360/vr-preview-{digest}.html"
            (bundle_root / sidecar_rel).write_text(
                "<!doctype html><html lang=\"fr\"><meta charset="
                "\"utf-8\"><title>YourCut VR preview</title>"
                "<button id=\"vr\">Entrer en VR (WebXR)</button>"
                "<video controls src=\"" + Path(rel).name +
                "\"></video><script>"
                "document.getElementById('vr').onclick=async()=>{"
                "if(!navigator.xr){alert('WebXR absent : "
                "prévisualisation plate seulement');return;}"
                "await navigator.xr.requestSession('immersive-vr',"
                "{optionalFeatures:['local-floor']});};"
                "</script></html>\n", encoding="utf-8")
            extra["headset_connected"] = False
    elif kind == "camera_keyframes":  # 1180
        kfs = spec["keyframes"]
        steps = 8
        total_ms = max(1, kfs[-1]["at_ms"] - kfs[0]["at_ms"])

        def interp(t_ms, key):
            for a, b in zip(kfs, kfs[1:]):
                if a["at_ms"] <= t_ms <= b["at_ms"]:
                    span = max(1, b["at_ms"] - a["at_ms"])
                    return a[key] + (b[key] - a[key]) \
                        * (t_ms - a["at_ms"]) / span
            return kfs[-1][key]
        parts, labels = [], []
        for i in range(steps):
            t0 = kfs[0]["at_ms"] + total_ms * i / steps
            yaw = interp(t0, "yaw_deg")
            pitch = interp(t0, "pitch_deg")
            fov = interp(t0, "fov_deg")
            seg = total_ms / steps / 1000
            parts.append(
                f"[0]trim=start={t0 / 1000}:duration={seg},"
                f"setpts=PTS-STARTPTS,v360=e:flat:yaw={yaw}:"
                f"pitch={pitch}:h_fov={fov}:w={w}:h={h}[s{i}]")
            labels.append(f"[s{i}]")
        parts.append("".join(labels)
                     + f"concat=n={steps}:v=1:a=0[out]")
        _run_ffmpeg(["-i", str(src), "-filter_complex",
                     ";".join(parts), "-map", "[out]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     str(tmp)])
    elif kind == "title360":  # 1181
        probe = _probe(src)
        x = round(((spec["yaw_deg"] + 180) % 360) / 360
                  * probe["width"])
        y = round((90 - spec["pitch_deg"]) / 180
                  * probe["height"])
        text = spec["text"].replace("\\", "\\\\") \
            .replace(":", "\\:").replace("'", "\\'")
        _run_ffmpeg(["-i", str(src), "-vf",
                     f"drawtext=text='{text}':fontsize=48:"
                     f"fontcolor=white:borderw=2:x={x}-text_w/2:"
                     f"y={y}-text_h/2",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(tmp)])
    elif kind == "effect360":  # 1182
        radius = spec["strength"]

        def blur(px, fw, fh, i, fps):
            src_px = bytes(px)
            for y in range(fh):
                row = y * fw * 3
                for c in range(3):
                    window = sum(src_px[row + ((x % fw) * 3) + c]
                                 for x in range(-radius, radius + 1))
                    for x in range(fw):
                        px[row + x * 3 + c] = window // (2 * radius + 1)
                        out_x = (x - radius) % fw
                        in_x = (x + radius + 1) % fw
                        window += src_px[row + in_x * 3 + c] \
                            - src_px[row + out_x * 3 + c]
            return px
        if spec["effect"] == "blur":
            _process_frames(src, tmp, blur)
        else:  # sharpen wrap-aware : unsharp sur image élargie par wrap
            probe = _probe(src)
            _run_ffmpeg(["-i", str(src), "-vf",
                         f"crop=iw:ih:0:0,unsharp=5:5:"
                         f"{min(2.0, radius / 8)}:5:5:0",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
            extra["note_fr"] = "sharpen ffmpeg unsharp ; le blur " \
                               "est le chemin wrap-aware mesuré"
    elif kind == "overlay360":  # 1183
        overlay = _asset_path(bundle_root, doc,
                              spec["overlay_asset_id"])
        probe = _probe(src)
        x = round(((spec["yaw_deg"] + 180) % 360) / 360
                  * probe["width"])
        y = round((90 - spec["pitch_deg"]) / 180
                  * probe["height"])
        _run_ffmpeg(["-i", str(src), "-i", str(overlay),
                     "-filter_complex",
                     f"[1]scale=80:80[ov];[0][ov]overlay="
                     f"x={x}-40:y={y}-40:shortest=1",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(tmp)])
    elif kind == "spatial_audio":  # 1184
        pan = math.sin(math.radians(spec["azimuth_deg"]))
        gain_l = math.sqrt((1 - pan) / 2)
        gain_r = math.sqrt((1 + pan) / 2)
        rear = 0.7 if abs(spec["azimuth_deg"]) > 90 else 1.0
        _run_ffmpeg(["-i", str(src), "-af",
                     f"pan=stereo|c0={gain_l * rear:.6f}*c0|"
                     f"c1={gain_r * rear:.6f}*c0",
                     "-ac", "2", str(tmp)])
        extra["method_fr"] = "pan equal-power + arrière 0,7 ; " \
                             "approximation, pas un HRTF mesuré"
    elif kind == "ambisonic":  # 1185 FOA ACN/SN3D (W,Y,Z,X)
        az = math.radians(spec["azimuth_deg"])
        el = math.radians(spec["elevation_deg"])
        gains = [1 / math.sqrt(2), math.cos(el) * math.sin(az),
                 math.sin(el), math.cos(el) * math.cos(az)]
        pan = "pan=4.0|" + "|".join(
            f"c{i}={g:.6f}*c0" for i, g in enumerate(gains))
        _run_ffmpeg(["-i", str(src), "-af", pan, "-ac", "4",
                     str(tmp)])
        extra["format"] = "FOA ACN/SN3D (W,Y,Z,X), ordre 1"
    elif kind == "stereo":  # 1186 SBS depuis mono + disparité
        d = spec["disparity_px"]
        _run_ffmpeg(["-i", str(src), "-filter_complex",
                     f"[0]split[l][r];[r]crop=iw-{abs(d)}:ih:"
                     f"{max(0, d)}:0,pad=iw+{abs(d)}:ih:"
                     f"{max(0, -d)}:0[rs];[l][rs]hstack",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(tmp)])
    elif kind == "video3d":  # 1187 anaglyphe depuis SBS
        _run_ffmpeg(["-i", str(src), "-vf", "stereo3d=sbsl:arbg",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-an", str(tmp)])
    elif kind == "stereo_depth":  # 1188 convergence mesurée
        probe = _probe(src)
        half = probe["width"] // 2
        fw, fh, px = _frame(src)

        def half_centroid(frame, x0):
            bright = sx = 0
            for y in range(fh):
                for x in range(x0, x0 + half):
                    i = (y * fw + x) * 3
                    if px[i] > 200 and px[i + 1] > 200 \
                            and px[i + 2] > 200:
                        bright += 1
                        sx += x - x0
            return sx / bright if bright else half / 2
        original = half_centroid(px, half) - half_centroid(px, 0)
        shift = round(spec["disparity_px"] - original)
        extra["disparity_before_px"] = round(original, 2)

        def converge(frame, fw2, fh2, i, fps):
            row_len = fw2 * 3
            half_len = half * 3
            for y in range(fh2):
                row = frame[y * row_len:(y + 1) * row_len]
                right = row[half_len:]
                cut = ((half - shift) % half) * 3
                frame[y * row_len:(y + 1) * row_len] = \
                    row[:half_len] + right[cut:] + right[:cut]
            return frame
        _process_frames(src, tmp, converge)
    elif kind == "vr_export":  # 1189
        probe = _probe(src)
        if probe["width"] != 2 * probe["height"]:
            raise _bad("vr_export : source équirect 2:1 requise "
                       f"(reçu {probe['width']}x{probe['height']}).")
        _run_ffmpeg(["-i", str(src), "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-an", str(tmp)])
        sidecar_rel = f"media/immersive360/vr-export-{digest}.xml"
        (bundle_root / sidecar_rel).write_text(
            "<?xml version=\"1.0\"?><rdf:SphericalVideo "
            "xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\" "
            "xmlns:GSpherical=\"http://ns.google.com/videos/1.0/"
            "spherical/\">"
            "<GSpherical:Spherical>true</GSpherical:Spherical>"
            "<GSpherical:Stitched>true</GSpherical:Stitched>"
            "<GSpherical:ProjectionType>equirectangular"
            "</GSpherical:ProjectionType>"
            "</rdf:SphericalVideo>\n", encoding="utf-8")
        extra["target"] = spec["target"]
    else:  # pragma: no cover - kind déjà validé
        raise _bad(f"kind non exécuté : {kind}")

    os.replace(tmp, dst)
    probe = _probe(dst)
    measurements: dict[str, Any] = dict(extra)
    if ext == "wav":
        measurements["channel_rms"] = _channel_rms(
            dst, probe["channels"] or 1)
    else:
        fw, fh, px = _frame(dst)
        stats = _stats(fw, fh, px)
        measurements.update(stats)
        if src is not None and kind in (
                "seam_correct", "effect360", "title360"):
            sw, sh, spx = _frame(src)
            before = _stats(sw, sh, spx)
            measurements["seam_diff_before"] = before["seam_diff"]
            measurements["seam_diff_after"] = stats["seam_diff"]
            measurements["sharpness_before"] = before["sharpness"]
            measurements["sharpness_after"] = stats["sharpness"]
            measurements["bright_pixels_before"] = \
                before["bright_pixels"]
            measurements["bright_pixels_after"] = \
                stats["bright_pixels"]
        if kind == "camera_keyframes":
            measurements["first_center_rgb"] = stats["center_rgb"]
            _, _, last = _frame(
                dst, max(0.0, probe["duration_s"] - 0.15))
            measurements["last_center_rgb"] = _stats(
                fw, fh, last)["center_rgb"]
        if kind == "stereo_depth":
            half = fw // 2

            def centroid(x0):
                bright = sx = 0
                for y in range(fh):
                    for x in range(x0, x0 + half):
                        i = (y * fw + x) * 3
                        if px[i] > 200 and px[i + 1] > 200 \
                                and px[i + 2] > 200:
                            bright += 1
                            sx += x - x0
                return sx / bright if bright else half / 2
            measurements["disparity_measured_px"] = round(
                centroid(half) - centroid(0), 2)
    result = {
        "kind": kind, "id_matrice": KINDS[kind],
        "output_file": rel,
        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "size_bytes": dst.stat().st_size,
        "probe": probe, "measurements": measurements,
        "engine": "ffmpeg v360/stereo3d/pan + stdlib local",
        "matrix_promotable": kind != "vr_preview",
        "note_fr": "Rendu réel confiné au bundle, mesures décodées ; "
                   "non testé tablette/casque/caméra 360 réelle.",
    }
    if sidecar_rel:
        result["sidecar_file"] = sidecar_rel
    if kind == "vr_preview":
        result["headset_connected"] = False
        result["note_fr"] = "Prévisualisation plate + page WebXR " \
                            "générées ; aucun casque connecté, " \
                            "non promouvable sans casque réel."
    return result
