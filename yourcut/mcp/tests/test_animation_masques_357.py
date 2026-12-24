"""Candidate 357 vague 40 — Animation de masques, branchée en isolé.

Masque circulaire animé via ``yourcut.keyframe_set``
(property="mask", valeur objet bornée posée par l'appelant) :
core (validation, mode constant, défaut ease_in_out), bundle
(mask_milli/mask_mode), pont état<->bundle, encodage plan/hash
(value_mask_milli), schéma serveur (anyOf nombre/objet fermé),
plan approuvé bout en bout, rendu FFmpeg réel (centre déplacé
mesuré au pixel — ce qui distingue 357 du 300 à centre fixe —
feather/opacity interpolés, no-op, hold, subtract).

Périmètre honnête : masque circulaire seulement ; le path
arbitraire EffectCraft est refusé à la pose, pas ignoré.
Aucun comptage matrice : la ligne 357 reste codee_non_prouvee
tant que déploiement + retest Claude indépendant manquent.

Lancer : python3 -m unittest yourcut.mcp.tests.test_animation_masques_357 -v
"""

import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.core.bundle import ValidationError, validate_document
from yourcut.core.operations import (
    AtomicHistory, Operation, OperationsError, parse_mask_value)
from yourcut.mcp.agent_loop import _merge_state_into_doc, derive_state
from yourcut.mcp.craft_plan_mapping import (
    operations_hash, validate_encoded_operations)
from yourcut.mcp.keyframe_render import (
    KeyframeRenderError, keyframe_filters, parse_effect_keyframes,
    sample_mask)
from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.server import WRITE_TOOL_SPECS, McpServer, _validate_args
from yourcut.mcp.write_path import (
    _decode_operations, encode_operations, project_state_for_plan)

REPO = Path(__file__).resolve().parents[3]
TPM = 254_016_000
TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg")
MASK_A = {"cx": 0.25, "cy": 0.5, "radius": 0.3,
          "feather": 0.05, "opacity": 1.0}
MASK_B = {"cx": 0.75, "cy": 0.5, "radius": 0.3,
          "feather": 0.2, "opacity": 0.6}


def mask_op(at_ms, value, **extra):
    return Operation("keyframe.set", {
        "effect_id": "fx_1", "clip_id": "clip_1", "property": "mask",
        "at_ms": at_ms, "value": value, **extra})


def make_bundle(root, revision=3):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": revision,
        "settings": {"width": 160, "height": 90},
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
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle, doc


class CoreTest(unittest.TestCase):
    def test_valeur_normalisee_et_defauts(self):
        parsed = parse_mask_value({"cx": 0.5, "cy": 0.5, "radius": 0.3})
        self.assertEqual(parsed, {
            "cx": 0.5, "cy": 0.5, "radius": 0.3, "feather": 0.0,
            "opacity": 1.0, "expansion": 0.0, "mode": "add"})

    def test_negatifs_refuses_avant_approbation(self):
        base = {"cx": 0.5, "cy": 0.5, "radius": 0.3}
        bad_values = [
            None, 0.5, "mask", [], {},
            {**base, "cx": -0.1}, {**base, "cx": 1.1},
            {**base, "cy": "0.5"}, {**base, "cx": True},
            {**base, "cx": float("nan")}, {**base, "cy": float("inf")},
            {**base, "cx": 0.1234},  # > 3 décimales
            {**base, "radius": 0}, {**base, "radius": 0.76},
            {**base, "feather": 0.51}, {**base, "opacity": 1.01},
            {**base, "expansion": -0.29},  # dégénéré
            {**base, "mode": "invert"}, {**base, "mode": None},
            {**base, "path": [[0, 0], [1, 0], [1, 1]]},
            {"cy": 0.5, "radius": 0.3},
        ]
        for value in bad_values:
            with self.assertRaises(OperationsError, msg=repr(value)):
                mask_op(0, value)
        # Nombre sur mask / objet sur numérique : refus croisé.
        with self.assertRaises(OperationsError):
            mask_op(0, 1.0)
        with self.assertRaises(OperationsError):
            Operation("keyframe.set", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "opacity", "at_ms": 0, "value": base})
        with self.assertRaises(OperationsError):
            mask_op(0, base, interpolation="spring")

    def test_etat_mode_constant_defaut_ease_et_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            _bundle, doc = make_bundle(tmp)
            hist = AtomicHistory(derive_state(doc))
            hist.apply_batch("masque", [mask_op(0, MASK_A),
                                        mask_op(1000, MASK_B)])
            frames = hist.state["effects"]["fx_1"]["keyframes"]
            self.assertEqual(
                frames["mask@0"]["interpolation"], "ease_in_out")
            self.assertEqual(frames["mask@1000"]["value"]["cx"], 0.75)
            # Changement de mode en cours de piste : lot annulé.
            with self.assertRaises(OperationsError):
                hist.apply_batch("mode", [
                    mask_op(2000, {**MASK_B, "mode": "subtract"})])
            self.assertNotIn(
                "mask@2000",
                hist.state["effects"]["fx_1"]["keyframes"])
            hist.apply_batch("retrait", [Operation("keyframe.remove", {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "mask", "at_ms": 1000})])
            self.assertNotIn(
                "mask@1000",
                hist.state["effects"]["fx_1"]["keyframes"])


