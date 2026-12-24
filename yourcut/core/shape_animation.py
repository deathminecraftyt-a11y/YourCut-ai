"""339 « Animation de formes » — path borné, morph, rendu exact.

Branchement option B (G-339 B décidée par Nlox le 2026-12-24
à 01:48 CET, sans nouvel outil, total 206) : exposé comme kind
``shape_morph`` de l'outil existant
``yourcut.effect_add`` / ``yourcut.effect_update`` (delta dispatch 0).
Le rendu local rastérise le polygone interpolé exact en séquence
PNG transparente (Pillow, déjà embarqué) composée en overlay par
FFmpeg : aucune expression libre, aucun motif procédural approximatif.

Calque de forme honnête : un path simplifié et borné (commandes
absolues ``M``/``L``/``Z`` uniquement, coordonnées normalisées dans
[0, 1], nombre de sommets borné, aucune expression libre), un morph
par interpolation point à point entre deux paths rééchantillonnés à
longueur d'arc constante, et une rastérisation Pillow (déjà utilisée
par ``registry_tools`` pour les templates ; refus honnête si Pillow
est absent). Aucun motif procédural ``geq``, aucun cercle→carré en
distance signée : la forme rendue est exactement le polygone du path
interpolé à l'instant demandé.

Easing par défaut ``ease_in_out`` (jamais d'animation linéaire).
Aucun comptage matrice ici.
"""
from __future__ import annotations

import math
import re

__all__ = [
    "MAX_VERTICES", "EASINGS", "parse_path", "resample",
    "morph_points", "polygon_area", "rasterize",
    "render_morph_frames", "validate_fill",
    "render_morph_overlay_frames",
]

