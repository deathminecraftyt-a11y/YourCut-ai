"""Lot wave50-31 (2026-12-27) — animation/texte, appel MCP réel,
aucun nouvel outil (plafond 130) : extension ``params.anim`` sur
``yourcut.clip_create``/``clip_update`` existants, rendu PNG mesuré
persisté (preuve dans ``clip.params.anim_proof``, relue par
``yourcut.project_unified_get``). Continue w13 sans écraser les
lots 13 (transcription), 22 (UI) et 28 (sécurité/a11y).

Ids : 305 suivi visage, 318 détourage cheveux, 338 animation
vidéos, 339 formes, 340 logos, 342 animation 2D, 391 annotations,
392 bulles, 395 textes 3D, 397 import polices, 409 déformation
caractères, 410 texte trajectoire, 411 texte courbé, 413 lettre
par lettre, 419 bibliothèque typographies.
Aucun faux ML : 305/318 algorithmes locaux déterministes étiquetés
(ml=false), 395 extrusion 2.5D. Limites dans chaque preuve.
"""
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]


def face_grid(cx):
    grid = [["#1d4ed8"] * 32 for _ in range(24)]
    for y in range(6, 18):
        for x in range(cx - 5, cx + 5):
            grid[y][x] = "#e8b08a"  # peau synthétique déclarée
    return grid


def hair_grid():
    grid = [["#00c853"] * 32 for _ in range(24)]  # fond vert
    for x in range(8, 24):
        for y in range(2, 14):
            grid[y][x] = "#2b1a12"  # masse cheveux sombre
    for i, x in enumerate(range(6, 26, 2)):  # brins fins
        for y in range(14, 20):
            grid[y][x] = "#4a3220" if i % 2 else "#3c8c3c"  # brin semi-transparent
    return grid


