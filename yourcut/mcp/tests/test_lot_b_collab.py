"""Lot B (2026-12-27) — collaboration prouvée par appel MCP réel.

934 gestion des rôles, 935 administrateur, 936 éditeur,
940 lecteur seul, 941 commentaires projet, 942 commentaires
clip, 943 commentaires timecode, 945 validation des
modifications, 946 validation des exports. Magasin local par
projet (extra_tools), écritures approuvées renforcées.
Limite honnête : local à l'appareil, pas de sync multi-comptes.
"""
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1080, "height": 1920,
                     "fps": {"num": 30, "den": 1}},
        "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principal",
                       "clips": [{"id": "clip_1", "track": "V1",
                                  "start_ticks": 0,
                                  "duration_ticks": 1000}]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotBCollabTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-lotb-")
        make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args, key):
        args = {"project_id": "yc_demo",
                "expected_revision": 3,
                "idempotency_key": key, **args}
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

    def test_roles_commentaires_validations(self):
        # 934/935/936/940 : rôles admin, editor, viewer.
        for member, role in (("mahmoudi", "admin"),
                             ("monteur1", "editor"),
                             ("lecteur1", "viewer")):
            self.write("yourcut.collab_member_update", {
                "member_id": member, "action": "upsert",
                "role": role}, f"lotb-{member}")
        members = self.call("yourcut.collab_member_list",
                            {"project_id": "yc_demo"})
        roles = {m["member_id"]: m["role"]
                 for m in members["members"]}
        self.assertEqual(roles, {"mahmoudi": "admin",
                                 "monteur1": "editor",
                                 "lecteur1": "viewer"})
        for member, perm, attendu in (
                ("mahmoudi", "admin", True),
                ("monteur1", "edit", True),
                ("monteur1", "admin", False),
                ("lecteur1", "read", True),
                ("lecteur1", "edit", False)):
            got = self.call("yourcut.collab_permission_check", {
                "project_id": "yc_demo", "member_id": member,
                "permission": perm})
            self.assertEqual(got["allowed"], attendu, got)
        # 941/942/943 : commentaires projet, clip, timecode.
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "text": "Note projet",
            "target_type": "project"}, "lotb-c1")
        self.write("yourcut.comment_create", {
            "author_id": "monteur1", "text": "Note clip",
            "target_type": "clip", "target_id": "clip_1"},
            "lotb-c2")
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "text": "À 1,5 s",
            "target_type": "timeline", "at_ms": 1500},
            "lotb-c3")
        comments = self.call("yourcut.comment_list",
                             {"project_id": "yc_demo"})
        textes = {c["text"] for c in comments["comments"]}
        self.assertEqual(
            textes, {"Note projet", "Note clip", "À 1,5 s"})
        # 945/946 : validation modifications + exports.
        for i, titre in enumerate(("Valider les modifications",
                      "Valider l'export")):
            review = self.write("yourcut.collab_review_create", {
                "author_id": "monteur1", "title": titre},
                f"lotb-r{i}")
            rid = review.get("review_id") or review.get(
                "review", {}).get("review_id")
            self.assertTrue(rid, review)
            decided = self.write(
                "yourcut.collab_review_decide", {
                    "review_id": rid, "decider_id": "mahmoudi",
                    "decision": "approve"}, f"lotb-d-{rid}")
            self.assertNotIn("error", decided)


if __name__ == "__main__":
    unittest.main()
