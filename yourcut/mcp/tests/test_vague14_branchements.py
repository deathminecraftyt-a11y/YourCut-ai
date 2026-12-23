"""Vague 14 — branchements prouvés par exécution mesurée.

Candidates matrice non prouvées vague 13 faute d'outil branché :
854 débit constant CBR, 861 encodage multipasse, 801 E-AC-3.
Chaque test exécute le chemin réel et mesure la sortie (ffprobe
bit_rate/codec, refus fermés avant approbation et à la relecture
du store). AAF (843) et encodage matériel (975) restent non
exposés : aucun écrivain AAF libre installé, aucun encodeur
matériel utilisable sur cette machine (nvenc/vaapi échouent).
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class _Ctx:
    job_id = "job_vague14"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    return json.loads(out.stdout)


def _preset(**overrides):
    from yourcut.export.presets import get_preset
    entry = get_preset("yourcut-apercu-rapide").to_dict()
    entry.update({"id": "user-vague14", "name": "Vague14",
                  "version": 1, "width": 320, "height": 180,
                  "scale": None})
    entry.update(overrides)
    from yourcut.export.presets import DeliveryPreset
    allowed = {f.name for f in DeliveryPreset.__dataclass_fields__
               .values()}
    return DeliveryPreset(**{k: v for k, v in entry.items()
                             if k in allowed})


class EncodingValidationTest(unittest.TestCase):
    def test_preset_encoding_error_ferme(self):
        from yourcut.mcp.jobs_render import preset_encoding_error
        self.assertIsNone(preset_encoding_error(
            "h264", "cbr", 2, 2.0))
        self.assertIsNone(preset_encoding_error(
            "vp9", "cbr", 1, 2.0))
        self.assertIsNone(preset_encoding_error(
            "prores_422_hq", "vbr", 1, None))
        for bad in (("prores_422_hq", "cbr", 1, 2.0),
                    ("h264", "cbr", 1, None),
                    ("h264", "vbr", 2, 2.0),
                    ("vp9", "cbr", 2, 2.0),
                    ("h264", "abr", 1, 2.0),
                    ("h264", "cbr", 3, 2.0),
                    ("h264", "cbr", True, 2.0)):
            self.assertIsNotNone(preset_encoding_error(*bad), bad)

    def test_delivery_preset_refuse_combos(self):
        for overrides in ({"bitrate_mode": "cbr",
                           "video_codec": "prores_422_hq",
                           "video_bitrate_mbps": 10.0},
                          {"passes": 2},
                          {"bitrate_mode": "cbr", "passes": 2,
                           "video_codec": "vp9",
                           "video_bitrate_mbps": 2.0},
                          {"bitrate_mode": "cbr",
                           "video_bitrate_mbps": None}):
            with self.assertRaises(ValueError, msg=str(overrides)):
                _preset(**overrides)
        preset = _preset(bitrate_mode="cbr", passes=2,
                         video_bitrate_mbps=1.0)
        self.assertEqual((preset.bitrate_mode, preset.passes),
                         ("cbr", 2))

    def test_combo_eac3_ferme(self):
        from yourcut.mcp.jobs_render import preset_codec_combo_error
        self.assertIsNone(preset_codec_combo_error(
            "mp4", "h264", "eac3"))
        self.assertIsNone(preset_codec_combo_error(
            "mkv", "h264", "eac3"))
        self.assertIsNotNone(preset_codec_combo_error(
            "webm", "vp9", "eac3"))
        self.assertIsNotNone(preset_codec_combo_error(
            "mov", "h264", "eac3"))

    def test_schema_preset_create_expose_cbr_passes_eac3(self):
        from yourcut.mcp.registry_tools import tool_specs
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.preset_create")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["bitrate_mode"]["enum"],
                         ["vbr", "cbr"])
        self.assertEqual(props["passes"]["enum"], [1, 2])
        self.assertIn("eac3", props["audio_codec"]["enum"])

    def test_args_encodeur_cbr_strict_et_passes(self):
        from yourcut.mcp.jobs_render import RenderEngine
        preset = _preset(bitrate_mode="cbr", passes=2,
                         video_bitrate_mbps=1.0)
        args = RenderEngine._video_encoder_args(
            preset, None, Fraction(30), None, 320, 180,
            pass_number=1, passlog=Path("/tmp/x264-passlog"))
        joined = " ".join(args)
        for needle in ("-b:v 1.000M", "-minrate 1.000M",
                       "-maxrate 1.000M", "-bufsize 1.000M",
                       "nal-hrd=cbr", "-pass 1",
                       "-passlogfile /tmp/x264-passlog"):
            self.assertIn(needle, joined)
        self.assertNotIn("-crf", args)
        # VBR historique inchangé : CRF + plafond, pas de minrate.
        vbr = RenderEngine._video_encoder_args(
            _preset(), 21, Fraction(30), None, 320, 180)
        self.assertIn("-crf", vbr)
        self.assertNotIn("-minrate", vbr)
        self.assertNotIn("-pass", vbr)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class RenduCbrMultipasseEac3Test(unittest.TestCase):
    def _render(self, root, entry):
        from yourcut.mcp.jobs_render import RenderEngine
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        src = bundle / "media" / "clip1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "testsrc2=size=320x180:rate=30:duration=3",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=3",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", str(src)],
            check=True, capture_output=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Vague14",
            "revision": 1,
            "settings": {"width": 320, "height": 180,
                         "fps": {"num": 30, "den": 1}},
            "documents": [],
            "assets": [{"id": "asset_1", "kind": "video",
                        "name": "intro",
                        "sha256": hashlib.sha256(
                            src.read_bytes()).hexdigest(),
                        "paths": ["media/clip1.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": [{
                               "id": "clip_1", "track": "V1",
                               "asset": "asset_1", "start_ticks": 0,
                               "source_in_ticks": 0,
                               "duration_ticks": 3 * TICKS,
                               "speed": 1, "effects": [],
                               "gain_db": 0}]}],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        store = root / ".yourcut-mcp"
        store.mkdir()
        (store / "user-presets.json").write_text(
            json.dumps({"presets": [entry]}), encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo", "preset_id": entry["id"],
            "width": 320, "height": 180, "fps_num": 30,
            "fps_den": 1, "include_before_after": False,
            "expected_revision": 1})
        path = bundle / "exports" / (
            result["artifact"]["render_id"] + "."
            + result["artifact"]["container"])
        return result, path

    def _entry(self, **overrides):
        from yourcut.export.presets import get_preset
        entry = get_preset("yourcut-apercu-rapide").to_dict()
        entry.update({"id": "user-vague14", "name": "Vague14",
                      "version": 1, "source": "user",
                      "base_preset_id": "yourcut-apercu-rapide",
                      "width": 320, "height": 180, "scale": None})
        entry.update(overrides)
        return entry

    def test_rendu_cbr_bitrate_mesure_proche_cible(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, path = self._render(Path(tmp), self._entry(
                bitrate_mode="cbr", video_bitrate_mbps=1.0))
            self.assertIsNone(result["crf_used"])
            self.assertEqual(result["encoding"]["bitrate_mode"],
                             "cbr")
            self.assertEqual(result["encoding"]["passes"], 1)
            video = next(s for s in _probe(path)["streams"]
                         if s["codec_type"] == "video")
            measured = int(video["bit_rate"])
            # CBR strict mesuré : ±15 % de la cible 1 Mb/s.
            self.assertGreaterEqual(measured, 850_000)
            self.assertLessEqual(measured, 1_150_000)
            self.assertIsNotNone(
                result["qa"]["bitrate"]["deviation_pct"])

    def test_rendu_deux_passes_reel(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, path = self._render(Path(tmp), self._entry(
                bitrate_mode="cbr", passes=2,
                video_bitrate_mbps=1.0))
            self.assertEqual(result["encoding"]["passes"], 2)
            self.assertEqual(result["qa"]["bitrate"]["passes"], 2)
            video = next(s for s in _probe(path)["streams"]
                         if s["codec_type"] == "video")
            measured = int(video["bit_rate"])
            self.assertGreaterEqual(measured, 850_000)
            self.assertLessEqual(measured, 1_150_000)
            # Passlog confiné au dossier de travail, supprimé :
            # aucun fichier passlog dans les exports publiés.
            leftovers = [p.name for p in path.parent.rglob("*")
                         if "passlog" in p.name
                         or p.name.endswith(".mbtree")]
            self.assertEqual(leftovers, [])

    def test_rendu_eac3_reel(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, path = self._render(Path(tmp), self._entry(
                audio_codec="eac3", audio_bitrate_kbps=192))
            self.assertEqual(result["artifact"]["audio_codec"],
                             "eac3")
            audio = next(s for s in _probe(path)["streams"]
                         if s["codec_type"] == "audio")
            self.assertEqual(audio["codec_name"], "eac3")


if __name__ == "__main__":
    unittest.main()
