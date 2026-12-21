"""Tests du prototype pur réduction de bruit audio IA (aucun audio réel)."""

import dataclasses
import json
import unittest

from yourcut.catalogue.audio_denoise_sim import (
    AudioDenoiseError, DeclaredMeasurements, DenoiseParams, DenoiseRequest,
    ModelDescriptor, freeze_plan, match_factor, preview_denoise,
    validate_preview_dict, validate_request_dict,
)


def model(**kw):
    base = dict(model_id="denoise-test", licence_spdx="MIT",
                poids_licence_spdx="Apache-2.0")
    base.update(kw)
    return ModelDescriptor(**base)


def meas(**kw):
    base = dict(asset_id="clip-1", sample_rate_hz=48000, channels=2,
                duration_s=12.0, noise_type="non_stationnaire",
                peak_dbfs=-3.0, rms_dbfs=-18.0, noise_floor_dbfs=-50.0,
                voice_rms_dbfs=-20.0)
    base.update(kw)
    return DeclaredMeasurements(**base)


def request(params=None, measurements=None, mdl=None, **kw):
    base = dict(source_asset_id="clip-1", output_asset_id="clip-1-denoise",
                model=mdl or model(),
                params=params or DenoiseParams(strength=0.5,
                                               max_attenuation_db=20.0),
                measurements=measurements or meas())
    base.update(kw)
    return DenoiseRequest(**base)


class TestPreview(unittest.TestCase):
    def test_reference_analytique(self):
        p = preview_denoise(request())
        self.assertEqual(p.declared_snr_db, 30.0)
        self.assertEqual(p.attenuation_interval_db, (5.0, 10.0))
        self.assertEqual(p.voice_loss_interval_db, (0.0, 0.375))
        self.assertEqual(p.predicted_noise_floor_interval_dbfs, (-60.0, -55.0))
        self.assertEqual(p.predicted_voice_rms_interval_dbfs, (-20.375, -20.0))
        self.assertEqual(p.predicted_snr_gain_interval_db, (4.625, 10.0))
        self.assertEqual(p.artefact_risk, "faible")
        self.assertFalse(p.processing_performed)
        self.assertTrue(p.transients_not_modeled)

    def test_silence_sans_faux_nombre(self):
        m = meas(silence=True, peak_dbfs=None, rms_dbfs=None,
                 noise_floor_dbfs=None, voice_rms_dbfs=None)
        p = preview_denoise(request(measurements=m))
        self.assertIsNone(p.attenuation_interval_db)
        self.assertIsNone(p.predicted_snr_gain_interval_db)
        self.assertEqual(p.artefact_risk, "sans_objet")
        self.assertIn("silence_declare_aucun_niveau_predit", p.warnings)

    def test_voix_inconnue_snr_none(self):
        p = preview_denoise(request(measurements=meas(voice_rms_dbfs=None)))
        self.assertIsNone(p.declared_snr_db)
        self.assertIsNone(p.predicted_voice_rms_interval_dbfs)
        self.assertIsNone(p.predicted_snr_gain_interval_db)
        self.assertIn("voix_non_declaree_snr_inconnu", p.warnings)

    def test_mode_inadapte_et_bruit_inconnu(self):
        self.assertEqual(match_factor("stationnaire", "non_stationnaire"), 0.5)
        p = preview_denoise(request(
            params=DenoiseParams(mode="stationnaire", strength=0.5,
                                 max_attenuation_db=20.0)))
        self.assertEqual(p.attenuation_interval_db, (2.5, 5.0))
        self.assertIn("mode_inadapte_au_bruit_declare", p.warnings)
        p2 = preview_denoise(request(measurements=meas(noise_type="inconnu")))
        self.assertEqual(p2.attenuation_interval_db, (3.0, 6.0))
        self.assertIn("type_bruit_inconnu_efficacite_reduite", p2.warnings)

    def test_force_nulle_et_risque_eleve(self):
        p = preview_denoise(request(params=DenoiseParams(strength=0.0)))
        self.assertEqual(p.attenuation_interval_db, (0.0, 0.0))
        self.assertIn("aucune_attenuation_demandee", p.warnings)
        p2 = preview_denoise(request(
            params=DenoiseParams(strength=0.9, preserve_voice=False),
            measurements=meas(noise_floor_dbfs=-25.0)))
        self.assertEqual(p2.artefact_risk, "eleve")
        self.assertAlmostEqual(p2.voice_loss_interval_db[1], 2.43)

    def test_plancher_sous_mesure_signale_pas_clampe(self):
        p = preview_denoise(request(
            params=DenoiseParams(strength=1.0, max_attenuation_db=30.0),
            measurements=meas(noise_floor_dbfs=-70.0, rms_dbfs=-60.0,
                              voice_rms_dbfs=None)))
        self.assertEqual(p.predicted_noise_floor_interval_dbfs, (-100.0, -85.0))
        self.assertIn("plancher_predit_sous_plancher_de_mesure", p.warnings)

    def test_moteur_separe_copyleft(self):
        mdl = model(licence_spdx="GPL-3.0-only", engine_kind="moteur_separe")
        p = preview_denoise(request(mdl=mdl))
        self.assertTrue(p.separate_engine_required)
        self.assertIn("moteur_separe_requis", p.warnings)

    def test_intervalles_ordonnes_grille(self):
        for strength in (0.0, 0.25, 0.5, 0.75, 1.0):
            for noise in ("stationnaire", "non_stationnaire", "vent",
                          "ronflement", "inconnu"):
                p = preview_denoise(request(
                    params=DenoiseParams(strength=strength),
                    measurements=meas(noise_type=noise)))
                for iv in (p.attenuation_interval_db,
                           p.predicted_noise_floor_interval_dbfs,
                           p.predicted_snr_gain_interval_db):
                    self.assertLessEqual(iv[0], iv[1])