class LotWave31Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave31-")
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

    def clip(self, anim, text="Quantum"):
        self.n += 1
        payload = {"title": f"lot31-{anim['operation']}",
                   "text": text, "type": "element",
                   "source_mode": "animation",
                   "params": {"anim": anim},
                   "idempotency_key": f"w31-{self.n}"}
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
        self.assertNotIn("error", done,
                         f"{anim['operation']}: {done}")
        proof = done["anim_render"]
        self.assertFalse(proof["ml"])
        for frame in proof["frames"]:
            path = Path(self.root) / frame["file"]
            self.assertTrue(path.is_file(), frame["file"])
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(),
                frame["sha256"])
            self.assertGreater(frame["non_bg_px"], 0)
        return done, proof

    def test_plafond_130_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.clip_create")
        desc = spec["inputSchema"]["properties"]["params"][
            "description"]
        for token in ("face_track(305)", "hair_matte(318)",
                      "font_library(419)", "anim_proof"):
            self.assertIn(token, desc)

    def test_305_318_algorithmes_locaux_sans_ml(self):
        _, proof = self.clip({
            "operation": "face_track",
            "frames_grid": [face_grid(10), face_grid(16),
                            face_grid(22)]})
        self.assertEqual(proof["feature_id"], 305)
        self.assertIn("aucun ML", proof["algorithm"])
        self.assertEqual(proof["tracked_frames"], 3)
        xs = [t["centroid"][0] for t in proof["track"]]
        self.assertLess(xs[0], xs[1])
        self.assertLess(xs[1], xs[2])
        _, proof = self.clip({"operation": "hair_matte",
                              "frame_grid": hair_grid()})
        self.assertEqual(proof["feature_id"], 318)
        self.assertIn("aucun ML", proof["algorithm"])
        self.assertGreater(proof["opaque_px"], 100)
        self.assertGreater(proof["semi_transparent_px"], 0)
        self.assertTrue(0 < proof["alpha_coverage"] < 1)

    def test_338_339_340_342_animations_mesurees(self):
        _, proof = self.clip({"operation": "video_animation",
                              "frames": 5})
        self.assertEqual(proof["feature_id"], 338)
        cents = [f["centroid"][0] for f in proof["frames"]]
        self.assertLess(cents[0], cents[-1])  # déplacement x
        areas = [f["non_bg_px"] for f in proof["frames"]]
        self.assertLess(areas[0], areas[-1])  # scale+opacity
        _, proof = self.clip({"operation": "shape_animation",
                              "shape_from": "circle",
                              "shape_to": "star", "frames": 5})
        self.assertEqual(proof["feature_id"], 339)
        self.assertNotEqual(proof["frames"][0]["sha256"],
                            proof["frames"][-1]["sha256"])
        self.assertLess(proof["frames"][-1]["non_bg_px"],
                        proof["frames"][0]["non_bg_px"])
        _, proof = self.clip({"operation": "logo_animation",
                              "initials": "YC", "frames": 5})
        self.assertEqual(proof["feature_id"], 340)
        self.assertLess(proof["frames"][0]["non_bg_px"],
                        proof["frames"][-1]["non_bg_px"])
        _, proof = self.clip({"operation": "animation_2d",
                              "frames": 9, "bounces": 2})
        self.assertEqual(proof["feature_id"], 342)
        ys = [p[1] for p in proof["ball_trajectory"]]
        self.assertLess(min(ys), max(ys) - 20)  # trajectoire y

    def test_391_392_395_annotation_bulle_texte3d(self):
        _, proof = self.clip({"operation": "annotation",
                              "text": "Regarde ici",
                              "anchor_x": 0.8, "anchor_y": 0.75})
        self.assertEqual(proof["feature_id"], 391)
        self.assertEqual(proof["anchor_px"], [256.0, 135.0])
        bbox = proof["frames"][0]["bbox"]
        self.assertGreaterEqual(bbox[2], 256)  # flèche jusqu'ancre
        _, proof = self.clip({"operation": "speech_bubble",
                              "text": "Salut !", "shape": "ellipse"})
        self.assertEqual(proof["feature_id"], 392)
        _, flat = self.clip({"operation": "text_3d",
                             "text": "Quantum", "depth": 1})
        _, deep = self.clip({"operation": "text_3d",
                             "text": "Quantum", "depth": 24})
        self.assertEqual(deep["feature_id"], 395)
        self.assertIn("2.5D", deep["limits"][0])
        self.assertGreater(deep["frames"][0]["non_bg_px"],
                           flat["frames"][0]["non_bg_px"])

    def test_397_419_polices_import_et_bibliotheque(self):
        fonts_dir = Path(self.root) / ".yourcut-fonts"
        fonts_dir.mkdir()
        src = (REPO / "craft" / "filmcraft" / "assets" / "fonts"
               / "Inter-Regular.ttf")
        shutil.copy(src, fonts_dir / "ma-police.ttf")
        _, proof = self.clip({
            "operation": "font_import", "filename": "ma-police.ttf",
            "license_declared": "OFL-1.1", "text": "Police importée"})
        self.assertEqual(proof["feature_id"], 397)
        self.assertEqual(
            proof["imported_font"]["sha256"],
            hashlib.sha256(src.read_bytes()).hexdigest())
        _, proof = self.clip({"operation": "font_library",
                              "text": "Quantum"})
        self.assertEqual(proof["feature_id"], 419)
        self.assertEqual(len(proof["catalogue"]), 4)
        self.assertTrue(all(c["license"] == "OFL-1.1"
                            for c in proof["catalogue"]))
        self.assertTrue(all(c["present"] and c["sha256"]
                            for c in proof["catalogue"]))
        self.assertEqual(len(proof["imported_fonts"]), 1)

    def test_409_410_411_413_texte_deforme_trajectoire(self):
        for style in ("wave", "arc", "bulge", "skew"):
            _, proof = self.clip({"operation": "warp_characters",
                                  "style": style, "amount": 0.8,
                                  "text": "Quantum"})
            self.assertEqual(proof["feature_id"], 409)
        _, proof = self.clip({
            "operation": "text_on_path", "text": "Quantum",
            "points": [[0.05, 0.8], [0.4, 0.25], [0.95, 0.7]]})
        self.assertEqual(proof["feature_id"], 410)
        self.assertGreater(proof["path_length_px"], 200)
        self.assertEqual(len(proof["glyph_angles_deg"]), 7)
        self.assertGreater(
            max(proof["glyph_angles_deg"])
            - min(proof["glyph_angles_deg"]), 30)
        _, proof = self.clip({"operation": "text_curved",
                              "text": "Quantum", "arc_deg": 140})
        self.assertEqual(proof["feature_id"], 411)
        _, proof = self.clip({"operation": "animate_letters",
                              "text": "Quantum", "frames": 6})
        self.assertEqual(proof["feature_id"], 413)
        visible = proof["visible_letters_per_frame"]
        self.assertEqual(visible, sorted(visible))
        self.assertLess(visible[0], visible[-1])
        self.assertEqual(visible[-1], 7)

    def test_persistance_et_refus_avant_approbation(self):
        done, proof = self.clip({"operation": "text_curved",
                                 "text": "Royalis"})
        project = self.call("yourcut.project_unified_get",
                            {})["project"]
        clip = next(c for c in project["clips"]
                    if c["id"] == done["clip"]["id"])
        self.assertEqual(clip["params"]["anim"]["feature_id"], 411)
        self.assertEqual(
            clip["params"]["anim_proof"]["frames"][0]["sha256"],
            proof["frames"][0]["sha256"])
        # Refus typés avant approbation (pas d'approval_required).
        for anim in ({"operation": "inconnue"},
                     {"operation": "text_curved", "radius": 9999},
                     {"operation": "face_track",
                      "frames_grid": [[["rouge"]]]},
                     {"operation": "font_import",
                      "filename": "../evil.ttf",
                      "license_declared": "OFL-1.1"},
                     {"operation": "font_library",
                      "font_id": "police-inconnue"}):
            self.n += 1
            res = self.call("yourcut.clip_create", {
                "params": {"anim": anim},
                "idempotency_key": f"w31-bad-{self.n}"})
            self.assertEqual(res["error"]["code"],
                             "invalid_argument", anim)


if __name__ == "__main__":
    unittest.main()
