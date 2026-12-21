"""Tests du contrat synchronisation multicaméra : fixtures + refus.

Fixtures déterministes : aucun aléa, aucun float attendu en sortie,
toutes les valeurs attendues sont des rationnels calculés à la main.
"""

import copy
import json
import math
import unittest

from .contract import (
    PLAN_SCHEMA,
    PROPOSAL_SCHEMA,
    SCHEMA,
    MulticamSyncError,
    apply_sync,
    propose_sync,
)


def r(num, den=1):
    return {"num": num, "den": den}


def cam(camera_id, offset, duration, confidence, method="waveform", drift=r(0)):
    return {
        "camera_id": camera_id,
        "offset_seconds": offset,
        "duration_seconds": duration,
        "confidence": confidence,
        "method": method,
        "drift_ppm": drift,
    }


def fixture_safe():
    """3 caméras, verdict safe attendu.

    Fenêtre commune : début max(0, 3/2, -5/4) = 3/2 ;
    fin min(3600, 7183/2, 14795/4) = 7183/2 ; durée 3590.
    Dérive cam_b : 3590 * 25 / 1e6 = 359/4000 <= tolérance 1/10.
    Dérive cam_c : 3700 * -10 / 1e6 = -37/1000, |.| <= 1/10.
    Confiance cam_c = 9/10 : exactement au seuil, donc sûre.
    """
    return {
        "schema": SCHEMA,
        "reference_camera_id": "cam_a",
        "tolerance_seconds": r(1, 10),
        "cameras": [
            cam("cam_a", r(0), r(3600), r(99, 100)),
            cam("cam_b", r(3, 2), r(3590), r(19, 20), drift=r(25)),
            cam("cam_c", r(-5, 4), r(3700), r(9, 10),
                method="timecode", drift=r(-10)),
        ],
    }


def plan_for(proposal, **over):
    plan = {
        "schema": PLAN_SCHEMA,
        "proposal_id": proposal["proposal_id"],
        "decision": "approved",
        "approver": "nlox",
        "approved_offsets": {
            c["camera_id"]: dict(c["offset_seconds"])
            for c in proposal["cameras"]
        },
    }
    plan.update(over)
    return plan


class RefusalMixin:
    def assertRefused(self, code, fn, *args):
        with self.assertRaises(MulticamSyncError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)