class TestRoundTripEtPlan(unittest.TestCase):
    def test_aller_retour_dict_json(self):
        req = request()
        self.assertEqual(validate_request_dict(
            json.loads(json.dumps(req.to_dict()))), req)
        p = preview_denoise(req)
        self.assertEqual(validate_preview_dict(
            json.loads(json.dumps(p.to_dict()))), p)

    def test_plan_fige(self):
        req = request()
        plan = freeze_plan(req, preview_denoise(req))
        self.assertFalse(plan.processing_performed)
        self.assertEqual(plan.preview_id, preview_denoise(req).preview_id)

    def test_apercu_forge_refuse(self):
        req = request()
        forged = dataclasses.replace(preview_denoise(req),
                                     artefact_risk="faible",
                                     attenuation_interval_db=(0.0, 99.0))
        with self.assertRaises(AudioDenoiseError) as cm:
            freeze_plan(req, forged)
        self.assertEqual(cm.exception.code, "apercu_incoherent")
        d = preview_denoise(req).to_dict()
        d["attenuation_interval_db"] = [0.0, 99.0]
        with self.assertRaises(AudioDenoiseError):
            validate_preview_dict(d)
        with self.assertRaises(AudioDenoiseError) as cm:
            freeze_plan(req, None)
        self.assertEqual(cm.exception.code, "apercu_manquant")


class TestRefusFailClosed(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(AudioDenoiseError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code)

    def test_bornes_params(self):
        for kw in (dict(strength=1.01), dict(strength=-0.1),
                   dict(max_attenuation_db=30.1), dict(wet_mix=2),
                   dict(sensitivity_db=25), dict(low_cut_hz=10),
                   dict(high_cut_hz=999), dict(mode="magique"),
                   dict(strength=float("nan")), dict(strength=float("inf")),
                   dict(strength=True), dict(strength="0.5"),
                   dict(preserve_voice=1)):
            with self.assertRaises(AudioDenoiseError, msg=str(kw)):
                DenoiseParams(**kw)

    def test_licences(self):
        self.assert_code("licence_modele_inconnue",
                         lambda: model(licence_spdx=""))
        self.assert_code("licence_modele_inconnue",
                         lambda: model(licence_spdx="Propriétaire"))
        self.assert_code("licence_modele_inconnue",
                         lambda: model(poids_licence_spdx="CC-BY-NC-4.0"))
        self.assert_code("licence_moteur_separe_requis",
                         lambda: model(licence_spdx="AGPL-3.0-only"))
        self.assert_code("licence_moteur_separe_requis",
                         lambda: model(poids_licence_spdx="GPL-3.0-only"))

    def test_mesures_incoherentes(self):
        for kw in (dict(rms_dbfs=-1.0), dict(noise_floor_dbfs=-10.0),
                   dict(voice_rms_dbfs=-1.0), dict(peak_dbfs=None),
                   dict(silence=True), dict(noise_type="pluie"),
                   dict(sample_rate_hz=44100.0), dict(channels=3),
                   dict(duration_s=0), dict(peak_dbfs=0.5),
                   dict(noise_floor_dbfs=-91.0)):
            with self.assertRaises(AudioDenoiseError, msg=str(kw)):
                meas(**kw)

    def test_request_refus(self):
        self.assert_code("ecrasement_original_refuse",
                         lambda: request(output_asset_id="clip-1"))
        self.assert_code("asset_id_invalide",
                         lambda: request(source_asset_id="../clip.wav"))
        self.assert_code("mesures_incoherentes",
                         lambda: request(measurements=meas(asset_id="autre")))
        # high_cut >= Nyquist de la fréquence déclarée (8 kHz -> 4 kHz)
        self.assert_code("hors_bornes", lambda: request(
            measurements=meas(sample_rate_hz=8000)))

    def test_dicts_trafiques(self):
        d = request().to_dict()
        d["params"]["chemin"] = "/tmp/x.wav"
        with self.assertRaises(AudioDenoiseError):
            validate_request_dict(d)
        d = request().to_dict()
        d["params"]["units"]["strength"] = "dB"
        with self.assertRaises(AudioDenoiseError):
            validate_request_dict(d)
        d = request().to_dict()
        del d["model"]["poids_licence_spdx"]
        with self.assertRaises(AudioDenoiseError):
            validate_request_dict(d)
        d = request().to_dict()
        d["measurements"]["units"]["peak_dbfs"] = "LUFS"
        with self.assertRaises(AudioDenoiseError):
            validate_request_dict(d)


if __name__ == "__main__":
    unittest.main()
