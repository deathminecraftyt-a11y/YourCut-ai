"""Candidate 338 — animation de vidéos, branchement honnête (vague 40).

Preuve discriminante des voisins 337 (pan/zoom procédural sur image
fixe) et 300 (masque procédural) : les keyframes combinées
x + scale + opacity, posées par ``yourcut.keyframe_set`` (opération
core ``keyframe.set``, déjà branchée, delta dispatch nul), sont
rendues sur un clip **en mouvement** — le marqueur blanc du clip
source descend tout seul (mouvement orthogonal, axe y), pendant que
les keyframes déplacent le centroïde en x, agrandissent l'aire et
éteignent la luminance selon une courbe ``ease_out`` explicite,
mesurée à 5 instants et distinguée de la droite linéaire.
Aucun motif ``geq`` : la chaîne produite est scale/pad/crop +
sendcmd/colorchannelmixer (``keyframe_render``).

Contrôle no-op : le même clip sans keyframes garde centroïde x,
aire et luminance constants pendant que y bouge (le clip bouge,
l'animation est absente). Négatifs : valeurs hors bornes,
interpolation inconnue (``spring`` n'existe pas dans le modèle :
aucun overshoot inventé) et propriété non rendue refusées dès la
pose, avant approbation.

Ce test ne promeut aucune ligne de matrice : promotion et comptage
restent bloqués par D1 + déploiement prouvé + retest Claude
(checkpoint cycle 10). Harnais voie IA complète (CLI, plan approuvé,
rendu) : ``docs/catalogue/vague40/harnais-338-animation-videos.py``.

Lancer : python3 -m unittest yourcut.mcp.tests.test_animation_video_338 -v
"""

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.core.operations import Operation, OperationValidationError
from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.keyframe_render import keyframe_filters, sample_keyframes

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
# Instants mesurés (fps 10, clip 2 s) et progression ease_out attendue.
INSTANTS = [(0, 0.0), (5, 0.5), (10, 1.0), (15, 1.5), (19, 1.9)]


def _ease_out(u):
    return 1.0 - (1.0 - u) * (1.0 - u)


def kf(ticks_s, value_milli, interpolation="ease_out"):
    return {"ticks": int(ticks_s * TICKS), "value_milli": value_milli,
            "interpolation": interpolation}


class NegatifsPoseTest(unittest.TestCase):
    """Refus dès keyframe.set, avant approbation (pas au rendu)."""

    def _pose(self, prop, value, interpolation="ease_out"):
        return Operation("keyframe.set", {
            "effect_id": "fx_1", "clip_id": "clip_1", "property": prop,
            "at_ms": 0, "value": value, "interpolation": interpolation})

    def test_hors_bornes_refuses(self):
        for prop, value in [("opacity", 1.5), ("x", 2.5), ("y", -2.5),
                            ("scale", 0), ("scale", 10.5),
                            ("rotation", 361)]:
            with self.assertRaises(OperationValidationError,
                                   msg=f"{prop}={value}"):
                self._pose(prop, value)

    def test_interpolation_inconnue_et_propriete_non_rendue(self):
        # Pas de ressort/overshoot dans le modèle : « spring » refuse,
        # on ne l'invente pas pour la preuve.
        with self.assertRaises(OperationValidationError):
            self._pose("x", 0.1, interpolation="spring")
        with self.assertRaises(OperationValidationError):
            self._pose("intensity", 0.5)
        with self.assertRaises(OperationValidationError):
            self._pose("gain_db", -3)

    def test_combinaison_valide_et_chaine_sans_geq(self):
        for prop, value in [("x", -0.15), ("scale", 0.6),
                            ("opacity", 1.0)]:
            self._pose(prop, value)  # ne lève pas
        chain = ",".join(keyframe_filters(
            {"x": [(0.0, -0.15, "ease_out"), (2.0, 0.15, "linear")],
             "scale": [(0.0, 0.6, "ease_out"), (2.0, 1.4, "linear")],
             "opacity": [(0.0, 1.0, "ease_out"), (2.0, 0.4, "linear")]},
            160, 160, 2.0, Fraction(10), "kf338"))
        self.assertNotIn("geq", chain)
        self.assertIn("eval=frame", chain)       # scale animé
        self.assertIn("crop=160:160:x=", chain)  # translation x animée
        self.assertIn("colorchannelmixer@kf338", chain)  # opacité
        # Courbe échantillonnée = ease_out, pas la droite.
        points = [(0.0, -0.15, "ease_out"), (2.0, 0.15, "linear")]
        self.assertAlmostEqual(sample_keyframes(points, 0.5),
                               -0.15 + 0.3 * 0.4375)
        self.assertGreater(sample_keyframes(points, 0.5), -0.075 + 0.03)


