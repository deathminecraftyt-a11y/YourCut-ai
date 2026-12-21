"""Tests du contrat meter + ducking IA — signaux synthétiques déterministes.

Valeurs de référence calculées analytiquement (voir le document
``docs/catalogue/audio-meter-ducking-sim.md``), pas recopiées de la sortie.
"""

import dataclasses
import math
import unittest

from yourcut.catalogue.audio_meter_ducking_sim import (
    DuckingParams,
    MeterDuckingError,
    SidechainSource,
    apply_ducking,
    envelope_follower,
    gain_reduction_db,
    k_weighting_coefficients,
    measure,
    preview_ducking,
    true_peak_linear,
    validate_meter_reading_dict,
)

FS = 8000  # rapide en Python pur ; la référence 48 kHz a ses propres tests


def sine(freq_hz, amplitude, duree_s, fs=FS, phase=0.0):
    return [amplitude * math.sin(2 * math.pi * freq_hz * i / fs + phase)
            for i in range(int(duree_s * fs))]


def params(**kw):
    base = dict(threshold_dbfs=-18.0, ratio=3.0, attack_ms=10.0,
                release_ms=200.0, max_reduction_db=12.0)
    base.update(kw)
    return DuckingParams(**base)


ROUTE = SidechainSource(source_asset_id="voix-asset-1",
                        target_asset_id="musique-asset-1")


class TestMeterReference(unittest.TestCase):
    def test_coefficients_k_48k_publies_bs1770(self):
        (b1, a1), (b2, a2) = k_weighting_coefficients(48000)
        for obtenu, attendu in zip(b1, (1.53512485958697, -2.69169618940638, 1.19839281085285)):
            self.assertAlmostEqual(obtenu, attendu, places=12)
        for obtenu, attendu in zip(a1, (1.0, -1.69065929318241, 0.73248077421585)):
            self.assertAlmostEqual(obtenu, attendu, places=12)
        self.assertEqual(b2, (1.0, -2.0, 1.0))
        for obtenu, attendu in zip(a2, (1.0, -1.99004745483398, 0.99007225036621)):
            self.assertAlmostEqual(obtenu, attendu, places=12)

    def test_sinus_pleine_echelle_stereo_0_lufs(self):
        # Référence EBU : sinus 1 kHz 0 dBFS sur L et R => ~0,0 LUFS intégré.
        s = sine(1000, 1.0, 1.0, fs=48000)
        r = measure([s, s], 48000)
        self.assertAlmostEqual(r.integrated_lufs, 0.0, delta=0.1)
        self.assertAlmostEqual(r.true_peak_dbtp, 0.0, delta=0.05)
        self.assertAlmostEqual(r.sample_peak_dbfs, 0.0, delta=0.01)
        self.assertAlmostEqual(r.rms_dbfs, -3.0103, delta=0.01)  # 20*log10(1/sqrt2)
        self.assertEqual(r.gating, "bs1770_gated")
        self.assertFalse(r.is_silent)

    def test_mono_3db_sous_stereo_et_echelle_lineaire(self):
        s = sine(1000, 1.0, 1.0, fs=48000)
        mono = measure([s], 48000)
        self.assertAlmostEqual(mono.integrated_lufs, -3.0, delta=0.1)
        # -20 dB d'amplitude => exactement -20 LU (linéarité du meter).
        bas = measure([[0.1 * v for v in s]], 48000)
        self.assertAlmostEqual(bas.integrated_lufs, mono.integrated_lufs - 20.0, delta=0.01)
        self.assertAlmostEqual(bas.true_peak_dbtp, -20.0, delta=0.05)

    def test_silence_aucun_faux_nombre(self):
        r = measure([[0.0] * FS], FS)
        self.assertTrue(r.is_silent)
        self.assertTrue(r.below_absolute_gate)
        for champ in (r.integrated_lufs, r.momentary_max_lufs, r.short_term_max_lufs,
                      r.true_peak_dbtp, r.sample_peak_dbfs, r.rms_dbfs):
            self.assertIsNone(champ)

    def test_sous_plancher_none_pas_clamp(self):
        # Sinus à -80 dBFS : sous le plancher -70, None explicite, pas -70.
        r = measure([sine(1000, 10 ** (-80 / 20), 1.0)], FS)
        self.assertFalse(r.is_silent)
        self.assertIsNone(r.integrated_lufs)
        self.assertIsNone(r.true_peak_dbtp)
        self.assertTrue(r.below_absolute_gate)

    def test_true_peak_inter_echantillon(self):
        # Sinus à fs/4 déphasé de pi/4 : pic échantillon = 1/sqrt2 (-3,01 dBFS)
        # mais pic vrai analytique = 1,0 (0 dBTP). Estimation 4x à ±0,15 dB.
        s = sine(FS / 4, 1.0, 0.5, phase=math.pi / 4)
        self.assertAlmostEqual(max(abs(v) for v in s), 1 / math.sqrt(2), places=9)
        self.assertAlmostEqual(20 * math.log10(true_peak_linear(s)), 0.0, delta=0.15)

    def test_true_peak_dc_exact(self):
        self.assertAlmostEqual(true_peak_linear([0.5] * 1000), 0.5, places=12)

    def test_porte_relative_exclut_le_quasi_silence(self):
        # 1 s fort + 3 s à -50 dB : la porte relative (-10 LU) exclut le
        # quasi-silence, l'intégré reste proche du niveau fort seul.
        fort = sine(1000, 1.0, 1.0)
        faible = sine(1000, 0.003, 3.0)
        r = measure([fort + faible, fort + faible], FS)
        r_fort = measure([fort, fort], FS)
        self.assertAlmostEqual(r.integrated_lufs, r_fort.integrated_lufs, delta=1.0)

    def test_signal_court_single_block_explicite(self):
        r = measure([sine(1000, 0.5, 0.1)], FS)
        self.assertEqual(r.gating, "single_block_short_signal")
        self.assertIsNotNone(r.integrated_lufs)

    def test_unites_explicites_et_aller_retour(self):
        r = measure([sine(1000, 0.5, 1.0)], FS)
        d = r.to_dict()
        self.assertEqual(d["units"]["integrated_lufs"], "LUFS")
        self.assertEqual(d["units"]["true_peak_dbtp"], "dBTP")
        self.assertEqual(d["units"]["sample_rate_hz"], "Hz")
        self.assertEqual(validate_meter_reading_dict(d), r)


