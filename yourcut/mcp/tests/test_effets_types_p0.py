"""P0-4/5 : paramètres fins d'effets typés + keyframes x/y.

Problèmes §4-5 (edit Gojo 2026-12-22) : shake/punch/velocity/
reframe posables mais paramètres fins non modélisés (intensity
seule, overscan fixe 1,10×, velocity linéaire, reframe sans fond
flou), translation x/y refusée au rendu. Preuves : validation core
(bornes, hors kind, presets recette Nlox), pont bundle, schéma MCP,
et pixels de vrais rendus (shake bouge sans bord noir, punch pic
puis retour, velocity U ralentit au centre, reframe fond flou sans
letterbox, x/y déplacent le marqueur).

Lancer : python3 -m unittest yourcut.mcp.tests.test_effets_types_p0 -v
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import (
    EFFECT_PRESETS, AtomicHistory, Operation,
    OperationValidationError, resolve_effect_params,
    validate_effect_params)
from yourcut.mcp.effect_render import (
    punch_filters, shake_filters, velocity_audio_graph,
    velocity_profile, velocity_setpts, velocity_source_duration)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def effect_op(kind, **fine):
    return Operation("effect.add", {
        "effect_id": "fx_1", "clip_id": "clip_1",
        "effect_kind": kind, "intensity": 0.5, **fine})


class ValidationTest(unittest.TestCase):
    def test_presets_recette_nlox(self):
        self.assertEqual(
            validate_effect_params("shake",
                                   {"preset": "nlox_shake_medium"}),
            {"amplitude_px": 10.0, "frequency_hz": 14.0,
             "decay": 8.5, "seed": 0, "preset": "nlox_shake_medium"})
        punch = validate_effect_params(
            "punch_zoom", {"preset": "nlox_punch_drop"})
        self.assertEqual(punch["peak_pct"], 6.5)
        for preset, (kind, _params) in EFFECT_PRESETS.items():
            effect_op(kind, preset=preset)  # ne lève pas
        with self.assertRaises(OperationValidationError):
            effect_op("shake", preset="nlox_punch_drop")

    def test_parametres_valides_et_refus_clairs(self):
        effect_op("shake", amplitude_px=12, frequency_hz=18,
                  decay=9, seed=42)
        effect_op("velocity_curve", speed_from=1.6, speed_mid=0.45,
                  speed_to=1.6, curve="u")
        effect_op("velocity_curve", speed_from=0.5, speed_to=2,
                  curve="ease_in_out")
        effect_op("reframe_fill", reframe_mode="blur_fill",
                  blur_sigma=30, focal_x=0.5, focal_y=0.4)
        refus = [
            ("shake", {"peak_pct": 6}),          # hors kind
            ("shake", {"amplitude_px": 500}),    # hors bornes
            ("shake", {"seed": -1}),
            ("shake", {"seed": 1.5}),
            ("punch_zoom", {"peak_pct": 0}),
            ("velocity_curve", {"speed_mid": 0.5}),  # sans curve u
            ("velocity_curve", {"curve": "spring"}),
            ("reframe_fill", {"blur_sigma": 24}),    # sans blur_fill
            ("color", {"amplitude_px": 10}),
        ]
        for kind, fine in refus:
            with self.assertRaises(OperationValidationError,
                                   msg=(kind, fine)):
                effect_op(kind, **fine)

    def test_etat_porte_parametres_resolus(self):
        history = AtomicHistory()
        history.apply_batch("clip+fx", [
            Operation("clip.add", {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": "asset_1", "start_ms": 0,
                "duration_ms": 1000}),
            effect_op("shake", preset="nlox_shake_small", seed=7)])
        params = history.state["effects"]["fx_1"]["params"]
        self.assertEqual(params["amplitude_px"], 5.0)
        self.assertEqual(params["seed"], 7)

    def test_defauts_legacy_intensity(self):
        self.assertEqual(
            resolve_effect_params("shake", 0.5)["amplitude_px"], 22.0)
        self.assertEqual(
            resolve_effect_params("punch_zoom", 0.5)["peak_pct"], 22.5)
        vel = resolve_effect_params("velocity_curve", 0.5)
        self.assertEqual((vel["speed_from"], vel["speed_to"],
                          vel["curve"]), (1.5, 0.5, "linear"))
        self.assertEqual(
            resolve_effect_params("reframe_fill", 0.5)["reframe_mode"],
            "fill")

    def test_keyframe_xy_posable_gain_refuse_des_set(self):
        for prop, value in (("x", 0.25), ("y", -0.1)):
            Operation("keyframe.set", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": prop, "at_ms": 0, "value": value})
        for prop, value in (("gain_db", -3), ("intensity", 0.5)):
            with self.assertRaises(OperationValidationError) as ctx:
                Operation("keyframe.set", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": prop, "at_ms": 0, "value": value})
            self.assertIn("refus dès la pose", str(ctx.exception))


class FiltresTest(unittest.TestCase):
    def test_shake_overscan_proportionnel_et_seed(self):
        small = shake_filters(resolve_effect_params(
            "shake", 0.5, {"amplitude_px": 10}), 1080, 1920)
        big = shake_filters(resolve_effect_params(
            "shake", 0.5, {"amplitude_px": 40}), 1080, 1920)
        # Overscan proportionnel à l'amplitude, plus fixe 1,10×.
        self.assertIn("scale=1122:1994", small[0])
        self.assertNotEqual(small[0], big[0])
        self.assertGreater(int(big[0].split("=")[1].split(":")[0]),
                           1122)
        seed_a = shake_filters(resolve_effect_params(
            "shake", 0.5, {"seed": 1}), 1080, 1920)
        seed_b = shake_filters(resolve_effect_params(
            "shake", 0.5, {"seed": 2}), 1080, 1920)
        self.assertNotEqual(seed_a, seed_b)
        self.assertEqual(seed_a, shake_filters(resolve_effect_params(
            "shake", 0.5, {"seed": 1}), 1080, 1920))  # déterministe
        with self.assertRaises(ValueError):
            shake_filters(resolve_effect_params(
                "shake", 0.5, {"amplitude_px": 120}), 160, 160)

    def test_punch_pic_et_decay(self):
        chain = ",".join(punch_filters(resolve_effect_params(
            "punch_zoom", 0.5, {"preset": "nlox_punch_drop"}),
            1080, 1920))
        self.assertIn("0.0650*exp(-8.5000*t)", chain)

    def test_velocity_u_ease_et_audio(self):
        params = resolve_effect_params(
            "velocity_curve", 0.5, {"preset": "nlox_velocity_u"})
        profile = velocity_profile(params, 2.0)
        speeds = [(v0 + v1) / 2 for _t0, _t1, v0, v1, _s0, _s1
                  in profile]
        # Graph U : rapide aux bords, lent au centre.
        self.assertGreater(speeds[0], speeds[3])
        self.assertGreater(speeds[-1], speeds[3])
        self.assertAlmostEqual(
            velocity_source_duration(params, 2.0),
            sum((s1 - s0) for *_x, s0, s1 in profile))
        self.assertIn("((PTS-STARTPTS)*TB)",
                      velocity_setpts(params, 2.0))
        graph = velocity_audio_graph(params, 2.0, "0:a", "a0",
                                     ["apad"])
        self.assertIn("asplit=8", graph[0])
        self.assertIn("concat=n=8", graph[-1])
        ease = resolve_effect_params("velocity_curve", 0.5, {
            "speed_from": 0.5, "speed_to": 2.0, "curve": "ease_in"})
        speeds = [(v0 + v1) / 2
                  for _t0, _t1, v0, v1, _s0, _s1
                  in velocity_profile(ease, 2.0)]
        self.assertEqual(speeds, sorted(speeds))


class PontEtSchemaTest(unittest.TestCase):
    def test_pont_bundle_aller_retour_params(self):
        from yourcut.mcp.agent_loop import (
            _merge_state_into_doc, derive_state)
        doc = {
            "timelines": [{"id": "tl_1", "clips": [{
                "id": "clip_1", "track": "V1", "asset": "asset_1",
                "start_ticks": 0, "duration_ticks": TICKS,
                "source_in_ticks": 0, "effects": ["fx_1"]}]}],
            "effects": [{"id": "fx_1", "clip": "clip_1",
                         "effect_kind": "shake", "intensity": 0.5,
                         "params": {"intensity": 0.5,
                                    "preset": "nlox_shake_medium",
                                    "amplitude_px": 10.0,
                                    "frequency_hz": 14.0,
                                    "decay": 8.5, "seed": 3}}],
            "captions": []}
        state = derive_state(doc)
        self.assertEqual(
            state["effects"]["fx_1"]["params"]["seed"], 3)
        merged = _merge_state_into_doc(doc, state, 2, "test")
        params = merged["effects"][0]["params"]
        self.assertEqual(params["amplitude_px"], 10.0)
        self.assertEqual(params["preset"], "nlox_shake_medium")

    def test_schema_mcp_expose_parametres_fins(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        for name in ("yourcut.effect_add", "yourcut.effect_update"):
            spec = next(s for s in WRITE_TOOL_SPECS
                        if s["name"] == name)
            props = spec["inputSchema"]["properties"]
            for field in ("preset", "amplitude_px", "frequency_hz",
                          "decay", "seed", "peak_pct", "speed_from",
                          "speed_mid", "curve", "reframe_mode",
                          "blur_sigma", "focal_x"):
                self.assertIn(field, props, (name, field))


class _Ctx:
    job_id = "job_effets_types_test"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class RenderPixelsTest(unittest.TestCase):
    def render(self, source_filter, effects):
        from yourcut.mcp.jobs_render import RenderEngine
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        src = bundle / "media" / "clip1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             source_filter,
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(src)], check=True, capture_output=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Effets", "revision": 1,
            "settings": {"width": 160, "height": 160,
                         "fps": {"num": 10, "den": 1}},
            "documents": [],
            "assets": [{"id": "asset_1", "kind": "video",
                        "sha256": hashlib.sha256(
                            src.read_bytes()).hexdigest(),
                        "paths": ["media/clip1.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": [{
                               "id": "clip_1", "track": "V1",
                               "asset": "asset_1", "start_ticks": 0,
                               "source_in_ticks": 0,
                               "duration_ticks": 2 * TICKS,
                               "speed": 1,
                               "effects": [e["id"] for e in effects],
                               "gain_db": 0}]}],
            "effects": effects, "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        return bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")

    @staticmethod
    def frames(path):
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path),
             "-vf", "format=rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True)
        size = 160 * 160 * 3
        return [proc.stdout[i * size:(i + 1) * size]
                for i in range(len(proc.stdout) // size)]

    @staticmethod
    def white_centroid(frame):
        xs = ys = count = 0
        for y in range(160):
            for x in range(160):
                i = (y * 160 + x) * 3
                if frame[i] > 200 and frame[i + 1] > 200:
                    xs += x
                    ys += y
                    count += 1
        return (xs / count, ys / count, count) if count else (0, 0, 0)

    BOX = ("color=c=black:s=160x160:r=10:d=2,"
           "drawbox=x=60:y=60:w=40:h=40:color=white:t=fill")

    def test_keyframes_xy_deplacent_le_marqueur(self):
        def kf(value):
            return {"ticks": 0, "value_milli": value,
                    "interpolation": "linear"}
        path = self.render(self.BOX, [{
            "id": "fx_1", "effect_kind": "zoom", "intensity": 0,
            "params": {"intensity": 0,
                       "x": {"keyframes": [
                           kf(0),
                           {"ticks": 2 * TICKS, "value_milli": 250,
                            "interpolation": "linear"}]},
                       "y": {"keyframes": [
                           kf(0),
                           {"ticks": 2 * TICKS, "value_milli": 125,
                            "interpolation": "linear"}]}}}])
        frames = self.frames(path)
        x0, y0, _ = self.white_centroid(frames[0])
        x1, y1, _ = self.white_centroid(frames[-1])
        self.assertGreater(x1 - x0, 25)   # +0,25×160 = +40 px visé
        self.assertGreater(y1 - y0, 10)   # +0,125×160 = +20 px visé

    def test_shake_preset_bouge_sans_bord_noir(self):
        path = self.render(
            "testsrc2=size=160x160:rate=10:duration=2", [{
                "id": "fx_1", "effect_kind": "shake", "intensity": 0.5,
                "params": {"intensity": 0.5,
                           "preset": "nlox_shake_medium",
                           "amplitude_px": 20.0, "decay": 0.0,
                           "seed": 5}}])
        frames = self.frames(path)
        diff = sum(abs(a - b) for a, b in zip(frames[0], frames[3]))
        self.assertGreater(diff, 100000)  # ça bouge vraiment
        # Coins jamais noirs (overscan proportionnel).
        for frame in frames[:5]:
            for corner in (0, 159 * 3, 159 * 160 * 3,
                           (159 * 160 + 159) * 3):
                self.assertGreater(
                    sum(frame[corner:corner + 3]), 30)

    def test_punch_pic_puis_retour(self):
        path = self.render(self.BOX, [{
            "id": "fx_1", "effect_kind": "punch_zoom",
            "intensity": 0.5,
            "params": {"intensity": 0.5, "peak_pct": 60.0,
                       "decay": 3.0}}])
        frames = self.frames(path)
        _x, _y, area0 = self.white_centroid(frames[0])
        _x, _y, area_end = self.white_centroid(frames[-1])
        self.assertGreater(area0, area_end * 1.5)

    def test_velocity_u_duree_preservee_centre_lent(self):
        path = self.render(
            "testsrc2=size=160x160:rate=10:duration=4", [{
                "id": "fx_1", "effect_kind": "velocity_curve",
                "intensity": 0.5,
                "params": {"intensity": 0.5,
                           "preset": "nlox_velocity_u",
                           "speed_from": 1.6, "speed_mid": 0.45,
                           "speed_to": 1.6, "curve": "u"}}])
        frames = self.frames(path)
        self.assertGreaterEqual(len(frames), 18)  # ~2 s à 10 fps
        self.assertLessEqual(len(frames), 22)
        def diff(i, j):
            return sum(abs(a - b)
                       for a, b in zip(frames[i], frames[j]))
        # Centre (vitesse 0,45) bouge moins que le bord (1,6).
        self.assertLess(diff(9, 11), diff(0, 2))

    def test_reframe_fond_flou_sans_letterbox(self):
        # Source 160x80 rouge|bleu : fit centré, fond flou plein
        # cadre (coins colorés, pas de bandes noires), sujet net.
        path = self.render(
            "color=c=red:s=160x80:r=10:d=2,"
            "drawbox=x=80:y=0:w=80:h=80:color=blue:t=fill", [{
                "id": "fx_1", "effect_kind": "reframe_fill",
                "intensity": 0.5,
                "params": {"intensity": 0.5,
                           "preset": "nlox_reframe_blur",
                           "reframe_mode": "blur_fill",
                           "blur_sigma": 24.0}}])
        frame = self.frames(path)[5]
        def pixel(x, y):
            i = (y * 160 + x) * 3
            return frame[i], frame[i + 1], frame[i + 2]
        corner = pixel(5, 5)
        self.assertGreater(corner[0] + corner[2], 80)  # pas noir
        centre_left = pixel(40, 80)
        self.assertGreater(centre_left[0], 150)  # rouge net du sujet
        self.assertLess(centre_left[2], 80)


if __name__ == "__main__":
    unittest.main()


class PlanCanoniquePresetTest(unittest.TestCase):
    """Régression edit Gojo v3 : un preset shake en plan_preview
    cassait le hash canonique (params flottants non projetés)."""

    def test_preset_plan_canonique(self):
        from yourcut.mcp.write_path import (
            encode_operations, parse_operations,
            project_state_for_plan)
        ops = parse_operations([{"op": "effect.add", "params": {
            "effect_id": "fx1", "clip_id": "c1",
            "effect_kind": "shake", "intensity": 0.5,
            "preset": "nlox_shake_medium", "decay": 8.5}}])
        enc = encode_operations(ops)
        self.assertEqual(enc[0]["params"]["decay_milli"], 8500)
        state = {"clips": {}, "captions": {}, "effects": {"fx1": {
            "clip_id": "c1", "effect_kind": "shake",
            "intensity": 0.5,
            "params": {"intensity": 0.5,
                       "preset": "nlox_shake_medium",
                       "amplitude_px": 10.0, "decay": 8.5,
                       "seed": 0}}}}
        projected = project_state_for_plan(state)
        params = projected["effects"]["fx1"]["params"]
        self.assertEqual(params["amplitude_px_milli"], 10000)
        self.assertEqual(params["decay_milli"], 8500)
