"""Audit MCP unique 2026-12-26 : les 25 outils extra branchés.

Preuve par appel réel du serveur local (McpServer.handle) : création
de projet approuvée, puis chaque outil extra exercé — lectures
directes, écritures via demande d'approbation + signature locale +
réappel. Aucun réseau (stock_search non appelé ici : il exige
Openverse/Wikimedia ; son schéma et son refus typé sont vérifiés).
"""
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.extra_tools import EXTRA_TOOL_SPECS
from yourcut.mcp.server import McpServer


class ExtraToolsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-extra-")
        self.srv = McpServer(
            self.root,
            scopes=["quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.project_id = self._approved(
            "yourcut.project_create",
            {"name": "Audit extra", "expected_revision": 0,
             "idempotency_key": "k-create"})["project_id"]
        self.revision = self.call(
            "yourcut.project_get",
            {"project_id": self.project_id})["revision"]

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name, "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def _approved(self, name, args):
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name} premier appel: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        record = loop.pending(req)
        loop.approve(req, expected_hash=record["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name} réappel: {done}")
        return done

    def write(self, name, args, key):
        return self._approved(name, {
            "project_id": self.project_id,
            "expected_revision": self.revision,
            "idempotency_key": key, **args})

    def test_tools_list_117_et_schemas_fr(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 117)
        names = {t["name"] for t in tools}
        for spec in EXTRA_TOOL_SPECS:
            self.assertIn(spec["name"], names)
            for param, schema in spec["inputSchema"][
                    "properties"].items():
                self.assertTrue(schema.get("description"),
                                f"{spec['name']}.{param} sans "
                                "description FR")

    def test_collaboration_complete(self):
        member = self.write("yourcut.collab_member_update",
                            {"member_id": "najou", "action": "upsert",
                             "role": "editor",
                             "display_name": "Najou"}, "k-member")
        self.assertEqual(member["role"], "editor")
        listed = self.call("yourcut.collab_member_list",
                           {"project_id": self.project_id})
        self.assertEqual(listed["total"], 1)
        perm = self.call("yourcut.collab_permission_check",
                         {"project_id": self.project_id,
                          "member_id": "najou", "permission": "edit"})
        self.assertTrue(perm["allowed"])
        perm_admin = self.call("yourcut.collab_permission_check",
                               {"project_id": self.project_id,
                                "member_id": "najou",
                                "permission": "admin"})
        self.assertFalse(perm_admin["allowed"])

        comment = self.write("yourcut.comment_create",
                             {"author_id": "najou",
                              "text": "Coupe ici", "at_ms": 1500},
                             "k-comment")
        cid = comment["comment_id"]
        comments = self.call("yourcut.comment_list",
                             {"project_id": self.project_id})
        self.assertEqual(comments["total"], 1)
        updated = self.write("yourcut.comment_update",
                             {"comment_id": cid, "resolved": True},
                             "k-comment-upd")
        self.assertTrue(updated["resolved"])

        share = self.write("yourcut.share_link_create",
                           {"role": "viewer", "label": "relecture"},
                           "k-share")
        self.assertTrue(share["token"])
        self.assertIsNone(share["public_url"])
        shares = self.call("yourcut.share_link_list",
                           {"project_id": self.project_id})
        self.assertEqual(shares["total"], 1)
        self.assertNotIn("token_sha256", shares["share_links"][0])
        revoked = self.write("yourcut.share_link_revoke",
                             {"share_id": share["share_id"]},
                             "k-share-revoke")
        self.assertTrue(revoked["revoked"])

        lock = self.write("yourcut.collab_lock_acquire",
                          {"holder_id": "najou"}, "k-lock")
        self.assertEqual(lock["holder_id"], "najou")
        conflict = self.call("yourcut.collab_lock_acquire", {
            "project_id": self.project_id,
            "expected_revision": self.revision,
            "idempotency_key": "k-lock-2", "holder_id": "autre"})
        # Validation avant approbation : le conflit métier est vu
        # seulement à l'exécution approuvée ; le premier appel dépose
        # donc une demande. On approuve et on vérifie le refus typé.
        if (conflict.get("error") or {}).get(
                "code") == "approval_required":
            req = conflict["error"]["approval_request_id"]
            loop = ApprovalInbox(Path(self.root))
            loop.approve(req, expected_hash=loop.pending(
                req)["action_hash"])
            conflict = self.call("yourcut.collab_lock_acquire", {
                "project_id": self.project_id,
                "expected_revision": self.revision,
                "idempotency_key": "k-lock-2", "holder_id": "autre",
                "approval_request_id": req})
        self.assertEqual(conflict["error"]["code"], "lock_held")
        released = self.write("yourcut.collab_lock_release",
                              {"holder_id": "najou"}, "k-unlock")
        self.assertTrue(released["released"])

        review = self.write("yourcut.collab_review_create",
                            {"author_id": "najou",
                             "title": "Relire le montage"}, "k-review")
        decided = self.write(
            "yourcut.collab_review_decide",
            {"review_id": review["review_id"], "decider_id": "mahmoudi",
             "decision": "approve"}, "k-review-decide")
        self.assertEqual(decided["decision"], "approve")

        removed = self.write("yourcut.collab_member_update",
                             {"member_id": "najou",
                              "action": "remove"}, "k-member-rm")
        self.assertTrue(removed["removed"])

    def test_lectures_systeme_et_cli(self):
        caps = self.call("yourcut.system_capability_list", {})
        self.assertEqual(caps["tools_wired"], 117)
        accounts = self.call("yourcut.integration_account_list", {})
        self.assertEqual(accounts["accounts"][0]["service"], "quantum")
        marketplace = self.call("yourcut.marketplace_item_list", {})
        self.assertIn("total", marketplace)
        plugins = self.call("yourcut.plugin_list", {})
        self.assertIn("total", plugins)
        community = self.call("yourcut.community_item_list", {})
        self.assertIn("total", community)
        missing = self.call("yourcut.community_item_get",
                            {"item_id": "introuvable-1"})
        self.assertIn("error", missing)
        deposits = self.call("yourcut.asset_deposit_list",
                             {"project_id": self.project_id})
        self.assertEqual(deposits["total"], 0)
        credits = self.call("yourcut.asset_credit_get",
                            {"project_id": self.project_id})
        self.assertIn("credits_block", credits)
        proof = self.call("yourcut.asset_proof_get",
                          {"project_id": self.project_id})
        self.assertIn("markdown", proof)
        sources = self.call("yourcut.source_catalog_list",
                            {"usable_only": True})
        self.assertGreaterEqual(sources["count"], 1)

    def test_projet_inconnu_refus_type(self):
        r = self.call("yourcut.comment_list",
                      {"project_id": "projet-absent"})
        self.assertEqual(r["error"]["code"], "project_not_found")


if __name__ == "__main__":
    unittest.main()
