"""Lot wave2 x04 (2026-12-27) — IDs matrice 223/224/225/226/227/
230/232/235/243, aucun nouvel outil (167 inchangé).

223 stabilisation : outil existant yourcut.effect_add kind
stabilize_advanced (vidstab) ; 224 rolling shutter, 225 distorsion
optique, 226 profil objectif générique, 227 defisheye et 232
repositionnement sujet : nouveaux kinds du même outil existant,
rendus par jobs_render (consommateur réel), mesurés avant/après ;
230 format carré : reframe_fill existant rendu 240x240 sondé ;
235 effets personnalisés : preset_save/preset_apply existants via
timeline_apply_operations, rendu mesuré. 243 flou de profondeur :
bloqué honnête (aucune carte de profondeur ingérable), non compté.
"""
import hashlib
import json
import shutil
import statistics
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
GRID = ("color=c=black:s=160x160:r=10:d=1,"
        "drawgrid=w=20:h=20:t=2:c=white")
SHAKE = ("color=c=0x404040:s=220x220:r=10:d=2,"
         "drawgrid=w=20:h=20:t=2:c=white@0.6,"
         "drawbox=x=90:y=90:w=40:h=40:color=white:t=fill,"
         "crop=160:160:x='30+18*sin(2*PI*t*1.5)'"
         ":y='30+12*cos(2*PI*t*1.5)'")
# Barre verticale inclinée par obturateur roulant synthétique :
# centre x = 80 + 24*(y/160 - 0,5), soit 68 en haut, 92 en bas.
SLANTED = ("color=c=black:s=160x160:r=10:d=1,format=yuv444p,"
           "geq=lum='if(lt(abs(X-(80+24*(Y/160-0.5))),6),255,0)'"
           ":cb=128:cr=128,format=yuv420p")
BOX_OFFCENTRE = ("color=c=black:s=160x160:r=10:d=1,"
                 "drawbox=x=20:y=60:w=40:h=40:color=white:t=fill")
WIDE = ("color=c=0x203040:s=320x180:r=10:d=1,"
        "drawbox=x=130:y=60:w=60:h=60:color=white:t=fill")


