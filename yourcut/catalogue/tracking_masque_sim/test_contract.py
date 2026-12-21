"""Tests du contrat tracking/masque IA : synthétique + refus."""

import copy
import math
import unittest

from .contract import (
    CONFIRMATION_SCHEMA,
    MAX_FRAMES,
    MAX_PROMPT_POINTS,
    SCHEMA,
    TrackingMaskContractError,
    build_tracking_mask_plan,
    confirm_tracking_mask_preview,
)

HASH = "a" * 64
SQUARE = [[0.2, 0.2], [0.6, 0.2], [0.6, 0.6], [0.2, 0.6]]


def frame(t_ms, confidence=0.9, status="safe", **over):
    base = {"t_ms": t_ms, "confidence": confidence, "status": status,
            "mask": copy.deepcopy(SQUARE) if status != "lost" else None,
            "points": [{"point_id": "p1", "x": 0.4, "y": 0.4,
                        "confidence": 0.9}] if status != "lost" else [],
            "face_flagged": False}
    base.update(over)
    return base


def model(**over):
    base = {"model_id": "sam2.1-hiera-large", "version": "2.1",
            "weights_sha256": HASH, "code_licence": "Apache-2.0",
            "weights_licence": "Apache-2.0", "licence_verified": True,
            "attribution": "Meta SAM 2 (exemple synthétique)"}
    base.update(over)
    return base


def consent(**over):
    base = {"granted": True, "scope": "tracking_mask",
            "consent_ref_sha256": "b" * 64, "covers_face_tracking": True}
    base.update(over)
    return base


def req(**over):
    base = {
        "schema": SCHEMA,
        "clip_sha256": HASH,
        "duration_ms": 2000,
        "subject": {"subject_id": "sujet-1", "contains_face": False},
        "model": model(),
        "prompts": [{"t_ms": 0, "x": 0.4, "y": 0.4, "label": "positive"}],
        "frames": [frame(0), frame(1000), frame(2000)],
        "preview": {"required": True, "frame_times_ms": [0, 2000],
                    "overlay": "mask_outline", "show_mask": True,
                    "show_confidence": True},
    }
    base.update(over)
    return base


def confirmation(plan, **over):
    base = {"schema": CONFIRMATION_SCHEMA,
            "plan_fingerprint": plan["plan_fingerprint"],
            "preview_seen": True,
            "preview_frame_times_ms": plan["preview"]["frame_times_ms"],
            "decision": "approve", "reviewer_ref": "rev-1"}
    base.update(over)
    return base


