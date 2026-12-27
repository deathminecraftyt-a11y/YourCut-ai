"""Lot wave10 (2026-12-27) — animation échantillonnée, appel MCP réel.

356 couleur, 357 masque, 359 lumière, 360 profondeur, 361
procédural, 362 expressions, 363 scripts déclaratifs, 364
particules, 365 physique : valeurs échantillonnées à plusieurs
temps via le paramètre ``animation_sample`` de l'outil existant
``yourcut.timeline_analyze`` (lecture, aucun nouvel outil, plafond
129/130 inchangé). Couleur et masque sont en plus posés pour de
vrai via ``yourcut.keyframe_set`` (plan approuvé) ; leur rendu
pixel est prouvé par test_keyframe_color_356 /
test_animation_masques_357.

Limite honnête : 359-365 sont échantillonnés (analyse), pas encore
posés de façon persistée ni rendus au pixel.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]
S = 254_016_000_000


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 160, "height": 90,
                     "fps": {"num": 30, "den": 1}},
        "assets": [],
        "documents": [], "captions": [], "renders": [],
        "previews": [],
        "timelines": [{"id": "tl_1", "name": "Principal",
                       "sequence_id": "seq1", "clips": [
            {"id": "clip_1", "track": "V1", "asset": "asset_1",
             "start_ticks": 0, "duration_ticks": 4 * S,
             "source_in_ticks": 0, "speed": 1,
             "effects": ["fx_1"]}]}],
        "effects": [{"id": "fx_1", "engine": "yourcut",
                     "effect": "zoom", "effect_kind": "zoom",
                     "clip": "clip_1", "intensity": 0.5,
                     "params": {"intensity": 0.5}}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class LotWave10AnimationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-wave10-")
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.srv = McpServer(self.tmp.name, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        resp = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                                "method": "tools/call",
                                "params": {"name": name,
                                           "arguments": args}})
        return resp["result"]["structuredContent"]

    def sample(self, animation):
        got = self.call("yourcut.timeline_analyze", {
            "project_id": "yc_demo", "animation_sample": animation})
        self.assertNotIn("error", got, got)
        return got["animation_sample"]

    def test_echantillons_neuf_kinds(self):
        # 356 couleur : rouge -> bleu, milieu violet exact.
        got = self.sample({
            "kind": "color", "times_ms": [0, 500, 1000],
            "keyframes": [
                {"at_ms": 0, "value": "#FF0000",
                 "interpolation": "linear"},
                {"at_ms": 1000, "value": "#0000FF"}]})
        self.assertEqual(got["matrice_id"], 356)
        self.assertEqual([s["value"]["hex"] for s in got["samples"]],
                         ["#FF0000", "#800080", "#0000FF"])
        # 357 masque : centre, feather et opacité interpolés.
        got = self.sample({
            "kind": "mask", "times_ms": [0, 500, 1000],
            "keyframes": [
                {"at_ms": 0, "interpolation": "linear",
                 "value": {"cx": 0.25, "cy": 0.5, "radius": 0.3}},
                {"at_ms": 1000,
                 "value": {"cx": 0.75, "cy": 0.5, "radius": 0.3,
                           "feather": 0.2, "opacity": 0.6}}]})
        self.assertEqual(got["matrice_id"], 357)
        mid = got["samples"][1]["value"]
        self.assertEqual((mid["cx"], mid["feather"], mid["opacity"]),
                         (0.5, 0.1, 0.8))
        # 359 lumière : intensité, cône, position, couleur, gains.
        got = self.sample({
            "kind": "light", "times_ms": [0, 500, 1000],
            "keyframes": [
                {"at_ms": 0, "interpolation": "linear",
                 "value": {"intensity": 0, "color": "#FF0000",
                           "cone_deg": 30, "x": 0.2}},
                {"at_ms": 1000,
                 "value": {"intensity": 2, "color": "#0000FF",
                           "cone_deg": 90, "x": 0.8}}]})
        self.assertEqual(got["matrice_id"], 359)
        mid = got["samples"][1]["value"]
        self.assertEqual((mid["intensity"], mid["cone_deg"],
                          mid["x"], mid["gain_rgb"]),
                         (1.0, 60.0, 0.5, [0.5, 0.0, 0.5]))
        # 360 profondeur : z, échelle perspective, flou.
        got = self.sample({
            "kind": "depth", "times_ms": [0, 500, 1000],
            "keyframes": [
                {"at_ms": 0, "interpolation": "linear",
                 "value": {"z": 0, "focus_z": 0}},
                {"at_ms": 1000, "value": {"z": 10, "focus_z": 0}}]})
        self.assertEqual(got["matrice_id"], 360)
        self.assertEqual(
            [(s["value"]["z"], s["value"]["perspective_scale"],
              s["value"]["blur_px"]) for s in got["samples"]],
            [(0.0, 1.0, 0.0), (5.0, 0.666667, 10.0),
             (10.0, 0.5, 20.0)])
        # 361 procédural : sinus amplitude 2 à 1 Hz.
        got = self.sample({
            "kind": "procedural", "times_ms": [0, 250, 500, 750],
            "procedural": {"waveform": "sine", "amplitude": 2,
                           "frequency_hz": 1}})
        self.assertEqual(got["matrice_id"], 361)
        self.assertEqual([s["value"]["value"] for s in got["samples"]],
                         [0.0, 2.0, 0.0, -2.0])
        # 362 expression sûre en time/frame.
        got = self.sample({
            "kind": "expression", "times_ms": [0, 500, 1000],
            "expression": "sin(time * pi) + frame / 30"})
        self.assertEqual(got["matrice_id"], 362)
        self.assertEqual([s["value"]["value"] for s in got["samples"]],
                         [0.0, 1.5, 1.0])
        # 363 script déclaratif : deux propriétés par temps.
        got = self.sample({
            "kind": "script", "times_ms": [0, 500, 1000],
            "steps": [
                {"property": "x", "expression": "lerp(0, 1, time)"},
                {"property": "opacity",
                 "expression": "clamp(1 - time, 0, 1)"}]})
        self.assertEqual(got["matrice_id"], 363)
        self.assertEqual([s["value"] for s in got["samples"]],
                         [{"x": 0.0, "opacity": 1.0},
                          {"x": 0.5, "opacity": 0.5},
                          {"x": 1.0, "opacity": 0.0}])
        # 364 particules déterministes (seed), mort après life_ms.
        args = {"kind": "particles", "times_ms": [0, 500, 2500],
                "particles": {"count": 3, "seed": 7,
                              "life_ms": 2000}}
        got, again = self.sample(args), self.sample(args)
        self.assertEqual(got["matrice_id"], 364)
        self.assertEqual(got, again)  # même seed = mêmes positions
        self.assertEqual([s["value"]["alive"]
                          for s in got["samples"]], [3, 3, 0])
        self.assertEqual(len(got["samples"][1]["value"]["positions"]),
                         3)
        # 365 physique : chute, rebond sur le sol (y=0, rayon 0,1).
        got = self.sample({
            "kind": "physics", "times_ms": [0, 500, 1000],
            "physics": {"y": 1, "gravity": -9.81, "radius": 0.1,
                        "bounds": {"min_x": -5, "min_y": 0,
                                   "max_x": 5, "max_y": 5}}})
        self.assertEqual(got["matrice_id"], 365)
        values = [s["value"] for s in got["samples"]]
        self.assertEqual(values[0]["position"], [0.0, 1.0])
        self.assertGreater(values[1]["velocity"][1], 0)  # rebondi
        self.assertGreater(values[2]["position"][1], 0.1)

    def test_refus_types(self):
        for animation in (
                {"kind": "expression", "times_ms": [0],
                 "expression": "__import__('os').system('x')"},
                {"kind": "expression", "times_ms": [0],
                 "expression": "time.__class__"},
                {"kind": "expression", "times_ms": [0],
                 "expression": "9 ** 99"},
                {"kind": "color", "times_ms": [0],
                 "keyframes": [{"at_ms": 0, "value": "rouge"}]},
                {"kind": "mask", "times_ms": [0],
                 "keyframes": [{"at_ms": 0, "value": {
                     "cx": 0.5, "cy": 0.5, "radius": 0.3,
                     "path": [[0, 0]]}}]},
                {"kind": "particles", "times_ms": [0],
                 "particles": {"count": 100000}},
                {"kind": "procedural", "times_ms": [],
                 "procedural": {"waveform": "sine"}},
                {"kind": "inconnu", "times_ms": [0]}):
            got = self.call("yourcut.timeline_analyze", {
                "project_id": "yc_demo",
                "animation_sample": animation})
            self.assertEqual(got["error"]["code"], "invalid_argument",
                             animation)
        # Sans animation_sample : analyse inchangée, pas de clé.
        got = self.call("yourcut.timeline_analyze",
                        {"project_id": "yc_demo"})
        self.assertNotIn("animation_sample", got)

    def test_tools_list_129_et_parametre(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 167)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.timeline_analyze")
        param = spec["inputSchema"]["properties"]["animation_sample"]
        self.assertTrue(param["description"])
        self.assertEqual(
            param["properties"]["kind"]["enum"],
            ["color", "mask", "light", "depth", "procedural",
             "expression", "script", "particles", "physics"])

    def test_pose_reelle_couleur_masque_keyframe_set(self):
        # 356/357 posés pour de vrai (plan approuvé), pas seulement
        # échantillonnés.
        def approve_apply(revision, prop, value, key):
            op = {"op": "keyframe.set", "params": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": prop, "at_ms": 0, "value": value,
                "interpolation": "linear"}}
            preview = self.call("yourcut.plan_preview", {
                "project_id": "yc_demo",
                "expected_revision": revision, "operations": [op]})
            self.assertNotIn("error", preview, preview)
            pending = json.loads(
                (Path(self.tmp.name) / ".yourcut-mcp" / "pending"
                 / f"{preview['plan_id']}.json").read_text(
                     encoding="utf-8"))
            proc = subprocess.run(
                [sys.executable, "-m", "yourcut.mcp.approve",
                 "--root", self.tmp.name, "approve",
                 preview["plan_id"], "--hash", pending["plan_hash"]],
                capture_output=True, text=True, encoding="utf-8",
                cwd=REPO, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            done = self.call("yourcut.keyframe_set", {
                "project_id": "yc_demo", "effect_id": "fx_1",
                "clip_id": "clip_1", "property": prop, "at_ms": 0,
                "value": value, "interpolation": "linear",
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": revision,
                "idempotency_key": key})
            self.assertNotIn("error", done, done)

        approve_apply(3, "color", "#FF0000", "wave10-color")
        approve_apply(4, "mask",
                      {"cx": 0.25, "cy": 0.5, "radius": 0.3},
                      "wave10-mask")
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["revision"], 5)
        params = doc["effects"][0]["params"]
        self.assertEqual(
            params["color"]["keyframes"][0]["color_rgb"],
            [255, 0, 0])
        self.assertEqual(
            params["mask"]["keyframes"][0]["mask_milli"]["cx"], 250)


if __name__ == "__main__":
    unittest.main()
