"""Lot wave14 export (2026-12-27) — IDs 589,591,593,829,830,832,
835,843,845,884 prouvés par appel MCP réel (approbation renforcée
hors MCP) + fichiers produits vérifiés ffprobe/contenu/pixel.

589 ASS, 591 sous-titres incrustés, 593 assistant montage
(plan->approbation->apply->rendu), 829 espace couleur BT.2020,
830 HDR PQ (tags ffprobe, 8 bits sans MaxCLL), 832 MOV ProRes,
835 GIF animé, 843 AAF conteneur CFB (limite: pas le modèle
d'objets Edit Protocol), 845 projet complet ZIP+manifest,
884 filigrane watermark_text incrusté.
"""
import hashlib
import io
import json
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
SOURCE = ("color=c=0x203040:s=320x180:r=10:d=2,"
          "drawbox=x=130:y=60:w=60:h=60:color=white:t=fill")


def _bundle(root, captions=True):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         SOURCE, "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Lot14", "revision": 1,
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
        "effects": [],
        "captions": ([{"id": "cap_1", "language": "fr", "cues": [{
            "id": "cue_1", "start_ticks": int(0.2 * TICKS),
            "end_ticks": int(1.4 * TICKS),
            "text": "Bonjour lot quatorze"}]}] if captions else []),
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames",
         "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,width,height,color_primaries,"
         "color_transfer,color_space,nb_read_frames",
         "-show_entries", "format=format_name,duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    data = json.loads(out.stdout)
    return data["streams"][0], data["format"]


def _frame(path):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "0.7", "-i", str(path),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-"], check=True, capture_output=True)
    assert len(proc.stdout) == 320 * 180 * 3, len(proc.stdout)
    return proc.stdout


