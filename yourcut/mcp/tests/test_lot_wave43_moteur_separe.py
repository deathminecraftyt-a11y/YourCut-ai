"""Lot wave43 moteur séparé (2026-12-27) — IDs 624,625,626,627,
629,640,641,642,643,644,645 par appel MCP réel sur l'outil
EXISTANT yourcut.publish_metadata_generate (ai_operation), aucun
nouvel outil.

- 624/625/626/627/629/643 : aucun moteur/poids vision local ->
  refus typé separate_engine_unavailable non promouvable AVANT
  approbation, aucun artefact, révision inchangée.
- 640/641/644 : chromakey ffmpeg fond uni (coins mesurés ou
  key_color), alpha/masque/composite vérifiés au pixel ; fond
  complexe sans clé = même refus typé.
- 642 : delogo sur boîte fournie, diff mesurée ; sans boîte refus.
- 645 : upscale lanczos+cas, dimensions doublées mesurées.
Tous les rendus : matrix_promotable=false, non-IA étiqueté.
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
        # Fond vert uni + sujet rouge centré.
        "vert.mp4": [
            "-f", "lavfi", "-i",
            "color=c=0x00FF00:s=320x180:r=10:d=3,"
            "drawbox=x=110:y=50:w=100:h=80:color=0xFF0000:t=fill",
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest"],
        # Fond complexe (coins non uniformes).
        "complexe.mp4": [
            "-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p"],
        # Fond de remplacement uni violet.
        "fond.mp4": [
            "-f", "lavfi", "-i",
            "color=c=0x800080:s=320x180:r=10:d=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p"],
    }
    for name, args in specs.items():
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args,
                        str(media / name)],
                       check=True, capture_output=True)


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    _make_media(bundle)

    def asset(asset_id, name, rel):
        path = bundle / rel
        return {"id": asset_id, "kind": "video", "name": name,
                "sha256": hashlib.sha256(
                    path.read_bytes()).hexdigest(),
                "paths": [rel]}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Lot43", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [
            asset("asset_1", "sujet fond vert", "media/vert.mp4"),
            asset("asset_2", "fond complexe",
                  "media/complexe.mp4"),
            asset("asset_3", "fond violet", "media/fond.mp4"),
        ],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 3 * TICKS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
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
         "-show_entries",
         "stream=codec_name,width,height,pix_fmt",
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

    def exports_count(self):
        exports = self.bundle / "exports"
        return len(list(exports.iterdir())) \
            if exports.is_dir() else 0

    def args(self, operation, key, **extra):
        return {"project_id": "yc_demo", "platform": "youtube",
                "ai_operation": operation,
                "expected_revision": self.revision(),
                "idempotency_key": f"lot43-{key}", **extra}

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

    def refused(self, operation, key, matrix_id, **extra):
        revision_before = self.revision()
        exports_before = self.exports_count()
        payload, err = self.call(
            "yourcut.publish_metadata_generate",
            self.args(operation, key, **extra))
        assert err, payload
        error = payload["error"]
        assert error["code"] == "separate_engine_unavailable", \
            payload
        assert "approval_request_id" not in error, payload
        assert f"matrice {matrix_id}" in error["message"], payload
        assert "non_promouvable" in error["message"], payload
        assert self.revision() == revision_before
        assert self.exports_count() == exports_before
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
        assert payload["matrix_promotable"] is False, payload
        assert payload["algorithm"]["kind"] == \
            "deterministe_local_non_ia"
        assert payload["algorithm"]["cloud"] is False
        assert payload["algorithm"]["llm"] is False
        assert payload["algorithm"][
            "separate_ai_engine_present"] is False
        assert payload["published"] is False
        assert payload["limits_fr"]
        assert len(payload["artifacts"]) == 3, payload
        for artifact in payload["artifacts"]:
            self.artifact_path(artifact)
        report = json.loads(self.artifact_path(
            payload["artifacts"][2]).read_text(encoding="utf-8"))
        assert report["engine_probe"]["ffmpeg"] is True

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave43MoteurSepareTest(unittest.TestCase):
    def test_moteur_separe_11_ids(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root, bundle)
            try:
                # Aucun nouvel outil : compteur inchangé (129).
                r = mcp.srv.handle({"jsonrpc": "2.0", "id": 999,
                                    "method": "tools/list",
                                    "params": {}})
                names = [t["name"] for t in r["result"]["tools"]]
                self.assertEqual(len(names), 167, names)
                self.assertIn("yourcut.publish_metadata_generate",
                              names)

                # 624/625/626/627/629/643 : refus typés avant
                # approbation, aucun artefact.
                for operation, matrix_id in (
                        ("face_detect", 624),
                        ("people_recognize", 625),
                        ("emotion_detect", 626),
                        ("objects_detect", 627),
                        ("actions_detect", 629),
                        ("generative_fill", 643)):
                    mcp.refused(operation, operation, matrix_id,
                                asset_id="asset_1")

                # 640 fond complexe sans clé : refus typé mesuré.
                mcp.refused("background_remove", "640-complexe",
                            640, asset_id="asset_2")
                # 642 sans boîte : refus typé (pas de détection).
                mcp.refused("object_remove", "642-sans-boite", 642,
                            asset_id="asset_1")

                # 640 détourage fond uni : clé mesurée aux coins,
                # WebM alpha + PNG alpha vérifiés au pixel.
                res = mcp.approved("background_remove", "640",
                                   asset_id="asset_1")
                mcp.check_common(res, 640)
                self.assertEqual(res["result"]["key_source"],
                                 "coins_mesures_fond_uni")
                self.assertTrue(res["result"]["corner_sample"]
                                ["uniform"])
                alpha = res["result"]["alpha_frame"]
                self.assertGreater(alpha["zero_ratio"], 0.5)
                self.assertGreater(alpha["full_ratio"], 0.1)
                stream, fmt = _probe(
                    mcp.artifact_path(res["artifact"]))
                self.assertEqual(
                    (stream["width"], stream["height"]), (320, 180))
                self.assertGreater(float(fmt["duration"]), 2.5)
                with Image.open(mcp.artifact_path(
                        res["artifacts"][1])) as frame:
                    rgba = frame.convert("RGBA")
                    self.assertEqual(rgba.getpixel((5, 5))[3], 0)
                    center = rgba.getpixel((160, 90))
                    self.assertEqual(center[3], 255)
                    self.assertGreater(center[0], 150)

                # 641 rotoscopie : masque gris, sujet blanc,
                # fond noir.
                res = mcp.approved("rotoscope", "641",
                                   asset_id="asset_1",
                                   key_color="#00FF00")
                mcp.check_common(res, 641)
                self.assertEqual(res["result"]["key_source"],
                                 "fournie")
                mask = res["result"]["mask_frame"]
                self.assertGreater(mask["zero_ratio"], 0.5)
                self.assertGreater(mask["full_ratio"], 0.1)
                with Image.open(mcp.artifact_path(
                        res["artifacts"][1])) as frame:
                    gray = frame.convert("L")
                    self.assertLess(gray.getpixel((5, 5)), 30)
                    self.assertGreater(gray.getpixel((160, 90)),
                                       200)

                # 644 remplacement fond : asset violet derrière,
                # sujet rouge devant.
                res = mcp.approved("background_replace", "644",
                                   asset_id="asset_1",
                                   asset_ids=["asset_3"])
                mcp.check_common(res, 644)
                self.assertEqual(
                    res["result"]["background_asset_id"], "asset_3")
                stream, _fmt = _probe(
                    mcp.artifact_path(res["artifact"]))
                self.assertEqual(
                    (stream["width"], stream["height"]), (320, 180))
                with Image.open(mcp.artifact_path(
                        res["artifacts"][1])) as frame:
                    rgb = frame.convert("RGB")
                    corner = rgb.getpixel((5, 5))
                    self.assertGreater(corner[0], 80)
                    self.assertGreater(corner[2], 80)
                    self.assertLess(corner[1], 80)
                    center = rgb.getpixel((160, 90))
                    self.assertGreater(center[0], 150)
                    self.assertLess(center[2], 80)

                # 644 variante couleur unie.
                res = mcp.approved("background_replace", "644c",
                                   asset_id="asset_1",
                                   background_color="#0000FF")
                mcp.check_common(res, 644)
                with Image.open(mcp.artifact_path(
                        res["artifacts"][1])) as frame:
                    corner = frame.convert("RGB").getpixel((5, 5))
                    self.assertGreater(corner[2], 150)
                    self.assertLess(corner[0], 80)

                # 642 suppression boîte rouge par delogo : diff
                # mesurée forte dans la boîte, fond vert restauré.
                res = mcp.approved("object_remove", "642",
                                   asset_id="asset_1",
                                   box_x=110, box_y=50,
                                   box_w=100, box_h=80)
                mcp.check_common(res, 642)
                self.assertGreater(
                    max(res["result"]["box_mean_abs_diff_rgb"]), 50)
                with Image.open(mcp.artifact_path(
                        res["artifacts"][1])) as frame:
                    center = frame.convert("RGB").getpixel(
                        (160, 90))
                    self.assertGreater(center[1], 120)
                    self.assertLess(center[0], 120)

                # 645 upscale x2 : dimensions doublées mesurées.
                res = mcp.approved("video_upscale", "645",
                                   asset_id="asset_1",
                                   scale_factor=2.0)
                mcp.check_common(res, 645)
                self.assertEqual(res["result"]["output"]["width"],
                                 640)
                self.assertEqual(res["result"]["frame"]["width"],
                                 640)
                stream, fmt = _probe(
                    mcp.artifact_path(res["artifact"]))
                self.assertEqual(
                    (stream["width"], stream["height"]), (640, 360))
                self.assertGreater(float(fmt["duration"]), 2.5)
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
