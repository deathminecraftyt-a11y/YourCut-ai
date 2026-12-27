"""Lot wave44 (2026-12-27) — moteur_separe 647/648/653/663/686/
736/737/757/758/759/762, aucun nouvel outil.

686 branché par l'outil existant yourcut.effect_add (kind
stabilize_advanced, vidstab deux passes) prouvé par appel MCP
réel + rendu mesuré (variance du centroïde de la boîte blanche
réduite vs tremblement d'origine). Les autres IDs : sonde réelle
via yourcut.system_capability_list existant, refus typés
engine_unavailable non promouvables quand le moteur séparé est
absent sur cet appareil (Blender/Demucs/faster-whisper/modèles
IA) — le test n'exige un refus que si la sonde dit absent, et
n'exige jamais une promotion sans preuve.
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
IDS = [647, 648, 653, 663, 686, 736, 737, 757, 758, 759, 762]
# Fond quadrillé + boîte blanche, fenêtre crop sinusoïdale :
# tremblement caméra synthétique mesurable, texture pour vidstab.
SOURCE = (
    "color=c=0x404040:s=220x220:r=10:d=2,"
    "drawgrid=w=20:h=20:t=2:c=white@0.6,"
    "drawbox=x=90:y=90:w=40:h=40:color=white:t=fill,"
    "crop=160:160:x='30+18*sin(2*PI*t*1.5)'"
    ":y='30+12*cos(2*PI*t*1.5)'")


class _Ctx:
    job_id = "job_wave44"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", SOURCE,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave44", "revision": 1,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "name": "tremble",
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


def _centroid_sd(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", "format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True).stdout
    width = height = 160
    frame_bytes = width * height
    xs, ys = [], []
    for i in range(len(raw) // frame_bytes):
        frame = raw[i * frame_bytes:(i + 1) * frame_bytes]
        points = [(x, y) for y in range(height)
                  for x in range(width)
                  if frame[y * width + x] > 240]
        if points:
            xs.append(sum(p[0] for p in points) / len(points))
            ys.append(sum(p[1] for p in points) / len(points))
    assert len(xs) >= 15, len(xs)
    return statistics.pstdev(xs), statistics.pstdev(ys)


def _render(root, bundle):
    from yourcut.mcp.jobs_render import RenderEngine
    doc = json.loads((bundle / "yourcut.json").read_text(
        encoding="utf-8"))
    result = RenderEngine(root).render(_Ctx(), {
        "project_id": "yc_demo",
        "preset_id": "yourcut-apercu-rapide",
        "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
        "include_before_after": False,
        "expected_revision": doc["revision"]})
    path = bundle / "exports" / (
        result["artifact"]["render_id"] + ".mp4")
    assert path.is_file() and path.stat().st_size > 0
    return path, result


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave44MoteurSepareTest(unittest.TestCase):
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

    def test_sonde_mcp_reelle_refus_types_non_promouvables(self):
        with tempfile.TemporaryDirectory() as root:
            srv = self._server(root)
            caps, err = self._call(
                srv, "yourcut.system_capability_list", {})
            self.assertFalse(err, caps)
            # Aucun nouvel outil : total inchangé.
            self.assertEqual(caps["tools_wired"], 169)
            rows = caps["moteur_separe_wave44"]
            self.assertEqual([r["id"] for r in rows], IDS)
            for row in rows:
                self.assertEqual(row["statut_matrice"],
                                 "moteur_separe")
                if not row["moteur_present"]:
                    self.assertFalse(row["branche"], row)
                    self.assertFalse(row["promotable"], row)
                    self.assertEqual(row["refus"]["code"],
                                     "engine_unavailable", row)
                    self.assertTrue(row["refus"]["raison_fr"])
                if row["id"] != 686:
                    # Sans preuve d'appel réel ce lot, aucun autre
                    # ID n'est promouvable.
                    self.assertFalse(row["promotable"], row)
            srv.close()
            print("Wave44 sonde:", {
                r["id"]: (r["moteur_present"], r["branche"],
                          r["promotable"]) for r in rows})

    def test_686_stabilisation_appel_mcp_reel_rendu_mesure(self):
        from yourcut.mcp.moteur_separe_wave44 import (
            moteur_separe_status)
        row686 = next(r for r in moteur_separe_status()
                      if r["id"] == 686)
        if not row686["moteur_present"]:
            self.assertEqual(row686["refus"]["code"],
                             "engine_unavailable")
            self.assertFalse(row686["promotable"])
            self.skipTest("vidstab absent : refus typé vérifié")
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            plain_path, plain_result = _render(root, bundle)
            plain_sd = _centroid_sd(plain_path)
            self.assertEqual(plain_result["stabilization"], [])
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            srv = self._server(root)
            params = {"stabilize_smoothing": 15.0,
                      "stabilize_shakiness": 8.0,
                      "stabilize_accuracy": 15.0,
                      "stabilize_zoom_pct": 0.0,
                      "stabilize_crop_mode": "black"}
            ops = [{"op": "effect.add", "params": {
                "effect_id": "fx_stab", "clip_id": "clip_1",
                "effect_kind": "stabilize_advanced",
                "intensity": 0.75, **params}}]
            preview, err = self._call(
                srv, "yourcut.plan_preview", {
                    "project_id": "yc_demo", "expected_revision": 1,
                    "operations": ops,
                    "summary_fr": "Wave44 686 stabilisation"})
            self.assertFalse(err, preview)
            srv.approve_plan(preview["plan_id"],
                             expected_hash=preview["plan_hash"])
            done, err = self._call(
                srv, "yourcut.effect_add", {
                    "project_id": "yc_demo", "effect_id": "fx_stab",
                    "clip_id": "clip_1",
                    "effect_kind": "stabilize_advanced",
                    "intensity": 0.75, **params,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": 1,
                    "idempotency_key": "wave44-686"})
            self.assertFalse(err, done)
            srv.close()
            stab_path, result = _render(root, bundle)
            stab_sd = _centroid_sd(stab_path)
            self.assertEqual(len(result["stabilization"]), 1)
            report = result["stabilization"][0]
            self.assertEqual(report["id_matrice"], 686)
            self.assertGreater(report["transforms_bytes"], 0)
            print("Wave44 686 centroïde sd avant/après:",
                  tuple(round(v, 2) for v in plain_sd),
                  tuple(round(v, 2) for v in stab_sd))
            self.assertLess(stab_sd[0], 0.75 * plain_sd[0])
            self.assertLess(stab_sd[1], 0.75 * plain_sd[1])

    def test_bornes_schema_catalogue(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError,
            validate_effect_params)
        for bad in ({"stabilize_smoothing": 101.0},
                    {"stabilize_shakiness": 0.0},
                    {"stabilize_crop_mode": "libre"},
                    {"stabilize_zoom_pct": 30.0}):
            with self.assertRaises(OperationValidationError,
                                   msg=bad):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": "stabilize_advanced",
                    "intensity": 0.5, **bad})
        with self.assertRaises(ValueError):
            validate_effect_params(
                "color", {"stabilize_smoothing": 10.0})
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.effect_add")
        self.assertIn("stabilize_advanced",
                      spec["inputSchema"]["properties"]
                      ["effect_kind"]["enum"])
        for key in ("stabilize_smoothing", "stabilize_shakiness",
                    "stabilize_accuracy", "stabilize_zoom_pct",
                    "stabilize_crop_mode"):
            self.assertIn(key, spec["inputSchema"]["properties"])


if __name__ == "__main__":
    unittest.main()