class _Ctx:
    job_id = "job_wave2_x04"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _bundle(root, source, width=160, height=160, clips=1, dur=1):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source,
         "-f", "lavfi", "-i",
         f"sine=frequency=440:sample_rate=48000:duration={dur}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    clip_rows = [{
        "id": f"clip_{i + 1}", "track": "V1", "asset": "asset_1",
        "start_ticks": i * dur * TICKS, "source_in_ticks": 0,
        "duration_ticks": dur * TICKS, "speed": 1, "effects": [],
        "gain_db": 0} for i in range(clips)]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2x04", "revision": 1,
        "settings": {"width": width, "height": height,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "name": "source",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clip_rows}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _frames(path, width, height):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", "format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True).stdout
    size = width * height
    return [raw[i * size:(i + 1) * size]
            for i in range(len(raw) // size)]


def _centre_diff(frame, ref, width=160):
    return sum(abs(frame[y * width + x] - ref[y * width + x])
               for y in range(30, 130)
               for x in range(30, 130)) / 10000


def _clean_grid_frame(root):
    path = Path(root) / "clean.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", GRID,
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True)
    return _frames(path, 160, 160)[0]


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2X04Test(unittest.TestCase):
    def _server(self, root):
        srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        return srv

    def _call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def _apply_ops(self, srv, ops, key, tool="yourcut.effect_add",
                   extra=None):
        preview, err = self._call(srv, "yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 1,
            "operations": ops, "summary_fr": f"wave2-x04 {key}"})
        self.assertFalse(err, preview)
        srv.approve_plan(preview["plan_id"],
                         expected_hash=preview["plan_hash"])
        args = {"project_id": "yc_demo", "operations": ops,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": 1, "idempotency_key": key}
        if extra:
            args.update(extra)
            args.pop("operations")
        done, err = self._call(srv, tool, args)
        self.assertFalse(err, done)
        return done

    def _effect(self, srv, kind, params, key, clip="clip_1"):
        ops = [{"op": "effect.add", "params": {
            "effect_id": f"fx_{key}", "clip_id": clip,
            "effect_kind": kind, "intensity": 0.75, **params}}]
        return self._apply_ops(srv, ops, key, extra={
            "effect_id": f"fx_{key}", "clip_id": clip,
            "effect_kind": kind, "intensity": 0.75, **params})

    def _render(self, root, bundle, width=160, height=160):
        from yourcut.mcp.jobs_render import RenderEngine
        doc = json.loads((bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": width, "height": height,
            "fps_num": 10, "fps_den": 1,
            "include_before_after": False,
            "expected_revision": doc["revision"]})
        path = bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        self.assertTrue(path.is_file() and path.stat().st_size > 0)
        return path, result

    def _run_effect(self, source, kind, params, key, **kw):
        """Bundle + appel MCP réel effect_add + rendu ; retourne
        (frames avant, frames après, résultat rendu)."""
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, source, **kw)
            before, _ = self._render(
                root, bundle, kw.get("width", 160),
                kw.get("height", 160))
            before_frames = _frames(before, kw.get("width", 160),
                                    kw.get("height", 160))
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, source, **kw)
            srv = self._server(root)
            self._effect(srv, kind, params, key)
            srv.close()
            after, result = self._render(
                root, bundle, kw.get("width", 160),
                kw.get("height", 160))
            after_frames = _frames(after, kw.get("width", 160),
                                   kw.get("height", 160))
        return before_frames, after_frames, result

    def test_223_stabilisation_mesuree(self):
        def centroid_sd(frames):
            xs, ys = [], []
            for frame in frames:
                pts = [(x, y) for y in range(160)
                       for x in range(160)
                       if frame[y * 160 + x] > 240]
                if pts:
                    xs.append(sum(p[0] for p in pts) / len(pts))
                    ys.append(sum(p[1] for p in pts) / len(pts))
            self.assertGreaterEqual(len(xs), 15)
            return statistics.pstdev(xs), statistics.pstdev(ys)
        before, after, result = self._run_effect(
            SHAKE, "stabilize_advanced",
            {"stabilize_smoothing": 15.0, "stabilize_shakiness": 8.0,
             "stabilize_accuracy": 15.0, "stabilize_zoom_pct": 0.0,
             "stabilize_crop_mode": "black"}, "223", dur=2)
        self.assertEqual(len(result["stabilization"]), 1)
        b, a = centroid_sd(before), centroid_sd(after)
        print("x04 223 centroïde sd avant/après:",
              tuple(round(v, 2) for v in b),
              tuple(round(v, 2) for v in a))
        self.assertLess(a[0], 0.75 * b[0])
        self.assertLess(a[1], 0.75 * b[1])

    def test_224_rolling_shutter_redresse(self):
        def slant(frame):
            def band_x(y0, y1):
                pts = [x for y in range(y0, y1) for x in range(160)
                       if frame[y * 160 + x] > 200]
                return sum(pts) / len(pts)
            return abs(band_x(130, 155) - band_x(5, 30))
        before, after, _ = self._run_effect(
            SLANTED, "rolling_shutter_repair",
            {"rs_skew_px": 24.0}, "224")
        b, a = slant(before[0]), slant(after[0])
        print(f"x04 224 inclinaison avant/après: {b:.1f} -> {a:.1f} px")
        self.assertGreater(b, 15)
        self.assertLess(a, 5)

    def test_225_226_227_optique_grille(self):
        cases = [
            ("225", GRID + ",lenscorrection=cx=0.5:cy=0.5:k1=-0.3:k2=0",
             "lens_distortion_correct",
             {"lens_k1": 0.3, "lens_k2": 0.0,
              "lens_cx": 0.5, "lens_cy": 0.5}),
            ("226", GRID + ",lenscorrection=cx=0.5:cy=0.5:k1=-0.3:k2=0",
             "lens_profile_correct",
             {"lens_profile": "wide_action",
              "lens_profile_strength": 1.0}),
            ("227", GRID + ",lenscorrection=cx=0.5:cy=0.5:k1=-0.45:k2=0",
             "lens_defisheye", {"fisheye_strength": 0.75}),
        ]
        with tempfile.TemporaryDirectory() as root:
            clean = _clean_grid_frame(root)
        for key, source, kind, params in cases:
            before, after, _ = self._run_effect(
                source, kind, params, key)
            b = _centre_diff(before[0], clean)
            a = _centre_diff(after[0], clean)
            print(f"x04 {key} {kind} diff grille centre "
                  f"avant/après: {b:.1f} -> {a:.1f}")
            self.assertLess(a, 0.7 * b, key)

    def test_230_format_carre(self):
        before, after, _ = self._run_effect(
            WIDE, "reframe_fill",
            {"reframe_mode": "blur_fill", "blur_sigma": 24.0,
             "focal_x": 0.5, "focal_y": 0.5}, "230",
            width=240, height=240)
        frame = after[0]
        self.assertEqual(len(frame), 240 * 240)
        white = sum(1 for v in frame if v > 200)
        print(f"x04 230 carré 240x240 pixels blancs: {white}")
        self.assertGreater(white, 500)

    def test_232_repositionnement_sujet(self):
        def centroid_x(frame):
            pts = [x for y in range(160) for x in range(160)
                   if frame[y * 160 + x] > 200]
            return sum(pts) / len(pts)
        before, after, _ = self._run_effect(
            BOX_OFFCENTRE, "subject_reposition",
            {"seed_x": 0.125, "seed_y": 0.375, "seed_w": 0.25,
             "seed_h": 0.25, "reposition_zoom": 1.6}, "232")
        b, a = centroid_x(before[0]), centroid_x(after[0])
        print(f"x04 232 centroïde x avant/après: {b:.1f} -> {a:.1f}")
        self.assertLess(b, 55)
        self.assertLess(abs(a - 80), 12)

    def test_235_effet_personnalise_preset(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, GRID, clips=2)
            srv = self._server(root)
            ops = [
                {"op": "effect.add", "params": {
                    "effect_id": "fx_custom", "clip_id": "clip_1",
                    "effect_kind": "blur", "intensity": 0.75,
                    "radius": 30.0}},
                {"op": "effect.preset_save", "params": {
                    "preset_id": "mon_flou_doux",
                    "effect_id": "fx_custom"}},
                {"op": "effect.remove", "params": {
                    "effect_id": "fx_custom"}},
                {"op": "effect.preset_apply", "params": {
                    "preset_id": "mon_flou_doux",
                    "effect_id": "fx_custom2", "clip_id": "clip_2"}},
            ]
            self._apply_ops(
                srv, ops, "235",
                tool="yourcut.timeline_apply_operations")
            srv.close()
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
            self.assertIn("mon_flou_doux",
                          json.dumps(doc, ensure_ascii=False))
            path, _ = self._render(root, bundle)
            frames = _frames(path, 160, 160)
            sharp = statistics.pstdev(frames[2])
            blurred = statistics.pstdev(frames[15])
            print(f"x04 235 écart-type net/flou preset: "
                  f"{sharp:.1f} -> {blurred:.1f}")
            self.assertLess(blurred, 0.6 * sharp)

    def test_bornes_et_catalogue(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError,
            validate_effect_params)
        bad = [
            ("rolling_shutter_repair", {"rs_skew_px": 200.0}),
            ("lens_distortion_correct", {"lens_k1": 2.0}),
            ("lens_profile_correct", {"lens_profile": "libre"}),
            ("lens_defisheye", {"fisheye_strength": 2.0}),
            ("subject_reposition", {"reposition_zoom": 9.0}),
        ]
        for kind, params in bad:
            with self.assertRaises(OperationValidationError,
                                   msg=(kind, params)):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": kind, "intensity": 0.5, **params})
        with self.assertRaises(ValueError):
            validate_effect_params(
                "color", {"rs_skew_px": 10.0})
        with tempfile.TemporaryDirectory() as root:
            srv = self._server(root)
            catalog, err = self._call(
                srv, "yourcut.effect_catalog", {})
            self.assertFalse(err, catalog)
            kinds = {e["id"] for e in catalog["entries"]}
            for kind in ("rolling_shutter_repair",
                         "lens_distortion_correct",
                         "lens_profile_correct", "lens_defisheye",
                         "subject_reposition", "stabilize_advanced",
                         "reframe_fill"):
                self.assertIn(kind, kinds)
            srv.close()
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.effect_add")
        enum = spec["inputSchema"]["properties"]["effect_kind"]["enum"]
        for kind in ("rolling_shutter_repair",
                     "lens_distortion_correct", "lens_profile_correct",
                     "lens_defisheye", "subject_reposition"):
            self.assertIn(kind, enum)
        for key in ("rs_skew_px", "lens_k1", "lens_profile",
                    "fisheye_strength", "reposition_zoom"):
            self.assertIn(key, spec["inputSchema"]["properties"])


if __name__ == "__main__":
    unittest.main()
