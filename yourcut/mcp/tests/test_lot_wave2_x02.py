"""Lot wave2-x02 (2026-12-27) — appel MCP réel, preuves mesurées.

122 piste d'effets / 123 piste de réglage / 124 piste de masques /
125 piste de composition : opérations typées du catalogue core,
consommées au rendu (effet injecté sur les clips recouverts dans
la plage, clip découpé aux bornes), preuves au pixel.
129 timeline imbriquée (aplatir) / 130 séquences imbriquées
(anti-cycle) / 131 séquences multiples / 132 résolutions
différentes / 133 fréquences différentes : séquences du projet
relues via timeline_get, rendues via render timeline_id (réglages
de la séquence mesurés par ffprobe). 134 glisser-déposer :
timeline.drop_place (snap grille + anti-chevauchement).
Aucun nouvel outil MCP (registre gelé 167) : plan_preview +
timeline_apply_operations + timeline_get + rendu réel.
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
    job_id = "job_wave2_x02"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _asset(bundle, asset_id, color):
    rel = f"media/{asset_id}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"color=c={color}:s=160x90:r=10:d=3",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=3",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(bundle / rel)],
        check=True, capture_output=True)
    return {"id": asset_id, "kind": "video", "name": asset_id,
            "sha256": hashlib.sha256(
                (bundle / rel).read_bytes()).hexdigest(),
            "paths": [rel]}


def _clip(cid, track, asset, start_ms, dur_ms):
    return {"id": cid, "track": track, "asset": asset,
            "start_ticks": start_ms * TICKS_MS,
            "source_in_ticks": 0,
            "duration_ticks": dur_ms * TICKS_MS,
            "speed": 1, "effects": [], "gain_db": 0}


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets = [_asset(bundle, "asset_darkred", "0x800000"),
              _asset(bundle, "asset_blue", "blue")]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2X02",
        "revision": 1,
        "settings": {"width": 160, "height": 90,
                     "fps": {"num": 25, "den": 1}},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq_main", "clips": [
                           _clip("c1", "V1", "asset_darkred",
                                 0, 2000)]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2X02Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-x02-")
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
            "summary_fr": f"wave2-x02 {self.counter}"})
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
            "idempotency_key": f"x02-{self.counter}"})
        self.assertFalse(err, done)
        self.revision += 1
        return done

    def timeline(self, timeline_id=None):
        args = {"project_id": "yc_demo"}
        if timeline_id:
            args["timeline_id"] = timeline_id
        got, err = self.call("yourcut.timeline_get", args)
        self.assertFalse(err, got)
        return got

    def render(self, timeline_id=None, width=160, height=90):
        self.srv.close()
        from yourcut.mcp.jobs_render import RenderEngine
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        params = {"project_id": "yc_demo",
                  "preset_id": "yourcut-apercu-rapide",
                  "include_before_after": False,
                  "expected_revision": doc["revision"]}
        if timeline_id:
            params["timeline_id"] = timeline_id
        else:
            params.update({"width": width, "height": height,
                           "fps_num": 10, "fps_den": 1})
        result = RenderEngine(self.root).render(_Ctx(), params)
        return self.bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")

    @staticmethod
    def pixel(path, at_s, x=0, y=0):
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,r_frame_rate",
             "-of", "json", str(path)],
            check=True, capture_output=True, text=True)
        stream = json.loads(probe.stdout)["streams"][0]
        w, h = stream["width"], stream["height"]
        frame = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i",
             str(path), "-frames:v", "1", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        i = (y * w + x) * 3
        return (frame[i], frame[i + 1], frame[i + 2]), stream

    def test_122_123_pistes_effets_reglage_rendues(self):
        # 122 : piste d'effets saturation 0 sur 0-1000 ms de V1.
        # 123 : piste de réglage luminosité max sur 1000-2000 ms.
        self.apply_ops([
            {"op": "effect_track.add", "params": {
                "track_id": "FX1", "effect_kind": "saturation",
                "intensity": 0.0, "start_ms": 0,
                "duration_ms": 1000, "target_track_id": "V1"}},
            {"op": "adjustment_track.add", "params": {
                "track_id": "ADJ1",
                "effect_kind": "brightness_contrast",
                "intensity": 1.0, "start_ms": 1000,
                "duration_ms": 1000, "target_track_id": "V1"}}])
        states = {t["id"]: t
                  for t in self.timeline()["tracks_state"]}
        self.assertEqual(states["FX1"]["kind"], "effect")
        self.assertEqual(states["ADJ1"]["kind"], "adjustment")
        # Réglage : kind non-réglage refusé.
        self.apply_ops([{"op": "adjustment_track.add", "params": {
            "track_id": "ADJ2", "effect_kind": "blur",
            "intensity": 0.5, "start_ms": 0, "duration_ms": 500}}],
            expect_error=True)
        out = self.render()
        gray, _ = self.pixel(out, 0.5, 80, 45)
        self.assertLess(abs(gray[0] - gray[1]), 12, gray)
        self.assertLess(abs(gray[0] - gray[2]), 12, gray)
        bright, _ = self.pixel(out, 1.5, 80, 45)
        # Rouge sombre 0x80 éclairci par le réglage.
        self.assertGreater(bright[0], 170, bright)
        print("122 gris", gray, "123 éclairci", bright)

    def test_124_125_pistes_masques_composition_rendues(self):
        # 125 : composition = opacité 0,5 de V2 (bleu) sur V1.
        self.apply_ops([
            {"op": "clip.add", "params": {
                "clip_id": "c2", "track_id": "V2",
                "asset_id": "asset_blue", "start_ms": 0,
                "duration_ms": 2000}},
            {"op": "composition_track.set", "params": {
                "track_id": "COMP1", "target_track_id": "V2",
                "start_ms": 0, "duration_ms": 2000,
                "opacity": 0.5}}])
        states = {t["id"]: t
                  for t in self.timeline()["tracks_state"]}
        self.assertEqual(states["COMP1"]["kind"], "composition")
        out = self.render()
        mix, _ = self.pixel(out, 0.5, 80, 45)
        self.assertGreater(mix[0], 40, mix)   # rouge dessous visible
        self.assertGreater(mix[2], 80, mix)   # bleu dessus à moitié
        print("125 composition", mix)

    def test_124_piste_masque_rendue(self):
        self.apply_ops([{"op": "mask_track.set", "params": {
            "track_id": "MASK1", "target_track_id": "V1",
            "start_ms": 0, "duration_ms": 2000,
            "shape": "circle", "radius": 0.25,
            "strength": 1.0}}])
        states = {t["id"]: t
                  for t in self.timeline()["tracks_state"]}
        self.assertEqual(states["MASK1"]["kind"], "mask")
        out = self.render()
        corner, _ = self.pixel(out, 0.5, 2, 2)
        center, _ = self.pixel(out, 0.5, 80, 45)
        self.assertLess(max(corner), 25, corner)
        self.assertGreater(center[0], 90, center)
        print("124 masque coin", corner, "centre", center)

    def test_129_a_134_sequences_et_drop(self):
        # 133/132/131 : deux séquences, résolutions et fps
        # différents, listées et relues.
        self.apply_ops([
            {"op": "sequence.create", "params": {
                "sequence_id": "seq_vert", "width": 90,
                "height": 160, "fps_num": 30000,
                "fps_den": 1001}},
            {"op": "sequence.create", "params": {
                "sequence_id": "seq_blue", "width": 160,
                "height": 90, "fps_num": 25, "fps_den": 1}},
            {"op": "sequence.add_clip", "params": {
                "sequence_id": "seq_vert", "clip_id": "sv1",
                "asset_id": "asset_blue", "track_id": "V1",
                "start_ms": 0, "duration_ms": 1000}},
            {"op": "sequence.add_clip", "params": {
                "sequence_id": "seq_blue", "clip_id": "sb1",
                "asset_id": "asset_blue", "track_id": "V1",
                "start_ms": 0, "duration_ms": 1000}}])
        seqs = {s["id"]: s for s in self.timeline()["sequences"]}
        self.assertEqual(set(seqs), {"seq_vert", "seq_blue"})
        self.assertEqual((seqs["seq_vert"]["width"],
                          seqs["seq_vert"]["height"]), (90, 160))
        self.assertEqual((seqs["seq_vert"]["fps_num"],
                          seqs["seq_vert"]["fps_den"]),
                         (30000, 1001))
        vert_tl = self.timeline("seq_vert")
        self.assertEqual(len(vert_tl["clips"]), 1)
        # 132 : changer la résolution d'une séquence, relu.
        self.apply_ops([{"op": "sequence.set_settings", "params": {
            "sequence_id": "seq_blue", "width": 320,
            "height": 180}}])
        seqs = {s["id"]: s for s in self.timeline()["sequences"]}
        self.assertEqual(seqs["seq_blue"]["width"], 320)
        self.apply_ops([{"op": "sequence.set_settings", "params": {
            "sequence_id": "seq_blue", "width": 160,
            "height": 90}}])
        # 130 : imbriquer seq_blue à 2000 ms ; cycle refusé.
        self.apply_ops([{"op": "sequence.nest", "params": {
            "clip_id": "nest1", "sequence_id": "seq_blue",
            "track_id": "V1", "start_ms": 2000,
            "duration_ms": 1000}}])
        clips = {c["id"]: c for c in self.timeline()["clips"]}
        self.assertEqual(clips["nest1"]["nested_sequence_id"],
                         "seq_blue")
        self.apply_ops([
            {"op": "sequence.create", "params": {
                "sequence_id": "seq_a", "width": 160,
                "height": 90, "fps_num": 25, "fps_den": 1}},
            {"op": "sequence.create", "params": {
                "sequence_id": "seq_b", "width": 160,
                "height": 90, "fps_num": 25, "fps_den": 1}},
            {"op": "sequence.add_clip", "params": {
                "sequence_id": "seq_a", "clip_id": "sa1",
                "nested_sequence_id": "seq_b", "track_id": "V1",
                "start_ms": 0, "duration_ms": 1000}},
            {"op": "sequence.add_clip", "params": {
                "sequence_id": "seq_b", "clip_id": "sbx",
                "nested_sequence_id": "seq_a", "track_id": "V1",
                "start_ms": 0, "duration_ms": 1000}}],
            expect_error=True)
        # 134 : drop avec snap grille 500 (3130 -> 3000),
        # chevauchement refusé.
        self.apply_ops([{"op": "timeline.drop_place", "params": {
            "clip_id": "drop1", "asset_id": "asset_blue",
            "track_id": "V1", "start_ms": 3130,
            "duration_ms": 1000, "snap_ms": 500}}])
        clips = {c["id"]: c for c in self.timeline()["clips"]}
        self.assertEqual(clips["drop1"]["start_ticks"],
                         3000 * TICKS_MS)
        self.apply_ops([{"op": "timeline.drop_place", "params": {
            "clip_id": "drop2", "asset_id": "asset_blue",
            "track_id": "V1", "start_ms": 3200,
            "duration_ms": 1000}}], expect_error=True)
        # Rendu principal : imbriqué bleu à 2,5 s mesuré.
        out = self.render()
        blue, _ = self.pixel(out, 2.5, 80, 45)
        self.assertGreater(blue[2], 150, blue)
        self.assertLess(blue[0], 80, blue)
        print("130 imbriqué rendu", blue)

    def test_129_aplatir_et_132_133_rendu_sequence(self):
        self.apply_ops([
            {"op": "sequence.create", "params": {
                "sequence_id": "seq_vert", "width": 90,
                "height": 160, "fps_num": 30000,
                "fps_den": 1001}},
            {"op": "sequence.add_clip", "params": {
                "sequence_id": "seq_vert", "clip_id": "sv1",
                "asset_id": "asset_blue", "track_id": "V1",
                "start_ms": 0, "duration_ms": 1000}},
            {"op": "sequence.nest", "params": {
                "clip_id": "nest1", "sequence_id": "seq_vert",
                "track_id": "V1", "start_ms": 2000,
                "duration_ms": 1000}}])
        # 129 : aplatir remplace le clip imbriqué par ses feuilles.
        self.apply_ops([{"op": "timeline.flatten_nested",
                         "params": {}}])
        clips = {c["id"]: c for c in self.timeline()["clips"]}
        self.assertNotIn("nest1", clips)
        leaves = [c for c in clips.values()
                  if c.get("asset") == "asset_blue"]
        self.assertEqual(len(leaves), 1, clips)
        self.assertEqual(leaves[0]["start_ticks"],
                         2000 * TICKS_MS)
        # 132/133 : rendu de la séquence verticale 90x160 à
        # 30000/1001 fps, mesuré par ffprobe.
        out = self.render(timeline_id="seq_vert")
        # Preset aperçu = échelle 0,5 : ratio vertical 90/160
        # conservé (44x80), fps exact ci-dessous.
        _px, stream = self.pixel(out, 0.5, 22, 40)
        self.assertGreater(stream["height"], stream["width"],
                           stream)
        self.assertAlmostEqual(
            stream["width"] / stream["height"], 90 / 160,
            delta=0.03)
        num, den = stream["r_frame_rate"].split("/")
        self.assertAlmostEqual(int(num) / int(den),
                               30000 / 1001, delta=0.01)
        print("132/133 séquence rendue", stream)


if __name__ == "__main__":
    unittest.main()
