"""Vague 2 agent 07 : couche typée shake/punch/velocity/reframe.

Prouve : presets méthode Nlox (petit/moyen = presets core lus, gros =
nouveau explicite sans faux preset core), refus hors bornes sans
clamp (délégation validate_effect_params), traduction vers
l'opération effect.add existante (appliquée dans AtomicHistory) et
vers les filtres effect_render existants (égalité stricte), plus un
rendu FFmpeg réel du shake gros (frames bougent, aucun bord noir).

Lancer : python3 -m unittest yourcut.mcp.tests.test_effectcraft_typed_ops -v
"""
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import (
    EFFECT_PARAM_SPECS, EFFECT_PRESETS, AtomicHistory, Operation,
    resolve_effect_params, validate_effect_params)
from yourcut.mcp.effect_render import (
    punch_filters, reframe_blur_graph, shake_filters, velocity_setpts)
from yourcut.mcp.effectcraft_typed_ops import (
    PRESET_FACTORIES, TYPED_OPS_CATALOG, EffectTypedError,
    PunchParams, ReframeBlurParams, ShakeParams, VelocityParams,
    preset, reframe_fond_flou, shake_gros, shake_moyen, shake_petit,
    velocity_u)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class PresetsTest(unittest.TestCase):
    def test_shake_petit_moyen_suivent_presets_core(self):
        for factory, core_name in ((shake_petit, "nlox_shake_small"),
                                   (shake_moyen, "nlox_shake_medium")):
            kind, params = EFFECT_PRESETS[core_name]
            self.assertEqual(kind, "shake")
            got = factory()
            self.assertEqual(got.amplitude_px, params["amplitude_px"])
            self.assertEqual(got.frequency_hz, params["frequency_hz"])
            self.assertEqual(got.decay, params["decay"])
            self.assertEqual(got.to_params()["preset"], core_name)

    def test_shake_gros_explicite_sans_faux_preset_core(self):
        gros = shake_gros()
        self.assertGreater(gros.amplitude_px,
                           shake_moyen().amplitude_px)
        self.assertGreater(shake_moyen().amplitude_px,
                           shake_petit().amplitude_px)
        params = gros.to_params()
        self.assertNotIn("preset", params)  # inconnu du core = refus
        self.assertEqual(validate_effect_params("shake", params),
                         params)
        # Overscan raisonnable sur Short 1080x1920 (refus rendu 1,60x).
        over = 1 + 2 * gros.amplitude_px / 1080 + 0.02
        self.assertLess(over, 1.10)

    def test_tous_presets_valides_et_applicables(self):
        for name in PRESET_FACTORIES:
            typed = preset(name)
            op = typed.to_operation("fx_1", "clip_1")
            self.assertEqual(op.params["effect_kind"], typed.kind)
            # Aucun défaut legacy à deviner : resolve == explicite
            # (hors preset, déjà résolu dans les deux).
            resolved = resolve_effect_params(
                typed.kind, 0.5,
                {k: v for k, v in typed.to_params().items()})
            for key, value in typed.to_params().items():
                self.assertEqual(resolved[key], value, (name, key))

    def test_preset_inconnu_et_override_hors_champ_refuses(self):
        with self.assertRaises(EffectTypedError):
            preset("shake_enorme")
        with self.assertRaises(EffectTypedError):
            preset("shake_petit", peak_pct=6)
        with self.assertRaises(EffectTypedError):
            shake_petit(amplitude_px=500)  # override hors bornes

    def test_override_seed_conserve_preset(self):
        got = shake_moyen(seed=7)
        self.assertEqual(got.seed, 7)
        self.assertEqual(got.to_params()["preset"],
                         "nlox_shake_medium")


