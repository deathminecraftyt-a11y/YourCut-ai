"""Lot B EffectCraft P0 (2026-12-23) : catalogue honnête 22/22.

Avant : le catalogue MCP annonçait 22 effets, 9 étaient refusés à
la pose (brightness_contrast, saturation, crop, scale_position,
opacity, chroma_key, audio_gain, audio_fade, loudness_normalize),
blur annonçait ``radius`` sans l'accepter, subject_track n'avait
pas de seed posable, flash/whip ignoraient intensity.

Preuves ici : pose Operation des 22 kinds (paramètres fins
inclus), catalogue == EFFECT_KINDS == schéma MCP, paramètres
annoncés == specs, refus honnêtes (crop vide, seed partiel/hors
cadre, paramètre hors kind), alias legacy traduits, et rendus
réels FFmpeg (pixels/audio mesurés) des 9 effets corrigés +
flash/whip selon intensity + blur radius.

Lancer : python3 -m unittest \
    yourcut.mcp.tests.test_effectcraft_p0_catalogue -v
"""
import math
import shutil
import struct
import subprocess
import unittest
from fractions import Fraction

from yourcut.core.operations import (
    EFFECT_KINDS, EFFECT_PARAM_SPECS, Operation,
    OperationValidationError, resolve_effect_params,
    validate_effect_params)
from yourcut.core.read_tools import DEFAULT_EFFECT_CATALOG
from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.server import _EFFECT_FINE_PROPS, _EFFECT_KINDS

HAS_FFMPEG = shutil.which("ffmpeg")

FINE_EXAMPLES = {
    "blur": {"radius": 12},
    "rotation": {"angle_deg": -8, "decay": 6},
    "subject_track": {"seed_x": 0.4, "seed_y": 0.3,
                      "seed_w": 0.2, "seed_h": 0.2},
    "brightness_contrast": {"brightness": 0.2, "contrast": 0.3},
    "saturation": {"saturation_amount": 0},
    "crop": {"crop_left": 0.5},
    "scale_position": {"scale_factor": 0.5, "pos_x": 0.25},
    "opacity": {"opacity_amount": 0.25},
    "chroma_key": {"similarity": 0.3, "blend": 0.1,
                   "chroma_color": "green"},
    "audio_gain": {"gain_db": -6},
    "audio_fade": {"fade_in_ms": 500},
    "loudness_normalize": {"target_lufs": -14},
    "shake": {"preset": "nlox_shake_medium"},
    "punch_zoom": {"preset": "nlox_punch_drop"},
    "velocity_curve": {"preset": "nlox_velocity_u"},
    "reframe_fill": {"preset": "nlox_reframe_blur"},
    # 339 shape_morph : paths bornés requis.
    "shape_morph": {
        "shape_path_from": "M 0.5 0.15 L 0.85 0.8 L 0.15 0.8 Z",
        "shape_path_to": "M 0.5 0.08 L 0.86 0.29 L 0.86 0.71 "
                         "L 0.5 0.92 L 0.14 0.71 L 0.14 0.29 Z"},
    # 243 depth_blur : asset carte de profondeur requis.
    "depth_blur": {"depth_asset_id": "depth_1"},
}


def effect_op(kind, intensity=0.5, **fine):
    return Operation("effect.add", {
        "effect_id": "fx_1", "clip_id": "clip_1",
        "effect_kind": kind, "intensity": intensity, **fine})


