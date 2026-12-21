"""Tests du prototype pur EQ/compresseur — valeurs analytiques d'abord."""

import copy
import math
import unittest

from yourcut.catalogue.audio_eq_comp_sim import (
    CompressorParams, DeclaredMeasurements, EqBand, EqCompChain, EqCompError,
    freeze_plan, gain_reduction_db, preview_eq_comp, validate_chain_dict,
    validate_measurements_dict, validate_preview_dict,
)


def ref_chain(**kw):
    bands = (EqBand("low_shelf", 100, 3, 0.7), EqBand("peaking", 1000, -2, 1.0),
             EqBand("high_shelf", 8000, 4, 0.7))
    comp = CompressorParams(-12, 4, 10, 100, knee_db=0, makeup_gain_db=2)
    return EqCompChain(bands, comp, **kw)


def ref_meas(**kw):
    base = dict(asset_id="voix-01", sample_rate_hz=48000, channels=2, duration_s=60,
                is_silent=False, sample_peak_dbfs=-6, rms_dbfs=-18,
                integrated_lufs=-16, band_levels_dbfs=(-20, -12, -24))
    base.update(kw)
    return DeclaredMeasurements(**base)


class TestReference(unittest.TestCase):
    def test_apercu_reference_analytique(self):
        p = preview_eq_comp(ref_chain(), ref_meas())
        self.assertEqual(p.band_output_levels_dbfs, (-17.0, -14.0, -20.0))
        self.assertEqual(p.eq_peak_upper_bound_dbfs, 1.0)        # -6 + (3+4)
        self.assertEqual(p.gain_reduction_at_peak_db, 9.75)      # 13 * 3/4
        self.assertEqual(p.predicted_peak_upper_bound_dbfs, -6.75)
        self.assertEqual(p.predicted_peak_lower_bound_dbfs, -15.75)
        self.assertEqual(p.predicted_rms_interval_dbfs, (-27.75, -9.75))
        self.assertEqual(p.predicted_lufs_interval, (-25.75, -9.25))
        self.assertEqual(p.headroom_db, 6.75)
        self.assertFalse(p.exceeds_full_scale_upper_bound)
        self.assertTrue(p.temporal_behavior_not_modeled)
        self.assertFalse(p.processing_performed)
        self.assertIn("temporal_behavior_not_modeled", p.warnings)

    def test_genou_doux_et_courbe_statique(self):
        comp = CompressorParams(-18, 3, 10, 100, knee_db=12)
        self.assertAlmostEqual(gain_reduction_db(-18, comp), 1.0)   # (2/3)(6^2/24)
        self.assertEqual(gain_reduction_db(-30, comp), 0.0)
        self.assertAlmostEqual(gain_reduction_db(-6, comp), 8.0)    # 12 * 2/3
        dur = CompressorParams(-18, 3, 10, 100)
        self.assertEqual(gain_reduction_db(-18, dur), 0.0)
        self.assertAlmostEqual(gain_reduction_db(-9, dur), 6.0)

    def test_ratio_1_aucune_reduction(self):
        comp = CompressorParams(-60, 1, 10, 100, knee_db=24)
        self.assertEqual(gain_reduction_db(0, comp), 0.0)

    def test_depassement_pleine_echelle_signale(self):
        chain = EqCompChain((EqBand("peaking", 1000, 12, 1),),
                            CompressorParams(0, 1, 10, 100))
        p = preview_eq_comp(chain, ref_meas(sample_peak_dbfs=-1, rms_dbfs=-10,
                                            integrated_lufs=None,
                                            band_levels_dbfs=(-5,)))
        self.assertEqual(p.predicted_peak_upper_bound_dbfs, 11.0)
        self.assertTrue(p.exceeds_full_scale_upper_bound)
        self.assertEqual(p.headroom_db, -11.0)
        self.assertIn("exceeds_full_scale_upper_bound", p.warnings)
        self.assertIn("eq_band_above_full_scale", p.warnings)
        self.assertIsNone(p.predicted_lufs_interval)  # inconnu != faux nombre

    def test_silence_aucun_faux_nombre(self):
        meas = ref_meas(is_silent=True, sample_peak_dbfs=None, rms_dbfs=None,
                        integrated_lufs=None, band_levels_dbfs=None)
        p = preview_eq_comp(ref_chain(), meas)
        self.assertIsNone(p.predicted_peak_upper_bound_dbfs)
        self.assertIsNone(p.band_output_levels_dbfs)
        self.assertEqual(p.gain_reduction_at_peak_db, 0.0)
        self.assertIn("silent_declared_no_effect", p.warnings)
        self.assertIsNone(meas.crest_factor_db)

    def test_eq_et_compresseur_desactives(self):
        p = preview_eq_comp(ref_chain(eq_enabled=False, compressor_enabled=False),
                            ref_meas())
        self.assertEqual(p.band_output_levels_dbfs, (-20.0, -12.0, -24.0))
        self.assertEqual(p.predicted_peak_upper_bound_dbfs, -6.0)  # makeup ignoré
        self.assertEqual(p.gain_reduction_at_peak_db, 0.0)
        self.assertIn("eq_disabled_no_effect", p.warnings)
        self.assertIn("compressor_disabled_no_effect", p.warnings)

    def test_crest_factor(self):
        self.assertEqual(ref_meas().crest_factor_db, 12.0)

    def test_aller_retour_dicts_et_plan_fige(self):
        chain, meas = ref_chain(), ref_meas()
        self.assertEqual(validate_chain_dict(chain.to_dict()), chain)
        self.assertEqual(validate_measurements_dict(meas.to_dict()), meas)
        p = preview_eq_comp(chain, meas)
        self.assertEqual(validate_preview_dict(copy.deepcopy(p.to_dict())), p)
        plan = freeze_plan(p, chain, meas)
        self.assertEqual(plan["status"], "plan_fige_non_execute")
        self.assertFalse(plan["processing_performed"])
        self.assertEqual(plan["preview_id"], p.preview_id)
        self.assertEqual(len(p.preview_id), 64)


