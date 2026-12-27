"""Lot wave33 IA locale (2026-12-27) — IDs 607,610,611,612,614,615,
628,630,631,632,633,634,635,636,637 prouvés par appel MCP réel
(approbation renforcée hors MCP) sur l'outil EXISTANT
yourcut.publish_metadata_generate (ai_operation), aucun nouvel
outil, algorithmes locaux déterministes étiquetés, aucun cloud/LLM,
aucune publication. Fichiers/rendus vérifiés (hash, ffprobe, PNG,
SRT, WAV), persistance bundle relue (timelines, captions traduites,
custom_order).
"""
import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
HAS_FLITE = HAS_FFMPEG and " flite " in subprocess.run(
    ["ffmpeg", "-hide_banner", "-filters"], capture_output=True,
    text=True).stdout


def _make_media(bundle):
    media = bundle / "media"
    media.mkdir(parents=True)
    specs = {
        "clip1.mp4": [
            "-f", "lavfi", "-i",
            "testsrc2=s=320x180:r=10:d=8",
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=8",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest"],
        "clip2.mp4": [
            "-f", "lavfi", "-i",
            "color=c=0x402030:s=320x180:r=10:d=4",
            "-f", "lavfi", "-i",
            "sine=frequency=220:sample_rate=48000:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest"],
        "voix.m4a": [
            "-f", "lavfi", "-i",
            "sine=frequency=880:sample_rate=48000:duration=6",
            "-c:a", "aac"],
    }
    for name, args in specs.items():
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args,
                        str(media / name)],
                       check=True, capture_output=True)


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    _make_media(bundle)

    def asset(asset_id, kind, name, rel, org=None):
        path = bundle / rel
        entry = {"id": asset_id, "kind": kind, "name": name,
                 "sha256": hashlib.sha256(
                     path.read_bytes()).hexdigest(),
                 "paths": [rel]}
        if org:
            entry["organization"] = org
        return entry

    cues = [
        (0.2, 1.8, "Bonjour le chat dans le jardin"),
        (2.0, 3.8, "Le chat regarde le soleil"),
        (4.0, 5.8, "La pluie sur le toit de la maison"),
        (6.0, 7.8, "Merci beaucoup le chat et le jardin"),
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Lot33", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [
            asset("asset_1", "video", "chat jardin",
                  "media/clip1.mp4",
                  {"tags": ["chat", "jardin"], "rating": 5,
                   "favorite": True}),
            asset("asset_2", "video", "ville nuit",
                  "media/clip2.mp4", {"tags": ["ville"],
                                      "rating": 1}),
            asset("asset_3", "audio", "pluie toit",
                  "media/voix.m4a", {"tags": ["pluie", "toit"]}),
        ],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 8 * TICKS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [],
        "captions": [{"id": "cap_1", "language": "fr", "cues": [
            {"id": f"cue_{i}",
             "start_ticks": int(start * TICKS),
             "end_ticks": int(end * TICKS), "text": text}
            for i, (start, end, text) in enumerate(cues)]}],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries",
         "stream=codec_name,width,height",
         "-show_entries", "format=format_name,duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    data = json.loads(out.stdout)
    stream = data["streams"][0] if data["streams"] else {}
    return stream, data["format"]