class BornesTest(unittest.TestCase):
    def test_refus_hors_bornes_sans_clamp(self):
        refus = [
            lambda: ShakeParams(0.1, 14, 8),        # amplitude < 0,5
            lambda: ShakeParams(121, 14, 8),        # amplitude > 120
            lambda: ShakeParams(10, 0.5, 8),        # fréquence < 1
            lambda: ShakeParams(10, 31, 8),         # fréquence > 30
            lambda: ShakeParams(10, 14, -1),        # decay < 0
            lambda: ShakeParams(10, 14, 31),        # decay > 30
            lambda: ShakeParams(10, 14, 8, seed=-1),
            lambda: ShakeParams(10, 14, 8, seed=1.5),   # seed flottant
            lambda: ShakeParams(10, 14, 8, seed=True),  # booléen
            lambda: ShakeParams("10", 14, 8),           # chaîne
            lambda: ShakeParams(math.nan, 14, 8),
            lambda: ShakeParams(math.inf, 14, 8),
            lambda: PunchParams(0.1, 8),            # peak < 0,5
            lambda: PunchParams(151, 8),            # peak > 150
            lambda: PunchParams(6.5, 0.1),          # decay < 0,5
            lambda: VelocityParams(0.1, 1.6, "u", 0.45),
            lambda: VelocityParams(1.6, 4.1, "u", 0.45),
            lambda: VelocityParams(1.6, 1.6, "u", 5.0),
            lambda: VelocityParams(1.6, 1.6, "spring", 0.45),
            lambda: ReframeBlurParams(blur_sigma=0.5),
            lambda: ReframeBlurParams(blur_sigma=101),
            lambda: ReframeBlurParams(focal_x=-0.1),
            lambda: ReframeBlurParams(focal_y=1.1),
        ]
        for build in refus:
            with self.assertRaises(EffectTypedError):
                build()

    def test_bornes_exactes_acceptees(self):
        ShakeParams(0.5, 1, 0, seed=0)
        ShakeParams(120, 30, 30, seed=999999)
        PunchParams(0.5, 0.5)
        PunchParams(150, 30)
        VelocityParams(0.125, 4.0, "u", 0.125)
        ReframeBlurParams(blur_sigma=1, focal_x=0, focal_y=1)
        ReframeBlurParams(blur_sigma=100, focal_x=1, focal_y=0)

    def test_velocity_u_exige_mid_explicite_autres_refusent(self):
        with self.assertRaises(EffectTypedError):
            VelocityParams(1.6, 1.6, "u")          # mid deviné: non
        with self.assertRaises(EffectTypedError):
            VelocityParams(0.5, 2.0, "ease_in_out", 0.45)  # ignoré
        ok = VelocityParams(0.5, 2.0, "ease_in_out")
        self.assertNotIn("speed_mid", ok.to_params())

    def test_reframe_mode_fige_blur_fill(self):
        params = ReframeBlurParams().to_params()
        self.assertEqual(params["reframe_mode"], "blur_fill")
        self.assertEqual(params["blur_sigma"], 24.0)
        with self.assertRaises(TypeError):
            ReframeBlurParams(reframe_mode="fill")  # pas un champ

    def test_gele_et_normalise(self):
        got = ShakeParams(10, 14, 8)
        self.assertIsInstance(got.amplitude_px, float)
        with self.assertRaises(Exception):
            got.amplitude_px = 99  # frozen


