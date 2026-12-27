"""Lot wave2-x09 (2026-12-27) — IDs 769,770,775,786,787,790,791,
830,843, appel MCP réel + mesure.

Nouveau branchement (aucun nouvel outil) : thumbnail_generate
format=apng (786, animé) / tiff (787, 16 bits) / exr (790) /
openexr (791, alias canonique exr), encodeur FFmpeg système,
artefact publié id+sha256, relu ffprobe + sniff d'import
(acTL APNG, magic EXR, TIFF déjà présent).
Re-preuve bornée de l'existant : 769 rendu distribué local
(chunks, pas de ferme multi-nœuds), 770 preview 3D proxy
(contact-sheet, pas de viewport temps réel), 775 ProRes RAW
decode-only sans échantillon, 830 HDR PQ tags (8 bits, pas de
MaxCLL), 843 AAF conteneur CFB (pas le modèle Edit Protocol,
pas d'ouverture tierce).
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.core.assets import sniff_content
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=s=320x180:r=10:d=2",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2x09", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 2 * TICKS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class _Mcp:
    def __init__(self, root):
        self.root = Path(root)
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

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2X09Test(unittest.TestCase):
    def test_formats_image_786_787_790_791(self):
        cases = [
            # format demandé, id, ext fichier, codec ffprobe, sniff
            ("apng", 786, "png", "apng", "apng"),
            ("tiff", 787, "tif", "tiff", "tiff"),
            ("exr", 790, "exr", "exr", "exr"),
            ("openexr", 791, "exr", "exr", "exr"),
        ]
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                for fmt, matrice_id, ext, codec, sniff in cases:
                    res = mcp.approved(
                        "yourcut.thumbnail_generate", {
                            "project_id": "yc_demo",
                            "asset_id": "asset_1", "at_ms": 0,
                            "width": 160, "format": fmt,
                            "duration_ms": 1000, "fps": 10,
                            "expected_revision": 1,
                            "idempotency_key": f"x09-{fmt}"})
                    art = res["artifact"]
                    path = bundle / "exports" / (
                        art["artifact_id"] + "." + ext)
                    self.assertTrue(path.is_file(), res)
                    data = path.read_bytes()
                    self.assertEqual(
                        "sha256:" + hashlib.sha256(data).hexdigest(),
                        art["sha256"])
                    meas = res["measurements"]
                    print(f"x09 {matrice_id} {fmt}:", meas,
                          "bytes", len(data))
                    self.assertEqual(meas["matrice_id"], matrice_id)
                    self.assertEqual(meas["requested_format"], fmt)
                    self.assertEqual(meas["codec_name"], codec)
                    self.assertEqual(meas["width"], 160)
                    self.assertEqual(meas["height"], 90)
                    self.assertEqual(meas["sniff_format"], sniff)
                    self.assertEqual(
                        sniff_content(data[:65536]).format, sniff)
                    if fmt == "apng":
                        self.assertGreaterEqual(meas["frames"], 5)
                        self.assertIn(b"acTL", data[:4096])
                    else:
                        self.assertEqual(meas["frames"], 1)
                    if fmt == "tiff":
                        self.assertTrue(data.startswith(
                            (b"II*\x00", b"MM\x00*")))
                        self.assertIn("48", meas["pix_fmt"])  # 16 bits
                    if fmt in ("exr", "openexr"):
                        self.assertTrue(data.startswith(
                            b"\x76\x2f\x31\x01"))
                        self.assertEqual(art["format"], "exr")
                # Combinaison non branchée refusée avant approbation.
                bad, err = mcp.call("yourcut.thumbnail_generate", {
                    "project_id": "yc_demo", "asset_id": "asset_1",
                    "at_ms": 0, "format": "apng",
                    "camera_effect": "travelling",
                    "expected_revision": 1,
                    "idempotency_key": "x09-bad-combo"})
                self.assertTrue(err, bad)
                self.assertEqual(bad["error"]["code"],
                                 "invalid_argument")
            finally:
                mcp.close()

    def test_existant_769_770_775(self):
        with tempfile.TemporaryDirectory() as root:
            mcp = _Mcp(root)
            try:
                def clip(spec, key):
                    done = mcp.approved("yourcut.clip_create", {
                        "title": key, "source_mode": "vfx",
                        "params": {"wave35": {
                            "width": 96, "height": 64, **spec}},
                        "idempotency_key": key})
                    return done["wave35"]

                proof = clip({"kind": "render_distributed",
                              "workers": 3, "total_frames": 10},
                             "x09-769")
                print("x09 769:", proof["metrics"])
                self.assertEqual(proof["matrice_id"], 769)
                self.assertTrue(proof["metrics"]["coverage_exact"])
                self.assertEqual(
                    [c["frames"] for c in proof["metrics"]["chunks"]],
                    [4, 3, 3])

                proof = clip({"kind": "preview3d",
                              "angles_deg": [0, 90]}, "x09-770")
                print("x09 770:", proof["metrics"])
                self.assertEqual(proof["matrice_id"], 770)
                self.assertGreater(
                    proof["metrics"]["measured_fps_estimate"], 0)

                proof = clip({"kind": "prores_raw"}, "x09-775")
                print("x09 775:", proof["status"], proof["metrics"])
                self.assertEqual(proof["matrice_id"], 775)
                self.assertEqual(proof["status"],
                                 "decode_only_no_sample")
                self.assertTrue(proof["metrics"]["decoder_present"])
                self.assertFalse(proof["metrics"]["encoder_present"])
            finally:
                mcp.close()

    def test_existant_830_843(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                # 843 AAF : conteneur CFB relu.
                res = mcp.approved("yourcut.export_interchange", {
                    "project_id": "yc_demo", "format": "aaf",
                    "expected_revision": 1,
                    "idempotency_key": "x09-843"})
                path = bundle / "exports" / (
                    res["artifact"]["artifact_id"] + ".aaf")
                data = path.read_bytes()
                print("x09 843: bytes", len(data),
                      res["loss_report"])
                self.assertEqual(data[:8],
                                 bytes.fromhex("d0cf11e0a1b11ae1"))
                self.assertTrue(any(
                    e["code"] == "aaf_cfb_container"
                    for e in res["loss_report"]))

                # 830 HDR PQ : plan approuvé -> rendu -> tags ffprobe.
                ops = [{"op": "effect.add", "params": {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "effect_kind": "color", "intensity": 0.5,
                    "hdr_delivery": "pq"}}]
                preview, err = mcp.call("yourcut.plan_preview", {
                    "project_id": "yc_demo", "expected_revision": 1,
                    "operations": ops, "summary_fr": "x09 830"})
                self.assertFalse(err, preview)
                mcp.srv.approve_plan(
                    preview["plan_id"],
                    expected_hash=preview["plan_hash"])
                done, err = mcp.call("yourcut.color_update", {
                    "project_id": "yc_demo", "effect_id": "fx_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "hdr_delivery": "pq",
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": 1,
                    "idempotency_key": "x09-830-color"})
                self.assertFalse(err, done)
                started = mcp.approved("yourcut.render_create", {
                    "project_id": "yc_demo",
                    "preset_id": "yourcut-apercu-rapide",
                    "width": 320, "height": 180,
                    "include_before_after": False,
                    "expected_revision": 2,
                    "idempotency_key": "x09-830-render"})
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
                out = bundle / "exports" / (
                    payload["result"]["artifact"]["render_id"]
                    + ".mp4")
                probe = json.loads(subprocess.run(
                    ["ffprobe", "-v", "error", "-select_streams",
                     "v:0", "-show_entries",
                     "stream=codec_name,color_primaries,"
                     "color_transfer,color_space,pix_fmt",
                     "-of", "json", str(out)],
                    check=True, capture_output=True,
                    text=True).stdout)["streams"][0]
                print("x09 830:", probe)
                self.assertEqual(probe["color_primaries"], "bt2020")
                self.assertEqual(probe["color_transfer"],
                                 "smpte2084")
                self.assertIn("bt2020", probe["color_space"])
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
