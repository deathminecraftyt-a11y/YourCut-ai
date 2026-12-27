"""Lot wave35 (2026-12-27) — templates/3D/formats, appel MCP réel.

IDs MATRICE a_creer faisables localement : 726/727 templates
personnalisés création/modification, 747 réfraction, 752 rigging
3D, 754 fluides, 755 fumée, 756 feu, 760 suivi caméra,
761 reconstruction scène, 769 rendu distribué, 770 preview 3D,
775 ProRes RAW, 778 CineForm, 780 MPEG-4 Part 2.
Aucun nouvel outil (131) : extensions template_*/clip_*/
export_format_list seulement, lots wave02/wave23 non écrasés.
Procédural local étiqueté : ni Blender/Mantaflow/COLMAP/ferme
réseau/viewport temps réel ; formats via FFmpeg système relu
ffprobe, ProRes RAW decode-only sans échantillon réel.
"""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

SMALL = {"width": 96, "height": 64}


class LotWave35Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave35-")
        self.srv = self._server()
        self.addCleanup(lambda: self.srv.close())
        self.n = 0

    def _server(self):
        srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        return srv

    def call(self, name, args=None, srv=None):
        r = (srv or self.srv).handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def write(self, name, args):
        self.n += 1
        args = {**args, "idempotency_key": f"wave35-{self.n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name} premier appel: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name} réappel: {done}")
        return done

    def clip_wave35(self, spec, title="wave35"):
        done = self.write("yourcut.clip_create", {
            "title": title, "source_mode": "vfx",
            "params": {"wave35": {**SMALL, **spec}}})
        proof = done["wave35"]
        self.assertEqual(proof["label"], "procedural_local")
        self.assertEqual(done["clip"]["wave35"]["kind"],
                         spec["kind"])
        for artifact in proof["artifacts"]:
            path = Path(self.root) / artifact["path"]
            self.assertTrue(path.is_file(), artifact)
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(),
                artifact["sha256"])
        return done, proof

    def test_aucun_nouvel_outil(self):
        listed = self.srv.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}})["result"]["tools"]
        self.assertEqual(len(listed), 167)

    def test_templates_personnalises_726_727(self):
        created = self.write("yourcut.template_montage_create", {
            "custom_template": {
                "action": "create", "template_id": "perso-intro",
                "name": "Intro Mahmoudi", "mode": "motion",
                "category": "Perso", "text": "Royalis",
                "params": {"duration": 4, "filter": "chaud"}}})
        template = created["template"]
        self.assertTrue(template["custom"])
        self.assertEqual(template["version"], 1)
        self.assertTrue(created["saved"])
        # Doublon + édition d'un intégré refusés avant approbation.
        dup = self.call("yourcut.template_montage_create", {
            "custom_template": {"action": "create",
                                "template_id": "perso-intro",
                                "name": "Doublon"},
            "idempotency_key": "wave35-dup"})
        self.assertEqual(dup["error"]["code"], "template_exists")
        builtin = self.call("yourcut.template_montage_create", {
            "custom_template": {"action": "edit",
                                "template_id": "motion-logo",
                                "name": "Hack"},
            "idempotency_key": "wave35-builtin"})
        self.assertEqual(builtin["error"]["code"],
                         "template_builtin_readonly")
        # 727 : modification versionnée, historique conservé.
        edited = self.write("yourcut.template_montage_create", {
            "custom_template": {
                "action": "edit", "template_id": "perso-intro",
                "name": "Intro Mahmoudi v2", "text": "Royalis !",
                "params": {"filter": "froid"}}})
        self.assertEqual(edited["template"]["version"], 2)
        self.assertEqual(
            edited["template"]["versions"][0]["name"],
            "Intro Mahmoudi")
        self.assertEqual(edited["template"]["params"]["filter"],
                         "froid")
        # Listé, appliqué en brouillon, ajouté au Montage.
        listed = self.call("yourcut.template_unified_list",
                           {"mode": "motion"})
        self.assertIn("perso-intro",
                      [t["id"] for t in listed["templates"]])
        applied = self.call("yourcut.template_apply",
                            {"template_id": "perso-intro"})
        self.assertEqual(applied["draft"]["text"], "Royalis !")
        self.assertFalse(applied["saved"])
        montage = self.write("yourcut.template_montage_create",
                             {"template_id": "perso-intro"})
        self.assertEqual(montage["clip"]["text"], "Royalis !")
        self.assertEqual(montage["active_mode"], "montage")
        # Persistance relue après redémarrage du serveur.
        srv2 = self._server()
        self.addCleanup(srv2.close)
        project = self.call("yourcut.project_unified_get",
                            srv=srv2)["project"]
        self.assertEqual(
            project["customTemplates"][0]["version"], 2)
        listed2 = self.call("yourcut.template_unified_list",
                            {}, srv=srv2)
        self.assertEqual(listed2["total"], 13)  # 9 intégrés + 3 séquences wave29 + 1 perso

    def test_3d_procedural_747_752_754_755_756(self):
        _, proof = self.clip_wave35(
            {"kind": "refraction", "ior": 1.5, "bounces": 2})
        self.assertEqual(proof["matrice_id"], 747)
        self.assertGreater(proof["metrics"]["mean_offset_px"], 0)
        png = Path(self.root) / proof["artifacts"][0]["path"]
        self.assertEqual(png.read_bytes()[:8],
                         b"\x89PNG\r\n\x1a\n")

        _, proof = self.clip_wave35(
            {"kind": "rigging3d", "pose": {"arm_l": [0, 0, 45]}})
        self.assertEqual(proof["matrice_id"], 752)
        self.assertEqual(proof["metrics"]["bone_count"], 11)
        hand = proof["metrics"]["joints_world"]["hand_l"]
        self.assertAlmostEqual(hand[0], -0.6621, places=3)

        for kind, matrice_id in (("fluid", 754), ("smoke", 755),
                                 ("fire", 756)):
            _, proof = self.clip_wave35(
                {"kind": kind, "frames": 4, "particles": 40})
            self.assertEqual(proof["matrice_id"], matrice_id)
            self.assertEqual(len(proof["metrics"]["stats"]), 4)
            self.assertIn("Mantaflow", proof["limitations_fr"])
            if kind == "fluid":  # tombe vers le sol
                self.assertGreater(proof["metrics"]["mean_y_last"],
                                   proof["metrics"]["mean_y_first"])
            else:  # monte (buoyancy)
                self.assertLess(proof["metrics"]["mean_y_last"],
                                proof["metrics"]["mean_y_first"])

    def test_suivi_reconstruction_distribue_preview(self):
        points = [{"id": f"p{i}", "observations": [
            [f, 20 + 10 * i - 3 * f, 30 + 5 * i + f]
            for f in range(4)]} for i in range(5)]
        _, proof = self.clip_wave35(
            {"kind": "camera_track", "points": points})
        self.assertEqual(proof["matrice_id"], 760)
        self.assertFalse(proof["metrics"]["synthetic_input"])
        self.assertEqual(proof["metrics"]["steps"][0]["camera_dx"],
                         3.0)
        self.assertEqual(proof["metrics"]["residual_rms_px"], 0.0)

        _, proof = self.clip_wave35({"kind": "scene_reconstruct",
                                     "points": [
                                         {"id": "a", "x": 10,
                                          "y": 5, "disparity": 40},
                                         {"id": "b", "x": -20,
                                          "y": 0,
                                          "disparity": 10}]})
        self.assertEqual(proof["matrice_id"], 761)
        self.assertAlmostEqual(proof["metrics"]["depth_min_m"], 2.0)
        self.assertAlmostEqual(proof["metrics"]["depth_max_m"], 8.0)

        done, proof = self.clip_wave35(
            {"kind": "render_distributed", "workers": 3,
             "total_frames": 10})
        self.assertEqual(proof["matrice_id"], 769)
        self.assertTrue(proof["metrics"]["coverage_exact"])
        self.assertEqual(
            [c["frames"] for c in proof["metrics"]["chunks"]],
            [4, 3, 3])
        # Reprise par hash : même clip, frames réutilisées.
        again = self.write("yourcut.clip_update", {
            "id": done["clip"]["id"],
            "params": {"wave35": {**SMALL,
                                  "kind": "render_distributed",
                                  "workers": 3,
                                  "total_frames": 10}}})
        self.assertEqual(again["wave35"]["metrics"]["reused_frames"],
                         10)

        _, proof = self.clip_wave35(
            {"kind": "preview3d", "angles_deg": [0, 90]})
        self.assertEqual(proof["matrice_id"], 770)
        self.assertGreater(
            proof["metrics"]["measured_fps_estimate"], 0)
        self.assertIn("temps réel", proof["limitations_fr"])

    @unittest.skipUnless(shutil.which("ffmpeg")
                         and shutil.which("ffprobe"),
                         "FFmpeg système requis")
    def test_formats_775_778_780(self):
        caps = self.call("yourcut.export_format_list",
                         {"format": "cineform"})["wave35_formats"]
        self.assertTrue(caps["cineform"]["encoder"])
        _, proof = self.clip_wave35(
            {"kind": "cineform", "frames": 4})
        self.assertEqual(proof["matrice_id"], 778)
        self.assertEqual(proof["metrics"]["probe"]["codec_name"],
                         "cfhd")
        _, proof = self.clip_wave35(
            {"kind": "mpeg4_part2", "frames": 4})
        self.assertEqual(proof["matrice_id"], 780)
        self.assertEqual(proof["metrics"]["probe"]["codec_name"],
                         "mpeg4")  # Part 2, pas h264
        # 775 decode-only : capacité réelle, aucun échantillon.
        _, proof = self.clip_wave35({"kind": "prores_raw"})
        self.assertEqual(proof["matrice_id"], 775)
        self.assertEqual(proof["status"], "decode_only_no_sample")
        self.assertTrue(proof["metrics"]["decoder_present"])
        self.assertFalse(proof["metrics"]["encoder_present"])
        # Faux échantillon refusé typé ; traversée refusée avant
        # approbation.
        (Path(self.root) / "faux.mov").write_bytes(b"pas une video")
        args = {"title": "faux", "source_mode": "vfx",
                "params": {"wave35": {**SMALL, "kind": "prores_raw",
                                      "input_file": "faux.mov"}},
                "idempotency_key": "wave35-faux-prores"}
        first = self.call("yourcut.clip_create", args)
        req = first["error"]["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.clip_create",
                         {**args, "approval_request_id": req})
        self.assertEqual(done["error"]["code"], "not_prores_raw")
        bad = self.call("yourcut.clip_create", {
            "params": {"wave35": {"kind": "prores_raw",
                                  "input_file": "../secret.mov"}},
            "idempotency_key": "wave35-traversal"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_wave35_invalide_refuse_avant_approbation(self):
        for i, spec in enumerate((
                {"kind": "blender"},
                {"kind": "fluid", "surprise": 1},
                {"kind": "refraction", "ior": 9},
                {"kind": "rigging3d", "preset": "custom",
                 "bones": [{"name": "a", "parent": "b",
                            "rest": [0, 0, 0]}]})):
            bad = self.call("yourcut.clip_create", {
                "params": {"wave35": spec},
                "idempotency_key": f"wave35-bad-{i}"})
            self.assertEqual(bad["error"]["code"],
                             "invalid_argument", spec)

    def test_persistance_projet_unifie(self):
        done, _ = self.clip_wave35({"kind": "refraction"})
        srv2 = self._server()
        self.addCleanup(srv2.close)
        project = self.call("yourcut.project_unified_get",
                            srv=srv2)["project"]
        clip = next(c for c in project["clips"]
                    if c["id"] == done["clip"]["id"])
        self.assertEqual(clip["wave35"]["matrice_id"], 747)
        self.assertEqual(clip["params"]["wave35"]["kind"],
                         "refraction")
        on_disk = json.loads(
            (Path(self.root)
             / ".yourcut-unified-project.json").read_text(
                 encoding="utf-8"))
        self.assertTrue(any(c.get("wave35") for c in
                            on_disk["clips"]))


if __name__ == "__main__":
    unittest.main()
