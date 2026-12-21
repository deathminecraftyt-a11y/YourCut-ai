"""Tests agent 105 (916-924). Aucune publication, aucun réseau."""
import unittest

from yourcut.catalogue.agent_105.publish_checks import (
    check_codecs, check_dimensions, check_duration, check_music_rights,
    check_platform_limits, classify_publish_error, plan_multi_format,
    plan_retry, summarize_history)


def rec(kind, **kw):
    return {"type": "event", "payload": {"kind": kind, **kw}}


class TestHistoryErrorsRetry(unittest.TestCase):
    def test_history_strips_secrets_and_non_publish(self):
        records = [
            rec("publish.preview", plan_hash="h1", platform="tiktok",
                file_path="/secret/x.mp4"),
            rec("publish.approved", plan_hash="h1", proof="P", nonce="N"),
            rec("other.event", plan_hash="h1"),
            {"type": "note", "payload": {"kind": "publish.done"}},
            rec("publish.done", plan_hash="h1", url="https://exemple/v"),
        ]
        hist = summarize_history(records)
        self.assertEqual([h["status"] for h in hist],
                         ["preview", "approved", "done"])
        flat = str(hist)
        self.assertNotIn("proof", flat)
        self.assertNotIn("/secret", flat)

    def test_classify_and_sanitize(self):
        err = classify_publish_error(
            "publisher_failed", "boom token=abc123 password: xyz")
        self.assertTrue(err["retryable"])
        self.assertNotIn("abc123", err["message_sanitized"])
        self.assertFalse(classify_publish_error("already_published")
                         ["retryable"])
        self.assertEqual(classify_publish_error("???")["category"],
                         "inconnue")

    def test_retry_rules(self):
        failed = [rec("publish.started", plan_hash="h"),
                  rec("publish.failed", plan_hash="h")]
        plan = plan_retry(failed, "h", attempt=2)
        self.assertTrue(plan["allowed"])
        self.assertEqual(plan["delay_s"], 60)
        self.assertFalse(plan_retry(failed, "h", attempt=4)["allowed"])
        done = failed + [rec("publish.done", plan_hash="h")]
        self.assertEqual(plan_retry(done, "h", 1)["reason"],
                         "already_published")
        unknown = [rec("publish.started", plan_hash="h")]
        self.assertEqual(plan_retry(unknown, "h", 1)["reason"],
                         "outcome_unknown")
        self.assertEqual(plan_retry([], "h", 1)["reason"],
                         "no_failed_attempt")


class TestFormatsLimits(unittest.TestCase):
    def test_multi_format_dedup_and_approval_per_target(self):
        plan = plan_multi_format(["tiktok", "youtube_shorts", "tiktok"])
        self.assertEqual(plan["target_count"], 2)
        self.assertEqual(plan["targets"][0]["preset_id"], "yourcut-tiktok")
        with self.assertRaises(ValueError):
            plan_multi_format([])
        with self.assertRaises(ValueError):
            plan_multi_format(["myspace"])

    def test_dimensions_duration_codecs(self):
        self.assertTrue(check_dimensions("tiktok", 1080, 1920)["ok"])
        bad = check_dimensions("youtube_shorts", 1920, 1080)
        self.assertFalse(bad["ok"])  # 16:9 hors Shorts
        self.assertFalse(check_dimensions("tiktok", 1079, 1920)["ok"])
        self.assertFalse(check_dimensions("tiktok", None, 1920)["ok"])
        self.assertTrue(check_duration("youtube_shorts", 60)["ok"])
        self.assertFalse(check_duration("youtube_shorts", 181)["ok"])
        self.assertFalse(check_duration("tiktok", 2)["ok"])
        self.assertTrue(check_codecs("tiktok", "h264", "aac", "mp4")["ok"])
        self.assertFalse(
            check_codecs("tiktok", "prores_422_hq", "pcm_s24le", "mov")
            ["ok"])

    def test_platform_limits_combined(self):
        probe = {"width": 1080, "height": 1920, "duration_s": 45,
                 "vcodec": "h264", "acodec": "aac", "container": "mp4",
                 "file_size": 10_000_000}
        ok = check_platform_limits(
            "instagram_reels", probe,
            {"title": "Titre", "hashtags": ["a"] * 5})
        self.assertTrue(ok["ok"], ok["issues"])
        bad = check_platform_limits(
            "instagram_reels", {**probe, "duration_s": 2000},
            {"title": "x" * 3000, "hashtags": ["a"] * 31})
        codes = {i["code"] for i in bad["issues"]}
        self.assertTrue({"duree_trop_longue", "title_trop_long",
                         "trop_de_hashtags"} <= codes)


class TestMusicRights(unittest.TestCase):
    def test_rights(self):
        self.assertTrue(check_music_rights([])["ok"])
        self.assertTrue(check_music_rights(
            [{"title": "Boom synthétisé",
              "license": "original_synthetise"}])["ok"])
        self.assertTrue(check_music_rights(
            [{"title": "X", "license": "cc-by", "source": "openverse",
              "attribution": "Artiste, CC-BY"}])["ok"])
        bad = check_music_rights(
            [{"title": "Tube connu", "license": ""},
             {"title": "Y", "license": "cc-by", "source": "s"},
             {"title": "Z", "license": "licence_achetee", "source": "s",
              "expires_at": "2020-01-01"}], today="2026-12-21")
        codes = {i["code"] for i in bad["issues"]}
        self.assertEqual(codes, {"licence_musicale_inconnue",
                                 "attribution_manquante",
                                 "licence_musicale_expiree"})
        self.assertIn("aucune garantie", bad["note_fr"])


if __name__ == "__main__":
    unittest.main()
