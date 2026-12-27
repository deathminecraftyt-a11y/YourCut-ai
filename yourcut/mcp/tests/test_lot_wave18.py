"""Lot 18 vague max50 (2026-12-27) — scène 3D + DNxHD/DNxHR.

IDs 738-746, 748-751, 753 (scène 3D) et 776/777 (DNxHD/DNxHR)
prouvés par appels MCP réels : état relu via scene3d_scene_get,
rendus PNG avant/après comparés par sha256 + statistiques pixel,
exports DNx vérifiés par ffprobe (codec/profil/dimensions).
Limites : rasterizer logiciel (cube, textures procédurales,
squelette d'articulations), pas de glTF/skinning/shadow maps.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TOOLS = [
    "yourcut.scene3d_scene_get", "yourcut.scene3d_rotation_set",
    "yourcut.scene3d_position_set", "yourcut.scene3d_scale_set",
    "yourcut.scene3d_material_set", "yourcut.scene3d_texture_set",
    "yourcut.scene3d_light_set", "yourcut.scene3d_camera_set",
    "yourcut.scene3d_shadows_set",
    "yourcut.scene3d_reflections_set", "yourcut.scene3d_dof_set",
    "yourcut.scene3d_camera_animation_set",
    "yourcut.scene3d_object_animation_set",
    "yourcut.scene3d_character_animation_set",
    "yourcut.scene3d_particles_set",
    "yourcut.scene3d_render_create",
    "yourcut.format_dnxhd_export", "yourcut.format_dnxhr_export",
]


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1280, "height": 720,
                     "fps": {"num": 25, "den": 1}},
        "assets": [{"id": "asset_1", "kind": "video",
                    "paths": ["media/rush.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principal",
                       "clips": []}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class LotWave18Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave18-")
        self.bundle = make_bundle(self.root)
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

    def write(self, name, args):
        self.n += 1
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"wave18-{self.n}", **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def render(self, at_ms=0):
        out = self.write("yourcut.scene3d_render_create", {
            "width": 320, "height": 180, "at_ms": at_ms})
        path = self.bundle / out["file"]
        self.assertTrue(path.is_file(), out)
        data = path.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         out["sha256"])
        self.assertEqual(len(data), out["size_bytes"])
        self.assertGreater(out["non_background_ratio"], 0.05, out)
        return out

    def test_tools_list(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                             "method": "tools/list", "params": {}})
        names = [t["name"] for t in r["result"]["tools"]]
        for tool in TOOLS:
            self.assertIn(tool, names)
        self.assertEqual(len(names), 167)  # 129 + 18 lot 18

    def test_scene3d_etat_et_rendu(self):
        # 739/738/740 : position, rotation, échelle.
        self.write("yourcut.scene3d_position_set", {
            "object_id": "cube1",
            "position": {"x": 0, "y": 0, "z": 0}})
        before = self.render()
        self.write("yourcut.scene3d_rotation_set", {
            "object_id": "cube1",
            "rotation_deg": {"x": 20, "y": 45, "z": 0}})
        self.write("yourcut.scene3d_scale_set", {
            "object_id": "cube1", "scale_uniform": 1.4})
        # 741/742 : matériau + texture.
        self.write("yourcut.scene3d_material_set", {
            "object_id": "cube1", "color": "#2255cc",
            "metallic": 0.8, "roughness": 0.25})
        self.write("yourcut.scene3d_texture_set", {
            "object_id": "cube1", "slot": "base",
            "pattern": "checker", "color": "#ffffff", "scale": 4})
        # 743/744 : lumière + caméra.
        self.write("yourcut.scene3d_light_set", {
            "light_id": "key", "kind": "point",
            "position": {"x": 3, "y": 4, "z": 4},
            "color": "#ffe0b0", "intensity": 1.6})
        self.write("yourcut.scene3d_camera_set", {
            "camera_id": "cam1",
            "position": {"x": 0, "y": 1.6, "z": 6},
            "look_at": {"x": 0, "y": 0, "z": 0},
            "fov_deg": 50, "active": True})
        after = self.render()
        self.assertNotEqual(before["sha256"], after["sha256"])
        self.assertNotEqual(before["mean_rgb"], after["mean_rgb"])
        # 745 ombres / 746 reflets / 748 profondeur de champ :
        # chaque bascule change réellement les pixels.
        self.write("yourcut.scene3d_shadows_set",
                   {"enabled": False})
        no_shadow = self.render()
        self.assertNotEqual(after["sha256"], no_shadow["sha256"])
        self.write("yourcut.scene3d_shadows_set",
                   {"enabled": True, "opacity": 0.7})
        self.write("yourcut.scene3d_reflections_set", {
            "enabled": True, "strength": 0.9,
            "env_color": "#87ceeb"})
        reflected = self.render()
        self.assertNotEqual(no_shadow["sha256"],
                            reflected["sha256"])
        self.write("yourcut.scene3d_dof_set", {
            "enabled": True, "focus_distance": 6, "aperture": 1})
        dof = self.render()
        self.assertNotEqual(reflected["sha256"], dof["sha256"])
        self.write("yourcut.scene3d_dof_set", {"enabled": False})
        # 753 particules seedées.
        self.write("yourcut.scene3d_particles_set", {
            "emitter_id": "sparks",
            "position": {"x": 0, "y": -0.5, "z": 0},
            "count": 300, "seed": 7, "speed": 2.5,
            "color": "#ffd75e"})
        particles = self.render(at_ms=500)
        self.assertEqual(particles["particles"], 300)
        self.assertNotEqual(reflected["sha256"],
                            particles["sha256"])
        # 750 animation objet + 749 animation caméra.
        self.write("yourcut.scene3d_object_animation_set", {
            "object_id": "cube1",
            "keyframes": [
                {"at_ms": 0,
                 "position": {"x": -1.5, "y": 0, "z": 0},
                 "rotation_deg": {"x": 0, "y": 0, "z": 0}},
                {"at_ms": 1000,
                 "position": {"x": 1.5, "y": 0.5, "z": 0},
                 "rotation_deg": {"x": 0, "y": 180, "z": 0}}]})
        frame0 = self.render(at_ms=0)
        frame1 = self.render(at_ms=1000)
        self.assertNotEqual(frame0["sha256"], frame1["sha256"])
        self.write("yourcut.scene3d_camera_animation_set", {
            "camera_id": "cam1",
            "keyframes": [
                {"at_ms": 0,
                 "position": {"x": -3, "y": 1.6, "z": 6},
                 "look_at": {"x": 0, "y": 0, "z": 0}},
                {"at_ms": 1000,
                 "position": {"x": 3, "y": 2.5, "z": 6},
                 "look_at": {"x": 0, "y": 0, "z": 0}}]})
        cam0 = self.render(at_ms=0)
        cam1 = self.render(at_ms=1000)
        self.assertNotEqual(cam0["sha256"], cam1["sha256"])
        # 751 personnage : clip d'articulations en boucle.
        self.write("yourcut.scene3d_character_animation_set", {
            "object_id": "hero", "clip_id": "wave", "loop": True,
            "keyframes": [
                {"at_ms": 0, "joints": {"arm_r": 10, "leg_l": 20,
                                        "leg_r": -20}},
                {"at_ms": 500, "joints": {"arm_r": 140,
                                          "leg_l": -20,
                                          "leg_r": 20}},
                {"at_ms": 1000, "joints": {"arm_r": 10,
                                           "leg_l": 20,
                                           "leg_r": -20}}]})
        self.write("yourcut.scene3d_position_set", {
            "object_id": "hero",
            "position": {"x": 1.8, "y": 0.2, "z": 0}})
        hero0 = self.render(at_ms=0)
        hero1 = self.render(at_ms=500)
        self.assertNotEqual(hero0["sha256"], hero1["sha256"])
        # État relu complet.
        state = self.call("yourcut.scene3d_scene_get",
                          {"project_id": "yc_demo"})["scene"]
        cube = state["objects"]["cube1"]
        self.assertEqual(cube["scale"],
                         {"x": 1.4, "y": 1.4, "z": 1.4})
        self.assertEqual(cube["material"]["color"], "#2255cc")
        self.assertEqual(cube["textures"]["base"]["pattern"],
                         "checker")
        self.assertEqual(state["lights"]["key"]["kind"], "point")
        self.assertEqual(state["active_camera"], "cam1")
        self.assertTrue(state["shadows"]["enabled"])
        self.assertTrue(state["reflections"]["enabled"])
        self.assertFalse(state["dof"]["enabled"])
        self.assertEqual(state["particles"]["sparks"]["count"], 300)
        self.assertEqual(
            state["objects"]["hero"]["character"]["clip_id"],
            "wave")
        self.assertEqual(len(cube["animation"]["keyframes"]), 2)
        self.assertEqual(
            len(state["cameras"]["cam1"]["animation"]
                ["keyframes"]), 2)

    def test_refus_avant_approbation(self):
        bad = self.call("yourcut.scene3d_scale_set", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "wave18-bad1", "object_id": "x",
            "scale_uniform": -1})
        self.assertEqual(bad["error"]["code"], "invalid_argument")
        bad = self.call("yourcut.format_dnxhd_export", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "wave18-bad2",
            "width": 640, "height": 360})
        self.assertEqual(bad["error"]["code"], "invalid_argument")
        bad = self.call("yourcut.scene3d_rotation_set", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "wave18-bad3", "object_id": "x",
            "rotation_deg": {"x": 0, "y": 0, "z": 0},
            "shell": "rm"})
        self.assertEqual(bad["error"]["code"],
                         "raw_command_refused")

    @unittest.skipUnless(shutil.which("ffmpeg")
                         and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe requis")
    def test_dnxhd_dnxhr_fichiers_verifies(self):
        # Asset vidéo réel dans le bundle pour la source asset.
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v",
             "error", "-f", "lavfi", "-i",
             "testsrc2=size=640x360:rate=25:duration=0.48",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             str(self.bundle / "media" / "rush.mp4")],
            check=True, timeout=120)
        self.write("yourcut.scene3d_position_set", {
            "object_id": "cube1",
            "position": {"x": 0, "y": 0, "z": 0}})
        self.write("yourcut.scene3d_object_animation_set", {
            "object_id": "cube1",
            "keyframes": [
                {"at_ms": 0,
                 "rotation_deg": {"x": 0, "y": 0, "z": 0}},
                {"at_ms": 1000,
                 "rotation_deg": {"x": 0, "y": 180, "z": 0}}]})
        # 776 DNxHD depuis asset : 1280x720, profil DNXHD.
        hd = self.write("yourcut.format_dnxhd_export", {
            "source": "asset", "asset_id": "asset_1",
            "width": 1280, "height": 720, "fps": 25,
            "bitrate_mbps": 90})
        self._check_export(hd, "DNXHD", 1280, 720)
        # 777 DNxHR HQ depuis la scène rendue.
        hr = self.write("yourcut.format_dnxhr_export", {
            "source": "scene", "profile": "hq", "width": 640,
            "height": 360, "fps": 25, "duration_ms": 480})
        self._check_export(hr, "DNXHR HQ", 640, 360)
        # 777 DNxHR HQX (10 bits) depuis asset.
        hqx = self.write("yourcut.format_dnxhr_export", {
            "source": "asset", "asset_id": "asset_1",
            "profile": "hqx", "width": 640, "height": 360,
            "fps": 25})
        self._check_export(hqx, "DNXHR HQX", 640, 360)
        self.assertEqual(hqx["ffprobe"]["pix_fmt"], "yuv422p10le")

    def _check_export(self, out, profile, width, height):
        path = self.bundle / out["file"]
        self.assertTrue(path.is_file(), out)
        data = path.read_bytes()
        self.assertGreater(len(data), 10000)
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         out["sha256"])
        probe = out["ffprobe"]
        self.assertEqual(probe["codec_name"], "dnxhd")
        self.assertEqual(probe["profile"], profile)
        self.assertEqual(probe["width"], width)
        self.assertEqual(probe["height"], height)


if __name__ == "__main__":
    unittest.main()
