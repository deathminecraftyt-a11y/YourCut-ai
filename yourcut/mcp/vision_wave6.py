"""Lot wave6 VISION (2026-12-27) — IDs 624,625,626,627,629,640,
641,642,644 exécutés pour de vrai, localement.

Aucun nouvel outil MCP : branché sur ``yourcut.media_organize``
existant via ``production.vision_execute`` (écriture approuvée),
résultat mesuré dans ``production.vision_result``. Aucun OpenCV
n'est présent dans l'environnement et aucun modèle IA n'est
provisionné : algorithmes classiques stdlib réels sur frames
décodées par ffmpeg (rgb24), jamais de simulation.

- 624 detect_faces : segmentation couleur de peau + géométrie +
  yeux sombres dans la moitié haute. Heuristique bornée, pas un
  modèle : faux positifs/négatifs possibles, peaux/éclairages
  réels non validés.
- 627 detect_objects : composantes connexes contrastées vs fond
  estimé aux bords, boîtes + couleur dominante, label
  ``objet_non_classe`` (aucune classe sémantique prétendue).
- 629 detect_actions : trajectoire du plus grand sujet mobile,
  vocabulaire fermé (immobile, translation_*, approche,
  eloignement, va_et_vient), pas de reconnaissance d'action
  humaine sémantique.
- 640 background_remove : flood-fill du fond depuis les bords
  (tolérance couleur) -> PNG alpha (image) / WebM alpha (vidéo).
  Borné aux fonds unis/contrastés, pas de segmentation IA.
- 641 rotoscope : même masque alpha par frame + boîtes,
  centroïdes et polygones éditables par frame, WebM alpha.
- 642 object_remove : inpainting classique par interpolation
  des bords de la boîte fournie, pas de remplissage génératif.
- 644 background_replace : détourage 640 + composite sur couleur
  ou asset de fond du projet.
- 625 people_recognize / 626 emotion_detect : aucun modèle réel
  provisionné, refus typés ``engine_unavailable`` avant
  approbation, ``matrix_promotable=false``, jamais simulés.

Bornes : analyse <= 640 px de large, sortie <= 1280 px de large,
<= 120 frames vidéo, fichiers confinés au bundle, aucun réseau,
aucun chemin libre.

Gate uniformité du fond (audit vision, 2026-12-28) : les kinds
qui supposent un fond uni/contrasté (627, 629, 640, 641, 644)
mesurent les pixels de bord vs la couleur de fond médiane.
>= 85 % des bords dans la tolérance : fond uni, aucun
avertissement. 55-85 % : résultat produit avec avertissement
mesuré ``background_non_uniform`` et ``matrix_promotable=false``
pour cette exécution. < 55 % : refus typé
``background_non_uniform`` mesuré, aucune sortie écrite. La
mesure est toujours rendue dans
``measurements.background_uniformity`` (vidéo : médiane des
frames + min/moyenne/frames non unies). Parité inchangée :
aucune promotion ajoutée ni retirée.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ["VisionError", "normalize_vision", "execute_vision",
           "KINDS"]

KINDS = {
    "detect_faces": 624, "people_recognize": 625,
    "emotion_detect": 626, "detect_objects": 627,
    "detect_actions": 629, "background_remove": 640,
    "rotoscope": 641, "object_remove": 642,
    "background_replace": 644,
}
_REFUSED = {"people_recognize", "emotion_detect"}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_KEYS = {"kind", "asset_id", "background_asset_id",
         "background_color", "tolerance", "min_area_ratio", "box",
         "at_ms", "max_frames"}
_LIMITS = {
    "detect_faces": "heuristique locale peau+yeux, aucun modèle ; "
                    "faux positifs/négatifs possibles, non validé "
                    "sur visages réels ni tablette",
    "detect_objects": "composantes contrastées vs fond, aucune "
                      "classe sémantique ; fond uni/contrasté",
    "detect_actions": "vocabulaire fermé sur trajectoire du sujet "
                      "mobile, pas d'action humaine sémantique",
    "background_remove": "flood-fill fond uni/contrasté depuis "
                         "les bords, pas de segmentation IA",
    "rotoscope": "masque alpha classique par frame, fond "
                 "uni/contrasté, pas de segmentation IA vidéo",
    "object_remove": "inpainting classique par interpolation des "
                     "bords, pas de remplissage génératif",
    "background_replace": "détourage classique + composite, fond "
                          "source uni/contrasté requis",
}


class VisionError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> VisionError:
    return VisionError("invalid_argument", message)


def _num(value, name, lo, hi, default=None, integer=False):
    if value is None:
        if default is None:
            raise _bad(f"vision_execute.{name} requis.")
        value = default
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not lo <= value <= hi:
        raise _bad(f"vision_execute.{name} : nombre de "
                   f"{lo} à {hi} attendu.")
    return int(value) if integer else float(value)


def normalize_vision(value, *, asset_ids) -> dict:
    """Valide le spec (schéma fermé) ; rien n'est écrit ici.

    625/626 sont refusés typés ici, avant toute approbation :
    aucun modèle réel de reconnaissance de personnes ou
    d'émotions n'est provisionné, jamais simulé.
    """
    if not isinstance(value, dict) or not value:
        raise _bad("production.vision_execute : objet attendu.")
    kind = value.get("kind")
    if kind not in KINDS:
        raise _bad("vision_execute.kind : "
                   + "|".join(sorted(KINDS)) + " attendu.")
    unknown = sorted(set(value) - _KEYS)
    if unknown:
        raise _bad("vision_execute : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    if kind in _REFUSED:
        raise VisionError(
            "engine_unavailable",
            f"{KINDS[kind]} {kind} : aucun modèle réel "
            "provisionné (reconnaissance de personnes/émotions "
            "exige un modèle local licence-vérifiée + consentement "
            "et revue vie privée) ; refusé, jamais simulé, "
            "matrix_promotable=false.")
    asset_id = value.get("asset_id")
    if not isinstance(asset_id, str) or not _ID_RE.match(asset_id) \
            or asset_id not in asset_ids:
        raise _bad("vision_execute.asset_id : asset du projet "
                   "attendu.")
    out: dict[str, Any] = {"kind": kind, "id_matrice": KINDS[kind],
                           "asset_id": asset_id}
    out["tolerance"] = _num(value.get("tolerance"), "tolerance",
                            1, 128, 40, integer=True)
    out["min_area_ratio"] = _num(
        value.get("min_area_ratio"), "min_area_ratio",
        0.0001, 0.25, 0.002)
    out["at_ms"] = _num(value.get("at_ms"), "at_ms", 0, 600_000,
                        0, integer=True)
    out["max_frames"] = _num(value.get("max_frames"), "max_frames",
                             2, 120, 60, integer=True)
    if kind == "object_remove":
        box = value.get("box")
        if not isinstance(box, dict) \
                or set(box) != {"x", "y", "w", "h"}:
            raise _bad("object_remove.box {x,y,w,h} normalisé "
                       "0..1 requis.")
        clean_box = {k: _num(box.get(k), f"box.{k}", 0, 1)
                     for k in ("x", "y", "w", "h")}
        if clean_box["w"] <= 0 or clean_box["h"] <= 0 \
                or clean_box["x"] + clean_box["w"] > 1 \
                or clean_box["y"] + clean_box["h"] > 1:
            raise _bad("object_remove.box : boîte hors image.")
        out["box"] = clean_box
    elif value.get("box") is not None:
        raise _bad("vision_execute.box : réservé à object_remove.")
    if kind == "background_replace":
        bg_asset = value.get("background_asset_id")
        bg_color = value.get("background_color")
        if bool(bg_asset) == bool(bg_color):
            raise _bad("background_replace : exactement un de "
                       "background_asset_id / background_color "
                       "requis.")
        if bg_asset:
            if not isinstance(bg_asset, str) \
                    or not _ID_RE.match(bg_asset) \
                    or bg_asset not in asset_ids:
                raise _bad("background_asset_id : asset du projet "
                           "attendu.")
            out["background_asset_id"] = bg_asset
        else:
            if not isinstance(bg_color, str) \
                    or not _COLOR_RE.match(bg_color):
                raise _bad("background_color : #RRGGBB attendu.")
            out["background_color"] = bg_color.upper()
    elif value.get("background_asset_id") is not None \
            or value.get("background_color") is not None:
        raise _bad("vision_execute.background_* : réservé à "
                   "background_replace.")
    return out


# ---------------------------------------------------------------------------
# Décodage / encodage ffmpeg confiné
# ---------------------------------------------------------------------------

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe or not shutil.which("ffprobe"):
        raise VisionError(
            "engine_failed", "ffmpeg/ffprobe introuvable : vision "
            "locale non exécutée, rien simulé.")
    return exe


def _probe(path: Path) -> dict:
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)], capture_output=True, text=True)
    if raw.returncode != 0:
        raise VisionError("engine_failed",
                          "ffprobe a échoué sur le média vision.")
    data = json.loads(raw.stdout)
    video = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "video"), None)
    if not video or not video.get("width"):
        raise VisionError("invalid_argument",
                          "Asset sans image/vidéo mesurable.")
    fps = 0.0
    if "/" in str(video.get("avg_frame_rate", "")):
        num, den = video["avg_frame_rate"].split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    return {"width": int(video["width"]),
            "height": int(video["height"]),
            "fps": round(fps, 3),
            "codec": video.get("codec_name"),
            "pix_fmt": video.get("pix_fmt"),
            "duration_s": round(float(
                data.get("format", {}).get("duration") or 0), 3)}


def _scaled_dims(w: int, h: int, max_w: int) -> tuple[int, int]:
    if w <= max_w:
        return w, h
    nw = max_w
    nh = max(2, round(h * nw / w))
    return nw, nh - nh % 2


def _frame(path: Path, at_s: float, max_w: int):
    """(w, h, bytes rgb24) d'une frame décodée et bornée."""
    probe = _probe(path)
    w, h = _scaled_dims(probe["width"], probe["height"], max_w)
    raw = subprocess.run(
        [_ffmpeg(), "-v", "error", "-ss", str(at_s), "-i", str(path),
         "-frames:v", "1", "-vf", f"scale={w}:{h}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True)
    if raw.returncode != 0 or len(raw.stdout) < w * h * 3:
        raise VisionError("engine_failed",
                          "Décodage de frame vision échoué.")
    return w, h, raw.stdout[:w * h * 3], probe


def _frames(path: Path, max_w: int, max_frames: int):
    """Liste de frames rgb24 bornées + probe (vidéo)."""
    probe = _probe(path)
    w, h = _scaled_dims(probe["width"], probe["height"], max_w)
    raw = subprocess.run(
        [_ffmpeg(), "-v", "error", "-i", str(path),
         "-vf", f"scale={w}:{h}", "-frames:v", str(max_frames),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True)
    size = w * h * 3
    frames = [raw.stdout[i:i + size]
              for i in range(0, len(raw.stdout) - size + 1, size)]
    if raw.returncode != 0 or not frames:
        raise VisionError("engine_failed",
                          "Décodage vidéo vision échoué.")
    return w, h, frames, probe


def _encode_image(w, h, px: bytes, fmt: str, dst: Path) -> None:
    raw = subprocess.run(
        [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo",
         "-pix_fmt", fmt, "-s", f"{w}x{h}", "-i", "-",
         "-frames:v", "1", str(dst)],
        input=px, capture_output=True)
    if raw.returncode != 0 or not dst.is_file():
        raise VisionError("engine_failed",
                          "Encodage image vision échoué : "
                          + raw.stderr.decode("utf-8", "replace")
                          [-300:])


def _encode_video(w, h, frames, fmt: str, fps: float,
                  dst: Path) -> None:
    args = [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo",
            "-pix_fmt", fmt, "-s", f"{w}x{h}", "-r",
            str(fps or 10), "-i", "-"]
    if dst.suffix == ".webm":
        args += ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                 "-auto-alt-ref", "0", "-b:v", "0", "-crf", "30",
                 "-deadline", "realtime", "-cpu-used", "8"]
    else:
        args += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    args.append(str(dst))
    raw = subprocess.run(args, input=b"".join(frames),
                         capture_output=True)
    if raw.returncode != 0 or not dst.is_file():
        raise VisionError("engine_failed",
                          "Encodage vidéo vision échoué : "
                          + raw.stderr.decode("utf-8", "replace")
                          [-300:])


def _asset(bundle_root: Path, doc: Mapping, asset_id: str):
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
            return asset, resolved
    raise _bad(f"Asset {asset_id} : fichier confiné introuvable "
               "(symlink refusé).")


# ---------------------------------------------------------------------------
# Algorithmes classiques stdlib (frames rgb24)
# ---------------------------------------------------------------------------

def _bg_color(w, h, px: bytes) -> tuple[int, int, int]:
    """Couleur de fond estimée : médiane des pixels de bord."""
    samples = [[], [], []]
    step = max(1, w // 64)
    coords = [(x, 0) for x in range(0, w, step)] \
        + [(x, h - 1) for x in range(0, w, step)] \
        + [(0, y) for y in range(0, h, step)] \
        + [(w - 1, y) for y in range(0, h, step)]
    for x, y in coords:
        i = (y * w + x) * 3
        for c in range(3):
            samples[c].append(px[i + c])
    out = []
    for c in range(3):
        vals = sorted(samples[c])
        out.append(vals[len(vals) // 2])
    return tuple(out)  # type: ignore[return-value]


# Gate uniformité du fond (kinds 627/629/640/641/644) : seuils
# sur la part des pixels de bord dans la tolérance autour de la
# couleur de fond médiane.
_BG_UNIFORM_RATIO = 0.85
_BG_REFUSE_RATIO = 0.55


def _background_uniformity(w, h, px: bytes,
                           tolerance: int) -> dict:
    """Mesure d'uniformité du fond sur les pixels de bord."""
    bg = _bg_color(w, h, px)
    step = max(1, w // 64)
    coords = [(x, 0) for x in range(0, w, step)] \
        + [(x, h - 1) for x in range(0, w, step)] \
        + [(0, y) for y in range(0, h, step)] \
        + [(w - 1, y) for y in range(0, h, step)]
    deviations = []
    for x, y in coords:
        i = (y * w + x) * 3
        deviations.append(max(abs(px[i] - bg[0]),
                              abs(px[i + 1] - bg[1]),
                              abs(px[i + 2] - bg[2])))
    deviations.sort()
    within = sum(1 for d in deviations if d <= tolerance)
    p90 = deviations[min(len(deviations) - 1,
                         int(0.9 * len(deviations)))]
    return {
        "background_color": list(bg),
        "border_samples": len(deviations),
        "border_uniform_ratio": round(
            within / max(1, len(deviations)), 4),
        "border_p90_deviation": p90,
        "border_max_deviation": deviations[-1],
        "tolerance": tolerance,
    }


def _gate_background(kind: str, measures: list[dict]):
    """(mesure agrégée, avertissements) ou refus typé mesuré.

    Vidéo : décision sur la médiane des frames (un sujet qui
    touche un bord une frame ne bloque pas tout), min/moyenne et
    nombre de frames non unies rendus dans la mesure.
    """
    ratios = sorted(m["border_uniform_ratio"] for m in measures)
    median = ratios[len(ratios) // 2]
    p90s = sorted(m["border_p90_deviation"] for m in measures)
    aggregate = {
        "uniform": median >= _BG_UNIFORM_RATIO,
        "border_uniform_ratio": median,
        "border_uniform_ratio_min": ratios[0],
        "border_uniform_ratio_mean": round(
            sum(ratios) / len(ratios), 4),
        "border_p90_deviation": p90s[len(p90s) // 2],
        "border_max_deviation": max(
            m["border_max_deviation"] for m in measures),
        "background_color": measures[0]["background_color"],
        "border_samples": measures[0]["border_samples"],
        "tolerance": measures[0]["tolerance"],
        "threshold_uniform_ratio": _BG_UNIFORM_RATIO,
        "threshold_refuse_ratio": _BG_REFUSE_RATIO,
        "frames_measured": len(measures),
        "frames_non_uniform": sum(
            1 for r in ratios if r < _BG_UNIFORM_RATIO),
    }
    pct = f"{median * 100:.1f} %"
    if median < _BG_REFUSE_RATIO:
        raise VisionError(
            "background_non_uniform",
            f"{KINDS[kind]} {kind} : fond non uni mesuré, "
            f"{pct} des pixels de bord dans la tolérance "
            f"{aggregate['tolerance']} autour du fond médian "
            f"{aggregate['background_color']} (seuil de refus "
            f"{_BG_REFUSE_RATIO * 100:.0f} %, écart p90 "
            f"{aggregate['border_p90_deviation']}) ; fond "
            "uni/contrasté requis, aucune sortie écrite, "
            "matrix_promotable=false pour cette entrée.")
    warnings = []
    if median < _BG_UNIFORM_RATIO:
        warnings.append({
            "code": "background_non_uniform",
            "message_fr": (
                f"Fond partiellement non uni mesuré : {pct} des "
                f"pixels de bord dans la tolérance "
                f"{aggregate['tolerance']} (seuil fond uni "
                f"{_BG_UNIFORM_RATIO * 100:.0f} %, écart p90 "
                f"{aggregate['border_p90_deviation']}) ; résultat "
                "produit mais dégradé possible, "
                "matrix_promotable=false pour cette exécution."),
            "measured": aggregate,
        })
    return aggregate, warnings


def _fg_mask(w, h, px: bytes, bg, tolerance: int) -> bytearray:
    mask = bytearray(w * h)
    br, bgc, bb = bg
    for p in range(w * h):
        i = p * 3
        if max(abs(px[i] - br), abs(px[i + 1] - bgc),
               abs(px[i + 2] - bb)) > tolerance:
            mask[p] = 1
    return mask


def _components(w, h, mask: bytearray,
                px: Optional[bytes] = None) -> list[dict]:
    """Composantes connexes 4-voisins d'un masque binaire."""
    seen = bytearray(w * h)
    comps = []
    for start in range(w * h):
        if not mask[start] or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        area = sx = sy = 0
        x0 = x1 = start % w
        y0 = y1 = start // w
        sums = [0, 0, 0]
        while stack:
            p = stack.pop()
            x, y = p % w, p // w
            area += 1
            sx += x
            sy += y
            x0, x1 = min(x0, x), max(x1, x)
            y0, y1 = min(y0, y), max(y1, y)
            if px is not None:
                i = p * 3
                for c in range(3):
                    sums[c] += px[i + c]
            for q in (p - 1 if x else -1, p + 1 if x < w - 1 else -1,
                      p - w if y else -1,
                      p + w if y < h - 1 else -1):
                if q >= 0 and mask[q] and not seen[q]:
                    seen[q] = 1
                    stack.append(q)
        comps.append({
            "area": area,
            "box": {"x": x0, "y": y0, "w": x1 - x0 + 1,
                    "h": y1 - y0 + 1},
            "centroid": {"x": round(sx / area, 2),
                         "y": round(sy / area, 2)},
            "mean_color": [round(s / area, 1) for s in sums]
            if px is not None else None,
        })
    return sorted(comps, key=lambda c: -c["area"])


def _alpha_from_bg(w, h, px: bytes, tolerance: int):
    """Alpha flood-fill : fond connecté aux bords et proche de la
    couleur de fond estimée = transparent, reste opaque."""
    bg = _bg_color(w, h, px)
    candidate = bytearray(w * h)
    br, bgc, bb = bg
    for p in range(w * h):
        i = p * 3
        if max(abs(px[i] - br), abs(px[i + 1] - bgc),
               abs(px[i + 2] - bb)) <= tolerance:
            candidate[p] = 1
    background = bytearray(w * h)
    stack = []
    for x in range(w):
        stack += [x, (h - 1) * w + x]
    for y in range(h):
        stack += [y * w, y * w + w - 1]
    while stack:
        p = stack.pop()
        if background[p] or not candidate[p]:
            continue
        background[p] = 1
        x, y = p % w, p // w
        if x:
            stack.append(p - 1)
        if x < w - 1:
            stack.append(p + 1)
        if y:
            stack.append(p - w)
        if y < h - 1:
            stack.append(p + w)
    alpha = bytearray(0 if background[p] else 255
                      for p in range(w * h))
    return alpha, bg


def _alpha_stats(w, h, alpha: bytearray) -> dict:
    opaque = [p for p in range(w * h) if alpha[p]]
    if not opaque:
        return {"opaque_ratio": 0.0, "subject_box": None,
                "centroid": None}
    xs = [p % w for p in opaque]
    ys = [p // w for p in opaque]
    return {
        "opaque_ratio": round(len(opaque) / (w * h), 4),
        "subject_box": {"x": min(xs), "y": min(ys),
                        "w": max(xs) - min(xs) + 1,
                        "h": max(ys) - min(ys) + 1},
        "centroid": {"x": round(sum(xs) / len(xs), 2),
                     "y": round(sum(ys) / len(ys), 2)},
    }


def _rgba(w, h, px: bytes, alpha: bytearray) -> bytes:
    out = bytearray(w * h * 4)
    for p in range(w * h):
        out[p * 4:p * 4 + 3] = px[p * 3:p * 3 + 3]
        out[p * 4 + 3] = alpha[p]
    return bytes(out)


def _annotate(w, h, px: bytes, boxes, color=(0, 255, 0)) -> bytes:
    out = bytearray(px)
    for box in boxes:
        x0, y0 = max(0, box["x"]), max(0, box["y"])
        x1 = min(w - 1, box["x"] + box["w"] - 1)
        y1 = min(h - 1, box["y"] + box["h"] - 1)
        for t in range(3):
            for x in range(x0, x1 + 1):
                for y in (y0 + t, y1 - t):
                    if 0 <= y < h:
                        i = (y * w + x) * 3
                        out[i:i + 3] = bytes(color)
            for y in range(y0, y1 + 1):
                for x in (x0 + t, x1 - t):
                    if 0 <= x < w:
                        i = (y * w + x) * 3
                        out[i:i + 3] = bytes(color)
    return bytes(out)


def _skin_mask(w, h, px: bytes) -> bytearray:
    mask = bytearray(w * h)
    for p in range(w * h):
        i = p * 3
        r, g, b = px[i], px[i + 1], px[i + 2]
        if r > 95 and g > 40 and b > 20 and r > g and r > b \
                and max(r, g, b) - min(r, g, b) > 15 \
                and abs(r - g) > 15:
            mask[p] = 1
    return mask


def _dark_mask(w, h, px: bytes) -> bytearray:
    mask = bytearray(w * h)
    for p in range(w * h):
        i = p * 3
        if (px[i] * 299 + px[i + 1] * 587
                + px[i + 2] * 114) // 1000 < 60:
            mask[p] = 1
    return mask


def _detect_faces(w, h, px: bytes, min_ratio: float) -> list[dict]:
    faces = []
    dark = _components(w, h, _dark_mask(w, h, px))
    for comp in _components(w, h, _skin_mask(w, h, px), px):
        box = comp["box"]
        ratio = comp["area"] / (w * h)
        aspect = box["w"] / max(1, box["h"])
        fill = comp["area"] / max(1, box["w"] * box["h"])
        if ratio < max(min_ratio, 0.005) or not 0.45 <= aspect <= 1.7 \
                or fill < 0.4:
            continue
        eyes = 0
        for d in dark:
            cx, cy = d["centroid"]["x"], d["centroid"]["y"]
            if box["x"] <= cx <= box["x"] + box["w"] \
                    and box["y"] + 0.15 * box["h"] <= cy \
                    <= box["y"] + 0.6 * box["h"] \
                    and max(6, comp["area"] * 0.002) <= d["area"] \
                    <= comp["area"] * 0.08:
                eyes += 1
        if eyes < 1:
            continue
        confidence = min(0.95, 0.45 + 0.15 * min(eyes, 2)
                         + 0.2 * fill)
        faces.append({
            "label": "visage_candidat_heuristique",
            "box": box, "centroid": comp["centroid"],
            "area_ratio": round(ratio, 4), "eyes": eyes,
            "confidence": round(confidence, 3),
            "mean_color": comp["mean_color"]})
    return faces[:20]


def _detect_objects(w, h, px: bytes, tolerance: int,
                    min_ratio: float) -> tuple[list[dict], list]:
    bg = _bg_color(w, h, px)
    objects = []
    for comp in _components(w, h, _fg_mask(w, h, px, bg, tolerance),
                            px):
        ratio = comp["area"] / (w * h)
        if ratio < min_ratio:
            continue
        box = comp["box"]
        objects.append({
            "label": "objet_non_classe", "box": box,
            "centroid": comp["centroid"],
            "area_ratio": round(ratio, 4),
            "fill_ratio": round(
                comp["area"] / max(1, box["w"] * box["h"]), 3),
            "mean_color": comp["mean_color"]})
    return objects[:50], list(bg)


def _polygon(w, h, alpha: bytearray) -> list[dict]:
    """Polygone éditable approché du masque (min/max x par ligne
    échantillonnée)."""
    left, right = [], []
    step = max(1, h // 12)
    for y in range(0, h, step):
        xs = [x for x in range(w) if alpha[y * w + x]]
        if xs:
            left.append({"x": min(xs), "y": y})
            right.append({"x": max(xs), "y": y})
    return left + right[::-1]


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def execute_vision(bundle_root: Path, doc: Mapping,
                   spec: Mapping) -> dict:
    kind = spec["kind"]
    _ffmpeg()
    asset, src = _asset(bundle_root, doc, spec["asset_id"])
    is_video = asset.get("kind") == "video"
    out_dir = bundle_root / "media" / "vision"
    if out_dir.is_symlink():
        raise _bad("media/vision est un symlink : refusé.")
    out_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(json.dumps(
        spec, sort_keys=True).encode()).hexdigest()[:12]
    ext = "png"
    if kind == "rotoscope" or (is_video and kind in (
            "background_remove", "background_replace")):
        ext = "webm" if kind != "background_replace" else "mp4"
    rel = f"media/vision/{kind}-{digest}.{ext}"
    dst = bundle_root / rel
    tmp = out_dir / f".tmp-{kind}-{digest}.{ext}"
    tol = spec["tolerance"]
    detections: Optional[list] = None
    masks: Optional[list] = None
    measurements: dict[str, Any] = {}
    uniformity: Optional[dict] = None
    warnings: list = []

    if kind in ("detect_faces", "detect_objects"):
        w, h, px, _ = _frame(src, spec["at_ms"] / 1000, 640)
        if kind == "detect_faces":
            detections = _detect_faces(
                w, h, px, spec["min_area_ratio"])
            measurements = {"faces": len(detections),
                            "analysis_width": w,
                            "analysis_height": h,
                            "at_ms": spec["at_ms"]}
        else:
            uniformity, warnings = _gate_background(
                kind, [_background_uniformity(w, h, px, tol)])
            detections, bg = _detect_objects(
                w, h, px, tol, spec["min_area_ratio"])
            measurements = {"objects": len(detections),
                            "background_color": bg,
                            "analysis_width": w,
                            "analysis_height": h,
                            "at_ms": spec["at_ms"]}
        _encode_image(w, h, _annotate(
            w, h, px, [d["box"] for d in detections]),
            "rgb24", tmp)

    elif kind == "detect_actions":
        w, h, frames, probe = _frames(src, 320, spec["max_frames"])
        uniformity, warnings = _gate_background(
            kind, [_background_uniformity(w, h, px, tol)
                   for px in frames])
        series = []
        for index, px in enumerate(frames):
            bg = _bg_color(w, h, px)
            comps = [c for c in _components(
                w, h, _fg_mask(w, h, px, bg, tol))
                if c["area"] / (w * h) >= spec["min_area_ratio"]]
            if comps:
                top = comps[0]
                series.append({
                    "frame": index,
                    "centroid": top["centroid"],
                    "area_ratio": round(top["area"] / (w * h), 4),
                    "box": top["box"]})
        if len(series) < 2:
            raise VisionError(
                "engine_failed",
                "629 : sujet mobile introuvable sur au moins "
                "2 frames (fond contrasté requis).")
        first, last = series[0], series[-1]
        dx = last["centroid"]["x"] - first["centroid"]["x"]
        dy = last["centroid"]["y"] - first["centroid"]["y"]
        displacement = round(math.hypot(dx, dy), 2)
        area_ratio = (last["area_ratio"]
                      / max(1e-9, first["area_ratio"]))
        signs = []
        for a, b in zip(series, series[1:]):
            step_dx = b["centroid"]["x"] - a["centroid"]["x"]
            if abs(step_dx) > 2:
                signs.append(1 if step_dx > 0 else -1)
        reversals = sum(1 for a, b in zip(signs, signs[1:])
                        if a != b)
        if displacement < max(4, 0.02 * w) \
                and 0.8 <= area_ratio <= 1.25:
            action = "immobile"
        elif reversals >= 2:
            action = "va_et_vient"
        elif area_ratio > 1.4:
            action = "approche"
        elif area_ratio < 0.71:
            action = "eloignement"
        elif abs(dx) >= abs(dy):
            action = "translation_droite" if dx > 0 \
                else "translation_gauche"
        else:
            action = "translation_bas" if dy > 0 \
                else "translation_haut"
        fps = probe["fps"] or 10
        measurements = {
            "action": action,
            "vocabulaire": ["immobile", "translation_droite",
                            "translation_gauche", "translation_haut",
                            "translation_bas", "approche",
                            "eloignement", "va_et_vient"],
            "frames_analyzed": len(series),
            "centroid_first": first["centroid"],
            "centroid_last": last["centroid"],
            "displacement_px": displacement,
            "area_ratio_first": first["area_ratio"],
            "area_ratio_last": last["area_ratio"],
            "speed_px_per_s": round(
                displacement / max(0.1, len(series) / fps), 2),
            "analysis_width": w, "analysis_height": h,
            "trajectory": series[::max(1, len(series) // 20)],
        }
        _encode_image(w, h, _annotate(
            w, h, frames[-1], [last["box"]]), "rgb24", tmp)

    elif kind in ("background_remove", "rotoscope",
                  "background_replace"):
        bg_px = None
        bg_color = None
        if kind == "background_replace" \
                and spec.get("background_color"):
            raw_color = spec["background_color"]
            bg_color = tuple(int(raw_color[i:i + 2], 16)
                             for i in (1, 3, 5))
        if is_video or kind == "rotoscope":
            w, h, frames, probe = _frames(
                src, 640, spec["max_frames"])
            uniformity, warnings = _gate_background(
                kind, [_background_uniformity(w, h, px, tol)
                       for px in frames])
            if kind == "background_replace" \
                    and spec.get("background_asset_id"):
                _, bg_src = _asset(bundle_root, doc,
                                   spec["background_asset_id"])
                bw, bh, bg_px, _ = _frame(bg_src, 0, 640)
                if (bw, bh) != (w, h):
                    # Redimensionne le fond à la taille du sujet.
                    raw = subprocess.run(
                        [_ffmpeg(), "-v", "error", "-i", str(bg_src),
                         "-frames:v", "1", "-vf", f"scale={w}:{h}",
                         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                        capture_output=True)
                    bg_px = raw.stdout[:w * h * 3]
            out_frames = []
            masks = []
            ratios = []
            fps = probe["fps"] or 10
            for index, px in enumerate(frames):
                alpha, bg = _alpha_from_bg(w, h, px, tol)
                stats = _alpha_stats(w, h, alpha)
                ratios.append(stats["opaque_ratio"])
                if kind == "rotoscope":
                    masks.append({
                        "frame": index,
                        "t_ms": round(index * 1000 / fps),
                        "box": stats["subject_box"],
                        "centroid": stats["centroid"],
                        "area_ratio": stats["opaque_ratio"],
                        "polygon": _polygon(w, h, alpha)})
                if kind == "background_replace":
                    out = bytearray(px)
                    for p in range(w * h):
                        if not alpha[p]:
                            i = p * 3
                            out[i:i + 3] = bytes(
                                bg_px[i:i + 3] if bg_px
                                else bg_color)
                    out_frames.append(bytes(out))
                else:
                    out_frames.append(_rgba(w, h, px, alpha))
            fmt = "rgb24" if kind == "background_replace" else "rgba"
            _encode_video(w, h, out_frames, fmt, fps, tmp)
            measurements = {
                "frames": len(frames),
                "opaque_ratio": round(
                    sum(ratios) / max(1, len(ratios)), 4),
                "subject_ratio": round(
                    sum(ratios) / max(1, len(ratios)), 4),
                "background_color_source": list(bg),
                "alpha_channel": "webm_vp9_side_data "
                                 "(alpha_mode=1, décodeur "
                                 "libvpx-vp9 requis pour le relire)"
                                 if ext == "webm" else None,
                "width": w, "height": h}
            if masks:
                measurements["centroid_first"] = \
                    masks[0]["centroid"]
                measurements["centroid_last"] = masks[-1]["centroid"]
        else:
            w, h, px, _ = _frame(src, spec["at_ms"] / 1000, 1280)
            uniformity, warnings = _gate_background(
                kind, [_background_uniformity(w, h, px, tol)])
            alpha, bg = _alpha_from_bg(w, h, px, tol)
            stats = _alpha_stats(w, h, alpha)
            if kind == "background_replace":
                if spec.get("background_asset_id"):
                    _, bg_src = _asset(
                        bundle_root, doc,
                        spec["background_asset_id"])
                    raw = subprocess.run(
                        [_ffmpeg(), "-v", "error", "-ss", "0",
                         "-i", str(bg_src), "-frames:v", "1",
                         "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                         "-pix_fmt", "rgb24", "-"],
                        capture_output=True)
                    if len(raw.stdout) < w * h * 3:
                        raise VisionError(
                            "engine_failed",
                            "Décodage du fond de remplacement "
                            "échoué.")
                    bg_px = raw.stdout[:w * h * 3]
                out = bytearray(px)
                for p in range(w * h):
                    if not alpha[p]:
                        i = p * 3
                        out[i:i + 3] = bytes(
                            bg_px[i:i + 3] if bg_px else bg_color)
                _encode_image(w, h, bytes(out), "rgb24", tmp)
            else:
                _encode_image(w, h, _rgba(w, h, px, alpha),
                              "rgba", tmp)
            measurements = {
                **stats,
                "subject_ratio": stats["opaque_ratio"],
                "background_color_source": list(bg),
                "width": w, "height": h}

    elif kind == "object_remove":
        w, h, px, _ = _frame(src, spec["at_ms"] / 1000, 1280)
        box = spec["box"]
        x0 = min(w - 1, int(box["x"] * w))
        y0 = min(h - 1, int(box["y"] * h))
        x1 = max(x0, min(w - 1, int((box["x"] + box["w"]) * w) - 1))
        y1 = max(y0, min(h - 1, int((box["y"] + box["h"]) * h) - 1))
        out = bytearray(px)

        def _mean_inside(data: bytes) -> list:
            sums = [0, 0, 0]
            count = 0
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    i = (y * w + x) * 3
                    for c in range(3):
                        sums[c] += data[i + c]
                    count += 1
            return [round(s / max(1, count), 1) for s in sums]

        before = _mean_inside(px)
        # Inpainting classique : interpolation horizontale et
        # verticale depuis les bords de la boîte, moyennées.
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                i = (y * w + x) * 3
                tx = (x - x0 + 1) / (x1 - x0 + 2)
                ty = (y - y0 + 1) / (y1 - y0 + 2)
                for c in range(3):
                    left = px[(y * w + max(0, x0 - 1)) * 3 + c]
                    right = px[(y * w + min(w - 1, x1 + 1)) * 3 + c]
                    top = px[(max(0, y0 - 1) * w + x) * 3 + c]
                    bottom = px[(min(h - 1, y1 + 1) * w + x) * 3 + c]
                    horiz = left * (1 - tx) + right * tx
                    vert = top * (1 - ty) + bottom * ty
                    out[i + c] = int((horiz + vert) / 2)
        after = _mean_inside(bytes(out))
        _encode_image(w, h, bytes(out), "rgb24", tmp)
        measurements = {
            "box_px": {"x": x0, "y": y0, "w": x1 - x0 + 1,
                       "h": y1 - y0 + 1},
            "mean_rgb_before": before, "mean_rgb_after": after,
            "red_mean_before": before[0],
            "red_mean_after": after[0],
            "blue_mean_after": after[2],
            "width": w, "height": h}

    else:  # pragma: no cover - kinds fermés par normalize
        raise _bad(f"kind vision non exécutable : {kind}")

    if uniformity is not None:
        measurements["background_uniformity"] = uniformity
    tmp.replace(dst)
    result: dict[str, Any] = {
        "kind": kind, "id_matrice": KINDS[kind],
        # Avertissement fond non uni = exécution non promouvable.
        "matrix_promotable": not warnings,
        "warnings": warnings,
        "engine": "local_classique_stdlib_ffmpeg",
        "model_used": False, "opencv_used": False,
        "output_file": rel,
        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "probe": _probe(dst),
        "measurements": measurements,
        "limits_fr": _LIMITS[kind],
    }
    if detections is not None:
        result["detections"] = detections
    if masks is not None:
        result["masks"] = masks
    return result
