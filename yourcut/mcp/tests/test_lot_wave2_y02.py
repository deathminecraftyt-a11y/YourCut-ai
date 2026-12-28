"""Lot wave2-y02 (2026-12-27) — IDs 500<=id<900 statut
moteur_separe/materiel_cloud_licence, fallback local réel.

594/595/596/597/598/600/601 génération procédurale locale,
647 restauration ffmpeg, 648 colorisation par LUT locale :
artefacts réels publiés dans le bundle, mesurés ffprobe/PIL,
étiquetés non-IA (aucun cloud/compte/matériel, aucun modèle).
609 synchronisation labiale : refus typé avant approbation
(aucun modèle visage local), aucun artefact.
Outil MCP existant : yourcut.publish_metadata_generate
(ai_operation), 0 nouvel outil.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _make_media(bundle):
    media = bundle / "media"
    media.mkdir(parents=True)
    specs = {
        "source.mp4": [
            "-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p"],
        "gris.mp4": [
            "-f", "lavfi", "-i",
            "gradients=s=320x180:r=10:d=2:c0=0x202020:c1=0xE0E0E0",
            "-vf", "format=gray,format=yuv420p",
            "-c:v", "libx264", "-pix_fmt", "yuv420p"],
        "bruite.mp4": [
            "-f", "lavfi", "-i", "color=c=0x808080:s=320x180:r=10:d=2",
            "-vf", "noise=alls=40:allf=t+u,format=yuv420p",
            "-c:v", "libx264", "-pix_fmt", "yuv420p"],
        "image.png": [
            "-f", "lavfi", "-i",
            "gradients=s=320x180:c0=0x204080:c1=0xFF8040",
            "-frames:v", "1"],
    }
    for name, args in specs.items():
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args,
                        str(media / name)],
                       check=True, capture_output=True)


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    _make_media(bundle)

    def asset(asset_id, name, rel, kind):
        path = bundle / rel
        return {"id": asset_id, "kind": kind, "name": name,
                "sha256": hashlib.sha256(
                    path.read_bytes()).hexdigest(),
                "paths": [rel]}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2Y02", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [
            asset("asset_v", "source", "media/source.mp4", "video"),
            asset("asset_g", "gris", "media/gris.mp4", "video"),
            asset("asset_n", "bruite", "media/bruite.mp4", "video"),
            asset("asset_i", "image", "media/image.png", "image"),
        ],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": []}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height",
         "-show_entries", "format=duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    data = json.loads(out.stdout)
    return (data["streams"][0] if data["streams"] else {},
            data["format"])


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

    def exports_count(self):
        exports = self.bundle / "exports"
        return len(list(exports.iterdir())) \
            if exports.is_dir() else 0

    def args(self, operation, key, **extra):
        return {"project_id": "yc_demo", "platform": "youtube",
                "ai_operation": operation,
                "expected_revision": self.revision(),
                "idempotency_key": f"y02-{key}", **extra}

    def approved(self, operation, key, **extra):
        args = self.args(operation, key, **extra)
        payload, err = self.call(
            "yourcut.publish_metadata_generate", args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, err = self.call(
            "yourcut.publish_metadata_generate",
            {**args, "approval_request_id": req})
        assert not err, payload
        return payload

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
        assert payload["fallback_local_reel"] is True, payload
        assert payload["promotable_fallback_local"] is True, payload
        # Wave6 GENERATION : 594-598/600/601 promus bornés,
        # 647/648 restent non promus.
        assert payload["matrix_promotable"] is (
            matrix_id in (594, 595, 596, 597, 598, 600, 601)), \
            payload
        assert payload["algorithm"]["kind"] == \
            "deterministe_local_non_ia"
        assert payload["algorithm"]["cloud"] is False
        assert payload["algorithm"]["llm"] is False
        assert payload["published"] is False
        assert payload["limits_fr"]
        assert len(payload["artifacts"]) >= 2, payload
        for artifact in payload["artifacts"]:
            self.artifact_path(artifact)

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Y02Test(unittest.TestCase):
    def test_fallbacks_locaux_500_900(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root, bundle)
            try:
                r = mcp.srv.handle({"jsonrpc": "2.0", "id": 999,
                                    "method": "tools/list",
                                    "params": {}})
                names = [t["name"] for t in r["result"]["tools"]]
                self.assertEqual(len(names), 169, names)

                # 609 : refus typé avant approbation, rien produit.
                rev, exp = mcp.revision(), mcp.exports_count()
                payload, err = mcp.call(
                    "yourcut.publish_metadata_generate",
                    mcp.args("ai_lipsync_create", "609",
                             asset_id="asset_v"))
                self.assertTrue(err, payload)
                self.assertEqual(payload["error"]["code"],
                                 "separate_engine_unavailable")
                self.assertIn("609", payload["error"]["message"])
                self.assertNotIn("approval_request_id",
                                 payload["error"])
                self.assertEqual(mcp.revision(), rev)
                self.assertEqual(mcp.exports_count(), exp)

                # 594 vidéo depuis texte : MP4 procédural mesuré,
                # déterministe (même texte = même seed rapportée).
                res = mcp.approved(
                    "video_generate_text", "594",
                    text="un soleil violet sur la mer",
                    duration_s=2.0)
                mcp.check_common(res, 594)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertEqual(
                    (stream["width"], stream["height"]), (320, 180))
                self.assertGreater(float(fmt["duration"]), 1.8)
                self.assertGreater(
                    res["result"]["frame"]["color_stddev_mean"], 5)

                # 600 image depuis texte : PNG mesuré non uni.
                res = mcp.approved(
                    "image_generate", "600",
                    text="montagne au lever du soleil")
                mcp.check_common(res, 600)
                with Image.open(mcp.artifact_path(
                        res["artifact"])) as img:
                    self.assertEqual(img.size, (320, 180))
                    self.assertGreater(
                        len(set(img.convert("RGB").getdata())), 50)

                # 601 animation : GIF multi-images mesuré.
                res = mcp.approved(
                    "animation_generate", "601",
                    text="étoile qui pulse", duration_s=1.0)
                mcp.check_common(res, 601)
                with Image.open(mcp.artifact_path(
                        res["artifact"])) as img:
                    self.assertGreater(getattr(img, "n_frames", 1), 5)

                # 595 vidéo depuis image : Ken Burns MP4 mesuré.
                res = mcp.approved(
                    "video_generate_image", "595",
                    asset_id="asset_i", duration_s=2.0)
                mcp.check_common(res, 595)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertEqual(
                    (stream["width"], stream["height"]), (320, 180))
                self.assertGreater(float(fmt["duration"]), 1.8)

                # 596 vidéo depuis vidéo : variante stylisée,
                # écart pixel mesuré vs source > 0.
                res = mcp.approved(
                    "video_generate_video", "596",
                    asset_id="asset_v")
                mcp.check_common(res, 596)
                self.assertGreater(
                    res["result"]["frame_mean_abs_diff_rgb_max"], 3)

                # 597 séquence complémentaire : B-roll procédural
                # aux couleurs moyennes mesurées de la source.
                res = mcp.approved(
                    "video_generate_complementary", "597",
                    asset_id="asset_v", duration_s=2.0)
                mcp.check_common(res, 597)
                self.assertEqual(
                    len(res["result"]["source_mean_rgb"]), 3)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertGreater(float(fmt["duration"]), 1.8)

                # 598 extension : durée mesurée > source (2 s).
                res = mcp.approved(
                    "video_extend", "598", asset_id="asset_v",
                    duration_s=5.0)
                mcp.check_common(res, 598)
                stream, fmt = _probe(mcp.artifact_path(res["artifact"]))
                self.assertGreater(float(fmt["duration"]), 4.5)
                self.assertGreater(
                    res["result"]["output"]["duration_s"],
                    res["result"]["source"]["duration_s"])

                # 647 restauration : bruit temporel réduit mesuré.
                res = mcp.approved(
                    "old_video_restore", "647", asset_id="asset_n")
                mcp.check_common(res, 647)
                self.assertLess(
                    res["result"]["temporal_diff_after"],
                    res["result"]["temporal_diff_before"])

                # 648 colorisation LUT : saturation mesurée > 0
                # alors que la source est grise.
                res = mcp.approved(
                    "colorize_bw", "648", asset_id="asset_g")
                mcp.check_common(res, 648)
                self.assertLess(
                    res["result"]["saturation_before"], 0.05)
                self.assertGreater(
                    res["result"]["saturation_after"], 0.1)
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
