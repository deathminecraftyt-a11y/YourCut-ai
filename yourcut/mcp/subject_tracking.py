"""Tracking sujet + recentrage après zoom/shake (problème P2-10).

Constat 2026-12-22 (edit Gojo) : aucun tracking sujet/visage, cadrage
centré seulement ; après zoom/shake le sujet dérive hors centre.

Ce qui est implémenté ici, sans modèle téléchargé ni dépendance
lourde (pas d'OpenCV/MediaPipe dans l'environnement) :

- tracking par template en corrélation normalisée (NCC, FFT numpy),
  amorcé par une boîte sujet explicite ``seed_box`` en coordonnées
  normalisées source (x, y, w, h dans [0, 1]) — c'est le geste
  « désigner le sujet » d'un monteur, faisable par une IA depuis une
  frame de preview. Template fixe (pas de mise à jour = pas de
  dérive silencieuse), recherche bornée autour de la position
  précédente ;
- confiance = pic NCC. Skill ``yourcut-short-edit-pro`` : confiance
  ≥ 0,75, deadzone reframe ±40-70 px, lissage 5-11 frames. Sous le
  seuil, la position est tenue (``held``) et comptée ; si la part de
  frames perdues dépasse ``max_lost_ratio``, refus honnête plutôt
  qu'un recentrage inventé ;
- recentrage : offsets de crop lissés, deadzone, clampés à la marge
  d'overscan, exprimés en filtre FFmpeg ``scale`` + ``crop`` à
  expression piecewise-linéaire (aucun fichier sendcmd à gérer).

Refus honnêtes (jamais de faux tracking) :
- pas de ``seed_box`` : la détection automatique visage/sujet exige
  un modèle libre léger (YuNet/Haar OpenCV, MediaPipe) absent de
  l'environnement — refus typé ``tracking_seed_required`` avec la
  marche à suivre, pas de centre inventé présenté comme tracking ;
- template plat (variance ~0) : rien à suivre, refus ;
- confiance insuffisante sur trop de frames : refus avec chiffres.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

__all__ = ["TrackingError", "TrackPoint", "TrackingResult",
           "TemplateTracker", "track_frames", "recenter_offsets",
           "crop_filter", "DEFAULT_MIN_CONFIDENCE"]

# Skill yourcut-short-edit-pro (references/effets.md) : confiance
# tracking ≥ 0,75, deadzone ±40-70 px, lissage 5-11 frames.
DEFAULT_MIN_CONFIDENCE = 0.75
DEFAULT_DEADZONE_PX = 55.0       # à 1080 px de large, milieu 40-70
DEFAULT_SMOOTH_FRAMES = 7        # milieu 5-11
DEFAULT_OVERSCAN = 1.18
MAX_LOST_RATIO = 0.35


class TrackingError(Exception):
    """Refus typé du tracking : ``code`` stable, message FR."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class TrackPoint:
    t: float                 # secondes, relatif au début du clip
    cx: float                # centre sujet normalisé source [0, 1]
    cy: float
    confidence: float        # pic NCC [-1, 1]
    held: bool = False       # position tenue (confiance < seuil)


@dataclass(frozen=True)
class TrackingResult:
    points: tuple[TrackPoint, ...]
    lost_ratio: float
    mean_confidence: float

    def report_fr(self) -> str:
        return (f"{len(self.points)} frames suivies, confiance "
                f"moyenne {self.mean_confidence:.2f}, frames "
                f"perdues/tenues {self.lost_ratio:.0%}")


def _validate_seed(seed_box) -> tuple[float, float, float, float]:
    if seed_box is None:
        raise TrackingError(
            "tracking_seed_required",
            "Tracking sujet : seed_box (x, y, w, h normalisés "
            "source) requis. La détection automatique visage/sujet "
            "exige un modèle libre léger (YuNet/Haar OpenCV ou "
            "MediaPipe) absent de cet environnement : refus honnête "
            "plutôt qu'un centre inventé. Désigner le sujet sur une "
            "frame de preview, puis relancer.")
    try:
        x, y, w, h = (float(v) for v in seed_box)
    except (TypeError, ValueError):
        raise TrackingError(
            "invalid_argument",
            "seed_box : (x, y, w, h) numériques requis.") from None
    if not all(math.isfinite(v) for v in (x, y, w, h)) \
            or not 0 <= x < 1 or not 0 <= y < 1 \
            or not 0.02 <= w <= 0.9 or not 0.02 <= h <= 0.9 \
            or x + w > 1.001 or y + h > 1.001:
        raise TrackingError(
            "invalid_argument",
            "seed_box hors bornes : 0 ≤ x, y < 1, "
            "0,02 ≤ w, h ≤ 0,9, boîte dans le cadre.")
    return x, y, w, h