class TestRefusFailClosed(unittest.TestCase):
    def assertCode(self, code, fn):
        with self.assertRaises(EqCompError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code)

    def test_bandes_hors_bornes(self):
        for args in [("peaking", 19, 0, 1), ("peaking", 20001, 0, 1),
                     ("peaking", 1000, 25, 1), ("peaking", 1000, -25, 1),
                     ("peaking", 1000, 0, 0.1), ("peaking", 1000, 0, 19),
                     ("notch", 1000, 0, 1), ("peaking", 1000, True, 1),
                     ("peaking", 1000, float("nan"), 1),
                     ("peaking", 1000, float("inf"), 1),
                     ("peaking", "1000", 0, 1)]:
            with self.subTest(args=args):
                with self.assertRaises(EqCompError):
                    EqBand(*args)

    def test_structure_bandes(self):
        comp = CompressorParams(-12, 4, 10, 100)
        with self.assertRaises(EqCompError):  # 8 bandes
            EqCompChain(tuple(EqBand("peaking", 50 * 2 ** i, 0, 1) for i in range(8)), comp)
        with self.assertRaises(EqCompError):  # doublon de fréquence
            EqCompChain((EqBand("peaking", 1000, 0, 1), EqBand("peaking", 1000, 0, 1)), comp)
        with self.assertRaises(EqCompError):  # trop proches (< 2 demi-tons)
            EqCompChain((EqBand("peaking", 1000, 0, 1), EqBand("peaking", 1050, 0, 1)), comp)
        with self.assertRaises(EqCompError):  # shelf au milieu
            EqCompChain((EqBand("peaking", 100, 0, 1), EqBand("low_shelf", 1000, 0, 1)), comp)
        with self.assertRaises(EqCompError):  # cumul positif > 36 dB
            EqCompChain((EqBand("peaking", 100, 24, 1), EqBand("peaking", 1000, 13, 1)), comp)
        with self.assertRaises(EqCompError):  # zéro bande
            EqCompChain((), comp)

    def test_compresseur_hors_bornes(self):
        for args in [(-61, 4, 10, 100), (1, 4, 10, 100), (-12, 0.5, 10, 100),
                     (-12, 20.5, 10, 100), (-12, 4, 0, 100), (-12, 4, 1001, 100),
                     (-12, 4, 10, 9), (-12, 4, 10, 5001)]:
            with self.subTest(args=args):
                with self.assertRaises(EqCompError):
                    CompressorParams(*args)
        with self.assertRaises(EqCompError):
            CompressorParams(-12, 4, 10, 100, knee_db=25)
        with self.assertRaises(EqCompError):
            CompressorParams(-12, 4, 10, 100, makeup_gain_db=-1)
        # bornes exactes admises
        CompressorParams(-60, 20, 0.1, 5000, knee_db=24, makeup_gain_db=24)

    def test_mesures_incoherentes(self):
        for kw in [dict(rms_dbfs=-3),                       # RMS > pic
                   dict(sample_peak_dbfs=1),                # pic > 0 déclaré
                   dict(integrated_lufs=1),                 # LUFS > pic+6
                   dict(band_levels_dbfs=None),             # bandes manquantes
                   dict(is_silent=True),                    # silence + nombres
                   dict(asset_id="../etc/passwd"),
                   dict(asset_id="a/b"), dict(channels=3),
                   dict(sample_rate_hz=48000.0), dict(sample_rate_hz=True),
                   dict(duration_s=0), dict(duration_s=math.inf)]:
            with self.subTest(kw=kw):
                with self.assertRaises(EqCompError):
                    ref_meas(**kw)

    def test_nyquist_et_nombre_bandes(self):
        self.assertCode("hors_bornes", lambda: preview_eq_comp(
            ref_chain(), ref_meas(sample_rate_hz=8000)))  # bande 8000 >= 4000
        self.assertCode("mesures_incoherentes", lambda: preview_eq_comp(
            ref_chain(), ref_meas(band_levels_dbfs=(-20, -12))))

    def test_dicts_trafiques(self):
        chain, meas = ref_chain(), ref_meas()
        d = chain.to_dict(); d["extra"] = 1
        self.assertCode("champs_invalides", lambda: validate_chain_dict(d))
        d = chain.to_dict(); d["units"]["ratio"] = "dB"
        self.assertCode("unites_invalides", lambda: validate_chain_dict(d))
        d = meas.to_dict(); del d["rms_dbfs"]
        self.assertCode("champs_invalides", lambda: validate_measurements_dict(d))
        p = preview_eq_comp(chain, meas)
        d = p.to_dict(); d["predicted_peak_upper_bound_dbfs"] = -20.0  # forgé
        self.assertCode("apercu_incoherent", lambda: validate_preview_dict(d))
        d = p.to_dict(); d["processing_performed"] = True
        self.assertCode("apercu_incoherent", lambda: validate_preview_dict(d))

    def test_plan_sans_apercu_ou_retouche(self):
        chain, meas = ref_chain(), ref_meas()
        p = preview_eq_comp(chain, meas)
        self.assertCode("apercu_manquant", lambda: freeze_plan(None, chain, meas))
        autre = EqCompChain(chain.bands, CompressorParams(-6, 4, 10, 100))
        self.assertCode("apercu_incoherent", lambda: freeze_plan(p, autre, meas))
        self.assertCode("apercu_incoherent",
                        lambda: freeze_plan(p, chain, ref_meas(sample_peak_dbfs=-3)))

    def test_types_stricts(self):
        self.assertCode("type_invalide", lambda: preview_eq_comp({}, ref_meas()))
        self.assertCode("type_invalide",
                        lambda: gain_reduction_db(True, CompressorParams(-12, 4, 10, 100)))
        with self.assertRaises(EqCompError):
            ref_chain(eq_enabled=1)


