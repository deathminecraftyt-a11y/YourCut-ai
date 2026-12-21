"""Tests du prototype métadonnées publication SEO — surtout négatifs."""
import unittest
from dataclasses import replace

from yourcut.catalogue import publish_metadata_sim
from yourcut.catalogue.publish_metadata_sim import (
    Chapter, confirm_human_review, evaluate, format_timestamp, prepare,
)
from yourcut.catalogue.publish_metadata_sim.fixtures import (
    broken_proposal, valid_proposal,
)


def codes(report):
    return [v.code for v in report.violations]


class ValidAndPreparationTest(unittest.TestCase):
    def test_valid_requires_preview_never_publishes(self):
        report = evaluate(valid_proposal())
        self.assertTrue(report.passed, report.violations)
        self.assertEqual(report.status, "PREVIEW_REQUIRED")
        self.assertFalse(report.auto_publish)

    def test_prepare_normalizes_for_human_review_only(self):
        prepared = prepare(valid_proposal())
        self.assertEqual(prepared.status, "READY_FOR_HUMAN_REVIEW")
        self.assertFalse(prepared.auto_publish)
        self.assertFalse(prepared.publishable)
        self.assertEqual(prepared.hashtags, ("#KobaDanse", "#danse", "#shorts"))
        self.assertEqual(prepared.chapter_lines[0], "00:00 Introduction")
        self.assertEqual(prepared.chapter_lines[2], "01:35 Le final")

    def test_no_publish_function_exported(self):
        for name in ("publish", "auto_publish", "upload", "post", "send"):
            self.assertFalse(hasattr(publish_metadata_sim, name), name)

    def test_confirm_human_review_manual_only(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        approval = confirm_human_review(
            proposal, reviewed_fingerprint=report.fingerprint,
            human_confirmed=True)
        self.assertEqual(approval.status, "APPROVED_FOR_MANUAL_USE")
        self.assertFalse(approval.auto_publish)

    def test_confirm_without_human_refused(self):
        proposal = valid_proposal()
        with self.assertRaises(ValueError):
            confirm_human_review(
                proposal,
                reviewed_fingerprint=evaluate(proposal).fingerprint,
                human_confirmed=False)

    def test_confirm_stale_after_title_change_refused(self):
        proposal = valid_proposal()
        fingerprint = evaluate(proposal).fingerprint
        changed = replace(proposal, title="Autre titre tout à fait")
        with self.assertRaises(ValueError):
            confirm_human_review(
                changed, reviewed_fingerprint=fingerprint,
                human_confirmed=True)

    def test_confirm_blocked_proposal_refused(self):
        proposal = broken_proposal()
        with self.assertRaises(ValueError):
            confirm_human_review(
                proposal,
                reviewed_fingerprint=evaluate(proposal).fingerprint,
                human_confirmed=True)

    def test_prepare_blocked_is_fail_closed_no_partial(self):
        with self.assertRaises(ValueError) as ctx:
            prepare(broken_proposal())
        self.assertIn("AUTO_PUBLISH_FORBIDDEN", str(ctx.exception))

    def test_format_timestamp(self):
        self.assertEqual(format_timestamp(0), "00:00")
        self.assertEqual(format_timestamp(95), "01:35")
        self.assertEqual(format_timestamp(3725), "1:02:05")
        with self.assertRaises(ValueError):
            format_timestamp(-1)
        with self.assertRaises(TypeError):
            format_timestamp(True)


class BrokenFixtureTest(unittest.TestCase):
    def test_broken_blocked_with_expected_codes(self):
        report = evaluate(broken_proposal())
        self.assertFalse(report.passed)
        self.assertEqual(report.status, "BLOCKED")
        self.assertFalse(report.auto_publish)
        self.assertEqual(codes(report), [
            "AI_DISCLOSURE_MISSING", "AUTO_PUBLISH_FORBIDDEN",
            "CHAPTERS_MUST_START_AT_ZERO", "CHAPTER_GAP_TOO_SMALL",
            "CHAPTER_TITLE_DUPLICATE", "HASHTAG_DUPLICATE",
            "HASHTAG_INVALID", "LANGUAGE_UNKNOWN",
            "MISLEADING_CONTENT_DECLARED", "PLATFORM_UNKNOWN",
            "RIGHTS_NOT_DECLARED", "SPAM_ALL_CAPS",
            "SPAM_DUPLICATE_LINE", "SPAM_KEYWORD_STUFFING",
            "SPAM_PUNCTUATION_RUN", "TOO_FEW_CHAPTERS",
        ])


class BoundsTest(unittest.TestCase):
    def test_title_bounds(self):
        base = valid_proposal()
        self.assertIn("TITLE_EMPTY", codes(evaluate(replace(base, title="  "))))
        self.assertIn("TITLE_TOO_LONG",
                      codes(evaluate(replace(base, title="x" * 101))))
        self.assertIn("TITLE_MULTILINE",
                      codes(evaluate(replace(base, title="Ligne un\nLigne deux"))))

    def test_description_bounds(self):
        base = valid_proposal()
        self.assertIn("DESCRIPTION_TOO_SHORT",
                      codes(evaluate(replace(base, description="court"))))
        self.assertIn(
            "DESCRIPTION_TOO_LONG",
            codes(evaluate(replace(base, description="mot " * 800))))
        self.assertIn(
            "DESCRIPTION_NOT_SUBSTANTIVE",
            codes(evaluate(replace(
                base, description="#a #b https://exemple.invalid/x"))))

    def test_hashtag_bounds_and_duplicates(self):
        base = valid_proposal()
        self.assertIn("HASHTAGS_MISSING",
                      codes(evaluate(replace(base, hashtags=()))))
        self.assertIn(
            "TOO_MANY_HASHTAGS",
            codes(evaluate(replace(
                base, hashtags=tuple(f"tag{i}" for i in range(16))))))
        self.assertIn(
            "HASHTAG_DUPLICATE",
            codes(evaluate(replace(base, hashtags=("café", "Cafe")))))
        self.assertIn(
            "HASHTAG_INVALID",
            codes(evaluate(replace(base, hashtags=("avec espace",)))))
        self.assertIn(
            "HASHTAG_LENGTH",
            codes(evaluate(replace(base, hashtags=("a",)))))

    def test_chapter_bounds(self):
        base = valid_proposal()
        beyond = replace(base, chapters=(
            Chapter(0, "Intro"), Chapter(60, "Milieu"),
            Chapter(999, "Trop loin")))
        self.assertIn("CHAPTER_BEYOND_DURATION", codes(evaluate(beyond)))
        unordered = replace(base, chapters=(
            Chapter(0, "Intro"), Chapter(90, "Milieu"),
            Chapter(60, "Retour")))
        self.assertIn("CHAPTERS_NOT_INCREASING", codes(evaluate(unordered)))
        long_title = replace(base, chapters=(
            Chapter(0, "x" * 51), Chapter(60, "Milieu"),
            Chapter(120, "Final")))
        self.assertIn("CHAPTER_TITLE_LENGTH", codes(evaluate(long_title)))

    def test_no_chapters_allowed_for_short_video(self):
        report = evaluate(replace(valid_proposal(), chapters=()))
        self.assertTrue(report.passed, report.violations)


class AntiSpamTest(unittest.TestCase):
    def test_too_many_urls_and_mentions(self):
        base = valid_proposal()
        description = base.description + " " + " ".join(
            f"https://exemple.invalid/{i}" for i in range(6))
        self.assertIn("SPAM_TOO_MANY_URLS",
                      codes(evaluate(replace(base, description=description))))
        description = base.description + " " + " ".join(
            f"@compte{i}" for i in range(6))
        self.assertIn("SPAM_TOO_MANY_MENTIONS",
                      codes(evaluate(replace(base, description=description))))

    def test_deceptive_characters_refused(self):
        base = valid_proposal()
        report = evaluate(replace(base, title="Titre\u202e trompeur"))
        self.assertIn("DECEPTIVE_CHARACTERS", codes(report))

    def test_keyword_stuffing_refused(self):
        base = valid_proposal()
        description = " ".join(["danse"] * 20) + " contenu ia généré par ia"
        self.assertIn("SPAM_KEYWORD_STUFFING",
                      codes(evaluate(replace(base, description=description))))


class FailClosedTest(unittest.TestCase):
    def test_unknown_platform_and_language_refused(self):
        base = valid_proposal()
        self.assertIn("PLATFORM_UNKNOWN",
                      codes(evaluate(replace(base, platform="myspace"))))
        self.assertIn("LANGUAGE_UNKNOWN",
                      codes(evaluate(replace(base, language="xx"))))

    def test_rights_not_declared_refused(self):
        self.assertIn(
            "RIGHTS_NOT_DECLARED",
            codes(evaluate(replace(valid_proposal(), rights_declared=False))))

    def test_ai_disclosure_must_be_in_description(self):
        base = valid_proposal()
        description = ("Une description suffisamment longue pour le "
                       "contrat, sans aucune mention de divulgation.")
        self.assertIn(
            "AI_DISCLOSURE_NOT_IN_DESCRIPTION",
            codes(evaluate(replace(base, description=description))))

    def test_auto_publish_request_refused(self):
        report = evaluate(replace(valid_proposal(), request_auto_publish=True))
        self.assertIn("AUTO_PUBLISH_FORBIDDEN", codes(report))
        self.assertFalse(report.auto_publish)


class StructuralErrorsTest(unittest.TestCase):
    def test_bool_duration_and_nan_refused(self):
        base = valid_proposal()
        with self.assertRaises(TypeError):
            replace(base, video_duration_seconds=True)
        with self.assertRaises(ValueError):
            replace(base, video_duration_seconds=float("nan"))
        with self.assertRaises(ValueError):
            replace(base, video_duration_seconds=1.0)

    def test_wrong_types_refused(self):
        base = valid_proposal()
        with self.assertRaises(TypeError):
            replace(base, hashtags=["danse"])  # liste, pas tuple
        with self.assertRaises(TypeError):
            replace(base, rights_declared="oui")
        with self.assertRaises(TypeError):
            Chapter(True, "Intro")
        with self.assertRaises(TypeError):
            evaluate("pas une proposition")

    def test_oversized_inputs_refused_structurally(self):
        base = valid_proposal()
        with self.assertRaises(ValueError):
            replace(base, description="x" * 50001)
        with self.assertRaises(ValueError):
            replace(base, hashtags=tuple("tag" for _ in range(1001)))

    def test_deterministic_ordering(self):
        first = evaluate(broken_proposal())
        second = evaluate(broken_proposal())
        self.assertEqual(first.violations, second.violations)
        self.assertEqual(first.fingerprint, second.fingerprint)


if __name__ == "__main__":
    unittest.main()
