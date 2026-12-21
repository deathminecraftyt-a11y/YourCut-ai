"""Tests vagues 1+2+3 + vitesse : 19 canoniques branchés, 15 refus honnêtes.

Un test par outil branché, sur moteurs réels (catalogues du dépôt,
bundle fixture, fichier média synthétique analysé par ffmpeg).
"""

import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from yourcut.mcp import registry
from yourcut.mcp.guard import RawDispatchRefused
from yourcut.mcp.registry_tools import (
    BRANCHED, PLAN_WRITE_BRANCHED, READ_BRANCHED, REFUSAL_REASONS,
    WRITE_BRANCHED,
    CanonicalToolError, CanonicalTools, tool_specs,
)

TICKS = 254_016_000_000
REPO = pathlib.Path(__file__).resolve().parents[3]


def make_bundle(root):
    bundle = pathlib.Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl1", "name": "Principale", "clips": [
            {"id": "c1", "track": "V1", "start_ticks": 0,
             "duration_ticks": 60 * TICKS}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class RegistryToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.tools = CanonicalTools(self.tmp.name)

    # -- cohérence registre / adaptateurs ----------------------------

    def test_branche_egale_registre(self):
        self.assertEqual(set(BRANCHED), set(registry.BRANCHES_CANONIQUES) | set(registry.BRANCHES_HORS_COEUR))
        self.assertEqual(len(BRANCHED), 20)  # 19 cœur + music_analyze hors I
        self.assertEqual((len(READ_BRANCHED), len(WRITE_BRANCHED),
                          len(PLAN_WRITE_BRANCHED)), (14, 5, 1))
        specs = tool_specs()
        self.assertEqual({s["name"] for s in specs},
                         {f"yourcut.{n}" for n in BRANCHED})
        for spec in specs:
            short = spec["name"].removeprefix("yourcut.")
            expected = (registry.READ if short in READ_BRANCHED
                        else registry.WRITE)
            self.assertEqual(spec["scope"], expected, short)
            self.assertEqual(spec["annotations"]["readOnlyHint"],
                             short in READ_BRANCHED, short)
            self.assertFalse(
                spec["inputSchema"]["additionalProperties"])
            self.assertTrue(spec["inputSchema"]["properties"]
                            or spec["name"].endswith("qa_catalog_list"))
        c = registry.compteur()
        self.assertEqual((c["coeur"], c["branche_base"],
                          c["branche_canonique"],
                          c["canonique_non_enregistre"]),
                         (72, 33, 19, 15))

    def test_15_refus_honnetes_avec_raison(self):
        restants = [e.nom for e in registry.ENTREES
                    if e.statut == "canonique"]
        self.assertEqual(len(restants), 15)
        self.assertEqual(set(restants), set(REFUSAL_REASONS))
        for nom in restants:
            with self.assertRaises(CanonicalToolError) as ctx:
                self.tools.call(f"yourcut.{nom}", {})
            self.assertEqual(ctx.exception.code, "tool_not_available",
                             nom)
            self.assertIn("non branché", ctx.exception.message_fr)

    def test_jamais_command_run_ni_ui(self):
        for nom in ("yourcut.command_run", "command_run",
                    "yourcut.ui_click", "ui_inspect",
                    "yourcut.shell_run"):
            with self.assertRaises(RawDispatchRefused, msg=nom):
                self.tools.call(nom, {})
        with self.assertRaises(RawDispatchRefused):
            self.tools.call("yourcut.template_list",
                            {"command": "rm -rf /"})

    def test_alias_et_inconnu_refuses(self):
        for nom in ("yourcut.project_open", "yourcut.invente_get",
                    "yourcut.marketplace_item_list",
                    "yourcut.project_list"):
            with self.assertRaises(CanonicalToolError, msg=nom):
                self.tools.call(nom, {})

    def test_schema_strict(self):
        for nom, args in (
                ("template_list", {"category": "inconnue"}),
                ("template_list", {"limit": 0}),
                ("preset_list", {"container": "avi"}),
                ("qa_check", {}),
                ("qa_check", {"project_id": "../etc"}),
                ("render_estimate_size", {"preset_id": "x",
                                          "duration_ms": 1000}),
                ("render_estimate_size",
                 {"preset_id": "yourcut-shorts"}),
                ("render_estimate_size",
                 {"preset_id": "yourcut-shorts", "duration_ms": 1000,
                  "project_id": "yc_demo"}),
                ("export_preview", {"project_id": "yc_demo",
                                    "preset_id": "yourcut-shorts",
                                    "extra": 1})):
            with self.assertRaises(CanonicalToolError, msg=f"{nom}{args}"):
                self.tools.call(f"yourcut.{nom}", args)

    # -- un test par outil branché ------------------------------------

    def test_template_list(self):
        result = self.tools.call("yourcut.template_list", {})
        self.assertEqual(result["total"], 6)
        ids = {t["id"] for t in result["templates"]}
        self.assertIn("title-royal-center", ids)
        filtered = self.tools.call("yourcut.template_list",
                                   {"category": "outro"})
        self.assertTrue(all(t["category"] == "outro"
                            for t in filtered["templates"]))
        self.assertEqual(filtered["total"], 2)

    def test_preset_list(self):
        result = self.tools.call("yourcut.preset_list", {})
        self.assertEqual(result["total"], 7)
        shorts = next(p for p in result["presets"]
                      if p["id"] == "yourcut-shorts")
        self.assertEqual((shorts["width"], shorts["height"]),
                         (1080, 1920))
        mov = self.tools.call("yourcut.preset_list",
                              {"container": "mov"})
        self.assertEqual([p["id"] for p in mov["presets"]],
                         ["yourcut-master-prores"])

    def test_qa_catalog_list(self):
        result = self.tools.call("yourcut.qa_catalog_list", {})
        self.assertEqual({p["id"] for p in result["presets"]},
                         {"podcast-audio", "shorts-1080x1920-30"})
        # Aucun code inventé/oublié : égalité avec la source analyze.
        source = (REPO / "yourcut/qa/analyze.py").read_text(
            encoding="utf-8")
        reels = set(re.findall(r'_check\(checks, "([a-z_]+)"', source))
        self.assertEqual({c["code"] for c in result["checks"]}, reels)

    def test_qa_check(self):
        result = self.tools.call("yourcut.qa_check",
                                 {"project_id": "yc_demo"})
        self.assertEqual(result["source"], "bundle_checks")
        self.assertIn("note_fr", result)
        codes = {c["code"] for c in result["report"]["checks"]}
        self.assertIn("bundle_integrity", codes)
        with self.assertRaises(CanonicalToolError):
            self.tools.call("yourcut.qa_check",
                            {"project_id": "yc_absent"})

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg absent")
    def test_qa_file_check(self):
        media = pathlib.Path(self.tmp.name) / "rendu.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error",
             "-f", "lavfi", "-i",
             "testsrc2=size=1080x1920:rate=30:duration=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", "48000", "-ac", "2",
             "-shortest", str(media)],
            check=True, timeout=120)
        result = self.tools.call(
            "yourcut.qa_file_check",
            {"file": "rendu.mp4", "preset_id": "shorts-1080x1920-30",
             "expected_duration_s": 2})
        self.assertEqual(result["file"], "rendu.mp4")
        self.assertIn(result["status"], ("pass", "warn", "fail"))
        self.assertTrue(result["checks"])
        self.assertIn("file_sha256", result)
        # Confinement : sortie de racine et symlink refusés.
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.qa_file_check",
                            {"file": "../dehors.mp4"})
        self.assertEqual(ctx.exception.code, "path_refused")
        link = pathlib.Path(self.tmp.name) / "lien.mp4"
        link.symlink_to(media)
        with self.assertRaises(CanonicalToolError):
            self.tools.call("yourcut.qa_file_check",
                            {"file": "lien.mp4"})

    def test_render_estimate_size(self):
        # Shorts : 12 Mbit/s vidéo + 192 kbit/s audio, 60 s, +2 %.
        attendu = int((12e6 + 192e3) / 8 * 60 * 1.02)
        result = self.tools.call(
            "yourcut.render_estimate_size",
            {"preset_id": "yourcut-shorts", "duration_ms": 60000})
        self.assertEqual(result["estimated_bytes"], attendu)
        self.assertTrue(result["assumptions_fr"])
        par_projet = self.tools.call(
            "yourcut.render_estimate_size",
            {"preset_id": "yourcut-shorts", "project_id": "yc_demo"})
        self.assertEqual(par_projet["estimated_bytes"], attendu)
        self.assertEqual(par_projet["duration_s"], 60.0)
        # ProRes sans dimensions : refus honnête, pas d'invention.
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.render_estimate_size",
                            {"preset_id": "yourcut-master-prores",
                             "duration_ms": 60000})
        self.assertEqual(ctx.exception.code, "estimate_unavailable")

    def test_render_estimate_time(self):
        result = self.tools.call(
            "yourcut.render_estimate_time",
            {"preset_id": "yourcut-youtube-1080p",
             "duration_ms": 60000})
        self.assertFalse(result["calibrated"])
        self.assertLess(result["estimated_seconds_min"],
                        result["estimated_seconds_max"])
        # 1920×1080@30, 60 s = 3732,48 Mpix-images ; /100 → 37,3 s.
        self.assertAlmostEqual(result["estimated_seconds_min"], 37.3,
                               places=1)

    def test_export_preview_sans_mutation(self):
        avant = (self.bundle / "yourcut.json").read_bytes()
        result = self.tools.call(
            "yourcut.export_preview",
            {"project_id": "yc_demo", "preset_id": "yourcut-shorts"})
        self.assertEqual(result["duration_s"], 60.0)
        self.assertEqual(result["estimated_bytes"],
                         int((12e6 + 192e3) / 8 * 60 * 1.02))
        self.assertTrue(any("approbation" in w
                            for w in result["warnings_fr"]))
        self.assertEqual((self.bundle / "yourcut.json").read_bytes(),
                         avant)


