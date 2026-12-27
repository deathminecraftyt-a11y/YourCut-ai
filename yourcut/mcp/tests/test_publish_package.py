"""Tests bout en bout publish_* branchés honnêtement (P1-10 A).

Serveur MCP local réel (en processus) + CLI locale : publish_create
prépare un paquet local approuvé signé (published=false, aucun
envoi), publish_metric_get/update/cancel refusent
connector_unavailable sans connecteur, avant toute approbation.
Aucune publication réelle, aucun réseau.
"""

import hashlib
import io
import json
import pathlib
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout

from yourcut.cli.main import call_tool, list_tools, main as cli_main
from yourcut.mcp import agent_loop, registry, scopes, write_path
from yourcut.mcp.registry_tools import CanonicalToolError, CanonicalTools
from yourcut.mcp.server import McpServer

ARTIFACT_ID = "art_" + "a" * 24
THUMB_ID = "art_" + "b" * 24
VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"x" * 512
THUMB = b"\x89PNG\r\n\x1a\n" + b"y" * 128
CREATE_ARGS = {
    "project_id": "yc_demo", "artifact_id": ARTIFACT_ID,
    "thumbnail_artifact_id": THUMB_ID,
    "platform": "youtube", "account_id": "nlox",
    "title": "Titre exact", "description": "Desc",
    "hashtags": ["#yourcut"], "visibility": "private",
    "expected_revision": 3, "idempotency_key": "pkg-1"}
TARGET_ARGS = {
    "project_id": "yc_demo", "platform": "youtube",
    "account_id": "nlox", "remote_id": "vid123"}


def make_bundle(root):
    bundle = pathlib.Path(root) / "demo.yourcut"
    (bundle / "exports").mkdir(parents=True)
    doc = {"format": "yourcut.project", "schema_version": 1,
           "project_id": "yc_demo", "name": "Démo", "revision": 3,
           "assets": [], "timelines": []}
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    for artifact_id, fmt, data, kind in (
            (ARTIFACT_ID, "mp4", VIDEO, "render"),
            (THUMB_ID, "png", THUMB, "thumbnail")):
        (bundle / "exports" / f"{artifact_id}.{fmt}").write_bytes(data)
        sidecar = {"tool": "yourcut.render_create", "params": {},
                   "artifact": {
                       "artifact_id": artifact_id, "kind": kind,
                       "format": fmt,
                       "sha256": "sha256:" + hashlib.sha256(
                           data).hexdigest(),
                       "size_bytes": len(data)},
                   "measurements": {}}
        (bundle / "exports" / f"{artifact_id}.json").write_text(
            json.dumps(sidecar), encoding="utf-8")
    return bundle


class PublishPackageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.bundle = make_bundle(self.root)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-publish"}}})

    def call(self, name, args, server=None):
        self._mid += 1
        response = (server or self.server).handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def pending_count(self):
        pending = pathlib.Path(self.root) / ".yourcut-mcp" / "pending"
        return len(list(pending.glob("*.json"))) \
            if pending.is_dir() else 0

    # -- compteurs / liste -------------------------------------------

    def test_compteurs_34_sur_34_listes(self):
        c = registry.compteur()
        self.assertEqual(
            (c["coeur"], c["branche_canonique"],
             c["canonique_non_enregistre"], c["branche_reel"]),
            (72, 34, 0, 167))  # intégration vague50 2026-12-27
        read = list_tools(self.root, ["quantum:yourcut:read"])
        write = list_tools(self.root, ["quantum:yourcut:write"])
        self.assertEqual((len(read), len(write)), (69, 167))
        names = {t["name"] for t in write}
        for name in ("yourcut.publish_create",
                     "yourcut.publish_metric_get",
                     "yourcut.publish_update",
                     "yourcut.publish_cancel",
                     "yourcut.publish_list",
                     "yourcut.publish_metadata_generate",
                     "yourcut.thumbnail_generate"):
            self.assertIn(name, names)
        specs = {t["name"]: t for t in write}
        self.assertIn("published=false",
                      specs["yourcut.publish_create"]["description"])
        self.assertIn("NE PUBLIE RIEN",
                      specs["yourcut.publish_create"]["description"])
        for name in ("yourcut.publish_metric_get",
                     "yourcut.publish_update",
                     "yourcut.publish_cancel"):
            self.assertIn("connector_unavailable",
                          specs[name]["description"])
        self.assertEqual(
            scopes.TOOL_APPROVAL["yourcut.publish_create"],
            scopes.APPROVAL_ENHANCED)
        self.assertEqual(
            scopes.TOOL_APPROVAL["yourcut.publish_metric_get"],
            scopes.APPROVAL_NONE)

    # -- publish_create : paquet local approuvé -----------------------

    def test_package_bout_en_bout_et_rejeu(self):
        payload, is_error = self.call(
            "yourcut.publish_create", CREATE_ARGS)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required")
        request_id = payload["error"]["approval_request_id"]
        # Rien préparé avant approbation humaine.
        self.assertEqual(
            list((self.bundle / "exports").glob("*.zip")), [])

        inbox = agent_loop.ApprovalInbox(self.root)
        record = inbox.pending(request_id)
        self.assertEqual(record["params"]["mode"], "package_local")
        self.assertEqual(record["params"]["delivery"],
                         "manual_upload")
        inbox.approve(request_id,
                      expected_hash=record["action_hash"])

        payload, is_error = self.call(
            "yourcut.publish_create",
            {**CREATE_ARGS, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["status"], "package_prepared")
        self.assertIs(payload["published"], False)
        self.assertEqual(payload["connector"]["code"],
                         "connector_unavailable")
        self.assertNotIn("url", payload)
        self.assertNotIn("remote_id", payload)

        package = self.bundle / "exports" / (
            payload["artifact"]["artifact_id"] + ".zip")
        self.assertTrue(package.is_file())
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                package.read_bytes()).hexdigest(),
            payload["artifact"]["sha256"])
        with zipfile.ZipFile(package) as archive:
            self.assertEqual(
                sorted(archive.namelist()),
                ["LISEZ-MOI.txt", "manifest.json", "metadata.json",
                 "thumbnail.png", "video.mp4"])
            self.assertEqual(archive.read("video.mp4"), VIDEO)
            self.assertEqual(archive.read("thumbnail.png"), THUMB)
            metadata = json.loads(archive.read("metadata.json"))
            manifest = json.loads(archive.read("manifest.json"))
            readme = archive.read("LISEZ-MOI.txt").decode("utf-8")
        self.assertEqual(metadata["title"], "Titre exact")
        self.assertEqual(metadata["hashtags"], ["yourcut"])
        self.assertIs(metadata["published"], False)
        self.assertEqual(metadata["plan_hash"], payload["plan_hash"])
        self.assertEqual(manifest["files"]["video.mp4"],
                         payload["file_sha256"])
        self.assertIn("RIEN N'A ETE PUBLIE", readme)

        listed, is_error = self.call(
            "yourcut.publish_list", {"project_id": "yc_demo"})
        self.assertFalse(is_error, listed)
        self.assertEqual(listed["total"], 1)
        pub = listed["publications"][0]
        self.assertEqual(pub["status"], "package_prepared")
        self.assertIs(pub["published"], False)
        self.assertEqual(pub["artifact_id"],
                         payload["artifact"]["artifact_id"])
        self.assertNotIn("remote_id", pub)

        # Rejeu même clé : résultat stocké, pas de second paquet.
        replay, is_error = self.call(
            "yourcut.publish_create",
            {**CREATE_ARGS, "approval_request_id": request_id})
        self.assertFalse(is_error, replay)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["artifact"]["artifact_id"],
                         payload["artifact"]["artifact_id"])

    def test_package_impossible_aucune_demande(self):
        for over, code in (
                ({"artifact_id": "art_" + "c" * 24},
                 "artifact_not_found"),
                ({"expected_revision": 2}, "revision_conflict"),
                ({"platform": "myspace"}, "invalid_argument"),  # lot36: vimeo = paquet valide (900)
                ({"preset_id": "preset-inconnu"}, "invalid_argument"),
                ({"approved": True}, "invalid_argument")):
            payload, is_error = self.call(
                "yourcut.publish_create", {**CREATE_ARGS, **over})
            self.assertTrue(is_error, payload)
            self.assertEqual(payload["error"]["code"], code, over)
        self.assertEqual(self.pending_count(), 0)
        # Artefact modifié après rendu : refus avant approbation.
        (self.bundle / "exports" / f"{ARTIFACT_ID}.mp4").write_bytes(
            b"autre contenu")
        payload, is_error = self.call(
            "yourcut.publish_create", CREATE_ARGS)
        self.assertEqual(payload["error"]["code"],
                         "artifact_hash_mismatch")
        self.assertEqual(self.pending_count(), 0)

    def test_package_direct_sans_serveur_refuse(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            CanonicalTools(self.root).call(
                "yourcut.publish_create", CREATE_ARGS)
        self.assertEqual(ctx.exception.code, "approval_required")

    # -- distants : refus explicite sans connecteur -------------------

    def test_metric_update_cancel_refus_sans_connecteur(self):
        cases = (
            ("yourcut.publish_metric_get", TARGET_ARGS),
            ("yourcut.publish_update",
             {**TARGET_ARGS, "title": "Nouveau",
              "expected_revision": 3, "idempotency_key": "upd-1"}),
            ("yourcut.publish_cancel",
             {**TARGET_ARGS, "expected_revision": 3,
              "idempotency_key": "can-1"}))
        for name, args in cases:
            payload, is_error = self.call(name, args)
            self.assertTrue(is_error, payload)
            self.assertEqual(payload["error"]["code"],
                             "connector_unavailable", name)
            self.assertIn("connecteur", payload["error"]["message"])
        # Aucune approbation demandée pour une action impossible.
        self.assertEqual(self.pending_count(), 0)
        self.assertFalse((self.bundle / "history").exists())

    def test_scopes_lecture_ne_sonde_pas_les_ecritures(self):
        read_server = McpServer(self.root, ["quantum:yourcut:read"])
        self.addCleanup(read_server.close)
        read_server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-read"}}})
        payload, is_error = self.call(
            "yourcut.publish_metric_get", TARGET_ARGS,
            server=read_server)
        self.assertEqual(payload["error"]["code"],
                         "connector_unavailable")
        for name, args in (
                ("yourcut.publish_create", CREATE_ARGS),
                ("yourcut.publish_cancel",
                 {**TARGET_ARGS, "expected_revision": 3,
                  "idempotency_key": "can-2"})):
            payload, is_error = self.call(name, args,
                                          server=read_server)
            self.assertTrue(is_error, payload)
            self.assertEqual(payload["error"]["code"],
                             "insufficient_scope", name)

    def test_fermeture_hors_ligne_envoi_direct(self):
        # Seul le paquet local figé passe ; l'envoi direct et
        # update/cancel restent fermés hors-ligne.
        self.assertTrue(agent_loop._closed_for(
            "yourcut.publish_create", {}))
        self.assertTrue(agent_loop._closed_for(
            "yourcut.publish_create",
            {"mode": "direct", "delivery": "platform"}))
        self.assertFalse(agent_loop._closed_for(
            "yourcut.publish_create",
            {"mode": "package_local",
             "delivery": "manual_upload"}))
        for tool in ("yourcut.publish_update",
                     "yourcut.publish_cancel", "yourcut.publish"):
            self.assertTrue(agent_loop._closed_for(
                tool, {"mode": "package_local",
                       "delivery": "manual_upload"}), tool)
            self.assertTrue(write_path._tool_closed(tool), tool)
        self.assertTrue(write_path._tool_closed(
            "yourcut.publish_create"))

    # -- CLI locale -----------------------------------------------------

    def test_cli_publish_groupes_et_refus(self):
        code, payload = call_tool(
            self.root, ["quantum:yourcut:read"],
            "yourcut.publish_metric_get", TARGET_ARGS)
        self.assertEqual(code, 1)
        self.assertEqual(payload["error"]["code"],
                         "connector_unavailable")
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli_main([
                "--root", self.root, "--scope",
                "quantum:yourcut:write", "--json",
                "publish", "cancel", "--args", json.dumps(
                    {**TARGET_ARGS, "expected_revision": 3,
                     "idempotency_key": "can-cli"})])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["error"]["code"],
                         "connector_unavailable")

    def test_cli_package_bout_en_bout(self):
        code, payload = call_tool(
            self.root, ["quantum:yourcut:write"],
            "yourcut.publish_create",
            {**CREATE_ARGS, "idempotency_key": "pkg-cli"})
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required")
        request_id = payload["error"]["approval_request_id"]
        inbox = agent_loop.ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        code, payload = call_tool(
            self.root, ["quantum:yourcut:write"],
            "yourcut.publish_create",
            {**CREATE_ARGS, "idempotency_key": "pkg-cli",
             "approval_request_id": request_id})
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "package_prepared")
        self.assertIs(payload["published"], False)


if __name__ == "__main__":
    unittest.main()
