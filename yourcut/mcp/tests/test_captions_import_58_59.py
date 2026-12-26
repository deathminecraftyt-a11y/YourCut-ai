"""Tests lot parité 58/59 : import ASS + transcription horodatée.

Branchement réel : dépôt utilisateur (sniff par contenu + parse
complet borné ``core.captions_import``) puis ``yourcut.asset_import``
kind=texte en approbation renforcée signée, résumé des cues persisté
dans le probe de l'entrée bundle. Refus honnêtes : ASS sans Dialogue,
transcription non monotone ou sans horodatage, JSON sans timings.
"""

import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from yourcut.core.captions_import import (
    CaptionsImportError, parse_ass, parse_transcript)
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_asset_import import make_bundle

ASS = """[Script Info]
Title: Démo
ScriptType: v4.00+
[V4+ Styles]
Format: Name, Fontname, Fontsize
Style: Default,Arial,48
[Events]
Format: Layer, Start, End, Style, Name, Text
Dialogue: 0,0:00:01.00,0:00:03.50,Default,Nlox,{\\an8}Bonjour\\Nle monde, ça va ?
Comment: 0,0:00:04.00,0:00:05.00,Default,,note interne
Dialogue: 0,0:00:04.00,0:00:06.25,Default,,Deuxième ligne
"""

TRANSCRIPT_TXT = (
    "[00:00:01.000] Bonjour le monde\n"
    "[00:00:03.500] Deuxième phrase\n"
    "00:01:02,000 Troisième phrase\n")

TRANSCRIPT_JSON = json.dumps({
    "language": "fr",
    "words": [
        {"text": "Bonjour", "start": 0.5, "end": 1.0,
         "speaker": "Nlox"},
        {"text": "monde", "start": 1.1, "end": 1.6,
         "speaker": "Nlox"},
        {"text": "Suite", "start": 5.0, "end": 6.0},
    ]})


class CaptionsImportParsersTest(unittest.TestCase):
    def test_parse_ass_cues_style_locuteur_pertes(self):
        parsed = parse_ass(ASS)
        self.assertEqual(len(parsed["cues"]), 2)
        first = parsed["cues"][0]
        self.assertEqual((first["start_ms"], first["end_ms"]),
                         (1000, 3500))
        self.assertEqual(first["text"], "Bonjour\nle monde, ça va ?")
        self.assertEqual(first["style"], "Default")
        self.assertEqual(first["speaker"], "Nlox")
        self.assertTrue(any("Comment" in loss
                            for loss in parsed["losses"]))

    def test_parse_ass_refus(self):
        for bad in ("pas un ASS",
                    "[Script Info]\nScriptType: v4.00+\n",
                    ASS.replace("Dialogue:", "Comment:")):
            with self.assertRaises(CaptionsImportError):
                parse_ass(bad)

    def test_parse_transcription_texte(self):
        parsed = parse_transcript(TRANSCRIPT_TXT)
        self.assertEqual(
            [(c["start_ms"], c["end_ms"]) for c in parsed["cues"]],
            [(1000, 3500), (3500, 62000), (62000, 64000)])

    def test_parse_transcription_json_mots_regroupes(self):
        parsed = parse_transcript(TRANSCRIPT_JSON)
        self.assertEqual(len(parsed["cues"]), 2)
        self.assertEqual(parsed["cues"][0]["text"], "Bonjour monde")
        self.assertEqual(parsed["cues"][0]["speaker"], "Nlox")

    def test_parse_transcription_refus(self):
        for bad in ("Bonjour sans heure\nSuite\n",
                    "[00:00:03.000] Après\n[00:00:01.000] Avant\n",
                    '{"words": [{"text": "sans timing"}]}',
                    '{"segments": []}'):
            with self.assertRaises(CaptionsImportError):
                parse_transcript(bad)


class CaptionsImportBrancheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ,
            {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-58-59"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_import(self, deposited, key):
        from yourcut.mcp.agent_loop import ApprovalInbox
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key,
                "asset_id": deposited["asset_id"],
                "kind": deposited["kind"],
                "sha256": deposited["sha256"]}
        payload, is_error = self.call("yourcut.asset_import", args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            "yourcut.asset_import",
            {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def write_source(self, name, content):
        path = pathlib.Path(self.tmp.name) / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_import_ass_bout_en_bout(self):
        deposited = deposit(
            self.root, "yc_demo",
            self.write_source("sous-titres.ass", ASS))
        self.assertEqual((deposited["kind"], deposited["format"]),
                         ("texte", "ass"))
        self.assertEqual(deposited["captions"]["cue_count"], 2)
        self.assertEqual(deposited["captions"]["speakers"], ["Nlox"])
        payload = self.approved_import(deposited, "import-ass")
        self.assertEqual(payload["format"], "ass")
        self.assertEqual(payload["captions"]["cue_count"], 2)
        self.assertEqual(payload["captions"]["last_end_ms"], 6250)
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        entry = doc["assets"][-1]
        self.assertEqual(entry["kind"], "texte")
        self.assertEqual(
            entry["probe"]["captions"]["cue_count"], 2)
        self.assertTrue(
            (self.bundle / entry["paths"][0]).is_file())

    def test_import_transcription_texte_et_json(self):
        deposited = deposit(
            self.root, "yc_demo",
            self.write_source("transcription.txt", TRANSCRIPT_TXT))
        self.assertEqual((deposited["kind"], deposited["format"]),
                         ("texte", "transcript-txt"))
        self.assertEqual(deposited["captions"]["cue_count"], 3)
        payload = self.approved_import(deposited, "import-txt")
        self.assertEqual(payload["captions"]["last_end_ms"], 64000)

        deposited = deposit(
            self.root, "yc_demo",
            self.write_source("transcription.json", TRANSCRIPT_JSON))
        self.assertEqual((deposited["kind"], deposited["format"]),
                         ("texte", "transcript-json"))
        payload = self.approved_import(deposited, "import-json")
        self.assertEqual(payload["captions"]["cue_count"], 2)
        self.assertEqual(payload["captions"]["speakers"], ["Nlox"])

    def test_depots_invalides_refuses(self):
        for name, content in (
                ("faux.ass",
                 "[Script Info]\nScriptType: v4.00+\n[Events]\n"
                 "Format: Start, End, Text\n"),
                ("faux.txt",
                 "[00:00:03.000] Après\n[00:00:01.000] Avant\n"),
                ("faux.json",
                 '{"words": [{"text": "x", "start": 2, "end": 1}]}')):
            with self.assertRaises(AssetImportError, msg=name):
                deposit(self.root, "yc_demo",
                        self.write_source(name, content))


if __name__ == "__main__":
    unittest.main()