class TestProposal(RefusalMixin, unittest.TestCase):
    def test_safe_fixture_exact(self):
        proposal = propose_sync(fixture_safe())
        self.assertEqual(proposal["schema"], PROPOSAL_SCHEMA)
        self.assertIs(proposal["applied"], False)
        self.assertIs(proposal["requires_approved_plan"], True)
        self.assertEqual(proposal["verdict"], "safe")
        self.assertEqual(proposal["uncertainty_reasons"], {})
        self.assertEqual(proposal["common_window"], {
            "start_seconds": r(3, 2),
            "end_seconds": r(7183, 2),
            "duration_seconds": r(3590),
        })
        by_id = {c["camera_id"]: c for c in proposal["cameras"]}
        self.assertEqual(by_id["cam_b"]["drift_end_seconds"], r(359, 4000))
        self.assertEqual(by_id["cam_b"]["drift_correction_ppm"], r(-25))
        self.assertEqual(by_id["cam_c"]["drift_end_seconds"], r(-37, 1000))
        self.assertEqual(by_id["cam_c"]["offset_seconds"], r(-5, 4))

    def test_no_float_anywhere_in_output(self):
        blob = json.dumps(propose_sync(fixture_safe()))
        # Sérialisable et sans littéral flottant (point décimal/exposant).
        self.assertNotIn(".", blob.replace(PROPOSAL_SCHEMA, ""))
        self.assertNotIn("NaN", blob)
        self.assertNotIn("Infinity", blob)

    def test_exact_third_offset_preserved(self):
        req = fixture_safe()
        req["cameras"][1]["offset_seconds"] = r(1, 3)
        proposal = propose_sync(req)
        by_id = {c["camera_id"]: c for c in proposal["cameras"]}
        self.assertEqual(by_id["cam_b"]["offset_seconds"], r(1, 3))
        self.assertEqual(proposal["common_window"]["start_seconds"], r(1, 3))

    def test_unreduced_input_normalized(self):
        req = fixture_safe()
        req["cameras"][1]["offset_seconds"] = r(6, 4)
        proposal = propose_sync(req)
        by_id = {c["camera_id"]: c for c in proposal["cameras"]}
        self.assertEqual(by_id["cam_b"]["offset_seconds"], r(3, 2))

    def test_deterministic_id_order_independent(self):
        a = propose_sync(fixture_safe())
        req = fixture_safe()
        req["cameras"] = list(reversed(req["cameras"]))
        b = propose_sync(req)
        self.assertEqual(a["proposal_id"], b["proposal_id"])
        self.assertEqual(len(a["proposal_id"]), 64)

    def test_request_not_mutated(self):
        req = fixture_safe()
        snapshot = copy.deepcopy(req)
        propose_sync(req)
        self.assertEqual(req, snapshot)

    def test_low_confidence_is_uncertain_not_safe(self):
        req = fixture_safe()
        req["cameras"][1]["confidence"] = r(89, 100)  # juste sous 9/10
        proposal = propose_sync(req)
        self.assertEqual(proposal["verdict"], "uncertain")
        self.assertEqual(proposal["uncertainty_reasons"],
                         {"cam_b": ["low_confidence"]})

    def test_drift_at_tolerance_boundary_is_safe(self):
        req = fixture_safe()
        # 1000 s * 100 ppm / 1e6 = 1/10 = tolérance exacte : dans la borne.
        req["cameras"][1]["duration_seconds"] = r(1000)
        req["cameras"][1]["drift_ppm"] = r(100)
        self.assertEqual(propose_sync(req)["verdict"], "safe")

    def test_drift_beyond_tolerance_is_uncertain(self):
        req = fixture_safe()
        req["cameras"][1]["drift_ppm"] = r(100)  # 3590*100/1e6 = 359/1000 > 1/10
        proposal = propose_sync(req)
        self.assertEqual(proposal["verdict"], "uncertain")
        self.assertEqual(proposal["uncertainty_reasons"],
                         {"cam_b": ["drift_exceeds_tolerance"]})

    def test_claimed_safe_honest_is_accepted(self):
        req = fixture_safe()
        req["claimed_verdict"] = "safe"
        self.assertEqual(propose_sync(req)["verdict"], "safe")

    def test_claimed_uncertain_understatement_accepted(self):
        req = fixture_safe()
        req["claimed_verdict"] = "uncertain"
        self.assertEqual(propose_sync(req)["verdict"], "safe")