class TestCritique(unittest.TestCase):
    def test_apercu_forge_a_la_main_refuse_au_plan(self):
        import dataclasses
        chain, meas = ref_chain(), ref_meas()
        forged = dataclasses.replace(preview_eq_comp(chain, meas),
                                     predicted_peak_upper_bound_dbfs=-30.0,
                                     headroom_db=30.0)
        with self.assertRaises(EqCompError) as cm:
            freeze_plan(forged, chain, meas)
        self.assertEqual(cm.exception.code, "apercu_incoherent")

    def test_aller_retour_json(self):
        import json
        p = preview_eq_comp(ref_chain(), ref_meas())
        relu = validate_preview_dict(json.loads(json.dumps(p.to_dict())))
        self.assertEqual(relu, p)

    def test_gr_monotone_et_intervalles_ordonnes(self):
        comp = CompressorParams(-20, 6, 5, 200, knee_db=10, makeup_gain_db=3)
        niveaux = [x / 2 for x in range(-120, 25)]
        grs = [gain_reduction_db(n, comp) for n in niveaux]
        self.assertTrue(all(a <= b for a, b in zip(grs, grs[1:])))
        self.assertTrue(all(g >= 0 for g in grs))
        for peak in (-40, -20, -6, -1):
            for gain in (-12, 0, 9):
                chain = EqCompChain((EqBand("peaking", 1000, gain, 1),), comp)
                meas = ref_meas(sample_peak_dbfs=peak, rms_dbfs=peak - 10,
                                integrated_lufs=peak - 8, band_levels_dbfs=(peak - 5,))
                p = preview_eq_comp(chain, meas)
                self.assertLessEqual(p.predicted_peak_lower_bound_dbfs,
                                     p.predicted_peak_upper_bound_dbfs)
                self.assertLessEqual(*p.predicted_rms_interval_dbfs)
                self.assertLessEqual(*p.predicted_lufs_interval)


if __name__ == "__main__":
    unittest.main()