class BundlePlanTest(unittest.TestCase):
    def test_aller_retour_bundle_et_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            _bundle, doc = make_bundle(tmp)
            hist = AtomicHistory(derive_state(doc))
            hist.apply_batch("masque", [mask_op(0, MASK_A),
                                        mask_op(1000, MASK_B)])
            merged = _merge_state_into_doc(doc, hist.state, 4, "masque")
            frames = merged["effects"][0]["params"]["mask"]["keyframes"]
            self.assertEqual(frames[0], {
                "ticks": 0,
                "mask_milli": {"cx": 250, "cy": 500, "radius": 300,
                               "feather": 50, "opacity": 1000,
                               "expansion": 0},
                "mask_mode": "add", "interpolation": "ease_in_out"})
            self.assertNotIn("value_milli", frames[0])
            # Le doc minimal a d'autres issues préexistantes ; aucune
            # ne doit porter sur le masque.
            try:
                validate_document(merged)
                issues = []
            except ValidationError as exc:
                issues = list(exc.issues)
            self.assertFalse([i for i in issues if "mask" in i], issues)
            state2 = derive_state(merged)
            self.assertEqual(
                state2["effects"]["fx_1"]["keyframes"],
                hist.state["effects"]["fx_1"]["keyframes"])
            # Bundle altéré : value_milli sur mask refusé.
            bad = copy.deepcopy(merged)
            bad["effects"][0]["params"]["mask"]["keyframes"][0][
                "value_milli"] = 1
            with self.assertRaises(ValidationError) as ctx:
                validate_document(bad)
            self.assertTrue([i for i in ctx.exception.issues
                             if "mask" in i])
            bad2 = copy.deepcopy(merged)
            bad2["effects"][0]["params"]["mask"]["keyframes"][0][
                "mask_milli"]["cx"] = 1001
            with self.assertRaises(ValidationError) as ctx:
                validate_document(bad2)
            self.assertTrue([i for i in ctx.exception.issues
                             if "mask" in i])

    def test_encodage_plan_hash_et_projection(self):
        op = mask_op(500, {**MASK_B, "mode": "subtract"})
        encoded = encode_operations([op])
        self.assertEqual(
            encoded[0]["params"]["value_mask_milli"],
            {"cx": 750, "cy": 500, "radius": 300, "feather": 200,
             "opacity": 600, "expansion": 0, "mode": "subtract"})
        self.assertNotIn("value", encoded[0]["params"])
        self.assertEqual(_decode_operations(encoded)[0].params,
                         op.params)
        self.assertEqual(validate_encoded_operations(encoded), encoded)
        altered = copy.deepcopy(encoded)
        altered[0]["params"]["value_mask_milli"]["cx"] = 999
        self.assertNotEqual(operations_hash(altered),
                            operations_hash(encoded))
        projected = project_state_for_plan({
            "clips": {}, "captions": {}, "effects": {"fx_1": {
                "intensity": 0.5, "keyframes": {"mask@0": {
                    "property": "mask", "at_ms": 0,
                    "value": parse_mask_value(MASK_A),
                    "interpolation": "ease_in_out"}}}}})
        frame = projected["effects"]["fx_1"]["keyframes"]["mask@0"]
        self.assertIn("value_mask_milli", frame)
        self.assertNotIn("value", frame)

    def test_schema_serveur_anyof_ferme(self):
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.keyframe_set")
        self.assertIn("mask", spec["inputSchema"]["properties"]
                      ["property"]["enum"])
        base = {"project_id": "yc_demo", "plan_id": "plan_x",
                "plan_hash": "sha256:" + "a" * 64,
                "expected_revision": 3, "idempotency_key": "k",
                "effect_id": "fx_1", "clip_id": "clip_1", "at_ms": 0}
        _validate_args(spec, {**base, "property": "mask",
                              "value": MASK_A})
        _validate_args(spec, {**base, "property": "opacity",
                              "value": 0.5})
        for bad in ({**MASK_A, "path": []}, {**MASK_A, "cx": 2},
                    {"cy": 0.5, "radius": 0.3}, "mask"):
            with self.assertRaises(Exception, msg=repr(bad)):
                _validate_args(spec, {**base, "property": "mask",
                                      "value": bad})