class _Mcp:
    def __init__(self, root, bundle):
        self.root = Path(root)
        self.bundle = bundle
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def revision(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))["revision"]

    def approved(self, name, args):
        payload, err = self.call(name, args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, err = self.call(
            name, {**args, "approval_request_id": req})
        assert not err, payload
        return payload

    def ai(self, operation, key, platform="youtube", **extra):
        return self.approved("yourcut.publish_metadata_generate", {
            "project_id": "yc_demo", "platform": platform,
            "ai_operation": operation,
            "expected_revision": self.revision(),
            "idempotency_key": f"lot33-{key}", **extra})

    def artifact_path(self, artifact):
        path = self.bundle / "exports" / (
            artifact.get("file_name")
            or artifact["artifact_id"] + "." + artifact["format"])
        assert path.is_file(), artifact
        assert "sha256:" + hashlib.sha256(
            path.read_bytes()).hexdigest() == artifact["sha256"]
        return path

    def check_common(self, payload, matrix_id):
        assert payload["matrix_id"] == matrix_id, payload
        assert payload["algorithm"]["kind"] == \
            "deterministe_local"
        assert payload["algorithm"]["cloud"] is False
        assert payload["algorithm"]["llm"] is False
        assert payload["published"] is False
        assert payload["limits_fr"]
        for artifact in payload["artifacts"]:
            self.artifact_path(artifact)

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave33AiLocalTest(unittest.TestCase):
    def test_ai_locale_15_ids(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root, bundle)
            try:
                # Aucun nouvel outil : compteur tools/list inchangé.
                self.mid = getattr(mcp, "mid", 0)
                r = mcp.srv.handle({"jsonrpc": "2.0", "id": 999,
                                    "method": "tools/list",
                                    "params": {}})
                names = [t["name"] for t in r["result"]["tools"]]
                self.assertEqual(len(names), 169, names)
                self.assertIn("yourcut.publish_metadata_generate",
                              names)

                # 610 script + 611 scénario (gabarits étiquetés).
                res = mcp.ai("script_generate", "script",
                             topic="les volcans", duration_s=60)
                mcp.check_common(res, 610)
                md = mcp.artifact_path(res["artifact"]).read_text(
                    encoding="utf-8")
                self.assertIn("les volcans", md)
                self.assertEqual(len(res["result"]["beats"]), 5)

                res = mcp.ai("scenario_generate", "scenario",
                             topic="Le chat du jardin",
                             text="Un chat traverse le jardin "
                                  "sous la pluie",
                             genre="drame", duration_s=300)
                mcp.check_common(res, 611)
                self.assertEqual(len(res["result"]["acts"]), 5)

                # 612 storyboard PNG avec images extraites.
                res = mcp.ai("storyboard_generate", "storyboard",
                             asset_id="asset_1")
                mcp.check_common(res, 612)
                png = mcp.artifact_path(res["artifact"]).read_bytes()
                self.assertEqual(png[:8],
                                 b"\x89PNG\r\n\x1a\n")
                width, height = struct.unpack(">II", png[16:24])
                self.assertGreater(width, 400)
                self.assertGreater(height, 200)
                self.assertGreater(
                    res["result"]["frames_extracted"], 0)

                # 628 mouvements mesurés frame-diff.
                res = mcp.ai("motion_detect", "motion",
                             asset_id="asset_1")
                mcp.check_common(res, 628)
                self.assertGreater(res["result"]["max_score"], 0)
                self.assertGreaterEqual(
                    len(res["result"]["segments"]), 1)

                # 630/631 recherche lexicale vidéo/audio.
                res = mcp.ai("video_search", "vsearch",
                             asset_id="asset_1",
                             text="chat jardin", limit=5)
                mcp.check_common(res, 630)
                self.assertTrue(res["result"]["hits"])
                self.assertIn("chat",
                              res["result"]["hits"][0]["text"]
                              .lower())

                res = mcp.ai("audio_search", "asearch",
                             asset_id="asset_3",
                             text="pluie toit", limit=5)
                mcp.check_common(res, 631)
                self.assertTrue(res["result"]["hits"])
                self.assertEqual(
                    res["result"]["hits"][0]["media_kind"], "audio")

                # 633 résumé extractif (texte des captions).
                res = mcp.ai("video_summarize", "summary",
                             asset_id="asset_1", limit=2)
                mcp.check_common(res, 633)
                self.assertIn("chat",
                              res["result"]["summary"].lower())

                # 634 moments forts + bobine rendue.
                res = mcp.ai("highlights_extract", "highlights",
                             asset_id="asset_1", duration_s=3,
                             limit=2)
                mcp.check_common(res, 634)
                self.assertTrue(res["result"]["highlights"])
                reel = mcp.artifact_path(res["artifact"])
                stream, fmt = _probe(reel)
                self.assertEqual(stream["width"], 640)
                self.assertGreater(float(fmt["duration"]), 2.0)

                # 635/636/637 verticaux 9:16 rendus, zones sûres.
                for operation, matrix_id, platform in (
                        ("shorts_create", 635, "youtube"),
                        ("reels_create", 636, "instagram"),
                        ("tiktok_create", 637, "tiktok")):
                    res = mcp.ai(operation, operation,
                                 platform=platform,
                                 asset_id="asset_1", duration_s=3,
                                 width=270, height=480)
                    mcp.check_common(res, matrix_id)
                    stream, fmt = _probe(
                        mcp.artifact_path(res["artifact"]))
                    self.assertEqual(
                        (stream["width"], stream["height"]),
                        (270, 480))
                    self.assertGreater(float(fmt["duration"]), 2.5)
                    self.assertGreater(
                        res["result"]["captions_burned"], 0)
                    self.assertGreater(
                        res["result"]["safe_zone_px_scaled"]
                        ["bottom"], 0)

                # Refus plateforme incohérente avant approbation.
                payload, err = mcp.call(
                    "yourcut.publish_metadata_generate", {
                        "project_id": "yc_demo",
                        "platform": "youtube",
                        "ai_operation": "reels_create",
                        "asset_id": "asset_1",
                        "expected_revision": mcp.revision(),
                        "idempotency_key": "lot33-refus-plateforme"})
                self.assertTrue(err)
                self.assertNotEqual(
                    payload["error"]["code"], "approval_required")

                # 632 classement persisté custom_order.
                res = mcp.ai("media_sort", "sort", text="chat jardin",
                             asset_ids=["asset_1", "asset_2",
                                        "asset_3"])
                mcp.check_common(res, 632)
                self.assertEqual(
                    res["result"]["ranked"][0]["asset_id"],
                    "asset_1")
                doc = json.loads((bundle / "yourcut.json")
                                 .read_text(encoding="utf-8"))
                orders = {a["id"]: (a.get("organization") or {})
                          .get("custom_order")
                          for a in doc["assets"]}
                self.assertEqual(orders["asset_1"], 0)

                # 614 montage prompt -> timeline persistée + rendu.
                res = mcp.ai(
                    "edit_from_prompt", "prompt",
                    text="montage rapide du chat jardin "
                         "6 secondes",
                    asset_ids=["asset_1", "asset_2"])
                mcp.check_common(res, 614)
                timeline_id = res["result"]["timeline_id"]
                self.assertGreaterEqual(
                    res["result"]["clip_count"], 2)
                doc = json.loads((bundle / "yourcut.json")
                                 .read_text(encoding="utf-8"))
                self.assertIn(timeline_id,
                              [t["id"] for t in doc["timelines"]])
                started = mcp.approved("yourcut.render_create", {
                    "project_id": "yc_demo",
                    "preset_id": "yourcut-apercu-rapide",
                    "timeline_id": timeline_id,
                    "width": 320, "height": 180,
                    "include_before_after": False,
                    "expected_revision": mcp.revision(),
                    "idempotency_key": "lot33-render-prompt"})
                deadline = time.time() + 120
                while time.time() < deadline:
                    payload, err = mcp.call(
                        "yourcut.job_status",
                        {"job_id": started["job_id"]})
                    self.assertFalse(err, payload)
                    if payload["status"] in (
                            "succeeded", "failed", "cancelled"):
                        break
                    time.sleep(0.05)
                self.assertEqual(payload["status"], "succeeded",
                                 payload)

                # 615 montage script -> timeline + captions.
                res = mcp.ai(
                    "edit_from_script", "edit-script",
                    text="[0] NARRATEUR: Bonjour le chat\n"
                         "[2] Le chat dans le jardin\n"
                         "[4] Merci beaucoup",
                    asset_ids=["asset_1"], duration_s=2)
                mcp.check_common(res, 615)
                doc = json.loads((bundle / "yourcut.json")
                                 .read_text(encoding="utf-8"))
                self.assertIn(
                    res["result"]["caption_track_id"],
                    [c["id"] for c in doc["captions"]])

                # 607 traduction vocale locale FR->EN.
                if HAS_FLITE:
                    res = mcp.ai("voice_translate", "translate",
                                 asset_id="asset_1",
                                 source_language="fr",
                                 target_language="en")
                    mcp.check_common(res, 607)
                    self.assertGreater(
                        res["result"]["coverage"], 0.7)
                    srt = mcp.artifact_path(
                        res["artifacts"][0]).read_text(
                            encoding="utf-8")
                    self.assertIn("cat", srt.lower())
                    self.assertIn("garden", srt.lower())
                    wav = mcp.artifact_path(res["artifacts"][1])
                    _stream, fmt = _probe(wav)
                    self.assertGreater(float(fmt["duration"]), 7.0)
                    self.assertGreater(
                        res["result"]["wav"]["max_rms"], 0.01)
                    doc = json.loads((bundle / "yourcut.json")
                                     .read_text(encoding="utf-8"))
                    self.assertIn(
                        res["result"]["caption_track_id"],
                        [c["id"] for c in doc["captions"]
                         if c.get("language") == "en"])
                    # Refus clonage/préservation de voix.
                    payload, err = mcp.call(
                        "yourcut.publish_metadata_generate", {
                            "project_id": "yc_demo",
                            "platform": "youtube",
                            "ai_operation": "voice_translate",
                            "asset_id": "asset_1",
                            "source_language": "fr",
                            "target_language": "en",
                            "preserve_voice": True,
                            "expected_revision": mcp.revision(),
                            "idempotency_key": "lot33-refus-voix"})
                    self.assertTrue(err)
                    self.assertNotEqual(
                        payload["error"]["code"],
                        "approval_required")
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
