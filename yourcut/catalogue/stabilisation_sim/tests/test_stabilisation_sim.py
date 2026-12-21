"""Tests du contrat simulé — positifs bornés + négatifs systématiques."""

import math
import unittest
from dataclasses import replace

from yourcut.catalogue.stabilisation_sim import (
    MAX_COST_UNITS,
    ContractError,
    MediaMeta,
    Mode,
    ModelPin,
    PreviewApproval,
    PreviewPlan,
    authorize_full,
    create_preview,
    estimate_cost,
    request_from_dict,
)
from yourcut.catalogue.stabilisation_sim.fixtures import (
    FIXTURE_SHA256,
    valid_dict,
    valid_model,
    valid_request,
)

EXPECTED_FINGERPRINT = "1ac50ad12dcc0af222a561fa375f85c58a17eba02cf783370fe8c2288d1b8cf5"
EXPECTED_PREVIEW_ID = "prev_b03613f1c8840f405656b2ae"


class RefusalMixin:
    def assertRefused(self, code, fn):  # noqa: N802 - style unittest
        with self.assertRaises(ContractError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)


class TestValidContract(RefusalMixin, unittest.TestCase):
    def test_fixture_deterministic_cost_and_fingerprint(self):
        req = valid_request()
        self.assertEqual(req.fingerprint(), EXPECTED_FINGERPRINT)
        self.assertEqual(valid_request().fingerprint(), EXPECTED_FINGERPRINT)
        est = estimate_cost(req)
        # Vérifié à la main : 300 images, base ceil(300*1920*1080/1e6)=623,
        # facteur 1+0,3+0,2+0,25+0,05=1,8 -> ceil(1121,4)=1122.
        self.assertEqual((est.units, est.preview_units, est.frame_count,
                          est.factor_milli, est.within_budget),
                         (1122, 449, 300, 1800, True))
        self.assertLessEqual(est.units, MAX_COST_UNITS)

    def test_dict_round_trip_same_fingerprint(self):
        self.assertEqual(request_from_dict(valid_dict()).fingerprint(),
                         EXPECTED_FINGERPRINT)

    def test_preview_then_authorize(self):
        req = valid_request()
        ticket = create_preview(req)
        self.assertEqual(ticket.preview_id, EXPECTED_PREVIEW_ID)
        self.assertTrue(ticket.before_after)
        job = authorize_full(req, ticket, PreviewApproval(
            preview_id=ticket.preview_id,
            request_fingerprint=req.fingerprint(),
            approved=True, reviewer_id="nlox"))
        self.assertEqual(job.status, "authorized_simulation_only")
        self.assertEqual(job.cost_units, 1122)
        self.assertEqual(job.asset_id, "asset-video-001")

    def test_boundary_values_accepted(self):
        req = replace(valid_request(), stabilise_strength=1.0,
                      denoise_strength=0.001, preserve_detail=0.0,
                      temporal_radius=8)
        self.assertLessEqual(estimate_cost(req).units, MAX_COST_UNITS)
        single = replace(valid_request(), mode=Mode.STABILISE,
                         stabilise_strength=1.0, denoise_strength=0.0)
        self.assertTrue(estimate_cost(single).within_budget)
        copyleft = replace(valid_model(), licence_id="GPL-3.0-only",
                           separate_engine=True)
        self.assertEqual(copyleft.licence_id, "GPL-3.0-only")


class TestStrengthAndNumbers(RefusalMixin, unittest.TestCase):
    def test_nan_and_inf_refused_everywhere(self):
        for bad in (math.nan, math.inf, -math.inf):
            for field in ("stabilise_strength", "denoise_strength", "preserve_detail"):
                with self.subTest(bad=bad, field=field):
                    self.assertRefused("valeur_non_finie",
                                       lambda f=field, b=bad: replace(valid_request(), **{f: b}))
            with self.subTest(bad=bad, field="fps"):
                self.assertRefused("valeur_non_finie",
                                   lambda b=bad: MediaMeta(1000, 1920, 1080, b))

    def test_force_out_of_bounds_refused_not_clamped(self):
        for bad in (-0.001, 1.001, 2.0, -1.0):
            with self.subTest(bad=bad):
                self.assertRefused("force_hors_bornes",
                                   lambda b=bad: replace(valid_request(), stabilise_strength=b))
                self.assertRefused("force_hors_bornes",
                                   lambda b=bad: replace(valid_request(), denoise_strength=b))

    def test_bool_and_string_numbers_refused(self):
        self.assertRefused("type_invalide",
                           lambda: replace(valid_request(), stabilise_strength=True))
        self.assertRefused("type_invalide",
                           lambda: replace(valid_request(), temporal_radius=True))
        self.assertRefused("type_invalide",
                           lambda: replace(valid_request(), denoise_strength="0.4"))
        self.assertRefused("hors_bornes",
                           lambda: replace(valid_request(), temporal_radius=9))
        self.assertRefused("hors_bornes",
                           lambda: replace(valid_request(), temporal_radius=-1))

    def test_mode_coherence(self):
        # Force cachée dans l'autre mode, et no-op facturé : refusés.
        self.assertRefused("mode_incoherent", lambda: replace(
            valid_request(), mode=Mode.STABILISE))  # denoise 0,4 encore présent
        self.assertRefused("mode_incoherent", lambda: replace(
            valid_request(), mode=Mode.DENOISE, stabilise_strength=0.0,
            denoise_strength=0.0))
        self.assertRefused("mode_incoherent", lambda: replace(
            valid_request(), denoise_strength=0.0))  # both avec un zéro