def _cube(entries, title):
    lines = [f'TITLE "{title}"', "LUT_3D_SIZE 2",
             "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    lines += [f"{r} {g} {b}" for r, g, b in entries]
    return "\n".join(lines) + "\n"


_IDENTITY_2 = [(r, g, b) for b in (0, 1) for g in (0, 1)
               for r in (0, 1)]


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class RegistryToolsWave2Test(unittest.TestCase):
    """Vague 2 : LUT lecture + 5 écritures approuvées signées (6c)."""

    def setUp(self):
        import hashlib
        import os
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        bundle = self.root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        self.bundle = bundle
        media = {}
        for name, lavfi in (
                ("voice.wav", "sine=frequency=440:duration=2"),
                ("music.wav", "sine=frequency=220:duration=2")):
            path = bundle / "media" / name
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", lavfi, "-ar", "48000", "-ac", "2", str(path)],
                check=True, timeout=60)
            media[name] = path
        video = bundle / "media" / "clip.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "testsrc2=size=180x320:rate=30:duration=2",
             "-f", "lavfi", "-i", "sine=frequency=330:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(video)], check=True, timeout=60)
        media["clip.mp4"] = video
        lut_a = bundle / "media" / "a.cube"
        lut_a.write_text(_cube(_IDENTITY_2, "Identité"),
                         encoding="utf-8")
        lut_b = bundle / "media" / "b.cube"
        lut_b.write_text(_cube(
            [(min(r + 0.1, 1.0), g, b) for r, g, b in _IDENTITY_2],
            "Rouge +0.1"), encoding="utf-8")
        media["a.cube"], media["b.cube"] = lut_a, lut_b

        def asset(asset_id, kind, filename):
            return {"id": asset_id, "kind": kind,
                    "sha256": hashlib.sha256(
                        media[filename].read_bytes()).hexdigest(),
                    "paths": [f"media/{filename}"]}
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo vague 2",
            "revision": 3, "settings": {"width": 180, "height": 320},
            "documents": [],
            "assets": [asset("voice_1", "audio", "voice.wav"),
                       asset("music_1", "audio", "music.wav"),
                       asset("clip_1", "video", "clip.mp4"),
                       asset("lut_a", "lut", "a.cube"),
                       asset("lut_b", "lut", "b.cube")],
            "timelines": [{"id": "tl1", "name": "Principale",
                           "clips": [{"id": "c1", "track": "V1",
                                      "asset": "clip_1",
                                      "start_ticks": 0,
                                      "duration_ticks": 2 * TICKS}]}],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ,
            {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        from yourcut.mcp.server import McpServer
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-vague2"}}})
        self.tools = CanonicalTools(self.root)

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_call(self, name, args):
        from yourcut.mcp.agent_loop import ApprovalInbox
        payload, is_error = self.call(name, args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload, request_id

    def base_args(self, key):
        return {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key}

    # -- lecture LUT -----------------------------------------------------

    def test_lut_list_et_diff(self):
        result = self.tools.call("yourcut.lut_list",
                                 {"project_id": "yc_demo"})
        self.assertEqual(result["total"], 2)
        self.assertTrue(all(lut["online"] for lut in result["luts"]))
        diff = self.tools.call(
            "yourcut.lut_diff_get",
            {"project_id": "yc_demo", "asset_id_a": "lut_a",
             "asset_id_b": "lut_b"})
        self.assertEqual(diff["a"]["size_3d"], 2)
        self.assertTrue(diff["diff"]["comparable"])
        # Rouge +0.1 sauf entrées déjà à 1 : moyenne 0.05, max 0.1.
        self.assertAlmostEqual(
            diff["diff"]["mean_abs_delta_rgb"][0], 0.05, places=6)
        self.assertAlmostEqual(
            diff["diff"]["max_abs_delta_rgb"][0], 0.1, places=6)
        self.assertEqual(diff["diff"]["mean_abs_delta_rgb"][1:], [0, 0])

    def test_ecriture_directe_refusee_sans_approbation(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.audio_normalize_create", {
                **self.base_args("direct"), "asset_id": "voice_1"})
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertFalse((self.bundle / "exports").exists())

    def test_action_impossible_aucune_demande(self):
        payload, is_error = self.call(
            "yourcut.audio_normalize_create",
            {**self.base_args("impossible"), "asset_id": "absent"})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "asset_not_found")
        self.assertFalse(
            (self.root / ".yourcut-mcp" / "pending").exists())

    # -- écritures approuvées signées, une par outil ----------------------

    def test_audio_normalize_create_approuve_et_rejeu(self):
        args = {**self.base_args("norm-1"), "asset_id": "voice_1",
                "target_lufs": -14.0}
        payload, request_id = self.approved_call(
            "yourcut.audio_normalize_create", args)
        artifact = payload["artifact"]
        produced = self.bundle / "exports" / (
            artifact["artifact_id"] + ".wav")
        self.assertTrue(produced.is_file())
        import hashlib
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                produced.read_bytes()).hexdigest(),
            artifact["sha256"])
        self.assertIsNotNone(payload["measurements"]["input_lufs"])
        self.assertAlmostEqual(
            payload["measurements"]["output_lufs"], -14.0, delta=2.0)
        # Rejeu même clé : résultat stocké, pas de ré-exécution.
        replay, is_error = self.call(
            "yourcut.audio_normalize_create",
            {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, replay)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["artifact"]["artifact_id"],
                         artifact["artifact_id"])

    def test_audio_ducking_create_approuve(self):
        payload, _ = self.approved_call(
            "yourcut.audio_ducking_create",
            {**self.base_args("duck-1"), "voice_asset_id": "voice_1",
             "music_asset_id": "music_1"})
        self.assertTrue((self.bundle / "exports" / (
            payload["artifact"]["artifact_id"] + ".wav")).is_file())
        self.assertIsNotNone(payload["measurements"]["final_lufs"])

    def test_audio_dialogue_restore_create_approuve(self):
        payload, _ = self.approved_call(
            "yourcut.audio_dialogue_restore_create",
            {**self.base_args("dial-1"), "asset_id": "voice_1",
             "hum_hz": 50})
        self.assertTrue((self.bundle / "exports" / (
            payload["artifact"]["artifact_id"] + ".wav")).is_file())
        self.assertIsNotNone(payload["measurements"]["output_lufs"])

    def test_thumbnail_generate_approuve(self):
        payload, _ = self.approved_call(
            "yourcut.thumbnail_generate",
            {**self.base_args("thumb-1"), "asset_id": "clip_1",
             "at_ms": 500, "width": 180})
        artifact = payload["artifact"]
        self.assertEqual(artifact["format"], "png")
        self.assertEqual(artifact["width"], 180)
        self.assertTrue(any(
            (self.bundle / "exports").glob("*.png")))

    def test_render_batch_create_approuve(self):
        payload, _ = self.approved_call(
            "yourcut.render_batch_create",
            {**self.base_args("batch-1"),
             "items": [{"preset_id": "yourcut-shorts"},
                       {"preset_id": "yourcut-apercu-rapide"}]})
        self.assertEqual(payload["total"], 2)
        job_ids = [job["job_id"] for job in payload["jobs"]]
        self.assertEqual(len(set(job_ids)), 2)
        for job_id in job_ids:
            self.server.jobs.cancel(job_id)



