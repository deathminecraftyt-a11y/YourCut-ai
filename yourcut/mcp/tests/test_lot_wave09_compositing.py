"""Lot wave09 compositing (2026-12-27) — IDs 319,320,321,322,
323,328,329,333,334 prouvés par appel MCP réel + rendu +
mesure pixel.

Chemin complet à chaque scénario : plan_preview -> approbation
-> yourcut.timeline_apply_operations / effect_add (MCP) ->
RenderEngine -> frame mesurée.
319 matte_person (clé chroma personne sur fond vert),
320 matte_object (objet sur fond magenta),
321 compositing multicouche + 328 par calques (V2 semi-
transparent + V3 PiP, ordre respecté),
322 précomposition (groupe aplati, group_opacity sur le
résultat aplati — pixel distinct du séquentiel),
323 compositions imbriquées (groupe dans groupe),
329 fusion layer_blend screen,
333 element_3d cube en rotation incrusté + ombre,
334 camera_track marqueur épinglé suivant le mouvement.
Limites honnêtes : détourage = fond uniforme, pas de SAM ;
3D = procédural, pas de glTF ; caméra = translation NCC,
pas de solve 3D.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W = H = 160


class _Ctx:
    job_id = "job_wave09"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _asset(bundle, name, source):
    path = bundle / "media" / f"{name}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         source, "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(path)], check=True, capture_output=True)
    return {"id": f"asset_{name}", "kind": "video", "name": name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "paths": [f"media/{name}.mp4"]}


def _bundle(root, sources):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets = [_asset(bundle, name, src)
              for name, src in sources.items()]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave09", "revision": 1,
        "settings": {"width": W, "height": H,
                     "fps": {"num": 10, "den": 1}},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_bg", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": TICKS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _solid(color):
    return f"color=c={color}:s={W}x{H}:r=10:d=1"


def _frame(path, n=5):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", f"select='eq(n\\,{n})',format=rgb24",
         "-frames:v", "1", "-f", "rawvideo", "-"],
        check=True, capture_output=True)
    assert len(proc.stdout) == W * H * 3, len(proc.stdout)
    return proc.stdout


def _pixel(frame, x, y):
    i = (y * W + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


def _render(root, bundle):
    from yourcut.mcp.jobs_render import RenderEngine
    doc = json.loads((bundle / "yourcut.json").read_text(
        encoding="utf-8"))
    result = RenderEngine(root).render(_Ctx(), {
        "project_id": "yc_demo",
        "preset_id": "yourcut-apercu-rapide",
        "width": W, "height": H, "fps_num": 10, "fps_den": 1,
        "include_before_after": False,
        "expected_revision": doc["revision"]})
    path = bundle / "exports" / (
        result["artifact"]["render_id"] + ".mp4")
    return path, result


def _clip(clip_id, track, asset, **extra):
    params = {"clip_id": clip_id, "track_id": track,
              "asset_id": asset, "start_ms": 0,
              "duration_ms": 1000}
    params.update(extra)
    return {"op": "clip.add", "params": params}


def _effect(effect_id, clip_id, kind, intensity=0.5, **params):
    return {"op": "effect.add", "params": {
        "effect_id": effect_id, "clip_id": clip_id,
        "effect_kind": kind, "intensity": intensity, **params}}


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave09CompositingTest(unittest.TestCase):
    def _call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": name,
                                   "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def _apply(self, root, ops, summary):
        """Appel MCP réel : preview + approbation + écriture."""
        srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        preview, err = self._call(srv, "yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 1,
            "operations": ops, "summary_fr": summary})
        self.assertFalse(err, preview)
        srv.approve_plan(preview["plan_id"],
                         expected_hash=preview["plan_hash"])
        done, err = self._call(
            srv, "yourcut.timeline_apply_operations", {
                "project_id": "yc_demo", "operations": ops,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": 1,
                "idempotency_key": f"wave09-{summary}"})
        self.assertFalse(err, done)
        srv.close()
        return done

    def test_321_328_multicouche_calques(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {
                "bg": _solid("blue"), "red": _solid("red"),
                "green": _solid("0x00C000")})
            self._apply(root, [
                _clip("clip_2", "V2", "asset_red"),
                _effect("fx_op", "clip_2", "opacity",
                        opacity_amount=0.5),
                _clip("clip_3", "V3", "asset_green"),
                _effect("fx_pip", "clip_3", "scale_position",
                        scale_factor=0.5, pos_x=0.0, pos_y=0.0),
            ], "321-328")
            path, result = _render(root, bundle)
            frame = _frame(path)
            corner = _pixel(frame, 8, 8)   # rouge 50 % sur bleu
            center = _pixel(frame, 80, 80)  # PiP vert V3 dessus
            print("321/328 coin", corner, "centre", center)
            self.assertTrue(90 < corner[0] < 170, corner)
            self.assertTrue(90 < corner[2] < 170, corner)
            self.assertLess(corner[1], 60, corner)
            self.assertGreater(center[1], 120, center)
            self.assertLess(center[0], 80, center)
            self.assertEqual(
                len(result["compositing"]["layers"]), 2)

    def test_329_fusion_screen(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {
                "bg": _solid("0x640000"),
                "green": _solid("0x006400")})
            self._apply(root, [
                _clip("clip_2", "V2", "asset_green"),
                _effect("fx_blend", "clip_2", "layer_blend",
                        blend_mode="screen", blend_opacity=1.0),
            ], "329")
            frame = _frame(_render(root, bundle)[0])
            px = _pixel(frame, 80, 80)
            print("329 screen", px)
            # Screen (100,0,0)x(0,100,0) = (100,100,0) ;
            # overlay normal donnerait (0,100,0).
            self.assertGreater(px[0], 65, px)
            self.assertGreater(px[1], 65, px)
            self.assertLess(px[2], 45, px)

    def test_322_precomposition_aplatie(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {
                "bg": _solid("blue"), "white": _solid("white")})
            self._apply(root, [
                _clip("clip_2", "V2", "asset_white",
                      precomp_id="g1"),
                _effect("fx_o2", "clip_2", "opacity",
                        opacity_amount=0.5),
                _effect("fx_pre", "clip_2", "precompose",
                        group_opacity=0.5),
                _clip("clip_3", "V3", "asset_white",
                      precomp_id="g1"),
                _effect("fx_o3", "clip_3", "opacity",
                        opacity_amount=0.5),
            ], "322")
            path, result = _render(root, bundle)
            px = _pixel(_frame(path), 80, 80)
            print("322 précomp", px)
            # Aplati : alpha groupe .75 x group_opacity .5
            # = .375 blanc sur bleu -> R/G ~(96,96), B=255
            # (blanc et bleu ont B=255). Séquentiel sans
            # groupe : R/G ~(191,191).
            self.assertTrue(65 < px[0] < 130, px)
            self.assertGreater(px[2], 200, px)
            self.assertEqual(
                result["compositing"]["precomp_groups"], ["g1"])

    def test_323_imbrique(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {
                "bg": _solid("blue"), "white": _solid("white")})
            self._apply(root, [
                _clip("clip_2", "V2", "asset_white",
                      precomp_id="g_in",
                      precomp_parent_id="g_out"),
                _effect("fx_o2", "clip_2", "opacity",
                        opacity_amount=0.5),
                _effect("fx_pin", "clip_2", "precompose",
                        group_opacity=0.5),
                _clip("clip_3", "V3", "asset_white",
                      precomp_id="g_out"),
                _effect("fx_o3", "clip_3", "opacity",
                        opacity_amount=0.5),
                _effect("fx_pout", "clip_3", "precompose",
                        group_opacity=0.5),
            ], "323")
            path, result = _render(root, bundle)
            px = _pixel(_frame(path), 80, 80)
            print("323 imbriqué", px)
            # Interne alpha .25, + blanc .5 -> .625,
            # x group_opacity externe .5 -> .3125 blanc
            # sur bleu -> R/G ~(80,80), B=255.
            self.assertTrue(50 < px[0] < 115, px)
            self.assertGreater(px[2], 200, px)
            self.assertEqual(
                sorted(result["compositing"]["precomp_groups"]),
                ["g_in", "g_out"])

    def test_319_matte_personne(self):
        person = (
            "color=c=0x00FF00:s=160x160:r=10:d=1,"
            "drawbox=x=60:y=30:w=40:h=40:color=0xE0AC82:t=fill,"
            "drawbox=x=55:y=70:w=50:h=70:color=0x203040:t=fill")
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {
                "bg": _solid("blue"), "person": person})
            self._apply(root, [
                _clip("clip_2", "V2", "asset_person"),
                _effect("fx_matte", "clip_2", "matte_person",
                        matte_color="green",
                        matte_similarity=0.3, matte_blend=0.1,
                        matte_feather=0.1),
            ], "319")
            frame = _frame(_render(root, bundle)[0])
            corner = _pixel(frame, 8, 8)
            skin = _pixel(frame, 80, 50)
            print("319 coin", corner, "peau", skin)
            self.assertGreater(corner[2], 150, corner)  # fond bleu
            self.assertLess(corner[1], 90, corner)      # vert parti
            self.assertGreater(skin[0], 150, skin)      # sujet gardé
            self.assertGreater(skin[0], skin[2] + 40, skin)

    def test_320_matte_objet(self):
        obj = ("color=c=0xFF00FF:s=160x160:r=10:d=1,"
               "drawbox=x=55:y=55:w=50:h=50:color=yellow:t=fill")
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {
                "bg": _solid("0x404040"), "obj": obj})
            self._apply(root, [
                _clip("clip_2", "V2", "asset_obj"),
                _effect("fx_matte", "clip_2", "matte_object",
                        matte_color="magenta",
                        matte_similarity=0.3, matte_blend=0.1),
            ], "320")
            frame = _frame(_render(root, bundle)[0])
            corner = _pixel(frame, 8, 8)
            center = _pixel(frame, 80, 80)
            print("320 coin", corner, "objet", center)
            self.assertLess(max(corner) - min(corner), 35, corner)
            self.assertGreater(center[0], 180, center)
            self.assertGreater(center[1], 150, center)
            self.assertLess(center[2], 90, center)

    def test_333_element_3d(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {"bg": _solid("0x101840")})
            # Via l'outil effect_add (pas seulement les ops).
            ops = [_effect("fx_3d", "clip_1", "element_3d",
                           element_shape="cube",
                           element_size=0.55,
                           element_color="#FF2020",
                           element_turns=0.5,
                           element_x=0.5, element_y=0.5)]
            srv = McpServer(root, scopes=[
                "quantum:yourcut:read", "quantum:yourcut:write"])
            srv.handle({"jsonrpc": "2.0", "id": 0,
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18"}})
            preview, err = self._call(
                srv, "yourcut.plan_preview", {
                    "project_id": "yc_demo",
                    "expected_revision": 1, "operations": ops,
                    "summary_fr": "333"})
            self.assertFalse(err, preview)
            srv.approve_plan(preview["plan_id"],
                             expected_hash=preview["plan_hash"])
            done, err = self._call(srv, "yourcut.effect_add", {
                "project_id": "yc_demo", "effect_id": "fx_3d",
                "clip_id": "clip_1", "effect_kind": "element_3d",
                "intensity": 0.5, "element_shape": "cube",
                "element_size": 0.55, "element_color": "#FF2020",
                "element_turns": 0.5, "element_x": 0.5,
                "element_y": 0.5,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": 1,
                "idempotency_key": "wave09-333"})
            self.assertFalse(err, done)
            srv.close()
            path, _result = _render(root, bundle)
            early, late = _frame(path, 1), _frame(path, 8)

            def red_count(frame):
                return sum(
                    1 for i in range(0, len(frame), 3)
                    if frame[i] > 110 and frame[i] > frame[i + 1] + 50
                    and frame[i] > frame[i + 2] + 50)
            diff = sum(abs(a - b) for a, b in zip(early, late)) \
                / len(early)
            print("333 rouge", red_count(early), red_count(late),
                  "diff rotation", round(diff, 2))
            self.assertGreater(red_count(early), 400)
            self.assertGreater(diff, 1.0)  # rotation visible

    def test_334_camera_track(self):
        # Boîte blanche qui avance par paliers (drawbox enable).
        moving = "color=c=black:s=160x160:r=10:d=1" + "".join(
            f",drawbox=x={10 + 10 * i}:y=68:w=24:h=24"
            f":color=white:t=fill"
            f":enable='between(t,{i / 8:.3f},{(i + 1) / 8:.3f})'"
            for i in range(8))
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {"bg": moving})
            self._apply(root, [
                _effect("fx_cam", "clip_1", "camera_track",
                        seed_x=0.062, seed_y=0.425,
                        seed_w=0.15, seed_h=0.15),
            ], "334")
            path, result = _render(root, bundle)

            def marker_cx(frame):
                # Rouge du marqueur lavé par le chroma 4:2:0
                # sur fond blanc : R dominant, pas R pur.
                xs = [(i // 3) % W
                      for i in range(0, len(frame), 3)
                      if frame[i] > 180
                      and frame[i] > frame[i + 1] + 30
                      and frame[i] > frame[i + 2] + 20]
                self.assertTrue(xs, "marqueur rouge absent")
                return sum(xs) / len(xs)
            cx_early = marker_cx(_frame(path, 1))
            cx_late = marker_cx(_frame(path, 8))
            report = next(r for r in result["tracking"]
                          if r.get("kind") == "camera_track")
            print("334 marqueur cx", round(cx_early, 1),
                  round(cx_late, 1), report)
            self.assertGreater(cx_late - cx_early, 30)
            self.assertGreater(report["displacement_px"][0], 30)
            self.assertGreater(report["mean_confidence"], 0.5)

    def test_refus_honnetes(self):
        from yourcut.core.operations import (
            AtomicHistory, Operation, OperationsError)
        # Cycle de précompositions refusé à l'état final.
        state = {"clips": {
            "c1": {"track_id": "V1", "asset_id": "a1",
                   "start_ms": 0, "duration_ms": 1000,
                   "gain_db": 0.0}},
            "captions": {}, "effects": {}}
        hist = AtomicHistory(state)
        with self.assertRaises((OperationsError, ValueError)):
            hist.apply_batch("cycle", [
                Operation("clip.add", {
                    "clip_id": "c2", "track_id": "V2",
                    "asset_id": "a1", "start_ms": 0,
                    "duration_ms": 1000, "precomp_id": "g1",
                    "precomp_parent_id": "g2"}),
                Operation("clip.add", {
                    "clip_id": "c3", "track_id": "V3",
                    "asset_id": "a1", "start_ms": 0,
                    "duration_ms": 1000, "precomp_id": "g2",
                    "precomp_parent_id": "g1"})])
        # Bornes matte refusées.
        with self.assertRaises(OperationsError):
            Operation("effect.add", {
                "effect_id": "e1", "clip_id": "c1",
                "effect_kind": "matte_person", "intensity": 0.5,
                "matte_similarity": 2.0})
        # Chevauchement même piste refusé au rendu.
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, {"bg": _solid("blue")})
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
            doc["timelines"][0]["clips"].append({
                "id": "clip_2", "track": "V1", "asset": "asset_bg",
                "start_ticks": TICKS // 2, "source_in_ticks": 0,
                "duration_ticks": TICKS, "speed": 1,
                "effects": [], "gain_db": 0})
            (bundle / "yourcut.json").write_text(
                json.dumps(doc), encoding="utf-8")
            from yourcut.mcp.jobs import JobError
            with self.assertRaises(JobError):
                _render(root, bundle)


if __name__ == "__main__":
    unittest.main()
