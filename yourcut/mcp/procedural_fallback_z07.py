"""Lot wave2-z07 : fallback local procédural réel (330/331/332/343).

Branchée sur l'outil MCP existant yourcut.template_render_create
(external_engine_action.procedural_fallback=true), 0 nouvel outil.

Honnêteté : ce n'est PAS de l'IA générative — aucun GPU, aucun
modèle externe, rien n'est généré depuis un prompt texte.
- 331 suppression d'objets : remplissage harmonique par diffusion
  (flou gaussien itéré, réinjecté seulement sous le masque) sur
  image fixe ; adapté aux fonds lisses, aucune reconstruction
  sémantique ; pixels hors masque strictement inchangés.
- 330 remplacement d'éléments : élément image fourni par
  l'utilisateur, redimensionné sur la boîte du masque et clippé
  au masque ; hors masque inchangé.
- 332 ajout d'objets : composite d'un asset fourni (alpha) ou
  d'une forme procédurale du catalogue fermé (dégradé + ombre
  portée procédurale) ; aucune cohérence lumière/perspective
  inférée de la scène.
- 343 animation 3D : rasterizer 3D logiciel existant
  (scene3d_tools.render_scene), cube ombré en rotation, séquence
  PNG en zip ; pas Blender, pas de photoréalisme.

Sans procedural_fallback, le refus typé engine_unavailable du lot
wave41 reste la voie par défaut (moteur génératif/Blender absent =
non promouvable en parité complète).
"""
from __future__ import annotations

import math
import re
import zipfile
from pathlib import Path
from typing import Any, Mapping

__all__ = ["FALLBACK_IDS", "SHAPES", "LIMITS_FR",
           "validate_fallback", "preflight", "run_fallback"]

FALLBACK_IDS = {330, 331, 332, 343}
SHAPES = ("circle", "star", "arrow", "heart")
LIMITS_FR = (
    "fallback local procédural (pas d'IA générative, aucun GPU/"
    "modèle externe, prompt texte jamais généré) : 330 élément "
    "fourni clippé au masque, 331 diffusion harmonique image fixe "
    "fonds lisses, 332 composite asset/forme + ombre procédurale, "
    "343 rasterizer 3D logiciel séquence PNG (pas Blender)")
_MAX_PIXELS = 16_000_000
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_KEYS = {"action", "asset_id", "mask_asset_id",
         "replacement_asset_id", "insert_asset_id", "prompt",
         "procedural_fallback", "shape", "color", "x", "y",
         "scale", "opacity", "frames"}


def _num(action, key, default, lo, hi):
    value = action.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not lo <= float(value) <= hi:
        raise ValueError(
            f"procedural_fallback.{key} : nombre {lo}..{hi} requis "
            f"(reçu {value!r})")
    return float(value)


def validate_fallback(action: Mapping[str, Any],
                      matrix_id: int) -> dict[str, Any]:
    """Valide la forme du fallback ; retourne l'action nettoyée
    (défauts figés avant approbation). ValueError FR si refus."""
    if matrix_id not in FALLBACK_IDS:
        raise ValueError(
            f"procedural_fallback indisponible pour MATRICE "
            f"{matrix_id} : seuls 330/331/332/343 ont un fallback "
            f"local procédural réel ; les autres gardent le refus "
            f"typé engine_unavailable")
    unknown = sorted(set(action) - _KEYS)
    if unknown:
        raise ValueError(
            "procedural_fallback : clé(s) non autorisée(s) : "
            + ", ".join(unknown))
    clean = dict(action)
    clean["procedural_fallback"] = True
    if matrix_id in (330, 331):
        if not action.get("asset_id") \
                or not action.get("mask_asset_id"):
            raise ValueError(
                f"{action.get('action')} procédural : asset_id et "
                f"mask_asset_id (image) requis")
    if matrix_id == 330 and not action.get("replacement_asset_id"):
        raise ValueError(
            "scene_element_replace procédural : "
            "replacement_asset_id requis (élément fourni clippé au "
            "masque) ; un prompt seul n'est jamais généré, ce "
            "fallback n'est pas de l'IA générative")
    if matrix_id == 332:
        if not action.get("asset_id"):
            raise ValueError(
                "object_insert procédural : asset_id requis")
        has_asset = bool(action.get("insert_asset_id"))
        has_shape = bool(action.get("shape"))
        if has_asset == has_shape:
            raise ValueError(
                "object_insert procédural : exactement un de "
                "insert_asset_id (asset fourni) ou shape "
                f"({', '.join(SHAPES)}) ; un prompt seul n'est "
                "jamais généré, ce fallback n'est pas de l'IA "
                "générative")
        if has_shape and action["shape"] not in SHAPES:
            raise ValueError(
                f"object_insert procédural : shape hors catalogue "
                f"fermé {SHAPES}")
        clean["x"] = _num(action, "x", 0.5, 0.0, 1.0)
        clean["y"] = _num(action, "y", 0.5, 0.0, 1.0)
        clean["scale"] = _num(action, "scale", 0.25, 0.05, 1.0)
        clean["opacity"] = _num(action, "opacity", 1.0, 0.05, 1.0)
    if matrix_id == 343:
        frames = action.get("frames", 24)
        if isinstance(frames, bool) or not isinstance(frames, int) \
                or not 2 <= frames <= 48:
            raise ValueError(
                "animation_3d procédural : frames entier 2..48 "
                f"requis (reçu {frames!r})")
        clean["frames"] = frames
    color = action.get("color", "#7C3AED")
    if not isinstance(color, str) or not _COLOR.match(color):
        raise ValueError(
            "procedural_fallback.color : #RRGGBB requis")
    clean["color"] = color
    return clean