@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class RegistryToolsWave3Test(unittest.TestCase):
    """Vague 3 lecture : scopes/mètres mesurés, publish_list journal.

    Fixtures image + audio seulement (aucune vidéo produite).
    """

    def setUp(self):
        import hashlib
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        bundle = self.root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        self.bundle = bundle
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "color=c=0x2040c0:size=64x48",
             "-frames:v", "1", str(bundle / "media" / "img.png")],
            check=True, timeout=60)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "sine=frequency=440:duration=2",
             "-ar", "48000", "-ac", "2",
             str(bundle / "media" / "voice.wav")],
            check=True, timeout=60)

        def asset(asset_id, kind, filename):
            path = bundle / "media" / filename
            return {"id": asset_id, "kind": kind,
                    "sha256": hashlib.sha256(
                        path.read_bytes()).hexdigest(),
                    "paths": [f"media/{filename}"]}
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo vague 3",
            "revision": 3, "settings": {"width": 64, "height": 48},
            "documents": [],
            "assets": [asset("img_1", "image", "img.png"),
                       asset("voice_1", "audio", "voice.wav")],
            "timelines": [], "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        self.tools = CanonicalTools(self.root)

    def test_color_scope_list_mesure_image(self):
        avant = sorted(p.name for p in self.bundle.rglob("*"))
        result = self.tools.call(
            "yourcut.color_scope_list",
            {"project_id": "yc_demo", "asset_id": "img_1",
             "columns": 4})
        # Couleur unie 0x2040c0 (conversion ffmpeg ±2) : niveaux
        # constants, histogramme concentré, aucune alerte écrêtage.
        self.assertAlmostEqual(result["levels"]["b"]["mean"], 192,
                               delta=3)
        self.assertAlmostEqual(result["levels"]["r"]["mean"], 32,
                               delta=3)
        self.assertEqual(result["levels"]["clipped_white_percent"], 0)
        hist_b = result["scopes"]["histogram"]["percent"]["b"]
        self.assertAlmostEqual(sum(hist_b), 100.0, delta=0.1)
        self.assertEqual(max(hist_b), 100.0)
        self.assertEqual(len(result["scopes"]["waveform"]["mean"]), 4)
        self.assertEqual(
            len(result["scopes"]["parade"]["r"]), 4)
        self.assertGreater(
            result["scopes"]["vectorscope"]["saturation_mean"], 50)
        # Lecture seule : aucun fichier produit dans le bundle.
        self.assertEqual(sorted(p.name for p in self.bundle.rglob("*")),
                         avant)
        # at_ms sur image + asset audio : refus typés.
        with self.assertRaises(CanonicalToolError):
            self.tools.call("yourcut.color_scope_list",
                            {"project_id": "yc_demo",
                             "asset_id": "img_1", "at_ms": 100})
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.color_scope_list",
                            {"project_id": "yc_demo",
                             "asset_id": "voice_1"})
        self.assertEqual(ctx.exception.code, "asset_kind_mismatch")

    def test_audio_meter_list_mesure_fenetre(self):
        result = self.tools.call(
            "yourcut.audio_meter_list",
            {"project_id": "yc_demo", "asset_id": "voice_1",
             "start_ms": 500, "duration_ms": 1000})
        meters = {(m["name"], m["channel"]): m["value"]
                  for m in result["meters"]}
        # Sine 440 Hz stéréo : pic ≈ -21 dBFS, crête ≈ 3 dB.
        self.assertAlmostEqual(meters[("peak_dbfs", "overall")],
                               -21.07, delta=1.0)
        self.assertAlmostEqual(
            meters[("crest_factor_db", "overall")], 3.01, delta=0.5)
        self.assertIn(("peak_dbfs", 1), meters)
        self.assertIn(("peak_dbfs", 2), meters)
        self.assertIsNotNone(result["loudness"])
        self.assertAlmostEqual(meters[("integrated_lufs", "overall")],
                               result["loudness"]["input_i"], places=6)
        with self.assertRaises(CanonicalToolError):
            self.tools.call("yourcut.audio_meter_list",
                            {"project_id": "yc_demo",
                             "asset_id": "voice_1", "start_ms": 999999})
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.audio_meter_list",
                            {"project_id": "yc_demo",
                             "asset_id": "img_1"})
        self.assertEqual(ctx.exception.code, "asset_kind_mismatch")

    def test_publish_list_journal_sans_secret(self):
        # Aucun journal : liste vide honnête, rien créé.
        empty = self.tools.call("yourcut.publish_list",
                                {"project_id": "yc_demo"})
        self.assertEqual((empty["total"], empty["publications"]),
                         (0, []))
        self.assertFalse((self.bundle / "history").exists())
        from yourcut.core.journal import Journal
        from yourcut.export.publish import (
            PublishRequest, publish_preview)
        journal = Journal(self.bundle / "history" / "journal.jsonl")
        publish_preview(
            self.bundle / "media" / "voice.wav",
            PublishRequest(platform="youtube", account="nlox",
                           title="Test vague 3", visibility="private"),
            journal)
        result = self.tools.call("yourcut.publish_list",
                                 {"project_id": "yc_demo"})
        self.assertEqual(result["total"], 1)
        pub = result["publications"][0]
        self.assertEqual(pub["status"], "preview")
        self.assertEqual(pub["platform"], "youtube")
        self.assertEqual(pub["title"], "Test vague 3")
        self.assertNotIn("proof", pub)
        self.assertNotIn("nonce", pub)
        filtered = self.tools.call(
            "yourcut.publish_list",
            {"project_id": "yc_demo", "status": "done"})
        self.assertEqual(filtered["total"], 0)


if __name__ == "__main__":
    unittest.main()