class PlanApprouveTest(unittest.TestCase):
    def test_keyframe_mask_bout_en_bout(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle, _doc = make_bundle(tmp)
            server = McpServer(
                tmp, ("quantum:yourcut:read", "quantum:yourcut:write"))
            self.addCleanup(server.close)
            server.handle({"jsonrpc": "2.0", "id": 0,
                           "method": "initialize", "params": {
                               "protocolVersion": "2025-03-26",
                               "clientInfo": {"name": "test-357"}}})

            def call(name, args):
                resp = server.handle({
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": name, "arguments": args}})
                result = resp["result"]
                return result["structuredContent"], result["isError"]

            def approve_apply(revision, at_ms, value, key):
                op = {"op": "keyframe.set", "params": {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "mask", "at_ms": at_ms, "value": value}}
                preview, is_error = call("yourcut.plan_preview", {
                    "project_id": "yc_demo",
                    "expected_revision": revision, "operations": [op]})
                self.assertFalse(is_error, preview)
                pending = json.loads(
                    (Path(tmp) / ".yourcut-mcp" / "pending"
                     / f"{preview['plan_id']}.json").read_text(
                         encoding="utf-8"))
                proc = subprocess.run(
                    [sys.executable, "-m", "yourcut.mcp.approve",
                     "--root", tmp, "approve", preview["plan_id"],
                     "--hash", pending["plan_hash"]],
                    capture_output=True, text=True, encoding="utf-8",
                    cwd=REPO, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                payload, is_error = call("yourcut.keyframe_set", {
                    "project_id": "yc_demo", "effect_id": "fx_1",
                    "clip_id": "clip_1", "property": "mask",
                    "at_ms": at_ms, "value": value,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": revision,
                    "idempotency_key": key})
                self.assertFalse(is_error, payload)

            # Négatif à l'aperçu : path refusé avant approbation.
            bad, is_error = call("yourcut.plan_preview", {
                "project_id": "yc_demo", "expected_revision": 3,
                "operations": [{"op": "keyframe.set", "params": {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "property": "mask", "at_ms": 0,
                    "value": {**MASK_A, "path": [[0, 0]]}}}]})
            self.assertTrue(is_error, bad)
            approve_apply(3, 0, MASK_A, "mask-357-a")
            approve_apply(4, 1000, MASK_B, "mask-357-b")
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
            frames = doc["effects"][0]["params"]["mask"]["keyframes"]
            self.assertEqual([f["ticks"] for f in frames],
                             [0, 1000 * TPM])
            self.assertEqual(frames[1]["mask_milli"]["cx"], 750)
            self.assertEqual(doc["revision"], 5)


def bundle_params(mode="add", interpolation="ease_in_out"):
    def frame(ticks, value):
        return {"ticks": ticks, "mask_mode": mode,
                "interpolation": interpolation,
                "mask_milli": {
                    "cx": round(value["cx"] * 1000),
                    "cy": round(value["cy"] * 1000),
                    "radius": round(value["radius"] * 1000),
                    "feather": round(value.get("feather", 0) * 1000),
                    "opacity": round(value.get("opacity", 1) * 1000),
                    "expansion": 0}}
    return {"mask": {"keyframes": [frame(0, MASK_A),
                                   frame(TICKS, MASK_B)]}}


class RenderParseTest(unittest.TestCase):
    def test_parse_et_sample(self):
        parsed = parse_effect_keyframes(bundle_params(), "fx_1", TICKS)
        self.assertAlmostEqual(
            sample_mask(parsed["mask"], 0.25)["cx"], 0.328125)
        self.assertAlmostEqual(
            sample_mask(parsed["mask"], 0.5)["opacity"], 0.8)

    def test_parse_negatifs(self):
        good = bundle_params()["mask"]["keyframes"]
        variants = []
        v = copy.deepcopy(good); v[0]["value_milli"] = 1; variants.append(v)
        v = copy.deepcopy(good); v[0]["mask_milli"]["cx"] = 1001
        variants.append(v)
        v = copy.deepcopy(good); v[1]["mask_mode"] = "subtract"
        variants.append(v)
        v = copy.deepcopy(good); v[1]["ticks"] = 0; variants.append(v)
        v = copy.deepcopy(good); v[0]["interpolation"] = "spring"
        variants.append(v)
        v = copy.deepcopy(good); del v[0]["mask_milli"]["cy"]
        variants.append(v)
        for frames in variants:
            with self.assertRaises(KeyframeRenderError):
                parse_effect_keyframes(
                    {"mask": {"keyframes": frames}}, "fx_1", TICKS)
        with self.assertRaises(KeyframeRenderError):
            parse_effect_keyframes(
                {"opacity": {"keyframes": [{
                    "ticks": 0, "value_milli": 500,
                    "mask_milli": {}, "interpolation": "linear"}]}},
                "fx_1", TICKS)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RenderPixelTest(unittest.TestCase):
    W, H, FPS = 160, 90, 20

    def render(self, keyframes, frames=21):
        chain = keyframe_filters(keyframes, self.W, self.H, 1.0,
                                 Fraction(self.FPS), "kf0")
        graph = (f"[0:v]{','.join(chain)},format=gray[out]"
                 if chain else "[0:v]format=gray[out]")
        out = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
             f"color=white:s={self.W}x{self.H}:r={self.FPS}",
             "-frames:v", str(frames), "-filter_complex", graph,
             "-map", "[out]", "-f", "rawvideo", "-"],
            capture_output=True, check=True).stdout
        size = self.W * self.H
        self.assertEqual(len(out), size * frames)
        return [out[i * size:(i + 1) * size] for i in range(frames)]

    def centroid_x(self, frame):
        total = sum(frame)
        return sum((i % self.W) * v for i, v in enumerate(frame)) / total

    def test_centre_deplace_feather_opacity(self):
        parsed = parse_effect_keyframes(bundle_params(), "fx_1", TICKS)
        frames = self.render(parsed)  # frame i = i*50 ms
        for at_ms, cx in [(0, 0.25), (250, 0.328125), (500, 0.5),
                          (750, 0.671875), (1000, 0.75)]:
            got = self.centroid_x(frames[at_ms // 50])
            self.assertAlmostEqual(got, cx * (self.W - 1), delta=2.0,
                                   msg=f"{at_ms} ms : {got}")
        # Easing discriminant : linéaire déguisé à 250 ms = 59,6 px.
        self.assertLess(self.centroid_x(frames[5]), 59.6 - 5)
        px = lambda f, x, y: f[y * self.W + x]  # noqa: E731
        self.assertGreater(px(frames[0], 40, 45), 250)
        self.assertLess(px(frames[0], 119, 45), 5)
        self.assertLess(px(frames[20], 40, 45), 5)
        self.assertAlmostEqual(px(frames[20], 119, 45), 153, delta=3)
        self.assertAlmostEqual(px(frames[10], 80, 45), 204, delta=3)
        self.assertAlmostEqual(px(frames[10], 107, 45), 102, delta=12)
        edge = px(frames[20], 149, 45)
        self.assertTrue(20 < edge < 120, edge)

    def test_noop_hold_subtract(self):
        for frame in self.render({}, frames=3):
            self.assertEqual(min(frame), 255)
        params = {"mask": {"keyframes": [
            {"ticks": 0, "mask_mode": "subtract",
             "interpolation": "hold",
             "mask_milli": {"cx": 500, "cy": 500, "radius": 300,
                            "feather": 0, "opacity": 1000,
                            "expansion": 0}},
            {"ticks": TICKS, "mask_mode": "subtract",
             "interpolation": "ease_in_out",
             "mask_milli": {"cx": 900, "cy": 500, "radius": 300,
                            "feather": 0, "opacity": 1000,
                            "expansion": 0}}]}}
        parsed = parse_effect_keyframes(params, "fx_1", TICKS)
        frames = self.render(parsed, frames=11)
        mid = frames[10]  # 500 ms : hold, centre encore 0,5
        self.assertLess(mid[45 * self.W + 80], 5)
        self.assertGreater(mid[5 * self.W + 5], 250)


class _Ctx:
    job_id = "job_357_test"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class RenderEngineTest(unittest.TestCase):
    """Chaîne complète jobs_render (split/blend dans le graphe)."""

    def test_rendu_bundle_masque_centre_deplace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "demo.yourcut"
            (bundle / "media").mkdir(parents=True)
            src = bundle / "media" / "clip1.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 "color=c=white:s=160x160:r=10:d=2",
                 "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", str(src)],
                check=True, capture_output=True)
            frames_kf = bundle_params()["mask"]["keyframes"]
            frames_kf[1]["ticks"] = 2 * TICKS
            doc = {
                "format": "yourcut.project", "schema_version": 1,
                "project_id": "yc_demo", "name": "Masque 357",
                "revision": 1,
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
                                   "speed": 1, "effects": ["fx_1"],
                                   "gain_db": 0}]}],
                "effects": [{"id": "fx_1", "engine": "yourcut",
                             "effect": "zoom", "effect_kind": "zoom",
                             "clip": "clip_1", "intensity": 0.5,
                             "params": {"intensity": 0.5,
                                        "mask": {"keyframes":
                                                 frames_kf}}}],
                "captions": [],
                "history": {"head": None, "operations": []},
                "renders": [], "previews": [],
            }
            (bundle / "yourcut.json").write_text(
                json.dumps(doc), encoding="utf-8")
            result = RenderEngine(root).render(_Ctx(), {
                "project_id": "yc_demo",
                "preset_id": "yourcut-apercu-rapide",
                "width": 160, "height": 160, "fps_num": 10,
                "fps_den": 1, "include_before_after": False,
                "expected_revision": 1})
            rendered = bundle / "exports" / (
                result["artifact"]["render_id"] + ".mp4")
            self.assertTrue(rendered.is_file(), result)
            proc = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(rendered),
                 "-vf", "format=gray", "-f", "rawvideo", "-"],
                check=True, capture_output=True)
            size = 160 * 160
            frames = [proc.stdout[i * size:(i + 1) * size]
                      for i in range(len(proc.stdout) // size)]
            self.assertGreaterEqual(len(frames), 19)
            def centroid(frame):
                return (sum((i % 160) * v
                            for i, v in enumerate(frame))
                        / sum(frame))
            # Centre posé 0,25 -> 0,75 sur 2 s (ease_in_out).
            self.assertAlmostEqual(centroid(frames[0]), 0.25 * 159,
                                   delta=3)
            self.assertAlmostEqual(centroid(frames[10]), 0.5 * 159,
                                   delta=3)
            self.assertGreater(centroid(frames[-1]), 0.68 * 159)


if __name__ == "__main__":
    unittest.main()