def _load_image(path: Path, role: str):
    from PIL import Image
    try:
        with Image.open(path) as img:
            img.load()
            return img.copy()
    except Exception as exc:
        raise ValueError(
            f"procedural_fallback : asset {role} illisible comme "
            f"image fixe ({exc}) ; vidéo non promue par ce "
            f"fallback") from None


def preflight(clean: Mapping[str, Any], matrix_id: int,
              paths: Mapping[str, Path]) -> None:
    """Vérifie avant approbation que le rendu est réellement
    faisable (décodage, tailles, masque utile) : aucune
    approbation demandée pour une action impossible."""
    if matrix_id == 343:
        return
    scene = _load_image(paths["asset"], "asset")
    if scene.width * scene.height > _MAX_PIXELS:
        raise ValueError(
            "procedural_fallback : image trop grande "
            f"({scene.width}x{scene.height} > {_MAX_PIXELS} px)")
    if matrix_id in (330, 331):
        mask = _load_image(paths["mask"], "mask").convert("L")
        if mask.size != scene.size:
            raise ValueError(
                f"procedural_fallback : masque {mask.size} != "
                f"image {scene.size}, tailles identiques requises")
        binary = _mask_binary(mask)
        selected = _count(binary)
        if selected == 0:
            raise ValueError(
                "procedural_fallback : masque vide (aucun pixel "
                "sélectionné)")
        if selected == mask.width * mask.height:
            raise ValueError(
                "procedural_fallback : masque plein cadre, aucun "
                "bord d'où diffuser/composer")
    if matrix_id == 330:
        _load_image(paths["replacement"], "replacement")
    if matrix_id == 332 and "insert" in paths:
        _load_image(paths["insert"], "insert")


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _mask_binary(mask):
    return mask.point(lambda v: 255 if v >= 128 else 0)


def _count(mask) -> int:
    return mask.histogram()[255]


def _outside_changed(before, after, mask_bin) -> int:
    from PIL import ImageChops
    diff = ImageChops.difference(before, after).convert("L")
    outside = ImageChops.invert(mask_bin)
    return sum(1 for v in ImageChops.multiply(
        diff, outside).getdata() if v)


def _remove(scene, mask):
    """331 : diffusion harmonique sous le masque."""
    from PIL import Image, ImageDraw, ImageFilter
    mask_bin = _mask_binary(mask)
    # Couleur moyenne du bord extérieur immédiat du masque.
    grown = mask_bin.filter(ImageFilter.MaxFilter(3))
    ring = Image.new("L", scene.size, 0)
    ring.paste(grown, (0, 0))
    from PIL import ImageChops
    ring = ImageChops.subtract(grown, mask_bin)
    border = [p for p, r in zip(scene.getdata(), ring.getdata())
              if r]
    mean = tuple(sum(c[i] for c in border) // max(len(border), 1)
                 for i in range(3)) if border else (128, 128, 128)
    filled = scene.copy()
    ImageDraw.Draw(filled).bitmap((0, 0), mask_bin, fill=mean)
    for radius in (32, 16, 8, 4, 2, 1) * 3:
        blurred = filled.filter(ImageFilter.GaussianBlur(radius))
        filled.paste(blurred, (0, 0), mask_bin)
    out = scene.copy()
    out.paste(filled, (0, 0), mask_bin)
    return out, {
        "masked_pixels": _count(mask_bin),
        "border_mean_rgb": list(mean),
        "outside_changed_pixels": _outside_changed(
            scene, out, mask_bin)}


