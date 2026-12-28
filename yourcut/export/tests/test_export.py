"""Tests export/publication (vague 4, tâche 40).

Lancement depuis la racine du dépôt :
    python3 -m unittest yourcut.export.tests.test_export -v

Aucune publication réelle : le publisher est un faux injecté, et le
journal est le vrai journal du noyau (append-only chaîné par hash).
"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from yourcut.core.journal import Journal
from yourcut.export import (
    PRESETS, PublishError, PublishRequest, approve, export_edl,
    export_fcpxml, export_interchange, export_otio, get_preset,
    list_presets, publish, publish_preview,
)
from yourcut.export.interchange import TICKS_PER_SECOND as TPS
from yourcut.export.publish import mint_approval_proof

APPROVAL_KEY = b"test-approval-key-0123456789ab"

NOW = datetime(2026, 12, 21, 2, 0, tzinfo=timezone.utc)


def timeline():
    return {"id": "tl_main", "name": "Short démo", "clips": [
        {"id": "clip_01", "asset": "asset_video", "track": "V1",
         "start_ticks": 0, "source_in_ticks": TPS,
         "duration_ticks": 2 * TPS, "speed": {"num": 1, "den": 1},
         "effects": ["fx_gain"]},
        {"id": "clip_02", "asset": "asset_video", "track": "V1",
         "start_ticks": 3 * TPS, "source_in_ticks": 0,
         "duration_ticks": TPS, "speed": {"num": 2, "den": 1},
         "effects": [],
         "transition_in": {"type": "dissolve", "duration_ticks": TPS // 2}},
        {"id": "clip_03", "asset": None, "track": "V2",
         "start_ticks": 0, "source_in_ticks": 0,
         "duration_ticks": TPS, "effects": []},
        {"id": "clip_04", "asset": "asset_voix", "track": "A1",
         "start_ticks": 0, "source_in_ticks": 0,
         "duration_ticks": 4 * TPS, "effects": []},
    ]}


ASSETS = {
    "asset_video": {"kind": "video", "name": "prise1", "reel": "REEL001",
                    "paths": ["media/prise1.mp4"],
                    "probe": {"duration_ticks": 10 * TPS}},
    "asset_voix": {"kind": "audio", "name": "voix",
                   "paths": ["media/voix.wav"],
                   "probe": {"duration_ticks": 4 * TPS}},
}
CAPTIONS = [{"language": "fr", "track_id": "C1", "cues": [
    {"id": "cue_01", "start_ticks": 0, "end_ticks": TPS,
     "text": "Bonjour à tous"}]}]


class TestPresets(unittest.TestCase):
    def test_thirteen_presets_audit_8k_wave6_plateformes(self):
        presets = list_presets()
        self.assertEqual(len(presets), 13)
        self.assertEqual([p.name for p in presets], [
            "YourCut YouTube 1080p", "YourCut YouTube 4K",
            "YourCut YouTube 8K", "YourCut Shorts",
            "YourCut TikTok", "YourCut Reels",
            "YourCut Instagram", "YourCut Facebook",
            "YourCut Facebook Reels", "YourCut X",
            "YourCut LinkedIn", "YourCut Master ProRes",
            "YourCut Aperçu rapide"])
        yt = get_preset("yourcut-youtube-1080p")
        self.assertEqual((yt.width, yt.height, yt.video_bitrate_mbps,
                          yt.audio_bitrate_kbps, yt.loudness_lufs,
                          yt.subtitles),
                         (1920, 1080, 16.0, 320, -14.0, "sidecar_srt"))
        self.assertEqual(get_preset("yourcut-shorts").video_bitrate_mbps, 12.0)
        self.assertEqual(get_preset("yourcut-tiktok").video_bitrate_mbps, 10.0)
        self.assertEqual(get_preset("yourcut-reels").video_bitrate_mbps, 8.0)
        master = get_preset("yourcut-master-prores")
        self.assertEqual((master.video_codec, master.audio_bit_depth,
                          master.audio_sample_rate_hz, master.loudness_lufs),
                         ("prores_422_hq", 24, 48000, None))
        self.assertEqual(get_preset("yourcut-apercu-rapide").scale, 0.5)
        # Wave6 publication : presets dédiés 894/896/897/898/899.
        self.assertEqual(
            (get_preset("yourcut-instagram").width,
             get_preset("yourcut-instagram").height), (1080, 1350))
        self.assertEqual(
            (get_preset("yourcut-facebook").width,
             get_preset("yourcut-facebook").height), (1920, 1080))
        self.assertEqual(
            (get_preset("yourcut-facebook-reels").width,
             get_preset("yourcut-facebook-reels").height),
            (1080, 1920))
        self.assertEqual(
            (get_preset("yourcut-x").width,
             get_preset("yourcut-x").height), (1280, 720))
        self.assertEqual(
            (get_preset("yourcut-linkedin").width,
             get_preset("yourcut-linkedin").height), (1920, 1080))
        yt8k = get_preset("yourcut-youtube-8k")
        self.assertEqual((yt8k.width, yt8k.height), (7680, 4320))

    def test_rules_and_closed_catalogue(self):
        for preset in PRESETS.values():
            self.assertEqual(preset.fps_policy, "sequence")
            self.assertTrue(preset.qa_required)
            self.assertFalse(preset.watermark)
        with self.assertRaises(ValueError):
            get_preset("preset-libre-invente")


class TestOtio(unittest.TestCase):
    def test_otio_json_structure_gaps_speed_markers(self):
        result = export_otio(timeline(), ASSETS, fps=Fraction(30),
                             captions=CAPTIONS)
        doc = json.loads(result.content)
        self.assertEqual(doc["OTIO_SCHEMA"], "Timeline.1")
        tracks = doc["tracks"]["children"]
        self.assertEqual([(t["name"], t["kind"]) for t in tracks],
                         [("V1", "Video"), ("V2", "Video"), ("A1", "Audio")])
        v1 = tracks[0]["children"]
        self.assertEqual([c["OTIO_SCHEMA"] for c in v1],
                         ["Clip.2", "Gap.1", "Clip.2"])  # trou 2s→3s explicite
        clip = v1[0]
        self.assertEqual(clip["source_range"]["start_time"],
                         {"OTIO_SCHEMA": "RationalTime.1", "rate": 30,
                          "value": 30})
        self.assertEqual(
            clip["media_references"]["DEFAULT_MEDIA"]["target_url"],
            "media/prise1.mp4")
        warp = v1[2]["effects"][0]
        self.assertEqual((warp["OTIO_SCHEMA"], warp["time_scalar"]),
                         ("LinearTimeWarp.1", 2))
        # générateur V2 sans média : MissingReference + avertissement
        missing = tracks[1]["children"][0]["media_references"]["DEFAULT_MEDIA"]
        self.assertEqual(missing["OTIO_SCHEMA"], "MissingReference.1")
        codes = {(e.code, e.severity) for e in result.report}
        self.assertIn(("media_missing", "warning"), codes)
        self.assertIn(("effects_in_metadata", "info"), codes)
        self.assertIn(("captions_as_markers", "info"), codes)
        self.assertFalse(result.has_losses)
        self.assertEqual(doc["tracks"]["markers"][0]["name"],
                         "Bonjour à tous")
        self.assertTrue(result.sha256.startswith("sha256:"))


class TestEdlFcpxmlLosses(unittest.TestCase):
    def test_edl_one_video_track_and_loss_report(self):
        result = export_edl(timeline(), ASSETS, fps=30, captions=CAPTIONS)
        self.assertIn("TITLE: Short démo", result.content)
        self.assertIn("FCM: NON-DROP FRAME", result.content)
        self.assertIn("REEL001", result.content)
        self.assertIn("D 015", result.content)  # dissolve 0,5 s à 30 fps
        self.assertIn("00:00:01:00 00:00:03:00 00:00:00:00 00:00:02:00",
                      result.content)
        dropped = {e.track for e in result.report if e.code == "track_dropped"}
        self.assertEqual(dropped, {"V2", "A1"})
        codes = {e.code for e in result.report}
        self.assertTrue({"effects_dropped", "speed_dropped",
                         "captions_dropped"} <= codes)
        self.assertTrue(result.has_losses)

    def test_fcpxml_parseable_and_loss_report(self):
        result = export_fcpxml(timeline(), ASSETS, fps=30,
                               captions=CAPTIONS, width=1080, height=1920)
        root = ET.fromstring(result.content.split("\n", 2)[2])
        self.assertEqual((root.tag, root.get("version")), ("fcpxml", "1.11"))
        spine = root.find("./library/event/project/sequence/spine")
        tags = [el.tag for el in spine]
        self.assertIn("asset-clip", tags)
        self.assertIn("gap", tags)  # trou V1 + générateur V2
        lanes = {el.get("lane") for el in spine if el.get("lane")}
        self.assertEqual(lanes, {"1", "-2"})  # V2 connecté, A1 en dessous
        codes = {e.code for e in result.report}
        self.assertTrue({"generator_dropped", "effects_dropped",
                         "speed_dropped", "transition_dropped",
                         "captions_dropped"} <= codes)
        self.assertTrue(result.has_losses)

    def test_invalid_and_unknown_format(self):
        bad = timeline()
        bad["clips"][1]["start_ticks"] = TPS  # chevauche clip_01 sur V1
        with self.assertRaises(Exception) as ctx:
            export_otio(bad, ASSETS)
        self.assertIn("chevauchent", str(ctx.exception))
        # L12 : aaf/omf connus mais binaires CFB non branchés =
        # refus typé, pas « format inconnu » ; xyz reste inconnu.
        for fmt in ("aaf", "omf", "AAF"):
            with self.assertRaises(Exception) as ctx:
                export_interchange(fmt, timeline())
            self.assertEqual(ctx.exception.code,
                             "binary_format_unsupported", fmt)
        with self.assertRaises(Exception) as ctx:
            export_interchange("xyz", timeline())
        self.assertEqual(ctx.exception.code, "unknown_format")
        ok = export_interchange("otio", timeline(), assets=ASSETS)
        self.assertEqual(ok.format, "otio")


class TestPublishApprovedOnly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "short.mp4"
        self.file.write_bytes(b"fake-video-bytes-v1")
        self.journal = Journal(Path(self.tmp.name) / "journal.jsonl")
        self.request = PublishRequest(
            platform="youtube", account="Nlox Animation",
            title="Short démo", description="desc", hashtags=("#shorts",),
            visibility="unlisted", preset_id="yourcut-shorts",
            project_revision="rev-42")
        self.calls = []

    def fake_publisher(self, payload):
        self.calls.append(payload)
        return {"url": "https://example.invalid/watch?v=test",
                "id": "test-id"}

    def preview(self):
        return publish_preview(self.file, self.request, self.journal, now=NOW)

    def proof(self, plan, approver="Nlox", key=APPROVAL_KEY, **kw):
        return mint_approval_proof(
            key, plan_hash=plan.plan_hash, approver=approver,
            expires_at=NOW + timedelta(minutes=30), **kw)

    def approve(self, plan, approver="Nlox", journal=None, **kw):
        return approve(plan, approver, journal or self.journal, now=NOW,
                       proof=self.proof(plan, approver),
                       approval_key=APPROVAL_KEY, **kw)

    def publish(self, plan, approved_hash=None, **kw):
        kw.setdefault("publisher", self.fake_publisher)
        kw.setdefault("now", NOW)
        return publish(plan, approved_hash or plan.plan_hash, self.journal,
                       approval_key=APPROVAL_KEY, **kw)

    def kinds(self):
        return [r["payload"].get("kind") for r in self.journal.records()]

    def test_happy_path_journaled_and_single_use(self):
        plan = self.preview()
        self.approve(plan)
        result = self.publish(plan)
        self.assertEqual(result["id"], "test-id")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["title"], "Short démo")
        self.assertEqual(self.calls[0]["file_sha256"], plan.file_sha256)
        self.assertEqual(self.kinds(), [
            "publish.preview", "publish.approved",
            "publish.started", "publish.done"])
        with self.assertRaises(PublishError) as ctx:  # rejeu interdit
            self.publish(plan)
        self.assertEqual(ctx.exception.code, "already_published")
        self.assertEqual(len(self.calls), 1)

    def test_refusals_publish_nothing(self):
        plan = self.preview()
        cases = [
            ("no_publisher", lambda: publish(
                plan, plan.plan_hash, self.journal, publisher=None, now=NOW)),
            ("hash_mismatch", lambda: publish(
                plan, "sha256:" + "0" * 64, self.journal,
                publisher=self.fake_publisher, now=NOW)),
            ("not_approved", lambda: publish(
                plan, plan.plan_hash, self.journal,
                publisher=self.fake_publisher, now=NOW)),
        ]
        for code, call in cases:
            with self.subTest(code=code):
                with self.assertRaises(PublishError) as ctx:
                    call()
                self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self.calls, [])
        self.assertNotIn("publish.done", self.kinds())

    def test_file_changed_after_approval_refused(self):
        plan = self.preview()
        self.approve(plan)
        self.file.write_bytes(b"fake-video-bytes-v2-MODIFIE")
        with self.assertRaises(PublishError) as ctx:
            self.publish(plan)
        self.assertEqual(ctx.exception.code, "file_changed")
        self.assertEqual(self.calls, [])

    def test_expired_and_publisher_failure(self):
        plan = self.preview()
        self.approve(plan)
        with self.assertRaises(PublishError) as ctx:
            self.publish(plan, now=NOW + timedelta(hours=2))
        self.assertEqual(ctx.exception.code, "plan_expired")

        def boom(payload):
            raise RuntimeError("plateforme injoignable")
        with self.assertRaises(PublishError) as ctx:
            self.publish(plan, publisher=boom)
        self.assertEqual(ctx.exception.code, "publisher_failed")
        self.assertIn("publish.failed", self.kinds())
        self.assertNotIn("publish.done", self.kinds())
        # après échec journalisé, un nouvel essai approuvé reste possible
        result = self.publish(plan)
        self.assertEqual(result["id"], "test-id")


    def test_approval_requires_authenticated_proof(self):
        plan = self.preview()
        # Approbateur déclaratif seul : refus, rien journalisé.
        with self.assertRaises(PublishError) as ctx:
            approve(plan, "Nlox", self.journal, now=NOW)
        self.assertEqual(ctx.exception.code, "approval_unverified")
        # Preuve forgée (autre clé) et preuve pour un autre approbateur.
        for proof in (self.proof(plan, key=b"forged-key-0123456789abcdef0"),
                      self.proof(plan, approver="Autre")):
            with self.assertRaises(PublishError) as ctx:
                approve(plan, "Nlox", self.journal, now=NOW, proof=proof,
                        approval_key=APPROVAL_KEY)
            self.assertEqual(ctx.exception.code, "approval_unverified")
        self.assertNotIn("publish.approved", self.kinds())
        # Preuve valide, puis rejeu du même nonce : refus.
        proof = self.proof(plan)
        approve(plan, "Nlox", self.journal, now=NOW, proof=proof,
                approval_key=APPROVAL_KEY)
        with self.assertRaises(PublishError) as ctx:
            approve(plan, "Nlox", self.journal, now=NOW, proof=proof,
                    approval_key=APPROVAL_KEY)
        self.assertEqual(ctx.exception.code, "approval_replay")
        # Publication sans vérificateur : fail-closed malgré l'événement.
        with self.assertRaises(PublishError) as ctx:
            publish(plan, plan.plan_hash, self.journal,
                    publisher=self.fake_publisher, now=NOW)
        self.assertEqual(ctx.exception.code, "approval_unverified")
        self.assertEqual(self.calls, [])
        # Avec la clé, la preuve journalisée re-vérifie et publie.
        self.assertEqual(self.publish(plan)["id"], "test-id")

    def test_forged_journal_approval_publishes_nothing(self):
        plan = self.preview()
        self.journal.append_event({
            "kind": "publish.approved", "plan_hash": plan.plan_hash,
            "approver": "Nlox", "approved_at": NOW.isoformat()})
        with self.assertRaises(PublishError) as ctx:
            self.publish(plan)
        self.assertEqual(ctx.exception.code, "approval_unverified")
        self.assertEqual(self.calls, [])

    def test_invalid_request_and_unknown_plan(self):
        with self.assertRaises(PublishError):
            PublishRequest(platform="youtube", account="x", title="t",
                           visibility="tout-le-monde")
        plan = self.preview()
        other = Journal(Path(self.tmp.name) / "autre.jsonl")
        with self.assertRaises(PublishError) as ctx:
            self.approve(plan, journal=other)
        self.assertEqual(ctx.exception.code, "unknown_plan")


if __name__ == "__main__":
    unittest.main()
