"""Lot wave3-lot02 (2026-12-27) — IDs 365-374, appel MCP réel,
aucun nouvel outil (plafond 167) : extension ``params.anim`` sur
``yourcut.clip_create`` existant, rendu PNG mesuré persisté
(preuve ``clip.params.anim_proof`` relue par
``yourcut.project_unified_get``).

365 simulation physique, 366 gravité, 367 collision, 368 ressorts,
369 déformation de personnages, 370 rigging, 371 squelettes 2D,
372 squelettes 3D, 373 animation par chemin, 374 animation par
texte. Moteur local déterministe (intégration semi-implicite,
FK, skinning linéaire), aucun ML, aucune physique de corps
rigides complète : limites dites dans chaque preuve.
"""
import hashlib
import math
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


class LotWave3Lot02Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave3-lot02-")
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
        payload = {"title": f"lot02-{anim['operation']}",
                   "text": text, "type": "element",
                   "source_mode": "animation",
                   "params": {"anim": anim},
                   "idempotency_key": f"w3l02-{self.n}"}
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
            "idempotency_key": f"w3l02-refus-{self.n}"})
        err = out.get("error") or {}
        self.assertEqual(err.get("code"), "invalid_argument",
                         f"{anim}: {out}")

    def test_plafond_167_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.clip_create")
        desc = spec["inputSchema"]["properties"]["params"][
            "description"]
        for token in ("physics_simulate(365)", "gravity(366)",
                      "collision(367)", "spring(368)",
                      "deform_character(369)", "rig_validate(370)",
                      "skeleton_2d(371)", "skeleton_3d(372)",
                      "path_follow(373)", "text_stagger(374)"):
            self.assertIn(token, desc)

    def test_365_physique_trajectoire_mesuree(self):
        _, proof = self.clip({
            "operation": "physics_simulate", "frames": 6,
            "gravity_px_s2": 900, "vx_px_s": 140, "vy_px_s": -260,
            "duration_ms": 1200, "restitution": 0.75})
        self.assertEqual(proof["feature_id"], 365)
        traj = proof["trajectory_px"]
        self.assertEqual(len(traj), 6)
        # Monte d'abord (vy négatif) puis redescend : y non monotone.
        ys = [p[1] for p in traj]
        self.assertLess(min(ys), ys[0] - 10)
        self.assertGreater(ys[-1], min(ys) + 10)
        # Avance en x de façon monotone (vx constant, pas de mur).
        xs = [p[0] for p in traj]
        self.assertTrue(all(b > a for a, b in zip(xs, xs[1:])))
        self.assertGreater(proof["steps_simulated"], 50)
        self.assertTrue(all(
            f["bbox"][3] < 180 for f in proof["frames"]))

    def test_366_gravite_chute_libre_analytique(self):
        _, proof = self.clip({
            "operation": "gravity", "frames": 5,
            "gravity_px_s2": 980, "drop_px": 120})
        self.assertEqual(proof["feature_id"], 366)
        # Temps de chute mesuré proche de sqrt(2h/g).
        attendu = math.sqrt(2 * 120 / 980)
        self.assertAlmostEqual(proof["fall_time_s"], attendu,
                               delta=0.03)
        self.assertAlmostEqual(proof["analytic_fall_time_s"],
                               attendu, delta=1e-6)
        # Vitesse d'impact proche de g*t.
        self.assertAlmostEqual(proof["impact_velocity_px_s"],
                               980 * attendu, delta=30)
        ys = [p[1] for p in proof["trajectory_px"]]
        self.assertTrue(all(b > a for a, b in zip(ys, ys[1:])))

    def test_367_collision_rebond_restitution(self):
        _, proof = self.clip({
            "operation": "collision", "frames": 8,
            "vx_px_s": 320, "vy_px_s": 200, "gravity_px_s2": 0,
            "restitution": 0.8, "duration_ms": 2000})
        self.assertEqual(proof["feature_id"], 367)
        self.assertGreaterEqual(proof["bounces"], 2)
        # Aucune pénétration des bornes pendant toute la simulation.
        self.assertLessEqual(proof["max_penetration_px"], 0.01)
        # Ratio de restitution mesuré au premier rebond ~ 0,8.
        self.assertAlmostEqual(
            proof["measured_restitution"], 0.8, delta=0.05)
        for x, y in proof["trajectory_px"]:
            self.assertTrue(0 <= x <= 320 and 0 <= y <= 180)

    def test_368_ressort_converge_avec_depassement(self):
        _, proof = self.clip({
            "operation": "spring", "frames": 8,
            "stiffness": 120, "damping": 6, "mass": 1,
            "from_px": 40, "target_px": 240,
            "duration_ms": 2500})
        self.assertEqual(proof["feature_id"], 368)
        # Sous-amorti : dépassement mesuré au-delà de la cible.
        self.assertGreater(proof["overshoot_px"], 5)
        # Converge : erreur finale petite devant l'amplitude.
        self.assertLess(proof["final_error_px"], 2)
        self.assertGreater(proof["settle_time_s"], 0)
        xs = [p[0] for p in proof["trajectory_px"]]
        self.assertLess(xs[0], 240)
        self.assertGreater(max(xs), 240)

    def test_369_deformation_personnage_skinning(self):
        _, proof = self.clip({
            "operation": "deform_character", "frames": 4,
            "bend_deg": 55})
        self.assertEqual(proof["feature_id"], 369)
        self.assertGreater(proof["points"], 50)
        # Déplacement maximal réel et croissant avec l'angle.
        disp = proof["max_displacement_per_frame_px"]
        self.assertEqual(len(disp), 4)
        self.assertLess(disp[0], disp[-1])
        self.assertGreater(disp[-1], 10)
        # La silhouette change entre première et dernière image.
        self.assertNotEqual(proof["frames"][0]["sha256"],
                            proof["frames"][-1]["sha256"])

    def test_370_rigging_valide_et_refus_cycle(self):
        bones = [
            {"name": "bassin", "parent": None, "length": 30},
            {"name": "torse", "parent": "bassin", "length": 40},
            {"name": "tete", "parent": "torse", "length": 25},
            {"name": "bras_g", "parent": "torse", "length": 35},
            {"name": "bras_d", "parent": "torse", "length": 35},
        ]
        _, proof = self.clip({"operation": "rig_validate",
                              "bones": bones, "frames": 3})
        self.assertEqual(proof["feature_id"], 370)
        self.assertEqual(proof["bone_count"], 5)
        self.assertEqual(proof["roots"], ["bassin"])
        self.assertEqual(proof["max_depth"], 2)
        self.assertTrue(proof["valid"])
        # Cycle et parent inconnu refusés avant approbation.
        self.refuse({"operation": "rig_validate", "bones": [
            {"name": "a", "parent": "b", "length": 10},
            {"name": "b", "parent": "a", "length": 10}]})
        self.refuse({"operation": "rig_validate", "bones": [
            {"name": "a", "parent": "fantome", "length": 10}]})

    def test_371_squelette_2d_fk(self):
        _, proof = self.clip({
            "operation": "skeleton_2d", "frames": 4,
            "bone_lengths_px": [60, 50, 40],
            "angles_deg": [-90, 20, 30],
            "angles_end_deg": [-40, 45, 60]})
        self.assertEqual(proof["feature_id"], 371)
        joints = proof["joints_final_px"]
        self.assertEqual(len(joints), 4)  # origine + 3 os
        # Longueurs d'os conservées par la FK (mesure géométrique).
        for (x1, y1), (x2, y2), ln in zip(
                joints, joints[1:], [60, 50, 40]):
            self.assertAlmostEqual(math.hypot(x2 - x1, y2 - y1),
                                   ln, delta=0.5)
        # L'effecteur bouge entre début et fin.
        self.assertNotEqual(proof["end_effector_start_px"],
                            proof["end_effector_final_px"])

    def test_372_squelette_3d_fk_projection(self):
        _, proof = self.clip({
            "operation": "skeleton_3d", "frames": 4,
            "bone_lengths_px": [70, 55, 45],
            "yaw_pitch_deg": [[0, 60], [30, 20], [20, -30]],
            "yaw_pitch_end_deg": [[40, 30], [20, 10], [10, -10]]})
        self.assertEqual(proof["feature_id"], 372)
        joints = proof["joints3d_final"]
        self.assertEqual(len(joints), 4)
        for a, b, ln in zip(joints, joints[1:], [70, 55, 45]):
            self.assertAlmostEqual(math.dist(a, b), ln, delta=0.5)
        # Projection orthographique dans le cadre.
        for x, y in proof["joints_projected_final_px"]:
            self.assertTrue(0 <= x <= 320 and 0 <= y <= 180)

    def test_373_animation_chemin_longueur_arc(self):
        _, proof = self.clip({
            "operation": "path_follow", "frames": 6,
            "points": [[0.08, 0.8], [0.4, 0.25], [0.75, 0.7],
                       [0.93, 0.3]],
            "easing": "ease_in_out"})
        self.assertEqual(proof["feature_id"], 373)
        self.assertGreater(proof["path_length_px"], 300)
        pos = proof["positions_px"]
        self.assertEqual(len(pos), 6)
        # Départ et arrivée sur les extrémités du chemin.
        self.assertAlmostEqual(pos[0][0], 0.08 * 320, delta=2)
        self.assertAlmostEqual(pos[-1][0], 0.93 * 320, delta=2)
        dists = proof["arc_distance_per_frame_px"]
        self.assertTrue(all(b >= a for a, b in zip(dists,
                                                   dists[1:])))
        self.assertAlmostEqual(dists[-1], proof["path_length_px"],
                               delta=1)

    def test_374_animation_texte_stagger_mesure(self):
        _, proof = self.clip({
            "operation": "text_stagger", "frames": 6,
            "text": "Quantum", "stagger": 0.09,
            "easing": "ease_out"})
        self.assertEqual(proof["feature_id"], 374)
        chars = proof["chars_final"]
        self.assertEqual(len(chars), 7)
        self.assertTrue(all(c["opacity"] == 1.0 for c in chars))
        self.assertTrue(all(c["y_offset_px"] == 0.0
                            for c in chars))
        # Au milieu, les opacités sont décalées (pas toutes égales).
        mid = [c["opacity"] for c in proof["chars_mid"]]
        self.assertGreater(max(mid) - min(mid), 0.2)
        self.assertTrue(all(b <= a for a, b in zip(mid, mid[1:])))
        visible = proof["visible_chars_per_frame"]
        self.assertLess(visible[0], visible[-1])
        self.assertEqual(visible[-1], 7)

    def test_refus_parametres_hors_bornes(self):
        self.refuse({"operation": "physics_simulate",
                     "gravity_px_s2": 99999})
        self.refuse({"operation": "collision",
                     "restitution": 1.5})
        self.refuse({"operation": "spring", "mass": 0})
        self.refuse({"operation": "skeleton_2d",
                     "bone_lengths_px": [10, 10],
                     "angles_deg": [0]})
        self.refuse({"operation": "path_follow",
                     "points": [[0.1, 0.1]]})
        self.refuse({"operation": "text_stagger",
                     "stagger": 2})
        self.refuse({"operation": "gravity", "inconnu": 1})

    def test_preuve_relue_projet_unifie(self):
        done, proof = self.clip({
            "operation": "spring", "frames": 4,
            "stiffness": 90, "damping": 8})
        projet = self.call("yourcut.project_unified_get", {})
        clips = projet.get("clips") or projet.get(
            "project", {}).get("clips", [])
        relu = [c for c in clips
                if (c.get("params") or {}).get("anim_proof")]
        self.assertTrue(relu, projet)
        self.assertEqual(
            relu[-1]["params"]["anim_proof"]["feature_id"], 368)
        self.assertEqual(
            relu[-1]["params"]["anim_proof"]["frames"][0]
            ["sha256"], proof["frames"][0]["sha256"])


if __name__ == "__main__":
    unittest.main()
