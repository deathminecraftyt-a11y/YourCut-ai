"""Lot wave2-x03 (2026-12-27) : IDs 163,164,166,174-180.

Appels MCP réels (McpServer.handle + approbation locale), état
relu/mesuré après chaque écriture :
163 grille multicam (multicam_get grid), 164 édition d'angle
(multicam_angle_update), 166 clip composé (clip_compound_create
+ expansion au rendu mesurée au pixel), 174 raccourcis playhead,
175 zoom, 176 défilement horizontal, 177 défilement vertical,
178 ajustement auto, 179 miniatures générées (PNG mesurés),
180 forme d'onde (audio_waveform existant, peaks mesurés).
Aucun nouvel outil : actions de yourcut.timeline_sync_update +
paramètres grid de yourcut.multicam_get.
"""
import hashlib
import json
import pathlib
import shutil
import struct
import subprocess
import tempfile
import unittest

from yourcut.core.bundle import create_bundle
from yourcut.core.read_tools import TICKS_PER_SECOND as S
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import _waveform_peaks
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
class LotWave2X03Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.bundle = self.root / "demo.yourcut"
        doc = create_bundle(
            self.bundle, "Wave2X03",
            settings={"width": 160, "height": 90,
                      "fps": {"num": 25, "den": 1}})
        self.pid, self.rev = doc["project_id"], doc["revision"]
        assets = []
        for i, (color, bip) in enumerate(
                [("red", 1000), ("green", 1500), ("blue", 2000)]):
            rel = f"media/cam{i}.mp4"
            _angle(self.bundle / rel, color, bip)
            peaks = _waveform_peaks(self.bundle / rel, buckets=200)
            self.assertTrue(peaks)
            assets.append({
                "id": f"asset_cam{i}", "kind": "video",
                "sha256": hashlib.sha256(
                    (self.bundle / rel).read_bytes()).hexdigest(),
                "paths": [rel],
                "waveform": {"peaks": peaks,
                             "source": "generated_at_import"}})
        doc["assets"] = assets
        doc["timelines"] = [{"id": "tl_main", "name": "Principal",
                             "sequence_id": "tl_main", "clips": [
            {"id": "clip_aaaa", "asset": "asset_cam0", "track": "V1",
             "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": 2000 * MS, "speed": 1,
             "effects": [], "gain_db": 0},
            {"id": "clip_bbbb", "asset": "asset_cam1", "track": "V1",
             "start_ticks": 2000 * MS, "source_in_ticks": 0,
             "duration_ticks": 2000 * MS, "speed": 1,
             "effects": [], "gain_db": 0},
            {"id": "clip_cccc", "asset": "asset_cam2", "track": "A1",
             "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": 4000 * MS, "speed": 1,
             "effects": [], "gain_db": 0},
            {"id": "clip_dddd", "asset": "asset_cam2", "track": "V2",
             "start_ticks": 5000 * MS, "source_in_ticks": 0,
             "duration_ticks": 2000 * MS, "speed": 1,
             "effects": [], "gain_db": 0},
        ]}]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(
            self.root, scopes=["quantum:yourcut:read",
                               "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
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
                "idempotency_key": f"x03-{self._n}"}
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

    def make_multicam(self):
        done = self.write("yourcut.multicam_create", {
            "asset_ids": ["asset_cam0", "asset_cam1", "asset_cam2"],
            "method": "in", "name": "Grille",
            "cuts": [{"angle": 1, "at_ms": 1000}]})
        return done["timeline_id"]

    # 163 + 164 ------------------------------------------------------
    def test_163_164_grille_et_edition_angle(self):
        tl_mc = self.make_multicam()
        got = self.call("yourcut.multicam_get", {
            "project_id": self.pid, "timeline_id": tl_mc,
            "at_ms": 1500, "grid": True, "columns": 2})
        self.assertNotIn("error", got, got)
        grid = got["grid"]
        self.assertEqual((grid["columns"], grid["rows"]), (2, 2))
        cells = {c["angle"]: c for c in grid["cells"]}
        self.assertEqual(sorted(cells), [0, 1, 2])
        self.assertTrue(cells[1]["active"])       # coupe à 1000
        self.assertFalse(cells[0]["active"])
        self.assertEqual(cells[2]["source_at_ms"], 1500)
        self.assertEqual((cells[2]["row"], cells[2]["col"]), (1, 0))
        self.assertEqual(grid["hidden_angles"], [])

        # 164 : renommer + masquer + couper le son de l'angle 2,
        # angle 1 muet -> clips aplatis de l'angle 1 à -60 dB.
        done = self.sync(action="multicam_angle_update",
                         timeline_id=tl_mc, angle=2,
                         name="Caméra large", visible=False)
        self.assertEqual(done["detail"]["angle"]["name"],
                         "Caméra large")
        self.sync(action="multicam_angle_update",
                  timeline_id=tl_mc, angle=1, muted=True)
        got = self.call("yourcut.multicam_get", {
            "project_id": self.pid, "timeline_id": tl_mc,
            "at_ms": 1500, "grid": True})
        angles = got["multicam"]["angles"]
        self.assertEqual(angles[2]["name"], "Caméra large")
        self.assertFalse(angles[2]["visible"])
        self.assertTrue(angles[1]["muted"])
        self.assertEqual(got["grid"]["hidden_angles"], [2])
        self.assertEqual(
            [c["angle"] for c in got["grid"]["cells"]], [0, 1])
        clips = self.timeline(tl_mc)["clips"]
        gains = {c["multicam_angle"]: c["gain_db"] for c in clips
                 if "multicam_angle" in c}
        self.assertEqual(gains, {0: 0, 1: -60})
        # Angle masqué : changement d'angle refusé avant approbation.
        bad = self.call("yourcut.timeline_sync_update", {
            "project_id": self.pid, "timeline_id": tl_mc,
            "action": "multicam_switch_angle", "at_ms": 2000,
            "angle": 2, "expected_revision": self.rev,
            "idempotency_key": "x03-hidden"})
        self.assertEqual(bad["error"]["code"], "angle_hidden", bad)
        # Réafficher + réactiver le son.
        self.sync(action="multicam_angle_update",
                  timeline_id=tl_mc, angle=2, visible=True)
        self.sync(action="multicam_angle_update",
                  timeline_id=tl_mc, angle=1, muted=False)
        clips = self.timeline(tl_mc)["clips"]
        gains = {c["multicam_angle"]: c["gain_db"] for c in clips
                 if "multicam_angle" in c}
        self.assertEqual(gains, {0: 0, 1: 0})
        print("163/164 grille", grid["columns"], "x", grid["rows"],
              "gains relus", gains)

    # 166 ------------------------------------------------------------
    def test_166_clip_compose_et_rendu(self):
        done = self.sync(action="clip_compound_create",
                         clip_ids=["clip_aaaa", "clip_bbbb"],
                         name="Intro composée")
        detail = done["detail"]
        self.assertEqual(detail["duration_ms"], 4000)
        self.assertEqual(detail["nested_clip_count"], 2)
        tl = self.timeline()
        ids = [c["id"] for c in tl["clips"]]
        self.assertNotIn("clip_aaaa", ids)
        self.assertNotIn("clip_bbbb", ids)
        compound = next(c for c in tl["clips"]
                        if c.get("kind") == "compound")
        self.assertEqual(compound["compound_timeline_id"],
                         detail["compound_id"])
        self.assertEqual(compound["start_ticks"], 0)
        self.assertEqual(compound["duration_ticks"], 4000 * MS)
        self.assertEqual(len(tl["compounds"]), 1)
        nested = tl["compounds"][0]["clips"]
        self.assertEqual(
            [(c["id"], c["start_ticks"] // MS) for c in nested],
            [("clip_aaaa", 0), ("clip_bbbb", 2000)])
        # Rendu réel : expansion du composé, pixel rouge puis vert.
        from yourcut.mcp.jobs_render import RenderEngine

        class Ctx:
            job_id = "job_x03"
            cancelled = False

            def progress(self, _f, _m):
                pass
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        result = RenderEngine(self.root).render(Ctx(), {
            "project_id": self.pid,
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 90,
            "fps_num": 25, "fps_den": 1,
            "include_before_after": False,
            "expected_revision": doc["revision"]})
        path = self.bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")

        def pixel_at(t_s):
            proc = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", str(t_s),
                 "-i", str(path), "-frames:v", "1",
                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                check=True, capture_output=True)
            raw = proc.stdout
            i = (45 * 160 + 80) * 3
            return raw[i], raw[i + 1], raw[i + 2]
        rouge, vert = pixel_at(1.0), pixel_at(3.0)
        print("166 rendu composé rouge", rouge, "vert", vert)
        self.assertGreater(rouge[0], 150)
        self.assertLess(rouge[1], 80)
        self.assertGreater(vert[1], 80)
        self.assertLess(vert[0], 80)
        # Refus : un seul clip, clip inconnu.
        for clip_ids in (["clip_cccc"], ["clip_cccc", "clip_zzzz"]):
            bad = self.call("yourcut.timeline_sync_update", {
                "project_id": self.pid,
                "action": "clip_compound_create",
                "clip_ids": clip_ids,
                "expected_revision": self.rev,
                "idempotency_key": f"x03-bad-{clip_ids[0]}"})
            self.assertIn("error", bad, bad)

    # 174-178 --------------------------------------------------------
    def test_174_a_178_navigation_vue(self):
        # 174 : flèches = 1 image à 25 fps = 40 ms, Home/End, i/o/m.
        d = self.sync(action="playhead_shortcut", key="ArrowRight",
                      repeat=5)["detail"]
        self.assertEqual(d["playhead_ms"], 200)
        d = self.sync(action="playhead_shortcut",
                      key="ArrowLeft")["detail"]
        self.assertEqual(d["playhead_ms"], 160)
        self.sync(action="playhead_shortcut", key="i")
        d = self.sync(action="playhead_shortcut", key="End")["detail"]
        self.assertEqual(d["playhead_ms"], 7000)
        self.sync(action="playhead_shortcut", key="o")
        d = self.sync(action="playhead_shortcut", key="Home")["detail"]
        self.assertEqual(d["playhead_ms"], 0)
        self.sync(action="playhead_shortcut", key="ArrowRight",
                  repeat=25)  # 1000 ms
        d = self.sync(action="playhead_shortcut", key="m")["detail"]
        self.assertEqual(d["marker"]["at_ms"], 1000)
        tl = self.timeline()
        settings = tl["timeline_settings"]
        self.assertEqual(settings["playhead_ticks"], 1000 * MS)
        self.assertEqual(settings["in_ticks"], 160 * MS)
        self.assertEqual(settings["out_ticks"], 7000 * MS)
        self.assertEqual(
            [(m["id"], m["at_ticks"] // MS) for m in tl["markers"]],
            [(d["marker"]["id"], 1000)])
        bad = self.call("yourcut.timeline_sync_update", {
            "project_id": self.pid, "action": "playhead_shortcut",
            "key": "F5", "expected_revision": self.rev,
            "idempotency_key": "x03-key"})
        self.assertIn("error", bad, bad)

        # 175 zoom : 100 px/s, fenêtre 800 px -> 8000 ms visibles.
        d = self.sync(action="timeline_zoom_set",
                      zoom_px_per_sec=100,
                      viewport_width_px=800)["detail"]
        self.assertEqual(d["view"]["zoom_px_per_sec"], 100)
        self.assertEqual(d["visible_duration_ms"], 8000)
        # 176 scroll horizontal borné : durée 7000 < visible 8000
        # -> scroll appliqué 0 (borné), puis zoom 400 -> visible
        # 2000 ms, scroll max 5000.
        d = self.sync(action="timeline_scroll_set",
                      scroll_ms=3000)["detail"]
        self.assertEqual(d["applied_scroll_ms"], 0)
        self.assertTrue(d["clamped"])
        self.sync(action="timeline_zoom_set", zoom_px_per_sec=400)
        d = self.sync(action="timeline_scroll_set",
                      scroll_ms=3000)["detail"]
        self.assertEqual(d["applied_scroll_ms"], 3000)
        self.assertFalse(d["clamped"])
        d = self.sync(action="timeline_scroll_set",
                      center_playhead=True)["detail"]
        # playhead 1000, visible 2000 -> centré borné à 0.
        self.assertEqual(d["applied_scroll_ms"], 0)
        # 177 scroll vertical : pistes triées A1,V1,V2.
        d = self.sync(action="timeline_scroll_vertical",
                      first_track_index=2,
                      viewport_tracks=2)["detail"]
        self.assertEqual(d["view"]["first_track"], "V2")
        self.assertEqual(d["visible_tracks"], ["V2"])
        d = self.sync(action="timeline_scroll_vertical",
                      first_track_index=99)["detail"]
        self.assertEqual(d["applied_first_track_index"], 2)
        self.assertTrue(d["clamped"])
        # 178 fit : 700 px pour 7 s -> 100 px/s, scroll remis à 0.
        self.sync(action="timeline_scroll_set", scroll_ms=1000)
        d = self.sync(action="timeline_fit",
                      viewport_width_px=700)["detail"]
        self.assertEqual(d["view"]["zoom_px_per_sec"], 100)
        self.assertEqual(d["view"]["scroll_ms"], 0)
        self.assertEqual(d["view"]["first_track_index"], 0)
        self.assertTrue(d["fits"])
        view = self.timeline()["view"]
        self.assertEqual(view["zoom_px_per_sec"], 100)
        self.assertEqual(view["scroll_ms"], 0)
        print("174-178 vue relue", view)

    # 179 + 180 ------------------------------------------------------
    def test_179_180_miniatures_et_waveform(self):
        d = self.sync(action="timeline_thumbnails",
                      enabled=True)["detail"]
        items = {i["clip_id"]: i for i in d["items"]}
        self.assertEqual(sorted(items),
                         ["clip_aaaa", "clip_bbbb", "clip_dddd"])
        self.assertEqual(d["skipped"][0]["clip_id"], "clip_cccc")
        for item in items.values():
            path = self.bundle / item["file"]
            raw = path.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),
                             item["sha256"])
            self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", raw[16:24])
            self.assertEqual((width, height),
                             (item["width"], item["height"]))
            self.assertEqual(width, 160)
        view = self.timeline()["view"]
        self.assertTrue(view["thumbnails"]["enabled"])
        self.assertEqual(len(view["thumbnails"]["items"]), 3)
        d = self.sync(action="timeline_thumbnails",
                      enabled=False)["detail"]
        self.assertFalse(d["enabled"])
        self.assertFalse(
            self.timeline()["view"]["thumbnails"]["enabled"])
        print("179 miniatures", [(i["clip_id"], i["width"],
                                  i["height"], i["at_ms"])
                                 for i in items.values()])

        # 180 : peaks mesurés à l'import, bip cam0 à 1000/4000 ms
        # -> bucket max autour de 10 sur 40.
        wave = self.call("yourcut.audio_waveform", {
            "project_id": self.pid, "asset_id": "asset_cam0",
            "buckets": 40})
        self.assertNotIn("error", wave, wave)
        peaks = wave["peaks"]
        self.assertEqual(len(peaks), 40)
        argmax = max(range(40), key=lambda i: peaks[i])
        print("180 waveform argmax", argmax, "max", peaks[argmax])
        self.assertIn(argmax, (9, 10, 11))
        self.assertGreater(peaks[argmax], 0.03)
        self.assertLess(peaks[0], peaks[argmax] / 4)


if __name__ == "__main__":
    unittest.main()