class TraductionTest(unittest.TestCase):
    def test_operation_appliquee_etat_explicite(self):
        history = AtomicHistory()
        history.apply_batch("clip+fx", [
            Operation("clip.add", {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": "asset_1", "start_ms": 0,
                "duration_ms": 1000}),
            shake_gros(seed=3).to_operation("fx_1", "clip_1"),
            velocity_u().to_operation("fx_2", "clip_1"),
            reframe_fond_flou().to_operation("fx_3", "clip_1"),
        ])
        fx = history.state["effects"]
        self.assertEqual(fx["fx_1"]["params"]["amplitude_px"], 18.0)
        self.assertEqual(fx["fx_1"]["params"]["seed"], 3)
        self.assertEqual(fx["fx_2"]["params"]["curve"], "u")
        self.assertEqual(fx["fx_2"]["params"]["speed_mid"], 0.45)
        self.assertEqual(fx["fx_3"]["params"]["reframe_mode"],
                         "blur_fill")

    def test_intensity_hors_bornes_refusee(self):
        with self.assertRaises(EffectTypedError):
            shake_petit().to_operation("fx", "clip", intensity=2)
        with self.assertRaises(EffectTypedError):
            shake_petit().to_operation("fx", "clip", intensity=True)

    def test_filtres_egaux_effect_render_existant(self):
        shake = shake_moyen(seed=2)
        self.assertEqual(
            shake.to_filters(1080, 1920),
            shake_filters(shake.to_params(), 1080, 1920))
        punch = preset("punch_drop")
        self.assertEqual(
            punch.to_filters(1080, 1920),
            punch_filters(punch.to_params(), 1080, 1920))
        vel = velocity_u()
        self.assertEqual(vel.to_setpts_filter(2.0),
                         velocity_setpts(vel.to_params(), 2.0))
        # U symétrique 1,6/0,45/1,6 sur 2 s : source > sortie
        # (moyenne > 1), bornée par les vitesses extrêmes.
        src = vel.source_duration_s(2.0)
        self.assertTrue(0.45 * 2 < src < 1.6 * 2)
        refr = reframe_fond_flou()
        self.assertEqual(
            refr.to_graph(1080, 1920, "in", "out"),
            reframe_blur_graph(refr.to_params(), 1080, 1920,
                               "in", "out"))

    def test_canvas_et_duree_invalides_refuses(self):
        with self.assertRaises(EffectTypedError):
            shake_petit().to_filters(0, 1920)
        with self.assertRaises(EffectTypedError):
            shake_petit().to_filters(1080.5, 1920)
        with self.assertRaises(EffectTypedError):
            velocity_u().to_setpts_filter(0)
        with self.assertRaises(EffectTypedError):
            velocity_u().source_duration_s(math.nan)

    def test_shake_trop_grand_pour_canvas_refuse_au_rendu(self):
        # 120 px sur 144 de large : overscan > 1,60x, refus explicite
        # plutôt que bord noir révélé (garde effect_render existante).
        with self.assertRaises(EffectTypedError):
            ShakeParams(120, 14, 8).to_filters(144, 256)

    def test_catalogue_genere_depuis_specs_core(self):
        for key, kind in (("shake", "shake"),
                          ("punch_zoom", "punch_zoom"),
                          ("velocity_curve", "velocity_curve"),
                          ("reframe_fill_blur", "reframe_fill")):
            entry = TYPED_OPS_CATALOG[key]
            self.assertEqual(entry["effect_kind"], kind)
            self.assertEqual(set(entry["fields"]),
                             set(EFFECT_PARAM_SPECS[kind]))
        self.assertEqual(TYPED_OPS_CATALOG["presets"],
                         sorted(PRESET_FACTORIES))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RenderReelTest(unittest.TestCase):
    def test_shake_gros_rendu_bouge_sans_bord_noir(self):
        filters = ",".join(shake_gros().to_filters(360, 640))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "shake.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi",
                 "-i", "testsrc2=size=360x640:rate=30:duration=1",
                 "-vf", filters, "-c:v", "libx264", "-pix_fmt",
                 "yuv420p", str(out)],
                check=True, capture_output=True)
            frames = []
            for index in (0, 3):
                raw = subprocess.run(
                    ["ffmpeg", "-v", "error", "-i", str(out),
                     "-vf", f"select='eq(n\\,{index})'",
                     "-vframes", "1", "-f", "rawvideo",
                     "-pix_fmt", "gray", "-"],
                    check=True, capture_output=True).stdout
                self.assertEqual(len(raw), 360 * 640)
                frames.append(raw)
            # Le shake déplace l'image entre frame 0 et 3…
            diff = sum(1 for a, b in zip(*frames) if abs(a - b) > 16)
            self.assertGreater(diff, 1000)
            # …sans révéler de bord noir : les 4 coins restent clairs
            # (testsrc2 n'a pas de noir aux coins à ce niveau).
            f0 = frames[0]
            for y, x in ((0, 0), (0, 359), (639, 0), (639, 359)):
                self.assertGreater(f0[y * 360 + x], 16, (y, x))


if __name__ == "__main__":
    unittest.main()