class TestDuckingReference(unittest.TestCase):
    def test_reduction_analytique_cle_constante(self):
        # Clé DC 0,5 => -6,0206 dBFS ; seuil -18, ratio 3 :
        # réduction régime établi = 11,9794 * (1 - 1/3) = 7,9863 dB.
        cible = [sine(440, 0.5, 1.0)]
        cle = [[0.5] * FS]
        p = preview_ducking(params(), ROUTE, cible, cle, FS)
        attendu = (20 * math.log10(0.5) + 18.0) * (2.0 / 3.0)
        self.assertAlmostEqual(p.max_reduction_db_applied, attendu, delta=0.01)
        self.assertAlmostEqual(p.reduction_curve_db[-1], attendu, delta=0.01)
        self.assertEqual(p.capped_fraction, 0.0)
        # L'attaque (10 ms) fait que la moyenne est sous le régime établi,
        # et le delta LUFS mesuré suit la réduction à ~0,2 LU près.
        self.assertLess(p.mean_reduction_db, attendu)
        self.assertAlmostEqual(p.delta_integrated_lufs, -attendu, delta=0.25)
        self.assertLess(p.after.integrated_lufs, p.before.integrated_lufs)

    def test_cle_silencieuse_aucun_ducking(self):
        # Le défaut historique (ducking sur plages de clips) est impossible :
        # clé silencieuse => réduction exactement 0, delta exactement 0.
        cible = [sine(440, 0.5, 1.0)]
        p = preview_ducking(params(), ROUTE, cible, [[0.0] * FS], FS)
        self.assertEqual(p.max_reduction_db_applied, 0.0)
        self.assertEqual(p.delta_integrated_lufs, 0.0)
        out = apply_ducking(p, params(), ROUTE, cible, [[0.0] * FS], FS)
        self.assertEqual(out[0], tuple(cible[0]))

    def test_cle_sous_seuil_aucun_ducking(self):
        cible = [sine(440, 0.5, 1.0)]
        cle = [[10 ** (-30 / 20)] * FS]  # -30 dBFS < seuil -18
        p = preview_ducking(params(), ROUTE, cible, cle, FS)
        self.assertEqual(p.max_reduction_db_applied, 0.0)

    def test_plafond_explicite_rapporte(self):
        # Ratio 20, clé 0 dBFS, seuil -18 => brut ~17,1 dB > plafond 6 dB.
        cible = [sine(440, 0.5, 1.0)]
        cle = [[1.0] * FS]
        p = preview_ducking(params(ratio=20.0, max_reduction_db=6.0),
                            ROUTE, cible, cle, FS)
        self.assertAlmostEqual(p.max_reduction_db_applied, 6.0, places=9)
        self.assertGreater(p.capped_fraction, 0.9)

    def test_enveloppe_reponse_echelon_analytique(self):
        # env[n] = A*(1-(1-coeff)^(n+1)), coeff = 1-exp(-1/(tau*fs)).
        tau, a = 0.010, 0.8
        env = envelope_follower([a] * 100, FS, attack_ms=10.0, release_ms=200.0)
        coeff = 1 - math.exp(-1 / (tau * FS))
        for n in (0, 9, 79, 99):
            self.assertAlmostEqual(env[n], a * (1 - (1 - coeff) ** (n + 1)), places=12)
        # Release : décroissance géométrique vers 0 avec tau_release.
        env2 = envelope_follower([a] * 800 + [0.0] * 800, FS,
                                 attack_ms=1.0, release_ms=100.0)
        coeff_r = 1 - math.exp(-1 / (0.100 * FS))
        self.assertAlmostEqual(env2[-1], env2[799] * (1 - coeff_r) ** 800, delta=1e-9)

    def test_gain_reduction_genou_doux(self):
        p = params(knee_db=12.0)
        # Au seuil, genou doux : pente*(knee/2)^2/(2*knee) = (2/3)*1,5 = 1,0 dB.
        self.assertAlmostEqual(gain_reduction_db(-18.0, p), 1.0, places=9)
        self.assertEqual(gain_reduction_db(-30.0, p), 0.0)
        # Bien au-dessus du genou : formule dure.
        self.assertAlmostEqual(gain_reduction_db(-6.0, p), 12.0 * 2 / 3, places=9)

    def test_apercu_obligatoire_et_coherent(self):
        cible, cle = [sine(440, 0.5, 0.5)], [[0.5] * (FS // 2)]
        with self.assertRaises(MeterDuckingError) as ctx:
            apply_ducking(None, params(), ROUTE, cible, cle, FS)
        self.assertEqual(ctx.exception.code, "apercu_manquant")
        p = preview_ducking(params(), ROUTE, cible, cle, FS)
        # Paramètre retouché après aperçu => refus.
        with self.assertRaises(MeterDuckingError) as ctx:
            apply_ducking(p, params(ratio=4.0), ROUTE, cible, cle, FS)
        self.assertEqual(ctx.exception.code, "apercu_incoherent")
        # Signal différent => refus.
        with self.assertRaises(MeterDuckingError):
            apply_ducking(p, params(), ROUTE, [sine(441, 0.5, 0.5)], cle, FS)
        # Routage différent => refus.
        autre = SidechainSource("voix-asset-2", "musique-asset-1")
        with self.assertRaises(MeterDuckingError):
            apply_ducking(p, params(), autre, cible, cle, FS)
        # Le bon aperçu applique, gain lié et borné par la réduction max.
        out = apply_ducking(p, params(), ROUTE, cible, cle, FS)
        gain_min = 10 ** (-p.max_reduction_db_applied / 20)
        for avant, apres in zip(cible[0], out[0]):
            if avant != 0:
                self.assertGreaterEqual(apres / avant, gain_min - 1e-12)
                self.assertLessEqual(apres / avant, 1.0 + 1e-12)

    def test_apercu_dict_unites(self):
        cible, cle = [sine(440, 0.5, 0.5)], [[0.5] * (FS // 2)]
        d = preview_ducking(params(), ROUTE, cible, cle, FS).to_dict()
        self.assertEqual(d["units"]["delta_integrated_lufs"], "LU")
        self.assertEqual(d["params"]["units"]["attack_ms"], "ms")
        self.assertEqual(d["source_asset_id"], "voix-asset-1")
        self.assertEqual(len(d["reduction_curve_db"]), 50)  # 0,5 s / 10 ms


class TestRefus(unittest.TestCase):
    def assertRefus(self, code, fn):
        with self.assertRaises(MeterDuckingError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_params_hors_bornes_sans_clamp(self):
        for kw in (dict(threshold_dbfs=1.0), dict(threshold_dbfs=-61.0),
                   dict(ratio=0.5), dict(ratio=21.0),
                   dict(attack_ms=0.0), dict(attack_ms=1001.0),
                   dict(release_ms=9.0), dict(release_ms=5001.0),
                   dict(max_reduction_db=-1.0), dict(max_reduction_db=25.0),
                   dict(knee_db=-0.1), dict(knee_db=25.0)):
            self.assertRefus("hors_bornes", lambda kw=kw: params(**kw))

    def test_params_nan_infini_bool_texte(self):
        for kw in (dict(ratio=float("nan")), dict(attack_ms=float("inf")),
                   dict(threshold_dbfs=float("-inf"))):
            self.assertRefus("valeur_non_finie", lambda kw=kw: params(**kw))
        self.assertRefus("type_invalide", lambda: params(ratio=True))
        self.assertRefus("type_invalide", lambda: params(ratio="4"))

    def test_signal_nan_infini_hors_bornes(self):
        self.assertRefus("valeur_non_finie", lambda: measure([[float("nan")] * 100], FS))
        self.assertRefus("valeur_non_finie", lambda: measure([[float("inf")] * 100], FS))
        self.assertRefus("hors_bornes", lambda: measure([[4.1] * 100], FS))
        self.assertRefus("type_invalide", lambda: measure([[True] * 100], FS))
        self.assertRefus("signal_vide", lambda: measure([[]], FS))
        self.assertRefus("canaux_invalides", lambda: measure([], FS))
        self.assertRefus("canaux_invalides",
                         lambda: measure([[0.1] * 10] * 3, FS))
        self.assertRefus("longueurs_differentes",
                         lambda: measure([[0.1] * 10, [0.1] * 9], FS))

    def test_sample_rate_bornes(self):
        for mauvais in (7999, 192001, 48000.0, True, "48000"):
            with self.assertRaises(MeterDuckingError):
                measure([[0.1] * 100], mauvais)

    def test_asset_id_et_auto_sidechain(self):
        for mauvais in ("../voix", "a/b", "", "voix asset", "-voix", "a" * 129, 42, None):
            self.assertRefus("asset_id_invalide",
                             lambda m=mauvais: SidechainSource(m, "musique-1"))
        self.assertRefus("auto_sidechain",
                         lambda: SidechainSource("meme-1", "meme-1"))

    def test_ducking_longueurs_et_types(self):
        cible, cle = [sine(440, 0.5, 0.5)], [[0.5] * 100]
        self.assertRefus("longueurs_differentes",
                         lambda: preview_ducking(params(), ROUTE, cible, cle, FS))
        self.assertRefus("type_invalide",
                         lambda: preview_ducking({"ratio": 3}, ROUTE, cible, cible, FS))
        self.assertRefus("type_invalide",
                         lambda: preview_ducking(params(), "voix-1", cible, cible, FS))
        self.assertRefus("valeur_non_finie",
                         lambda: preview_ducking(params(), ROUTE, cible,
                                                 [[float("nan")] * (FS // 2)], FS))

    def test_lecture_dict_trafiquee(self):
        d = measure([sine(1000, 0.5, 1.0)], FS).to_dict()
        for mutation in (
            lambda x: x.update(integrated_lufs=float("nan")),
            lambda x: x.update(integrated_lufs=99.0),
            lambda x: x.update(true_peak_dbtp=-99.0),
            lambda x: x.update(units={**x["units"], "integrated_lufs": "dB"}),
            lambda x: x.pop("units"),
            lambda x: x.update(champ_surprise=1),
            lambda x: x.update(is_silent="oui"),
        ):
            copie = dict(d)
            mutation(copie)
            with self.assertRaises(MeterDuckingError):
                validate_meter_reading_dict(copie)

    def test_amplitude_max_admise_mesurable(self):
        # |x|=4 admis en entrée => la mesure doit tenir dans la plage meter.
        s = sine(1000, 4.0, 1.0)
        r = measure([s, s], FS)
        self.assertAlmostEqual(r.sample_peak_dbfs, 20 * math.log10(4), delta=0.01)
        self.assertGreater(r.integrated_lufs, 12.0)

    def test_apercu_forge_statistiques_mensongeres(self):
        cible, cle = [sine(440, 0.5, 0.5)], [[0.5] * (FS // 2)]
        p = preview_ducking(params(), ROUTE, cible, cle, FS)
        forge = dataclasses.replace(p, delta_integrated_lufs=0.0,
                                    max_reduction_db_applied=0.0)
        self.assertRefus("apercu_incoherent",
                         lambda: apply_ducking(forge, params(), ROUTE, cible, cle, FS))

    def test_lecture_incoherente_refusee(self):
        d = measure([sine(1000, 0.5, 1.0)], FS).to_dict()
        for mutation in (
            lambda x: x.update(integrated_lufs=x["momentary_max_lufs"] + 5),
            lambda x: x.update(true_peak_dbtp=x["sample_peak_dbfs"] - 3),
            lambda x: x.update(rms_dbfs=x["sample_peak_dbfs"] + 3),
            lambda x: x.update(duration_s=999.0),
        ):
            copie = dict(d); mutation(copie)
            with self.assertRaises(MeterDuckingError):
                validate_meter_reading_dict(copie)

    def test_enveloppe_refus(self):
        self.assertRefus("valeur_non_finie",
                         lambda: envelope_follower([float("nan")], FS, 10.0, 200.0))
        self.assertRefus("valeur_non_finie",
                         lambda: envelope_follower([-0.1], FS, 10.0, 200.0))
        self.assertRefus("hors_bornes",
                         lambda: gain_reduction_db(100.0, params()))

    def test_gain_reduction_refus(self):
        self.assertRefus("valeur_non_finie",
                         lambda: gain_reduction_db(float("nan"), params()))
        self.assertRefus("type_invalide",
                         lambda: gain_reduction_db("-6", params()))


if __name__ == "__main__":
    unittest.main()
