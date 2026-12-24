"""Candidate 342 — animation 2D, trajectoire y non monotone.

Porte de régression du harnais vague 40
(``docs/catalogue/vague40/harnais-342-animation-2d.py``, voie IA
complète) : objet 2D barre 128x24 sur fond noir, keyframes
y +0,15 -> -0,18 -> +0,15 (monte puis redescend) + x + rotation
0 -> 60 deg + opacity 1 -> 0,45 + scale 0,8 -> 1,2, toutes
``ease_in_out``, rendues par ``keyframe_render`` (aucun ``geq``).
Mesures pixels : centroïde cy non monotone, angle d'axe principal,
luminance ; no-op statique ; négatifs refusés à la validation,
avant approbation. Shape layer natif/path : non prouvé ici
(candidate 339). Promotion matrice bloquée (D1 + déploiement +
retest Claude), ce test ne compte rien.
"""
from __future__ import annotations

import math
import subprocess
import unittest
from fractions import Fraction

from yourcut.mcp.filmcraft_text_ops import validate_keyframe_operations
from yourcut.mcp.keyframe_render import keyframe_filters, sample_keyframes

W = H = 320
FPS = Fraction(10, 1)
KEYFRAMES = {
    "y": [(0.0, 0.15, "ease_in_out"), (1.0, -0.18, "ease_in_out"),
          (2.0, 0.15, "ease_in_out")],
    "x": [(0.0, -0.10, "ease_in_out"), (2.0, 0.10, "ease_in_out")],
    "rotation": [(0.0, 0.0, "ease_in_out"),
                 (2.0, 60.0, "ease_in_out")],
    "opacity": [(0.0, 1.0, "ease_in_out"),
                (2.0, 0.45, "ease_in_out")],
    "scale": [(0.0, 0.8, "ease_in_out"), (2.0, 1.2, "ease_in_out")],
}
INSTANTS = [0, 5, 10, 15, 19]


def _mesure(frame: bytes) -> dict:
    pts, reds = [], []
    for i in range(0, len(frame), 3):
        if frame[i] > 50:
            px = i // 3
            pts.append((px % W, px // W))
            reds.append(frame[i])
    assert pts, "objet 2D introuvable"
    cx = sum(x for x, _ in pts) / len(pts)
    cy = sum(y for _, y in pts) / len(pts)
    sxx = sum((x - cx) ** 2 for x, _ in pts) / len(pts)
    syy = sum((y - cy) ** 2 for _, y in pts) / len(pts)
    sxy = sum((x - cx) * (y - cy) for x, y in pts) / len(pts)
    angle = math.degrees(0.5 * math.atan2(2 * sxy, sxx - syy))
    if angle < 0:
        angle += 180.0
    reds.sort()
    return {"cx": cx, "cy": cy, "angle": angle, "aire": len(pts),
            "lum": reds[3 * len(reds) // 4]}


def _rendu(keyframes) -> list[dict]:
    chain = keyframe_filters(keyframes, W, H, 2.0, FPS, "kf342")
    vf = ",".join(chain) if chain else "null"
    proc = subprocess.run(
        ["ffmpeg", "-v", "error",
         "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r=10:d=2",
         "-f", "lavfi", "-i", "color=c=white:s=128x24:r=10:d=2",
         "-filter_complex",
         f"[0][1]overlay=x=96:y=148,{vf},format=rgb24",
         "-f", "rawvideo", "-"],
        check=True, capture_output=True, timeout=120)
    size = W * H * 3
    frames = [proc.stdout[i * size:(i + 1) * size]
              for i in range(len(proc.stdout) // size)]
    assert len(frames) >= 20, len(frames)
    return [_mesure(frames[i]) for i in INSTANTS]


class TestAnimation2d342(unittest.TestCase):
    def test_chaine_sans_geq(self):
        chain = keyframe_filters(KEYFRAMES, W, H, 2.0, FPS, "kf342")
        self.assertTrue(chain)
        self.assertNotIn("geq", ",".join(chain))

    def test_y_echantillonne_non_monotone(self):
        ys = [sample_keyframes(KEYFRAMES["y"], t / 10)
              for t in INSTANTS]
        self.assertAlmostEqual(ys[0], 0.15)
        self.assertAlmostEqual(ys[2], -0.18)
        self.assertLess(ys[1], ys[0])
        self.assertGreater(ys[3], ys[2])
        self.assertGreater(ys[4], 0.10)

    def test_rendu_trajectoire_rotation_opacity(self):
        m = _rendu(KEYFRAMES)
        # Monte puis redescend : cy chute puis remonte franchement.
        self.assertGreater(m[0]["cy"] - m[2]["cy"], 60)
        self.assertGreater(m[4]["cy"] - m[2]["cy"], 60)
        self.assertLess(m[1]["cy"], m[0]["cy"])
        self.assertGreater(m[3]["cy"], m[2]["cy"])
        # Rotation et opacity intermédiaires mesurées, pas seulement
        # aux extrémités.
        self.assertTrue(20 < m[2]["angle"] < 40, m)
        self.assertGreater(m[4]["angle"], 50)
        self.assertTrue(150 < m[2]["lum"] < 220, m)
        self.assertLess(m[4]["lum"], 150)

    def test_noop_objet_statique(self):
        for m in _rendu({}):
            self.assertAlmostEqual(m["cx"], 159.5, delta=2)
            self.assertAlmostEqual(m["cy"], 159.5, delta=2)
            self.assertLessEqual(m["angle"], 2)
            self.assertGreater(m["lum"], 240)

    def test_negatifs_refuses_avant_approbation(self):
        negatifs = [
            {"property": "y", "at_ms": 0, "value": 2.5},
            {"property": "rotation", "at_ms": 0, "value": 400},
            {"property": "opacity", "at_ms": 0, "value": -0.1},
            {"property": "y", "at_ms": 3000, "value": 0.0},
            {"property": "y", "at_ms": 0, "value": 0.1,
             "interpolation": "spring"},
            {"property": "intensity", "at_ms": 0, "value": 0.5},
        ]
        for neg in negatifs:
            with self.assertRaises(Exception, msg=str(neg)):
                validate_keyframe_operations(
                    [neg], effect_id="fx_342", clip_id="clip_2",
                    clip_duration_ms=2000)


if __name__ == "__main__":
    unittest.main()