def _region_diff(a, b, x0, x1, y0, y1):
    total = count = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            i = (y * 320 + x) * 3
            total += sum(abs(a[i + c] - b[i + c]) for c in range(3))
            count += 3
    return total / count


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

    def render(self, key, revision=1, **extra):
        started = self.approved("yourcut.render_create", {
            "project_id": "yc_demo",
            "preset_id": extra.pop("preset_id",
                                   "yourcut-apercu-rapide"),
            "width": 320, "height": 180,
            "include_before_after": False,
            "expected_revision": revision,
            "idempotency_key": key, **extra})
        deadline = time.time() + 120
        while time.time() < deadline:
            payload, err = self.call("yourcut.job_status",
                                     {"job_id": started["job_id"]})
            assert not err, payload
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.05)
        assert payload["status"] == "succeeded", payload
        return payload["result"]

    def plan_apply(self, ops, tool, tool_args, key):
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 1,
            "operations": ops, "summary_fr": f"Lot14 {key}"})
        assert not err, preview
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call(tool, {
            "project_id": "yc_demo", **tool_args,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": 1, "idempotency_key": key})
        assert not err, done
        return done

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave14ExportTest(unittest.TestCase):
    def test_exports_ass_aaf_projet_gif_mov(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                # 589 ASS + 843 AAF + 845 projet complet.
                files = {}
                for fmt, ext in (("ass", "ass"), ("aaf", "aaf"),
                                 ("project", "zip")):
                    res = mcp.approved(
                        "yourcut.export_interchange", {
                            "project_id": "yc_demo", "format": fmt,
                            "expected_revision": 1,
                            "idempotency_key": f"lot14-{fmt}"})
                    path = bundle / "exports" / (
                        res["artifact"]["artifact_id"] + "." + ext)
                    self.assertTrue(path.is_file(), res)
                    self.assertEqual(
                        "sha256:" + hashlib.sha256(
                            path.read_bytes()).hexdigest(),
                        res["artifact"]["sha256"])
                    files[fmt] = (path, res)
                ass = files["ass"][0].read_text(encoding="utf-8")
                self.assertIn("[Events]", ass)
                self.assertIn("Dialogue:", ass)
                self.assertIn("Bonjour lot quatorze", ass)
                # AAF : CFB valide, flux timeline relu.
                aaf = files["aaf"][0].read_bytes()
                self.assertEqual(aaf[:8],
                                 bytes.fromhex("d0cf11e0a1b11ae1"))
                names = {}
                for i in range(4):
                    off = 1024 + i * 128
                    nlen = struct.unpack_from("<H", aaf, off + 64)[0]
                    name = aaf[off:off + nlen - 2].decode(
                        "utf-16-le")
                    start, size = struct.unpack_from(
                        "<IQ", aaf, off + 116)
                    names[name] = (start, size)
                self.assertIn("Header-2", names)
                start, size = names["timeline"]
                stream = aaf[512 * (start + 1):
                             512 * (start + 1) + size]
                payload = json.loads(stream)
                self.assertEqual(
                    payload["timeline"]["clips"][0]["id"],
                    "clip_1")
                self.assertTrue(any(
                    e["code"] == "aaf_cfb_container"
                    for e in files["aaf"][1]["loss_report"]))
                # Projet complet : manifest + réimport hash égal.
                with zipfile.ZipFile(files["project"][0]) as zf:
                    self.assertEqual(
                        set(zf.namelist()),
                        {"yourcut.json", "media/clip1.mp4",
                         "manifest.json"})
                    manifest = json.loads(zf.read("manifest.json"))
                    for name, digest in manifest["files"].items():
                        self.assertEqual(
                            hashlib.sha256(
                                zf.read(name)).hexdigest(), digest)
                    self.assertEqual(
                        hashlib.sha256(zf.read(
                            "yourcut.json")).hexdigest(),
                        hashlib.sha256((bundle / "yourcut.json")
                                       .read_bytes()).hexdigest())
                # 835 GIF animé.
                gif = mcp.approved("yourcut.thumbnail_generate", {
                    "project_id": "yc_demo", "asset_id": "asset_1",
                    "at_ms": 0, "width": 160, "format": "gif",
                    "duration_ms": 1000, "fps": 10,
                    "expected_revision": 1,
                    "idempotency_key": "lot14-gif"})
                gif_path = bundle / "exports" / (
                    gif["artifact"]["artifact_id"] + ".gif")
                self.assertIn(gif_path.read_bytes()[:6],
                              (b"GIF87a", b"GIF89a"))
                stream, _fmt = _probe(gif_path)
                self.assertEqual(stream["codec_name"], "gif")
                self.assertGreaterEqual(
                    int(stream["nb_read_frames"]), 5)
                # 832 MOV ProRes.
                res = mcp.render(
                    "lot14-mov",
                    preset_id="yourcut-master-prores")
                mov = bundle / "exports" / (
                    res["artifact"]["render_id"] + ".mov")
                stream, fmt = _probe(mov)
                self.assertIn("mov", fmt["format_name"])
                self.assertEqual(stream["codec_name"], "prores")
                print("lot14 exports:", {
                    k: v[0].stat().st_size
                    for k, v in files.items()},
                    "gif", gif_path.stat().st_size,
                    "mov", mov.stat().st_size, stream)
            finally:
                mcp.close()

    def test_burn_filigrane_pixel(self):
        frames = {}
        for label, captions, extra in (
                ("plain", False, {}),
                ("burn_wm", True,
                 {"watermark_text": "Quantum Lot14"})):
            with tempfile.TemporaryDirectory() as root:
                bundle = _bundle(root, captions=captions)
                mcp = _Mcp(root)
                try:
                    res = mcp.render(f"lot14-{label}", **extra)
                    path = bundle / "exports" / (
                        res["artifact"]["render_id"] + ".mp4")
                    stream, _fmt = _probe(path)
                    self.assertEqual(stream["codec_name"], "h264")
                    if captions:
                        self.assertTrue(
                            res["captions_sidecar"]["burned_in"])
                    frames[label] = _frame(path)
                finally:
                    mcp.close()
        # 591 : bas d'image (sous-titres) ; 884 : coin haut-droit.
        bottom = _region_diff(frames["plain"], frames["burn_wm"],
                              40, 280, 140, 180)
        corner = _region_diff(frames["plain"], frames["burn_wm"],
                              170, 320, 0, 45)
        print("lot14 pixel bottom/corner:", round(bottom, 2),
              round(corner, 2))
        self.assertGreater(bottom, 2.0)
        self.assertGreater(corner, 2.0)

    def test_assistant_montage_plan_apply_rendu(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root)
            try:
                ops = [
                    {"op": "clip.split", "params": {
                        "clip_id": "clip_1",
                        "new_clip_id": "clip_2", "at_ms": 1000}},
                    {"op": "audio.set_gain", "params": {
                        "clip_id": "clip_1", "gain_db": -3.5}},
                ]
                mcp.plan_apply(
                    ops, "yourcut.timeline_apply_operations",
                    {"operations": ops}, "lot14-assistant")
                doc = json.loads((bundle / "yourcut.json")
                                 .read_text(encoding="utf-8"))
                self.assertEqual(doc["revision"], 2)
                clips = doc["timelines"][0]["clips"]
                self.assertEqual(len(clips), 2)
                self.assertEqual(clips[0]["gain_db"], -3.5)
                res = mcp.render("lot14-assistant-render",
                                 revision=2)
                path = bundle / "exports" / (
                    res["artifact"]["render_id"] + ".mp4")
                stream, _fmt = _probe(path)
                self.assertEqual(stream["codec_name"], "h264")
                print("lot14 assistant: revision 2, 2 clips,",
                      path.stat().st_size)
            finally:
                mcp.close()

    def test_espace_couleur_et_hdr_tags_ffprobe(self):
        cases = [
            (829, {"color_space_convert": "bt709_to_bt2020"},
             "bt2020", None),
            (830, {"hdr_delivery": "pq"},
             "bt2020", "smpte2084"),
        ]
        for fid, param, primaries, transfer in cases:
            with tempfile.TemporaryDirectory() as root:
                bundle = _bundle(root, captions=False)
                mcp = _Mcp(root)
                try:
                    ops = [{"op": "effect.add", "params": {
                        "effect_id": "fx_1", "clip_id": "clip_1",
                        "effect_kind": "color", "intensity": 0.5,
                        **param}}]
                    mcp.plan_apply(
                        ops, "yourcut.color_update",
                        {"effect_id": "fx_1", "clip_id": "clip_1",
                         "intensity": 0.5, **param},
                        f"lot14-{fid}")
                    res = mcp.render(f"lot14-render-{fid}",
                                     revision=2)
                    path = bundle / "exports" / (
                        res["artifact"]["render_id"] + ".mp4")
                    stream, _fmt = _probe(path)
                    print(f"lot14 {fid}:", stream)
                    self.assertEqual(stream["color_primaries"],
                                     primaries)
                    self.assertIn("bt2020",
                                  stream["color_space"])
                    if transfer:
                        self.assertEqual(
                            stream["color_transfer"], transfer)
                finally:
                    mcp.close()


if __name__ == "__main__":
    unittest.main()
