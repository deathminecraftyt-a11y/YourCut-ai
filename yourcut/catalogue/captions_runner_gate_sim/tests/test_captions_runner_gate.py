"""Tests du gate runner captions+voix (logique pure, aucun rendu)."""
from __future__ import annotations

import dataclasses
import math
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.catalogue.captions_runner_gate_sim import (
    NOW, Consent, Preview, Segment, Voice, broken_plan, evaluate,
    plan_fingerprint, valid_plan,
)
from yourcut.catalogue.captions_runner_gate_sim.gate import GateReport


def codes(plan, now=NOW):
    return evaluate(plan, now=now).codes


def with_preview(plan, **overrides):
    """Re-signe l'aperçu pour le plan courant (isole le verrou testé)."""
    preview = Preview(
        plan_fingerprint=plan_fingerprint(plan),
        generated_at=NOW - timedelta(hours=1),
        approved_at=NOW - timedelta(minutes=30),
        approved_by="nlox",
        covers_full_duration=True,
    )
    if overrides:
        preview = dataclasses.replace(preview, **overrides)
    return dataclasses.replace(plan, preview=preview)


class TestVerdictGlobal(unittest.TestCase):
    def test_valid_plan_passes_and_never_renders(self):
        report = evaluate(valid_plan(), now=NOW)
        self.assertIsInstance(report, GateReport)
        self.assertTrue(report.passed)
        self.assertEqual(report.violations, ())
        self.assertFalse(report.render_performed)

    def test_broken_plan_fails_one_violation_per_lock_at_least(self):
        found = set(codes(broken_plan()))
        self.assertTrue({
            "transcription_engine_undeclared",
            "transcription_not_human_reviewed",
            "burn_in_below_safe_zone",
            "voice_disclosure_missing",
            "voice_clone_without_consent",
            "preview_missing",
        } <= found)

    def test_violations_sorted_deterministically(self):
        report = evaluate(broken_plan(), now=NOW)
        keys = [(v.code, v.detail) for v in report.violations]
        self.assertEqual(keys, sorted(keys))

    def test_fingerprint_stable_and_sensitive(self):
        plan = valid_plan()
        self.assertEqual(plan_fingerprint(plan), plan_fingerprint(valid_plan()))
        changed = dataclasses.replace(
            plan, burn_in=dataclasses.replace(plan.burn_in, font_px=60.0))
        self.assertNotEqual(plan_fingerprint(plan), plan_fingerprint(changed))


class TestTranscriptionDeclaree(unittest.TestCase):
    def test_manual_source_needs_no_review_nor_engine(self):
        plan = valid_plan()
        plan = dataclasses.replace(plan, transcription=dataclasses.replace(
            plan.transcription, source="manual", human_reviewed=False,
            engine_declared=None))
        self.assertTrue(evaluate(with_preview(plan), now=NOW).passed)

    def test_empty_transcription_refused(self):
        plan = valid_plan()
        plan = dataclasses.replace(plan, transcription=dataclasses.replace(
            plan.transcription, segments=()))
        self.assertIn("transcription_empty", codes(with_preview(plan)))

    def test_overlap_and_beyond_duration_and_empty_text(self):
        plan = valid_plan()
        segs = (Segment(0, 2000, "a"), Segment(1500, 5000, "  "))
        plan = dataclasses.replace(plan, transcription=dataclasses.replace(
            plan.transcription, segments=segs))
        found = set(codes(with_preview(plan)))
        self.assertIn("segment_overlap_or_unordered", found)
        self.assertIn("segment_beyond_duration", found)
        self.assertIn("segment_text_empty", found)

    def test_invalid_bounds(self):
        plan = valid_plan()
        plan = dataclasses.replace(plan, transcription=dataclasses.replace(
            plan.transcription, segments=(Segment(1000, 1000, "x"),)))
        self.assertIn("segment_bounds_invalid", codes(with_preview(plan)))

    def test_duration_over_shorts_bound(self):
        plan = dataclasses.replace(valid_plan(), duration_ms=180_001)
        self.assertIn("duration_over_shorts_bound", codes(with_preview(plan)))


