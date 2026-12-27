"""Lot wave2 z12 (2026-12-27) — 243 flou de profondeur par carte
locale ingérée (asset image du bundle, confinement + SHA-256),
224 estimation automatique d'inclinaison, 232 détection sujet
simple locale ; outil existant yourcut.effect_add, 0 nouvel outil.

243 : kind depth_blur, depth_asset_id requis (asset image du
bundle), depth_focus/depth_range/depth_max_sigma ; flou variable
mesuré pixel (moitié au focus nette, moitié loin floue).
224 : rs_estimate_auto estime l'inclinaison sur une frame locale
(projection des gradients verticaux), puis redressement existant.
232 : subject_detect_auto détecte la plus grande composante
contrastée sur fond quasi uniforme (pas de modèle IA), puis
repositionnement existant. Refus honnêtes si rien de mesurable.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_lot_wave2_x04 import (
    BOX_OFFCENTRE, GRID, SLANTED, TICKS, _Ctx, _frames)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _bundle(root, source, depth=False):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=1",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    assets = [{"id": "asset_1", "kind": "video", "name": "source",
               "sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
               "paths": ["media/clip1.mp4"]}]
    if depth:
        # Carte de profondeur : gauche 0 (au focus si focus=0),
        # droite 255 (loin, flou maximal).
        dep = bundle / "media" / "depth.png"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "color=c=black:s=160x160,drawbox=x=80:y=0:w=80:h=160"
             ":color=white:t=fill",
             "-frames:v", "1", str(dep)],
            check=True, capture_output=True)
        assets.append({
            "id": "depth_1", "kind": "image", "name": "profondeur",
            "sha256": hashlib.sha256(dep.read_bytes()).hexdigest(),
            "paths": ["media/depth.png"]})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2z12", "revision": 1,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": TICKS, "speed": 1,
                           "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _grad(frame, x0, x1):
    """Énergie de gradient horizontal moyen dans une bande."""
    total = count = 0
    for y in range(10, 150):
        for x in range(x0, x1):
            total += abs(frame[y * 160 + x + 1]
                         - frame[y * 160 + x])
            count += 1
    return total / count


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Z12Test(unittest.TestCase):
    def _run(self, source, kind, params, key, depth=False):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, source, depth=depth)
            before, _ = self._render(root, bundle)
            before_frames = _frames(before, 160, 160)
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root, source, depth=depth)
            srv = McpServer(root, scopes=[
                "quantum:yourcut:read", "quantum:yourcut:write"])
            srv.handle({"jsonrpc": "2.0", "id": 0,
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18"}})
            ops = [{"op": "effect.add", "params": {
                "effect_id": f"fx_{key}", "clip_id": "clip_1",
                "effect_kind": kind, "intensity": 0.75, **params}}]
            preview = self._call(srv, "yourcut.plan_preview", {
                "project_id": "yc_demo", "expected_revision": 1,
                "operations": ops, "summary_fr": f"wave2-z12 {key}"})
            srv.approve_plan(preview["plan_id"],
                             expected_hash=preview["plan_hash"])
            done = self._call(srv, "yourcut.effect_add", {
                "project_id": "yc_demo",
                "effect_id": f"fx_{key}", "clip_id": "clip_1",
                "effect_kind": kind, "intensity": 0.75, **params,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"],
                "expected_revision": 1, "idempotency_key": key})
            self.assertTrue(done)
            srv.close()
            after, result = self._render(root, bundle)
            after_frames = _frames(after, 160, 160)
        return before_frames, after_frames, result

    def _call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args}})
        content = r["result"]["structuredContent"]
        self.assertFalse(r["result"]["isError"], content)
        return content

    def _render(self, root, bundle):
        from yourcut.mcp.jobs_render import RenderEngine
        doc = json.loads((bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160,
            "fps_num": 10, "fps_den": 1,
            "include_before_after": False,
            "expected_revision": doc["revision"]})
        path = bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        self.assertTrue(path.is_file() and path.stat().st_size > 0)
        return path, result

    def test_243_flou_profondeur_mesure_pixel(self):
        before, after, result = self._run(
            GRID, "depth_blur",
            {"depth_asset_id": "depth_1", "depth_focus": 0.0,
             "depth_range": 0.5, "depth_max_sigma": 8.0},
            "243", depth=True)
        self.assertEqual(len(result["depth_blur"]), 1)
        self.assertEqual(result["depth_blur"][0]["depth_asset_id"],
                         "depth_1")
        bl, br = _grad(before[0], 10, 60), _grad(before[0], 100, 150)
        al, ar = _grad(after[0], 10, 60), _grad(after[0], 100, 150)
        print(f"z12 243 gradient gauche(focus) {bl:.1f}->{al:.1f} "
              f"droite(loin) {br:.1f}->{ar:.1f}")
        self.assertGreater(al, 0.7 * bl)   # au focus : reste net
        self.assertLess(ar, 0.45 * br)     # loin : flou variable

    def test_224_estimation_auto_inclinaison(self):
        def slant(frame):
            def band_x(y0, y1):
                pts = [x for y in range(y0, y1) for x in range(160)
                       if frame[y * 160 + x] > 200]
                return sum(pts) / len(pts)
            return abs(band_x(130, 155) - band_x(5, 30))
        before, after, result = self._run(
            SLANTED, "rolling_shutter_repair",
            {"rs_estimate_auto": True}, "224auto")
        reports = [r for r in result["optics_auto"]
                   if r["kind"] == "rolling_shutter_repair"]
        self.assertEqual(len(reports), 1)
        est = reports[0]["estimated_skew_px"]
        b, a = slant(before[0]), slant(after[0])
        print(f"z12 224 auto estimé {est:.1f}px (vrai 24) "
              f"inclinaison {b:.1f}->{a:.1f}px")
        self.assertLess(abs(est - 24), 7)
        self.assertLess(a, 6)

    def test_232_detection_sujet_simple(self):
        def centroid_x(frame):
            pts = [x for y in range(160) for x in range(160)
                   if frame[y * 160 + x] > 200]
            return sum(pts) / len(pts)
        before, after, result = self._run(
            BOX_OFFCENTRE, "subject_reposition",
            {"subject_detect_auto": True, "reposition_zoom": 1.6},
            "232auto")
        reports = [r for r in result["optics_auto"]
                   if r["kind"] == "subject_reposition"]
        self.assertEqual(len(reports), 1)
        box = reports[0]["detected_seed"]
        b, a = centroid_x(before[0]), centroid_x(after[0])
        print(f"z12 232 auto boîte {box} centroïde x "
              f"{b:.1f}->{a:.1f}")
        self.assertLess(abs(box["seed_x"] - 0.125), 0.06)
        self.assertLess(abs(a - 80), 12)

    def test_refus_et_catalogue(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError,
            validate_effect_params)
        bad = [
            ("depth_blur", {}),  # asset requis, jamais deviné
            ("depth_blur", {"depth_asset_id": "../secret"}),
            ("depth_blur", {"depth_asset_id": "depth_1",
                            "depth_max_sigma": 99.0}),
            ("rolling_shutter_repair",
             {"rs_estimate_auto": True, "rs_skew_px": 10.0}),
            ("subject_reposition",
             {"subject_detect_auto": True, "seed_x": 0.1,
              "seed_y": 0.1, "seed_w": 0.2, "seed_h": 0.2}),
        ]
        for kind, params in bad:
            with self.assertRaises(OperationValidationError,
                                   msg=(kind, params)):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": kind, "intensity": 0.5, **params})
        with self.assertRaises(ValueError):
            validate_effect_params(
                "blur", {"depth_asset_id": "depth_1"})
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.effect_add")
        props = spec["inputSchema"]["properties"]
        self.assertIn("depth_blur",
                      props["effect_kind"]["enum"])
        for key in ("depth_asset_id", "depth_focus",
                    "depth_max_sigma", "rs_estimate_auto",
                    "subject_detect_auto"):
            self.assertIn(key, props)


if __name__ == "__main__":
    unittest.main()
