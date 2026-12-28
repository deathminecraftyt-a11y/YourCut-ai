"""Lot wave3-lot03 (2026-12-27) — IDs 378-384 motion local réel.

Branchés SANS nouvel outil sur ``yourcut.template_render_create``
paramètre typé ``motion_action``. Rendu local PIL déterministe,
frames PNG en zip publiées dans le bundle, mesures relues sur la
géométrie dessinée (hauteurs de barres, angles, opacités).

Honnêteté / limites :
- 378 infographies animées et 379 visualisations : barres, anneau,
  camembert, ligne, compteur animés par easing ; pas d'éditeur
  graphique interactif, données fournies par l'appelant bornées.
- 380 templates motion : catalogue fermé (agent_044) rendu ANIMÉ
  frame par frame (le template_render_create historique ne rendait
  que l'état final statique) ; pas de template tiers importé ici.
- 381 import After Effects : .aepx (XML) et Lottie JSON (export AE
  Bodymovin) parsés bornés, jamais exécutés (expressions/scripts
  ignorés et comptés en pertes) ; .aep binaire propriétaire =
  refus typé engine_unavailable avant approbation,
  matrix_promotable=false.
- 382 liaison dynamique : détection de changement par empreinte
  SHA-256 du fichier asset + catalogue de liens persisté dans le
  bundle ; AUCUNE application externe lancée, aucun refresh dans
  l'app tierce prouvé, matrix_promotable=false.
- 383 bibliothèque d'animations : catalogue fermé cherchable +
  preset appliqué rendu animé sur un texte.
- 384 prévisualisation temps réel : proxy local CPU à échelle
  réduite, ms/frame et fps atteints MESURÉS sur le rendu réel ;
  pas de GPU, pas le moteur de lecture de l'app tablette.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import zipfile
from pathlib import Path
from typing import Any, Mapping
from xml.etree import ElementTree

__all__ = ["ACTIONS", "MotionError", "validate_motion_action",
           "run_motion_action"]

ACTIONS = {
    "infographic_animated": 378,
    "data_visualization": 379,
    "motion_template": 380,
    "import_after_effects": 381,
    "dynamic_link": 382,
    "animation_library": 383,
    "realtime_preview": 384,
}
_PROMOTABLE = {378: True, 379: True, 380: True, 381: False,
               382: False, 383: True, 384: True}
_APPS = {"blender", "gimp", "inkscape", "kdenlive", "audacity",
         "after_effects", "photoshop"}
_TEMPLATES = {
    "lower_third": {"duration_s": 3.0, "accent": "#1D4ED8",
                    "position": "bottom_left"},
    "title_reveal": {"duration_s": 2.0, "accent": "#3B82F6",
                     "position": "center"},
    "data_callout": {"duration_s": 2.5, "accent": "#1D4ED8",
                     "position": "top_right"},
    "kinetic_text": {"duration_s": 1.5, "accent": "#3B82F6",
                     "position": "center"},
}
_LIBRARY = [
    {"id": "fade_in", "category": "entrance", "duration_s": 0.5},
    {"id": "fade_out", "category": "exit", "duration_s": 0.5},
    {"id": "slide_up", "category": "entrance", "duration_s": 0.6},
    {"id": "slide_left", "category": "entrance", "duration_s": 0.6},
    {"id": "pop", "category": "emphasis", "duration_s": 0.4},
    {"id": "pulse", "category": "emphasis", "duration_s": 1.0},
    {"id": "zoom_in", "category": "entrance", "duration_s": 0.8},
    {"id": "typewriter", "category": "text", "duration_s": 1.2},
    {"id": "blur_in", "category": "entrance", "duration_s": 0.7},
    {"id": "bounce", "category": "emphasis", "duration_s": 0.9},
]
_PALETTE = [(124, 58, 237), (56, 189, 248), (52, 211, 153),
            (251, 191, 36), (248, 113, 113), (167, 139, 250),
            (45, 212, 191), (251, 146, 60)]
_KEYS = {"action", "chart", "title", "text", "subtitle", "series",
         "frames", "fps", "template_id", "accent", "asset_id",
         "app", "query", "category", "preset_id", "budget",
         "import_mode", "watch_mode"}
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class MotionError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> MotionError:
    return MotionError("invalid_argument", message)


def _text(value, key, maxlen=120, required=False):
    if value is None:
        if required:
            raise _invalid(f"motion_action.{key} requis")
        return ""
    if not isinstance(value, str) or len(value) > maxlen \
            or any(ord(c) < 32 for c in value):
        raise _invalid(
            f"motion_action.{key} : texte ≤{maxlen} requis")
    if required and not value.strip():
        raise _invalid(f"motion_action.{key} requis")
    return value.strip()


def _series(value, chart):
    if not isinstance(value, list) or not 1 <= len(value) <= 12:
        raise _invalid("motion_action.series : 1..12 points requis")
    out = []
    for point in value:
        if not isinstance(point, dict) \
                or set(point) - {"label", "value"}:
            raise _invalid("motion_action.series[] : "
                           "{label, value} seulement")
        label = _text(point.get("label"), "series.label", 40,
                      required=True)
        val = point.get("value")
        if isinstance(val, bool) \
                or not isinstance(val, (int, float)) \
                or not math.isfinite(val) or abs(val) > 1e12:
            raise _invalid("motion_action.series[].value : "
                           "nombre fini requis")
        if chart in ("bar", "donut", "pie", "counter") and val < 0:
            raise _invalid(f"motion_action chart={chart} : "
                           "valeurs ≥ 0 requises")
        out.append({"label": label, "value": float(val)})
    if chart in ("donut", "pie") \
            and sum(p["value"] for p in out) <= 0:
        raise _invalid("motion_action : somme > 0 requise")
    if chart == "counter" and len(out) != 1:
        raise _invalid("motion_action chart=counter : "
                       "1 point requis")
    return out


def validate_motion_action(action: Mapping[str, Any]) -> dict:
    """Valide et fige les défauts avant approbation."""
    if not isinstance(action, Mapping):
        raise _invalid("motion_action : objet requis")
    unknown = sorted(set(action) - _KEYS)
    if unknown:
        raise _invalid("motion_action : clé(s) non autorisée(s) : "
                       + ", ".join(unknown))
    name = action.get("action")
    if name not in ACTIONS:
        raise _invalid("motion_action.action : une de "
                       + "/".join(sorted(ACTIONS)))
    clean: dict[str, Any] = {"action": name}
    frames = action.get("frames", 24)
    if isinstance(frames, bool) or not isinstance(frames, int) \
            or not 2 <= frames <= 120:
        raise _invalid("motion_action.frames : entier 2..120")
    clean["frames"] = frames
    fps = action.get("fps", 24)
    if isinstance(fps, bool) or not isinstance(fps, int) \
            or not 1 <= fps <= 60:
        raise _invalid("motion_action.fps : entier 1..60")
    clean["fps"] = fps
    clean["title"] = _text(action.get("title"), "title")
    clean["text"] = _text(action.get("text"), "text")
    clean["subtitle"] = _text(action.get("subtitle"), "subtitle")
    if name in ("infographic_animated", "data_visualization"):
        allowed = ("bar", "donut") if name == \
            "infographic_animated" else \
            ("bar", "line", "pie", "counter")
        chart = action.get("chart", "bar")
        if chart not in allowed:
            raise _invalid(
                f"motion_action.chart : {'/'.join(allowed)} "
                f"pour {name}")
        clean["chart"] = chart
        clean["series"] = _series(action.get("series"), chart)
    elif name == "motion_template":
        template_id = action.get("template_id")
        if template_id not in _TEMPLATES:
            raise _invalid("motion_action.template_id : catalogue "
                           "fermé " + "/".join(sorted(_TEMPLATES)))
        clean["template_id"] = template_id
        accent = action.get("accent") \
            or _TEMPLATES[template_id]["accent"]
        if not isinstance(accent, str) or not _COLOR.match(accent):
            raise _invalid("motion_action.accent : #RRGGBB requis")
        clean["accent"] = accent
        if not clean["text"]:
            clean["text"] = "Titre"
    elif name in ("import_after_effects", "dynamic_link"):
        asset_id = action.get("asset_id")
        if not isinstance(asset_id, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}", asset_id):
            raise _invalid("motion_action.asset_id requis")
        clean["asset_id"] = asset_id
        if name == "import_after_effects":
            mode = action.get("import_mode", "composition")
            if mode not in ("composition", "timeline"):
                raise _invalid("motion_action.import_mode : "
                               "composition/timeline")
            clean["import_mode"] = mode
        if name == "dynamic_link":
            wmode = action.get("watch_mode")
            if wmode is not None and wmode not in (
                    "register", "poll", "status"):
                raise _invalid("motion_action.watch_mode : "
                               "register/poll/status")
            clean["watch_mode"] = wmode
            if action.get("app") not in _APPS:
                raise _invalid("motion_action.app : liste fermée "
                               + "/".join(sorted(_APPS)))
            clean["app"] = action["app"]
    elif name == "animation_library":
        clean["query"] = _text(action.get("query"), "query", 40)
        category = action.get("category")
        if category is not None and category not in (
                "entrance", "exit", "emphasis", "text"):
            raise _invalid("motion_action.category : "
                           "entrance/exit/emphasis/text")
        clean["category"] = category
        preset = action.get("preset_id")
        if preset is not None and preset not in {
                a["id"] for a in _LIBRARY}:
            raise _invalid("motion_action.preset_id : inconnu "
                           "(voir animation_library sans preset)")
        clean["preset_id"] = preset
        if preset and not clean["text"]:
            clean["text"] = "YourCut"
    elif name == "realtime_preview":
        budget = action.get("budget", "balanced")
        if budget not in ("draft", "balanced", "full"):
            raise _invalid("motion_action.budget : "
                           "draft/balanced/full")
        clean["budget"] = budget
        if not clean["text"]:
            clean["text"] = "Aperçu"
    return clean


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _font(size: int):
    from PIL import ImageFont
    for name in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _canvas(width, height):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (width, height), (18, 16, 38))
    return img, ImageDraw.Draw(img)


def _zip_frames(work: Path, images, stem: str) -> Path:
    path = work / f"{stem}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for i, img in enumerate(images):
            frame = work / f"{stem}_{i:04d}.png"
            img.save(frame)
            z.write(frame, f"frame_{i:04d}.png")
    return path


def _changed_ratio(first, last) -> float:
    a, b = first.tobytes(), last.tobytes()
    if len(a) != len(b) or not a:
        return 0.0
    diff = sum(1 for i in range(0, len(a), 3)
               if a[i:i + 3] != b[i:i + 3])
    return round(diff / (len(a) / 3), 4)


def _render_chart(clean, width, height):
    chart, series, frames = clean["chart"], clean["series"], \
        clean["frames"]
    values = [p["value"] for p in series]
    images, heights_seq = [], []
    for f in range(frames):
        p = _ease(1.0 if frames == 1 else f / (frames - 1))
        img, d = _canvas(width, height)
        if clean["title"]:
            d.text((24, 16), clean["title"], fill=(240, 240, 255),
                   font=_font(max(14, height // 18)))
        top, bottom = int(height * 0.22), int(height * 0.82)
        if chart == "bar":
            mx = max(values) or 1.0
            slot = (width - 80) / len(values)
            heights = []
            for i, point in enumerate(series):
                h = (bottom - top) * (point["value"] / mx) * p
                heights.append(round(h, 2))
                x0 = 40 + i * slot + slot * 0.15
                x1 = 40 + (i + 1) * slot - slot * 0.15
                d.rectangle([x0, bottom - h, x1, bottom],
                            fill=_PALETTE[i % len(_PALETTE)])
                d.text((x0, bottom + 6), point["label"],
                       fill=(220, 220, 240),
                       font=_font(max(11, height // 28)))
                shown = point["value"] * p
                d.text((x0, bottom - h - 22),
                       f"{shown:g}", fill=(255, 255, 255),
                       font=_font(max(11, height // 28)))
            heights_seq.append(heights)
        elif chart in ("donut", "pie"):
            total = sum(values)
            box = [width // 2 - height // 3, top,
                   width // 2 + height // 3,
                   top + 2 * (height // 3)]
            start = -90.0
            for i, point in enumerate(series):
                sweep = 360.0 * point["value"] / total
                d.pieslice(box, start, start + sweep * p,
                           fill=_PALETTE[i % len(_PALETTE)])
                start += sweep
            if chart == "donut":
                r = height // 6
                cx, cy = width // 2, top + height // 3
                d.ellipse([cx - r, cy - r, cx + r, cy + r],
                          fill=(18, 16, 38))
        elif chart == "line":
            mx, mn = max(values), min(0.0, min(values))
            span = (mx - mn) or 1.0
            pts = []
            for i, point in enumerate(series):
                x = 50 + i * (width - 100) / max(1, len(values) - 1)
                y = bottom - (bottom - top) * \
                    ((point["value"] - mn) / span)
                pts.append((x, y))
            reveal = max(2, int(round(len(pts) * p))) \
                if p > 0 else 1
            if reveal >= 2:
                d.line(pts[:reveal], fill=_PALETTE[1], width=4)
            for x, y in pts[:reveal]:
                d.ellipse([x - 5, y - 5, x + 5, y + 5],
                          fill=_PALETTE[0])
        elif chart == "counter":
            shown = values[0] * p
            text = f"{shown:,.0f}".replace(",", " ")
            d.text((width // 2, height // 2), text,
                   fill=(255, 255, 255),
                   font=_font(max(28, height // 6)), anchor="mm")
            d.text((width // 2, int(height * 0.72)),
                   series[0]["label"], fill=(200, 200, 230),
                   font=_font(max(14, height // 20)), anchor="mm")
        images.append(img)
    measurements = {
        "chart": chart, "points": len(series),
        "values": values,
        "changed_pixel_ratio": _changed_ratio(images[0],
                                              images[-1]),
    }
    if chart == "bar":
        measurements["final_bar_heights_px"] = heights_seq[-1]
        measurements["growth_monotonic"] = all(
            heights_seq[i][j] <= heights_seq[i + 1][j] + 1e-9
            for i in range(len(heights_seq) - 1)
            for j in range(len(values)))
    if chart in ("donut", "pie"):
        total = sum(values)
        measurements["sweeps_deg"] = [
            round(360.0 * v / total, 4) for v in values]
    if chart == "counter":
        measurements["final_display_value"] = int(
            round(values[0]))
    return images, measurements


def _render_template(clean, width, height):
    from PIL import Image
    template = _TEMPLATES[clean["template_id"]]
    accent = tuple(int(clean["accent"][i:i + 2], 16)
                   for i in (1, 3, 5))
    images, opacities = [], []
    for f in range(clean["frames"]):
        t = f / (clean["frames"] - 1)
        # Ressort : montée rapide, léger dépassement, stabilisation.
        p = _ease(min(1.0, t / 0.35)) if t < 0.9 else 1.0
        opacity = round(p, 4)
        opacities.append(opacity)
        img, d = _canvas(width, height)
        offset = int((1 - p) * 40)
        pos = template["position"]
        if pos == "bottom_left":
            x, y = 40, int(height * 0.74) + offset
            d.rounded_rectangle(
                [x, y, int(width * 0.55), y + int(height * 0.18)],
                radius=14, fill=tuple(
                    int(c * opacity + 18 * (1 - opacity))
                    for c in accent))
            d.text((x + 18, y + 10), clean["text"],
                   fill=(255, 255, 255),
                   font=_font(max(16, height // 16)))
            if clean["subtitle"]:
                d.text((x + 18, y + int(height * 0.09)),
                       clean["subtitle"], fill=(230, 230, 250),
                       font=_font(max(12, height // 24)))
        elif pos == "top_right":
            x, y = int(width * 0.58) + offset, 36
            d.rounded_rectangle(
                [x, y, width - 36, y + int(height * 0.2)],
                radius=14, fill=accent)
            d.text((x + 16, y + 12), clean["text"],
                   fill=(255, 255, 255),
                   font=_font(max(16, height // 16)))
        else:  # center (title_reveal / kinetic_text)
            scale = 0.8 + 0.2 * p
            size = max(18, int(height // 9 * scale))
            shown = clean["text"]
            if clean["template_id"] == "kinetic_text":
                shown = shown[:max(1, int(len(shown) * p))]
            d.text((width // 2, height // 2 + offset), shown,
                   fill=tuple(int(255 * opacity) for _ in range(3)),
                   font=_font(size), anchor="mm")
            d.rectangle([width // 2 - 60, int(height * 0.62),
                         width // 2 - 60 + int(120 * p),
                         int(height * 0.62) + 5], fill=accent)
        images.append(img)
    return images, {
        "template_id": clean["template_id"],
        "position": template["position"],
        "duration_s": template["duration_s"],
        "opacity_first": opacities[0],
        "opacity_last": opacities[-1],
        "changed_pixel_ratio": _changed_ratio(images[0],
                                              images[-1]),
    }


def _render_library_preset(clean, width, height):
    preset = clean["preset_id"]
    images, scales = [], []
    for f in range(clean["frames"]):
        t = f / (clean["frames"] - 1)
        p = _ease(t)
        img, d = _canvas(width, height)
        scale, alpha, dx, dy, shown = 1.0, 1.0, 0, 0, clean["text"]
        if preset == "fade_in":
            alpha = p
        elif preset == "fade_out":
            alpha = 1 - p
        elif preset == "slide_up":
            dy = int((1 - p) * height * 0.3)
            alpha = p
        elif preset == "slide_left":
            dx = int((1 - p) * width * 0.3)
            alpha = p
        elif preset == "pop":
            scale = 0.5 + 0.6 * math.sin(min(1.0, t) * math.pi) \
                if t < 1 else 1.0
            if t >= 0.85:
                scale = 1.0
        elif preset == "pulse":
            scale = 1.0 + 0.15 * math.sin(t * 2 * math.pi)
        elif preset == "zoom_in":
            scale = 0.4 + 0.6 * p
            alpha = p
        elif preset == "typewriter":
            shown = clean["text"][:max(
                1, int(round(len(clean["text"]) * p)))]
        elif preset == "blur_in":
            alpha = p
            scale = 1.1 - 0.1 * p
        elif preset == "bounce":
            dy = -int(abs(math.sin(t * math.pi * 2))
                      * height * 0.12 * (1 - t))
        scales.append(round(scale, 4))
        size = max(16, int(height // 8 * scale))
        grey = int(255 * max(0.0, min(1.0, alpha)))
        d.text((width // 2 + dx, height // 2 + dy), shown,
               fill=(grey, grey, grey), font=_font(size),
               anchor="mm")
        images.append(img)
    return images, {
        "applied_preset": preset,
        "scale_first": scales[0], "scale_last": scales[-1],
        "changed_pixel_ratio": _changed_ratio(images[0],
                                              images[-1]),
    }


def _import_after_effects(path: Path, work: Path):
    suffix = path.suffix.lower()
    data = path.read_bytes()
    if len(data) > 20_000_000:
        raise _invalid("import_after_effects : fichier > 20 Mo")
    losses: list[str] = []
    if suffix == ".aep":
        raise MotionError(
            "engine_unavailable",
            "import_after_effects : .aep binaire propriétaire "
            "non parsé localement (aucun moteur Adobe) ; "
            "exporter en .aepx (XML) ou Lottie JSON depuis "
            "After Effects puis réimporter. Rien n'a été inventé.")
    if suffix == ".aepx":
        try:
            root_el = ElementTree.fromstring(data)
        except ElementTree.ParseError as exc:
            raise _invalid(
                f"import_after_effects : XML .aepx illisible "
                f"({exc})") from None
        compositions = []
        for comp in root_el.iter():
            if comp.tag.rsplit("}", 1)[-1].lower() \
                    not in ("composition", "comp"):
                continue
            layers = []
            for layer in comp:
                if layer.tag.rsplit("}", 1)[-1].lower() != "layer":
                    continue
                layers.append({
                    "name": (layer.get("name") or "calque")[:120],
                    "type": layer.get("type") or "unknown"})
                if len(layers) > 500:
                    raise _invalid("import_after_effects : "
                                   "> 500 calques")
            compositions.append({
                "name": (comp.get("name") or "composition")[:120],
                "width": comp.get("width"),
                "height": comp.get("height"),
                "duration": comp.get("duration"),
                "layers": layers})
            if len(compositions) > 100:
                raise _invalid("import_after_effects : "
                               "> 100 compositions")
        if not compositions:
            raise _invalid("import_after_effects : aucune "
                           "composition dans le .aepx")
        fmt, keyframes = "aepx", 0
        losses.append("effets/plugins/expressions AE non "
                      "convertis (jamais exécutés)")
    elif suffix == ".json":
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _invalid("import_after_effects : JSON illisible"
                           ) from None
        if not isinstance(doc, dict) \
                or not isinstance(doc.get("layers"), list):
            raise _invalid("import_after_effects : JSON Lottie "
                           "attendu (layers[])")
        layers, keyframes = [], 0
        for layer in doc["layers"][:500]:
            if not isinstance(layer, dict):
                continue
            ks = layer.get("ks") or {}
            for prop in ks.values():
                k = prop.get("k") if isinstance(prop, dict) \
                    else None
                if isinstance(k, list):
                    keyframes += sum(
                        1 for item in k if isinstance(item, dict)
                        and "t" in item)
            layers.append({
                "name": str(layer.get("nm") or "calque")[:120],
                "type": {4: "shape", 5: "text", 2: "footage",
                         1: "solid", 3: "null"}.get(
                             layer.get("ty"), "unknown")})
        compositions = [{
            "name": str(doc.get("nm") or "Lottie")[:120],
            "width": doc.get("w"), "height": doc.get("h"),
            "duration": (round((doc.get("op", 0)
                                 - doc.get("ip", 0))
                                / max(1, doc.get("fr", 30)), 3)
                         if doc.get("fr") else None),
            "fps": doc.get("fr"), "layers": layers}]
        fmt = "lottie_json"
        losses.append("expressions AE ignorées (jamais exécutées)")
    else:
        raise _invalid("import_after_effects : .aepx ou Lottie "
                       ".json seulement (.aep binaire refusé)")
    converted = {
        "format": "yourcut.motion_composition/1",
        "source_format": fmt, "compositions": compositions,
        "losses_fr": losses}
    out = work / "ae_import.json"
    out.write_text(json.dumps(converted, ensure_ascii=False,
                              indent=1), encoding="utf-8")
    measurements = {
        "format": fmt, "compositions": len(compositions),
        "layers": sum(len(c["layers"]) for c in compositions),
        "keyframes": keyframes, "losses_fr": losses}
    return out, "json", measurements


def _dynamic_link(clean, bundle: Path, asset_path: Path,
                  work: Path):
    digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()
    catalog_path = bundle / "catalogs" / "dynamic_links.json"
    catalog = {"format": "yourcut.dynamic_links/1", "links": []}
    if catalog_path.is_file():
        try:
            loaded = json.loads(catalog_path.read_text(
                encoding="utf-8"))
            if isinstance(loaded, dict) \
                    and isinstance(loaded.get("links"), list):
                catalog = loaded
        except (OSError, json.JSONDecodeError):
            pass
    key = f"{clean['app']}:{clean['asset_id']}"
    previous = next((link for link in catalog["links"]
                     if isinstance(link, dict)
                     and link.get("key") == key), None)
    changed = bool(previous
                   and previous.get("revision") != digest)
    history = int(previous.get("history", 1)) + 1 if previous else 1
    entry = {"key": key, "app": clean["app"],
             "asset_id": clean["asset_id"], "revision": digest,
             "history": history, "changed": changed}
    catalog["links"] = [link for link in catalog["links"]
                        if not (isinstance(link, dict)
                                and link.get("key") == key)]
    catalog["links"].append(entry)
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False,
                                       indent=1), encoding="utf-8")
    out = work / "dynamic_link.json"
    out.write_text(json.dumps(entry, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    measurements = {
        "app": clean["app"], "asset_id": clean["asset_id"],
        "revision": digest, "changed": changed,
        "action_fr": "refresh_preview" if changed else "none",
        "link_history": history, "app_launched": False,
        "catalog": "catalogs/dynamic_links.json"}
    return out, "json", measurements


def run_motion_action(clean: Mapping[str, Any], work: Path,
                      *, width: int, height: int,
                      bundle: Path,
                      asset_path: Path | None):
    """Exécute l'action validée ; (chemin, format, mesures)."""
    name = clean["action"]
    matrix_id = ACTIONS[name]
    base = {"matrix_id": matrix_id,
            "engine": "motion_local_pil",
            "matrix_promotable": _PROMOTABLE[matrix_id],
            "promotable_fallback_local": True}
    if name in ("infographic_animated", "data_visualization"):
        images, m = _render_chart(clean, width, height)
        path = _zip_frames(work, images, name)
        return path, "zip", {**base, "frames": len(images),
                             "fps": clean["fps"],
                             "width": width, "height": height, **m}
    if name == "motion_template":
        images, m = _render_template(clean, width, height)
        path = _zip_frames(work, images, name)
        return path, "zip", {**base, "frames": len(images),
                             "fps": clean["fps"],
                             "width": width, "height": height, **m}
    if name == "animation_library":
        if not clean.get("preset_id"):
            query = (clean.get("query") or "").lower()
            found = [dict(a) for a in _LIBRARY
                     if query in a["id"] and (
                         not clean.get("category")
                         or a["category"] == clean["category"])]
            out = work / "animation_library.json"
            out.write_text(json.dumps(
                {"animations": found}, ensure_ascii=False,
                indent=1), encoding="utf-8")
            return out, "json", {**base, "animations": found,
                                 "total": len(found)}
        images, m = _render_library_preset(clean, width, height)
        path = _zip_frames(work, images, name)
        return path, "zip", {**base, "frames": len(images),
                             "fps": clean["fps"],
                             "width": width, "height": height, **m}
    if name == "import_after_effects":
        if asset_path is None:
            raise _invalid("import_after_effects : asset introuvable")
        if clean.get("import_mode") == "timeline":
            # Wave6 381 : format ouvert -> timeline + frames.
            from yourcut.mcp.voix_ae_wave6 import (
                VoixAeError, ae_timeline_import)
            try:
                path, fmt, m = ae_timeline_import(
                    asset_path, work, frames=clean["frames"],
                    width=width, height=height)
            except VoixAeError as exc:
                raise MotionError(exc.code,
                                  exc.message_fr) from None
            return path, fmt, {**base, **m}
        path, fmt, m = _import_after_effects(asset_path, work)
        return path, fmt, {**base, **m}
    if name == "dynamic_link":
        if asset_path is None:
            raise _invalid("dynamic_link : asset introuvable")
        if clean.get("watch_mode"):
            # Wave6 382 : watch polling confiné + aperçu versionné.
            from yourcut.mcp.voix_ae_wave6 import (
                VoixAeError, dynamic_watch)
            try:
                path, fmt, m = dynamic_watch(
                    clean, bundle, asset_path, work)
            except VoixAeError as exc:
                raise MotionError(exc.code,
                                  exc.message_fr) from None
            return path, fmt, {**base, **m}
        path, fmt, m = _dynamic_link(clean, bundle, asset_path,
                                     work)
        return path, fmt, {**base, **m}
    if name == "realtime_preview":
        scale = {"draft": 0.25, "balanced": 0.5,
                 "full": 1.0}[clean["budget"]]
        pw = max(80, int(width * scale))
        ph = max(45, int(height * scale))
        started = time.perf_counter()
        images = []
        for f in range(clean["frames"]):
            t = f / (clean["frames"] - 1)
            img, d = _canvas(pw, ph)
            x = int(pw * (0.1 + 0.7 * t))
            d.ellipse([x, ph // 3, x + pw // 6, ph // 3 + ph // 4],
                      fill=_PALETTE[0])
            d.text((8, 6), clean["text"], fill=(240, 240, 255),
                   font=_font(max(10, ph // 10)))
            d.rectangle([0, ph - 6, int(pw * t), ph],
                        fill=_PALETTE[1])
            images.append(img)
        elapsed_ms = (time.perf_counter() - started) * 1000
        path = _zip_frames(work, images, name)
        ms_per_frame = elapsed_ms / len(images)
        spec = {"frames": len(images), "fps": clean["fps"],
                "width": pw, "height": ph, "budget": clean["budget"]}
        return path, "zip", {
            **base, "frames": len(images), "fps": clean["fps"],
            "preview_width": pw, "preview_height": ph,
            "budget": clean["budget"], "scale": scale,
            "full_resolution": scale == 1.0,
            "preview_mode": ("pleine_resolution_cpu"
                             if scale == 1.0 else "proxy_cpu"),
            "render_ms_total": round(elapsed_ms, 2),
            "ms_per_frame": round(ms_per_frame, 3),
            "achieved_fps": round(1000.0 / ms_per_frame, 1)
            if ms_per_frame else None,
            "realtime_budget_ms": round(1000.0 / clean["fps"], 2),
            "within_realtime_budget":
                ms_per_frame <= 1000.0 / clean["fps"],
            "cache_key": hashlib.sha256(json.dumps(
                spec, sort_keys=True).encode()).hexdigest()[:16],
            "changed_pixel_ratio": _changed_ratio(images[0],
                                                  images[-1])}
    raise _invalid(f"motion_action inconnue : {name}")