class TestZoneSure(unittest.TestCase):
    def _with_box(self, **kw):
        plan = valid_plan()
        plan = dataclasses.replace(
            plan, burn_in=dataclasses.replace(plan.burn_in, **kw))
        return codes(with_preview(plan))

    def test_box_edges_exactly_on_safe_zone_pass(self):
        found = self._with_box(box_left=0.16, box_right=0.84,
                               box_top=0.08, box_bottom=0.75)
        self.assertNotIn("burn_in_below_safe_zone", found)
        self.assertNotIn("burn_in_side_outside_safe_zone", found)
        self.assertNotIn("burn_in_above_safe_zone", found)

    def test_each_side_outside_safe_zone(self):
        self.assertIn("burn_in_above_safe_zone", self._with_box(box_top=0.07))
        self.assertIn("burn_in_below_safe_zone", self._with_box(box_bottom=0.76))
        self.assertIn("burn_in_side_outside_safe_zone", self._with_box(box_left=0.15))
        self.assertIn("burn_in_side_outside_safe_zone", self._with_box(box_right=0.85))

    def test_degenerate_box(self):
        self.assertIn("burn_in_box_degenerate",
                      self._with_box(box_left=0.5, box_right=0.5))

    def test_font_range_scales_with_frame_height(self):
        self.assertIn("burn_in_font_out_of_range", self._with_box(font_px=43.9))
        self.assertIn("burn_in_font_out_of_range", self._with_box(font_px=64.1))
        # Cadre moitié hauteur : 30,5 px = équivalent 61 px à 1920.
        found = self._with_box(frame_height=960, font_px=30.5)
        self.assertNotIn("burn_in_font_out_of_range", found)

    def test_contrast_below_aa(self):
        self.assertIn("burn_in_contrast_below_aa",
                      self._with_box(declared_contrast=4.49))
        self.assertNotIn("burn_in_contrast_below_aa",
                         self._with_box(declared_contrast=4.5))


class TestVoixConsentement(unittest.TestCase):
    def _with_voice(self, voice):
        plan = dataclasses.replace(valid_plan(), voice=voice)
        return codes(with_preview(plan))

    def test_none_and_original_voices_free(self):
        self.assertNotIn("voice_disclosure_missing",
                         self._with_voice(Voice(mode="none")))
        self.assertNotIn("voice_disclosure_missing",
                         self._with_voice(Voice(mode="original")))

    def test_tts_needs_disclosure_but_no_consent(self):
        self.assertIn("voice_disclosure_missing",
                      self._with_voice(Voice(mode="tts_synthetic")))
        found = self._with_voice(
            Voice(mode="tts_synthetic", disclosure_declared=True))
        self.assertNotIn("voice_disclosure_missing", found)
        self.assertNotIn("voice_clone_without_consent", found)

    def _consent(self, **kw):
        base = dict(
            subject_id="voix-x", scopes=frozenset({"voice_clone"}),
            proof_ref="preuve-1", granted_at=NOW - timedelta(days=1),
            expires_at=NOW + timedelta(days=30),
        )
        base.update(kw)
        return Consent(**base)

    def test_clone_consent_variants(self):
        clone = lambda c, **kw: Voice(  # noqa: E731
            mode="cloned", disclosure_declared=True, consent=c, **kw)
        self.assertIn("consent_expired", self._with_voice(clone(
            self._consent(expires_at=NOW - timedelta(seconds=1)))))
        self.assertIn("consent_expired", self._with_voice(clone(
            self._consent(expires_at=NOW))))  # expiration == now : expiré
        self.assertIn("consent_not_yet_granted", self._with_voice(clone(
            self._consent(granted_at=NOW + timedelta(days=1),
                          expires_at=NOW + timedelta(days=2)))))
        self.assertIn("consent_not_revocable", self._with_voice(clone(
            self._consent(revocable=False))))
        self.assertIn("voice_clone_minor_forbidden", self._with_voice(clone(
            self._consent(subject_is_minor=True))))
        self.assertIn("consent_scope_missing_commercial", self._with_voice(
            clone(self._consent(), commercial_use=True)))
        self.assertIn("consent_scope_missing_clone", self._with_voice(clone(
            self._consent(scopes=frozenset({"impersonation"})))))

    def test_impersonation_needs_covering_consent(self):
        bare = Voice(mode="tts_synthetic", disclosure_declared=True,
                     imitates_real_person=True)
        self.assertIn("impersonation_without_consent", self._with_voice(bare))
        covered = Voice(
            mode="cloned", disclosure_declared=True, imitates_real_person=True,
            consent=self._consent(scopes=frozenset(
                {"voice_clone", "impersonation"})))
        self.assertNotIn("impersonation_without_consent",
                         self._with_voice(covered))


