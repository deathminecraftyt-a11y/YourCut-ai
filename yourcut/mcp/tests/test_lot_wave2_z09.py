"""Lot wave2-z09 (2026-12-27) — IDs 532-536, 557, 559, 560,
569, 570, 608, 609, 624-629, 643, 653, 663.

Fallback local réel mesurable sans modèle externe (séparation
spectrale STFT/HPSS numpy, VAD énergie, diarisation par
regroupement spectral éphémère, régions peau/saillantes par
composantes connexes, inpainting par diffusion, doublage
dictionnaire+flite), étiqueté honnêtement non-IA, via l'outil
MCP existant yourcut.publish_metadata_generate (0 nouvel outil).
Bloqués honnêtes (refus typé avant approbation, aucun artefact) :
557/559 transcription/reconnaissance (faster-whisper absent),
609 lip-sync, 625 reconnaissance personnes (biométrie),
626 émotions. 628 mouvements déjà prouvé (lot 33) re-vérifié.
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

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _make_mix(path):
    """Stéréo 4 s : voix centre (120 Hz puis 240 Hz, rafales),
    musique latérale (accords L/R différents), clics percussifs."""
    sr = 16000
    frames = []
    for i in range(sr * 4):
        t = i / sr
        voice = 0.0
        if t < 1.6:
            voice = 0.5 * math.sin(2 * math.pi * 120 * t) \
                + 0.25 * math.sin(2 * math.pi * 240 * t)
        elif t >= 2.2:
            voice = 0.5 * math.sin(2 * math.pi * 240 * t) \
                + 0.25 * math.sin(2 * math.pi * 480 * t)
        music_l = 0.18 * math.sin(2 * math.pi * 523 * t) \
            + 0.10 * math.sin(2 * math.pi * 3000 * t)
        music_r = 0.18 * math.sin(2 * math.pi * 659 * t) \
            - 0.10 * math.sin(2 * math.pi * 3000 * t)
        click = 0.7 if i % (sr // 2) < 40 else 0.0
        left = max(-1.0, min(1.0, voice + music_l + click))
        right = max(-1.0, min(1.0, voice + music_r + click))
        frames.append(struct.pack("<hh", int(left * 30000),
                                  int(right * 30000)))
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(b"".join(frames))


def _bundle(root):
    from PIL import Image, ImageDraw
    bundle = Path(root) / "demo.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    _make_mix(media / "mix.wav")
    img = Image.new("RGB", (320, 180), (30, 60, 140))
    draw = ImageDraw.Draw(img)
    draw.ellipse([120, 30, 200, 140], fill=(232, 190, 160))
    draw.rectangle([240, 110, 300, 160], fill=(220, 40, 40))
    img.save(media / "scene.png")
    frames = media / "frames"
    frames.mkdir()
    for i in range(30):
        frame = Image.new("RGB", (320, 180), (32, 64, 96))
        ImageDraw.Draw(frame).rectangle(
            [20 + 8 * i, 70, 60 + 8 * i, 110],
            fill=(255, 255, 255))
        frame.save(frames / f"f{i:04d}.png")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-framerate", "10",
         "-i", str(frames / "f%04d.png"),
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(media / "move.mp4")],
        check=True, capture_output=True)
    shutil.rmtree(frames)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i",
         str(media / "move.mp4"), "-i", str(media / "mix.wav"),
         "-shortest", "-c:v", "copy", "-c:a", "aac",
         str(media / "film.mp4")],
        check=True, capture_output=True)

    def asset(asset_id, name, rel, kind):
        path = bundle / rel
        return {"id": asset_id, "kind": kind, "name": name,
                "sha256": hashlib.sha256(
                    path.read_bytes()).hexdigest(),
                "paths": [rel]}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2Z09", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [
            asset("asset_mix", "mix", "media/mix.wav", "audio"),
            asset("asset_img", "scene", "media/scene.png", "image"),
            asset("asset_v", "move", "media/move.mp4", "video"),
            asset("asset_film", "film", "media/film.mp4", "video"),
        ],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": []}],
        "effects": [],
        "captions": [{"id": "cap_fr", "language": "fr", "cues": [
            {"text": "bonjour le monde",
             "start_ticks": 0, "end_ticks": int(1.6 * TICKS)},
            {"text": "la montagne est belle",
             "start_ticks": int(2.2 * TICKS),
             "end_ticks": int(4.0 * TICKS)}]}],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class _Mcp:
    def __init__(self, root, bundle):
        self.root = Path(root)
        self.bundle = bundle
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def revision(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))["revision"]

    def exports_count(self):
        exports = self.bundle / "exports"
        return len(list(exports.iterdir())) \
            if exports.is_dir() else 0

    def args(self, operation, key, **extra):
        return {"project_id": "yc_demo", "platform": "youtube",
                "ai_operation": operation,
                "expected_revision": self.revision(),
                "idempotency_key": f"z09-{key}", **extra}

    def approved(self, operation, key, **extra):
        args = self.args(operation, key, **extra)
        payload, err = self.call(
            "yourcut.publish_metadata_generate", args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, err = self.call(
            "yourcut.publish_metadata_generate",
            {**args, "approval_request_id": req})
        assert not err, payload
        return payload

    def refused(self, operation, key, code, **extra):
        rev, exp = self.revision(), self.exports_count()
        payload, err = self.call(
            "yourcut.publish_metadata_generate",
            self.args(operation, key, **extra))
        assert err, payload
        assert payload["error"]["code"] == code, payload
        assert "approval_request_id" not in payload["error"]
        assert self.revision() == rev
        assert self.exports_count() == exp
        return payload

    def artifact_path(self, artifact):
        path = self.bundle / "exports" / (
            artifact.get("file_name")
            or artifact["artifact_id"] + "." + artifact["format"])
        assert path.is_file(), artifact
        assert "sha256:" + hashlib.sha256(
            path.read_bytes()).hexdigest() == artifact["sha256"]
        return path

    def check_common(self, payload, matrix_id):
        assert payload["matrix_id"] == matrix_id, payload
        assert payload["fallback_local_reel"] is True, payload
        assert payload["promotable_fallback_local"] is True
        assert payload["matrix_promotable"] is False
        assert payload["algorithm"]["kind"] == \
            "deterministe_local_non_ia"
        assert payload["algorithm"]["cloud"] is False
        assert payload["algorithm"]["llm"] is False
        assert payload["algorithm"][
            "separate_ai_engine_present"] is False
        assert payload["published"] is False
        assert payload["limits_fr"]
        assert len(payload["artifacts"]) >= 2, payload
        for artifact in payload["artifacts"]:
            self.artifact_path(artifact)

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Z09Test(unittest.TestCase):
    def test_fallbacks_et_refus_z09(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root, bundle)
            try:
                r = mcp.srv.handle({"jsonrpc": "2.0", "id": 999,
                                    "method": "tools/list",
                                    "params": {}})
                names = [t["name"] for t in r["result"]["tools"]]
                self.assertEqual(len(names), 169, names)

                # --- Bloqués honnêtes, refus avant approbation.
                for op, mid in (("ai_lipsync_create", 609),
                                ("people_recognize", 625),
                                ("emotion_detect", 626)):
                    payload = mcp.refused(
                        op, str(mid), "separate_engine_unavailable",
                        asset_id="asset_film")
                    self.assertIn(str(mid),
                                  payload["error"]["message"])
                # 557/559 : outil captions_generate existant,
                # moteur faster-whisper absent = refus typé.
                for task in ("transcribe", "speech_recognize"):
                    payload, err = mcp.call(
                        "yourcut.captions_generate",
                        {"project_id": "yc_demo",
                         "asset_id": "asset_mix", "task": task,
                         "expected_revision": mcp.revision(),
                         "idempotency_key": f"z09-{task}"})
                    self.assertTrue(err, payload)
                    self.assertEqual(
                        payload["error"]["code"],
                        "engine_unavailable", payload)
                    self.assertNotIn("approval_request_id",
                                     payload["error"])

                # --- Séparation spectrale 532/653 : stems WAV
                # réels, reconstruction mesurée proche de la source.
                for op, mid, n_stems in (
                        ("audio_separate_voice_music", 532, 2),
                        ("audio_separate_sources", 653, 4),
                        ("audio_separate_instruments", 533, 4)):
                    res = mcp.approved(op, str(mid),
                                       asset_id="asset_mix")
                    mcp.check_common(res, mid)
                    stems = res["result"]["stems"]
                    self.assertEqual(len(stems), n_stems, res)
                    for stem in stems:
                        self.assertGreater(stem["rms"], 0.001, stem)
                        self.assertGreater(stem["duration_s"], 3.5)
                    self.assertLess(
                        res["result"]["reconstruction_rel_error"],
                        0.35, res["result"])
                # 532 : la voix centre est plus concentrée dans le
                # stem voix que dans le stem musique (mesure).
                res = mcp.approved("audio_separate_voice_music",
                                   "532b", asset_id="asset_mix")
                stems = {s["name"]: s
                         for s in res["result"]["stems"]}
                self.assertGreater(stems["voix"]["center_ratio"],
                                   stems["musique"]["center_ratio"])

                # --- Extractions 534/535/536 : WAV mesurés.
                for op, mid in (("audio_extract_voice", 534),
                                ("audio_extract_music", 535),
                                ("audio_extract_sfx", 536)):
                    res = mcp.approved(op, str(mid),
                                       asset_id="asset_mix")
                    mcp.check_common(res, mid)
                    self.assertGreater(
                        res["result"]["stems"][0]["rms"], 0.001)
                    self.assertEqual(
                        res["artifact"]["format"], "wav")

                # --- 560 diarisation locale : 2 locuteurs
                # regroupés, segments horodatés, pas d'identité.
                res = mcp.approved("speaker_diarize_local", "560",
                                   asset_id="asset_mix", limit=2)
                mcp.check_common(res, 560)
                speakers = {s["speaker"]
                            for s in res["result"]["segments"]}
                self.assertEqual(len(speakers), 2, res["result"])
                self.assertGreater(
                    res["result"]["centroid_distance"], 0.1)
                self.assertFalse(
                    res["result"]["biometric_template_stored"])

                # --- 569/570/663 sous-titres locaux : SRT réel.
                res = mcp.approved("captions_generate_local", "569",
                                   asset_id="asset_mix")
                mcp.check_common(res, 569)
                srt = mcp.artifact_path(
                    res["artifact"]).read_text(encoding="utf-8")
                self.assertIn("-->", srt)
                self.assertIn("bonjour", srt.lower())
                self.assertEqual(res["result"]["cues"], 2)
                res = mcp.approved("captions_auto_local", "570",
                                   asset_id="asset_mix")
                mcp.check_common(res, 570)
                self.assertGreaterEqual(res["result"]["cues"], 2)
                self.assertIn("transcrire",
                              res["result"]["text_source_fr"])
                res = mcp.approved("agent_captions_plan", "663",
                                   asset_id="asset_mix")
                mcp.check_common(res, 663)
                self.assertGreaterEqual(
                    len(res["result"]["plan_steps_fr"]), 3)
                self.assertIn("qa", res["result"])

                # --- 608 doublage : MP4 doublé flite mesuré.
                res = mcp.approved(
                    "ai_dubbing_create", "608",
                    asset_id="asset_film",
                    source_language="fr", target_language="en")
                mcp.check_common(res, 608)
                self.assertEqual(res["artifact"]["format"], "mp4")
                self.assertGreater(
                    res["result"]["translation_coverage"], 0.3)
                self.assertGreater(
                    res["result"]["dubbed_rms"], 0.001)
                self.assertGreater(
                    res["result"]["output"]["duration_s"], 2.5)

                # --- 624/627 régions locales annotées mesurées.
                res = mcp.approved("face_candidates_local", "624",
                                   asset_id="asset_img")
                mcp.check_common(res, 624)
                self.assertGreaterEqual(
                    len(res["result"]["candidates"]), 1, res)
                box = res["result"]["candidates"][0]["box"]
                self.assertLess(abs(box["x"] - 120), 25, box)
                res = mcp.approved("objects_regions_local", "627",
                                   asset_id="asset_img")
                mcp.check_common(res, 627)
                self.assertGreaterEqual(
                    len(res["result"]["regions"]), 2, res)

                # --- 628 mouvements (déjà prouvé lot 33).
                res = mcp.approved("motion_detect", "628",
                                   asset_id="asset_v")
                self.assertEqual(res["matrix_id"], 628, res)

                # --- 629 activité/actions heuristiques mesurées.
                res = mcp.approved("actions_activity_local", "629",
                                   asset_id="asset_v")
                mcp.check_common(res, 629)
                self.assertGreater(
                    res["result"]["mean_motion"], 0.001)
                self.assertTrue(res["result"]["segments"])

                # --- 643 remplissage par diffusion : boîte
                # remplie, extérieur strictement inchangé.
                res = mcp.approved(
                    "generative_fill_local", "643", asset_id="asset_img",
                    box_x=240, box_y=110, box_w=60, box_h=50)
                mcp.check_common(res, 643)
                self.assertGreater(
                    res["result"]["inside_mean_abs_diff"], 5)
                self.assertEqual(
                    res["result"]["outside_mean_abs_diff"], 0.0)
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
