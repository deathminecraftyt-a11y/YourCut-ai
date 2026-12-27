"""Vague max50 lot06 : timeline sync/multicam IDs 150-162.

Appels MCP réels (McpServer.handle + approbation humaine locale),
état relu après chaque écriture via timeline_get/multicam_get.
150 snap, 152 verrou, 153 désactivation, 155 liaison,
157 sync in/out/marqueur, 158 timecode, 159 forme d'onde,
160 multicam_create (existant), 161 multicam_edit,
162 multicam_switch_angle — via yourcut.timeline_sync_update.
"""
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from yourcut.core.bundle import create_bundle
from yourcut.core.read_tools import TICKS_PER_SECOND as S
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

MS = S // 1000
HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _angle(path, color, bip_at_ms):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"color={color}:s=160x90:r=25:d=4",
         "-f", "lavfi", "-i",
         "sine=frequency=1000:sample_rate=48000:duration=0.1",
         "-f", "lavfi", "-i",
         "anullsrc=channel_layout=stereo:sample_rate=48000:d=4",
         "-filter_complex",
         f"[1]adelay={bip_at_ms}|{bip_at_ms}[b];"
         "[2][b]amix=inputs=2:duration=first[a]",
         "-map", "0:v", "-map", "[a]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-t", "4", str(path)],
        check=True, capture_output=True)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave06Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.bundle = self.root / "demo.yourcut"
        doc = create_bundle(
            self.bundle, "Lot06",
            settings={"width": 160, "height": 90,
                      "fps": {"num": 25, "den": 1}})
        self.pid, self.rev = doc["project_id"], doc["revision"]
        assets = []
        for i, (color, bip) in enumerate(
                [("red", 1000), ("green", 1500)]):
            rel = f"media/cam{i}.mp4"
            _angle(self.bundle / rel, color, bip)
            assets.append({
                "id": f"asset_cam{i}", "kind": "video",
                "sha256": hashlib.sha256(
                    (self.bundle / rel).read_bytes()).hexdigest(),
                "paths": [rel]})
        doc["assets"] = assets
        doc["timelines"] = [{"id": "tl_main", "name": "Principal",
                             "sequence_id": "tl_main",
                             "clips": [
            {"id": "clip_vvvv", "asset": "asset_cam0", "track": "V1",
             "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": 3000 * MS, "timecode_ms": 3_600_000},
            {"id": "clip_aaaa", "asset": "asset_cam1", "track": "A1",
             "start_ticks": 2000 * MS, "source_in_ticks": 0,
             "duration_ticks": 3000 * MS},
            {"id": "clip_vvv2", "asset": "asset_cam1", "track": "V2",
             "start_ticks": 5000 * MS, "source_in_ticks": 0,
             "duration_ticks": 2000 * MS,
             "timecode_ms": 3_599_500},
        ]}]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(
            self.root, scopes=["quantum:yourcut:read",
                               "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self._n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name, "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def write(self, name, args):
        self._n += 1
        args = {**args, "project_id": self.pid,
                "expected_revision": self.rev,
                "idempotency_key": f"lot06-{self._n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name} {args.get('action')}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        self.rev = done.get("revision") or done["result_revision"]
        return done

    def sync(self, **args):
        return self.write("yourcut.timeline_sync_update", args)

    def timeline(self, timeline_id="tl_main"):
        got = self.call("yourcut.timeline_get",
                        {"project_id": self.pid,
                         "timeline_id": timeline_id})
        self.assertNotIn("error", got, got)
        return got

    def clip(self, clip_id, timeline_id="tl_main"):
        return next(c for c in self.timeline(timeline_id)["clips"]
                    if c["id"] == clip_id)

    def test_150_152_153_155_snap_verrou_desactivation_liaison(self):
        # 150 : snap off -> refus typé avant approbation.
        bad = self.call("yourcut.timeline_sync_update", {
            "project_id": self.pid, "action": "snap_clip",
            "clip_ids": ["clip_aaaa"], "at_ms": 3100,
            "expected_revision": self.rev, "idempotency_key": "x1"})
        self.assertEqual(bad["error"]["code"], "snap_disabled")
        self.sync(action="snap_set", enabled=True, threshold_ms=250)
        self.assertEqual(self.timeline()["snap"],
                         {"enabled": True, "threshold_ms": 250})
        # 155 liaison puis 150 : le groupe bouge ensemble, aimanté
        # au bord de fin de clip_vvv2 (7000) demandé à 6900.
        self.sync(action="clip_link", clip_ids=["clip_vvvv", "clip_aaaa"])
        self.assertTrue(self.clip("clip_vvvv")["link_group"])
        self.assertEqual(self.clip("clip_vvvv")["link_group"],
                         self.clip("clip_aaaa")["link_group"])
        done = self.sync(action="snap_clip", clip_ids=["clip_vvvv"],
                         at_ms=6900)
        self.assertEqual(done["detail"]["snapped_ms"], 7000)
        self.assertEqual(self.clip("clip_vvvv")["start_ticks"], 7000 * MS)
        self.assertEqual(self.clip("clip_aaaa")["start_ticks"], 9000 * MS)
        self.sync(action="clip_unlink", clip_ids=["clip_vvvv", "clip_aaaa"])
        self.assertNotIn("link_group", self.clip("clip_vvvv"))

        # 153 désactivation + 152 verrou, relus par timeline_get.
        self.sync(action="track_enabled_set", track="A1",
                  enabled=False, muted=True)
        self.sync(action="track_lock_set", track="V1", locked=True,
                  sync_lock=True)
        tracks = {t["track"]: t for t in self.timeline()["tracks"]}
        self.assertFalse(tracks["A1"]["enabled"])
        self.assertTrue(tracks["A1"]["muted"])
        self.assertTrue(tracks["V1"]["locked"])
        self.assertTrue(tracks["V1"]["sync_lock"])
        # Piste verrouillée : édition refusée avant approbation.
        bad = self.call("yourcut.timeline_sync_update", {
            "project_id": self.pid, "action": "snap_clip",
            "clip_ids": ["clip_vvvv"], "at_ms": 0,
            "expected_revision": self.rev, "idempotency_key": "x2"})
        self.assertEqual(bad["error"]["code"], "track_locked")
        self.sync(action="track_lock_set", track="V1", locked=False)
        self.sync(action="track_enabled_set", track="A1", enabled=True,
                  muted=False)

    def test_157_158_159_sync_in_out_marqueur_timecode_waveform(self):
        # 157 in : clip_a aligné sur le début de clip_v (0).
        self.sync(action="clip_synchronize", method="in",
                  clip_ids=["clip_aaaa"], reference_clip_id="clip_vvvv")
        self.assertEqual(self.clip("clip_aaaa")["start_ticks"], 0)
        # 157 out : fins alignées (clip_v finit à 3000, durées égales).
        self.sync(action="clip_synchronize", method="out",
                  clip_ids=["clip_aaaa"], reference_clip_id="clip_vvvv")
        self.assertEqual(self.clip("clip_aaaa")["start_ticks"], 0)
        # 157 marqueur : marqueur cible 500 sur marqueur réf 1000.
        self.sync(action="clip_synchronize", method="marker",
                  clip_ids=["clip_aaaa"], reference_clip_id="clip_vvvv",
                  marker_ms=500, reference_marker_ms=1000)
        self.assertEqual(self.clip("clip_aaaa")["start_ticks"], 500 * MS)
        # 158 timecode : clip_vvv2 TC 3599500 vs clip_v 3600000 -> +500.
        done = self.sync(action="clip_synchronize", method="timecode",
                         clip_ids=["clip_vvv2"],
                         reference_clip_id="clip_vvvv")
        self.assertEqual(done["detail"]["target_timecode_ms"],
                         3_599_500)
        self.assertEqual(self.clip("clip_vvv2")["start_ticks"], 500 * MS)
        # 159 waveform : bip cam1 à +500 ms vs cam0 ; clip_a (cam1)
        # synchronisé sur clip_v (cam0, début 0) -> début -500 refusé,
        # donc d'abord décaler la référence via marqueur puis sync.
        self.sync(action="clip_synchronize", method="marker",
                  clip_ids=["clip_vvvv"], reference_clip_id="clip_vvv2",
                  marker_ms=0, reference_marker_ms=1000)
        self.assertEqual(self.clip("clip_vvvv")["start_ticks"], 1500 * MS)
        done = self.sync(action="clip_synchronize", method="waveform",
                         clip_ids=["clip_aaaa"],
                         reference_clip_id="clip_vvvv")
        self.assertEqual(done["detail"]["lag_ms"], 500)
        self.assertGreaterEqual(done["detail"]["sync_score"], 0.9)
        self.assertEqual(self.clip("clip_aaaa")["start_ticks"], 1000 * MS)

    def test_160_161_162_multicam_create_edit_switch(self):
        # 160 : création multicam synchronisée forme d'onde (existant).
        done = self.write("yourcut.multicam_create", {
            "asset_ids": ["asset_cam0", "asset_cam1"],
            "method": "audio",
            "cuts": [{"angle": 1, "at_ms": 1000}]})
        tl_id = done["timeline_id"]
        self.assertEqual(
            [a["lag_ms"] for a in done["multicam"]["angles"]], [0, 500])
        got = self.call("yourcut.multicam_get",
                        {"project_id": self.pid, "timeline_id": tl_id,
                         "at_ms": 1500})
        self.assertEqual(got["active_angle"], 1)

        # 162 : changement d'angle à 2000 ms vers caméra 0.
        self.sync(action="multicam_switch_angle", timeline_id=tl_id,
                  at_ms=2000, angle=0)
        got = self.call("yourcut.multicam_get",
                        {"project_id": self.pid, "timeline_id": tl_id,
                         "at_ms": 2500})
        self.assertEqual(got["active_angle"], 0)
        self.assertEqual(
            [(s["angle"], s["start_ms"])
             for s in got["multicam"]["segments"]],
            [(0, 0), (1, 1000), (0, 2000)])
        clips = self.timeline(tl_id)["clips"]
        self.assertEqual([c["multicam_angle"] for c in clips],
                         [0, 1, 0])
        self.assertEqual(clips[2]["source_in_ticks"], 2000 * MS)

        # 161 : montage multicam, coupes entièrement remplacées.
        self.sync(action="multicam_edit", timeline_id=tl_id,
                  first_angle=1, cuts=[{"angle": 0, "at_ms": 1500}])
        got = self.call("yourcut.multicam_get",
                        {"project_id": self.pid, "timeline_id": tl_id,
                         "at_ms": 100})
        self.assertEqual(got["active_angle"], 1)
        self.assertEqual(
            [(s["angle"], s["start_ms"], s["duration_ms"])
             for s in got["multicam"]["segments"]],
            [(1, 0, 1500), (0, 1500, 2000)])
        clips = self.timeline(tl_id)["clips"]
        self.assertEqual([c["multicam_angle"] for c in clips], [1, 0])
        # source_in angle1 = lag 500 + 0 ; angle0 = 0 + 1500.
        self.assertEqual([c["source_in_ticks"] // MS for c in clips],
                         [500, 1500])

    def test_tools_list_130(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.timeline_sync_update")
        for param, schema in spec["inputSchema"]["properties"].items():
            self.assertTrue(schema.get("description"), param)


if __name__ == "__main__":
    unittest.main()