class TrackingMaskContractTests(unittest.TestCase):
    def assert_refused(self, code, request):
        with self.assertRaises(TrackingMaskContractError) as ctx:
            build_tracking_mask_plan(request)
        self.assertEqual(ctx.exception.code, code)

    # --- chemins valides -------------------------------------------------
    def test_safe_plan_requires_preview_and_never_allows_apply(self):
        plan = build_tracking_mask_plan(req())
        self.assertEqual(plan["status"], "preview_required")
        self.assertFalse(plan["apply_allowed"])
        self.assertEqual(plan["derived_overall_status"], "safe")
        self.assertEqual(plan["confidence"]["min"], 0.9)
        self.assertEqual(plan["confidence"]["counts"],
                         {"safe": 3, "uncertain": 0, "lost": 0})
        self.assertFalse(plan["review_required"])
        self.assertEqual(len(plan["plan_fingerprint"]), 64)

    def test_uncertain_and_lost_frames_force_review(self):
        request = req(frames=[
            frame(0),
            frame(1000, confidence=0.5, status="uncertain",
                  points=[{"point_id": "p1", "x": 0.4, "y": 0.4,
                           "confidence": 0.5}]),
            frame(2000, confidence=0.1, status="lost")],
            preview={"required": True, "frame_times_ms": [0, 2000],
                     "overlay": "mask_fill", "show_mask": True,
                     "show_confidence": True})
        plan = build_tracking_mask_plan(request)
        self.assertEqual(plan["derived_overall_status"], "lost")
        self.assertTrue(plan["review_required"])
        self.assertEqual(plan["review_frame_times_ms"], [1000, 2000])
        self.assertEqual(plan["preview"]["worst_frame_t_ms"], 2000)
        self.assertIn("lost_frames_present", plan["warnings"])

    def test_confidence_threshold_boundaries(self):
        ok = req(frames=[frame(0, confidence=0.75),
                         frame(2000, confidence=0.75)],
                 preview={"required": True, "frame_times_ms": [0, 2000],
                          "overlay": "mask_outline", "show_mask": True,
                          "show_confidence": True})
        # point à 0,9 >= 0,75 : frame safe à exactement 0,75 acceptée
        self.assertEqual(build_tracking_mask_plan(ok)["frame_count"], 2)
        lost = req(frames=[frame(0, confidence=0.399, status="lost"),
                           frame(2000)],
                   preview={"required": True,
                            "frame_times_ms": [0, 2000],
                            "overlay": "mask_outline", "show_mask": True,
                            "show_confidence": True})
        self.assertEqual(build_tracking_mask_plan(lost)
                         ["derived_overall_status"], "lost")

    def test_confirm_approve_and_reject(self):
        request = req()
        plan = build_tracking_mask_plan(request)
        approved = confirm_tracking_mask_preview(
            request, confirmation(plan))
        self.assertEqual(approved["status"], "approved_for_apply")
        self.assertTrue(approved["apply_allowed"])
        rejected = confirm_tracking_mask_preview(
            request, confirmation(plan, decision="reject"))
        self.assertEqual(rejected["status"], "rejected")
        self.assertFalse(rejected["apply_allowed"])

    def test_face_with_consent_accepted(self):
        request = req(subject={"subject_id": "sujet-1",
                               "contains_face": True},
                      consent=consent())
        plan = build_tracking_mask_plan(request)
        self.assertTrue(plan["face_flagged"])
        self.assertTrue(plan["consent_asserted"])

    def test_deterministic_and_input_not_mutated(self):
        request = req()
        snapshot = copy.deepcopy(request)
        first = build_tracking_mask_plan(request)
        second = build_tracking_mask_plan(copy.deepcopy(request))
        self.assertEqual(first, second)
        self.assertEqual(request, snapshot)

    # --- confiance faible présentée sûre ---------------------------------
    def test_low_confidence_frame_presented_safe_refused(self):
        bad = req()
        bad["frames"][1]["confidence"] = 0.749
        self.assert_refused("low_confidence_presented_safe", bad)
        bad = req()
        bad["frames"][1].update(confidence=0.39, status="uncertain")
        self.assert_refused("low_confidence_presented_safe", bad)

    def test_low_confidence_point_presented_safe_refused(self):
        bad = req()
        bad["frames"][0]["points"][0]["confidence"] = 0.6
        self.assert_refused("low_confidence_presented_safe", bad)
        bad = req()
        bad["frames"][0].update(status="uncertain", confidence=0.6)
        bad["frames"][0]["points"][0]["confidence"] = 0.2
        self.assert_refused("low_confidence_presented_safe", bad)

    def test_claimed_overall_better_than_frames_refused(self):
        bad = req(claimed_overall_status="safe")
        bad["frames"][1].update(confidence=0.5, status="uncertain")
        bad["frames"][1]["points"][0]["confidence"] = 0.5
        self.assert_refused("low_confidence_presented_safe", bad)
        # revendiquer moins bien que le réel (déclassement) est permis
        ok = req(claimed_overall_status="uncertain")
        self.assertEqual(build_tracking_mask_plan(ok)
                         ["derived_overall_status"], "safe")

    def test_lost_inconsistencies_refused(self):
        bad = req()
        bad["frames"][1].update(status="lost", confidence=0.9)
        self.assert_refused("status_inconsistent", bad)
        bad = req()
        bad["frames"][1].update(status="lost", confidence=0.1)
        self.assert_refused("status_inconsistent", bad)  # masque présent
        bad = req()
        bad["frames"][1].update(status="lost", confidence=0.1, mask=None,
                                points=0)  # falsy mais pas une liste vide
        self.assert_refused("status_inconsistent", bad)

    def test_large_mask_jump_forces_review_despite_high_confidence(self):
        far = [[0.8, 0.8], [1.0, 0.8], [1.0, 1.0], [0.8, 1.0]]
        near = [[0.0, 0.0], [0.2, 0.0], [0.2, 0.2], [0.0, 0.2]]
        request = req(frames=[frame(0, mask=near), frame(2000, mask=far)])
        plan = build_tracking_mask_plan(request)
        self.assertEqual(plan["derived_overall_status"], "safe")
        self.assertTrue(plan["review_required"])
        self.assertEqual(plan["review_frame_times_ms"], [2000])
        self.assertIn("large_mask_jump_between_frames", plan["warnings"])

    # --- NaN / types / bornes --------------------------------------------
    def test_nan_and_inf_refused_everywhere(self):
        for mutate in (
                lambda r: r["frames"][0].update(confidence=math.nan),
                lambda r: r["frames"][0]["mask"][0].__setitem__(0, math.inf),
                lambda r: r["prompts"][0].update(x=math.nan),
                lambda r: r["frames"][0]["points"][0].update(
                    confidence=-math.inf)):
            bad = req()
            mutate(bad)
            self.assert_refused("nan_or_inf", bad)

    def test_bool_and_out_of_bounds_refused(self):
        bad = req()
        bad["frames"][0]["confidence"] = True
        self.assert_refused("confidence_invalid", bad)
        bad = req()
        bad["frames"][0]["mask"][0][0] = 1.01
        self.assert_refused("coordinate_out_of_bounds", bad)
        bad = req()
        bad["prompts"][0]["y"] = -0.1
        self.assert_refused("coordinate_out_of_bounds", bad)
        bad = req()
        bad["frames"][0]["confidence"] = 1.5
        self.assert_refused("confidence_invalid", bad)

    def test_time_monotone_and_bounds(self):
        bad = req()
        bad["frames"][1]["t_ms"] = 0  # doublon, pas strictement croissant
        self.assert_refused("time_not_monotone", bad)
        bad = req()
        bad["frames"][2]["t_ms"] = 2001  # hors durée
        self.assert_refused("time_out_of_bounds", bad)
        bad = req(prompts=[{"t_ms": 1000, "x": 0.4, "y": 0.4,
                            "label": "positive"},
                           {"t_ms": 0, "x": 0.4, "y": 0.4,
                            "label": "negative"}])
        self.assert_refused("time_not_monotone", bad)
        bad = req()
        bad["frames"][0]["t_ms"] = 0.0  # float, pas un entier ms
        self.assert_refused("time_invalid", bad)

    def test_bounded_counts(self):
        bad = req(prompts=[{"t_ms": 0, "x": 0.4, "y": 0.4,
                            "label": "positive"}]
                  * (MAX_PROMPT_POINTS + 1))
        self.assert_refused("too_many_points", bad)
        bad = req(duration_ms=MAX_FRAMES + 1,
                  frames=[frame(t) for t in range(MAX_FRAMES + 1)])
        self.assert_refused("too_many_frames", bad)
        bad = req()
        bad["frames"][0]["points"] = [
            {"point_id": f"p{i}", "x": 0.4, "y": 0.4, "confidence": 0.9}
            for i in range(33)]
        self.assert_refused("too_many_points", bad)
        bad = req(prompts=[{"t_ms": 0, "x": 0.4, "y": 0.4,
                            "label": "negative"}])
        self.assert_refused("prompts_invalid", bad)  # aucun positif

    def test_mask_geometry_refused(self):
        for mask, code in (
                ([[0.2, 0.2], [0.6, 0.6]], "mask_invalid"),
                ([[0.1, 0.1], [0.5, 0.1], [0.9, 0.1]], "mask_degenerate"),
                # nœud papillon : auto-intersectant
                ([[0.1, 0.1], [0.9, 0.9], [0.9, 0.1], [0.1, 0.9]],
                 "mask_self_intersecting"),
                (SQUARE + [SQUARE[0]], "mask_invalid")):  # fermeture répétée
            bad = req()
            bad["frames"][0]["mask"] = copy.deepcopy(mask)
            self.assert_refused(code, bad)

    # --- modèle non épinglé / non licencié -------------------------------
    def test_unpinned_model_refused(self):
        for version in ("latest", "main", "master", "*", ">=2.1", "^2.1",
                        "2.x", "", "sam2"):
            self.assert_refused("model_unpinned",
                                req(model=model(version=version)))
        self.assert_refused("model_unpinned",
                            req(model=model(weights_sha256="abc")))
        bad = req()
        del bad["model"]["weights_sha256"]
        self.assert_refused("missing_keys", bad)
        bad = req(model=model())
        bad["model"]["path"] = "/tmp/poids.pt"
        self.assert_refused("unknown_keys", bad)

    def test_unlicensed_model_refused(self):
        self.assert_refused("model_unlicensed",
                            req(model=model(licence_verified=False)))
        self.assert_refused("model_unlicensed",
                            req(model=model(weights_licence="proprietary")))
        self.assert_refused("model_unlicensed",
                            req(model=model(code_licence="GPL-3.0")))
        self.assert_refused("model_unlicensed",
                            req(model=model(attribution=None)))

    # --- aperçu obligatoire ----------------------------------------------
    def test_preview_mandatory_and_complete(self):
        bad = req()
        del bad["preview"]
        self.assert_refused("missing_keys", bad)
        self.assert_refused("preview_required", req(preview=None))
        bad = req()
        bad["preview"]["required"] = False
        self.assert_refused("preview_required", bad)
        bad = req()
        bad["preview"]["show_confidence"] = False
        self.assert_refused("preview_required", bad)
        bad = req()  # pire frame (toutes à 0,9 : la première) couverte,
        bad["preview"]["frame_times_ms"] = [1000, 2000]  # pas la première
        self.assert_refused("preview_incomplete", bad)
        bad = req(frames=[frame(0), frame(1000, confidence=0.5,
                                         status="uncertain",
                                         points=[{"point_id": "p1",
                                                  "x": 0.4, "y": 0.4,
                                                  "confidence": 0.5}]),
                          frame(2000)])
        # aperçu [0, 2000] évite la pire frame (1000) : refusé
        self.assert_refused("preview_incomplete", bad)
        bad = req()
        bad["preview"]["frame_times_ms"] = [0, 500, 2000]  # pas une frame
        self.assert_refused("preview_invalid", bad)

    def test_confirmation_bypasses_refused(self):
        request = req()
        plan = build_tracking_mask_plan(request)
        cases = [
            (confirmation(plan, preview_seen=False), "preview_required"),
            (confirmation(plan, preview_frame_times_ms=[0]),
             "preview_incomplete"),
            (confirmation(plan, preview_frame_times_ms=[False, 2000]),
             "preview_incomplete"),
            (confirmation(plan, plan_fingerprint="c" * 64),
             "preview_fingerprint_mismatch"),
            (confirmation(plan, decision="maybe"),
             "confirmation_invalid"),
        ]
        for conf, code in cases:
            with self.assertRaises(TrackingMaskContractError) as ctx:
                confirm_tracking_mask_preview(request, conf)
            self.assertEqual(ctx.exception.code, code)
        # demande modifiée après aperçu : empreinte ne correspond plus
        modified = req()
        modified["frames"][1]["mask"] = [[0.1, 0.1], [0.5, 0.1],
                                         [0.5, 0.5], [0.1, 0.5]]
        with self.assertRaises(TrackingMaskContractError) as ctx:
            confirm_tracking_mask_preview(modified, confirmation(plan))
        self.assertEqual(ctx.exception.code, "preview_fingerprint_mismatch")

    # --- consentement visage ---------------------------------------------
    def test_face_without_consent_refused(self):
        self.assert_refused(
            "face_consent_required",
            req(subject={"subject_id": "sujet-1", "contains_face": True}))
        # visage de frame masqué par contains_face=False : refusé aussi
        bad = req()
        bad["frames"][1]["face_flagged"] = True
        self.assert_refused("face_consent_required", bad)
        for over in ({"granted": False}, {"scope": "export"},
                     {"covers_face_tracking": False},
                     {"consent_ref_sha256": "pas-un-hash"}):
            self.assert_refused(
                "face_consent_required",
                req(subject={"subject_id": "sujet-1",
                             "contains_face": True},
                    consent=consent(**over)))

    # --- schéma fermé ------------------------------------------------------
    def test_closed_schema(self):
        self.assert_refused("schema_invalid", req(schema="autre/1"))
        bad = req()
        bad["chemin_clip"] = "/tmp/clip.mp4"
        self.assert_refused("unknown_keys", bad)
        bad = req()
        bad["frames"][0]["note"] = "ok"
        self.assert_refused("unknown_keys", bad)
        bad = req()
        bad["frames"][0]["status"] = ["safe"]  # non hashable : refus propre
        self.assert_refused("status_invalid", bad)
        self.assert_refused("frames_invalid", req(frames=[]))
        self.assert_refused("clip_invalid", req(clip_sha256="xyz"))


if __name__ == "__main__":
    unittest.main()
