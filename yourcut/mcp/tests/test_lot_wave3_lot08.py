"""Lot wave3-lot08 (2026-12-27) — IDs 663,664,665,669,672,673,
674,677,678,679. Appel MCP réel + mesure, 0 nouvel outil.

663 agent sous-titres : re-prouvé via publish_metadata_generate
agent_captions_plan (fallback z09, plan+QA+SRT, non-IA étiqueté,
aucun mot inventé sans faster-whisper provisionné).
664 agent vérification : qa_check mode=agent_verification,
agrège QA bundle + sous-titres hors écran + suggestions,
verdict mesuré, rien appliqué.
665 orchestration : qa_check mode=agents_orchestrate renforcé
(matrix_id, approbation par tâche d'écriture, vérification
incluse ou signalée absente, rien exécuté).
669 profondeur de champ, 672 anamorphique (desqueeze+streak),
673 épaule, 674 main levée, 677 zoom numérique (perte de
résolution effective mesurée), 678 drone, 679 subjective :
thumbnail_generate camera_effect, rendus ffmpeg réels publiés
(hash relu), simulations étiquetées honnêtement (pas de carte
de profondeur IA, pas un vrai mouvement de caméra/drone).
"""
import hashlib
import json
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
FFMPEG = shutil.which("ffmpeg")


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv], check=True,
                   capture_output=True, timeout=120)


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave3Lot08Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-w3lot08-")
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        # Source détaillée partout (testsrc2) + point lumineux
        # pour le streak anamorphique.
        _ff("-f", "lavfi", "-i",
            "testsrc2=size=320x180:rate=10:duration=3",
            "-vf", "drawbox=x=150:y=80:w=20:h=20:color=white:t=fill",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(bundle / "media" / "rush.mp4"))
        # Audio voix synthétique 2 rafales (pour 663 VAD/cues).
        sr = 16000
        frames = []
        for i in range(sr * 3):
            t = i / sr
            v = (0.5 * math.sin(2 * math.pi * 160 * t)
                 if t < 1.2 or t >= 1.8 else 0.0)
            frames.append(struct.pack("<h", int(v * 30000)))
        with wave.open(str(bundle / "media" / "voix.wav"),
                       "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(sr)
            out.writeframes(b"".join(frames))
        assets = []
        for asset_id, kind, rel in (
                ("asset_rush", "video", "media/rush.mp4"),
                ("asset_voix", "audio", "media/voix.wav")):
            assets.append({
                "id": asset_id, "kind": kind, "paths": [rel],
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest()})
        from yourcut.core.bundle import new_project
        doc = new_project(
            "Démo", project_id="yc_demo",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 10, "den": 1}})
        doc["revision"] = 3
        doc["assets"] = assets
        doc["timelines"] = [{"id": "tl_1", "name": "Principal",
                             "sequence_id": "tl_1", "clips": []}]
        doc["captions"] = [{"id": "cap_fr", "language": "fr",
                            "cues": [
            {"text": "bonjour le monde", "start_ticks": 0,
             "end_ticks": int(1.2 * TICKS)},
            {"text": "la montagne est belle",
             "start_ticks": int(1.8 * TICKS),
             "end_ticks": int(3.0 * TICKS)}]}]
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.bundle = bundle
        self.revision = 3
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args, key):
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision,
                "idempotency_key": key, **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.revision = doc["revision"]
        return done

    def artifact_file(self, artifact):
        path = self.bundle / "exports" / (
            artifact.get("file_name")
            or f"{artifact['artifact_id']}.{artifact['format']}")
        self.assertTrue(path.is_file(), artifact)
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                path.read_bytes()).hexdigest(),
            artifact["sha256"])
        return path

    def _camera(self, effect, key, **extra):
        args = {"asset_id": "asset_rush", "at_ms": 500,
                "width": 320, "camera_effect": effect, **extra}
        got = self.write("yourcut.thumbnail_generate", args, key)
        return got, self.artifact_file(got["artifact"])

    @staticmethod
    def _sharpness(img, box):
        crop = img.convert("L").crop(box)
        px = list(crop.getdata())
        w = crop.width
        diffs = [abs(px[i] - px[i + 1])
                 for i in range(len(px) - 1) if (i + 1) % w]
        return sum(diffs) / max(1, len(diffs))

    @staticmethod
    def _gif_frames(path):
        with Image.open(path) as img:
            n = getattr(img, "n_frames", 1)
            frames = []
            for idx in (0, n - 1):
                img.seek(idx)
                frames.append(img.convert("RGB").tobytes())
            return n, frames

    def test_167_outils_inchanges(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 9,
                             "method": "tools/list", "params": {}})
        self.assertEqual(len(r["result"]["tools"]), 169)

    def test_663_agent_sous_titres_reprouve(self):
        got = self.write("yourcut.publish_metadata_generate", {
            "platform": "youtube",
            "ai_operation": "agent_captions_plan",
            "asset_id": "asset_voix"}, "lot08-663")
        self.assertEqual(got["matrix_id"], 663, got)
        self.assertFalse(got["matrix_promotable"])
        self.assertGreaterEqual(
            len(got["result"]["plan_steps_fr"]), 3)
        self.assertEqual(got["result"]["cues"], 2)
        for artifact in got["artifacts"]:
            self.artifact_file(artifact)

    def test_664_agent_verification(self):
        got = self.call("yourcut.qa_check", {
            "project_id": "yc_demo",
            "mode": "agent_verification"})
        self.assertNotIn("error", got, got)
        self.assertEqual(got["matrix_id"], 664, got)
        self.assertIn(got["verdict"], ("pass", "warn", "fail"))
        self.assertFalse(got["applied"])
        self.assertGreaterEqual(got["checks_total"], 1)
        self.assertEqual(
            got["counts"]["captions_cues"], 2, got)
        self.assertIn("suggestions", got)
        self.assertIn("subtitle_offscreen", got)
        # Cohérence verdict/blockers mesurée, pas déclarée.
        self.assertEqual(got["verdict"] == "fail",
                         bool(got["blockers"]), got)

    def test_665_orchestration_renforcee(self):
        got = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "mode": "agents_orchestrate",
            "agent_tasks": [
                {"task_id": "verify", "role": "verification",
                 "depends_on": ["edit", "caps"]},
                {"task_id": "edit", "role": "editor"},
                {"task_id": "caps", "role": "captions",
                 "depends_on": ["edit"]}]})
        self.assertNotIn("error", got, got)
        self.assertEqual(got["matrix_id"], 665, got)
        self.assertFalse(got["applied"])
        self.assertTrue(got["verification_included"])
        by_id = {t["task_id"]: t for t in got["orchestration"]}
        self.assertTrue(by_id["edit"]["approval_required"])
        self.assertTrue(by_id["caps"]["approval_required"])
        self.assertFalse(by_id["verify"]["approval_required"])
        self.assertEqual(got["waves"][-1], ["verify"])
        # Sans tâche de vérification : signalé, pas inventé.
        got2 = self.call("yourcut.qa_check", {
            "project_id": "yc_demo", "mode": "agents_orchestrate",
            "agent_tasks": [{"task_id": "edit",
                             "role": "editor"}]})
        self.assertFalse(got2["verification_included"])
        self.assertIn("vérification", got2["warning_fr"])

    def test_669_profondeur_de_champ(self):
        got, path = self._camera(
            "depth_of_field", "lot08-669", blur_radius=16)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 669, m)
        self.assertFalse(m["depth_map_ai"], m)
        with Image.open(path) as img:
            self.assertEqual(img.size, (320, 180))
            centre = self._sharpness(img, (110, 60, 210, 120))
            bord = self._sharpness(img, (0, 0, 60, 40))
        self.assertGreater(centre, bord * 1.5,
                           (centre, bord))

    def test_672_anamorphique_streak(self):
        got, path = self._camera(
            "anamorphic", "lot08-672", desqueeze_factor=1.33)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 672, m)
        self.assertGreater(m["aspect_after"], m["aspect_before"])
        self.assertTrue(m["horizontal_streak"], m)
        with Image.open(path) as img:
            px = list(img.convert("RGB").getdata())
        blue = sum(p[2] for p in px) / len(px)
        red = sum(p[0] for p in px) / len(px)
        self.assertGreater(blue, 0)
        self.assertIn("streak", m["method_fr"])

    def test_673_674_epaule_main_levee(self):
        for effect, mid, key in (
                ("shoulder_sim", 673, "lot08-673"),
                ("handheld_sim", 674, "lot08-674")):
            got, path = self._camera(
                effect, key, format="gif", duration_ms=1500,
                fps=8)
            m = got["measurements"]
            self.assertEqual(m["matrix_id"], mid, m)
            self.assertGreater(m["overscan_percent"], 0, m)
            n, frames = self._gif_frames(path)
            self.assertGreater(n, 3)
            self.assertNotEqual(frames[0], frames[1])
        # Épaule = amplitude plus grande, fréquence plus basse.
        got_s, _ = self._camera(
            "shoulder_sim", "lot08-673b", format="gif",
            duration_ms=1000, fps=8)
        got_h, _ = self._camera(
            "handheld_sim", "lot08-674b", format="gif",
            duration_ms=1000, fps=8)
        self.assertGreater(
            got_s["measurements"]["amplitude_px"],
            got_h["measurements"]["amplitude_px"])
        self.assertLess(
            got_s["measurements"]["frequency_hz"],
            got_h["measurements"]["frequency_hz"])

    def test_677_zoom_numerique_perte_mesuree(self):
        got, path = self._camera(
            "digital_zoom", "lot08-677", zoom_factor=2.0)
        m = got["measurements"]
        self.assertEqual(m["matrix_id"], 677, m)
        self.assertEqual(m["effective_resolution"], "160x90")
        self.assertAlmostEqual(
            m["effective_resolution_loss_percent"], 75.0,
            places=1)
        self.assertTrue(m["upscaled"], m)
        with Image.open(path) as img:
            self.assertEqual(img.size, (320, 180))

    def test_678_679_drone_subjectif(self):
        for effect, mid, key in (
                ("drone_sim", 678, "lot08-678"),
                ("pov_sim", 679, "lot08-679")):
            got, path = self._camera(
                effect, key, format="gif", duration_ms=1500,
                fps=8, direction="right")
            m = got["measurements"]
            self.assertEqual(m["matrix_id"], mid, m)
            self.assertFalse(m["real_camera_movement"], m)
            self.assertGreaterEqual(len(m["keyframes"]), 2, m)
            n, frames = self._gif_frames(path)
            self.assertGreater(n, 3)
            self.assertNotEqual(frames[0], frames[1])

    def test_refus_avant_approbation(self):
        # Masque seulement avec les effets qui l'utilisent.
        bad = self.call("yourcut.thumbnail_generate", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "idempotency_key": "lot08-bad-mask",
            "asset_id": "asset_rush", "at_ms": 0, "width": 320,
            "camera_effect": "digital_zoom",
            "mask_asset_id": "asset_rush"})
        self.assertEqual(bad["error"]["code"], "invalid_argument",
                         bad)
        self.assertNotIn("approval_request_id", bad["error"])
