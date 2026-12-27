"""Lot wave5 animation359 (2026-12-27) — IDs 359-364, MCP réel,
0 nouvel outil (plafond 167) : params.anim sur clip_create existant,
PNG mesuré persisté, preuve params.anim_proof relue.
359 lumière, 360 profondeur, 361 procédurale, 362 expressions,
363 scripts, 364 particules. Moteur local déterministe, aucun ML ;
limites dites dans chaque preuve (2D/2.5D borné, DSL déclaratif).
"""
import hashlib
import math
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


class LotWave5Anim359Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave5-359-")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def clip(self, anim):
        self.n += 1
        payload = {"title": f"anim359-{anim['operation']}",
                   "text": "Quantum", "type": "element",
                   "source_mode": "animation",
                   "params": {"anim": anim},
                   "idempotency_key": f"w5a359-{self.n}"}
        first = self.call("yourcut.clip_create", payload)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{anim['operation']}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.clip_create",
                         {**payload, "approval_request_id": req})
        self.assertNotIn("error", done, f"{anim['operation']}: {done}")
        proof = done["anim_render"]
        self.assertFalse(proof["ml"])
        self.assertTrue(proof["limits"])
        for frame in proof["frames"]:
            path = Path(self.root) / frame["file"]
            self.assertTrue(path.is_file(), frame["file"])
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(),
                frame["sha256"])
            self.assertGreater(frame["non_bg_px"], 0)
        return done, proof

    def refuse(self, anim):
        self.n += 1
        out = self.call("yourcut.clip_create", {
            "title": "refus", "text": "x", "type": "element",
            "source_mode": "animation",
            "params": {"anim": anim},
            "idempotency_key": f"w5a359-refus-{self.n}"})
        err = out.get("error") or {}
        self.assertEqual(err.get("code"), "invalid_argument",
                         f"{anim}: {out}")

    def test_plafond_169_schema(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)  # 167 + 2 interp649 intégrés wave5
        spec = next(t for t in tools
                    if t["name"] == "yourcut.clip_create")
        desc = spec["inputSchema"]["properties"]["params"][
            "description"]
        for token in ("light_animation(359)",
                      "depth_animation(360)",
                      "procedural_animation(361)",
                      "expression_animation(362)",
                      "script_animation(363)",
                      "particles_animation(364)"):
            self.assertIn(token, desc)

    def test_359_lumiere_deplacement_intensite(self):
        _, proof = self.clip({
            "operation": "light_animation", "frames": 5,
            "from_x": 0.2, "to_x": 0.8, "y": 0.5,
            "intensity_from": 0.3, "intensity_to": 1.0,
            "radius_px": 90})
        self.assertEqual(proof["feature_id"], 359)
        xs = [p[0] for p in proof["light_positions_px"]]
        self.assertTrue(all(b > a for a, b in zip(xs, xs[1:])))
        lum = proof["mean_luminance_per_frame"]
        self.assertGreater(lum[-1], lum[0] + 5)
        cx = [f["bright_centroid"][0] for f in proof["frames"]]
        self.assertGreater(cx[-1], cx[0] + 50)

    def test_360_profondeur_perspective_parallaxe(self):
        _, proof = self.clip({
            "operation": "depth_animation", "frames": 5,
            "depth_from": 0, "depth_to": 300,
            "focal_px": 200, "camera_dx_px": 60})
        self.assertEqual(proof["feature_id"], 360)
        scales = proof["subject_scale_per_frame"]
        # perspective : scale = f/(f+z), décroissant, valeur exacte
        self.assertAlmostEqual(scales[0], 1.0, places=3)
        self.assertAlmostEqual(scales[-1], 200 / 500, places=3)
        self.assertTrue(all(b < a for a, b in zip(scales, scales[1:])))
        # parallaxe : couche proche déplace plus que couche lointaine
        shifts = proof["layer_shift_px"]
        self.assertGreater(shifts[0], shifts[-1] + 10)
        radii = proof["subject_radius_px_per_frame"]
        self.assertLess(radii[-1], radii[0] * 0.6)

    def test_361_procedural_sine_noise_deterministe(self):
        _, proof = self.clip({
            "operation": "procedural_animation", "frames": 5,
            "kind": "sine", "amplitude_px": 40, "frequency": 1,
            "duration_s": 1})
        self.assertEqual(proof["feature_id"], 361)
        vals = proof["values_px"]
        for i, v in enumerate(vals):
            attendu = 40 * math.sin(2 * math.pi * i / 4)
            self.assertAlmostEqual(v, attendu, delta=0.01)
        _, p1 = self.clip({
            "operation": "procedural_animation", "frames": 5,
            "kind": "noise", "seed": 7, "amplitude_px": 30})
        _, p2 = self.clip({
            "operation": "procedural_animation", "frames": 5,
            "kind": "noise", "seed": 7, "amplitude_px": 30})
        self.assertEqual(p1["values_px"], p2["values_px"])
        self.assertNotEqual(p1["values_px"], [0.0] * 5)

    def test_362_expression_mesuree_et_refus(self):
        _, proof = self.clip({
            "operation": "expression_animation", "frames": 5,
            "expression": "40*sin(2*pi*time)",
            "property": "y_px", "duration_s": 1})
        self.assertEqual(proof["feature_id"], 362)
        for i, v in enumerate(proof["values"]):
            self.assertAlmostEqual(
                v, 40 * math.sin(2 * math.pi * i / 4), delta=0.01)
        for bad in ("__import__('os')", "time.__class__",
                    "9**9**9", "1/0", "sqrt(-1)", "unknown_var+1",
                    "open('x')"):
            self.refuse({"operation": "expression_animation",
                         "expression": bad})

    def test_363_script_dsl_declaratif(self):
        _, proof = self.clip({
            "operation": "script_animation", "frames": 5,
            "duration_s": 1,
            "steps": [
                {"property": "x_px",
                 "expression": "-60+120*time"},
                {"property": "y_px",
                 "expression": "30*sin(2*pi*time)"},
                {"property": "opacity",
                 "expression": "0.3+0.7*time"}]})
        self.assertEqual(proof["feature_id"], 363)
        frames = proof["script_frames"]
        self.assertEqual(len(frames), 5)
        self.assertAlmostEqual(frames[0]["x_px"], -60, delta=0.01)
        self.assertAlmostEqual(frames[-1]["x_px"], 60, delta=0.01)
        self.assertAlmostEqual(frames[-1]["opacity"], 1.0,
                               delta=0.01)
        self.refuse({"operation": "script_animation", "steps": [
            {"property": "shell", "expression": "1"}]})
        self.refuse({"operation": "script_animation", "steps": [
            {"property": "x_px", "expression": "eval('1')"}]})

    def test_364_particules_vie_centroide(self):
        _, proof = self.clip({
            "operation": "particles_animation", "frames": 6,
            "count": 120, "seed": 3, "gravity_px_s2": 500,
            "spread_px_s": 90, "life_s": 0.5,
            "duration_s": 1})
        self.assertEqual(proof["feature_id"], 364)
        alive = proof["alive_per_frame"]
        self.assertEqual(alive[0], 120)
        self.assertLess(alive[-1], alive[0])
        # Mort progressive (durée de vie par particule).
        self.assertTrue(any(0 < a < alive[0] for a in alive))
        cy = [c[1] for c in proof["centroid_px_per_frame"]
              if c is not None]
        self.assertGreater(cy[min(2, len(cy) - 1)], cy[0])
        _, p2 = self.clip({
            "operation": "particles_animation", "frames": 6,
            "count": 120, "seed": 3, "gravity_px_s2": 500,
            "spread_px_s": 90, "life_s": 0.5, "duration_s": 1})
        self.assertEqual(proof["alive_per_frame"],
                         p2["alive_per_frame"])
        self.assertEqual(
            [f["sha256"] for f in proof["frames"]],
            [f["sha256"] for f in p2["frames"]])

    def test_refus_hors_bornes_avant_approbation(self):
        self.refuse({"operation": "light_animation",
                     "intensity_to": 5})
        self.refuse({"operation": "depth_animation",
                     "depth_to": -10})
        self.refuse({"operation": "procedural_animation",
                     "kind": "chaos"})
        self.refuse({"operation": "particles_animation",
                     "count": 100000})
        self.refuse({"operation": "light_animation",
                     "parametre_inconnu": 1})

    def test_preuve_relue_project_unified_get(self):
        done, proof = self.clip({
            "operation": "particles_animation", "frames": 3,
            "count": 20})
        out = self.call("yourcut.project_unified_get", {})
        txt = str(out)
        self.assertIn("particles_animation", txt)
        self.assertIn("anim_proof", txt)


if __name__ == "__main__":
    unittest.main()
