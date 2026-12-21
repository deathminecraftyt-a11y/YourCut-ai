"""Tests du prototype contrat floutage visages/plaques (logique pure)."""
import dataclasses
import math
import unittest
from datetime import date

from yourcut.catalogue.face_privacy_sim.contract import (
    Box, Consent, Effect, Keyframe, Plan, PreviewReceipt, Region,
    evaluate, make_preview_receipt, plan_fingerprint, plan_from_dict,
    region_box_at,
)
from yourcut.catalogue.face_privacy_sim.fixtures import broken_plan, valid_plan


def codes(decision):
    return [f.code for f in decision.refusals]


def with_preview(plan, frames=(0, 30, 60, 90, 120), confirmed=True,
                 reviewer="relecteur"):
    return dataclasses.replace(
        plan, preview=make_preview_receipt(plan, reviewer, frames, confirmed))


class TestFixtures(unittest.TestCase):
    def test_valid_plan_allowed(self):
        d = evaluate(valid_plan())
        self.assertTrue(d.allowed)
        self.assertEqual(d.refusals, ())
        self.assertEqual(len(d.fingerprint), 64)

    def test_broken_plan_refused_with_expected_codes(self):
        d = evaluate(broken_plan())
        self.assertFalse(d.allowed)
        self.assertEqual(codes(d), [
            "COMPLETENESS_NOT_ATTESTED", "CONSENT_EXPIRED",
            "CONSENT_GUARDIAN_REQUIRED", "CONSENT_REVOKED",
            "CONSENT_SCOPE_MISSING", "EFFECT_TOO_WEAK", "MARGIN_TOO_SMALL",
            "PREVIEW_MISSING", "PROVENANCE_MISSING",
            "TRACKING_EDGE_UNCOVERED", "TRACKING_GAP_TOO_LARGE"])

    def test_deterministic(self):
        self.assertEqual(evaluate(broken_plan()), evaluate(broken_plan()))
        self.assertEqual(plan_fingerprint(valid_plan()),
                         plan_fingerprint(valid_plan()))


class TestFailClosed(unittest.TestCase):
    def test_no_regions_refused(self):
        plan = dataclasses.replace(valid_plan(), regions=())
        plan = with_preview(plan, frames=())
        self.assertIn("NO_REGIONS_DECLARED", codes(evaluate(plan)))

    def test_completeness_not_attested_refused(self):
        plan = dataclasses.replace(valid_plan(), completeness_attested=False)
        plan = with_preview(plan)
        self.assertIn("COMPLETENESS_NOT_ATTESTED", codes(evaluate(plan)))

    def test_missing_consent_refused(self):
        plan = dataclasses.replace(valid_plan(), consent=None)
        plan = with_preview(plan)
        self.assertIn("CONSENT_MISSING", codes(evaluate(plan)))

    def test_expired_and_revoked_and_scope(self):
        for consent, code in [
            (Consent("self", ("privacy_blur",), date(2026, 12, 20)),
             "CONSENT_EXPIRED"),
            (Consent("self", ("privacy_blur",), date(2027, 1, 1), revoked=True),
             "CONSENT_REVOKED"),
            (Consent("self", ("export",), date(2027, 1, 1)),
             "CONSENT_SCOPE_MISSING"),
        ]:
            plan = with_preview(dataclasses.replace(valid_plan(),
                                                    consent=consent))
            self.assertIn(code, codes(evaluate(plan)))

    def test_consent_valid_on_expiry_day(self):
        consent = Consent("self", ("privacy_blur",), date(2026, 12, 21))
        plan = with_preview(dataclasses.replace(valid_plan(), consent=consent))
        self.assertTrue(evaluate(plan).allowed)

    def test_minor_requires_guardian(self):
        face = dataclasses.replace(valid_plan().regions[0],
                                   subject_minor_declared=True)
        plan = dataclasses.replace(valid_plan(), regions=(face,))
        plan = with_preview(plan, frames=(0, 30, 60, 90))
        self.assertIn("CONSENT_GUARDIAN_REQUIRED", codes(evaluate(plan)))
        guardian = Consent("guardian", ("privacy_blur",), date(2027, 1, 1))
        plan = with_preview(dataclasses.replace(plan, consent=guardian),
                            frames=(0, 30, 60, 90))
        self.assertTrue(evaluate(plan).allowed)

    def test_weak_effect_and_small_margin(self):
        for effect, code in [
            (Effect("blur", 0.59, 0.2), "EFFECT_TOO_WEAK"),
            (Effect("blur", 0.8, 0.09), "MARGIN_TOO_SMALL"),
        ]:
            plan = with_preview(dataclasses.replace(valid_plan(),
                                                    effect=effect))
            self.assertIn(code, codes(evaluate(plan)))

    def test_effect_at_thresholds_allowed(self):
        plan = with_preview(dataclasses.replace(
            valid_plan(), effect=Effect("black_box", 0.60, 0.10)))
        self.assertTrue(evaluate(plan).allowed)

    def test_region_beyond_clip_and_too_small_and_provenance(self):
        face = valid_plan().regions[0]
        beyond = dataclasses.replace(
            face, end_frame=150,
            keyframes=face.keyframes[:-1] + (Keyframe(150, face.keyframes[-1].box),))
        plan = with_preview(dataclasses.replace(valid_plan(),
                                                regions=(beyond,)),
                            frames=(0, 30, 60, 90, 120, 150))
        self.assertIn("REGION_BEYOND_CLIP", codes(evaluate(plan)))

        tiny = dataclasses.replace(
            face, keyframes=tuple(
                Keyframe(k.frame, Box(0.4, 0.3, 0.005, 0.16))
                for k in face.keyframes))
        plan = with_preview(dataclasses.replace(valid_plan(), regions=(tiny,)),
                            frames=(0, 30, 60, 90))
        self.assertIn("REGION_TOO_SMALL", codes(evaluate(plan)))

        anon = dataclasses.replace(face, provenance="  ")
        plan = with_preview(dataclasses.replace(valid_plan(), regions=(anon,)),
                            frames=(0, 30, 60, 90))
        self.assertIn("PROVENANCE_MISSING", codes(evaluate(plan)))


