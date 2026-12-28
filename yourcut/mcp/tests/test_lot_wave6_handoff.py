"""Lot wave6 HANDOFF (2026-12-27) — IDs 1294-1299, 1301, 1302.

Preuve par appel MCP réel (McpServer.handle + approbation signée)
+ relecture/mesure indépendante des paquets générés : xmeml XML,
EDL CMX3600, OTIO, FCPXML, stems WAV 48 kHz/24 bits, preset .epr
XML + dossier surveillé, .comp Fusion, CFB/OLE2 AAF-like, USD
ASCII + séquence PNG, hash revérifiés. 0 nouvel outil (169).
Honnête : aucun logiciel propriétaire lancé/prouvé ouvert.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
FORMATS = {1294: "audition", 1295: "media_encoder", 1296: "fusion",
           1297: "fairlight", 1298: "pro_tools", 1299: "logic_pro",
           1301: "cinema4d", 1302: "unreal"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg requis")
class LotWave6HandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w6hand-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        media = self.bundle / "media"
        media.mkdir(parents=True)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "testsrc2=size=320x180:rate=30:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             str(media / "rush.mp4")], check=True)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=44100:duration=2",
             "-c:a", "pcm_s16le", str(media / "voix.wav")],
            check=True)

        def asset(aid, rel, kind):
            return {"id": aid, "kind": kind, "name": aid,
                    "display_name": rel,
                    "sha256": sha(self.bundle / rel), "paths": [rel]}

        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Wave6Handoff",
            "revision": 1,
            "settings": {"width": 320, "height": 180,
                         "fps": {"num": 30, "den": 1},
                         "tempo_bpm": 128},
            "documents": [],
            "assets": [asset("asset_rush", "media/rush.mp4", "video"),
                       asset("asset_voix", "media/voix.wav", "audio")],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "clips": [
                               {"id": "clip_v", "asset": "asset_rush",
                                "track": "V1", "start_ticks": 0,
                                "source_in_ticks": 0,
                                "duration_ticks": 2 * TICKS},
                               {"id": "clip_a", "asset": "asset_voix",
                                "track": "A1", "start_ticks": 0,
                                "source_in_ticks": 0,
                                "duration_ticks": 2 * TICKS,
                                "gain_db": -6.0}]}],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def export(self, fmt):
        self._n += 1
        args = {"project_id": "yc_demo", "format": fmt,
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w6hand-{self._n}"}
        payload, err = self.call("yourcut.export_interchange", args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done, err = self.call(
            "yourcut.export_interchange",
            {**args, "approval_request_id": req})
        self.assertFalse(err, done)
        return done

    def package(self, done):
        path = self.bundle / "exports" / done["package_id"]
        self.assertTrue((path / "manifest.json").is_file())
        manifest = json.loads((path / "manifest.json").read_text(
            encoding="utf-8"))
        self.assertEqual(manifest["matrix_id"], done["matrix_id"])
        self.assertFalse(manifest["proprietary_app_opened"])
        self.assertFalse(done["proprietary_app_launched"])
        self.assertFalse(done["dynamic_link"])
        for entry in done["files"]:
            self.assertEqual(sha(path / entry["file"]),
                             entry["sha256"], entry["file"])
        return path

    def assert_stems(self, done, path):
        self.assertEqual(done["validation"]["stems"]["count"], 1)
        self.assertEqual(
            done["validation"]["stems"]["sample_rates"], [48000])
        stem = path / done["stems"][0]["file"]
        with wave.open(str(stem), "rb") as handle:
            self.assertEqual(handle.getframerate(), 48000)
            self.assertEqual(handle.getsampwidth(), 3)  # 24 bits
            self.assertEqual(handle.getnchannels(), 2)
            self.assertAlmostEqual(
                handle.getnframes() / 48000, 2.0, delta=0.1)

    def test_1294_audition_xml_edl_stems(self):
        done = self.export("audition")
        self.assertEqual(done["matrix_id"], 1294)
        path = self.package(done)
        root = ET.parse(path / "timeline.xml").getroot()
        self.assertEqual(root.tag, "xmeml")
        self.assertEqual(len(root.findall(".//clipitem")), 2)
        gains = [float(e.text) for e in root.findall(".//gain_db")]
        self.assertEqual(gains, [-6.0])
        edl = (path / "timeline.edl").read_text(encoding="utf-8")
        self.assertIn("TITLE:", edl)
        self.assertEqual(
            done["validation"]["timeline.edl"]["events"], 1)
        self.assert_stems(done, path)

    def test_1295_media_encoder_preset_watch_folder(self):
        done = self.export("media_encoder")
        self.assertEqual(done["matrix_id"], 1295)
        path = self.package(done)
        root = ET.parse(
            path / "presets/yourcut-livraison.epr").getroot()
        self.assertEqual(root.findtext(".//Codec"), "H.264")
        self.assertEqual(root.findtext(".//Width"), "320")
        self.assertEqual(root.findtext(".//SampleRate"), "48000")
        job = json.loads((path / "watch-folder/job.json").read_text(
            encoding="utf-8"))
        self.assertEqual(len(job["sources"]), 2)
        for source in job["sources"]:
            self.assertTrue((path / source).is_file())

    def test_1296_fusion_comp_otio_edl(self):
        done = self.export("fusion")
        self.assertEqual(done["matrix_id"], 1296)
        path = self.package(done)
        comp = (path / "composition.comp").read_text(encoding="utf-8")
        self.assertIn("Loader", comp)
        self.assertIn("Saver", comp)
        self.assertEqual(
            done["validation"]["composition.comp"]["missing_refs"],
            [])
        otio = json.loads((path / "timeline.otio").read_text(
            encoding="utf-8"))
        self.assertEqual(otio["OTIO_SCHEMA"], "Timeline.1")
        self.assertEqual(
            done["validation"]["timeline.otio"]["clips"], 2)

    def test_1297_fairlight_otio_session_stems(self):
        done = self.export("fairlight")
        self.assertEqual(done["matrix_id"], 1297)
        path = self.package(done)
        self.assertEqual(
            done["validation"]["timeline.otio"]["tracks"], 2)
        self.assertEqual(
            done["validation"]["session.xml"]["gains_db"], [-6.0])
        self.assert_stems(done, path)

    def test_1298_pro_tools_aaf_like_cfb_stems(self):
        done = self.export("pro_tools")
        self.assertEqual(done["matrix_id"], 1298)
        path = self.package(done)
        blob = (path / "session.aaf").read_bytes()
        self.assertEqual(blob[:8],
                         bytes.fromhex("d0cf11e0a1b11ae1"))
        streams = done["validation"]["session.aaf"]["streams"]
        self.assertEqual({s["name"] for s in streams},
                         {"timeline", "manifest"})
        self.assert_stems(done, path)

    def test_1299_logic_pro_fcpxml_stems_markers(self):
        done = self.export("logic_pro")
        self.assertEqual(done["matrix_id"], 1299)
        path = self.package(done)
        root = ET.parse(path / "session.fcpxml").getroot()
        self.assertEqual(root.tag, "fcpxml")
        self.assertEqual(
            done["validation"]["markers.csv"]["markers"], 2)
        self.assertEqual(
            done["validation"]["markers.csv"]["tempo_bpm"], 128)
        self.assert_stems(done, path)

    def test_1301_cinema4d_usd_sequence(self):
        done = self.export("cinema4d")
        self.assertEqual(done["matrix_id"], 1301)
        path = self.package(done)
        usda = (path / "scene.usda").read_text(encoding="utf-8")
        self.assertTrue(usda.startswith("#usda 1.0"))
        self.assertEqual(done["validation"]["scene.usda"]["cameras"],
                         1)
        self.assertEqual(done["validation"]["scene.usda"]["clips"], 2)
        self.assertGreaterEqual(done["sequence_frames"], 6)
        frame = sorted((path / "sequence").glob("frame_*.png"))[0]
        self.assertEqual(frame.read_bytes()[:8],
                         b"\x89PNG\r\n\x1a\n")
        self.assertEqual(done["validation"]["sequence"]["width"],
                         320)

    def test_1302_unreal_usd_sequencer_sequence(self):
        done = self.export("unreal")
        self.assertEqual(done["matrix_id"], 1302)
        path = self.package(done)
        sequencer = json.loads((path / "sequencer.json").read_text(
            encoding="utf-8"))
        self.assertEqual(len(sequencer["tracks"]), 2)
        clip = sequencer["tracks"][0]["clips"][0]
        self.assertEqual(clip["end_frame"] - clip["start_frame"], 60)
        self.assertGreaterEqual(done["sequence_frames"], 6)

    def test_refus_sans_audio_avant_approbation(self):
        doc = self.doc()
        doc["assets"] = [a for a in doc["assets"]
                         if a["kind"] != "audio"]
        doc["timelines"][0]["clips"] = [
            c for c in doc["timelines"][0]["clips"]
            if c["track"] == "V1"]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        for fmt in ("audition", "fairlight", "pro_tools",
                    "logic_pro"):
            payload, err = self.call("yourcut.export_interchange", {
                "project_id": "yc_demo", "format": fmt,
                "expected_revision": doc["revision"],
                "idempotency_key": f"w6hand-refus-{fmt}"})
            self.assertTrue(err, payload)
            self.assertEqual(payload["error"]["code"],
                             "asset_not_found", (fmt, payload))
