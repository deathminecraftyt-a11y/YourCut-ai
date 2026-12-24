"""Candidate 356 (vague 40) : animation de couleur, copie isolée cycle 12.

Teinte multiplicative animée via yourcut.keyframe_set property=color :
core (validation/normalisation/défaut ease_in_out) -> plan
(encode/hash sans flottant) -> bundle color_rgb (aller-retour
agent_loop) -> rendu local keyframe_render (pixels mesurés FFmpeg
réel, rawvideo exact + h264, opacité x couleur fusionnées, no-op).

Lancer : python3 -m unittest yourcut.mcp.tests.test_keyframe_color_356 -v
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.core.bundle import ValidationError, validate_document
from yourcut.core.operations import (
    AtomicHistory, Operation, OperationValidationError)
from yourcut.mcp.agent_loop import _merge_state_into_doc, derive_state
from yourcut.mcp.craft_plan_mapping import (
    operations_hash, validate_encoded_operations)
from yourcut.mcp.keyframe_render import (
    KeyframeRenderError, keyframe_filters, parse_effect_keyframes,
    sample_color_keyframes)
from yourcut.mcp.write_path import (
    encode_operations, parse_operations, project_state_for_plan)

TICKS = 254_016_000_000
TPM = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg")
W, H, FPS, DUR = 160, 90, 20, 1.05
# Couleurs du harnais : A=(200,40,90) -> B=(20,180,240), ease_in_out.
PARAMS = {"color": {"keyframes": [
    {"ticks": 0, "color_rgb": [200, 40, 90],
     "interpolation": "ease_in_out"},
    {"ticks": TICKS, "color_rgb": [20, 180, 240],
     "interpolation": "linear"}]}}


def make_doc():
    return {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           {"id": "clip_1", "track": "V1",
                            "asset": "asset_1", "start_ticks": 0,
                            "duration_ticks": 4000 * TPM,
                            "source_in_ticks": 0, "speed": 1,
                            "effects": ["fx_1"]}]}],
        "effects": [{"id": "fx_1", "engine": "yourcut",
                     "effect": "zoom", "effect_kind": "zoom",
                     "clip": "clip_1", "intensity": 0.5,
                     "params": {"intensity": 0.5}}],
        "captions": [], "history": {"head": None, "operations": []},
        "renders": [], "previews": []}


def render_frames(filters, codec="raw"):
    source = (f"color=c=white:s={W // 2}x{H}:r={FPS}:d={DUR}[l];"
              f"color=c=0x808080:s={W // 2}x{H}:r={FPS}:d={DUR}[r];"
              "[l][r]hstack=inputs=2")
    chain = ",".join(filters) if filters else "null"
    graph = source + f"[v];[v]{chain}[out]"
    with tempfile.TemporaryDirectory() as tmp:
        if codec == "raw":
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-filter_complex", graph,
                 "-map", "[out]", "-f", "rawvideo",
                 "-pix_fmt", "rgb24", "-"],
                capture_output=True, check=True).stdout
        else:
            mp4 = f"{tmp}/out.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-filter_complex", graph,
                 "-map", "[out]", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", "-crf", "12", "-y", mp4],
                check=True)
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", mp4, "-f", "rawvideo",
                 "-pix_fmt", "rgb24", "-"],
                capture_output=True, check=True).stdout
    size = W * H * 3
    return [raw[i:i + size]
            for i in range(0, len(raw) - size + 1, size)]


def pixel(frame, x, y):
    off = (y * W + x) * 3
    return (frame[off], frame[off + 1], frame[off + 2])


class CorePlanBundleTest(unittest.TestCase):
    def test_core_normalisation_et_defaut_ease_in_out(self):
        op = Operation("keyframe.set", {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "property": "color", "at_ms": 0, "value": "#c8285a"})
        self.assertEqual(op.params["value"], "#C8285A")
        self.assertEqual(op.params["interpolation"], "ease_in_out")
        op2 = Operation("keyframe.set", {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "property": "color", "at_ms": 1000,
            "value": [20, 180, 240], "interpolation": "linear"})
        self.assertEqual(op2.params["value"], "#14B4F0")
        # Les autres propriétés gardent le défaut historique (absent).
        op3 = Operation("keyframe.set", {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "property": "opacity", "at_ms": 0, "value": 0.5})
        self.assertNotIn("interpolation", op3.params)

    def test_core_negatifs_avant_approbation(self):
        bad = [
            ("color", 0.5), ("color", "#FFF"), ("color", "#FF000080"),
            ("color", "red"), ("color", "FF0000"), ("color", [256, 0, 0]),
            ("color", [-1, 0, 0]), ("color", [1.5, 0, 0]),
            ("color", [True, 0, 0]), ("color", [0, 0]),
            ("color", None), ("opacity", "#FF0000"),
            ("scale", [255, 0, 0]), ("intensity", "#FF0000"),
        ]
        for prop, value in bad:
            with self.assertRaises(OperationValidationError,
                                   msg=f"{prop}={value!r}"):
                Operation("keyframe.set", {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": prop, "at_ms": 0, "value": value})

    def test_plan_encode_hash_et_projection(self):
        ops = parse_operations([{"op": "keyframe.set", "params": {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "property": "color", "at_ms": 0, "value": [200, 40, 90]}}])
        encoded = encode_operations(ops)
        self.assertEqual(encoded[0]["params"]["value"], "#C8285A")
        self.assertNotIn("value_milli", encoded[0]["params"])
        # Forme encodée validée + hash stable (craft_plan_mapping).
        self.assertEqual(validate_encoded_operations(encoded), encoded)
        self.assertEqual(operations_hash(encoded),
                         operations_hash(encoded))
        other = encode_operations(parse_operations(
            [{"op": "keyframe.set", "params": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "color", "at_ms": 0,
                "value": "#C8285B"}}]))
        self.assertNotEqual(operations_hash(encoded),
                            operations_hash(other))
        # Projection d'état : color_rgb couvre le hash, sans flottant.
        state = {"clips": {}, "effects": {"fx_1": {
            "intensity": 0.5, "keyframes": {"color@0": {
                "property": "color", "at_ms": 0, "value": "#C8285A",
                "interpolation": "ease_in_out"}}}}}
        projected = project_state_for_plan(state)
        frame = projected["effects"]["fx_1"]["keyframes"]["color@0"]
        self.assertEqual(frame["color_rgb"], [200, 40, 90])
        self.assertNotIn("value", frame)

    def test_bundle_aller_retour_color_rgb(self):
        doc = make_doc()
        hist = AtomicHistory(derive_state(doc))
        hist.apply_batch("lot356", [
            Operation("keyframe.set", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "color", "at_ms": 0, "value": "#C8285A"}),
            Operation("keyframe.set", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "color", "at_ms": 1000,
                "value": [20, 180, 240]}),
            Operation("keyframe.set", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "opacity", "at_ms": 0, "value": 1.0}),
        ])
        merged = _merge_state_into_doc(doc, hist.state, 4, "lot356")
        frames = merged["effects"][0]["params"]["color"]["keyframes"]
        self.assertEqual(frames, [
            {"ticks": 0, "color_rgb": [200, 40, 90],
             "interpolation": "ease_in_out"},
            {"ticks": 1000 * TPM, "color_rgb": [20, 180, 240],
             "interpolation": "ease_in_out"}])
        self.assertEqual(derive_state(merged), hist.state)
        # Doc de harnais minimal : d'autres issues préexistantes,
        # mais aucune sur color/color_rgb.
        try:
            validate_document(merged)
            issues = []
        except ValidationError as exc:
            issues = exc.issues
        self.assertFalse([i for i in issues if "params.color" in i or "color_rgb" in i], issues)
        # Bundle invalide : value_milli sur color refusé.
        bad = json.loads(json.dumps(merged))
        bad["effects"][0]["params"]["color"]["keyframes"][0] = {
            "ticks": 0, "value_milli": 500, "interpolation": "linear"}
        with self.assertRaises(ValidationError) as ctx:
            validate_document(bad)
        self.assertTrue([i for i in ctx.exception.issues
                         if "color_rgb" in i], ctx.exception.issues)
        with self.assertRaises(Exception):
            derive_state(bad)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class PixelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parsed = parse_effect_keyframes(PARAMS, "fx_1", 2 * TICKS)
        cls.filters = keyframe_filters(
            cls.parsed, W, H, DUR, Fraction(FPS), "c356")
        cls.raw = render_frames(cls.filters, "raw")
        cls.h264 = render_frames(cls.filters, "h264")
        print(f"\nframes: raw={len(cls.raw)} h264={len(cls.h264)}")

    def _check(self, frames, tol, label):
        points = self.parsed["color"]
        for at_ms in (0, 250, 500, 750, 1000):
            frame = frames[round(at_ms / 1000 * FPS)]
            expected = sample_color_keyframes(points, at_ms / 1000)
            left = pixel(frame, W // 4, H // 2)
            right = pixel(frame, 3 * W // 4, H // 2)
            print(f"{label} t={at_ms:4d}ms attendu="
                  f"{tuple(round(c) for c in expected)} "
                  f"gauche(blanc)={left} droite(gris128)={right}")
            for i in range(3):
                self.assertAlmostEqual(left[i], expected[i], delta=tol)
                self.assertAlmostEqual(
                    right[i], expected[i] * 128 / 255, delta=tol)
            if at_ms in (250, 500, 750):
                self.assertNotEqual(left, (200, 40, 90))
                self.assertNotEqual(left, (20, 180, 240))

    def test_rawvideo_exact(self):
        self._check(self.raw, tol=2, label="raw ")

    def test_h264_chaine_reelle(self):
        self._check(self.h264, tol=8, label="h264")

    def test_easing_discriminant(self):
        left = pixel(self.raw[round(0.25 * FPS)], W // 4, H // 2)
        self.assertGreater(abs(left[0] - 155), 10)  # pas linéaire

    def test_opacite_x_couleur_une_instance(self):
        params = dict(PARAMS)
        params["opacity"] = {"keyframes": [
            {"ticks": 0, "value_milli": 500,
             "interpolation": "linear"}]}
        parsed = parse_effect_keyframes(params, "fx_1", 2 * TICKS)
        filters = keyframe_filters(parsed, W, H, DUR, Fraction(FPS),
                                   "c356o")
        self.assertEqual(
            sum("colorchannelmixer@" in f for f in filters), 2)
        frames = render_frames(filters, "raw")
        # t=0 : blanc x 0.5 x (200,40,90)/255 = (100,20,45)
        left = pixel(frames[0], W // 4, H // 2)
        print(f"opacity0.5xcolor t=0 gauche={left} attendu=(100,20,45)")
        for got, want in zip(left, (100, 20, 45)):
            self.assertAlmostEqual(got, want, delta=2)

    def test_noop_sans_keyframe(self):
        self.assertEqual(keyframe_filters({}, W, H, DUR,
                                          Fraction(FPS), "x"), [])
        frames = render_frames([], "raw")
        self.assertEqual(pixel(frames[10], W // 4, H // 2),
                         (255, 255, 255))
        self.assertEqual(pixel(frames[10], 3 * W // 4, H // 2),
                         (128, 128, 128))

    def test_parse_negatifs(self):
        cases = [
            {"color": {"keyframes": [
                {"ticks": 0, "value_milli": 500}]}},
            {"color": {"keyframes": [
                {"ticks": 0, "color_rgb": [256, 0, 0]}]}},
            {"color": {"keyframes": [
                {"ticks": 0, "color_rgb": [0, 0]}]}},
            {"color": {"keyframes": [
                {"ticks": 0, "color_rgb": [True, 0, 0]}]}},
            {"color": {"keyframes": [
                {"ticks": 0, "color_rgb": [1, 2, 3]},
                {"ticks": 0, "color_rgb": [4, 5, 6]}]}},
            {"opacity": {"keyframes": [
                {"ticks": 0, "value_milli": 500,
                 "color_rgb": [1, 2, 3]}]}},
            {"intensity": {"keyframes": [
                {"ticks": 0, "value_milli": 500}]}},
        ]
        for params in cases:
            with self.assertRaises(KeyframeRenderError, msg=repr(params)):
                parse_effect_keyframes(params, "fx_1", 2 * TICKS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