class TestTrackingDeclared(unittest.TestCase):
    def _plan_with_face(self, face, frames=(0, 30, 60, 90)):
        plan = dataclasses.replace(valid_plan(), regions=(face,))
        return with_preview(plan, frames=frames)

    def test_edge_uncovered(self):
        face = dataclasses.replace(valid_plan().regions[0], end_frame=95)
        self.assertIn("TRACKING_EDGE_UNCOVERED",
                      codes(evaluate(self._plan_with_face(
                          face, frames=(0, 30, 60, 90, 95)))))

    def test_gap_at_limit_ok_over_limit_refused(self):
        base = valid_plan().regions[0]  # fps 30 -> écart max 30
        ok = dataclasses.replace(base, end_frame=60, keyframes=(
            Keyframe(0, Box(0.4, 0.3, 0.12, 0.16)),
            Keyframe(30, Box(0.41, 0.3, 0.12, 0.16)),
            Keyframe(60, Box(0.42, 0.3, 0.12, 0.16))))
        self.assertTrue(evaluate(self._plan_with_face(
            ok, frames=(0, 30, 60))).allowed)
        gap = dataclasses.replace(base, end_frame=62, keyframes=(
            Keyframe(0, Box(0.4, 0.3, 0.12, 0.16)),
            Keyframe(31, Box(0.41, 0.3, 0.12, 0.16)),
            Keyframe(62, Box(0.42, 0.3, 0.12, 0.16))))
        self.assertIn("TRACKING_GAP_TOO_LARGE", codes(evaluate(
            self._plan_with_face(gap, frames=(0, 31, 62)))))

    def test_jump_suspect(self):
        base = valid_plan().regions[0]
        jump = dataclasses.replace(base, end_frame=30, keyframes=(
            Keyframe(0, Box(0.05, 0.3, 0.12, 0.16)),
            Keyframe(30, Box(0.80, 0.3, 0.12, 0.16))))
        self.assertIn("TRACKING_JUMP_SUSPECT", codes(evaluate(
            self._plan_with_face(jump, frames=(0, 30)))))

    def test_interpolation_and_no_extrapolation(self):
        face = valid_plan().regions[0]
        mid = region_box_at(face, 15)
        self.assertAlmostEqual(mid.x, 0.415)
        self.assertIsNone(region_box_at(face, -1))
        self.assertIsNone(region_box_at(face, 91))
        # Bord déclaré mais non suivi par un keyframe : None, pas de clamp.
        edge = dataclasses.replace(face, end_frame=95)
        self.assertIsNone(region_box_at(edge, 93))
        expanded = region_box_at(face, 0, margin_ratio=0.2)
        self.assertAlmostEqual(expanded.x, 0.40 - 0.12 * 0.2)
        self.assertAlmostEqual(expanded.w, 0.12 * 1.4)

    def test_edge_box_warns_but_does_not_block(self):
        base = valid_plan().regions[0]
        edge = dataclasses.replace(base, end_frame=30, keyframes=(
            Keyframe(0, Box(0.0, 0.3, 0.12, 0.16)),
            Keyframe(30, Box(0.0, 0.3, 0.12, 0.16))))
        d = evaluate(self._plan_with_face(edge, frames=(0, 30)))
        self.assertTrue(d.allowed)
        self.assertIn("EDGE_MARGIN_CLIPPED", [w.code for w in d.warnings])