class TestProposalRefusals(RefusalMixin, unittest.TestCase):
    def mutate(self, fn):
        req = fixture_safe()
        fn(req)
        return req

    def test_nan_offset_refused(self):
        req = self.mutate(lambda q: q["cameras"][1].update(
            offset_seconds=math.nan))
        self.assertRefused("not_an_object", propose_sync, req)

    def test_nan_inside_rational_refused(self):
        req = self.mutate(lambda q: q["cameras"][1].update(
            offset_seconds={"num": math.nan, "den": 1}))
        self.assertRefused("not_exact_rational", propose_sync, req)

    def test_infinite_and_float_offsets_refused(self):
        for bad in (math.inf, -math.inf, 1.5, "3/2", True, None):
            req = self.mutate(lambda q, b=bad: q["cameras"][1].update(
                offset_seconds=b))
            with self.assertRaises(MulticamSyncError, msg=repr(bad)):
                propose_sync(req)

    def test_bool_numerator_refused(self):
        req = self.mutate(lambda q: q["cameras"][1].update(
            offset_seconds={"num": True, "den": 1}))
        self.assertRefused("not_exact_rational", propose_sync, req)

    def test_zero_and_negative_denominator_refused(self):
        for den in (0, -2):
            req = self.mutate(lambda q, d=den: q["cameras"][1].update(
                offset_seconds={"num": 3, "den": d}))
            self.assertRefused("not_exact_rational", propose_sync, req)

    def test_duplicate_camera_refused(self):
        req = self.mutate(lambda q: q["cameras"][2].update(camera_id="cam_b"))
        self.assertRefused("duplicate_camera", propose_sync, req)

    def test_low_confidence_claimed_safe_refused(self):
        def m(q):
            q["cameras"][1]["confidence"] = r(1, 2)
            q["claimed_verdict"] = "safe"
        self.assertRefused("unsafe_claimed_safe", propose_sync, self.mutate(m))

    def test_drift_claimed_safe_refused(self):
        def m(q):
            q["cameras"][1]["drift_ppm"] = r(100)
            q["claimed_verdict"] = "safe"
        self.assertRefused("unsafe_claimed_safe", propose_sync, self.mutate(m))

    def test_confidence_out_of_bounds_refused(self):
        for bad in (r(101, 100), r(-1, 10), {"num": math.nan, "den": 1}):
            req = self.mutate(lambda q, b=bad: q["cameras"][1].update(
                confidence=b))
            with self.assertRaises(MulticamSyncError, msg=repr(bad)):
                propose_sync(req)

    def test_drift_beyond_hard_bound_refused(self):
        req = self.mutate(lambda q: q["cameras"][1].update(drift_ppm=r(1001)))
        self.assertRefused("drift_out_of_bounds", propose_sync, req)
        req = self.mutate(lambda q: q["cameras"][1].update(drift_ppm=r(-1001)))
        self.assertRefused("drift_out_of_bounds", propose_sync, req)

    def test_reference_missing_or_nonzero_refused(self):
        req = self.mutate(lambda q: q.update(reference_camera_id="cam_z"))
        self.assertRefused("unknown_reference", propose_sync, req)
        req = self.mutate(lambda q: q["cameras"][0].update(
            offset_seconds=r(1, 1000)))
        self.assertRefused("reference_offset_not_zero", propose_sync, req)

    def test_no_common_overlap_refused(self):
        req = self.mutate(lambda q: q["cameras"][1].update(
            offset_seconds=r(7200)))
        self.assertRefused("no_common_overlap", propose_sync, req)

    def test_camera_count_bounds_refused(self):
        req = self.mutate(lambda q: q.update(cameras=q["cameras"][:1]))
        self.assertRefused("camera_count_out_of_bounds", propose_sync, req)
        many = [cam("cam_a", r(0), r(60), r(1))] + [
            cam(f"cam_{i}", r(0), r(60), r(1)) for i in range(16)]
        req = self.mutate(lambda q: q.update(cameras=many))
        self.assertRefused("camera_count_out_of_bounds", propose_sync, req)

    def test_unknown_keys_schema_method_refused(self):
        req = self.mutate(lambda q: q.update(extra=1))
        self.assertRefused("unknown_key", propose_sync, req)
        req = self.mutate(lambda q: q["cameras"][0].update(extra=1))
        self.assertRefused("unknown_key", propose_sync, req)
        req = self.mutate(lambda q: q.update(schema="yourcut.multicam-sync/2"))
        self.assertRefused("unknown_schema", propose_sync, req)
        req = self.mutate(lambda q: q["cameras"][1].update(method="gps"))
        self.assertRefused("unknown_method", propose_sync, req)

    def test_bad_tolerance_duration_offset_refused(self):
        req = self.mutate(lambda q: q.update(tolerance_seconds=r(0)))
        self.assertRefused("tolerance_out_of_bounds", propose_sync, req)
        req = self.mutate(lambda q: q["cameras"][1].update(
            duration_seconds=r(0)))
        self.assertRefused("duration_out_of_bounds", propose_sync, req)
        req = self.mutate(lambda q: q["cameras"][1].update(
            offset_seconds=r(86401)))
        self.assertRefused("offset_out_of_bounds", propose_sync, req)

    def test_invalid_camera_id_refused(self):
        for bad in ("", "cam b", "cam/b", "x" * 65, 42):
            req = self.mutate(lambda q, b=bad: q["cameras"][1].update(
                camera_id=b))
            self.assertRefused("invalid_camera_id", propose_sync, req)


