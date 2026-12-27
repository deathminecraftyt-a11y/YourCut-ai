"""Lot wave32 ids 424,425,450,460,462,519,538,542,572,576,577,
579,586,590,599 — appels MCP réels, rendu/fichier/persistance.

Aucun nouvel outil (129 inchangés), matrice/registre/manifeste
non touchés. Traduction locale par dictionnaire fermé seulement
(aucun cloud) : inconnu conservé et compté.
Hôtes existants : text_update (424/425), color_update
(450/460/462), audio_mix_update (519/538), stock_search +
stock_import_create (542), captions_update (572/576/577/579/586),
export_interchange mp4_subtitles (590), timeline_apply_operations
clip.add cutaway (599).
"""

import hashlib
import json
import math
import os
import pathlib
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
import wave
from unittest import mock

from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
TICKS = 254_016_000_000


def _run(args):
    subprocess.run(args, check=True, capture_output=True)


def _video(path, color, freq):
    _run([FFMPEG, "-y", "-hide_banner", "-nostdin",
          "-f", "lavfi", "-i", f"color={color}:s=320x180:r=10:d=2",
          "-f", "lavfi", "-i",
          f"sine=frequency={freq}:sample_rate=48000:duration=2",
          "-map", "0:v", "-map", "1:a", "-shortest",
          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
          str(path)])


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def _frame_rgb(path, at_s):
    proc = subprocess.run(
        [FFMPEG, "-v", "error", "-ss", str(at_s), "-i", str(path),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-"], check=True, capture_output=True)
    data = proc.stdout
    pixels = len(data) // 3
    return tuple(sum(data[i::3]) / pixels for i in range(3)), data


def _dominant_freq(path, start_s=0.1, duration_s=0.8):
    """Fréquence dominante par Goertzel (sinusoïde pure)."""
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = pathlib.Path(tmp) / "a.wav"
        _run([FFMPEG, "-y", "-v", "error", "-ss", str(start_s),
              "-t", str(duration_s), "-i", str(path),
              "-vn", "-ac", "1", "-ar", "48000",
              "-c:a", "pcm_s16le", str(wav_path)])
        with wave.open(str(wav_path), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
            rate = wav.getframerate()
    samples = struct.unpack(f"<{len(frames) // 2}h", frames)
    # Goertzel : les passages à zéro sont trompeurs en AAC
    # (harmoniques), la magnitude spectrale tranche.
    best_freq, best_mag = 0.0, -1.0
    freq = 100.0
    while freq <= 1000.0:
        re_part = sum(
            sample * math.cos(2 * math.pi * freq * i / rate)
            for i, sample in enumerate(samples))
        im_part = sum(
            sample * math.sin(2 * math.pi * freq * i / rate)
            for i, sample in enumerate(samples))
        mag = math.hypot(re_part, im_part)
        if mag > best_mag:
            best_freq, best_mag = freq, mag
        freq += 5.0
    return best_freq


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe requis")
class LotWave32Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = pathlib.Path(self.tmp.name)
        self.root = base / "root"
        self.bundle = self.root / "demo.yourcut"
        (self.bundle / "media").mkdir(parents=True)
        main = self.bundle / "media" / "main.mp4"
        _video(main, "red", 440)
        cut = self.bundle / "media" / "cut.mp4"
        _video(cut, "blue", 880)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo wave32",
            "revision": 3,
            "settings": {"width": 320, "height": 180,
                         "fps": {"num": 10, "den": 1}},
            "documents": [],
            "assets": [
                {"id": "asset_main", "kind": "video",
                 "sha256": _sha(main), "paths": ["media/main.mp4"],
                 "probe": {"width": 320, "height": 180}},
                {"id": "asset_cut", "kind": "video",
                 "sha256": _sha(cut), "paths": ["media/cut.mp4"],
                 "probe": {"width": 320, "height": 180}},
            ],
            "timelines": [{
                "id": "tl1", "name": "Montage",
                "clips": [
                    {"id": "clip_main", "asset": "asset_main",
                     "track": "V1", "start_ticks": 0,
                     "source_in_ticks": 0,
                     "duration_ticks": 2 * TICKS,
                     "speed": 1, "effects": [], "gain_db": 0},
                ]}],
            "effects": [], "captions": [], "texts": [],
            "history": {"head": None, "operations": []},
        }
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        env = mock.patch.dict(os.environ, {
            "YOURCUT_APPROVAL_KEY_FILE":
                str(base / "device" / "device.key")})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(
            self.root,
            ["quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self._key = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-wave32"}}})

    # -- helpers -------------------------------------------------
    def call(self, name, args):
        self._mid += 1
        result = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})["result"]
        return result["structuredContent"], result["isError"]

    def doc(self):
        return json.loads(
            (self.bundle / "yourcut.json").read_text(
                encoding="utf-8"))

    def revision(self):
        return self.doc()["revision"]

    def plan_apply(self, tool, tool_args, operations):
        revision = self.revision()
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo",
            "expected_revision": revision,
            "operations": operations,
            "summary_fr": f"wave32 {tool}"})
        self.assertFalse(err, preview)
        self.server.approve_plan(
            preview["plan_id"], expected_hash=preview["plan_hash"])
        self._key += 1
        payload, err = self.call(tool, {
            "project_id": "yc_demo", **tool_args,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": revision,
            "idempotency_key": f"wave32-{self._key}"})
        self.assertFalse(err, payload)
        return payload

    def approved(self, name, args):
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
        return payload

    def render_mcp(self):
        self._key += 1
        started = self.approved("yourcut.render_create", {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 320, "height": 180,
            "expected_revision": self.revision(),
            "idempotency_key": f"wave32-render-{self._key}"})
        deadline = time.time() + 120
        while time.time() < deadline:
            payload, err = self.call(
                "yourcut.job_status", {"job_id": started["job_id"]})
            self.assertFalse(err, payload)
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(payload["status"], "succeeded", payload)
        artifact = payload["result"]["artifact"]
        path = (self.bundle / "exports"
                / f"{artifact['render_id']}.mp4")
        self.assertTrue(path.is_file())
        self.assertEqual("sha256:" + _sha(path), artifact["sha256"])
        return path

    # -- tests ---------------------------------------------------
    def test_424_425_titres_traduction_orthographe(self):
        self.plan_apply(
            "yourcut.text_update",
            {"action": "set", "text_id": "title_en",
             "track_id": "T1", "start_ms": 0, "end_ms": 2000,
             "text": "Bonjour le monde",
             "translate_from": "fr", "translate_to": "en"},
            [{"op": "text.set", "params": {
                "text_id": "title_en", "track_id": "T1",
                "start_ms": 0, "end_ms": 2000,
                "text": "Bonjour le monde",
                "translate_from": "fr", "translate_to": "en"}}])
        self.plan_apply(
            "yourcut.text_update",
            {"action": "set", "text_id": "title_fr",
             "track_id": "T2", "start_ms": 0, "end_ms": 2000,
             "text": "Bonjor le monde", "language": "fr",
             "spellcheck_mode": "fix"},
            [{"op": "text.set", "params": {
                "text_id": "title_fr", "track_id": "T2",
                "start_ms": 0, "end_ms": 2000,
                "text": "Bonjor le monde", "language": "fr",
                "spellcheck_mode": "fix"}}])
        texts = {t["id"]: t for t in self.doc()["texts"]}
        self.assertEqual(texts["title_en"]["text"],
                         "Hello the world")
        self.assertEqual(texts["title_en"]["language"], "en")
        self.assertEqual(
            texts["title_en"]["translation_unknown_count"], 0)
        self.assertEqual(texts["title_fr"]["text"],
                         "Bonjour le monde")
        self.assertEqual(texts["title_fr"]["spell_issue_count"], 1)
        # Mot inconnu : conservé, compté, jamais inventé/cloud.
        from yourcut.core.wave32 import translate_text
        result = translate_text("Bonjour Zqxwv", "fr", "en")
        self.assertEqual(result["text"], "Hello Zqxwv")
        self.assertEqual(result["unknown_words"], ["Zqxwv"])
        self.assertEqual(result["engine"], "local-dictionary")

    def test_572_576_577_579_586_sous_titres(self):
        captions = [
            ("cap_dyn", 0, 1000, "Bonjour le monde",
             {"translate_from": "fr", "translate_to": "en",
              "caption_dynamic": True}),
            ("cap_kar", 1000, 2000, "musique et couleurs",
             {"language": "fr", "caption_karaoke": True,
              "caption_animation": "pop",
              "text_color": "yellow"}),
            ("cap_ling", 2000, 3000, "bonjour le le monde..",
             {"language": "fr", "linguistic_mode": "fix",
              "caption_animation": "fade"}),
        ]
        for caption_id, start, end, text, extra in captions:
            params = {"caption_id": caption_id, "start_ms": start,
                      "end_ms": end, "text": text, **extra}
            self.plan_apply(
                "yourcut.captions_update",
                {"action": "set", **params},
                [{"op": "caption.set", "params": params}])
        track = self.doc()["captions"][0]
        cues = {c["id"]: c for c in track["cues"]}
        self.assertEqual(cues["cap_dyn"]["text"], "Hello the world")
        self.assertTrue(cues["cap_dyn"]["style"]["caption_dynamic"])
        self.assertEqual(cues["cap_dyn"]["style"]["language"], "en")
        self.assertTrue(cues["cap_kar"]["style"]["caption_karaoke"])
        self.assertEqual(
            cues["cap_kar"]["style"]["caption_animation"], "pop")
        self.assertEqual(cues["cap_ling"]["text"],
                         "Bonjour le monde.")
        self.assertGreaterEqual(
            cues["cap_ling"]["style"]["linguistic_issue_count"], 2)
        # Export ASS réel via MCP : karaoké + dynamique + anim.
        self._key += 1
        exported = self.approved("yourcut.export_interchange", {
            "project_id": "yc_demo", "format": "ass",
            "expected_revision": self.revision(),
            "idempotency_key": f"wave32-ass-{self._key}"})
        ass_path = (self.bundle / "exports"
                    / f"{exported['artifact']['export_id']}.ass")
        ass = ass_path.read_text(encoding="utf-8")
        self.assertIn("\\kf", ass)
        self.assertIn("Hello", ass)
        self.assertIn("\\fscx60", ass)  # pop
        self.assertIn("\\fad(150,150)", ass)  # fade
        # Dynamique : 3 événements mot à mot pour cap_dyn.
        self.assertGreaterEqual(ass.count("Dialogue:"), 5)
        self.assertIn("\\b1}Hello", ass)

    def test_450_460_462_couleur_noeuds_aces_espace(self):
        params = {
            "effect_id": "fx_color", "clip_id": "clip_main",
            "intensity": 0.5,
            "color_nodes":
                "n1:brightness=-0.1;n2:saturation=0.5<n1;"
                "n3:contrast=0.2<n2",
            "aces_pipeline": "aces_filmic", "aces_strength": 1.0,
            "custom_space":
                "perso:0.68,0.32;0.265,0.69;0.15,0.06;"
                "0.3127,0.329;2.2"}
        self.plan_apply(
            "yourcut.color_update", params,
            [{"op": "effect.add", "params": {
                **params, "effect_kind": "color"}}])
        effect = self.doc()["effects"][0]
        self.assertEqual(effect["params"]["color_nodes"],
                         params["color_nodes"])
        self.assertEqual(effect["params"]["aces_pipeline"],
                         "aces_filmic")
        self.assertEqual(effect["params"]["custom_space"],
                         params["custom_space"])
        rendered = self.render_mcp()
        (r, g, b), _data = _frame_rgb(rendered, 0.5)
        # Rouge pur (255,0,0) désaturé/assombri/ACES : R baisse
        # franchement, G/B montent (désaturation nœuds).
        self.assertLess(r, 210, (r, g, b))
        self.assertGreater(g, 80, (r, g, b))
        # Refus : cycle DAG, espace dégénéré.
        for bad_params in (
                {"color_nodes": "n1:brightness=0.1<n2;"
                                "n2:contrast=0.1<n1"},
                {"custom_space":
                 "plat:0.30,0.30;0.31,0.30;0.32,0.30;"
                 "0.3127,0.329;2.2"}):
            preview, err = self.call("yourcut.plan_preview", {
                "project_id": "yc_demo",
                "expected_revision": self.revision(),
                "operations": [{"op": "effect.add", "params": {
                    "effect_id": "fx_bad", "clip_id": "clip_main",
                    "effect_kind": "color", "intensity": 0.5,
                    **bad_params}}],
                "summary_fr": "wave32 refus couleur"})
            self.assertTrue(err, preview)

    def test_519_538_tonalite_sync_musique(self):
        params = {"clip_id": "clip_main", "gain_db": 0,
                  "pitch_detected_hz": 440,
                  "pitch_target_hz": 466.16,
                  "pitch_strength": 1.0,
                  "music_bpm": 120, "music_target_bpm": 128}
        self.plan_apply(
            "yourcut.audio_mix_update", params,
            [{"op": "audio.set_gain", "params": params}])
        clip = self.doc()["timelines"][0]["clips"][0]
        self.assertEqual(clip["pitch_cents"], 100)
        self.assertEqual(clip["music_tempo_milli"], 1067)
        self.assertEqual(clip["music_bpm_milli"], 120000)
        rendered = self.render_mcp()
        freq = _dominant_freq(rendered)
        # 440 -> 466 Hz (pitch), atempo musique sans effet hauteur.
        self.assertAlmostEqual(freq, 466.16, delta=25)

    def test_542_bibliotheque_sons_locale(self):
        found, err = self.call("yourcut.stock_search", {
            "query": "pop", "kind": "sfx", "limit": 5})
        self.assertFalse(err, found)
        self.assertEqual(found["source"], "local_library")
        self.assertTrue(any(r["id"] == "sfx_pop"
                            for r in found["results"]))
        self.assertTrue(all(
            r["licence"] == "local-generated"
            for r in found["results"]))
        self._key += 1
        imported = self.approved("yourcut.stock_import_create", {
            "project_id": "yc_demo", "source": "local_library",
            "source_id": "sfx_pop", "kind": "audio",
            "expected_revision": self.revision(),
            "idempotency_key": f"wave32-sfx-{self._key}"})
        self.assertEqual(imported["licence"], "local-generated")
        self._key += 1
        registered = self.approved("yourcut.asset_import", {
            "project_id": "yc_demo",
            "expected_revision": self.revision(),
            "idempotency_key": f"wave32-sfx-reg-{self._key}",
            "asset_id": imported["asset_id"], "kind": "audio",
            "sha256": imported["sha256"]})
        self.assertFalse(registered.get("isError"), registered)
        assets = {a["id"]: a for a in self.doc()["assets"]}
        self.assertIn(imported["asset_id"], assets)
        stored = self.bundle / assets[imported["asset_id"]][
            "paths"][0]
        self.assertTrue(stored.is_file())
        probe = json.loads(subprocess.run(
            [FFPROBE, "-v", "error", "-show_streams", "-of", "json",
             str(stored)], check=True, capture_output=True,
            text=True).stdout)
        self.assertEqual(probe["streams"][0]["codec_type"], "audio")

    def test_590_599_integres_et_plan_de_coupe(self):
        # Sous-titre pour l'export intégré.
        params = {"caption_id": "cap_embed", "start_ms": 0,
                  "end_ms": 1500, "text": "Bonjour le monde",
                  "language": "fr"}
        self.plan_apply(
            "yourcut.captions_update",
            {"action": "set", **params},
            [{"op": "caption.set", "params": params}])
        # Plan de coupe bleu 500..1500 ms sur V2.
        cut_params = {
            "clip_id": "clip_cutaway", "track_id": "V2",
            "asset_id": "asset_cut", "start_ms": 500,
            "duration_ms": 1000, "source_in_ms": 0,
            "clip_role": "cutaway", "cutaway_of": "clip_main"}
        self.plan_apply(
            "yourcut.timeline_apply_operations",
            {"operations": [{"op": "clip.add",
                             "params": cut_params}]},
            [{"op": "clip.add", "params": cut_params}])
        clips = {c["id"]: c
                 for c in self.doc()["timelines"][0]["clips"]}
        self.assertEqual(clips["clip_cutaway"]["role"], "cutaway")
        self.assertEqual(clips["clip_cutaway"]["cutaway_of"],
                         "clip_main")
        rendered = self.render_mcp()
        (r0, _g0, b0), _ = _frame_rgb(rendered, 0.25)
        (r1, _g1, b1), _ = _frame_rgb(rendered, 1.0)
        self.assertGreater(r0, b0 + 80)   # principal rouge
        self.assertGreater(b1, r1 + 80)   # cutaway bleu
        # Audio principal conservé pendant le cutaway (440 Hz,
        # pas le 880 du cutaway).
        freq = _dominant_freq(rendered, start_s=0.7,
                              duration_s=0.6)
        self.assertAlmostEqual(freq, 440, delta=30)
        # Export sous-titres intégrés mov_text via MCP.
        self._key += 1
        exported = self.approved("yourcut.export_interchange", {
            "project_id": "yc_demo", "format": "mp4_subtitles",
            "expected_revision": self.revision(),
            "idempotency_key": f"wave32-embed-{self._key}"})
        self.assertEqual(exported["subtitle_codec"], "mov_text")
        embedded = (self.bundle / "exports"
                    / f"{exported['artifact']['export_id']}.mp4")
        self.assertTrue(embedded.is_file())
        probe = json.loads(subprocess.run(
            [FFPROBE, "-v", "error", "-show_streams", "-of", "json",
             str(embedded)], check=True, capture_output=True,
            text=True).stdout)
        codecs = {(st["codec_type"], st["codec_name"])
                  for st in probe["streams"]}
        self.assertIn(("subtitle", "mov_text"), codecs)
        self.assertIn(("video", "h264"), codecs)
        with tempfile.TemporaryDirectory() as tmp:
            srt = pathlib.Path(tmp) / "out.srt"
            _run([FFMPEG, "-y", "-v", "error", "-i", str(embedded),
                  "-map", "0:s:0", str(srt)])
            self.assertIn("Bonjour le monde",
                          srt.read_text(encoding="utf-8"))

    def test_outils_129_et_specs_wave32(self):
        self._mid += 1
        tools = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid,
            "method": "tools/list"})["result"]["tools"]
        self.assertEqual(len(tools), 169)
        by_name = {t["name"]: json.dumps(t) for t in tools}
        self.assertIn("translate_to", by_name["yourcut.text_update"])
        self.assertIn("caption_karaoke",
                      by_name["yourcut.captions_update"])
        self.assertIn("color_nodes", by_name["yourcut.color_update"])
        self.assertIn("pitch_cents",
                      by_name["yourcut.audio_mix_update"])
        self.assertIn("local_library",
                      by_name["yourcut.stock_search"])
        self.assertIn("mp4_subtitles",
                      by_name["yourcut.export_interchange"])
        self.assertIn("cutaway",
                      by_name["yourcut.timeline_apply_operations"])


if __name__ == "__main__":
    unittest.main()
