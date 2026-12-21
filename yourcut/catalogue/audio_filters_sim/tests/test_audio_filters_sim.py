"""Tests prototype pur contrat filtres audio IA (aucun audio réel)."""

import dataclasses
import json
import math
import unittest

from yourcut.catalogue.audio_filters_sim import (
    AudioFilter, AudioFilterError, DeclaredMeasurements, FilterChain,
    SpectralProbe, chain_response_db, freeze_plan, preview_filters,
    response_db, validate_chain_dict, validate_measurements_dict,
    validate_preview_dict,
)


def chain_ref():
    return FilterChain((
        AudioFilter("high_pass", 100.0, order=2),
        AudioFilter("notch", 50.0, q=10.0, depth_db=-30.0),
        AudioFilter("low_pass", 8000.0, order=2),
    ))


def meas_ref(**kw):
    base = dict(asset_id="asset-1", sample_rate_hz=48000, channels=2,
                duration_s=60.0, is_silent=False, sample_peak_dbfs=-6.0,
                rms_dbfs=-18.0, integrated_lufs=-16.0,
                probes=(SpectralProbe(50.0, -20.0), SpectralProbe(100.0, -22.0),
                        SpectralProbe(1000.0, -24.0),
                        SpectralProbe(8000.0, -30.0)))
    base.update(kw)
    return DeclaredMeasurements(**base)


class ResponseModelTest(unittest.TestCase):
    def test_butterworth_anchors(self):
        hp = AudioFilter("high_pass", 100.0, order=2)
        self.assertAlmostEqual(response_db(hp, 100.0), -10 * math.log10(2), places=12)
        self.assertAlmostEqual(response_db(hp, 50.0), -10 * math.log10(17), places=12)
        lp = AudioFilter("low_pass", 1000.0, order=1)
        self.assertAlmostEqual(response_db(lp, 2000.0), -10 * math.log10(5), places=12)
        self.assertEqual(hp.slope_db_per_octave, 12)

    def test_bandpass_notch_anchors(self):
        bp = AudioFilter("band_pass", 1000.0, q=1.0)
        self.assertEqual(response_db(bp, 1000.0), 0.0)
        self.assertAlmostEqual(response_db(bp, 2000.0),
                               -10 * math.log10(3.25), places=12)
        notch = AudioFilter("notch", 50.0, q=10.0, depth_db=-30.0)
        self.assertEqual(response_db(notch, 50.0), -30.0)  # profondeur déclarée exacte
        self.assertAlmostEqual(response_db(notch, 100.0), -30.0 / 226.0, places=12)

    def test_response_never_positive_and_monotonic_hp(self):
        filters = [AudioFilter("high_pass", 100.0, order=4),
                    AudioFilter("low_pass", 8000.0, order=4),
                    AudioFilter("band_pass", 1000.0, q=30.0),
                    AudioFilter("notch", 50.0, q=30.0, depth_db=-60.0)]
        freqs = [20.0 * (2 ** (i / 4)) for i in range(41)]  # 20 Hz -> ~20 kHz
        for flt in filters:
            for f in freqs:
                self.assertLessEqual(response_db(flt, f), 0.0)
        hp_vals = [response_db(filters[0], f) for f in freqs]
        self.assertEqual(hp_vals, sorted(hp_vals))  # croissante avec f

    def test_disabled_filter_zero_response(self):
        hp = AudioFilter("high_pass", 100.0, order=2, enabled=False)
        self.assertEqual(response_db(hp, 20.0), 0.0)
        self.assertEqual(chain_response_db(FilterChain((hp,)), 20.0), 0.0)

    def test_response_rejects_bad_frequency(self):
        hp = AudioFilter("high_pass", 100.0, order=2)
        for bad in (0.0, -50.0, float("nan"), float("inf"), True, "100", 1e9):
            with self.assertRaises(AudioFilterError):
                response_db(hp, bad)