class TestApply(RefusalMixin, unittest.TestCase):
    def setUp(self):
        self.proposal = propose_sync(fixture_safe())

    def test_apply_with_approved_plan(self):
        applied = apply_sync(self.proposal, plan_for(self.proposal))
        self.assertIs(applied["applied"], True)
        self.assertIs(applied["simulated"], True)
        self.assertEqual(applied["verdict"], "safe")
        self.assertEqual(applied["approver"], "nlox")
        placements = {p["camera_id"]: p for p in applied["placements"]}
        self.assertEqual(placements["cam_b"]["timeline_start_seconds"], r(3, 2))
        self.assertEqual(placements["cam_b"]["drift_correction_ppm"], r(-25))
        self.assertEqual(applied["common_window"]["duration_seconds"],
                         r(3590))

    def test_apply_does_not_mutate_proposal(self):
        snapshot = copy.deepcopy(self.proposal)
        apply_sync(self.proposal, plan_for(self.proposal))
        self.assertEqual(self.proposal, snapshot)

    def test_no_plan_no_apply(self):
        for bad_plan in (None, {}, {"schema": PLAN_SCHEMA}):
            with self.assertRaises(MulticamSyncError, msg=repr(bad_plan)):
                apply_sync(self.proposal, bad_plan)

    def test_rejected_or_pending_plan_refused(self):
        for decision in ("rejected", "pending", "Approved", True):
            plan = plan_for(self.proposal, decision=decision)
            self.assertRefused("plan_not_approved", apply_sync,
                               self.proposal, plan)

    def test_plan_for_other_proposal_refused(self):
        plan = plan_for(self.proposal, proposal_id="0" * 64)
        self.assertRefused("plan_proposal_mismatch", apply_sync,
                           self.proposal, plan)

    def test_plan_offsets_must_match_exactly(self):
        plan = plan_for(self.proposal)
        plan["approved_offsets"]["cam_b"] = r(1500001, 1000000)  # ~3/2, pas égal
        self.assertRefused("plan_offsets_mismatch", apply_sync,
                           self.proposal, plan)
        plan = plan_for(self.proposal)
        del plan["approved_offsets"]["cam_c"]
        self.assertRefused("plan_offsets_mismatch", apply_sync,
                           self.proposal, plan)
        plan = plan_for(self.proposal)
        plan["approved_offsets"]["cam_z"] = r(0)
        self.assertRefused("plan_offsets_mismatch", apply_sync,
                           self.proposal, plan)
        plan = plan_for(self.proposal)
        plan["approved_offsets"]["cam_b"] = 1.5  # float exact en binaire, refusé
        self.assertRefused("not_an_object", apply_sync, self.proposal, plan)

    def test_approver_required(self):
        for bad in ("", "   ", None, 42):
            plan = plan_for(self.proposal, approver=bad)
            self.assertRefused("invalid_approver", apply_sync,
                               self.proposal, plan)

    def test_tampered_proposal_refused(self):
        forged = copy.deepcopy(self.proposal)
        forged["cameras"][1]["offset_seconds"] = r(7, 2)  # id inchangé
        self.assertRefused("proposal_tampered", apply_sync,
                           forged, plan_for(forged))
        forged = copy.deepcopy(self.proposal)
        forged["verdict"] = "uncertain"
        self.assertRefused("proposal_tampered", apply_sync,
                           forged, plan_for(forged))
        req = fixture_safe()
        req["cameras"][1]["confidence"] = r(1, 2)
        uncertain = propose_sync(req)
        forged = copy.deepcopy(uncertain)
        forged["uncertainty_reasons"] = {}  # blanchir les raisons
        self.assertRefused("proposal_tampered", apply_sync, forged,
                           plan_for(forged, acknowledge_uncertain=True))

    def test_already_applied_proposal_refused(self):
        applied = apply_sync(self.proposal, plan_for(self.proposal))
        with self.assertRaises(MulticamSyncError):
            apply_sync(applied, plan_for(self.proposal))
        forged = copy.deepcopy(self.proposal)
        forged["applied"] = True
        self.assertRefused("proposal_already_applied", apply_sync,
                           forged, plan_for(forged))

    def test_uncertain_requires_acknowledgement(self):
        req = fixture_safe()
        req["cameras"][1]["confidence"] = r(1, 2)
        proposal = propose_sync(req)
        self.assertEqual(proposal["verdict"], "uncertain")
        self.assertRefused("uncertain_not_acknowledged", apply_sync,
                           proposal, plan_for(proposal))
        plan = plan_for(proposal, acknowledge_uncertain=True)
        applied = apply_sync(proposal, plan)
        self.assertEqual(applied["verdict"], "uncertain")  # jamais blanchi


if __name__ == "__main__":
    unittest.main()
