"""Tests du contrat QA loudness — unittest (aucun pytest requis).

Lancer : python3 -m unittest yourcut.catalogue.qa_loudness_sim.test_contract -v
"""

import copy
import math
import unittest

from .contract import (
    UNITS,
    LoudnessContractError,
    assert_report_honest,
    build_report,
    reference_measurements,
)


def measurements(**overrides):
    base = {
        "method": "ffmpeg_loudnorm",
        "units": dict(UNITS),
        "integrated_lufs": -14.0,
        "momentary_max_lufs": -9.0,
        "true_peak_dbtp": -1.5,
        "lra_lu": 6.0,
    }
    base.update(overrides)
    return base


def thresholds(**overrides):
    # Seuils d'exemple fournis par l'appelant du test : le module n'en
    # connaît aucun et n'affirme rien sur une vraie plateforme.
    base = {
        "platform": "exemple-test",
        "integrated_target_lufs": -14.0,
        "integrated_tolerance_lu": 1.0,
        "true_peak_max_dbtp": -1.0,
        "momentary_max_lufs": None,
        "lra_max_lu": None,
    }
    base.update(overrides)
    return base


def sine(amplitude, seconds, sample_rate=8000, freq=1000.0):
    n = int(seconds * sample_rate)
    return [amplitude * math.sin(2 * math.pi * freq * i / sample_rate) for i in range(n)]


class TestVerdicts(unittest.TestCase):
    def test_conforme_complet(self):
        report = build_report(measurements(), thresholds())
        self.assertEqual(report["status"], "conforme")
        self.assertEqual(report["missing_required"], [])
        self.assertEqual(report["suggested_gain_db"], 0.0)
        assert_report_honest(report)

    def test_bord_tolerance_inclus_puis_exclu(self):
        edge = build_report(measurements(integrated_lufs=-13.0), thresholds())
        self.assertEqual(edge["status"], "conforme")
        beyond = build_report(measurements(integrated_lufs=-12.99), thresholds())
        self.assertEqual(beyond["status"], "non_conforme")

    def test_true_peak_au_max_inclus(self):
        report = build_report(measurements(true_peak_dbtp=-1.0), thresholds())
        self.assertEqual(report["status"], "conforme")
        over = build_report(measurements(true_peak_dbtp=-0.99), thresholds())
        self.assertEqual(over["status"], "non_conforme")

    def test_mesure_locale_connue_jugee_par_parametres(self):
        # −13,97 LUFS mesuré localement (contexte) : jugé uniquement
        # contre les seuils fournis ici, aucune vérité plateforme.
        report = build_report(
            measurements(integrated_lufs=-13.97, true_peak_dbtp=-1.2), thresholds()
        )
        self.assertEqual(report["status"], "conforme")
        strict = build_report(
            measurements(integrated_lufs=-13.97, true_peak_dbtp=-1.2),
            thresholds(integrated_tolerance_lu=0.01),
        )
        self.assertEqual(strict["status"], "non_conforme")


class TestHonneteteAbsence(unittest.TestCase):
    def test_tout_absent_non_mesure_jamais_conforme(self):
        report = build_report(
            measurements(integrated_lufs=None, momentary_max_lufs=None,
                         true_peak_dbtp=None, lra_lu=None),
            thresholds(),
        )
        self.assertEqual(report["status"], "non_mesure")
        self.assertEqual(sorted(report["missing_required"]),
                         ["integrated_lufs", "true_peak_dbtp"])
        self.assertIsNone(report["suggested_gain_db"])
        assert_report_honest(report)

    def test_integre_absent_partiel_meme_si_reste_conforme(self):
        report = build_report(measurements(integrated_lufs=None), thresholds())
        self.assertEqual(report["status"], "partiellement_mesure")
        self.assertIsNone(report["suggested_gain_db"])

    def test_true_peak_absent_partiel(self):
        report = build_report(measurements(true_peak_dbtp=None), thresholds())
        self.assertEqual(report["status"], "partiellement_mesure")
        self.assertIsNone(report["projected_true_peak_dbtp"])

    def test_echec_mesure_domine_absence(self):
        report = build_report(
            measurements(integrated_lufs=-8.0, true_peak_dbtp=None), thresholds()
        )
        self.assertEqual(report["status"], "non_conforme")
        self.assertEqual(report["missing_required"], ["true_peak_dbtp"])

    def test_seuil_optionnel_absent_non_evalue_pas_conforme(self):
        report = build_report(measurements(), thresholds())
        by_criterion = {c["criterion"]: c["result"] for c in report["checks"]}
        self.assertEqual(by_criterion["momentary_max"], "non_evalue")
        self.assertEqual(by_criterion["lra"], "non_evalue")

    def test_seuil_optionnel_fourni_mesure_absente_bloque(self):
        report = build_report(
            measurements(lra_lu=None), thresholds(lra_max_lu=10.0)
        )
        self.assertEqual(report["status"], "partiellement_mesure")

    def test_seuil_optionnel_fourni_et_depasse(self):
        report = build_report(measurements(), thresholds(lra_max_lu=5.0))
        self.assertEqual(report["status"], "non_conforme")

    def test_gain_suggere_projete_true_peak(self):
        report = build_report(
            measurements(integrated_lufs=-17.0, true_peak_dbtp=-2.0), thresholds()
        )
        self.assertEqual(report["suggested_gain_db"], 3.0)
        self.assertEqual(report["projected_true_peak_dbtp"], 1.0)
        self.assertTrue(report["gain_would_exceed_true_peak"])


