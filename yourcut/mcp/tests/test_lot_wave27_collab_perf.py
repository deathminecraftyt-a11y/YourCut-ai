"""Lot wave27 (relance après lot10) — collaboration/perf, IDs
958,959,960,961,962,963,964,965,966,968,975,986,988,991,992,993,1000.

Aucun nouvel outil : extensions des outils existants
(collab_*/comment_*/share_link_*, system_capability_list,
asset_proxy_*), prouvées par appels MCP réels (McpServer.handle),
persistance relue par une nouvelle instance serveur, mesures
réelles de la machine (CPU/RAM /proc, GPU honnête, micro-encodage
ffmpeg matériel), média réel généré pour les proxies adaptatifs.
Limites honnêtes : collaboration locale à l'appareil (pas de sync
multi-comptes, pas de push), GPU/encodage matériel selon le
matériel présent — jamais simulés.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave27Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        (self.bundle / "media").mkdir(parents=True)
        video = self.bundle / "media" / "source.mp4"
        subprocess.run(
            [FFMPEG, "-y", "-hide_banner", "-nostdin", "-f", "lavfi",
             "-i", "color=blue:s=1920x1080:r=25:d=1", "-f", "lavfi",
             "-i", "sine=frequency=440:duration=1", "-map", "0:v",
             "-map", "1:a", "-shortest", "-c:v", "libx264",
             "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)],
            check=True, capture_output=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo wave27",
            "revision": 3,
            "settings": {"width": 1920, "height": 1080},
            "documents": [],
            "assets": [{"id": "asset_video1", "kind": "video",
                        "sha256": _sha(video),
                        "paths": ["media/source.mp4"],
                        "probe": {"width": 1920, "height": 1080}}],
            "timelines": [], "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
        }
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device.key"
        env = mock.patch.dict(
            os.environ, {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.srv = self._server()

    def _server(self):
        srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(srv.close)
        return srv

    def call(self, name, args, srv=None):
        r = (srv or self.srv).handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args, key, expect_error=None):
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key, **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        if expect_error:
            self.assertEqual((done.get("error") or {}).get("code"),
                             expect_error, f"{name}: {done}")
        else:
            self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def board(self, view, srv=None, **extra):
        return self.call("yourcut.comment_list",
                         {"project_id": "yc_demo", "view": view,
                          **extra}, srv=srv)

    def test_collaboration_958_a_968(self):
        # 958 espaces communs + membres/rôles.
        for member, role in (("mahmoudi", "admin"),
                             ("monteur1", "editor"),
                             ("lecteur1", "viewer")):
            self.write("yourcut.collab_member_update", {
                "member_id": member, "action": "upsert",
                "role": role, "workspace_id": "espace_montage",
                "workspace_name": "Montage"}, f"w27-m-{member}")
        members = self.call("yourcut.collab_member_list", {
            "project_id": "yc_demo",
            "workspace_id": "espace_montage"})
        self.assertEqual(members["total"], 3)
        self.assertEqual(members["workspaces"][0]["name"], "Montage")
        self.assertEqual(
            len(members["workspaces"][0]["member_ids"]), 3)
        # 968 accès sécurisé : rôle + espace + jeton de partage.
        perm = self.call("yourcut.collab_permission_check", {
            "project_id": "yc_demo", "member_id": "lecteur1",
            "permission": "edit", "workspace_id": "espace_montage"})
        self.assertFalse(perm["allowed"])
        self.assertTrue(perm["workspace_member"])
        share = self.write("yourcut.share_link_create",
                           {"role": "viewer", "label": "relecture"},
                           "w27-share")
        perm = self.call("yourcut.collab_permission_check", {
            "project_id": "yc_demo", "member_id": "inconnu",
            "permission": "read", "share_token": share["token"]})
        self.assertTrue(perm["allowed"], perm)
        self.assertTrue(perm["share_link"]["valid"])
        perm = self.call("yourcut.collab_permission_check", {
            "project_id": "yc_demo", "member_id": "inconnu",
            "permission": "edit", "share_token": share["token"]})
        self.assertFalse(perm["allowed"])
        self.write("yourcut.share_link_revoke",
                   {"share_id": share["share_id"]}, "w27-revoke")
        perm = self.call("yourcut.collab_permission_check", {
            "project_id": "yc_demo", "member_id": "inconnu",
            "permission": "read", "share_token": share["token"]})
        self.assertFalse(perm["allowed"])
        self.assertEqual(perm["share_link"]["reason"], "revoked")
        # 960 discussions internes + 959 notification au participant.
        first = self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "text": "On coupe où ?",
            "discussion_title": "Choix du plan",
            "workspace_id": "espace_montage"}, "w27-disc1")
        thread_id = first["thread_id"]
        self.assertTrue(thread_id)
        self.write("yourcut.comment_create", {
            "author_id": "monteur1", "text": "À 1,5 s",
            "thread_id": thread_id}, "w27-disc2")
        discussions = self.board("discussions")
        self.assertEqual(discussions["total"], 1)
        self.assertEqual(discussions["items"][0]["message_count"], 2)
        notifs = self.board("notifications", member_id="mahmoudi",
                            unread_only=True)
        self.assertGreaterEqual(notifs["unread"], 1)
        notif_id = notifs["items"][0]["notification_id"]
        acked = self.write("yourcut.comment_update",
                           {"notification_id": notif_id,
                            "read": True}, "w27-ack")
        self.assertTrue(acked["read"])
        # 961/962/964 tâches, attribution vérifiée, délai dépassé.
        past = int(time.time()) - 3600
        task = self.write("yourcut.collab_review_create", {
            "author_id": "mahmoudi", "kind": "task",
            "title": "Étalonner le plan 1",
            "assignee_id": "monteur1", "due_at": past,
            "priority": "high",
            "workspace_id": "espace_montage"}, "w27-task1")
        self.assertTrue(task["overdue"], task)
        self.write("yourcut.collab_review_create", {
            "author_id": "mahmoudi", "kind": "task",
            "title": "Tâche orpheline", "assignee_id": "fantome"},
            "w27-task-bad", expect_error="assignee_not_member")
        task2 = self.write("yourcut.collab_review_create", {
            "author_id": "mahmoudi", "kind": "task",
            "title": "Exporter le brouillon",
            "assignee_id": "monteur1",
            "due_at": int(time.time()) + 86400}, "w27-task2")
        # 963 progression + réattribution 962.
        updated = self.write("yourcut.collab_review_decide", {
            "action": "task_update", "task_id": task["task_id"],
            "decider_id": "monteur1", "status": "in_progress",
            "progress_percent": 40}, "w27-task-upd")
        self.assertEqual(updated["progress_percent"], 40)
        self.write("yourcut.collab_review_decide", {
            "action": "task_update", "task_id": task2["task_id"],
            "decider_id": "mahmoudi", "status": "done"},
            "w27-task-done")
        progress = self.board("progress")
        self.assertEqual(progress["total"], 2)
        self.assertEqual(progress["done"], 1)
        self.assertEqual(progress["percent_done"], 50.0)
        self.assertEqual(progress["overdue"], 1)
        self.assertEqual(
            progress["by_assignee"]["monteur1"]["total"], 2)
        deadlines = self.board("deadlines")
        self.assertEqual(deadlines["overdue"], 1)
        self.assertTrue(deadlines["items"][0]["overdue"])
        mine = self.board("tasks", member_id="monteur1",
                          status="in_progress")
        self.assertEqual(mine["total"], 1)
        # 965 révision collaborative + 966 historique validations.
        review = self.write("yourcut.collab_review_create", {
            "author_id": "monteur1", "title": "Valider le montage",
            "reviewers": ["mahmoudi"],
            "due_at": int(time.time()) + 3600,
            "workspace_id": "espace_montage"}, "w27-review")
        decided = self.write("yourcut.collab_review_decide", {
            "review_id": review["review_id"],
            "decider_id": "mahmoudi", "decision": "approve",
            "note": "OK"}, "w27-decide")
        self.assertEqual(decided["status"], "decided")
        history = self.board("validations")
        self.assertEqual(history["total"], 1)
        self.assertEqual(history["items"][0]["decision"], "approve")
        self.assertEqual(history["items"][0]["decider_id"],
                         "mahmoudi")
        reviews = self.board("reviews", status="decided")
        self.assertEqual(reviews["total"], 1)
        # 959 : assigné et auteur notifiés, persistés.
        notifs = self.board("notifications", member_id="monteur1")
        kinds = {n["kind"] for n in notifs["items"]}
        self.assertIn("task_assigned", kinds)
        self.assertIn("review_decided", kinds)
        # Persistance : nouvelle instance serveur, même racine.
        srv2 = self._server()
        self.assertEqual(self.board("tasks", srv=srv2)["total"], 2)
        self.assertEqual(
            self.board("validations", srv=srv2)["total"], 1)
        self.assertEqual(
            self.board("workspaces", srv=srv2)["total"], 1)
        store = json.loads(
            (self.root / ".yourcut-collab.json").read_text())
        entry = store["projects"]["yc_demo"]
        self.assertEqual(len(entry["validation_history"]), 1)
        self.assertIn("espace_montage", entry["workspaces"])

    def test_perf_975_991_992_993_et_reprise_1000(self):
        # Trace de plantage simulée sur disque réel : écriture
        # interrompue (.tmp), snapshot, verrou expiré.
        snap_dir = self.bundle / "history" / "snapshots"
        snap_dir.mkdir(parents=True)
        (snap_dir / "avant-plantage.json").write_text(json.dumps({
            "snapshot_id": "avant-plantage", "revision": 3}))
        (self.bundle / ".yourcut.json.tmp").write_text("{partiel")
        self.write("yourcut.collab_lock_acquire",
                   {"holder_id": "mahmoudi", "ttl_s": 30},
                   "w27-lock")
        store_path = self.root / ".yourcut-collab.json"
        store = json.loads(store_path.read_text())
        store["projects"]["yc_demo"]["locks"]["project"][
            "expires_at"] = 1  # plantage avant libération
        store_path.write_text(json.dumps(store))
        result = self.call("yourcut.system_capability_list", {
            "include_perf": True, "sample_ms": 100,
            "probe_hardware_encoders": True,
            "project_id": "yc_demo"})
        self.assertNotIn("error", result, result)
        perf = result["perf"]
        # 991 CPU réel /proc/stat, 993 RAM réelle.
        self.assertIsNotNone(perf["cpu"]["utilization_percent"])
        self.assertGreaterEqual(
            len(perf["cpu"]["per_core_percent"]), 1)
        self.assertGreater(perf["ram"]["total_bytes"], 0)
        self.assertGreater(perf["ram"]["process_rss_bytes"], 0)
        self.assertGreaterEqual(perf["ram"]["used_percent"], 0)
        # 992 GPU : mesuré ou null honnête, jamais inventé.
        gpu = perf["gpu"]
        if gpu["available"]:
            self.assertIsNotNone(gpu["utilization_percent"])
        else:
            self.assertIsNone(gpu["utilization_percent"])
            self.assertIn("reason_fr", gpu)
        # 975 encodage matériel : testé, pas seulement listé.
        hw = result["hardware_encoding"]
        self.assertTrue(hw["ffmpeg"])
        names = {e["encoder"] for e in hw["encoders"]}
        self.assertIn("h264_nvenc", names)
        for entry in hw["encoders"]:
            self.assertIsInstance(entry["works"], bool)
            if entry["works"]:
                self.assertTrue(entry["listed_by_ffmpeg"])
        self.assertEqual(hw["any_working"],
                         any(e["works"] for e in hw["encoders"]))
        # 1000 reprise après plantage.
        recovery = result["recovery"]
        self.assertTrue(recovery["document_readable"])
        self.assertEqual(recovery["revision"], 3)
        self.assertTrue(recovery["recoverable"])
        self.assertEqual(
            len(recovery["interrupted_writes"]), 1)
        self.assertEqual(recovery["snapshots"][0]["snapshot_id"],
                         "avant-plantage")
        self.assertIn("project", recovery["expired_locks"])
        self.assertTrue(recovery["actions_fr"])

    def test_proxies_adaptatifs_986_qualite_auto_988(self):
        status = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_video1",
            "drop_rate": 0.2, "frames_measured": 120})
        self.assertNotIn("error", status, status)
        plan = status["adaptive_plan"]
        self.assertEqual(plan["recommended_preset"], "proxy-360p")
        self.assertTrue(plan["needs_creation"])
        self.assertEqual(
            plan["playback_quality"]["source"], "proxy")
        self.assertIn("load_per_core",
                      plan["playback_quality"]["machine"])
        # Fenêtre trop courte : pas de décision inventée.
        short = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_video1",
            "drop_rate": 0.5, "frames_measured": 10})
        self.assertEqual(short["adaptive_plan"]["playback_quality"]
                         ["source"], "keep")
        # Création réelle du preset adaptatif recommandé.
        created = self.write("yourcut.asset_proxy_create", {
            "asset_id": "asset_video1", "preset": "proxy-360p"},
            "w27-proxy360")
        self.assertFalse(created["already_created"])
        self.assertEqual(
            (created["proxy"]["width"], created["proxy"]["height"]),
            (640, 360))
        # 988 auto : 20 % d'images perdues -> proxy, persisté.
        toggled = self.write("yourcut.asset_proxy_toggle", {
            "mode": "auto", "drop_rate": 0.2,
            "frames_measured": 120}, "w27-auto-down")
        self.assertEqual(toggled["mode_actif"], "proxy")
        self.assertEqual(toggled["mode_demande"], "auto")
        self.assertEqual(
            toggled["playback_quality"]["preset"], "proxy-360p")
        status = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": "asset_video1"})
        self.assertEqual(status["source_used"], "proxy")
        self.assertEqual(
            status["playback_quality_persisted"]["source"], "proxy")
        # Lecture fluide mesurée -> retour pleine qualité.
        toggled = self.write("yourcut.asset_proxy_toggle", {
            "mode": "auto", "drop_rate": 0.0,
            "frames_measured": 120}, "w27-auto-up")
        self.assertEqual(toggled["mode_actif"], "original")
        doc = json.loads(
            (self.bundle / "yourcut.json").read_text())
        self.assertEqual(doc["settings"]["proxy_mode"], "original")
        self.assertEqual(
            doc["settings"]["playback_quality"]["mode"], "auto")


if __name__ == "__main__":
    unittest.main()