class PreviewTest(unittest.TestCase):
    def test_reference_preview(self):
        prev = preview_filters(chain_ref(), meas_ref())
        # Réponses recalculées à la main depuis les formules déclarées.
        def hp(f): return -10 * math.log10(1 + (100.0 / f) ** 4)
        def lp(f): return -10 * math.log10(1 + (f / 8000.0) ** 4)
        def notch(f):
            x = f / 50.0 - 50.0 / f
            return -30.0 / (1 + (10.0 * x) ** 2)
        expected = tuple(hp(f) + lp(f) + notch(f)
                         for f in (50.0, 100.0, 1000.0, 8000.0))
        for got, want in zip(prev.probe_responses_db, expected):
            self.assertAlmostEqual(got, want, places=12)
        # À 50 Hz : HP -10*log10(17) + notch -30 + LP ~ -6,6e-9 dB.
        self.assertAlmostEqual(prev.probe_responses_db[0],
                               -10 * math.log10(17) - 30.0, places=6)
        levels = (-20.0, -22.0, -24.0, -30.0)
        for got, lv, r in zip(prev.predicted_probe_levels_dbfs, levels, expected):
            self.assertAlmostEqual(got, lv + r, places=12)
        r_min, r_max = min(expected), max(expected)
        self.assertEqual(prev.min_probe_response_db, r_min)
        self.assertEqual(prev.predicted_peak_interval_dbfs, (-6.0 + r_min, -6.0 + r_max))
        self.assertEqual(prev.predicted_rms_interval_dbfs, (-18.0 + r_min, -18.0 + r_max))
        self.assertEqual(prev.predicted_lufs_interval, (-16.0 + r_min, -16.0 + r_max))
        self.assertEqual(prev.headroom_at_least_db, 6.0)
        self.assertFalse(prev.processing_performed)
        self.assertTrue(prev.phase_and_transient_not_modeled)
        self.assertIn("probe_limited_estimate", prev.warnings)
        self.assertIn("strong_attenuation_at_probe", prev.warnings)
        for iv in (prev.predicted_peak_interval_dbfs,
                   prev.predicted_rms_interval_dbfs, prev.predicted_lufs_interval):
            self.assertLessEqual(iv[0], iv[1])

    def test_silent_no_fake_numbers(self):
        meas = meas_ref(is_silent=True, sample_peak_dbfs=None, rms_dbfs=None,
                        integrated_lufs=None, probes=None)
        prev = preview_filters(chain_ref(), meas)
        self.assertIsNone(prev.probe_responses_db)
        self.assertIsNone(prev.predicted_peak_interval_dbfs)
        self.assertIsNone(prev.headroom_at_least_db)
        self.assertIn("silent_declared_no_effect", prev.warnings)

    def test_lufs_unknown_stays_none(self):
        prev = preview_filters(chain_ref(), meas_ref(integrated_lufs=None))
        self.assertIsNone(prev.predicted_lufs_interval)
        self.assertIsNotNone(prev.predicted_rms_interval_dbfs)

    def test_all_disabled_and_below_floor_warnings(self):
        chain = FilterChain((AudioFilter("high_pass", 100.0, order=2,
                                         enabled=False),))
        prev = preview_filters(chain, meas_ref())
        self.assertIn("all_filters_disabled_no_effect", prev.warnings)
        self.assertTrue(all(r == 0.0 for r in prev.probe_responses_db))
        deep = FilterChain((AudioFilter("notch", 50.0, q=30.0, depth_db=-60.0),))
        prev2 = preview_filters(deep, meas_ref())
        self.assertIn("predicted_probe_below_declared_floor", prev2.warnings)
        self.assertLess(prev2.predicted_probe_levels_dbfs[0], -70.0)  # pas de clamp

    def test_roundtrips_and_freeze_plan(self):
        chain, meas = chain_ref(), meas_ref()
        self.assertEqual(validate_chain_dict(chain.to_dict()), chain)
        self.assertEqual(validate_measurements_dict(meas.to_dict()), meas)
        prev = preview_filters(chain, meas)
        via_json = json.loads(json.dumps(prev.to_dict()))
        self.assertEqual(validate_preview_dict(via_json), prev)
        plan = freeze_plan(prev, chain, meas)
        self.assertEqual(plan["status"], "plan_fige_non_execute")
        self.assertFalse(plan["processing_performed"])
        self.assertEqual(plan["preview_id"], prev.preview_id)

    def test_preview_id_deterministic_and_sensitive(self):
        a = preview_filters(chain_ref(), meas_ref())
        b = preview_filters(chain_ref(), meas_ref())
        c = preview_filters(chain_ref(), meas_ref(rms_dbfs=-19.0))
        self.assertEqual(a.preview_id, b.preview_id)
        self.assertNotEqual(a.preview_id, c.preview_id)