class TestRefus(unittest.TestCase):
    def test_nan_inf_bool_str_refuses(self):
        for bad in (float("nan"), float("inf"), float("-inf"), True, "-14"):
            with self.subTest(bad=bad):
                with self.assertRaises(LoudnessContractError):
                    build_report(measurements(integrated_lufs=bad), thresholds())

    def test_methode_absente_ou_inconnue_refusee(self):
        for bad in (None, "", "bs1770", "maison"):
            with self.subTest(bad=bad):
                with self.assertRaises(LoudnessContractError):
                    build_report(measurements(method=bad), thresholds())

    def test_unites_absentes_ou_fausses_refusees(self):
        with self.assertRaises(LoudnessContractError):
            build_report(measurements(units=None), thresholds())
        wrong = dict(UNITS, true_peak_dbtp="dBFS")
        with self.assertRaises(LoudnessContractError):
            build_report(measurements(units=wrong), thresholds())
        missing = dict(UNITS)
        del missing["lra_lu"]
        with self.assertRaises(LoudnessContractError):
            build_report(measurements(units=missing), thresholds())

    def test_hors_bornes_physiques_refuse(self):
        for field, bad in (("integrated_lufs", 50.0), ("true_peak_dbtp", -200.0),
                           ("lra_lu", -1.0), ("lra_lu", 500.0)):
            with self.subTest(field=field, bad=bad):
                with self.assertRaises(LoudnessContractError):
                    build_report(measurements(**{field: bad}), thresholds())

    def test_champ_inconnu_refuse(self):
        with self.assertRaises(LoudnessContractError):
            build_report(measurements(short_term_lufs=-10.0), thresholds())

    def test_seuil_requis_absent_refuse_aucun_defaut(self):
        for field in ("integrated_target_lufs", "integrated_tolerance_lu",
                      "true_peak_max_dbtp"):
            with self.subTest(field=field):
                with self.assertRaises(LoudnessContractError):
                    build_report(measurements(), thresholds(**{field: None}))

    def test_plateforme_sans_etiquette_refusee(self):
        for bad in (None, "", "   "):
            with self.subTest(bad=bad):
                with self.assertRaises(LoudnessContractError):
                    build_report(measurements(), thresholds(platform=bad))

    def test_seuil_nan_ou_tolerance_negative_refuse(self):
        with self.assertRaises(LoudnessContractError):
            build_report(measurements(), thresholds(integrated_target_lufs=float("nan")))
        with self.assertRaises(LoudnessContractError):
            build_report(measurements(), thresholds(integrated_tolerance_lu=-0.5))

    def test_entrees_non_mutees(self):
        m, t = measurements(), thresholds()
        m_copy, t_copy = copy.deepcopy(m), copy.deepcopy(t)
        build_report(m, t)
        self.assertEqual(m, m_copy)
        self.assertEqual(t, t_copy)