class TestAssetIdOnly(RefusalMixin, unittest.TestCase):
    def test_path_url_and_traversal_asset_ids_refused(self):
        for bad in ("../secret.mp4", "/home/nlox/video.mp4", "https://x.test/v.mp4",
                    "C:\\video.mp4", "a b", "", "ab", "..", "asset//001"):
            with self.subTest(bad=bad):
                self.assertRefused("asset_id_invalide",
                                   lambda b=bad: replace(valid_request(), asset_id=b))

    def test_serialised_path_url_bytes_keys_refused(self):
        for key, val in (("path", "/tmp/v.mp4"), ("url", "https://x.test/v"),
                         ("bytes", "AAAA"), ("filename", "v.mp4")):
            d = valid_dict()
            d[key] = val
            with self.subTest(key=key):
                self.assertRefused("asset_id_seulement", lambda d=d: request_from_dict(d))
        d = valid_dict()
        d["media"]["path"] = "/tmp/v.mp4"  # imbriqué aussi
        self.assertRefused("asset_id_seulement", lambda: request_from_dict(d))

    def test_serialised_unknown_or_missing_keys_refused(self):
        d = valid_dict()
        d["extra"] = 1
        self.assertRefused("cles_invalides", lambda: request_from_dict(d))
        d = valid_dict()
        del d["preview"]
        self.assertRefused("cles_invalides", lambda: request_from_dict(d))
        d = valid_dict()
        d["mode"] = "super-resolve"
        self.assertRefused("type_invalide", lambda: request_from_dict(d))
        self.assertRefused("type_invalide", lambda: request_from_dict("asset-001"))


class TestModelPinAndLicence(RefusalMixin, unittest.TestCase):
    def test_unpinned_versions_refused(self):
        for bad in ("latest", "*", ">=1.2.3", "1.2", "main", "", "1.x", "^1.2.3"):
            with self.subTest(bad=bad):
                self.assertRefused("modele_non_epingle",
                                   lambda b=bad: replace(valid_model(), version=b))

    def test_bad_digest_refused(self):
        for bad in ("", "abc", "A" * 64, "g" * 64, FIXTURE_SHA256 + "0"):
            with self.subTest(bad=bad[:12]):
                self.assertRefused("modele_non_epingle",
                                   lambda b=bad: replace(valid_model(), sha256=b))

    def test_unknown_licence_refused(self):
        for bad in ("", "unknown", "Proprietary", "Apache", "MIT-like"):
            with self.subTest(bad=bad):
                self.assertRefused("licence_inconnue",
                                   lambda b=bad: replace(valid_model(), licence_id=b))

    def test_copyleft_needs_separate_engine(self):
        self.assertRefused("licence_copyleft", lambda: replace(
            valid_model(), licence_id="AGPL-3.0-only", separate_engine=False))
        self.assertRefused("type_invalide", lambda: replace(
            valid_model(), separate_engine=1))

    def test_model_id_path_refused(self):
        self.assertRefused("modele_invalide",
                           lambda: replace(valid_model(), model_id="org/model"))


class TestPreviewMandatory(RefusalMixin, unittest.TestCase):
    def test_preview_cannot_be_disabled(self):
        for bad in (False, 1, "yes", None):
            with self.subTest(bad=bad):
                self.assertRefused("apercu_obligatoire",
                                   lambda b=bad: PreviewPlan(b, 4, 1000))
        self.assertRefused("apercu_obligatoire",
                           lambda: replace(valid_request(), preview=None))

    def test_preview_bounds(self):
        self.assertRefused("hors_bornes", lambda: PreviewPlan(True, 1, 1000))
        self.assertRefused("hors_bornes", lambda: PreviewPlan(True, 17, 1000))
        self.assertRefused("hors_bornes", lambda: PreviewPlan(True, 4, 249))
        self.assertRefused("hors_bornes", lambda: PreviewPlan(True, 16, 5000))

    def test_authorize_without_or_with_wrong_approval_refused(self):
        req = valid_request()
        ticket = create_preview(req)
        self.assertRefused("apercu_non_approuve", lambda: PreviewApproval(
            ticket.preview_id, req.fingerprint(), False, "nlox"))
        self.assertRefused("apercu_non_approuve", lambda: PreviewApproval(
            ticket.preview_id, req.fingerprint(), 1, "nlox"))
        wrong = PreviewApproval("prev_autre", req.fingerprint(), True, "nlox")
        self.assertRefused("apercu_perime",
                           lambda: authorize_full(req, ticket, wrong))
        self.assertRefused("apercu_obligatoire",
                           lambda: authorize_full(req, None, wrong))

    def test_params_changed_after_preview_refused(self):
        req = valid_request()
        ticket = create_preview(req)
        changed = replace(req, stabilise_strength=0.9)
        approval = PreviewApproval(ticket.preview_id, req.fingerprint(),
                                   True, "nlox")
        self.assertRefused("apercu_perime",
                           lambda: authorize_full(changed, ticket, approval))


