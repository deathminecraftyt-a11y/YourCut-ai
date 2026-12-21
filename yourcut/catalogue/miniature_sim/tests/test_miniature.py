"""Tests du prototype miniature — surtout négatifs (refus prouvés)."""
import unittest
from dataclasses import replace

from yourcut.catalogue import miniature_sim
from yourcut.catalogue.miniature_sim import (
    Rect, TextBlock, confirm_preview, contrast_ratio, evaluate,
)
from yourcut.catalogue.miniature_sim.fixtures import (
    broken_proposal, valid_proposal,
)


def codes(report):
    return [v.code for v in report.violations]


def with_block(**changes):
    base = valid_proposal()
    return replace(base, text_blocks=(replace(base.text_blocks[0], **changes),))


class ValidAndPreviewTest(unittest.TestCase):
    def test_valid_requires_preview_never_publishes(self):
        report = evaluate(valid_proposal())
        self.assertTrue(report.passed, report.violations)
        self.assertEqual(report.status, "PREVIEW_REQUIRED")
        self.assertFalse(report.auto_publish)
        self.assertGreaterEqual(report.min_contrast_ratio, 4.5)

    def test_confirm_preview_manual_only(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        approval = confirm_preview(
            proposal, report, preview_asset_id="apercu_001",
            preview_fingerprint=report.fingerprint, human_confirmed=True)
        self.assertEqual(approval.status, "APPROVED_FOR_MANUAL_USE")
        self.assertFalse(approval.auto_publish)

    def test_no_publish_function_exported(self):
        for name in ("publish", "auto_publish", "upload", "post"):
            self.assertFalse(hasattr(miniature_sim, name), name)

    def test_preview_without_human_refused(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        with self.assertRaises(ValueError):
            confirm_preview(proposal, report, preview_asset_id="apercu_001",
                            preview_fingerprint=report.fingerprint,
                            human_confirmed=False)

    def test_preview_stale_after_text_change_refused(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        changed = with_block(text="Autre titre !")
        with self.assertRaises(ValueError):
            confirm_preview(changed, report, preview_asset_id="apercu_001",
                            preview_fingerprint=report.fingerprint,
                            human_confirmed=True)

    def test_preview_fingerprint_mismatch_refused(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        with self.assertRaises(ValueError):
            confirm_preview(proposal, report, preview_asset_id="apercu_001",
                            preview_fingerprint="0" * 64,
                            human_confirmed=True)

    def test_preview_on_blocked_refused(self):
        proposal = broken_proposal()
        report = evaluate(proposal)
        self.assertFalse(report.passed)
        with self.assertRaises(ValueError):
            confirm_preview(proposal, report, preview_asset_id="apercu_001",
                            preview_fingerprint=report.fingerprint,
                            human_confirmed=True)

    def test_forged_report_on_broken_proposal_refused(self):
        from yourcut.catalogue.miniature_sim import MiniatureReport
        proposal = broken_proposal()
        forged = MiniatureReport(
            passed=True, status="PREVIEW_REQUIRED", violations=(),
            warnings=(), fingerprint=proposal.fingerprint(),
            min_contrast_ratio=21.0)
        with self.assertRaises(ValueError):
            confirm_preview(proposal, forged, preview_asset_id="apercu_001",
                            preview_fingerprint=proposal.fingerprint(),
                            human_confirmed=True)

    def test_auto_publish_flag_flipped_after_report_refused(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        flipped = replace(proposal, request_auto_publish=True)
        with self.assertRaises(ValueError):
            confirm_preview(flipped, report, preview_asset_id="apercu_001",
                            preview_fingerprint=report.fingerprint,
                            human_confirmed=True)

    def test_auto_publish_request_is_refusal(self):
        report = evaluate(replace(valid_proposal(), request_auto_publish=True))
        self.assertIn("AUTO_PUBLISH_FORBIDDEN", codes(report))
        self.assertEqual(report.status, "BLOCKED")
        self.assertFalse(report.auto_publish)


class RefusalsTest(unittest.TestCase):
    def test_misleading_declared_refused(self):
        report = evaluate(replace(valid_proposal(), misleading_declared=True))
        self.assertIn("MISLEADING_TEXT_DECLARED", codes(report))

    def test_insufficient_contrast_refused_measured(self):
        report = evaluate(with_block(foreground="#777777",
                                     bg_sample_color="#888888"))
        self.assertIn("CONTRAST_INSUFFICIENT", codes(report))
        self.assertLess(report.min_contrast_ratio, 4.5)

    def test_contrast_just_below_threshold_not_rounded_up(self):
        # #767676 sur blanc ≈ 4.54 passe ; #777777 ≈ 4.48 échoue.
        self.assertLess(contrast_ratio("#777777", "#FFFFFF"), 4.5)
        report = evaluate(with_block(foreground="#777777",
                                     bg_sample_color="#FFFFFF"))
        self.assertIn("CONTRAST_INSUFFICIENT", codes(report))

    def test_unmeasured_contrast_refused(self):
        for changes in ({"bg_sample_color": None},
                        {"bg_sample_count": 0},
                        {"bg_sample_count": 99}):
            with self.subTest(changes=changes):
                self.assertIn("CONTRAST_UNMEASURED",
                              codes(evaluate(with_block(**changes))))

    def test_declared_ratio_lie_refused(self):
        report = evaluate(with_block(foreground="#777777",
                                     bg_sample_color="#888888",
                                     declared_contrast_ratio=21.0))
        self.assertIn("CONTRAST_DECLARED_MISMATCH", codes(report))
        self.assertIn("CONTRAST_INSUFFICIENT", codes(report))

    def test_unknown_license_refused_variants(self):
        for licence in (None, "", "unknown", "inconnue", "proprietary",
                        "free-ish", "cc_by_nc"):
            with self.subTest(licence=licence):
                report = evaluate(replace(valid_proposal(),
                                          image_license=licence))
                self.assertIn("IMAGE_LICENSE_UNKNOWN", codes(report))

    def test_license_without_evidence_refused(self):
        report = evaluate(replace(valid_proposal(), license_evidence_id=None))
        self.assertIn("LICENSE_EVIDENCE_MISSING", codes(report))

    def test_cc_by_without_attribution_refused(self):
        report = evaluate(replace(valid_proposal(), image_license="cc_by",
                                  attribution_text=None))
        self.assertIn("LICENSE_ATTRIBUTION_MISSING", codes(report))
        ok = evaluate(replace(valid_proposal(), image_license="cc_by",
                              attribution_text="Photo : A. Exemple, CC BY"))
        self.assertNotIn("LICENSE_ATTRIBUTION_MISSING", codes(ok))

    def test_ai_origin_without_disclosure_refused(self):
        report = evaluate(replace(valid_proposal(),
                                  ai_disclosure_declared=False))
        self.assertIn("AI_DISCLOSURE_MISSING", codes(report))

    def test_unknown_origin_refused(self):
        report = evaluate(replace(valid_proposal(), image_origin="unknown"))
        self.assertIn("IMAGE_ORIGIN_UNKNOWN", codes(report))


class BoundedTextAndSafeZoneTest(unittest.TestCase):
    def test_text_too_long_block_and_total(self):
        report = evaluate(with_block(text="x" * 41))
        self.assertIn("TEXT_TOO_LONG_BLOCK", codes(report))

    def test_too_many_words(self):
        report = evaluate(with_block(text="un deux trois quatre cinq six sept huit neuf"))
        self.assertIn("TOO_MANY_WORDS", codes(report))

    def test_too_many_blocks_and_overlap(self):
        base = valid_proposal()
        blocks = tuple(replace(base.text_blocks[0], block_id=f"b{i}")
                       for i in range(4))
        report = evaluate(replace(base, text_blocks=blocks))
        self.assertIn("TOO_MANY_TEXT_BLOCKS", codes(report))
        self.assertIn("TEXT_BLOCKS_OVERLAP", codes(report))

    def test_no_text_and_empty_text(self):
        self.assertIn("NO_TEXT_BLOCK",
                      codes(evaluate(replace(valid_proposal(), text_blocks=()))))
        self.assertIn("EMPTY_TEXT", codes(evaluate(with_block(text="   "))))

    def test_too_many_lines(self):
        self.assertIn("TOO_MANY_LINES",
                      codes(evaluate(with_block(text="a\nb\nc\nd"))))

    def test_outside_safe_zone_each_edge(self):
        for bbox in (Rect(0, 80, 700, 140), Rect(80, 0, 700, 140),
                     Rect(600, 80, 700, 140), Rect(80, 620, 700, 140)):
            with self.subTest(bbox=bbox):
                self.assertIn("TEXT_OUTSIDE_SAFE_ZONE",
                              codes(evaluate(with_block(bbox=bbox))))

    def test_exact_safe_zone_edge_passes(self):
        # 1280x720, marge 5 % = 64x36.
        report = evaluate(with_block(bbox=Rect(64, 36, 1152, 648)))
        self.assertNotIn("TEXT_OUTSIDE_SAFE_ZONE", codes(report))

    def test_reserved_zone_intrusion(self):
        report = evaluate(with_block(bbox=Rect(1000, 560, 220, 100)))
        self.assertIn("TEXT_IN_RESERVED_ZONE", codes(report))

    def test_font_too_small_and_too_large(self):
        self.assertIn("FONT_TOO_SMALL",
                      codes(evaluate(with_block(font_px=40))))
        self.assertIn("FONT_TOO_LARGE",
                      codes(evaluate(with_block(font_px=400))))

    def test_overflow_estimate(self):
        report = evaluate(with_block(bbox=Rect(80, 80, 200, 140)))
        self.assertIn("TEXT_OVERFLOWS_BBOX_ESTIMATE", codes(report))

    def test_deceptive_characters(self):
        for text in ("Titre\u202e trompeur", "Titre\u200binvisible",
                     "Titre\x07"):
            with self.subTest(text=repr(text)):
                self.assertIn("DECEPTIVE_CHARACTERS",
                              codes(evaluate(with_block(text=text))))

    def test_all_caps_is_warning_not_violation(self):
        report = evaluate(with_block(text="IL DANSE ENFIN"))
        self.assertTrue(report.passed, report.violations)
        self.assertIn("ALL_CAPS_TEXT", [w.code for w in report.warnings])


class StructuralTest(unittest.TestCase):
    def test_asset_id_only_rejects_paths_urls_files(self):
        for bad in ("../secret.png", "https://x.example/a.png",
                    "/tmp/a.png", "a.png", "data:image/png;base64,AA",
                    "asset 1", "", "a" * 129):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    replace(valid_proposal(), image_asset_id=bad)

    def test_preview_asset_id_also_opaque(self):
        proposal = valid_proposal()
        report = evaluate(proposal)
        with self.assertRaises(ValueError):
            confirm_preview(proposal, report,
                            preview_asset_id="https://x.example/p.png",
                            preview_fingerprint=report.fingerprint,
                            human_confirmed=True)

    def test_bool_as_number_and_nan_rejected(self):
        with self.assertRaises(TypeError):
            with_block(font_px=True)
        with self.assertRaises(ValueError):
            with_block(font_px=float("nan"))
        with self.assertRaises(TypeError):
            replace(valid_proposal(), canvas_width=True)

    def test_alpha_and_bad_colors_rejected(self):
        for bad in ("#FFFFFF80", "white", "#GGGGGG", "FFFFFF"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    with_block(foreground=bad)

    def test_duplicate_block_ids_rejected(self):
        base = valid_proposal()
        with self.assertRaises(ValueError):
            replace(base, text_blocks=(base.text_blocks[0],
                                       base.text_blocks[0]))

    def test_canvas_out_of_bounds_rejected(self):
        with self.assertRaises(ValueError):
            replace(valid_proposal(), canvas_width=100)
        with self.assertRaises(ValueError):
            replace(valid_proposal(), canvas_height=9999)

    def test_wrong_types_rejected(self):
        with self.assertRaises(TypeError):
            evaluate("pas une proposition")
        with self.assertRaises(TypeError):
            TextBlock(block_id="b", text="t", bbox=(0, 0, 1, 1),
                      font_px=72, foreground="#FFFFFF")

    def test_broken_fixture_blocked_with_expected_families(self):
        report = evaluate(broken_proposal())
        self.assertEqual(report.status, "BLOCKED")
        for expected in ("AUTO_PUBLISH_FORBIDDEN", "MISLEADING_TEXT_DECLARED",
                         "IMAGE_LICENSE_UNKNOWN", "AI_DISCLOSURE_MISSING",
                         "CONTRAST_INSUFFICIENT", "TEXT_OUTSIDE_SAFE_ZONE",
                         "TEXT_TOO_LONG_BLOCK"):
            self.assertIn(expected, codes(report))
        # Tri déterministe.
        self.assertEqual(codes(report), sorted(codes(report)))


if __name__ == "__main__":
    unittest.main()
