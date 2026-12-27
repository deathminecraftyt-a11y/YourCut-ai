"""Lot wave3-lot03 (2026-12-27) — IDs 378,379,380,381,382,383,
384,482,484,532 en fallback local réel mesuré, 0 nouvel outil.

378-384 via yourcut.template_render_create paramètre typé
``motion_action`` (frames PNG zip rendues PIL, import .aepx/Lottie
borné, lien dynamique par empreinte, bibliothèque d'animations
appliquée, prévisualisation proxy mesurée en ms/frame).
482/484 via yourcut.audio_voice_record /
yourcut.audio_multitrack_record source=imported (prise réelle
importée, silence de tête/queue mesuré et rogné, QA niveau) ;
micro absent = refus typé, synthétique étiqueté.
532 via yourcut.publish_metadata_generate
ai_operation=audio_separate_voice_music (z09) re-prouvé contre
vérité terrain synthétique (SDR voix mesuré dans le test).
Limites honnêtes : .aep binaire propriétaire refusé, aucune app
externe lancée (382 = détection de changement par empreinte),
pas de micro réel sur cet appareil, séparation non-IA.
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
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
SR = 16000


def _wav(path, channels_samples, sr=SR):
    """channels_samples: liste de listes float -1..1."""
    n = len(channels_samples[0])
    frames = []
    for i in range(n):
        for ch in channels_samples:
            frames.append(struct.pack(
                "<h", int(max(-1.0, min(1.0, ch[i])) * 30000)))
    with wave.open(str(path), "wb") as out:
        out.setnchannels(len(channels_samples))
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(b"".join(frames))


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    # 532 vérité terrain : voix centre 200 Hz en rafales, musique
    # latérale (L 700 Hz, R 900 Hz opposés), 3 s stéréo.
    voice, mus_l, mus_r = [], [], []
    for i in range(SR * 3):
        t = i / SR
        v = 0.5 * math.sin(2 * math.pi * 200 * t) \
            if (t % 1.0) < 0.6 else 0.0
        voice.append(v)
        mus_l.append(0.25 * math.sin(2 * math.pi * 700 * t))
        mus_r.append(-0.25 * math.sin(2 * math.pi * 900 * t))
    _wav(media / "mix.wav",
         [[v + m for v, m in zip(voice, mus_l)],
          [v + m for v, m in zip(voice, mus_r)]])
    _wav(media / "voice_truth.wav", [voice, voice])
    # 482 prise importée : 0,5 s silence + 1 s 220 Hz + 0,4 s silence.
    take = [0.0] * (SR // 2) + [
        0.6 * math.sin(2 * math.pi * 220 * i / SR)
        for i in range(SR)] + [0.0] * int(SR * 0.4)
    _wav(media / "take_voice.wav", [take])
    # 484 deux prises importées durées différentes.
    t1 = [0.5 * math.sin(2 * math.pi * 330 * i / SR)
          for i in range(SR)]
    t2 = [0.0] * (SR // 4) + [
        0.5 * math.sin(2 * math.pi * 440 * i / SR)
        for i in range(SR)]
    _wav(media / "take_a.wav", [t1])
    _wav(media / "take_b.wav", [t2])
    # 381 .aepx XML + Lottie JSON + .aep binaire (refus).
    (media / "proj.aepx").write_text(
        '<?xml version="1.0"?><AfterEffectsProject>'
        '<composition name="Intro" width="640" height="360" '
        'duration="2.0">'
        '<layer name="Titre" type="text"/>'
        '<layer name="Fond" type="solid"/>'
        '<layer name="Logo" type="footage"/>'
        '</composition>'
        '<composition name="Outro" width="640" height="360" '
        'duration="1.0"><layer name="Fin" type="text"/>'
        '</composition></AfterEffectsProject>',
        encoding="utf-8")
    (media / "anim.json").write_text(json.dumps({
        "v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 640,
        "h": 360, "nm": "LogoAnim", "layers": [
            {"nm": "Cercle", "ty": 4, "ks": {"o": {"k": [
                {"t": 0, "s": [0]}, {"t": 30, "s": [100]}]}}},
            {"nm": "Texte", "ty": 5, "ks": {}}]}),
        encoding="utf-8")
    (media / "proj.aep").write_bytes(b"RIFX\x00\x00\x00\x10AEPx")
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (320, 180), (40, 40, 90))
    ImageDraw.Draw(img).rectangle([40, 40, 160, 120],
                                  fill=(220, 120, 40))
    img.save(media / "logo.png")

    def asset(asset_id, rel, kind):
        path = bundle / rel
        return {"id": asset_id, "kind": kind, "name": asset_id,
                "sha256": hashlib.sha256(
                    path.read_bytes()).hexdigest(),
                "paths": [rel]}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave3Lot03",
        "revision": 1,
        "settings": {"width": 640, "height": 360,
                     "fps": {"num": 30, "den": 1}},
        "documents": [],
        "assets": [
            asset("asset_mix", "media/mix.wav", "audio"),
            asset("asset_take", "media/take_voice.wav", "audio"),
            asset("asset_ta", "media/take_a.wav", "audio"),
            asset("asset_tb", "media/take_b.wav", "audio"),
            asset("asset_aepx", "media/proj.aepx", "texte"),
            asset("asset_lottie", "media/anim.json", "texte"),
            asset("asset_aep", "media/proj.aep", "texte"),
            asset("asset_logo", "media/logo.png", "image"),
        ],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": []}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave3Lot03Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w3l03-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w3l03-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done, err = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(err, done)
        return done

    def refuse(self, name, args, code):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w3l03-refus-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"], code, payload)
        return payload["error"]

    def motion(self, action, **extra):
        done = self.write("yourcut.template_render_create", {
            "width": 640, "height": 360,
            "motion_action": action, **extra})
        m = done["measurements"]
        art = done["artifact"]
        path = self.artifact_path(art)
        self.assertTrue(path.is_file(), done)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            art["sha256"].removeprefix("sha256:"))
        return done, m, path

    def artifact_path(self, art):
        name = art.get("file_name") or \
            f"{art['artifact_id']}.{art['format']}"
        return self.bundle / "exports" / name

    def frames(self, path):
        with zipfile.ZipFile(path) as z:
            names = sorted(z.namelist())
            return names, [z.read(n) for n in names]

    # --- 378/379 -------------------------------------------------
    def test_378_infographie_animee(self):
        done, m, path = self.motion({
            "action": "infographic_animated", "chart": "bar",
            "title": "Abonnés", "frames": 12, "fps": 12,
            "series": [{"label": "Jan", "value": 50},
                       {"label": "Fév", "value": 120},
                       {"label": "Mar", "value": 200}]})
        self.assertEqual(m["matrix_id"], 378)
        self.assertEqual(m["frames"], 12)
        names, blobs = self.frames(path)
        self.assertEqual(len(names), 12)
        self.assertNotEqual(blobs[0], blobs[-1])
        # Hauteurs finales proportionnelles aux valeurs (mesure).
        h = m["final_bar_heights_px"]
        self.assertAlmostEqual(h[2] / h[0], 4.0, delta=0.05)
        self.assertAlmostEqual(h[1] / h[0], 2.4, delta=0.05)
        self.assertTrue(m["growth_monotonic"])
        self.assertGreater(m["changed_pixel_ratio"], 0.01)

    def test_379_visualisation_donnees(self):
        for kind, series in (
                ("pie", [{"label": "A", "value": 1},
                         {"label": "B", "value": 3}]),
                ("line", [{"label": str(i), "value": v}
                          for i, v in enumerate([2, 5, 3, 9])]),
                ("counter", [{"label": "Vues", "value": 200}])):
            done, m, path = self.motion({
                "action": "data_visualization", "chart": kind,
                "frames": 10, "series": series})
            self.assertEqual(m["matrix_id"], 379)
            self.assertEqual(m["chart"], kind)
            names, blobs = self.frames(path)
            self.assertEqual(len(names), 10)
            self.assertNotEqual(blobs[0], blobs[-1])
            if kind == "pie":
                self.assertAlmostEqual(
                    m["sweeps_deg"][1], 270.0, delta=0.1)
            if kind == "counter":
                self.assertEqual(m["final_display_value"], 200)
        self.refuse("yourcut.template_render_create", {
            "motion_action": {
                "action": "data_visualization", "chart": "pie",
                "series": [{"label": "A", "value": -1}]}},
            "invalid_argument")

    # --- 380/383 -------------------------------------------------
    def test_380_template_motion_anime(self):
        done, m, path = self.motion({
            "action": "motion_template",
            "template_id": "lower_third", "text": "Mahmoudi",
            "subtitle": "Créateur", "frames": 15})
        self.assertEqual(m["matrix_id"], 380)
        self.assertEqual(m["template_id"], "lower_third")
        names, blobs = self.frames(path)
        self.assertEqual(len(names), 15)
        self.assertNotEqual(blobs[0], blobs[-1])
        self.assertEqual(m["opacity_first"], 0.0)
        self.assertEqual(m["opacity_last"], 1.0)
        self.refuse("yourcut.template_render_create", {
            "motion_action": {"action": "motion_template",
                              "template_id": "inconnu"}},
            "invalid_argument")

    def test_383_bibliotheque_animations(self):
        done, m, path = self.motion({
            "action": "animation_library", "query": "fade"})
        self.assertEqual(m["matrix_id"], 383)
        ids = [a["id"] for a in m["animations"]]
        self.assertIn("fade_in", ids)
        self.assertTrue(all("fade" in i for i in ids))
        done, m, path = self.motion({
            "action": "animation_library", "preset_id": "pop",
            "text": "Quantum", "frames": 12})
        self.assertEqual(m["applied_preset"], "pop")
        names, blobs = self.frames(path)
        self.assertEqual(len(names), 12)
        self.assertNotEqual(blobs[0], blobs[-1])
        self.assertAlmostEqual(m["scale_last"], 1.0, delta=0.01)

    # --- 381/382 -------------------------------------------------
    def test_381_import_after_effects(self):
        done, m, path = self.motion({
            "action": "import_after_effects",
            "asset_id": "asset_aepx"})
        self.assertEqual(m["matrix_id"], 381)
        self.assertEqual(m["format"], "aepx")
        self.assertEqual(m["compositions"], 2)
        self.assertEqual(m["layers"], 4)
        self.assertFalse(m["matrix_promotable"])
        comp = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(comp["compositions"][0]["name"], "Intro")
        self.assertEqual(
            comp["compositions"][0]["layers"][0]["type"], "text")
        done, m, path = self.motion({
            "action": "import_after_effects",
            "asset_id": "asset_lottie"})
        self.assertEqual(m["format"], "lottie_json")
        self.assertEqual(m["layers"], 2)
        self.assertGreaterEqual(m["keyframes"], 2)
        # .aep binaire propriétaire : refus typé avant approbation.
        err = self.refuse("yourcut.template_render_create", {
            "motion_action": {"action": "import_after_effects",
                              "asset_id": "asset_aep"}},
            "engine_unavailable")
        self.assertIn(".aep", err["message"])

    def test_382_lien_dynamique(self):
        done, m, path = self.motion({
            "action": "dynamic_link", "app": "inkscape",
            "asset_id": "asset_logo"})
        self.assertEqual(m["matrix_id"], 382)
        self.assertFalse(m["app_launched"])
        self.assertFalse(m["changed"])
        self.assertEqual(m["revision"], hashlib.sha256(
            (self.bundle / "media/logo.png").read_bytes()
        ).hexdigest())
        # Modification externe du fichier -> changement détecté.
        from PIL import Image
        Image.new("RGB", (320, 180), (200, 30, 30)).save(
            self.bundle / "media/logo.png")
        done, m, path = self.motion({
            "action": "dynamic_link", "app": "inkscape",
            "asset_id": "asset_logo"})
        self.assertTrue(m["changed"])
        self.assertEqual(m["action_fr"], "refresh_preview")
        self.assertEqual(m["link_history"], 2)
        self.refuse("yourcut.template_render_create", {
            "motion_action": {"action": "dynamic_link",
                              "app": "shell",
                              "asset_id": "asset_logo"}},
            "invalid_argument")

    # --- 384 -----------------------------------------------------
    def test_384_previsualisation_temps_reel(self):
        done, m, path = self.motion({
            "action": "realtime_preview", "frames": 20, "fps": 30,
            "budget": "draft", "text": "Aperçu"})
        self.assertEqual(m["matrix_id"], 384)
        self.assertEqual((m["preview_width"], m["preview_height"]),
                         (160, 90))
        self.assertGreater(m["ms_per_frame"], 0)
        self.assertGreater(m["achieved_fps"], 0)
        self.assertTrue(m["cache_key"])
        names, blobs = self.frames(path)
        self.assertEqual(len(names), 20)

    # --- 482/484 -------------------------------------------------
    def test_482_enregistrement_vocal_importe(self):
        done = self.write("yourcut.audio_voice_record", {
            "source": "imported", "asset_id": "asset_take",
            "duration_ms": 1900, "at_ms": 0, "track_id": "A1"})
        rec = done["recording"]
        self.assertEqual(rec["source"], "imported")
        self.assertFalse(rec["synthetic"])
        # Silence tête 500 ms + queue 400 ms rognés (mesure).
        self.assertAlmostEqual(rec["trimmed_head_ms"], 500,
                               delta=60)
        self.assertAlmostEqual(rec["duration_ms"], 1000, delta=80)
        self.assertLess(rec["peak_dbfs"], -1.0)
        self.assertGreater(rec["rms_dbfs"], -30.0)
        doc = self.doc()
        clip = next(c for c in doc["timelines"][0]["clips"]
                    if c["id"] == rec["clip_id"])
        self.assertEqual(clip["track"], "A1")
        # Micro absent : refus honnête avant approbation.
        if not Path("/dev/snd").exists():
            self.refuse("yourcut.audio_voice_record", {
                "source": "microphone", "duration_ms": 1000},
                "microphone_unavailable")

    def test_484_enregistrement_multipiste_importe(self):
        done = self.write("yourcut.audio_multitrack_record", {
            "source": "imported", "duration_ms": 1250, "at_ms": 0,
            "tracks": [{"track_id": "A1", "asset_id": "asset_ta"},
                       {"track_id": "A2", "asset_id": "asset_tb"}]})
        rec = done["recording"]
        self.assertEqual(len(rec["takes"]), 2)
        self.assertFalse(rec["synthetic"])
        # A2 avait 250 ms de silence de tête rognés, durées ~1 s.
        for take in rec["takes"]:
            self.assertAlmostEqual(take["duration_ms"], 1000,
                                   delta=80)
        self.assertLessEqual(rec["drift_ms"], 80)
        tracks = {c["track"]
                  for c in self.doc()["timelines"][0]["clips"]}
        self.assertTrue({"A1", "A2"} <= tracks)
        self.refuse("yourcut.audio_multitrack_record", {
            "source": "imported", "duration_ms": 1000,
            "tracks": [{"track_id": "A1"}]}, "invalid_argument")

    # --- 532 -----------------------------------------------------
    def test_532_separation_voix_musique_mesuree(self):
        done = self.write("yourcut.publish_metadata_generate", {
            "platform": "youtube",
            "ai_operation": "audio_separate_voice_music",
            "asset_id": "asset_mix"})
        self.assertEqual(done["matrix_id"], 532)
        self.assertFalse(done["algorithm"]["llm"])
        self.assertLess(done["result"]["reconstruction_rel_error"],
                        0.05)
        stems = {s["name"]: s for s in done["result"]["stems"]}
        self.assertEqual(set(stems), {"voix", "musique"})
        # SDR voix contre vérité terrain, mesuré depuis l'artefact.
        voice_art = next(a for a in done["artifacts"]
                         if a["kind"] == "local_stem_voix")
        est = self._read_wav_mono(self.artifact_path(voice_art))
        truth = self._read_wav_mono(
            self.bundle / "media/voice_truth.wav")
        n = min(len(est), len(truth))
        est, truth = est[:n], truth[:n]
        # Alignement d'échelle optimal puis SDR.
        num = sum(e * t for e, t in zip(est, truth))
        den = sum(e * e for e in est) or 1.0
        scale = num / den
        err = sum((scale * e - t) ** 2 for e, t in zip(est, truth))
        sig = sum(t * t for t in truth)
        sdr = 10 * math.log10(sig / err) if err else 99.0
        # Le mix brut est bien pire que le stem voix séparé.
        mix = self._read_wav_mono(self.bundle / "media/mix.wav")[:n]
        num = sum(e * t for e, t in zip(mix, truth))
        scale_m = num / (sum(e * e for e in mix) or 1.0)
        err_m = sum((scale_m * e - t) ** 2
                    for e, t in zip(mix, truth))
        sdr_mix = 10 * math.log10(sig / err_m)
        self.assertGreater(sdr, sdr_mix + 1.0,
                           f"SDR voix {sdr:.1f} vs mix {sdr_mix:.1f}")

    @staticmethod
    def _read_wav_mono(path):
        with wave.open(str(path), "rb") as w:
            ch, n, sr = w.getnchannels(), w.getnframes(), \
                w.getframerate()
            raw = w.readframes(n)
        vals = struct.unpack(f"<{len(raw) // 2}h", raw)
        mono = [sum(vals[i:i + ch]) / ch / 32768.0
                for i in range(0, len(vals), ch)]
        if sr != SR:  # rééchantillonnage grossier par pas
            step = sr / SR
            mono = [mono[int(i * step)]
                    for i in range(int(len(mono) / step))]
        return mono


if __name__ == "__main__":
    unittest.main()
