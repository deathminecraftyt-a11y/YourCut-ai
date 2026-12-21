"""Incrustation (keying) en logique pure Python stdlib — agent 036.

Couvre les fonctionnalités catalogue 311-316 : fond vert, fond bleu,
Chroma Key, Luma Key, incrustation par couleur, suppression d'une couleur.

Le module travaille sur des tampons de pixels RGB (bytes, 3 octets/pixel)
et produit un masque alpha (bytes, 1 octet/pixel, 255 = opaque) ou une
image composée RGBA/RGB. Aucun shell, aucun chemin, aucun asset : les
paramètres sont typés et validés, conformément au contrat YourCut
(asset_id seulement côté outil IA, jamais de filtre libre).

Le rendu vidéo réel (application image par image via le moteur FFmpeg
séparé, filtres chromakey/colorkey/lumakey/despill) reste à brancher :
ce module est la logique de référence testable et le calcul d'aperçu.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

RGB = tuple[int, int, int]

GREEN_SCREEN: RGB = (0, 255, 0)
BLUE_SCREEN: RGB = (0, 0, 255)


def _check_rgb(color: RGB, name: str = "color") -> RGB:
    if (
        not isinstance(color, tuple)
        or len(color) != 3
        or any(not isinstance(c, int) or isinstance(c, bool) or not 0 <= c <= 255 for c in color)
    ):
        raise ValueError(f"{name} doit être un triplet d'entiers 0-255, reçu {color!r}")
    return color


def _check_unit(value: float, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} doit être un nombre entre 0 et 1, reçu {value!r}")
    return float(value)


def _check_buffer(pixels: bytes) -> int:
    if not isinstance(pixels, (bytes, bytearray)) or len(pixels) % 3 != 0:
        raise ValueError("pixels doit être un tampon RGB (bytes, multiple de 3)")
    return len(pixels) // 3


@dataclass(frozen=True)
class ChromaKeyParams:
    """Paramètres typés d'une incrustation par couleur (311/312/313/315)."""

    key_color: RGB = GREEN_SCREEN
    similarity: float = 0.25  # distance normalisée sous laquelle alpha -> 0
    blend: float = 0.10       # largeur du fondu du bord (0 = bord dur)
    despill: float = 0.5      # force de suppression du halo de la couleur clé

    def __post_init__(self) -> None:
        _check_rgb(self.key_color, "key_color")
        _check_unit(self.similarity, "similarity")
        _check_unit(self.blend, "blend")
        _check_unit(self.despill, "despill")


@dataclass(frozen=True)
class LumaKeyParams:
    """Paramètres typés d'un Luma Key (314)."""

    threshold: float = 0.5   # luminance normalisée de coupure
    softness: float = 0.1    # largeur du fondu autour du seuil
    invert: bool = False     # False : les zones sombres deviennent transparentes

    def __post_init__(self) -> None:
        _check_unit(self.threshold, "threshold")
        _check_unit(self.softness, "softness")
        if not isinstance(self.invert, bool):
            raise ValueError("invert doit être un booléen")


_MAX_DIST = math.sqrt(3 * 255 * 255)


def _alpha_from_distance(distance: float, similarity: float, blend: float) -> int:
    """Distance normalisée -> alpha 0-255 (0 près de la couleur clé)."""
    if blend <= 0.0:
        return 0 if distance <= similarity else 255
    t = (distance - similarity) / blend
    if t <= 0.0:
        return 0
    if t >= 1.0:
        return 255
    return round(255 * t)


def chroma_key_alpha(pixels: bytes, params: ChromaKeyParams) -> bytes:
    """Masque alpha d'une incrustation par couleur (Chroma Key / fond vert/bleu)."""
    count = _check_buffer(pixels)
    kr, kg, kb = params.key_color
    out = bytearray(count)
    for i in range(count):
        r, g, b = pixels[3 * i], pixels[3 * i + 1], pixels[3 * i + 2]
        dist = math.sqrt((r - kr) ** 2 + (g - kg) ** 2 + (b - kb) ** 2) / _MAX_DIST
        out[i] = _alpha_from_distance(dist, params.similarity, params.blend)
    return bytes(out)