class CataloguePoseTest(unittest.TestCase):
    def test_22_effets_catalogue_posables_mcp(self):
        ids = [entry["id"] for entry in DEFAULT_EFFECT_CATALOG]
        self.assertEqual(len(ids), 40)  # 28 + 6 wave09 + 5 wave2 x04 + depth_blur wave2 z12
        self.assertEqual(set(ids), set(EFFECT_KINDS))
        self.assertEqual(set(_EFFECT_KINDS), set(EFFECT_KINDS))
        for entry in DEFAULT_EFFECT_CATALOG:
            self.assertTrue(entry["posable"], entry["id"])
            self.assertTrue(entry["rendered"], entry["id"])
            announced = {p["name"] for p in entry["params"]}
            spec = set(EFFECT_PARAM_SPECS.get(entry["id"], {}))
            # Rien d'annoncé qui ne soit posable, et tout paramètre
            # fin posable est annoncé.
            self.assertTrue(
                announced <= {"intensity", "preset"} | spec,
                (entry["id"], announced))
            self.assertTrue(spec <= announced, entry["id"])
            self.assertIn("intensity", announced)

    def test_pose_des_22_kinds(self):
        for kind in sorted(EFFECT_KINDS):
            effect_op(kind, **FINE_EXAMPLES.get(kind, {}))

    def test_schema_mcp_couvre_les_parametres_fins(self):
        for spec in EFFECT_PARAM_SPECS.values():
            for field_name in spec:
                self.assertIn(field_name, _EFFECT_FINE_PROPS)

    def test_note_color_honnete_geq_declare(self):
        # L4/R9 : note_fr ne doit plus s'arreter a la vague 18 ;
        # les motifs compositing sont declares geq sur un clip.
        color = next(e for e in DEFAULT_EFFECT_CATALOG
                     if e["id"] == "color")
        self.assertIn("motifs geq déclarés sur un seul clip",
                      color["note_fr"])
        # Wave09 : les motifs geq restent déclarés, le vrai
        # graphe multi-pistes est dit à côté.
        self.assertIn("compositing réel multi-pistes",
                      color["note_fr"])
        noms = {p["name"] for p in color["params"]}
        for nom in ("composite_multilayer_strength",
                    "precompose_strength",
                    "nested_composition_strength",
                    "layer_composite_strength",
                    "video_merge_strength",
                    "image_animation_strength"):
            self.assertIn(nom, noms)

    def test_refus_honnetes(self):
        refus = [
            ("crop", {"crop_left": 0.6, "crop_right": 0.6}),
            ("crop", {"crop_top": 0.5, "crop_bottom": 0.5}),
            ("subject_track", {"seed_x": 0.4}),               # partiel
            ("subject_track", {"seed_x": 0.9, "seed_y": 0.0,
                               "seed_w": 0.2, "seed_h": 0.2}),  # hors cadre
            ("chroma_key", {"similarity": 0}),   # ffmpeg exige > 0
            ("chroma_key", {"chroma_color": "rouge"}),
            ("audio_fade", {"fade_in_ms": 1.5}),  # entier requis
            ("saturation", {"gain_db": -6}),      # hors kind
            ("opacity", {"opacity_amount": 1.5}),
            ("scale_position", {"scale_factor": 10}),
            ("loudness_normalize", {"target_lufs": -3}),
        ]
        for kind, fine in refus:
            with self.assertRaises(OperationValidationError,
                                   msg=(kind, fine)):
                effect_op(kind, **fine)

    def test_alias_legacy_traduits_pas_ignores(self):
        self.assertEqual(
            validate_effect_params("crop", {"left": 0.5}),
            {"crop_left": 0.5})
        self.assertEqual(
            validate_effect_params("opacity", {"amount": 0.3}),
            {"opacity_amount": 0.3})
        self.assertEqual(
            validate_effect_params(
                "audio_fade", {"in_ticks": 254_016_000_000}),
            {"fade_in_ms": 1000})
        with self.assertRaises(ValueError):
            validate_effect_params(
                "crop", {"left": 0.1, "crop_left": 0.2})

    def test_defauts_explicites_sans_surprise(self):
        # Un bord/champ explicite rend les autres neutres.
        resolved = resolve_effect_params("crop", 0.8,
                                         {"crop_left": 0.5})
        self.assertEqual(resolved["crop_right"], 0.0)
        resolved = resolve_effect_params("audio_fade", 0.8,
                                         {"fade_in_ms": 500})
        self.assertEqual(resolved["fade_out_ms"], 0)
        resolved = resolve_effect_params(
            "brightness_contrast", 0.8, {"brightness": 0.2})
        self.assertEqual(resolved["contrast"], 0.0)

    def test_catalogue_bundle_annote_honnetement(self):
        # Un bundle peut annoncer n'importe quoi : l'entrée inconnue
        # doit sortir marquée non posable/non rendue, pas en piège.
        import json
        import tempfile
        from pathlib import Path

        from yourcut.core.read_tools import ReadTools
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "demo.yourcut"
            (bundle / "catalogs").mkdir(parents=True)
            (bundle / "yourcut.json").write_text(json.dumps({
                "format": "yourcut.project", "schema_version": 1,
                "project_id": "yc_demo", "name": "Démo",
                "revision": 1, "settings": {}, "documents": [],
                "assets": [], "timelines": [], "effects": [],
                "captions": [], "previews": [],
            }), encoding="utf-8")
            (bundle / "catalogs" / "effects.json").write_text(
                json.dumps({"entries": [
                    {"id": "fx_maison", "category": "image",
                     "params": []},
                    {"id": "chroma_key", "category": "image",
                     "params": []}]}), encoding="utf-8")
            result = ReadTools(tmp).effect_catalog(
                {"project_id": "yc_demo"})
            by_id = {e["id"]: e for e in result["entries"]}
            self.assertFalse(by_id["fx_maison"]["posable"])
            self.assertFalse(by_id["fx_maison"]["rendered"])
            self.assertIn("Non posable", by_id["fx_maison"]["note_fr"])
            self.assertTrue(by_id["chroma_key"]["posable"])
            self.assertTrue(by_id["chroma_key"]["rendered"])

    def test_pont_bundle_aller_retour_nouveaux_effets(self):
        from yourcut.mcp.agent_loop import (
            _merge_state_into_doc, derive_state)
        ticks = 254_016_000_000
        doc = {
            "timelines": [{"id": "tl_1", "clips": [{
                "id": "clip_1", "track": "V1", "asset": "asset_1",
                "start_ticks": 0, "duration_ticks": ticks,
                "source_in_ticks": 0,
                "effects": ["fx_1", "fx_2"]}]}],
            "effects": [
                {"id": "fx_1", "clip": "clip_1",
                 "effect_kind": "chroma_key", "intensity": 0.5,
                 "params": {"intensity": 0.5, "similarity": 0.3,
                            "chroma_color": "blue"}},
                # Alias legacy d'avant le lot B : traduit, pas perdu.
                {"id": "fx_2", "clip": "clip_1",
                 "effect_kind": "crop", "intensity": 0.5,
                 "params": {"intensity": 0.5, "left": 0.25}}],
            "captions": []}
        state = derive_state(doc)
        self.assertEqual(
            state["effects"]["fx_1"]["params"]["chroma_color"],
            "blue")
        self.assertEqual(
            state["effects"]["fx_2"]["params"],
            {"crop_left": 0.25})
        merged = _merge_state_into_doc(doc, state, 2, "test")
        params = {e["id"]: e["params"] for e in merged["effects"]}
        self.assertEqual(params["fx_2"]["crop_left"], 0.25)
        self.assertNotIn("left", params["fx_2"])
        self.assertEqual(derive_state(merged), state)

    def test_flash_whip_intensity_dans_la_chaine(self):
        def chain(kind, intensity):
            seg = {"duration_s": 1.0,
                   "effects": [(kind, intensity, {})]}
            return ",".join(
                RenderEngine._video_effects(seg, 320, 240))
        self.assertIn("0.0000*exp", chain("flash", 0.0))
        self.assertIn("0.2200*exp", chain("flash", 0.5))
        self.assertIn("0.4400*exp", chain("flash", 1.0))
        self.assertNotEqual(chain("whip", 0.0), chain("whip", 1.0))
        self.assertIn("gblur=sigma=10.00", chain("whip", 1.0))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RenduReelTest(unittest.TestCase):
    """Pixels/audio mesurés sur de vrais rendus FFmpeg (lavfi)."""

    def frames(self, source, kind, intensity=0.5, params=None,
               width=128, height=96, dur=0.5, fps=30):
        seg = {"duration_s": dur,
               "effects": [(kind, intensity, params or {})]}
        chain = ",".join(
            RenderEngine._video_effects(seg, width, height))
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi",
             "-i", source, "-vf", chain, "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0,
                         proc.stderr.decode("utf-8", "replace"))
        size = width * height * 3
        return [proc.stdout[i:i + size]
                for i in range(0, len(proc.stdout) - size + 1, size)]

    @staticmethod
    def pixel(frame, width, x, y):
        i = (y * width + x) * 3
        return tuple(frame[i:i + 3])

    @staticmethod
    def mean(frame):
        return sum(frame) / len(frame)

    def test_brightness_contrast(self):
        src = "color=c=0x808080:s=128x96:d=0.2:r=10"
        dark = self.mean(self.frames(src, "brightness_contrast",
                                     0.0)[0])
        bright = self.mean(self.frames(src, "brightness_contrast",
                                       1.0)[0])
        self.assertLess(dark, 110)
        self.assertGreater(bright, 145)

    def test_saturation_zero_niveaux_de_gris(self):
        src = "color=c=0xC04020:s=128x96:d=0.2:r=10"
        frame = self.frames(src, "saturation", 0.5,
                            {"saturation_amount": 0})[0]
        r, g, b = self.pixel(frame, 128, 64, 48)
        self.assertLess(max(r, g, b) - min(r, g, b), 12)

    def test_crop_gauche_garde_la_droite(self):
        src = ("color=c=blue:s=128x96:d=0.2:r=10,"
               "drawbox=x=0:y=0:w=64:h=96:color=red:t=fill")
        frame = self.frames(src, "crop", 0.5,
                            {"crop_left": 0.5})[0]
        r, g, b = self.pixel(frame, 128, 64, 48)
        self.assertGreater(b, 150)
        self.assertLess(r, 80)

    def test_scale_position(self):
        src = "color=c=white:s=128x96:d=0.2:r=10"
        frame = self.frames(src, "scale_position", 0.5,
                            {"scale_factor": 0.5})[0]
        self.assertLess(self.pixel(frame, 128, 2, 2)[0], 20)
        self.assertGreater(self.pixel(frame, 128, 64, 48)[0], 230)
        moved = self.frames(src, "scale_position", 0.5,
                            {"scale_factor": 0.5, "pos_x": 0.25})[0]
        self.assertGreater(self.pixel(moved, 128, 120, 48)[0], 230)
        self.assertLess(self.pixel(moved, 128, 8, 48)[0], 20)

    def test_opacity_sur_fond_noir(self):
        src = "color=c=white:s=128x96:d=0.2:r=10"
        frame = self.frames(src, "opacity", 0.5,
                            {"opacity_amount": 0.25})[0]
        value = self.pixel(frame, 128, 64, 48)[0]
        self.assertTrue(40 < value < 95, value)

    def test_chroma_key_vert_devient_noir(self):
        src = ("color=c=0x00FF00:s=128x96:d=0.2:r=10,"
               "drawbox=x=44:y=28:w=40:h=40:color=red:t=fill")
        frame = self.frames(src, "chroma_key", 0.5,
                            {"similarity": 0.3, "blend": 0.1})[0]
        self.assertLess(max(self.pixel(frame, 128, 4, 4)), 40)
        self.assertGreater(self.pixel(frame, 128, 64, 48)[0], 180)

    def test_blur_radius(self):
        src = ("color=c=black:s=128x96:d=0.2:r=10,"
               "drawbox=x=60:y=0:w=8:h=96:color=white:t=fill")
        sharp = self.frames(src, "blur", 0.5, {"radius": 0})[0]
        blurred = self.frames(src, "blur", 0.5, {"radius": 20})[0]
        self.assertGreater(self.pixel(sharp, 128, 64, 48)[0], 230)
        self.assertLess(self.pixel(blurred, 128, 64, 48)[0], 170)

    def test_flash_intensity_pixels(self):
        src = "color=c=0x606060:s=128x96:d=0.5:r=30"
        none = self.frames(src, "flash", 0.0)
        full = self.frames(src, "flash", 1.0)
        self.assertGreater(self.mean(full[0]),
                           self.mean(none[0]) + 40)
        # Décroissance : après ~0,4 s le flash a disparu.
        self.assertLess(abs(self.mean(full[-1])
                            - self.mean(none[-1])), 12)

    def test_whip_intensity_deplace(self):
        src = ("color=c=black:s=128x96:d=0.2:r=30,"
               "drawbox=x=60:y=0:w=8:h=96:color=white:t=fill")

        def centroid_x(frame):
            total = weighted = 0.0
            for x in range(128):
                value = self.pixel(frame, 128, x, 48)[0]
                total += value
                weighted += value * x
            return weighted / total

        still = centroid_x(self.frames(src, "whip", 0.0)[0])
        whipped = centroid_x(self.frames(src, "whip", 1.0)[0])
        self.assertLess(whipped, still - 4)

    def audio_samples(self, kind, intensity, params, dur=1.0,
                      source="sine=frequency=440:sample_rate=48000"):
        seg = {"duration_s": dur, "speed": Fraction(1),
               "gain_db": 0.0,
               "effects": [(kind, intensity, params)]}
        chain = ",".join(RenderEngine._audio_chain(seg, dur))
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi",
             "-i", f"{source}:duration={dur}", "-af", chain,
             "-f", "s16le", "-ac", "1", "-ar", "48000", "-"],
            capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0,
                         proc.stderr.decode("utf-8", "replace"))
        count = len(proc.stdout) // 2
        return struct.unpack(f"<{count}h", proc.stdout[:count * 2])

    @staticmethod
    def rms(samples):
        return math.sqrt(
            sum(v * v for v in samples) / max(1, len(samples)))

    def test_audio_gain(self):
        loud = self.rms(self.audio_samples(
            "audio_gain", 0.5, {"gain_db": 0}))
        quiet = self.rms(self.audio_samples(
            "audio_gain", 0.5, {"gain_db": -12}))
        self.assertLess(quiet, loud * 0.35)

    def test_audio_fade_in(self):
        samples = self.audio_samples(
            "audio_fade", 0.5, {"fade_in_ms": 1000})
        head = self.rms(samples[:4800])
        tail = self.rms(samples[-4800:])
        self.assertLess(head, tail * 0.45)

    def test_loudness_normalize_remonte_un_signal_faible(self):
        quiet_src = "sine=frequency=440:sample_rate=48000"
        base = self.rms(self.audio_samples(
            "audio_gain", 0.5, {"gain_db": -30}, dur=2.0,
            source=quiet_src))
        normalized = self.rms(self.audio_samples(
            "loudness_normalize", 0.5, {"target_lufs": -14},
            dur=2.0, source=quiet_src))
        # Le sine lavfi est déjà fort ; loudnorm vers -14 LUFS doit
        # rester dans un ordre de grandeur sain et non silencieux,
        # très au-dessus du même signal atténué de 30 dB.
        self.assertGreater(normalized, base * 4)


if __name__ == "__main__":
    unittest.main()
