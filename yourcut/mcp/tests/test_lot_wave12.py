"""Lot 12 (2026-12-27) — texte/couleur/audio par appel MCP réel.

420 préréglages texte, 479 suivi de correction, 480 versions
d'étalonnage, 482 enregistrement vocal, 484 multipiste, 491 sync
A/V. Persistance dans le bundle + rendu mesuré en pixels.
Limite honnête : aucun micro sur cet appareil, source=microphone
refuse ; source=synthetic prouve le pipeline, étiqueté.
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


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    # Vidéo 2 s fond gris + bip audio à 0,5 s (référence sync).
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "color=c=0x606060:s=160x160:r=10:d=2",
         "-f", "lavfi", "-i",
         "sine=frequency=880:sample_rate=48000:duration=0.2",
         "-filter_complex",
         "[1:a]adelay=500|500,apad=whole_dur=2[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
         str(bundle / "media" / "clip1.mp4")],
        check=True, capture_output=True)
    # Audio séparé : même bip à 0,8 s => retard +300 ms attendu.
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "sine=frequency=880:sample_rate=48000:duration=0.2",
         "-af", "adelay=800|800,apad=whole_dur=2",
         str(bundle / "media" / "audio.wav")],
        check=True, capture_output=True)

    def sha(name):
        return hashlib.sha256(
            (bundle / "media" / name).read_bytes()).hexdigest()

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Lot12", "revision": 1,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [
            {"id": "asset_1", "kind": "video", "name": "intro",
             "sha256": sha("clip1.mp4"),
             "paths": ["media/clip1.mp4"]},
            {"id": "asset_2", "kind": "audio", "name": "bip",
             "sha256": sha("audio.wav"),
             "paths": ["media/audio.wav"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           {"id": "clip_1", "track": "V1",
                            "asset": "asset_1", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": 2 * TICKS, "speed": 1,
                            "effects": ["fx_1"], "gain_db": 0},
                           {"id": "clip_a", "track": "A1",
                            "asset": "asset_2",
                            "start_ticks": TICKS,
                            "source_in_ticks": 0,
                            "duration_ticks": 2 * TICKS, "speed": 1,
                            "effects": [], "gain_db": 0}]}],
        "effects": [{"id": "fx_1", "clip": "clip_1",
                     "effect": "color", "effect_kind": "color",
                     "intensity": 0.5,
                     "params": {"saturation_amount": 1.0},
                     "engine": "yourcut"}],
        "texts": [{"id": "txt_1", "track": "T1", "start_ticks": 0,
                   "end_ticks": TICKS, "text": "ROYAL",
                   "position": "lower_third",
                   "template": "lower-third-royal-glass",
                   "text_color": "yellow", "font_size_px": 42,
                   "font_weight": "bold"}],
        "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class _Ctx:
    job_id = "job_lot_wave12"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _frame(path, n):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", f"select='eq(n\\,{n})',format=rgb24",
         "-frames:v", "1", "-f", "rawvideo", "-"],
        check=True, capture_output=True)
    assert len(proc.stdout) == 160 * 160 * 3
    return proc.stdout


def _bright_centroid_x(frame):
    total = weighted = 0
    for y in range(40, 110):
        for x in range(160):
            if frame[(y * 160 + x) * 3] > 150:
                total += 1
                weighted += x
    return weighted / total if total else None


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave12Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-w12-")
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w12-{self._n}", **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def test_lot12_complet(self):
        # 420 : save depuis txt_1, list, apply sur nouveau titre.
        saved = self.write("yourcut.text_preset_save", {
            "action": "save", "preset_id": "preset_royal",
            "name": "Royal jaune", "text_id": "txt_1"})
        self.assertEqual(saved["preset"]["style"]["text_color"],
                         "yellow")
        listed = self.call("yourcut.text_preset_list",
                           {"project_id": "yc_demo"})
        self.assertEqual(listed["total"], 1)
        applied = self.write("yourcut.text_preset_save", {
            "action": "apply", "preset_id": "preset_royal",
            "text_id": "txt_2", "text": "SUITE", "track_id": "T2",
            "start_ms": 1000, "end_ms": 2000})
        self.assertTrue(applied["created"])
        self.assertEqual(applied["text"]["font_size_px"], 42)
        self.assertEqual(
            {t["id"] for t in self.doc()["texts"]},
            {"txt_1", "txt_2"})

        # 479 : correction suivie gauche -> droite.
        tracked = self.write("yourcut.color_correction_track", {
            "clip_id": "clip_1", "effect_id": "fx_1",
            "x_start": 0.25, "y_start": 0.5, "x_end": 0.75,
            "y_end": 0.5, "radius": 0.3, "strength": 1.0,
            "start_ms": 1000, "end_ms": 2000})
        self.assertEqual(
            tracked["track"]["params"]
            ["track_correction_x_end"], 0.75)

        # 480 : version, modification, restauration exacte.
        version = self.write("yourcut.color_grade_versions", {
            "action": "create", "clip_id": "clip_1",
            "version_id": "grade_v1", "label": "Suivi fort"})
        self.assertEqual(version["effects_count"], 1)
        self.write("yourcut.color_correction_track", {
            "clip_id": "clip_1", "effect_id": "fx_1",
            "x_start": 0.5, "y_start": 0.5, "x_end": 0.5,
            "y_end": 0.5, "radius": 0.3, "strength": 0.1,
            "start_ms": 1000, "end_ms": 2000})
        versions = self.call("yourcut.color_grade_version_list",
                             {"project_id": "yc_demo",
                              "clip_id": "clip_1"})
        self.assertEqual(versions["total"], 1)
        restored = self.write("yourcut.color_grade_versions", {
            "action": "restore", "clip_id": "clip_1",
            "version_id": "grade_v1"})
        self.assertEqual(restored["sha256"], version["version"]["sha256"])
        fx = self.doc()["effects"][0]
        self.assertEqual(
            fx["params"]["track_correction_strength"], 1.0)
        self.assertEqual(
            fx["params"]["track_correction_x_start"], 0.25)

        # 482 : micro absent = refus honnête ; synthétique = prise.
        if not Path("/dev/snd").is_dir():
            refused = self.call("yourcut.audio_voice_record", {
                "project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": "w12-mic",
                "source": "microphone", "duration_ms": 1000})
            self.assertEqual(refused["error"]["code"],
                             "microphone_unavailable", refused)
        voice = self.write("yourcut.audio_voice_record", {
            "source": "synthetic", "duration_ms": 1000,
            "at_ms": 0, "track_id": "A2", "frequency_hz": 140})
        rec = voice["recording"]
        self.assertTrue(rec["synthetic"])
        self.assertIsNotNone(rec["peak_dbfs"])
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == rec["asset_id"])
        self.assertTrue((self.bundle / asset["paths"][0]).is_file())

        # 484 : multipiste simultané, dérive 0.
        multi = self.write("yourcut.audio_multitrack_record", {
            "source": "synthetic", "duration_ms": 800, "at_ms": 0,
            "tracks": [{"track_id": "A3", "frequency_hz": 220},
                       {"track_id": "A4", "frequency_hz": 440}]})
        self.assertEqual(len(multi["recording"]["takes"]), 2)
        self.assertEqual(multi["recording"]["drift_ms"], 0)

        # 491 : offset mesuré ~+300 ms, compensation du clip.
        sync = self.write("yourcut.audio_video_sync", {
            "video_asset_id": "asset_1", "audio_asset_id": "asset_2",
            "audio_clip_id": "clip_a", "apply": True,
            "max_offset_ms": 2000})
        offset = sync["sync"]["offset_ms"]
        print("Lot12 sync offset_ms:", offset,
              "correlation:", sync["sync"]["correlation"])
        self.assertAlmostEqual(offset, 300, delta=40)
        clip_a = next(c for c in self.doc()["timelines"][0]["clips"]
                      if c["id"] == "clip_a")
        start_ms = clip_a["start_ticks"] * 1000 // TICKS
        self.assertAlmostEqual(start_ms, 1000 - offset, delta=1)

        # Rendu réel : le point éclairci suit la trajectoire.
        from yourcut.mcp.jobs_render import RenderEngine
        result = RenderEngine(self.root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10,
            "fps_den": 1, "include_before_after": False,
            "expected_revision": self.doc()["revision"]})
        rendered = self.bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        early = _bright_centroid_x(_frame(rendered, 2))
        late = _bright_centroid_x(_frame(rendered, 17))
        print("Lot12 centroïdes x tôt/tard:", early, late)
        self.assertIsNotNone(early)
        self.assertIsNotNone(late)
        self.assertGreater(late - early, 30)


if __name__ == "__main__":
    unittest.main()