MAX_VERTICES = 64
MIN_VERTICES = 3
_MIN_AREA = 1e-4  # aire normalisée minimale (forme dégénérée refusée)
_TOKEN = re.compile(r"[MLZ]|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
EASINGS = ("ease_in_out", "ease_in", "ease_out", "hold")


def _ease(name: str, t: float) -> float:
    if name not in EASINGS:
        raise ValueError(f"easing inconnu ou interdit ici: {name!r} "
                         f"(attendu {EASINGS}, jamais linéaire)")
    if name == "hold":
        return 0.0 if t < 1.0 else 1.0
    if name == "ease_in":
        return t * t
    if name == "ease_out":
        return 1 - (1 - t) ** 2
    return 2 * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 2 / 2


def polygon_area(points) -> float:
    """Aire absolue (shoelace) en coordonnées normalisées."""
    s = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def parse_path(path: str) -> list[tuple[float, float]]:
    """Parse un path borné ``M x y L x y ... Z`` ; refuse tout le reste.

    Bornes : 3..64 sommets, coordonnées finies dans [0, 1], un seul
    sous-chemin fermé par ``Z``, aucune commande relative/courbe,
    aucun caractère hors grammaire, aire non dégénérée.
    """
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path vide ou non textuel refusé")
    if len(path) > 4096:
        raise ValueError("path trop long refusé (>4096 caractères)")
    tokens = _TOKEN.findall(path)
    # Tout caractère non blanc doit appartenir à un token : sinon
    # expression libre / commande inconnue (C, Q, a, ;, etc.).
    if "".join(tokens) != re.sub(r"[\s,]+", "", path):
        raise ValueError("path hors grammaire bornée refusé "
                         "(seuls M/L/Z absolus et nombres sont admis)")
    if len(tokens) < 8 or tokens[0] != "M" or tokens[-1] != "Z":
        raise ValueError("path refusé : doit commencer par M et finir par Z")
    if tokens.count("M") != 1 or tokens.count("Z") != 1:
        raise ValueError("path refusé : un seul sous-chemin fermé admis")
    points: list[tuple[float, float]] = []
    i = 1
    expect = "point"  # après M : un point, puis (L point)* puis Z
    while i < len(tokens):
        tok = tokens[i]
        if tok == "Z":
            if i != len(tokens) - 1:
                raise ValueError("path refusé : contenu après Z")
            break
        if points and tok != "L":
            raise ValueError("path refusé : L attendu entre sommets")
        if tok == "L":
            i += 1
        if i + 1 >= len(tokens):
            raise ValueError("path refusé : coordonnées incomplètes")
        try:
            x, y = float(tokens[i]), float(tokens[i + 1])
        except ValueError:
            raise ValueError("path refusé : coordonnée non numérique") from None
        i += 2
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("path refusé : coordonnée non finie")
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError(f"path refusé : coordonnée hors [0,1] ({x},{y})")
        if points and (x, y) == points[-1]:
            raise ValueError("path refusé : sommet dupliqué consécutif")
        points.append((x, y))
    if not (MIN_VERTICES <= len(points) <= MAX_VERTICES):
        raise ValueError(f"path refusé : {len(points)} sommets "
                         f"(bornes {MIN_VERTICES}..{MAX_VERTICES})")
    if polygon_area(points) < _MIN_AREA:
        raise ValueError("path refusé : forme dégénérée (aire quasi nulle)")
    return points


def resample(points, count: int = 32) -> list[tuple[float, float]]:
    """Rééchantillonne le contour fermé à longueur d'arc constante."""
    if not (8 <= count <= 256):
        raise ValueError("count de rééchantillonnage hors bornes 8..256")
    closed = points + points[:1]
    seg = [math.hypot(b[0] - a[0], b[1] - a[1])
           for a, b in zip(closed, closed[1:])]
    total = sum(seg)
    if total <= 0:
        raise ValueError("contour de longueur nulle refusé")
    out, acc, j = [], 0.0, 0
    for k in range(count):
        target = total * k / count
        while j < len(seg) - 1 and acc + seg[j] < target:
            acc += seg[j]
            j += 1
        f = 0.0 if seg[j] == 0 else (target - acc) / seg[j]
        a, b = closed[j], closed[j + 1]
        out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    return out


def morph_points(path_a: str, path_b: str, t: float,
                 easing: str = "ease_in_out",
                 count: int = 32) -> list[tuple[float, float]]:
    """Polygone interpolé entre deux paths bornés à l'instant ``t``.

    ``t`` hors [0, 1] est refusé (pas de clamp silencieux) ; à
    ``t`` constant la forme est inchangée (no-op du morph).
    """
    if not isinstance(t, (int, float)) or not math.isfinite(t) \
            or not (0.0 <= t <= 1.0):
        raise ValueError(f"paramètre morph hors [0,1] refusé: {t!r}")
    f = _ease(easing, float(t))
    a = resample(parse_path(path_a), count)
    b = resample(parse_path(path_b), count)
    return [(ax + (bx - ax) * f, ay + (by - ay) * f)
            for (ax, ay), (bx, by) in zip(a, b)]


def _color(value: str, name: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not _HEX.match(value):
        raise ValueError(f"{name} refusée : hex #RRGGBB borné attendu")
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def rasterize(points, width: int, height: int,
              fill: str = "#FFFFFF", background: str = "#000000"):
    """Rastérise le polygone (Pillow, déjà embarqué pour les templates)."""
    if not (16 <= width <= 3840 and 16 <= height <= 3840):
        raise ValueError("dimensions de rastérisation hors bornes")
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise RuntimeError(
            "Rastérisation forme indisponible : Pillow non installé "
            "côté serveur (refus honnête, aucun repli procédural)") from None
    img = Image.new("RGB", (width, height), _color(background, "background"))
    px = [(x * (width - 1), y * (height - 1)) for x, y in points]
    ImageDraw.Draw(img).polygon(px, fill=_color(fill, "fill"))
    return img


def render_morph_frames(path_a: str, path_b: str, frames: int,
                        width: int = 320, height: int = 320,
                        easing: str = "ease_in_out",
                        fill: str = "#FFFFFF", background: str = "#000000"):
    """Frames du morph, t étalé 0→1 sur ``frames`` images (≥2)."""
    if not (2 <= frames <= 3600):
        raise ValueError("nombre de frames hors bornes 2..3600")
    # Valide les deux paths avant de rendre quoi que ce soit.
    parse_path(path_a)
    parse_path(path_b)
    return [rasterize(morph_points(path_a, path_b, i / (frames - 1), easing),
                      width, height, fill, background)
            for i in range(frames)]


def validate_fill(value: str) -> str:
    """Couleur de remplissage ``#RRGGBB`` bornée, normalisée majuscule."""
    _color(value, "shape_fill")
    return value.upper()



def render_morph_overlay_frames(path_from: str, path_to: str,
                                frames: int, width: int, height: int,
                                fill: str = "#FFFFFF",
                                opacity: float = 1.0,
                                easing: str = "ease_in_out"):
    """Frames RGBA transparentes du morph (overlay FFmpeg).

    ``frames`` borné 2..3600 (120 s à 30 fps : au-delà, refus honnête
    du rendu plutôt qu'une séquence PNG sans borne). Le polygone
    interpolé exact est rastérisé par Pillow, alpha = ``opacity``.
    Générateur : une frame à la fois, jamais toutes en mémoire.
    """
    if not (2 <= frames <= 3600):
        raise ValueError("nombre de frames hors bornes 2..3600")
    if not (16 <= width <= 3840 and 16 <= height <= 3840):
        raise ValueError("dimensions de rastérisation hors bornes")
    if not (0.0 <= opacity <= 1.0):
        raise ValueError("shape_opacity hors [0, 1] refusée")
    parse_path(path_from)
    parse_path(path_to)
    rgb = _color(validate_fill(fill), "shape_fill")
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise RuntimeError(
            "Rastérisation forme indisponible : Pillow non installé "
            "côté serveur (refus honnête, aucun repli procédural)"
        ) from None
    alpha = int(round(opacity * 255))
    for i in range(frames):
        points = morph_points(path_from, path_to, i / (frames - 1),
                              easing)
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        px = [(x * (width - 1), y * (height - 1)) for x, y in points]
        ImageDraw.Draw(img).polygon(px, fill=(*rgb, alpha))
        yield img