def green_screen_alpha(pixels: bytes, similarity: float = 0.25, blend: float = 0.10) -> bytes:
    """Préréglage fond vert (311)."""
    return chroma_key_alpha(pixels, ChromaKeyParams(GREEN_SCREEN, similarity, blend))


def blue_screen_alpha(pixels: bytes, similarity: float = 0.25, blend: float = 0.10) -> bytes:
    """Préréglage fond bleu (312)."""
    return chroma_key_alpha(pixels, ChromaKeyParams(BLUE_SCREEN, similarity, blend))


def luminance(r: int, g: int, b: int) -> float:
    """Luminance Rec. 709 normalisée 0-1."""
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


def luma_key_alpha(pixels: bytes, params: LumaKeyParams) -> bytes:
    """Masque alpha d'un Luma Key (314) : transparence selon la luminance."""
    count = _check_buffer(pixels)
    out = bytearray(count)
    for i in range(count):
        lum = luminance(pixels[3 * i], pixels[3 * i + 1], pixels[3 * i + 2])
        level = 1.0 - lum if params.invert else lum
        # level >= threshold -> opaque ; fondu de `softness` sous le seuil
        if params.softness <= 0.0:
            out[i] = 255 if level >= params.threshold else 0
        else:
            t = (level - (params.threshold - params.softness)) / params.softness
            out[i] = 0 if t <= 0.0 else 255 if t >= 1.0 else round(255 * t)
    return bytes(out)


def despill_pixel(pixel: RGB, key_color: RGB, strength: float) -> RGB:
    """Réduit le halo (spill) de la couleur clé sur un pixel de bord."""
    _check_rgb(pixel, "pixel")
    _check_rgb(key_color, "key_color")
    _check_unit(strength, "strength")
    dominant = max(range(3), key=lambda c: key_color[c])
    others = [c for c in range(3) if c != dominant]
    cap = max(pixel[c] for c in others)
    if pixel[dominant] <= cap:
        return pixel
    reduced = round(pixel[dominant] - strength * (pixel[dominant] - cap))
    result = list(pixel)
    result[dominant] = reduced
    return (result[0], result[1], result[2])


def remove_color(pixels: bytes, color: RGB, similarity: float = 0.15,
                 blend: float = 0.05, despill: float = 0.8) -> bytes:
    """Suppression d'une couleur (316) : RGBA, couleur rendue transparente + despill."""
    count = _check_buffer(pixels)
    params = ChromaKeyParams(color, similarity, blend, despill)
    alpha = chroma_key_alpha(pixels, params)
    out = bytearray(count * 4)
    for i in range(count):
        r, g, b = pixels[3 * i], pixels[3 * i + 1], pixels[3 * i + 2]
        if 0 < alpha[i] < 255 and despill > 0.0:
            r, g, b = despill_pixel((r, g, b), color, despill)
        out[4 * i:4 * i + 4] = bytes((r, g, b, alpha[i]))
    return bytes(out)


def composite_over(foreground_rgba: bytes, background_rgb: bytes) -> bytes:
    """Compose un premier plan RGBA sur un fond RGB de même taille -> RGB."""
    if len(foreground_rgba) % 4 != 0 or len(background_rgb) != len(foreground_rgba) // 4 * 3:
        raise ValueError("tailles incompatibles : RGBA et RGB doivent couvrir les mêmes pixels")
    count = len(foreground_rgba) // 4
    out = bytearray(count * 3)
    for i in range(count):
        a = foreground_rgba[4 * i + 3] / 255.0
        for c in range(3):
            fg = foreground_rgba[4 * i + c]
            bg = background_rgb[3 * i + c]
            out[3 * i + c] = round(fg * a + bg * (1.0 - a))
    return bytes(out)


def apply_alpha(pixels: bytes, alpha: bytes) -> bytes:
    """RGB + masque alpha -> RGBA."""
    count = _check_buffer(pixels)
    if len(alpha) != count:
        raise ValueError("le masque alpha doit avoir un octet par pixel")
    out = bytearray(count * 4)
    for i in range(count):
        out[4 * i:4 * i + 3] = pixels[3 * i:3 * i + 3]
        out[4 * i + 3] = alpha[i]
    return bytes(out)