class TestPreviewMandatory(unittest.TestCase):
    def test_missing_preview(self):
        plan = dataclasses.replace(valid_plan(), preview=None)
        self.assertIn("PREVIEW_MISSING", codes(evaluate(plan)))

    def test_stale_preview_after_any_change(self):
        plan = valid_plan()
        changed = dataclasses.replace(
            plan, effect=Effect("blur", 0.9, 0.2))  # aperçu ancien conservé
        self.assertIn("PREVIEW_STALE", codes(evaluate(changed)))

    def test_evaluation_date_change_does_not_stale_preview(self):
        plan = dataclasses.replace(valid_plan(),
                                   evaluation_date=date(2026, 12, 22))
        self.assertTrue(evaluate(plan).allowed)

    def test_not_confirmed_and_reviewer_missing(self):
        plan = with_preview(dataclasses.replace(valid_plan(), preview=None),
                            confirmed=False)
        self.assertIn("PREVIEW_NOT_CONFIRMED", codes(evaluate(plan)))
        plan = with_preview(dataclasses.replace(valid_plan(), preview=None),
                            reviewer=" ")
        self.assertIn("PREVIEW_REVIEWER_MISSING", codes(evaluate(plan)))

    def test_coverage_requires_bounds_and_density(self):
        base = dataclasses.replace(valid_plan(), preview=None)
        missing_bound = with_preview(base, frames=(30, 60, 90, 120))
        self.assertIn("PREVIEW_COVERAGE_INSUFFICIENT",
                      codes(evaluate(missing_bound)))
        sparse = with_preview(base, frames=(0, 90, 120))
        # visage 0..90 : écart 90 > 60 (2 s à 30 fps)
        self.assertIn("PREVIEW_COVERAGE_INSUFFICIENT",
                      codes(evaluate(sparse)))


class TestStructuralRefusals(unittest.TestCase):
    def test_box_bounds(self):
        for args in [(-0.1, 0.3, 0.1, 0.1), (0.95, 0.3, 0.1, 0.1),
                     (0.4, 0.3, 0.0, 0.1), (0.4, 0.3, -0.1, 0.1),
                     (math.nan, 0.3, 0.1, 0.1), (0.4, 0.3, math.inf, 0.1)]:
            with self.assertRaises((ValueError, TypeError)):
                Box(*args)
        with self.assertRaises(TypeError):
            Box(True, 0.3, 0.1, 0.1)  # booléen != nombre

    def test_unknown_kinds_and_detection_source_refused(self):
        face = valid_plan().regions[0]
        with self.assertRaises(ValueError):
            dataclasses.replace(face, kind="person")
        with self.assertRaises(ValueError):
            dataclasses.replace(face, source="automatic_detection")
        with self.assertRaises(ValueError):
            Effect("mosaic_reversible", 0.8, 0.2)

    def test_duplicate_ids_unsorted_keyframes_empty_keyframes(self):
        plan = valid_plan()
        with self.assertRaises(ValueError):
            dataclasses.replace(plan, regions=(plan.regions[0],
                                               plan.regions[0]))
        face = plan.regions[0]
        with self.assertRaises(ValueError):
            dataclasses.replace(face, keyframes=tuple(
                reversed(face.keyframes)))
        with self.assertRaises(ValueError):
            dataclasses.replace(face, keyframes=())

    def test_plan_bounds(self):
        with self.assertRaises(ValueError):
            dataclasses.replace(valid_plan(), fps=0)
        with self.assertRaises(ValueError):
            dataclasses.replace(valid_plan(), clip_frames=0)
        with self.assertRaises(TypeError):
            evaluate({"not": "a plan"})


def _valid_dict():
    return {
        "clip_id": "clip-demo", "clip_frames": 150, "fps": 30,
        "regions": [{
            "region_id": "visage-1", "kind": "face", "start_frame": 0,
            "end_frame": 30, "source": "manual_declaration",
            "provenance": "démo", "subject_minor_declared": False,
            "keyframes": [
                {"frame": 0, "box": {"x": 0.4, "y": 0.3, "w": 0.12, "h": 0.16}},
                {"frame": 30, "box": {"x": 0.42, "y": 0.3, "w": 0.12, "h": 0.16}},
            ]}],
        "effect": {"kind": "blur", "strength": 0.8, "margin_ratio": 0.2},
        "completeness_attested": True, "evaluation_date": "2026-12-21",
        "consent": {"granted_by_role": "self", "scopes": ["privacy_blur"],
                    "valid_until": "2027-06-01", "revoked": False},
        "preview": None,
    }


class TestDictParser(unittest.TestCase):
    def test_roundtrip_then_preview_allows(self):
        plan = plan_from_dict(_valid_dict())
        plan = with_preview(plan, frames=(0, 30))
        self.assertTrue(evaluate(plan).allowed)

    def test_identity_keys_forbidden_everywhere(self):
        for mutate in [
            lambda d: d.update({"person_id": "x"}),
            lambda d: d["regions"][0].update({"name": "x"}),
            lambda d: d["regions"][0].update({"embedding": [0.1]}),
            lambda d: d["regions"][0].update({"plate_text": "AB-123"}),
            lambda d: d["consent"].update({"face_id": "x"}),
        ]:
            data = _valid_dict()
            mutate(data)
            with self.assertRaises(ValueError):
                plan_from_dict(data)

    def test_unknown_and_missing_keys_refused(self):
        data = _valid_dict()
        data["surprise"] = 1
        with self.assertRaises(ValueError):
            plan_from_dict(data)
        data = _valid_dict()
        del data["consent"]
        with self.assertRaises(ValueError):
            plan_from_dict(data)


if __name__ == "__main__":
    unittest.main()