class TestApercuObligatoire(unittest.TestCase):
    def test_missing_preview_blocks_even_perfect_plan(self):
        plan = dataclasses.replace(valid_plan(), preview=None)
        self.assertEqual(codes(plan), ("preview_missing",))

    def test_stale_preview_after_plan_change(self):
        plan = valid_plan()
        changed = dataclasses.replace(
            plan, burn_in=dataclasses.replace(plan.burn_in, font_px=60.0))
        self.assertIn("preview_stale_plan_changed", codes(changed))

    def test_partial_unapproved_and_time_travel(self):
        plan = valid_plan()
        self.assertIn("preview_partial_coverage", codes(with_preview(
            plan, covers_full_duration=False)))
        self.assertIn("preview_not_approved", codes(with_preview(
            plan, approved_at=None, approved_by=None)))
        self.assertIn("preview_approved_before_generation", codes(with_preview(
            plan, approved_at=NOW - timedelta(hours=2))))
        self.assertIn("preview_from_future", codes(with_preview(
            plan, generated_at=NOW + timedelta(hours=1),
            approved_at=NOW + timedelta(hours=2))))
        self.assertIn("preview_approved_in_future", codes(with_preview(
            plan, approved_at=NOW + timedelta(minutes=5))))

    def test_int_and_float_font_same_fingerprint(self):
        plan = valid_plan()
        as_int = dataclasses.replace(
            plan, burn_in=dataclasses.replace(plan.burn_in, font_px=61))
        self.assertEqual(plan_fingerprint(plan), plan_fingerprint(as_int))


class TestStructureFailClosed(unittest.TestCase):
    def test_bool_is_not_a_number(self):
        plan = valid_plan()
        with self.assertRaises(TypeError):
            dataclasses.replace(plan.burn_in, font_px=True)
        with self.assertRaises(TypeError):
            Segment(True, 100, "x")

    def test_nan_and_inf_refused(self):
        plan = valid_plan()
        with self.assertRaises(ValueError):
            dataclasses.replace(plan.burn_in, box_top=math.nan)
        with self.assertRaises(ValueError):
            dataclasses.replace(plan.burn_in, declared_contrast=math.inf)

    def test_naive_datetimes_refused(self):
        naive = datetime(2026, 12, 21, 16, 0)
        with self.assertRaises(ValueError):
            evaluate(valid_plan(), now=naive)
        with self.assertRaises(ValueError):
            Preview(plan_fingerprint="0" * 64, generated_at=naive)

    def test_bad_fingerprint_and_unknown_enums_refused(self):
        with self.assertRaises(ValueError):
            Preview(plan_fingerprint="XYZ", generated_at=NOW)
        with self.assertRaises(ValueError):
            Voice(mode="robot")
        plan = valid_plan()
        with self.assertRaises(ValueError):
            dataclasses.replace(plan.transcription, language="français")
        with self.assertRaises(ValueError):
            Consent(subject_id="x", scopes=frozenset({"tout"}),
                    proof_ref="p-1", granted_at=NOW,
                    expires_at=NOW + timedelta(days=1))

    def test_wrong_types_refused(self):
        with self.assertRaises(TypeError):
            evaluate({"job_id": "x"}, now=NOW)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            dataclasses.replace(valid_plan(), preview="aperçu.png")


if __name__ == "__main__":
    unittest.main()