class _Ctx:
    job_id = "job_animation_338_test"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class ClipEnMouvementTest(unittest.TestCase):
    """Rendu réel : clip en mouvement, no-op puis x+scale+opacity."""

    def _render(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        src = bundle / "media" / "clip1.mp4"
        # Clip source EN MOUVEMENT : marqueur blanc 32x32 qui descend
        # seul (centre y 70 -> 102 en 2 s), x fixe à 80. Le mouvement
        # source est orthogonal (y) à la translation keyframée (x).
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error",
             "-f", "lavfi", "-i", "color=c=black:s=160x160:r=10:d=2",
             "-f", "lavfi", "-i", "color=c=white:s=32x32:r=10:d=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-filter_complex", "[0][1]overlay=x=64:y='54+16*t'[v]",
             "-map", "[v]", "-map", "2:a",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(src)],
            check=True, capture_output=True)
        clips = [
            {"id": "clip_1", "track": "V1", "asset": "asset_1",
             "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": 2 * TICKS, "speed": 1,
             "effects": [], "gain_db": 0},
            {"id": "clip_2", "track": "V1", "asset": "asset_1",
             "start_ticks": 2 * TICKS, "source_in_ticks": 0,
             "duration_ticks": 2 * TICKS, "speed": 1,
             "effects": ["fx_338"], "gain_db": 0},
        ]
        effects = [{"id": "fx_338", "engine": "yourcut",
                    "effect": "zoom", "effect_kind": "zoom",
                    "clip": "clip_2", "intensity": 0,
                    "params": {
                        "x": {"keyframes": [kf(0, -150), kf(2, 150)]},
                        "scale": {"keyframes": [kf(0, 600),
                                                kf(2, 1400)]},
                        "opacity": {"keyframes": [kf(0, 1000),
                                                  kf(2, 400)]}}}]
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Animation 338",
            "revision": 1,
            "settings": {"width": 160, "height": 160,
                         "fps": {"num": 10, "den": 1}},
            "documents": [],
            "assets": [{"id": "asset_1", "kind": "video",
                        "sha256": hashlib.sha256(
                            src.read_bytes()).hexdigest(),
                        "paths": ["media/clip1.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": clips}],
            "effects": effects, "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo", "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        rendered = bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        self.assertTrue(rendered.is_file(), result)
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(rendered),
             "-vf", "format=rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True)
        size = 160 * 160 * 3
        return [proc.stdout[i * size:(i + 1) * size]
                for i in range(len(proc.stdout) // size)]

    @staticmethod
    def _mesure(frame):
        """Centroïde, aire, luminance cœur (p75) du marqueur (>50).

        La moyenne inclurait les pixels de bord rééchantillonnés et
        compressés ; le 75e percentile mesure le plateau du marqueur,
        c'est-à-dire l'opacité appliquée.
        """
        xs = ys = count = 0
        reds = []
        for i in range(0, len(frame), 3):
            if frame[i] > 50:
                px = i // 3
                xs += px % 160
                ys += px // 160
                reds.append(frame[i])
                count += 1
        assert count, "marqueur introuvable"
        reds.sort()
        return xs / count, ys / count, count, reds[3 * count // 4]

    def test_noop_puis_animation_combinee_ease_out(self):
        frames = self._render()
        self.assertGreaterEqual(len(frames), 39, len(frames))
        noop = [self._mesure(frames[i]) for i, _t in INSTANTS]
        anime = [self._mesure(frames[20 + i]) for i, _t in INSTANTS]
        # No-op nul : x/aire/luminance constants, mais y descend
        # (preuve que le clip source bouge sans les keyframes).
        for cx, _cy, area, lum in noop:
            self.assertAlmostEqual(cx, 79.5, delta=2.0)
            self.assertAlmostEqual(area, 1024, delta=80)
            self.assertGreater(lum, 240)
        self.assertGreater(noop[-1][1] - noop[0][1], 25, noop)
        # Animé : chaque instant suit la courbe ease_out annoncée.
        for (cx, cy, area, lum), (_i, t) in zip(anime, INSTANTS):
            p = _ease_out(t / 2.0)
            scale = 0.6 + 0.8 * p
            self.assertAlmostEqual(cx, 56 + 48 * p, delta=4.0,
                                   msg=f"x t={t}: {cx}")
            self.assertAlmostEqual(area, (32 * scale) ** 2,
                                   delta=0.18 * (32 * scale) ** 2,
                                   msg=f"aire t={t}: {area}")
            self.assertAlmostEqual(lum, 255 * (1 - 0.6 * p), delta=22,
                                   msg=f"luminance t={t}: {lum}")
            # Le mouvement source (y) reste visible sous l'animation.
            self.assertAlmostEqual(
                cy, 80 + (70 + 16 * t - 80) * scale, delta=5.0,
                msg=f"y t={t}: {cy}")
        # Easing mesuré, pas linéaire : progression inférée du
        # centroïde x à u=0,25 vaut ~0,44 (ease_out), loin de 0,25.
        p_infere = (anime[1][0] - 56) / 48
        self.assertTrue(0.35 < p_infere < 0.53, p_infere)
        # Incréments décroissants (arrivée lente), aucun overshoot :
        # le centroïde ne dépasse jamais sa cible finale.
        pas = [b[0] - a[0] for a, b in zip(anime, anime[1:])]
        self.assertTrue(all(s > 0 for s in pas), pas)
        self.assertGreater(pas[0], pas[-1] * 3, pas)
        self.assertLessEqual(anime[-1][0], 104 + 4, anime[-1])


if __name__ == "__main__":
    unittest.main()
