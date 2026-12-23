"""Vague2 agent-09 : couleur étendue, reframe miroir, refus LUT.

Manques agent-13 : fond miroir supérieur invisible MCP, couleur
timeline 1 curseur, LUT hors timeline, conflit nom color_update.
Preuves : validation core + schéma MCP + plan canonique + pixels
de vrais rendus FFmpeg (couture miroir vs cover, balance chaude,
désaturation, legacy intensity inchangé).

Lancer : python3 -m unittest yourcut.mcp.tests.test_couleur_reframe_vague2 -v
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import (
    Operation, OperationValidationError, resolve_effect_params,
    validate_effect_params)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def effect_op(kind, **fine):
    return Operation("effect.add", {
        "effect_id": "fx_1", "clip_id": "clip_1",
        "effect_kind": kind, "intensity": 0.5, **fine})


class ValidationTest(unittest.TestCase):
    def test_reframe_mirror_posable_et_gardes(self):
        effect_op("reframe_fill", reframe_mode="blur_fill",
                  bg_style="mirror", blur_sigma=24)
        effect_op("reframe_fill", reframe_mode="blur_fill",
                  bg_style="cover")
        with self.assertRaises(OperationValidationError):
            # bg_style sans blur_fill = refus, pas ignoré.
            effect_op("reframe_fill", reframe_mode="fill",
                      bg_style="mirror")
        with self.assertRaises(OperationValidationError):
            effect_op("reframe_fill", reframe_mode="blur_fill",
                      bg_style="outpaint")
        resolved = resolve_effect_params(
            "reframe_fill", 0.5, {"reframe_mode": "blur_fill"})
        self.assertEqual(resolved["bg_style"], "cover")  # défaut legacy

    def test_couleur_etendue_et_legacy(self):
        effect_op("color", temperature=0.8, tint=-0.3, gamma=1.2,
                  saturation_amount=0.0, brightness=0.1,
                  contrast=-0.2)
        with self.assertRaises(OperationValidationError):
            effect_op("color", temperature=2.0)
        with self.assertRaises(OperationValidationError):
            effect_op("color", exposure=0.5)  # hors catalogue fermé
        legacy = resolve_effect_params("color", 0.5, {})
        self.assertEqual(legacy["saturation_amount"], 1.5)
        self.assertEqual(legacy["contrast"], 0.1)
        self.assertEqual(legacy["temperature"], 0.0)
        explicit = resolve_effect_params(
            "color", 0.9, {"temperature": 0.5})
        # Un paramètre fin rend les autres neutres, pas de surprise.
        self.assertEqual(explicit["saturation_amount"], 1.0)
        self.assertEqual(explicit["contrast"], 0.0)

    def test_lut_timeline_refus_honnete_guide(self):
        with self.assertRaises(OperationValidationError) as ctx:
            effect_op("lut")
        message = ctx.exception.message
        self.assertIn("lut_apply", message)
        self.assertIn("réimporter", message)

    def test_schema_mcp_et_catalogue_lecture(self):
        from yourcut.core.read_tools import DEFAULT_EFFECT_CATALOG
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        specs = {s["name"]: s for s in WRITE_TOOL_SPECS}
        color_props = specs["yourcut.color_update"][
            "inputSchema"]["properties"]
        for field in ("brightness", "contrast", "saturation_amount",
                      "temperature", "tint", "gamma"):
            self.assertIn(field, color_props)
            self.assertEqual(color_props[field]["multipleOf"], 0.001)
        add_props = specs["yourcut.effect_add"][
            "inputSchema"]["properties"]
        self.assertEqual(add_props["bg_style"]["enum"],
                         ["cover", "mirror"])
        catalog = {e["id"]: e for e in DEFAULT_EFFECT_CATALOG}
        reframe_params = {p["name"] for p in
                          catalog["reframe_fill"]["params"]}
        self.assertIn("bg_style", reframe_params)
        color_params = {p["name"] for p in catalog["color"]["params"]}
        self.assertTrue({"temperature", "tint", "gamma"}
                        <= color_params)

    def test_plan_canonique_mirror_et_couleur(self):
        from yourcut.mcp.write_path import (
            encode_operations, parse_operations,
            project_state_for_plan)
        ops = parse_operations([
            {"op": "effect.add", "params": {
                "effect_id": "fx1", "clip_id": "c1",
                "effect_kind": "reframe_fill", "intensity": 0.5,
                "reframe_mode": "blur_fill", "bg_style": "mirror",
                "blur_sigma": 24.0}},
            {"op": "effect.add", "params": {
                "effect_id": "fx2", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5,
                "temperature": 0.5, "gamma": 1.2}}])
        enc = encode_operations(ops)
        self.assertEqual(enc[0]["params"]["bg_style"], "mirror")
        state = {"clips": {}, "captions": {}, "effects": {
            "fx1": {"clip_id": "c1", "effect_kind": "reframe_fill",
                    "intensity": 0.5,
                    "params": {"reframe_mode": "blur_fill",
                               "bg_style": "mirror",
                               "blur_sigma": 24.0}},
            "fx2": {"clip_id": "c1", "effect_kind": "color",
                    "intensity": 0.5,
                    "params": {"temperature": 0.5, "gamma": 1.2}}}}
        projected = project_state_for_plan(state)
        self.assertEqual(
            projected["effects"]["fx1"]["params"]["bg_style"],
            "mirror")
        self.assertEqual(
            projected["effects"]["fx2"]["params"]
            ["temperature_milli"], 500)


class _Ctx:
    job_id = "job_couleur_reframe_vague2"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class RenderPixelsTest(unittest.TestCase):
    def render(self, source_filter, effects, width, height):
        from yourcut.mcp.jobs_render import RenderEngine
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        src = bundle / "media" / "clip1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             source_filter,
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=1",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(src)], check=True, capture_output=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Couleur", "revision": 1,
            "settings": {"width": width, "height": height,
                         "fps": {"num": 10, "den": 1}},
            "documents": [],
            "assets": [{"id": "asset_1", "kind": "video",
                        "sha256": hashlib.sha256(
                            src.read_bytes()).hexdigest(),
                        "paths": ["media/clip1.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": [{
                               "id": "clip_1", "track": "V1",
                               "asset": "asset_1", "start_ticks": 0,
                               "source_in_ticks": 0,
                               "duration_ticks": TICKS,
                               "speed": 1,
                               "effects": [e["id"] for e in effects],
                               "gain_db": 0}]}],
            "effects": effects, "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": width, "height": height,
            "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        return bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")

    @staticmethod
    def frame(path, width, height):
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path),
             "-vf", "format=rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True)
        size = width * height * 3
        frames = [proc.stdout[i * size:(i + 1) * size]
                  for i in range(len(proc.stdout) // size)]
        return frames[len(frames) // 2]

    @staticmethod
    def pixel(frame, width, x, y):
        i = (y * width + x) * 3
        return frame[i], frame[i + 1], frame[i + 2]

    def test_mirror_couture_continue_vs_cover(self):
        # Source 320x180 : bande blanche en haut (30 px), noir dessous.
        # Cible 180x320, avant-plan 180x100 centré (couture y=110).
        # Miroir : juste au-dessus de la couture, le reflet du haut
        # blanc reste clair. Cover : le fond zoomé y est noir
        # (source y~61). Mesure avant/après du raccord.
        source = ("color=c=black:s=320x180:r=10:d=1,"
                  "drawbox=x=0:y=0:w=320:h=30:color=white:t=fill")
        rows = {}
        for style in ("cover", "mirror"):
            path = self.render(source, [{
                "id": "fx_1", "effect_kind": "reframe_fill",
                "intensity": 0.5,
                "params": {"reframe_mode": "blur_fill",
                           "bg_style": style,
                           "blur_sigma": 24.0}}], 180, 320)
            frame = self.frame(path, 180, 320)
            rows[style] = self.pixel(frame, 180, 90, 104)[0]
            # Sujet net : haut de l'avant-plan blanc, bas noir.
            self.assertGreater(
                self.pixel(frame, 180, 90, 118)[0], 180, style)
            self.assertLess(
                self.pixel(frame, 180, 90, 200)[0], 60, style)
        self.assertGreater(rows["mirror"], rows["cover"] + 60,
                           rows)

    def test_couleur_temperature_et_desaturation(self):
        # Gris neutre + temperature=+1 : R > B nettement.
        warm = self.render("color=c=0x808080:s=160x160:r=10:d=1", [{
            "id": "fx_1", "effect_kind": "color", "intensity": 0.5,
            "params": {"temperature": 1.0}}], 160, 160)
        r, _g, b = self.pixel(self.frame(warm, 160, 160), 160, 80, 80)
        self.assertGreater(r, b + 15, (r, b))
        # Rouge + saturation_amount=0 : niveaux de gris (impossible
        # avec l'ancien curseur intensity seul).
        gray = self.render("color=c=red:s=160x160:r=10:d=1", [{
            "id": "fx_1", "effect_kind": "color", "intensity": 0.5,
            "params": {"saturation_amount": 0.0}}], 160, 160)
        r, g, b = self.pixel(self.frame(gray, 160, 160), 160, 80, 80)
        self.assertLess(max(r, g, b) - min(r, g, b), 12, (r, g, b))
        # Legacy intensity=0 sans paramètre fin : image inchangée.
        legacy = self.render("color=c=red:s=160x160:r=10:d=1", [{
            "id": "fx_1", "effect_kind": "color", "intensity": 0.0,
            "params": {}}], 160, 160)
        r, g, b = self.pixel(
            self.frame(legacy, 160, 160), 160, 80, 80)
        self.assertGreater(r, 180)
        self.assertLess(g, 80)


if __name__ == "__main__":
    unittest.main()
