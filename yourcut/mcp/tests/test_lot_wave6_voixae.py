"""Lot wave6 VOIX-AE (2026-12-27) — IDs 381,382,482,484,606,
901,902,903, 0 nouvel outil (169), appels MCP réels mesurés.

Promus bornés : 381 import AE format ouvert -> timeline+frames,
382 watch polling confiné aperçu versionné, 482 punch/fondu/
normalisation depuis source fournie, 484 gain/pan/offset/mixdown
depuis sources fournies. NON promus : 606 (porte consentement
lié au hash + mesure F0, aucun audio cloné sans autorisation
vérifiée hôte + Pocket), 901/902/903 (flux OAuth MOCK local
confiné seulement, aucun vrai compte, connected=false).
"""
import base64
import hashlib
import json
import math
import shutil
import struct
import tempfile
import unittest
import wave
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

SR = 16000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _wav(path, samples, sr=SR):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(b"".join(struct.pack(
            "<h", int(max(-1, min(1, s)) * 30000))
            for s in samples))


def _tone(freq, seconds=1.0, amp=0.5):
    return [amp * math.sin(2 * math.pi * freq * i / SR)
            for i in range(int(SR * seconds))]


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    (media / "anim.json").write_text(json.dumps({
        "v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 640,
        "h": 360, "nm": "IntroAE", "layers": [
            {"nm": "Titre", "ty": 5, "ip": 0, "op": 60,
             "ks": {"o": {"k": [{"t": 0, "s": [0]},
                                {"t": 30, "s": [100]}]},
                    "p": {"k": [{"t": 0, "s": [100, 180]},
                                {"t": 60, "s": [540, 180]}]}}},
            {"nm": "Fond", "ty": 1, "ip": 15, "op": 60,
             "ks": {"o": {"k": 80}}},
            {"nm": "Logo", "ty": 2, "ip": 30, "op": 45,
             "ks": {}}]}), encoding="utf-8")
    (media / "proj.aepx").write_text(
        '<?xml version="1.0"?><AfterEffectsProject>'
        '<composition name="Intro" width="640" height="360" '
        'duration="2.0" fps="30">'
        '<layer name="Titre" type="text" text="Bonjour" '
        'in="0" out="2" opacity="90" x="320" y="180"/>'
        '<layer name="Fond" type="solid" in="0.5" out="2"/>'
        '</composition></AfterEffectsProject>', encoding="utf-8")
    from PIL import Image
    Image.new("RGB", (320, 180), (40, 40, 200)).save(
        media / "logo.png")
    take = [0.0] * (SR // 2) + _tone(220, 1.0, 0.1) + \
        [0.0] * (SR // 4)
    _wav(media / "take.wav", take)
    _wav(media / "take_a.wav", _tone(330, 1.0))
    _wav(media / "take_b.wav",
         [0.0] * (SR // 4) + _tone(440, 1.0))
    _wav(media / "reference.wav", _tone(180, 1.0))
    _wav(media / "source.wav", _tone(240, 1.0))
    ref_hash = hashlib.sha256(
        (media / "reference.wav").read_bytes()).hexdigest()
    consent = {
        "schema": "yourcut.voice-consent/3",
        "consent_id": "consent_test_1", "subject_id": "sujet_1",
        "signed_name": "Sujet Test",
        "voice_profile_id": "profil_1",
        "reference_audio_sha256": ref_hash,
        "purposes": ["narration"], "languages": ["fr"],
        "commercial_use": False,
        "granted_at": "2026-12-27T00:00:00+00:00",
        "expires_at": (datetime.now(timezone.utc)
                       + timedelta(days=365)).isoformat(),
        "status": "granted", "revoked_at": None,
        "attestations": {"is_voice_owner_or_authorized": True,
                         "understands_synthetic_cloning": True,
                         "acknowledges_ai_disclosure": True}}
    (media / "consent.json").write_text(
        json.dumps(consent), encoding="utf-8")
    bad = dict(consent, reference_audio_sha256="0" * 64)
    (media / "consent_bad.json").write_text(
        json.dumps(bad), encoding="utf-8")

    def asset(aid, rel, kind):
        return {"id": aid, "kind": kind, "name": aid,
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest(),
                "paths": [rel]}

    doc = {"format": "yourcut.project", "schema_version": 1,
           "project_id": "yc_demo", "name": "Wave6VoixAe",
           "revision": 1,
           "settings": {"width": 640, "height": 360,
                        "fps": {"num": 30, "den": 1}},
           "documents": [],
           "assets": [
               asset("asset_lottie", "media/anim.json", "texte"),
               asset("asset_aepx", "media/proj.aepx", "texte"),
               asset("asset_logo", "media/logo.png", "image"),
               asset("asset_take", "media/take.wav", "audio"),
               asset("asset_ta", "media/take_a.wav", "audio"),
               asset("asset_tb", "media/take_b.wav", "audio"),
               asset("asset_ref", "media/reference.wav", "audio"),
               asset("asset_src", "media/source.wav", "audio"),
               asset("asset_consent", "media/consent.json",
                     "texte"),
               asset("asset_consent_bad",
                     "media/consent_bad.json", "texte")],
           "timelines": [{"id": "tl_1", "name": "Principale",
                          "sequence_id": "seq1", "clips": []}],
           "effects": [], "captions": [],
           "history": {"head": None, "operations": []},
           "renders": [], "previews": []}
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave6VoixAeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w6-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w6-{self._n}", **args}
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
                "idempotency_key": f"w6-refus-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"], code, payload)
        return payload["error"]

    def artifact_path(self, art):
        name = art.get("file_name") or \
            f"{art['artifact_id']}.{art['format']}"
        return self.bundle / "exports" / name

    def motion(self, action):
        done = self.write("yourcut.template_render_create", {
            "width": 640, "height": 360, "motion_action": action})
        path = self.artifact_path(done["artifact"])
        self.assertTrue(path.is_file(), done)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            done["artifact"]["sha256"].removeprefix("sha256:"))
        return done, done["measurements"], path

    def test_381_import_ae_timeline(self):
        done, m, path = self.motion({
            "action": "import_after_effects",
            "asset_id": "asset_lottie",
            "import_mode": "timeline", "frames": 12})
        self.assertEqual(m["matrix_id"], 381)
        self.assertTrue(m["matrix_promotable"])
        self.assertEqual(m["format"], "lottie_json")
        self.assertEqual(len(m["timeline_clips"]), 3)
        self.assertEqual(m["duration_ms"], 2000)
        self.assertEqual(m["timeline_clips"][1]["start_ms"], 500)
        self.assertEqual(m["opacity_min"], 0.0)
        self.assertEqual(m["opacity_max"], 100.0)
        self.assertGreater(m["changed_pixel_ratio"], 0.001)
        self.assertFalse(m["adobe_engine_used"])
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            timeline = json.loads(z.read("timeline.json"))
        self.assertEqual(len([n for n in names
                              if n.endswith(".png")]), 12)
        self.assertEqual(timeline["clips"][0]["name"], "Titre")
        # .aepx ouvert aussi.
        done, m, path = self.motion({
            "action": "import_after_effects",
            "asset_id": "asset_aepx",
            "import_mode": "timeline", "frames": 6})
        self.assertEqual(m["format"], "aepx")
        self.assertEqual(m["timeline_clips"][0]["text"],
                         "Bonjour")
        self.refuse("yourcut.template_render_create", {
            "motion_action": {"action": "import_after_effects",
                              "asset_id": "asset_lottie",
                              "import_mode": "aep_binaire"}},
            "invalid_argument")

    def test_382_watch_polling(self):
        done, m, path = self.motion({
            "action": "dynamic_link", "app": "inkscape",
            "asset_id": "asset_logo", "watch_mode": "register"})
        self.assertEqual(m["matrix_id"], 382)
        self.assertTrue(m["matrix_promotable"])
        self.assertEqual(m["version"], 1)
        self.assertTrue(m["preview_refreshed"])
        self.assertFalse(m["app_launched"])
        preview1 = self.bundle / m["preview"]
        self.assertTrue(preview1.is_file())
        self.assertGreater(m["preview_mean_rgb"][2], 150)
        # Modification externe -> poll détecte + aperçu v2.
        from PIL import Image
        Image.new("RGB", (320, 180), (220, 30, 30)).save(
            self.bundle / "media/logo.png")
        done, m, path = self.motion({
            "action": "dynamic_link", "app": "inkscape",
            "asset_id": "asset_logo", "watch_mode": "poll"})
        self.assertTrue(m["changed"])
        self.assertEqual(m["version"], 2)
        self.assertTrue(m["preview_refreshed"])
        self.assertGreater(m["preview_mean_rgb"][0], 150)
        self.assertTrue((self.bundle / m["preview"]).is_file())
        # Poll sans changement : version stable.
        done, m, path = self.motion({
            "action": "dynamic_link", "app": "inkscape",
            "asset_id": "asset_logo", "watch_mode": "poll"})
        self.assertFalse(m["changed"])
        self.assertEqual(m["version"], 2)

    def test_482_punch_normalisation(self):
        done = self.write("yourcut.audio_voice_record", {
            "source": "imported", "asset_id": "asset_take",
            "duration_ms": 2000, "at_ms": 0, "track_id": "A1",
            "punch_in_ms": 100, "punch_out_ms": 600,
            "fade_ms": 10, "normalize_rms_dbfs": -16.0})
        rec = done["recording"]
        self.assertTrue(rec["matrix_promotable"])
        self.assertAlmostEqual(rec["duration_ms"], 500, delta=30)
        self.assertAlmostEqual(rec["rms_dbfs"], -16.0, delta=1.5)
        self.assertLessEqual(rec["peak_dbfs"], -0.9)
        self.assertGreater(rec["gain_db_applied"], 0)
        self.refuse("yourcut.audio_voice_record", {
            "source": "imported", "asset_id": "asset_take",
            "duration_ms": 2000, "punch_in_ms": 900,
            "punch_out_ms": 100}, "invalid_argument")

    def test_484_multipiste_mixdown(self):
        done = self.write("yourcut.audio_multitrack_record", {
            "source": "imported", "duration_ms": 1500, "at_ms": 0,
            "mixdown": True,
            "tracks": [
                {"track_id": "A1", "asset_id": "asset_ta",
                 "gain_db": -6, "pan": -1, "offset_ms": 0},
                {"track_id": "A2", "asset_id": "asset_tb",
                 "gain_db": 0, "pan": 1, "offset_ms": 250}]})
        rec = done["recording"]
        self.assertTrue(rec["matrix_promotable"])
        mix = rec["mixdown"]
        self.assertEqual(mix["channels"], 2)
        # A2 rogné ~1 s + offset 250 ms -> mix ~1,25 s.
        self.assertAlmostEqual(mix["duration_ms"], 1250,
                               delta=120)
        self.assertLessEqual(mix["peak_dbfs"], -0.9)
        tracks = {c["track"]
                  for c in self.doc()["timelines"][0]["clips"]}
        self.assertTrue({"A1", "A2", "MIX"} <= tracks)
        # Pan mesuré sur le fichier : début = A1 seul à gauche.
        asset = next(a for a in self.doc()["assets"]
                     if a["id"] == mix["asset_id"])
        with wave.open(str(self.bundle / asset["paths"][0]),
                       "rb") as w:
            raw = w.readframes(w.getnframes())
            sr = w.getframerate()
        vals = struct.unpack(f"<{len(raw) // 2}h", raw)
        head = vals[:sr // 5 * 2]
        left = sum(abs(v) for v in head[0::2])
        right = sum(abs(v) for v in head[1::2])
        self.assertGreater(left, right * 3)

    def test_606_porte_mesure_non_promu(self):
        done = self.write("yourcut.voice_synthesize", {
            "text": "Bonjour", "voice_id": "ff_siwis",
            "language": "fr", "engine": "clone_authorized",
            "purpose": "narration",
            "reference_asset_id": "asset_ref",
            "voice_profile_id": "profil_1",
            "consent_asset_id": "asset_consent",
            "source_asset_id": "asset_src"})
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 606)
        self.assertFalse(m["matrix_promotable"])
        self.assertFalse(m["authorization_verified"])
        self.assertFalse(m["cloned_audio_produced"])
        self.assertAlmostEqual(
            m["measurement"]["reference_f0_hz"], 180, delta=15)
        self.assertAlmostEqual(
            m["measurement"]["source_f0_hz"], 240, delta=20)
        self.assertGreater(
            m["measurement"]["f0_distance_hz"], 30)
        # Consentement lié à un autre hash : refus avant approb.
        self.refuse("yourcut.voice_synthesize", {
            "text": "Bonjour", "voice_id": "ff_siwis",
            "language": "fr", "engine": "clone_authorized",
            "reference_asset_id": "asset_ref",
            "voice_profile_id": "profil_1",
            "consent_asset_id": "asset_consent_bad"},
            "consent_reference_mismatch")
        # Sans consentement : refus honnête historique.
        self.refuse("yourcut.voice_synthesize", {
            "text": "Bonjour", "voice_id": "ff_siwis",
            "language": "fr", "engine": "clone_authorized",
            "reference_asset_id": "asset_ref",
            "voice_profile_id": "profil_1"},
            "engine_unavailable")

    def test_901_903_oauth_mock_confine(self):
        verifier = "verifier-wave6-0123456789-abcdef"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(
            verifier.encode()).digest()).decode().rstrip("=")

        def mock(payload):
            out, err = self.call(
                "yourcut.integration_account_list",
                {"provider_check": "oauth",
                 "oauth_mock": payload})
            self.assertFalse(err, out)
            return out["provider_check"]

        start = mock({"action": "start", "platform": "youtube",
                      "account_label": "Compte Mock",
                      "channel_id": "chaine_mock",
                      "channel_label": "Chaîne Mock",
                      "state": "state-wave6-0123456789",
                      "code_challenge": challenge,
                      "scopes": ["read", "upload"]})
        self.assertTrue(start["mock"])
        self.assertFalse(start["connected"])
        self.assertFalse(start["browser_opened"])
        auth = mock({"action": "authorize",
                     "platform": "youtube"})
        code = auth["code"]
        # Mauvais verifier PKCE refusé.
        out, err = self.call(
            "yourcut.integration_account_list",
            {"provider_check": "oauth", "oauth_mock": {
                "action": "exchange", "platform": "youtube",
                "code": code,
                "code_verifier": "mauvais-verifier-012345"}})
        self.assertTrue(err, out)
        exch = mock({"action": "exchange", "platform": "youtube",
                     "code": code, "code_verifier": verifier})
        self.assertEqual(exch["status"], "mock_connected")
        self.assertFalse(exch["connected"])
        self.assertFalse(exch["token_returned"])
        self.assertEqual(len(exch["token_sha256"]), 64)
        # Code à usage unique : rééchange refusé.
        out, err = self.call(
            "yourcut.integration_account_list",
            {"provider_check": "oauth", "oauth_mock": {
                "action": "exchange", "platform": "youtube",
                "code": code, "code_verifier": verifier}})
        self.assertTrue(err, out)
        accounts = mock({"action": "accounts"})
        self.assertEqual(accounts["total_accounts"], 1)
        self.assertEqual(accounts["total_channels"], 1)
        self.assertFalse(accounts["accounts"][0]["connected"])
        self.assertFalse(accounts["matrix_promotable"])
        revoked = mock({"action": "revoke",
                        "platform": "youtube"})
        self.assertEqual(revoked["revoked"], 1)
        self.assertEqual(mock({"action": "accounts"})
                         ["total_accounts"], 0)


if __name__ == "__main__":
    unittest.main()
