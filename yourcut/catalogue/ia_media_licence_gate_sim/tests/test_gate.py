"""Tests de la garde licence IA média — fixtures 100 % simulées.

Aucune fixture ne décrit un moteur réel : ids ``sim-*``, sources
``example.invalid``. Un test vert ne vérifie aucune licence réelle.
"""
import unittest
from dataclasses import replace
from datetime import date, datetime

from yourcut.catalogue.ia_media_licence_gate_sim.gate import (
    CommercialUse,
    EngineEntry,
    Intent,
    LicenceLink,
    NcException,
    attribution_bundle,
    default_registry,
    evaluate,
    evaluate_registry,
    verify_presented_hashes,
)

TODAY = date(2026, 12, 21)
H = {name: chr(ord("a") + i) * 64 for i, name in enumerate(("code", "weights", "data"))}


def sim_link(name, **over):
    base = dict(
        licence_id="MIT",
        verified=True,
        source_url="https://example.invalid/licence",
        verified_on=date(2026, 12, 1),
        commercial_video_use=CommercialUse.ALLOWED,
        attribution_required=False,
        attribution_text=None,
        restrictions=(),
        version="1.2.3",
        sha256=H[name],
    )
    base.update(over)
    return LicenceLink(**base)


def sim_engine(**over):
    base = dict(
        engine_id="sim-engine",
        function="upscale",
        distribution="download",
        version="1.2.3",
        links=tuple((n, sim_link(n)) for n in ("code", "weights", "data")),
    )
    base.update(over)
    return EngineEntry(**base)


def with_link(engine, name, **over):
    return replace(engine, links=tuple(
        (n, replace(link, **over) if n == name else link) for n, link in engine.links))


