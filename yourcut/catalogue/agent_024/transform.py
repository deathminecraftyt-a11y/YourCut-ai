"""Logique pure de transformation d'image (agent 024, ids 203-211).

Aucun shell, aucun accès fichier/réseau : calcule uniquement des paramètres
typés et une matrice affine 2D que le moteur de rendu (FFmpeg/MLT interne)
appliquera plus tard. asset_id seulement, jamais de chemin.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _finite(name: str, v: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} doit être un nombre fini")
    return float(v)


def _unit(name: str, v: float) -> float:
    v = _finite(name, v)
    if not 0.0 <= v <= 1.0:
        raise ValueError(f"{name} doit être dans [0, 1]")
    return v


@dataclass(frozen=True)
class Transform:
    asset_id: str
    rotation_deg: float = 0.0          # 203
    scale_x: float = 1.0               # 204 (uniforme si scale_y absent)
    scale_y: float | None = None
    crop_left: float = 0.0             # 205 fractions [0,1)
    crop_top: float = 0.0
    crop_right: float = 0.0
    crop_bottom: float = 0.0
    zoom: float = 1.0                  # 206 facteur > 0
    position_x: float = 0.5            # 208 centre normalisé [0,1] (peut déborder via allow_overflow)
    position_y: float = 0.5
    anchor_x: float = 0.5              # 209 ancrage normalisé dans la source
    anchor_y: float = 0.5
    pivot_x: float = 0.5               # 210 pivot normalisé (défaut = ancrage)
    pivot_y: float = 0.5
    flip_horizontal: bool = False      # 211

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not _ASSET_RE.match(self.asset_id):
            raise ValueError("asset_id invalide (identifiant seulement, aucun chemin)")
        _finite("rotation_deg", self.rotation_deg)
        if not -3600.0 <= self.rotation_deg <= 3600.0:
            raise ValueError("rotation_deg hors [-3600, 3600]")
        for n in ("scale_x", "zoom"):
            if not 0.01 <= _finite(n, getattr(self, n)) <= 10.0:
                raise ValueError(f"{n} hors [0.01, 10]")
        if self.scale_y is not None and not 0.01 <= _finite("scale_y", self.scale_y) <= 10.0:
            raise ValueError("scale_y hors [0.01, 10]")
        for n in ("crop_left", "crop_top", "crop_right", "crop_bottom"):
            _unit(n, getattr(self, n))
        if self.crop_left + self.crop_right >= 1.0 or self.crop_top + self.crop_bottom >= 1.0:
            raise ValueError("recadrage vide : fractions opposées >= 1")
        for n in ("position_x", "position_y"):
            if not -1.0 <= _finite(n, getattr(self, n)) <= 2.0:
                raise ValueError(f"{n} hors [-1, 2]")
        for n in ("anchor_x", "anchor_y", "pivot_x", "pivot_y"):
            _unit(n, getattr(self, n))
        if not isinstance(self.flip_horizontal, bool):
            raise TypeError("flip_horizontal doit être booléen")

    @property
    def sy(self) -> float:
        return self.scale_x if self.scale_y is None else self.scale_y

    def crop_rect(self, width: int, height: int) -> tuple[int, int, int, int]:
        """Rectangle de recadrage en pixels (x, y, w, h), au moins 1x1."""
        if width <= 0 or height <= 0:
            raise ValueError("dimensions source > 0 requises")
        x = round(self.crop_left * width); y = round(self.crop_top * height)
        w = max(1, round((1 - self.crop_left - self.crop_right) * width))
        h = max(1, round((1 - self.crop_top - self.crop_bottom) * height))
        return x, y, min(w, width - x), min(h, height - y)

    def affine(self, src_w: int, src_h: int, frame_w: int, frame_h: int,
               zoom_factor: float | None = None) -> tuple[float, float, float, float, float, float]:
        """Matrice (a,b,c,d,e,f) : x' = a*x + c*y + e ; y' = b*x + d*y + f.

        Le point pivot de la source recadrée est placé à position (normalisée
        dans le cadre) ; rotation/échelle/zoom/flip s'appliquent autour du pivot.
        L'ancrage décale le point de référence avant pivot (anchor-pivot).
        """
        if min(src_w, src_h, frame_w, frame_h) <= 0:
            raise ValueError("dimensions > 0 requises")
        z = self.zoom if zoom_factor is None else _finite("zoom_factor", zoom_factor)
        if not 0.01 <= z <= 10.0:
            raise ValueError("zoom_factor hors [0.01, 10]")
        _, _, cw, ch = self.crop_rect(src_w, src_h)
        sx = self.scale_x * z * (-1.0 if self.flip_horizontal else 1.0)
        sy = self.sy * z
        th = math.radians(self.rotation_deg)
        cos_t, sin_t = math.cos(th), math.sin(th)
        a, b = cos_t * sx, sin_t * sx
        c, d = -sin_t * sy, cos_t * sy
        # point source de référence : pivot + (ancrage - pivot) = ancrage effectif
        px = self.pivot_x * cw + (self.anchor_x - self.pivot_x) * cw
        py = self.pivot_y * ch + (self.anchor_y - self.pivot_y) * ch
        tx, ty = self.position_x * frame_w, self.position_y * frame_h
        e = tx - (a * px + c * py)
        f = ty - (b * px + d * py)
        return a, b, c, d, e, f

    def apply(self, x: float, y: float, src_w: int, src_h: int,
              frame_w: int, frame_h: int, zoom_factor: float | None = None) -> tuple[float, float]:
        a, b, c, d, e, f = self.affine(src_w, src_h, frame_w, frame_h, zoom_factor)
        return a * x + c * y + e, b * x + d * y + f


def progressive_zoom(zoom_from: float, zoom_to: float, t: float,
                     easing: str = "linear") -> float:
    """207 : zoom progressif interpolé, t normalisé [0,1], bornes exactes."""
    for n, v in (("zoom_from", zoom_from), ("zoom_to", zoom_to)):
        if not 0.01 <= _finite(n, v) <= 10.0:
            raise ValueError(f"{n} hors [0.01, 10]")
    t = _unit("t", t)
    if easing == "linear":
        k = t
    elif easing == "ease_in_out":  # smoothstep
        k = t * t * (3 - 2 * t)
    elif easing == "hold":
        k = 0.0 if t < 1.0 else 1.0
    else:
        raise ValueError("easing: linear | ease_in_out | hold")
    if k == 0.0:
        return float(zoom_from)
    if k == 1.0:
        return float(zoom_to)
    # interpolation géométrique : vitesse de zoom perçue constante
    return math.exp(math.log(zoom_from) + (math.log(zoom_to) - math.log(zoom_from)) * k)
