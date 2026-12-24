"""Candidate 340 — animation de logos, branchement honnête (vague 40).

Asset logo alpha réel du dépôt (``assets/logo/yourcut-logo-blanc.svg``,
Y Nova Cut blanc transparent, aucun tiers) + keyframes opacity/scale/x
``ease_out`` posées par ``yourcut.keyframe_set`` (déjà branché, delta
dispatch nul), rendues par ``keyframe_render`` sans ``geq``. La forme
alpha est mesurée (remplissage bbox << 1, coins transparents), pas un
rectangle procédural. Négatifs : keyframes hors bornes et interpolation
``spring`` refusées dès la pose ; SVG avec script non reconnu comme
image sûre au sniff. Harnais voie IA complète (import approuvé, plan
approuvé, rendu, 5 instants, no-op) :
``docs/catalogue/vague40/harnais-340-animation-logos.py``.

Limite honnête : overlay multi-pistes non modélisé au rendu local
(clips vidéo superposés refusés explicitement) — reveal plein cadre
prouvé, overlay à brancher. Ce test ne promeut aucune ligne : D1
555/1323 décidé, promotion après déploiement + retest Claude.

Lancer : python3 -m unittest yourcut.mcp.tests.test_animation_logo_340 -v
"""

import shutil
import subprocess
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.core.assets import _validate_text_payload, sniff_content
from yourcut.core.operations import Operation, OperationValidationError
from yourcut.mcp.keyframe_render import keyframe_filters

REPO = Path(__file__).resolve().parents[3]
LOGO = REPO / "assets/logo/yourcut-logo-blanc.svg"
HAS_FFMPEG = shutil.which("ffmpeg")


class NegatifsPoseTest(unittest.TestCase):
    def _pose(self, prop, value, interpolation="ease_out"):
        return Operation("keyframe.set", {
            "effect_id": "fx_340", "clip_id": "clip_2", "property": prop,
            "at_ms": 0, "value": value, "interpolation": interpolation})

    def test_hors_bornes_et_spring_refuses(self):
        for prop, value in [("opacity", 1.5), ("scale", 0), ("x", 2.5)]:
            with self.assertRaises(OperationValidationError,
                                   msg=f"{prop}={value}"):
                self._pose(prop, value)
        with self.assertRaises(OperationValidationError):
            self._pose("opacity", 0.5, interpolation="spring")

    def test_svg_avec_script_non_sain(self):
        sain = sniff_content(LOGO.read_bytes()[:65536])
        self.assertIsNotNone(sain)
        self.assertEqual(sain.format, "svg")
        # Le sniff reconnaît le format ; la validation fermée du
        # payload (appliquée au dépôt, prouvée par le harnais) refuse
        # le script.
        self.assertFalse(_validate_text_payload(
            "svg",
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            b"<script>alert(1)</script>"
            b'<rect width="10" height="10" fill="#fff"/></svg>'))


class ChaineEtFormeTest(unittest.TestCase):
    def test_chaine_reveal_sans_geq(self):
        chain = keyframe_filters(
            {"opacity": [(0.0, 0.0, "ease_out"), (2.0, 1.0, "ease_out")],
             "scale": [(0.0, 0.5, "ease_out"), (2.0, 1.0, "ease_out")],
             "x": [(0.0, -0.1, "ease_out"), (2.0, 0.0, "ease_out")]},
            320, 320, 2.0, Fraction(10, 1), "kf340")
        joined = ",".join(chain)
        self.assertNotIn("geq", joined)
        self.assertIn("colorchannelmixer@kf340", joined)

    @unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
    def test_forme_alpha_reelle_pas_rectangle(self):
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(LOGO),
             "-vf", "scale=256:256,format=rgba", "-frames:v", "1",
             "-f", "rawvideo", "-"],
            check=True, capture_output=True, timeout=60)
        frame = proc.stdout
        self.assertEqual(len(frame), 256 * 256 * 4)
        opaque = [(i // 4) % 256 for i in range(3, len(frame), 4)
                  if frame[i] > 128]
        ys = [(i // 4) // 256 for i in range(3, len(frame), 4)
              if frame[i] > 128]
        self.assertTrue(opaque)
        bw = max(opaque) - min(opaque) + 1
        bh = max(ys) - min(ys) + 1
        remplissage = len(opaque) / (bw * bh)
        # Y réel : ~0,34 mesuré ; un rectangle plein vaudrait ~1.
        self.assertLess(remplissage, 0.65)
        # Coins de l'image transparents (alpha 0), pas un fond plein.
        for x, y in [(0, 0), (255, 0), (0, 255), (255, 255)]:
            self.assertEqual(frame[(y * 256 + x) * 4 + 3], 0)


if __name__ == "__main__":
    unittest.main()