class TestRapportForge(unittest.TestCase):
    def test_conforme_sans_mesure_refuse(self):
        report = build_report(measurements(), thresholds())
        forged = copy.deepcopy(report)
        forged["measurements"]["integrated_lufs"] = None
        with self.assertRaises(LoudnessContractError):
            assert_report_honest(forged)

    def test_critere_conforme_sans_mesure_refuse(self):
        report = build_report(measurements(integrated_lufs=None), thresholds())
        forged = copy.deepcopy(report)
        forged["status"] = "conforme"
        for check in forged["checks"]:
            if check["criterion"] == "integrated":
                check["result"] = "conforme"  # measured reste None
        with self.assertRaises(LoudnessContractError):
            assert_report_honest(forged)

    def test_conforme_avec_critere_en_echec_refuse(self):
        report = build_report(measurements(integrated_lufs=-8.0), thresholds())
        forged = copy.deepcopy(report)
        forged["status"] = "conforme"
        with self.assertRaises(LoudnessContractError):
            assert_report_honest(forged)

    def test_nan_dans_rapport_refuse(self):
        report = build_report(measurements(), thresholds())
        forged = copy.deepcopy(report)
        forged["measurements"]["true_peak_dbtp"] = float("nan")
        with self.assertRaises(LoudnessContractError):
            assert_report_honest(forged)

    def test_non_mesure_avec_mesures_refuse(self):
        report = build_report(measurements(), thresholds())
        forged = copy.deepcopy(report)
        forged["status"] = "non_mesure"
        with self.assertRaises(LoudnessContractError):
            assert_report_honest(forged)


class TestReferenceSynthetique(unittest.TestCase):
    def test_sinus_pleine_echelle(self):
        # Sinus amplitude 1 : RMS = 1/√2 → 10·log10(0,5) = −3,01 dB ;
        # pic échantillon ≈ 0 dB (phase échantillonnée, tolérance 0,1).
        result = reference_measurements(sine(1.0, 1.0), 8000)
        self.assertAlmostEqual(result["integrated_lufs"], -3.01, delta=0.05)
        self.assertAlmostEqual(result["momentary_max_lufs"], -3.01, delta=0.05)
        self.assertAlmostEqual(result["true_peak_dbtp"], 0.0, delta=0.1)
        self.assertEqual(result["method"], "reference_synthetique")

    def test_sinus_moitie_amplitude_moins_6db(self):
        full = reference_measurements(sine(1.0, 1.0), 8000)
        half = reference_measurements(sine(0.5, 1.0), 8000)
        self.assertAlmostEqual(
            full["integrated_lufs"] - half["integrated_lufs"], 6.02, delta=0.05
        )
        self.assertAlmostEqual(half["true_peak_dbtp"], -6.02, delta=0.1)

    def test_silence_none_partout(self):
        result = reference_measurements([0.0] * 8000, 8000)
        self.assertIsNone(result["integrated_lufs"])
        self.assertIsNone(result["momentary_max_lufs"])
        self.assertIsNone(result["true_peak_dbtp"])
        self.assertIsNone(result["lra_lu"])
        # Et le rapport issu du silence est honnêtement non_mesure.
        report = build_report(result, thresholds())
        self.assertEqual(report["status"], "non_mesure")

    def test_lra_none_si_trop_court(self):
        result = reference_measurements(sine(0.5, 4.0), 8000)
        self.assertIsNone(result["lra_lu"])  # < 2 fenêtres de 3 s

    def test_lra_deux_niveaux(self):
        # 3 s fort (ampl. 1) + 3 s faible (ampl. 0,1) : fenêtres
        # −3,01 et −23,01 → LRA percentiles ≈ 17 LU (interpolation).
        signal = sine(1.0, 3.0) + sine(0.1, 3.0)
        result = reference_measurements(signal, 8000)
        self.assertIsNotNone(result["lra_lu"])
        self.assertAlmostEqual(result["lra_lu"], 17.0, delta=0.2)

    def test_momentane_capte_le_passage_fort(self):
        signal = sine(0.1, 2.0) + sine(1.0, 0.4) + sine(0.1, 2.0)
        result = reference_measurements(signal, 8000)
        self.assertAlmostEqual(result["momentary_max_lufs"], -3.01, delta=0.1)
        self.assertLess(result["integrated_lufs"], result["momentary_max_lufs"])

    def test_refus_signal_invalide(self):
        for samples, rate in (
            ([], 8000),
            ([0.5, float("nan")], 8000),
            ([1.5], 8000),
            ([True, False], 8000),
            ("pas-un-signal", 8000),
            ([0.5] * 100, 0),
            ([0.5] * 100, 8000.5),
        ):
            with self.subTest(samples=str(samples)[:30], rate=rate):
                with self.assertRaises(LoudnessContractError):
                    reference_measurements(samples, rate)

    def test_reference_puis_rapport_bout_en_bout(self):
        result = reference_measurements(sine(0.25, 1.0), 8000)
        report = build_report(result, thresholds(
            integrated_target_lufs=-15.05, integrated_tolerance_lu=0.5,
            true_peak_max_dbtp=-1.0,
        ))
        self.assertEqual(report["status"], "conforme")
        self.assertEqual(report["method"], "reference_synthetique")
        assert_report_honest(report)


if __name__ == "__main__":
    unittest.main()
