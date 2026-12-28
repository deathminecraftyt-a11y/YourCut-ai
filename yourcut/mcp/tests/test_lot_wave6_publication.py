"""Lot wave6 PUBLICATION (2026-12-27) — IDs 891-900, 912-915,
917, 918. Paquets locaux par plateforme, AUCUN envoi externe,
aucun compte : formats/dimensions/codecs/métadonnées validés sur
artefacts ffmpeg réels mesurés ffprobe, file/calendrier/réessai
simulés localement. 0 nouvel outil.

Politique fallback A/B non choisie : promotion matrice = envoi
réel approuvé sur compte plateforme, donc +0 honnête, statuts
inchangés. Non testé tablette/appareil réel.
"""
import hashlib
import json
import pathlib
import subprocess
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone

from yourcut.core.journal import Journal
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


def _video(path, width, height):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", f"testsrc2=size={width}x{height}:rate=30",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
         "-t", "1", "-c:v", "libx264", "-preset", "ultrafast",
         "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(path)],
        check=True, capture_output=True, timeout=120)


class _Mcp:
    def __init__(self, root):
        self.root = pathlib.Path(root)
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0
        self.n = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def ok(self, name, args):
        payload, err = self.call(name, args)
        assert not err, payload
        return payload

    def approved(self, name, args):
        self.n += 1
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"wave6-{self.n}", **args}
        payload, err = self.call(name, args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        return self.ok(name, {**args, "approval_request_id": req})

    def close(self):
        self.srv.close()


class LotWave6PublicationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = cls.tmp.name
        bundle = pathlib.Path(cls.root) / "demo.yourcut"
        (bundle / "exports").mkdir(parents=True)
        cls.bundle = bundle
        doc = {"format": "yourcut.project", "schema_version": 1,
               "project_id": "yc_demo", "name": "Wave6",
               "revision": 3, "assets": [], "timelines": []}
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        cls.artifacts = {}
        for key, (w, h) in {"vertical": (540, 960),
                            "landscape": (1280, 720),
                            "portrait45": (540, 675)}.items():
            aid = "art_" + hashlib.sha256(
                key.encode()).hexdigest()[:24]
            path = bundle / "exports" / f"{aid}.mp4"
            _video(path, w, h)
            data = path.read_bytes()
            sidecar = {"tool": "yourcut.render_create",
                       "params": {},
                       "artifact": {
                           "artifact_id": aid, "kind": "render",
                           "format": "mp4",
                           "sha256": "sha256:" + hashlib.sha256(
                               data).hexdigest(),
                           "size_bytes": len(data)},
                       "measurements": {}}
            (bundle / "exports" / f"{aid}.json").write_text(
                json.dumps(sidecar), encoding="utf-8")
            cls.artifacts[key] = aid
        # Artefact webm/vp9 pour refus format/codec.
        aid = "art_" + hashlib.sha256(b"webm").hexdigest()[:24]
        path = bundle / "exports" / f"{aid}.webm"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
             "-i", "testsrc2=size=540x960:rate=30", "-t", "1",
             "-c:v", "libvpx-vp9", "-b:v", "200k",
             "-deadline", "realtime", "-cpu-used", "8",
             str(path)],
            check=True, capture_output=True, timeout=120)
        data = path.read_bytes()
        (bundle / "exports" / f"{aid}.json").write_text(
            json.dumps({"tool": "yourcut.render_create",
                        "params": {},
                        "artifact": {
                            "artifact_id": aid, "kind": "render",
                            "format": "webm",
                            "sha256": "sha256:" + hashlib.sha256(
                                data).hexdigest(),
                            "size_bytes": len(data)},
                        "measurements": {}}), encoding="utf-8")
        cls.artifacts["webm"] = aid
        cls.mcp = _Mcp(cls.root)
        cls.when = (datetime.now(timezone.utc)
                    + timedelta(days=2)).replace(microsecond=0)

    @classmethod
    def tearDownClass(cls):
        cls.mcp.close()
        cls.tmp.cleanup()

    def package(self, platform, artifact, visibility="public",
                **extra):
        return self.mcp.approved("yourcut.publish_create", {
            "artifact_id": self.artifacts[artifact],
            "platform": platform, "account_id": "nlox",
            "title": f"Vidéo {platform}",
            "description": "Paquet local wave6",
            "hashtags": ["yourcut", "wave6"],
            "visibility": visibility, **extra})

    def test_891_900_paquets_plateformes_mesures(self):
        cases = [
            ("youtube", "landscape", "yourcut-youtube-1080p", 891),
            ("youtube_shorts", "vertical", "yourcut-shorts", 892),
            ("tiktok", "vertical", "yourcut-tiktok", 893),
            ("instagram", "portrait45", "yourcut-instagram", 894),
            ("instagram_reels", "vertical", "yourcut-reels", 895),
            ("facebook", "landscape", "yourcut-facebook", 896),
            ("facebook_reels", "vertical",
             "yourcut-facebook-reels", 897),
            ("x", "landscape", "yourcut-x", 898),
            ("linkedin", "landscape", "yourcut-linkedin", 899),
            ("other", "landscape", "yourcut-youtube-1080p", 900),
        ]
        for platform, artifact, preset, matrix_id in cases:
            extra = {"platform_label": "PeerTube perso"} \
                if platform == "other" else {}
            out = self.package(platform, artifact, **extra)
            self.assertFalse(out["published"], out)
            self.assertEqual(out["status"], "package_prepared")
            validation = out["package_validation"]
            self.assertTrue(validation["ok"], validation)
            self.assertTrue(validation["probed"], validation)
            self.assertEqual(validation["matrix_id"], matrix_id)
            self.assertEqual(validation["preset_id"], preset)
            self.assertFalse(validation["network_used"])
            measured = out["preflight"]["artifact"]
            self.assertEqual(measured["video_codec"], "h264")
            self.assertEqual(measured["audio_codec"], "aac")
            self.assertGreater(measured["width"], 0)
            self.assertAlmostEqual(measured["fps"], 30, delta=1)
            self.assertEqual(out["metadata"]["preset_id"], preset)
            # Zip relu : validation figée dans metadata.json.
            zips = sorted((self.bundle / "exports").glob("*.zip"),
                          key=lambda p: p.stat().st_mtime)
            with zipfile.ZipFile(zips[-1]) as archive:
                inner = json.loads(archive.read("metadata.json"))
            self.assertEqual(inner["platform"], platform)
            self.assertTrue(
                inner["package_validation"]["ok"], inner)
            self.assertFalse(inner["published"], inner)

    def test_presets_plateformes_listes_mcp(self):
        listed = self.mcp.ok("yourcut.preset_list", {})
        ids = {p["id"] for p in listed["presets"]}
        for preset in ("yourcut-instagram", "yourcut-facebook",
                       "yourcut-facebook-reels", "yourcut-x",
                       "yourcut-linkedin", "yourcut-shorts"):
            self.assertIn(preset, ids)
        catalogue = [p for p in listed["presets"]
                     if p.get("source") != "user"]
        self.assertEqual(len(catalogue), 13, listed)

    def test_refus_avant_approbation(self):
        base = {"project_id": "yc_demo",
                "account_id": "nlox", "title": "Refus wave6",
                "expected_revision": 3,
                "idempotency_key": "wave6-refus",
                "visibility": "public"}
        cases = [
            # Paysage -> Shorts : ratio hors paquet.
            {"artifact_id": self.artifacts["landscape"],
             "platform": "youtube_shorts"},
            # Paysage -> Facebook Reels : ratio hors paquet.
            {"artifact_id": self.artifacts["landscape"],
             "platform": "facebook_reels"},
            # WebM/VP9 -> TikTok : format+codec hors paquet.
            {"artifact_id": self.artifacts["webm"],
             "platform": "tiktok"},
            # Hashtag invalide / doublon / secret titre.
            {"artifact_id": self.artifacts["landscape"],
             "platform": "youtube", "hashtags": ["bad tag"]},
            {"artifact_id": self.artifacts["landscape"],
             "platform": "youtube",
             "hashtags": ["YourCut", "yourcut"]},
            {"artifact_id": self.artifacts["landscape"],
             "platform": "youtube",
             "title": "token=SECRET123"},
        ]
        for extra in cases:
            payload, err = self.mcp.call(
                "yourcut.publish_create", {**base, **extra})
            self.assertTrue(err, payload)
            self.assertIn(payload["error"]["code"],
                          ("platform_limit_exceeded",
                           "invalid_argument"), payload)
            self.assertNotIn("SECRET123",
                             json.dumps(payload), payload)

    def test_912_previsualisation_mesuree(self):
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "preview",
            "preview_plan": {
                "platform": "youtube_shorts", "title": "Short",
                "visibility": "public", "format": "mp4",
                "width": 1080, "height": 1920, "fps": 30,
                "duration_s": 200, "video_codec": "h264",
                "audio_codec": "aac"}})
        card = payload["preview"]
        self.assertFalse(card["ready_for_package"], card)
        self.assertTrue(any("180" in i for i in card["issues"]),
                        card)
        self.assertEqual(card["package_spec"]["preset_id"],
                         "yourcut-shorts")
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "preview",
            "preview_plan": {
                "platform": "instagram", "title": "Fil",
                "visibility": "public", "format": "mp4",
                "width": 1080, "height": 1350, "fps": 30,
                "duration_s": 45, "video_codec": "h264",
                "audio_codec": "aac"}})
        card = payload["preview"]
        self.assertTrue(card["ready_for_package"], card)
        self.assertTrue(card["package_validation"]["ok"], card)
        self.assertFalse(card["published"], card)

    def test_913_914_915_programmation_calendrier_file_simulee(
            self):
        when = self.when
        self.package("youtube", "landscape",
                     schedule_at=when.isoformat())
        self.package("tiktok", "vertical",
                     schedule_at=when.isoformat())
        self.package("x", "landscape")  # sans date : bloqué
        calendar = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "calendar"})
        view = calendar["calendar"]
        self.assertGreaterEqual(view["count"], 2, view)
        self.assertGreaterEqual(view["total_scheduled"], 2, view)
        self.assertTrue(view["weeks"], view)
        week = next(iter(view["weeks"].values()))
        self.assertGreaterEqual(week["count"], 1, view)
        self.assertIn("youtube", view["by_platform"], view)
        instants = [(when - timedelta(hours=1)).isoformat(),
                    when.isoformat(),
                    (when + timedelta(hours=1)).isoformat()]
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "queue",
            "at": instants[0], "simulate_instants": instants})
        sim = payload["queue_simulation"]
        self.assertTrue(sim["simulated"], sim)
        self.assertFalse(sim["sent"], sim)
        self.assertFalse(sim["auto_publish"], sim)
        steps = sim["steps"]
        self.assertEqual(len(steps), 3, sim)
        self.assertLess(steps[0]["due_manual_upload"],
                        steps[2]["due_manual_upload"], sim)
        self.assertGreaterEqual(steps[0]["blocked_unscheduled"],
                                1, sim)
        self.assertGreaterEqual(
            len(steps[2]["due_plan_hashes"]), 2, sim)

    def test_917_918_erreurs_et_reessai_simule(self):
        journal = Journal(
            self.bundle / "history" / "journal.jsonl")
        journal.append_event({
            "kind": "publish.started", "plan_hash": "plan_w6",
            "platform": "tiktok", "account": "nlox",
            "title": "Échec simulé wave6"})
        journal.append_event({
            "kind": "publish.failed", "plan_hash": "plan_w6",
            "platform": "tiktok", "account": "nlox",
            "error": {"code": "publisher_failed",
                      "message": "boom token=SECRET123 fin"}})
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "errors"})
        errors = payload["errors_view"]
        self.assertGreaterEqual(errors["total_errors"], 1, errors)
        self.assertNotIn("SECRET123", json.dumps(payload))
        start = datetime(2027, 1, 1, tzinfo=timezone.utc)
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "view": "retry",
            "plan_hash": "plan_w6", "attempt": 1,
            "max_attempts": 3,
            "simulate_from": start.isoformat()})
        sim = payload["retry_simulation"]
        self.assertTrue(sim["simulated"], sim)
        self.assertFalse(sim["sent"], sim)
        self.assertFalse(sim["auto_retry"], sim)
        timeline = sim["timeline"]
        self.assertEqual([e["delay_s"] for e in timeline],
                         [30, 60, 120, None], sim)
        self.assertEqual(timeline[-1]["reason"],
                         "max_attempts_reached", sim)
        # Chronologie mesurée : +30 s puis +60 s puis +120 s.
        ats = [datetime.fromisoformat(e["at_utc"])
               for e in timeline]
        self.assertEqual((ats[1] - ats[0]).total_seconds(), 30)
        self.assertEqual((ats[2] - ats[1]).total_seconds(), 60)
        self.assertEqual((ats[3] - ats[2]).total_seconds(), 120)


if __name__ == "__main__":
    unittest.main()
