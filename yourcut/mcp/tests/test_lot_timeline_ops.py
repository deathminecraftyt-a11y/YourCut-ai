"""Lot timeline ops (2026-12-27) — appel MCP réel.

126 magnétique, 150 snap, 152 verrouillage, 153 désactivation,
154 masquage, 155 liaison, 156 déliaison, 157 synchronisation
audio-vidéo, 168 marqueurs colorés, 169 commentaires,
170 chapitre, 171 synchronisation, 172 in/out, 173 navigation
image par image (tête), 187 sélection multiple, 196 lecture
inversée (preuve pixel), 197 boucle, 199 répétition
(clip.duplicate adjacent). Aucun nouvel outil : extension de
yourcut.timeline_apply_operations, relu via timeline_get,
rendu RenderEngine (pistes exclues + reverse).
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class _Ctx:
    job_id = "job_lot_timeline"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _clip(cid, track, start_ms, dur_ms=1000):
    return {"id": cid, "track": track, "asset": "asset_1",
            "start_ticks": start_ms * TICKS_MS,
            "source_in_ticks": 0,
            "duration_ticks": dur_ms * TICKS_MS,
            "speed": 1, "effects": [], "gain_db": 0}


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    # 1 s rouge puis 1 s bleue : la lecture inversée se prouve
    # au pixel (première image bleue au lieu de rouge).
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", "color=c=red:s=160x160:r=10:d=1",
         "-f", "lavfi", "-i", "color=c=blue:s=160x160:r=10:d=1",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
         "-map", "[v]", "-map", "2:a",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "LotTimeline",
        "revision": 1,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           _clip("c1", "V1", 0, 2000),
                           _clip("c2", "V1", 4000),
                           _clip("c3", "V2", 0),
                           _clip("a1", "A1", 4000)]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotTimelineOpsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-lottl-")
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.revision = 1
        self.counter = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def apply_ops(self, ops, expect_error=False):
        self.counter += 1
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "operations": ops,
            "summary_fr": f"Lot timeline {self.counter}"})
        if expect_error:
            self.assertTrue(err, preview)
            return preview
        self.assertFalse(err, preview)
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call("yourcut.timeline_apply_operations", {
            "project_id": "yc_demo", "operations": ops,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": self.revision,
            "idempotency_key": f"lot-tl-{self.counter}"})
        self.assertFalse(err, done)
        self.revision += 1
        return done

    def timeline(self):
        got, err = self.call("yourcut.timeline_get",
                             {"project_id": "yc_demo"})
        self.assertFalse(err, got)
        return got

    def starts(self):
        return {c["id"]: c["start_ticks"] // TICKS_MS
                for c in self.timeline()["clips"]}

    def test_timeline_ops_appel_mcp_reel(self):
        # 199 répétition : duplicate adjacent par défaut (c1
        # 0-2000 -> copie à 2000), puis close_gaps referme le
        # trou avant c2 (4000 -> 3000).
        self.apply_ops([
            {"op": "clip.duplicate", "params": {
                "clip_id": "c1", "new_clip_id": "c1dup",
                "duration_ms": 0}}], expect_error=True)
        self.apply_ops([
            {"op": "effect.add", "params": {
                "effect_id": "fx1", "clip_id": "c2",
                "effect_kind": "blur", "intensity": 0.5}},
            {"op": "clip.duplicate", "params": {
                "clip_id": "c2", "new_clip_id": "c2dup",
                "start_ms": 6000}},
            {"op": "clip.remove", "params": {"clip_id": "c2dup"}},
            {"op": "clip.duplicate", "params": {
                "clip_id": "c1", "new_clip_id": "c1dup",
                "start_ms": 2000, "track_id": "V1"}},
            {"op": "timeline.close_gaps",
             "params": {"track_id": "V1"}}])
        # c1dup durée copiée 2000 (2000-4000), c2 déjà adjacent.
        self.assertEqual(self.starts()["c1dup"], 2000)
        # Raccourcir la copie puis close_gaps : c2 4000 -> 3000.
        self.apply_ops([
            {"op": "clip.trim", "params": {
                "clip_id": "c1dup", "duration_ms": 1000}},
            {"op": "timeline.close_gaps",
             "params": {"track_id": "V1"}}])
        self.assertEqual(self.starts()["c2"], 3000)

        # 126 magnétique + 150 snap : déplacer c2 à 3150 aimante
        # à 3000 (fin de c1dup) ; snap explicite ensuite.
        self.apply_ops([
            {"op": "timeline.set_magnetic", "params": {
                "enabled": True, "threshold_ms": 300}},
            {"op": "clip.move", "params": {
                "clip_id": "c2", "track_id": "V1",
                "start_ms": 3150}}])
        self.assertEqual(self.starts()["c2"], 3000)
        self.apply_ops([
            {"op": "timeline.set_magnetic",
             "params": {"enabled": False}},
            {"op": "clip.move", "params": {
                "clip_id": "c2", "track_id": "V1",
                "start_ms": 3300}},
            {"op": "clip.snap", "params": {
                "clip_id": "c2", "threshold_ms": 500}}])
        self.assertEqual(self.starts()["c2"], 3000)
        # Snap sans cible dans le seuil = refus, bornes refusées.
        self.apply_ops([{"op": "clip.snap", "params": {
            "clip_id": "c2", "threshold_ms": 10}}],
            expect_error=True)
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        for bad in (0, 5001):
            with self.assertRaises(OperationValidationError):
                Operation("clip.snap", {"clip_id": "c2",
                                        "threshold_ms": bad})

        # 168-172 marqueurs colorés/commentaire/chapitre/sync,
        # in/out ; 173 tête image par image ; 197 boucle.
        self.apply_ops([
            {"op": "marker.set", "params": {
                "marker_id": "m_chap", "at_ms": 0, "color": "red",
                "kind": "chapter", "comment": "Intro"}},
            {"op": "marker.set", "params": {
                "marker_id": "m_sync", "at_ms": 3000,
                "color": "blue", "kind": "sync"}},
            {"op": "timeline.set_in_out", "params": {
                "in_ms": 0, "out_ms": 3000}},
            {"op": "timeline.set_loop", "params": {
                "enabled": True}},
            {"op": "timeline.set_playhead",
             "params": {"at_ms": 2900}},
            {"op": "timeline.step_playhead",
             "params": {"delta_ms": 200}}])
        tl = self.timeline()
        markers = {m["id"]: m for m in tl["markers"]}
        self.assertEqual(markers["m_chap"]["kind"], "chapter")
        self.assertEqual(markers["m_chap"]["comment"], "Intro")
        self.assertEqual(markers["m_sync"]["color"], "blue")
        settings = tl["timeline_settings"]
        self.assertEqual(settings["in_ticks"], 0)
        self.assertEqual(settings["out_ticks"], 3000 * TICKS_MS)
        # Boucle 0-3000 : 2900 + 200 reboucle à 100.
        self.assertEqual(settings["playhead_ticks"],
                         100 * TICKS_MS)
        self.apply_ops([{"op": "timeline.set_in_out", "params": {
            "in_ms": 3000, "out_ms": 3000}}], expect_error=True)
        with self.assertRaises(OperationValidationError):
            Operation("marker.set", {"marker_id": "m", "at_ms": 0,
                                     "color": "pink"})

        # 157 synchronisation AV + 155 liaison : a1 aligné sur
        # c2 (3000) et lié ; déplacer c2 déplace a1.
        self.apply_ops([{"op": "clip.synchronize", "params": {
            "clip_id": "a1", "reference_clip_id": "c2"}}])
        self.assertEqual(self.starts()["a1"], 3000)
        self.apply_ops([{"op": "clip.move", "params": {
            "clip_id": "c2", "track_id": "V1", "start_ms": 3500}}])
        starts = self.starts()
        self.assertEqual((starts["c2"], starts["a1"]), (3500, 3500))
        # 156 déliaison : c2 repart seul.
        self.apply_ops([
            {"op": "clip.unlink", "params": {"clip_id": "c2"}},
            {"op": "clip.move", "params": {
                "clip_id": "c2", "track_id": "V1",
                "start_ms": 3000}}])
        starts = self.starts()
        self.assertEqual((starts["c2"], starts["a1"]), (3000, 3500))

        # 187 sélection multiple + déplacement groupé.
        self.apply_ops([
            {"op": "clip.move", "params": {
                "clip_id": "c2", "track_id": "V1",
                "start_ms": 4000}},
            {"op": "timeline.select", "params": {
                "clip_id": "c1", "selected": True}},
            {"op": "timeline.select", "params": {
                "clip_id": "c1dup", "selected": True}},
            {"op": "timeline.move_selected",
             "params": {"delta_ms": 500}}])
        tl = self.timeline()
        self.assertEqual(tl["selected_clip_ids"], ["c1", "c1dup"])
        starts = self.starts()
        self.assertEqual((starts["c1"], starts["c1dup"]),
                         (500, 2500))

        # 152 verrouillage : mutation refusée, déverrouillage OK.
        self.apply_ops([{"op": "track.set_state", "params": {
            "track_id": "V1", "locked": True}}])
        self.apply_ops([{"op": "clip.move", "params": {
            "clip_id": "c1", "track_id": "V1", "start_ms": 0}}],
            expect_error=True)
        self.apply_ops([{"op": "track.set_state", "params": {
            "track_id": "V1", "locked": False}}])

        # 153/154/196 : A1 désactivée, V2 masquée, c1 inversé.
        self.apply_ops([
            {"op": "track.set_state", "params": {
                "track_id": "A1", "enabled": False}},
            {"op": "track.set_state", "params": {
                "track_id": "V2", "hidden": True}},
            {"op": "clip.set_reverse", "params": {
                "clip_id": "c1", "reversed": True}}])
        tl = self.timeline()
        states = {t["id"]: t for t in tl["tracks_state"]}
        self.assertFalse(states["A1"]["enabled"])
        self.assertTrue(states["V2"]["hidden"])
        self.srv.close()

        # Rendu réel : c3 (V2 masquée, chevauchante) exclue —
        # sans exclusion le rendu refuserait le chevauchement ;
        # c1 inversé : à 0,7 s (c1 commence à 0,5 s) l'image
        # est bleue (fin de source) et non rouge.
        from yourcut.mcp.jobs_render import RenderEngine
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        result = RenderEngine(self.root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10,
            "fps_den": 1, "include_before_after": False,
            "expected_revision": doc["revision"]})
        out = self.bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        frame = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", "0.7", "-i", str(out),
             "-frames:v", "1", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        r, g, b = frame[0], frame[1], frame[2]
        self.assertGreater(b, 150, (r, g, b))
        self.assertLess(r, 80, (r, g, b))
        print("Lot timeline : rendu", result["artifact"],
              "pixel inversé", (r, g, b))


if __name__ == "__main__":
    unittest.main()