class RefusalTest(unittest.TestCase):
    def assertCode(self, code, fn):
        with self.assertRaises(AudioFilterError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_closed_types_and_inapplicable_params(self):
        self.assertCode("type_filtre_invalide",
                        lambda: AudioFilter("peaking", 100.0, q=1.0))
        self.assertCode("parametre_inapplicable",
                        lambda: AudioFilter("high_pass", 100.0, order=2, q=1.0))
        self.assertCode("parametre_inapplicable",
                        lambda: AudioFilter("band_pass", 100.0, q=1.0, depth_db=-20.0))
        self.assertCode("parametre_inapplicable",
                        lambda: AudioFilter("notch", 50.0, order=2, q=10.0,
                                            depth_db=-30.0))
        self.assertCode("ordre_invalide",
                        lambda: AudioFilter("low_pass", 8000.0, order=3))
        self.assertCode("ordre_invalide",
                        lambda: AudioFilter("low_pass", 8000.0, order=True))
        self.assertCode("type_invalide",
                        lambda: AudioFilter("band_pass", 100.0))  # q manquant

    def test_bounds_no_clamp(self):
        for make in (lambda: AudioFilter("high_pass", 10.0, order=2),
                     lambda: AudioFilter("high_pass", 25000.0, order=2),
                     lambda: AudioFilter("band_pass", 1000.0, q=0.1),
                     lambda: AudioFilter("band_pass", 1000.0, q=31.0),
                     lambda: AudioFilter("notch", 50.0, q=10.0, depth_db=-3.0),
                     lambda: AudioFilter("notch", 50.0, q=10.0, depth_db=-61.0),
                     lambda: AudioFilter("high_pass", float("nan"), order=2),
                     lambda: AudioFilter("high_pass", True, order=2)):
            with self.assertRaises(AudioFilterError):
                make()

    def test_chain_coherence(self):
        self.assertCode("bande_vide", lambda: FilterChain((
            AudioFilter("high_pass", 8000.0, order=2),
            AudioFilter("low_pass", 100.0, order=2))))
        self.assertCode("bande_vide", lambda: FilterChain((
            AudioFilter("high_pass", 1000.0, order=2),
            AudioFilter("low_pass", 1000.0, order=2))))
        self.assertCode("filtres_contradictoires", lambda: FilterChain((
            AudioFilter("band_pass", 1000.0, q=1.0),
            AudioFilter("notch", 1000.0, q=10.0, depth_db=-30.0))))
        self.assertCode("filtre_duplique", lambda: FilterChain((
            AudioFilter("notch", 50.0, q=10.0, depth_db=-30.0),
            AudioFilter("notch", 50.0, q=5.0, depth_db=-20.0, enabled=False))))
        self.assertCode("hors_bornes", lambda: FilterChain(()))
        self.assertCode("hors_bornes", lambda: FilterChain(tuple(
            AudioFilter("notch", 50.0 * (i + 1), q=10.0, depth_db=-30.0)
            for i in range(9))))
        # HP désactivé au-dessus du LP : chaîne valide, réactivation = revalidation.
        ok = FilterChain((AudioFilter("high_pass", 8000.0, order=2, enabled=False),
                          AudioFilter("low_pass", 100.0, order=2)))
        self.assertEqual(len(ok.enabled_filters), 1)

    def test_measurements_coherence(self):
        self.assertCode("mesures_incoherentes",
                        lambda: meas_ref(rms_dbfs=-3.0))  # RMS > pic
        self.assertCode("mesures_incoherentes",
                        lambda: meas_ref(is_silent=True))  # silence + nombres
        self.assertCode("mesures_incoherentes", lambda: meas_ref(probes=(
            SpectralProbe(100.0, -20.0), SpectralProbe(100.0, -21.0))))
        self.assertCode("asset_id_invalide",
                        lambda: meas_ref(asset_id="../etc/passwd"))
        self.assertCode("hors_bornes", lambda: meas_ref(channels=6))
        self.assertCode("hors_bornes", lambda: meas_ref(sample_rate_hz=48000.0))

    def test_nyquist_cutoff_and_probe(self):
        meas = meas_ref(sample_rate_hz=8000)  # Nyquist 4000
        self.assertCode("hors_bornes",
                        lambda: preview_filters(chain_ref(), meas))
        chain = FilterChain((AudioFilter("high_pass", 100.0, order=2),))
        self.assertCode("hors_bornes", lambda: preview_filters(chain, meas))

    def test_serialized_tampering_refused(self):
        chain, meas = chain_ref(), meas_ref()
        d = chain.to_dict(); d["units"]["cutoff_hz"] = "kHz"
        self.assertCode("unites_invalides", lambda: validate_chain_dict(d))
        d = chain.to_dict(); d["filters"][0]["gain_db"] = 3.0
        self.assertCode("champs_invalides", lambda: validate_chain_dict(d))
        d = meas.to_dict(); d["probes"][0]["phase"] = 0.0
        self.assertCode("champs_invalides", lambda: validate_measurements_dict(d))
        prev = preview_filters(chain, meas)
        forged = prev.to_dict(); forged["min_probe_response_db"] = 0.0
        self.assertCode("apercu_incoherent", lambda: validate_preview_dict(forged))
        forged2 = prev.to_dict(); forged2["processing_performed"] = True
        self.assertCode("apercu_incoherent", lambda: validate_preview_dict(forged2))

    def test_freeze_plan_refusals(self):
        chain, meas = chain_ref(), meas_ref()
        prev = preview_filters(chain, meas)
        self.assertCode("apercu_manquant", lambda: freeze_plan(None, chain, meas))
        tampered = FilterChain((AudioFilter("high_pass", 120.0, order=2),))
        self.assertCode("apercu_incoherent",
                        lambda: freeze_plan(prev, tampered, meas))
        hand_built = dataclasses.replace(prev, headroom_at_least_db=99.0)
        self.assertCode("apercu_incoherent",
                        lambda: freeze_plan(hand_built, chain, meas))

    def test_subclass_and_wrong_types_refused(self):
        class SneakyFilter(AudioFilter):
            pass
        sneaky = SneakyFilter("high_pass", 100.0, order=2)
        self.assertCode("type_invalide", lambda: FilterChain((sneaky,)))
        self.assertCode("type_invalide", lambda: response_db(sneaky, 100.0))
        self.assertCode("type_invalide",
                        lambda: preview_filters(chain_ref().to_dict(), meas_ref()))


if __name__ == "__main__":
    unittest.main()