class TestGate(unittest.TestCase):
    def ev(self, engine, intent=None, **kw):
        return evaluate(engine, intent, today=TODAY, **kw)

    # --- positif simulé + registre par défaut ---
    def test_sim_fully_verified_allowed(self):
        d = self.ev(sim_engine())
        self.assertTrue(d.allowed, d.reasons)
        self.assertEqual(len(d.entry_fingerprint), 64)

    def test_default_registry_all_refused_no_invented_status(self):
        decisions = evaluate_registry(default_registry(), today=TODAY)
        self.assertEqual(len(decisions), 6)
        for d in decisions:
            self.assertFalse(d.allowed, d)
            self.assertIn("code.licence_not_verified", d.reasons)
            self.assertIn("weights.licence_id_missing", d.reasons)
            self.assertIn("data.sha256_not_pinned", d.reasons)

    # --- un seul maillon casse tout (fail-closed) ---
    def test_each_link_unverified_refuses(self):
        for name in ("code", "weights", "data"):
            d = self.ev(with_link(sim_engine(), name, verified=False))
            self.assertFalse(d.allowed)
            self.assertIn(f"{name}.licence_not_verified", d.reasons)

    def test_verified_truthy_not_bool_refuses(self):
        for bad in (1, "yes", "True"):
            d = self.ev(with_link(sim_engine(), "weights", verified=bad))
            self.assertFalse(d.allowed, bad)

    def test_missing_or_extra_link_refuses(self):
        e = sim_engine()
        self.assertFalse(self.ev(replace(e, links=e.links[:2])).allowed)
        self.assertFalse(self.ev(replace(e, links=e.links + (("extra", sim_link("code")),))).allowed)
        self.assertFalse(self.ev(replace(e, links=e.links + (("code", sim_link("code")),))).allowed)

    def test_unknown_licence_and_malformed_refuse(self):
        for bad in (None, "", "unknown", "proprietary", "CC BY NC", "MIT/GPL", "СС-BY-4.0"):
            d = self.ev(with_link(sim_engine(), "data", licence_id=bad))
            self.assertFalse(d.allowed, bad)

    def test_source_must_be_https_without_credentials(self):
        for bad in (None, "http://example.invalid/x", "https://user:pw@example.invalid/x",
                    "javascript:alert(1)", "https://localhost/x"):
            d = self.ev(with_link(sim_engine(), "code", source_url=bad))
            self.assertFalse(d.allowed, bad)

    def test_verified_on_future_missing_datetime_stale(self):
        self.assertFalse(self.ev(with_link(sim_engine(), "code", verified_on=date(2027, 1, 1))).allowed)
        self.assertFalse(self.ev(with_link(sim_engine(), "code", verified_on=None)).allowed)
        self.assertFalse(self.ev(with_link(sim_engine(), "code",
                                           verified_on=datetime(2026, 12, 1))).allowed)
        old = with_link(sim_engine(), "code", verified_on=date(2020, 1, 1))
        self.assertTrue(self.ev(old).allowed)  # pas de plafond inventé par défaut
        self.assertFalse(self.ev(old, max_verification_age_days=365).allowed)

    # --- commercial / NC / NLLB ---
    def test_commercial_unknown_or_forbidden_refuses_when_monetized(self):
        for use in (CommercialUse.UNKNOWN, CommercialUse.FORBIDDEN, "allowed"):
            d = self.ev(with_link(sim_engine(), "weights", commercial_video_use=use))
            self.assertFalse(d.allowed, use)

    def test_nc_refused_even_if_marked_allowed(self):
        e = with_link(sim_engine(), "weights", licence_id="CC-BY-NC-4.0")
        d = self.ev(e, Intent(attribution_will_be_shown=True))
        self.assertFalse(d.allowed)
        self.assertIn("weights.licence_nc_excluded_by_default", d.reasons)

    def test_nc_variants_detected(self):
        for lic in ("CC-BY-NC-SA-4.0", "LicenseRef-NonCommercial", "cc_by_nc"):
            e = with_link(sim_engine(), "data", licence_id=lic,
                          attribution_required=True, attribution_text="Sim")
            self.assertFalse(self.ev(e, Intent(attribution_will_be_shown=True)).allowed, lic)

    def test_nllb_name_excluded_by_default_even_if_sim_verified(self):
        d = self.ev(sim_engine(engine_id="sim-nllb-200"))
        self.assertFalse(d.allowed)
        self.assertIn("engine_excluded_by_default", d.reasons)

    def test_non_monetized_intent_still_needs_verified_chain(self):
        e = with_link(sim_engine(), "weights", licence_id="CC-BY-NC-4.0",
                      commercial_video_use=CommercialUse.FORBIDDEN,
                      attribution_required=True, attribution_text="Sim auteur")
        self.assertTrue(self.ev(e, Intent(monetized=False, attribution_will_be_shown=True)).allowed)
        bad = with_link(e, "data", verified=False)
        self.assertFalse(self.ev(bad, Intent(monetized=False, attribution_will_be_shown=True)).allowed)

    def _nc_engine_with_exception(self, **exc_over):
        e = with_link(sim_engine(engine_id="sim-nllb"), "weights",
                      licence_id="CC-BY-NC-4.0",
                      commercial_video_use=CommercialUse.FORBIDDEN,
                      attribution_required=True, attribution_text="Sim auteur")
        exc = dict(decision_id="decision-sim-001", engine_id="sim-nllb",
                   engine_version="1.2.3",
                   link_hashes=tuple(sorted((n, H[n]) for n in H)),
                   decided_on=date(2026, 12, 10))
        exc.update(exc_over)
        return replace(e, exception=NcException(**exc))

    def test_nc_exception_exact_scope_allows(self):
        d = self.ev(self._nc_engine_with_exception(), Intent(attribution_will_be_shown=True))
        self.assertTrue(d.allowed, d.reasons)

    def test_nc_exception_replay_mismatch_refuses(self):
        intent = Intent(attribution_will_be_shown=True)
        for over in (dict(engine_version="9.9.9"), dict(engine_id="autre"),
                     dict(scope="autre"), dict(decided_on=date(2027, 1, 1)),
                     dict(decision_id="x"),
                     dict(link_hashes=tuple(sorted((n, "f" * 64) for n in H)))):
            self.assertFalse(self.ev(self._nc_engine_with_exception(**over), intent).allowed, over)

    def test_nc_exception_never_waives_unverified_or_attribution(self):
        intent = Intent(attribution_will_be_shown=True)
        e = with_link(self._nc_engine_with_exception(), "data", verified=False)
        self.assertFalse(self.ev(e, intent).allowed)
        self.assertFalse(self.ev(self._nc_engine_with_exception(), Intent()).allowed)

    # --- attribution / restrictions / copyleft / ND / SA ---
    def test_attribution_unknown_missing_text_or_not_shown_refuses(self):
        e = with_link(sim_engine(), "data", licence_id="CC-BY-4.0",
                      attribution_required=True, attribution_text="Sim auteur")
        self.assertTrue(self.ev(e, Intent(attribution_will_be_shown=True)).allowed)
        self.assertFalse(self.ev(e, Intent()).allowed)
        self.assertFalse(self.ev(with_link(e, "data", attribution_text="  "),
                                 Intent(attribution_will_be_shown=True)).allowed)
        self.assertFalse(self.ev(with_link(sim_engine(), "data", attribution_required=None)).allowed)

    def test_cc_by_without_attribution_is_inconsistent(self):
        e = with_link(sim_engine(), "data", licence_id="CC-BY-4.0", attribution_required=False)
        self.assertFalse(self.ev(e, Intent(attribution_will_be_shown=True)).allowed)

    def test_restrictions_unknown_or_unacknowledged_refuse(self):
        e = with_link(sim_engine(), "weights", restrictions=("usage-restriction-sim",))
        self.assertFalse(self.ev(e).allowed)
        self.assertTrue(self.ev(e, Intent(restrictions_acknowledged=True)).allowed)
        self.assertFalse(self.ev(with_link(sim_engine(), "weights", restrictions=None),
                                 Intent(restrictions_acknowledged=True)).allowed)

    def test_copyleft_code_requires_separate_process(self):
        e = with_link(sim_engine(), "code", licence_id="AGPL-3.0-only")
        self.assertFalse(self.ev(e).allowed)
        self.assertTrue(self.ev(replace(e, distribution="separate_process")).allowed)

    def test_nd_sa_pending_review_refuse(self):
        for lic in ("CC-BY-ND-4.0", "CC-BY-SA-4.0"):
            e = with_link(sim_engine(), "data", licence_id=lic,
                          attribution_required=True, attribution_text="Sim")
            self.assertFalse(self.ev(e, Intent(attribution_will_be_shown=True)).allowed, lic)

    # --- épinglage version + hash ---
    def test_floating_versions_refuse(self):
        for bad in (None, "", "latest", "*", ">=1.0", "1.x", "1.X.3"):
            self.assertFalse(self.ev(sim_engine(version=bad)).allowed, bad)
            self.assertFalse(self.ev(with_link(sim_engine(), "weights", version=bad)).allowed, bad)

    def test_hash_must_be_pinned_lowercase_sha256(self):
        for bad in (None, "", "abc", "A" * 64, "0" * 64, "g" * 64):
            self.assertFalse(self.ev(with_link(sim_engine(), "weights", sha256=bad)).allowed, bad)

    def test_presented_hashes_must_match_pins(self):
        e = sim_engine()
        self.assertEqual(verify_presented_hashes(e, dict(H)), ())
        self.assertTrue(verify_presented_hashes(e, {**H, "weights": "f" * 64}))
        self.assertTrue(verify_presented_hashes(e, {"code": H["code"]}))
        self.assertTrue(verify_presented_hashes(e, {**H, "extra": H["code"]}))

    # --- divers fail-closed ---
    def test_unknown_function_distribution_and_cloud_without_consent(self):
        self.assertFalse(self.ev(sim_engine(function="magie")).allowed)
        self.assertFalse(self.ev(sim_engine(distribution="lien")).allowed)
        cloud = sim_engine(distribution="cloud_byok")
        self.assertFalse(self.ev(cloud).allowed)
        self.assertTrue(self.ev(cloud, Intent(cloud_consent=True)).allowed)

    def test_intent_flags_must_be_bool(self):
        self.assertFalse(self.ev(sim_engine(), Intent(monetized="non")).allowed)
        self.assertFalse(self.ev(sim_engine(), Intent(attribution_will_be_shown=1)).allowed)

    def test_duplicate_engine_id_refuses_both(self):
        decisions = evaluate_registry((sim_engine(), sim_engine()), today=TODAY)
        self.assertTrue(all(not d.allowed for d in decisions))
        self.assertTrue(all("duplicate_engine_id" in d.reasons for d in decisions))

    def test_attribution_bundle_sorted_deduped(self):
        e = sim_engine()
        e = with_link(e, "data", attribution_required=True, attribution_text="Zed sim")
        e = with_link(e, "weights", attribution_required=True, attribution_text="Zed sim")
        e = with_link(e, "code", attribution_required=True, attribution_text="Alpha sim")
        self.assertEqual(attribution_bundle(e), ("Alpha sim", "Zed sim"))

    def test_today_must_be_plain_date(self):
        with self.assertRaises(ValueError):
            evaluate(sim_engine(), today=datetime(2026, 12, 21))

    def test_fingerprint_changes_with_any_link(self):
        a = self.ev(sim_engine()).entry_fingerprint
        b = self.ev(with_link(sim_engine(), "data", version="9.9.9")).entry_fingerprint
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