class TemplateTracker:
    """Suivi NCC frame par frame (flux, mémoire bornée).

    ``frame`` : tableau 2D niveaux de gris (uint8 ou float), taille
    constante. La première frame amorce le template depuis
    ``seed_box`` ; les suivantes cherchent le pic NCC dans une
    fenêtre bornée autour du centre précédent.
    """

    def __init__(self, seed_box, *, min_confidence: float =
                 DEFAULT_MIN_CONFIDENCE,
                 search_radius_frac: float = 0.20):
        self.seed = _validate_seed(seed_box)
        if not 0.3 <= min_confidence <= 0.99:
            raise TrackingError(
                "invalid_argument",
                "min_confidence hors [0,3 ; 0,99].")
        self.min_confidence = float(min_confidence)
        self.search_radius_frac = min(0.45, max(
            0.05, float(search_radius_frac)))
        self._template: Optional[np.ndarray] = None
        self._tpl_norm = 0.0
        self._cx = self.seed[0] + self.seed[2] / 2
        self._cy = self.seed[1] + self.seed[3] / 2
        self._shape: Optional[tuple[int, int]] = None

    def _init_template(self, frame: np.ndarray) -> None:
        fh, fw = frame.shape
        x, y, w, h = self.seed
        x0, y0 = int(round(x * fw)), int(round(y * fh))
        x1 = max(x0 + 4, int(round((x + w) * fw)))
        y1 = max(y0 + 4, int(round((y + h) * fh)))
        patch = frame[y0:y1, x0:x1].astype(np.float64)
        patch = patch - patch.mean()
        norm = float(np.sqrt((patch * patch).sum()))
        if norm < 1e-6:
            raise TrackingError(
                "render_not_supported",
                "Tracking sujet : zone seed uniforme (variance "
                "nulle), rien à suivre — choisir une boîte sur le "
                "sujet avec du détail (visage, silhouette).")
        self._template = patch
        self._tpl_norm = norm
        self._shape = (fh, fw)

    def update(self, frame: np.ndarray, t: float) -> TrackPoint:
        frame = np.asarray(frame)
        if frame.ndim != 2:
            raise TrackingError("invalid_argument",
                                "frame 2D niveaux de gris requise")
        if self._template is None:
            self._init_template(frame)
            return TrackPoint(t=t, cx=self._cx, cy=self._cy,
                              confidence=1.0)
        fh, fw = frame.shape
        if (fh, fw) != self._shape:
            raise TrackingError(
                "invalid_argument",
                "taille de frame variable pendant le tracking")
        th, tw = self._template.shape
        # Fenêtre de recherche bornée autour du centre précédent.
        rx = max(tw, int(self.search_radius_frac * fw))
        ry = max(th, int(self.search_radius_frac * fh))
        ccx, ccy = self._cx * fw, self._cy * fh
        x0 = max(0, int(ccx - rx - tw // 2))
        y0 = max(0, int(ccy - ry - th // 2))
        x1 = min(fw, int(ccx + rx + tw // 2) + 1)
        y1 = min(fh, int(ccy + ry + th // 2) + 1)
        region = frame[y0:y1, x0:x1].astype(np.float64)
        if region.shape[0] < th or region.shape[1] < tw:
            return TrackPoint(t=t, cx=self._cx, cy=self._cy,
                              confidence=0.0, held=True)
        # Corrélation croisée par FFT (template renversé).
        corr = np.fft.irfft2(
            np.fft.rfft2(region)
            * np.fft.rfft2(self._template[::-1, ::-1],
                           s=region.shape),
            s=region.shape)
        # corr[i, j] = somme region[i-th+1:i+1, j-tw+1:j+1] * tpl
        # pour i >= th-1, j >= tw-1. Normalisation locale via
        # sommes intégrales (moyenne/énergie de chaque fenêtre).
        integral = np.zeros((region.shape[0] + 1,
                             region.shape[1] + 1))
        integral[1:, 1:] = np.cumsum(np.cumsum(region, 0), 1)
        integral2 = np.zeros_like(integral)
        integral2[1:, 1:] = np.cumsum(np.cumsum(region * region, 0), 1)

        def window_sum(tab):
            return (tab[th:, tw:] - tab[:-th, tw:]
                    - tab[th:, :-tw] + tab[:-th, :-tw])

        n = float(th * tw)
        sums = window_sum(integral)
        energy = window_sum(integral2) - sums * sums / n
        # Le template est centré : corr fenêtre = cov * n / n.
        numer = corr[th - 1:, tw - 1:]
        denom = np.sqrt(np.maximum(energy, 0.0)) * self._tpl_norm
        with np.errstate(divide="ignore", invalid="ignore"):
            ncc = np.where(denom > 1e-9, numer / np.maximum(denom, 1e-9),
                           -1.0)
        peak = int(np.argmax(ncc))
        py, px = divmod(peak, ncc.shape[1])
        confidence = float(ncc[py, px])
        if confidence < self.min_confidence:
            return TrackPoint(t=t, cx=self._cx, cy=self._cy,
                              confidence=confidence, held=True)
        self._cx = (x0 + px + tw / 2) / fw
        self._cy = (y0 + py + th / 2) / fh
        return TrackPoint(t=t, cx=self._cx, cy=self._cy,
                          confidence=confidence)


def track_frames(frames: Sequence[np.ndarray], seed_box, *,
                 fps: float = 30.0,
                 min_confidence: float = DEFAULT_MIN_CONFIDENCE,
                 max_lost_ratio: float = MAX_LOST_RATIO
                 ) -> TrackingResult:
    """Suit le sujet sur une séquence de frames grises.

    Refuse si trop de frames sont perdues : un recentrage basé sur
    des positions tenues/inventées serait un faux succès.
    """
    if not frames:
        raise TrackingError("invalid_argument",
                            "aucune frame à suivre")
    tracker = TemplateTracker(seed_box,
                              min_confidence=min_confidence)
    points = tuple(tracker.update(frame, i / fps)
                   for i, frame in enumerate(frames))
    return _result_or_refuse(points, max_lost_ratio)


def _result_or_refuse(points, max_lost_ratio=MAX_LOST_RATIO):
    lost = sum(1 for p in points if p.held)
    lost_ratio = lost / len(points)
    mean_conf = float(np.mean([p.confidence for p in points]))
    if lost_ratio > max_lost_ratio:
        raise TrackingError(
            "render_not_supported",
            f"Tracking sujet perdu sur {lost}/{len(points)} frames "
            f"({lost_ratio:.0%} > {max_lost_ratio:.0%} tolérés, "
            f"confiance moyenne {mean_conf:.2f}) : recentrage "
            "refusé plutôt qu'inventé. Re-seeder sur le sujet, "
            "clip plus court, ou cadrage centré assumé.")
    return TrackingResult(points=tuple(points),
                          lost_ratio=lost_ratio,
                          mean_confidence=mean_conf)


def recenter_offsets(result: TrackingResult, width: int, height: int,
                     src_width: int, src_height: int, *,
                     overscan: float = DEFAULT_OVERSCAN,
                     deadzone_px: float = DEFAULT_DEADZONE_PX,
                     smooth_frames: int = DEFAULT_SMOOTH_FRAMES,
                     pre_zoom: float = 1.0,
                     fill: bool = False
                     ) -> list[tuple[float, float, float]]:
    """Offsets de crop (t, x, y) dans l'image overscannée.

    Le sujet est ramené au centre du canvas, sauf dans la deadzone
    (skill : ±40-70 px à 1080, lissage 5-11 frames) où le cadrage
    reste centré pour ne pas « pomper ». ``pre_zoom`` = zoom déjà
    appliqué avant le recentrage (zoom/punch) : le déplacement du
    sujet par rapport au centre est multiplié d'autant, c'est le
    « recentrer après zoom/shake ». ``fill`` = chaîne de base
    reframe_fill (cover) plutôt que fit+pad.
    """
    if not 1.02 <= overscan <= 1.6:
        raise TrackingError("invalid_argument",
                            "overscan hors [1,02 ; 1,6]")
    if not 0 <= deadzone_px <= 200:
        raise TrackingError("invalid_argument",
                            "deadzone_px hors [0 ; 200]")
    smooth = int(smooth_frames)
    if not 1 <= smooth <= 15:
        raise TrackingError("invalid_argument",
                            "smooth_frames hors [1 ; 15] "
                            "(skill : 5-11)")
    if fill:
        scale = max(width / src_width, height / src_height)
    else:
        scale = min(width / src_width, height / src_height)
    disp_w, disp_h = src_width * scale, src_height * scale
    pad_x, pad_y = (width - disp_w) / 2, (height - disp_h) / 2
    dead = deadzone_px * width / 1080.0
    margin_x = width * (overscan - 1)
    margin_y = height * (overscan - 1)
    raw: list[tuple[float, float, float]] = []
    for p in result.points:
        sx = pad_x + p.cx * disp_w
        sy = pad_y + p.cy * disp_h
        # Zoom amont : déplacement depuis le centre amplifié.
        sx = width / 2 + (sx - width / 2) * pre_zoom
        sy = height / 2 + (sy - height / 2) * pre_zoom
        dx = sx - width / 2
        dy = sy - height / 2
        if abs(dx) <= dead:
            dx = 0.0
        else:
            dx -= math.copysign(dead, dx)
        if abs(dy) <= dead:
            dy = 0.0
        else:
            dy -= math.copysign(dead, dy)
        # Origine de crop dans l'image overscannée.
        ox = min(max(margin_x / 2 + dx * overscan, 0.0), margin_x)
        oy = min(max(margin_y / 2 + dy * overscan, 0.0), margin_y)
        raw.append((p.t, ox, oy))
    if smooth > 1 and len(raw) > 2:
        half = smooth // 2
        smoothed = []
        for i, (t, _x, _y) in enumerate(raw):
            window = raw[max(0, i - half):i + half + 1]
            smoothed.append((t,
                             sum(w[1] for w in window) / len(window),
                             sum(w[2] for w in window) / len(window)))
        raw = smoothed
    return raw


def _simplify(offsets, *, tol_px: float = 1.5, max_points: int = 240,
              max_gap_s: float = 0.5):
    kept = [offsets[0]]
    for point in offsets[1:-1]:
        last = kept[-1]
        if abs(point[1] - last[1]) > tol_px \
                or abs(point[2] - last[2]) > tol_px \
                or point[0] - last[0] > max_gap_s:
            kept.append(point)
    if len(offsets) > 1:
        kept.append(offsets[-1])
    while len(kept) > max_points:
        kept = kept[::2] + ([] if kept[-1] is kept[::2][-1]
                            else [kept[-1]])
    return kept


def _piecewise(points, index: int) -> str:
    """Expression FFmpeg piecewise-linéaire en ``t`` (virgules
    échappées pour le filtergraph)."""
    if len(points) == 1:
        return f"{points[0][index]:.1f}"
    expr = f"{points[-1][index]:.1f}"
    for (t0, *rest0), (t1, *rest1) in zip(reversed(points[:-1]),
                                          reversed(points[1:])):
        v0 = (t0, *rest0)[index]
        v1 = (t1, *rest1)[index]
        if t1 - t0 < 1e-6:
            continue
        expr = (f"if(lt(t\\,{t1:.3f})\\,"
                f"{v0:.1f}+({v1 - v0:.1f})*(t-{t0:.3f})"
                f"/{t1 - t0:.3f}\\,{expr})")
    return expr


def crop_filter(offsets, width: int, height: int,
                overscan: float = DEFAULT_OVERSCAN) -> str:
    """Filtre ``scale`` overscan + ``crop`` recentré sujet.

    À placer après zoom/shake dans la chaîne du clip : il
    ré-overscanne puis recadre sur le sujet suivi.
    """
    if not offsets:
        raise TrackingError("invalid_argument", "offsets vides")
    points = _simplify(list(offsets))
    over_w = int(width * overscan) // 2 * 2
    over_h = int(height * overscan) // 2 * 2
    return (f"scale={over_w}:{over_h},crop={width}:{height}"
            f":x='{_piecewise(points, 1)}'"
            f":y='{_piecewise(points, 2)}',setsar=1")