class TestCostBounds(RefusalMixin, unittest.TestCase):
    def test_budget_exceeded_refused_at_preview(self):
        req = replace(valid_request(), max_cost_units=1121)
        self.assertFalse(estimate_cost(req).within_budget)
        self.assertRefused("cout_hors_bornes", lambda: create_preview(req))
        exact = replace(valid_request(), max_cost_units=1122)
        self.assertEqual(create_preview(exact).preview_units, 449)

    def test_hard_cap_refused_not_clamped(self):
        huge = replace(valid_request(),
                       media=MediaMeta(4 * 60 * 60 * 1000, 7680, 4320, 240.0),
                       max_cost_units=MAX_COST_UNITS)
        self.assertRefused("cout_hors_bornes", lambda: estimate_cost(huge))

    def test_budget_itself_bounded(self):
        self.assertRefused("hors_bornes",
                           lambda: replace(valid_request(), max_cost_units=0))
        self.assertRefused("hors_bornes", lambda: replace(
            valid_request(), max_cost_units=MAX_COST_UNITS + 1))
        self.assertRefused("type_invalide",
                           lambda: replace(valid_request(), max_cost_units=True))

    def test_media_bounds(self):
        for kwargs in ({"duration_ms": 0}, {"duration_ms": 4 * 60 * 60 * 1000 + 1},
                       {"width": 15}, {"width": 7681}, {"height": 4321},
                       {"fps": 0.5}, {"fps": 241.0}):
            base = {"duration_ms": 1000, "width": 1920, "height": 1080, "fps": 30.0}
            base.update(kwargs)
            with self.subTest(kwargs=kwargs):
                self.assertRefused("hors_bornes", lambda b=base: MediaMeta(**b))


class TestCriticLoopFixes(RefusalMixin, unittest.TestCase):
    """Failles trouvées en passe adversariale, corrigées avec preuve."""

    def test_sub_milli_precision_refused(self):
        # Sinon Δforce < 0,0005 après aperçu garderait la même empreinte.
        self.assertRefused("precision_refusee", lambda: replace(
            valid_request(), stabilise_strength=0.6004))
        self.assertRefused("precision_refusee",
                           lambda: MediaMeta(1000, 1920, 1080, 29.9701))

    def test_forged_ticket_refused(self):
        from yourcut.catalogue.stabilisation_sim import PreviewTicket
        req = valid_request()
        forged = PreviewTicket(preview_id="prev_000000000000000000000000",
                               request_fingerprint=req.fingerprint(),
                               asset_id=req.asset_id, before_after=True,
                               sample_count=4, preview_units=1)
        approval = PreviewApproval(forged.preview_id, req.fingerprint(),
                                   True, "nlox")
        self.assertRefused("apercu_perime",
                           lambda: authorize_full(req, forged, approval))

    def test_preview_sample_longer_than_media_refused(self):
        self.assertRefused("hors_bornes", lambda: replace(
            valid_request(), media=MediaMeta(500, 1920, 1080, 30.0)))

    def test_malformed_prerelease_refused(self):
        for bad in ("1.2.3-", "1.2.3-rc..1", "1.2.3-rc."):
            with self.subTest(bad=bad):
                self.assertRefused("modele_non_epingle",
                                   lambda b=bad: replace(valid_model(), version=b))
        self.assertEqual(replace(valid_model(), version="1.2.3-rc.1").version,
                         "1.2.3-rc.1")

    def test_authorize_type_guards(self):
        req = valid_request()
        ticket = create_preview(req)
        approval = PreviewApproval(ticket.preview_id, req.fingerprint(),
                                   True, "nlox")
        self.assertRefused("type_invalide",
                           lambda: authorize_full("asset-001", ticket, approval))
        self.assertRefused("type_invalide",
                           lambda: PreviewApproval(123, req.fingerprint(), True, "nlox"))


if __name__ == "__main__":
    unittest.main()
