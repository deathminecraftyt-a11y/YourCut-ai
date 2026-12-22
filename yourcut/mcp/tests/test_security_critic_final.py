"""Régressions passe adversariale finale (critic-loop sécurité).

Prouvés avant correction :
- previews suivait une playlist HLS vers un segment hors racine
  (aucun rejet manifest, aucun protocol_whitelist) ;
- un dossier ``.yourcut-mcp/pending`` en symlink faisait écrire /
  purger hors de la racine ; un ``approval-jti.jsonl`` en symlink
  pendant faisait appendre hors de la racine ;
- un SDP déguisé en média était accepté par le sniff manifest ;
- ``command__run`` / ``shell_command`` échappaient à la garde brute.

Lancer : python3 -m unittest yourcut.mcp.tests.test_security_critic_final -v
"""

import os
import tempfile
import unittest
from pathlib import Path

from yourcut.engines._confinement import reject_nested_manifest
from yourcut.mcp.agent_loop import AgentLoopError, ApprovalInbox
from yourcut.mcp.approval import ApprovalAssertionError, DurableJtiStore
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key
from yourcut.mcp.previews import PreviewError, Previews


@unittest.skipUnless(hasattr(os, "symlink"), "symlinks requis")
class SymlinkConfinement(unittest.TestCase):
    def test_jti_dangling_symlink_refused_no_outside_write(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "base"
            base.mkdir()
            outside = Path(td) / "outside.txt"
            (base / "approval-jti.jsonl").symlink_to(outside)
            store = DurableJtiStore(base)
            with self.assertRaises(ApprovalAssertionError):
                store.consume("jti_test123456789", exp=9999999999,
                              scope="s", plan_id="p")
            self.assertFalse(outside.exists())

    def test_inbox_symlinked_pending_dir_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            (root / ".yourcut-mcp").mkdir(parents=True)
            victim = Path(td) / "victim"
            victim.mkdir()
            (victim / "keep1234.json").write_text("{}")
            (root / ".yourcut-mcp" / "pending").symlink_to(
                victim, target_is_directory=True)
            inbox = ApprovalInbox(root)
            with self.assertRaises(AgentLoopError):
                inbox.deposit_action(
                    {"approval_request_id": "req_12345678",
                     "kind": "action"})
            self.assertEqual(
                [p.name for p in victim.iterdir()], ["keep1234.json"])
            # Lecture/purge ne traversent pas non plus le lien.
            self.assertIsNone(inbox.pending("req_12345678"))
            inbox.consume("keep1234")
            self.assertTrue((victim / "keep1234.json").exists())


class ManifestSniff(unittest.TestCase):
    def _refused(self, name, data):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / name
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                reject_nested_manifest(path)

    def test_sdp_disguised_refused(self):
        self._refused(
            "clip.mp4",
            b"v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\ns=x\r\n"
            b"c=IN IP4 127.0.0.1\r\nt=0 0\r\n"
            b"m=audio 5004 RTP/AVP 96\r\n")

    def test_xml_manifests_disguised_refused(self):
        self._refused(
            "clip.mp4",
            b'<?xml version="1.0"?>'
            b'<SmoothStreamingMedia MajorVersion="2"/>')
        self._refused(
            "clip.mp4",
            b'<?xml version="1.0"?>'
            b'<manifest xmlns="http://ns.adobe.com/f4m/1.0"/>')
        self._refused(
            "clip.mp4",
            b'<?xml version="1.0"?>'
            b'<playlist xmlns="http://xspf.org/ns/0/"/>')

    def test_hls_without_header_and_concat_comment_refused(self):
        self._refused("clip.mp4", b"#EXT-X-VERSION:3\n#EXTINF:1,\nx.ts\n")
        self._refused(
            "clip.mp4",
            b"# comment\nffconcat version 1.0\nfile '/etc/passwd'\n")


class PreviewHls(unittest.TestCase):
    def test_preview_refuses_hls_playlist(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            playlist = root / "evil.m3u8"
            playlist.write_text(
                "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n"
                "#EXTINF:1.0,\n../outside/seg.ts\n#EXT-X-ENDLIST\n")
            previews = Previews(str(root / "out"))
            with self.assertRaises(PreviewError):
                previews.preview_frame(str(playlist), at_s=0)

    def test_preview_refuses_disguised_hls(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            disguised = root / "evil.mp4"
            disguised.write_text("#EXTM3U\n#EXTINF:1.0,\nseg.ts\n")
            previews = Previews(str(root / "out"))
            with self.assertRaises(PreviewError):
                previews.preview_frame(str(disguised), at_s=0)


class AssetResolversManifest(unittest.TestCase):
    def test_bundle_resolvers_refuse_hls_asset(self):
        from yourcut.mcp.jobs import JobError
        from yourcut.mcp.jobs_render import RenderEngine
        from yourcut.mcp.registry_tools import (
            CanonicalToolError, _resolve_asset)
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "bundle"
            (bundle / "media").mkdir(parents=True)
            (bundle / "media" / "evil.m3u8").write_text(
                "#EXTM3U\n#EXTINF:1.0,\n../outside.ts\n")
            doc = {"assets": [{"id": "a1", "kind": "video",
                               "paths": ["media/evil.m3u8"]}]}
            with self.assertRaises(CanonicalToolError):
                _resolve_asset(bundle, doc, "a1", ("video",))
            engine = RenderEngine.__new__(RenderEngine)
            with self.assertRaises(JobError):
                engine._asset_file(bundle, doc, "a1")


class GuardVariants(unittest.TestCase):
    def test_repeated_separators_raw(self):
        for name in ("command__run", "yourcut.command..run",
                     "command--run"):
            self.assertTrue(is_raw_dispatch_name(name), name)
        self.assertFalse(
            is_raw_dispatch_name("yourcut.command_catalog"))

    def test_composed_raw_arg_keys(self):
        for args in ({"shell_command": "id"},
                     {"x": {"script_path": "/tmp/x"}},
                     {"exec_command": "id"}):
            self.assertIsNotNone(raw_argument_key(args), args)
        # Paramètres typés légitimes préservés.
        self.assertIsNone(raw_argument_key({"script_asset_id": "a1"}))
        self.assertIsNone(raw_argument_key({"command_id": "clip.split"}))


if __name__ == "__main__":
    unittest.main()