def _replace(scene, mask, replacement):
    """330 : élément fourni redimensionné sur la boîte du masque,
    clippé au masque."""
    from PIL import Image
    mask_bin = _mask_binary(mask)
    bbox = mask_bin.getbbox()
    width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
    element = replacement.convert("RGB").resize(
        (width, height), Image.LANCZOS)
    out = scene.copy()
    out.paste(element, (bbox[0], bbox[1]),
              mask_bin.crop(bbox))
    return out, {
        "masked_pixels": _count(mask_bin),
        "mask_bbox": list(bbox),
        "outside_changed_pixels": _outside_changed(
            scene, out, mask_bin)}


def _shape_image(shape: str, size: int, color: str):
    """Forme procédurale du catalogue fermé, dégradé vertical."""
    from PIL import Image, ImageDraw
    ss = 4  # sur-échantillonnage antialiasing
    big = size * ss
    mask = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(mask)
    m = big * 0.06
    if shape == "circle":
        draw.ellipse([m, m, big - m, big - m], fill=255)
    elif shape == "star":
        points = []
        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            radius = big * (0.46 if i % 2 == 0 else 0.19)
            points.append((big / 2 + radius * math.cos(angle),
                           big / 2 + radius * math.sin(angle)))
        draw.polygon(points, fill=255)
    elif shape == "arrow":
        draw.polygon([
            (m, big * 0.38), (big * 0.55, big * 0.38),
            (big * 0.55, big * 0.18), (big - m, big * 0.5),
            (big * 0.55, big * 0.82), (big * 0.55, big * 0.62),
            (m, big * 0.62)], fill=255)
    else:  # heart, courbe paramétrique
        points = []
        for i in range(64):
            t = 2 * math.pi * i / 64
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            points.append((big / 2 + x * big / 36,
                           big / 2 - y * big / 36))
        draw.polygon(points, fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    base = _rgb(color)
    light = tuple(min(255, c + 70) for c in base)
    gradient = Image.linear_gradient("L").resize((size, size))
    obj = Image.new("RGBA", (size, size), base + (0,))
    bright = Image.new("RGBA", (size, size), light + (0,))
    obj.paste(bright, (0, 0),
              gradient.point(lambda v: 255 - v))
    obj.putalpha(mask)
    return obj


def _insert(scene, obj_rgba, clean):
    """332 : composite + ombre portée procédurale."""
    from PIL import Image, ImageChops, ImageFilter
    width = max(8, round(scene.width * clean["scale"]))
    ratio = obj_rgba.height / max(obj_rgba.width, 1)
    height = max(8, round(width * ratio))
    obj = obj_rgba.resize((width, height), Image.LANCZOS)
    if clean["opacity"] < 1.0:
        alpha = obj.getchannel("A").point(
            lambda v: round(v * clean["opacity"]))
        obj.putalpha(alpha)
    cx, cy = round(scene.width * clean["x"]), \
        round(scene.height * clean["y"])
    x0, y0 = cx - width // 2, cy - height // 2
    canvas = scene.convert("RGBA")
    shadow = Image.new("RGBA", scene.size, (0, 0, 0, 0))
    silhouette = Image.new("RGBA", (width, height), (0, 0, 0, 110))
    silhouette.putalpha(obj.getchannel("A").point(
        lambda v: round(v * 110 / 255)))
    offset = max(2, round(scene.width * 0.012))
    shadow.alpha_composite(silhouette, (x0 + offset, y0 + offset))
    shadow = shadow.filter(ImageFilter.GaussianBlur(
        max(1.0, scene.width * 0.006)))
    shadow_alpha = shadow.getchannel("A")
    canvas.alpha_composite(shadow)
    obj_layer = Image.new("RGBA", scene.size, (0, 0, 0, 0))
    obj_layer.alpha_composite(obj, (x0, y0))
    canvas.alpha_composite(obj_layer)
    obj_alpha = obj_layer.getchannel("A")
    inserted = sum(1 for v in obj_alpha.getdata() if v >= 128)
    shadow_only = ImageChops.subtract(
        shadow_alpha.point(lambda v: 255 if v >= 16 else 0),
        obj_alpha.point(lambda v: 255 if v >= 128 else 0))
    return canvas.convert("RGB"), {
        "inserted_pixels": inserted,
        "shadow_pixels": _count(shadow_only),
        "insert_box": [x0, y0, x0 + width, y0 + height]}


def _animation_3d(clean, width, height, out_dir: Path):
    """343 : cube ombré en rotation, rasterizer logiciel existant."""
    from yourcut.mcp.scene3d_tools import _png_bytes, render_scene
    frames = clean["frames"]
    span_ms = frames * 40
    scene = {
        "objects": {"cube": {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation_deg": {"x": 18.0, "y": 0.0, "z": 0.0},
            "scale": {"x": 1.15, "y": 1.15, "z": 1.15},
            "material": {"color": clean["color"], "metallic": 0.2,
                         "roughness": 0.35, "opacity": 1.0},
            "textures": {}, "character": None,
            "animation": {"keyframes": [
                {"at_ms": 0,
                 "position": {"x": 0.0, "y": -0.25, "z": 0.0},
                 "rotation_deg": {"x": 18.0, "y": 0.0, "z": 0.0},
                 "scale": {"x": 1.15, "y": 1.15, "z": 1.15}},
                {"at_ms": span_ms,
                 "position": {"x": 0.0, "y": 0.25, "z": 0.0},
                 "rotation_deg": {"x": 18.0, "y": 360.0,
                                  "z": 0.0},
                 "scale": {"x": 1.15, "y": 1.15, "z": 1.15}}]}}},
        "lights": {}, "cameras": {}, "active_camera": None,
        "shadows": {"enabled": True, "softness": 0.5,
                    "opacity": 0.5},
        "reflections": {"enabled": False, "strength": 0.5,
                        "env_color": "#87ceeb"},
        "dof": {"enabled": False, "focus_distance": 6.0,
                "aperture": 0.5},
        "particles": {}, "background": "#14141f"}
    produced = out_dir / "animation-3d-procedurale.zip"
    non_bg = []
    with zipfile.ZipFile(produced, "w",
                         zipfile.ZIP_DEFLATED) as archive:
        for index in range(frames):
            at_ms = round(span_ms * index / frames)
            pixels, _stats = render_scene(
                scene, width, height, at_ms)
            bg = bytes((0x14, 0x14, 0x1F))
            non_bg.append(sum(
                1 for i in range(0, len(pixels), 3)
                if pixels[i:i + 3] != bg))
            archive.writestr(
                f"frame_{index:03d}.png",
                _png_bytes(pixels, width, height))
    return produced, "zip", {
        "frames": frames, "width": width, "height": height,
        "fps": 25,
        "non_background_pixels_min": min(non_bg),
        "non_background_pixels_max": max(non_bg)}


_METHODS = {
    330: "remplacement procédural local : élément fourni clippé "
         "au masque (pas d'IA générative)",
    331: "suppression procédurale locale : diffusion harmonique "
         "sous le masque, image fixe (pas d'IA générative)",
    332: "ajout procédural local : composite asset/forme + ombre "
         "portée procédurale (pas d'IA générative)",
    343: "animation 3D procédurale locale : rasterizer logiciel "
         "scene3d, séquence PNG (pas Blender, pas d'IA générative)",
}


def run_fallback(clean: Mapping[str, Any], matrix_id: int,
                 paths: Mapping[str, Path], out_dir: Path,
                 width: int = 640, height: int = 360):
    """Exécute le fallback ; retourne (fichier, format, mesures)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if matrix_id == 343:
        produced, fmt, measures = _animation_3d(
            clean, width, height, out_dir)
    else:
        scene = _load_image(paths["asset"], "asset").convert("RGB")
        if matrix_id == 331:
            mask = _load_image(paths["mask"], "mask").convert("L")
            out, measures = _remove(scene, mask)
        elif matrix_id == 330:
            mask = _load_image(paths["mask"], "mask").convert("L")
            replacement = _load_image(
                paths["replacement"], "replacement")
            out, measures = _replace(scene, mask, replacement)
        else:
            if "insert" in paths:
                obj = _load_image(
                    paths["insert"], "insert").convert("RGBA")
            else:
                size = max(16, round(
                    scene.width * clean["scale"]))
                obj = _shape_image(
                    clean["shape"], size, clean["color"])
            out, measures = _insert(scene, obj, clean)
        produced = out_dir / f"fallback-{matrix_id}.png"
        out.save(produced, format="PNG")
        fmt = "png"
        measures = {"width": scene.width, "height": scene.height,
                    **measures}
    measures = {
        "matrix_id": matrix_id,
        "engine": "procedural_local_fallback",
        "generative_ai": False,
        "method_fr": _METHODS[matrix_id],
        "limits_fr": LIMITS_FR,
        **measures}
    return produced, fmt, measures
