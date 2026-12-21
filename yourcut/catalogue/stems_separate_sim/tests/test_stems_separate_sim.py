"""Tests du prototype pur stems_separate_sim (logique seule, aucun audio)."""

import copy
import json
import math
import unittest
from dataclasses import replace

from yourcut.catalogue.stems_separate_sim import (
    DeclaredMeasurements, ModelDescriptor, SeparateParams, SeparateRequest,
    StemsSeparateError, freeze_plan, preview_separation,
    validate_measurements_dict, validate_preview_dict, validate_request_dict,
)

SHA = "a" * 64


def modele(**kw):
    base = dict(
        model_id="modele-stems-exemple", version="1.0",
        engine_kind="modele_ia_local", licence_code="MIT",
        licence_poids="MIT", weights_sha256=SHA,
        supported_stems=["vocals", "accompaniment"],
        vitesse_min_x_temps_reel=2.0, vitesse_max_x_temps_reel=4.0)
    base.update(kw)
    return ModelDescriptor(**base)


def demande(**kw):
    base = dict(
        source_asset_id="mix-1",
        output_asset_ids={"vocals": "mix-1-vocals",
                          "accompaniment": "mix-1-accomp"},
        params=SeparateParams(mode="deux_stems",
                              requested_stems=["accompaniment", "vocals"]),
        model=modele(),
        measurements=DeclaredMeasurements(
            asset_id="mix-1", sample_rate_hz=48000, channels=2,
            duration_s=60.0, peak_dbfs=-1.0, rms_dbfs=-14.0,
            parts_energie={"vocals": 0.25, "accompaniment": 0.75}),
        droits_source_confirmes=True)
    base.update(kw)
    return SeparateRequest(**base)


class TestStemsSeparateSim(unittest.TestCase):
    def assertRefus(self, code, fn):
        with self.assertRaises(StemsSeparateError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_reference_analytique(self):
        req = demande()
        # Ordre canonique malgré l'entrée inversée.
        self.assertEqual(req.params.requested_stems,
                         ("vocals", "accompaniment"))
        prev = preview_separation(req)
        # 60 s x 48000 x 2 canaux x 2 octets + 44 = 11 520 044 / stem.
        self.assertEqual([s.estimated_bytes for s in prev.stems],
                         [11520044, 11520044])
        self.assertEqual(prev.total_estimated_bytes, 23040088)
        # base = 60 x (1+1) / (1-0,25) = 160 ; vitesse [2,4] => [40,80] s.
        self.assertEqual((prev.compute_seconds_low,
                          prev.compute_seconds_high), (40.0, 80.0))
        self.assertAlmostEqual(prev.stems[0].rms_predit_dbfs,
                               -14.0 + 10 * math.log10(0.25), places=12)
        self.assertAlmostEqual(prev.stems[1].rms_predit_dbfs,
                               -14.0 + 10 * math.log10(0.75), places=12)
        self.assertIsNone(prev.stems[0].peak_predit_dbfs)
        self.assertEqual(prev.residual_energy_share, 0.0)
        self.assertEqual(prev.quality_risk, "faible")
        self.assertTrue(prev.leakage_not_modeled)
        self.assertFalse(prev.processing_performed)
        self.assertEqual(len(prev.preview_id), 64)

    def test_sous_ensemble_quatre_stems(self):
        req = demande(
            output_asset_ids={"vocals": "v1"},
            params=SeparateParams(mode="quatre_stems",
                                  requested_stems=["vocals"], shifts=0,
                                  overlap=0.0),
            model=modele(supported_stems=["vocals", "drums", "bass",
                                          "other"]),
            measurements=DeclaredMeasurements(
                asset_id="mix-1", sample_rate_hz=44100, channels=2,
                duration_s=10.0, peak_dbfs=-3.0, rms_dbfs=-16.0))
        prev = preview_separation(req)
        self.assertEqual(len(prev.stems), 1)
        self.assertIsNone(prev.stems[0].rms_predit_dbfs)  # jamais inventé
        self.assertIsNone(prev.residual_energy_share)
        self.assertIn("parts_energie_non_declarees_niveaux_inconnus",
                      prev.warnings)
        self.assertEqual(prev.quality_risk, "modere")  # shifts=0/overlap=0

    def test_six_stems_et_residu(self):
        req = demande(
            output_asset_ids={"guitar": "g1", "piano": "p1"},
            params=SeparateParams(mode="six_stems",
                                  requested_stems=["piano", "guitar"]),
            model=modele(supported_stems=["vocals", "drums", "bass",
                                          "guitar", "piano", "other"]),
            measurements=DeclaredMeasurements(
                asset_id="mix-1", sample_rate_hz=48000, channels=2,
                duration_s=60.0, peak_dbfs=-1.0, rms_dbfs=-14.0,
                parts_energie={"guitar": 0.1, "piano": 0.1}))
        prev = preview_separation(req)
        self.assertEqual([s.stem for s in prev.stems], ["guitar", "piano"])
        self.assertAlmostEqual(prev.residual_energy_share, 0.8, places=12)
        self.assertIn("energie_residuelle_declaree_importante",
                      prev.warnings)

    def test_silence_et_risques(self):
        req = demande(measurements=DeclaredMeasurements(
            asset_id="mix-1", sample_rate_hz=22050, channels=1,
            duration_s=5.0))
        prev = preview_separation(req)
        self.assertEqual(prev.quality_risk, "sans_objet")
        self.assertIn("source_mono_separation_degradee_possible",
                      prev.warnings)
        self.assertIn("frequence_echantillonnage_basse", prev.warnings)
        req2 = demande(measurements=DeclaredMeasurements(
            asset_id="mix-1", sample_rate_hz=48000, channels=2,
            duration_s=5.0, peak_dbfs=0.0, rms_dbfs=-6.0))
        prev2 = preview_separation(req2)
        self.assertEqual(prev2.quality_risk, "eleve")
        self.assertIn("source_proche_ecretage", prev2.warnings)

    def test_moteur_separe_copyleft(self):
        req = demande(model=modele(engine_kind="moteur_separe",
                                   licence_code="GPL-3.0-only",
                                   licence_poids="Apache-2.0"))
        prev = preview_separation(req)
        self.assertIn("moteur_separe_requis", prev.warnings)

    def test_aller_retours_dict_json_et_plan(self):
        req = demande()
        relu = validate_request_dict(json.loads(json.dumps(req.to_dict())))
        self.assertEqual(relu, req)
        mes = validate_measurements_dict(req.measurements.to_dict())
        self.assertEqual(mes, req.measurements)
        prev = preview_separation(req)
        self.assertEqual(
            validate_preview_dict(req, json.loads(json.dumps(prev.to_dict()))),
            prev)
        plan = freeze_plan(req, prev)
        self.assertFalse(plan.processing_performed)
        self.assertEqual(plan.preview_id, prev.preview_id)
        self.assertEqual(plan.request, req.to_dict())

    def test_apercu_forge_refuse(self):
        req, prev = demande(), None
        prev = preview_separation(req)
        forge = copy.deepcopy(prev.to_dict())
        forge["total_estimated_bytes"] = 1
        self.assertRefus("apercu_incoherent",
                         lambda: validate_preview_dict(req, forge))
        self.assertRefus(
            "apercu_incoherent",
            lambda: freeze_plan(req, replace(prev, quality_risk="faible",
                                             total_estimated_bytes=1)))
        self.assertRefus("apercu_manquant", lambda: freeze_plan(req, None))

    def test_stems_fermes_refus(self):
        self.assertRefus("stem_inconnu", lambda: SeparateParams(
            mode="deux_stems", requested_stems=["voix"]))
        self.assertRefus("stem_hors_mode", lambda: SeparateParams(
            mode="deux_stems", requested_stems=["drums"]))
        self.assertRefus("stem_en_double", lambda: SeparateParams(
            mode="deux_stems", requested_stems=["vocals", "vocals"]))
        self.assertRefus("stems_vides", lambda: SeparateParams(
            mode="deux_stems", requested_stems=[]))
        self.assertRefus("mode_inconnu", lambda: SeparateParams(
            mode="trois_stems", requested_stems=["vocals"]))
        self.assertRefus("jeu_stems_non_ferme", lambda: modele(
            supported_stems=["vocals", "drums"]))
        self.assertRefus("mode_non_supporte_par_modele", lambda: demande(
            params=SeparateParams(mode="quatre_stems",
                                  requested_stems=["vocals"]),
            output_asset_ids={"vocals": "v1"}))

    def test_licences_refus(self):
        for champ in ("licence_code", "licence_poids"):
            for valeur, code in [
                    ("", "licence_modele_inconnue"),
                    ("Proprietary", "licence_modele_inconnue"),
                    ("CC-BY-NC-4.0", "licence_modele_inconnue"),
                    ("CC-BY-ND-4.0", "licence_modele_inconnue"),
                    ("GPL-3.0-only", "licence_moteur_separe_requis"),
                    ("AGPL-3.0-or-later", "licence_moteur_separe_requis")]:
                self.assertRefus(code, lambda c=champ, v=valeur: modele(**{c: v}))

    def test_bornes_et_types_refus(self):
        cas = [
            (lambda: SeparateParams(mode="deux_stems",
                                    requested_stems=["vocals"], shifts=11),
             "hors_bornes"),
            (lambda: SeparateParams(mode="deux_stems",
                                    requested_stems=["vocals"], shifts=True),
             "type_invalide"),
            (lambda: SeparateParams(mode="deux_stems",
                                    requested_stems=["vocals"], overlap=0.9),
             "hors_bornes"),
            (lambda: SeparateParams(mode="deux_stems",
                                    requested_stems=["vocals"],
                                    overlap=float("nan")), "valeur_non_finie"),
            (lambda: SeparateParams(mode="deux_stems",
                                    requested_stems=["vocals"],
                                    clip_mode="none"), "clip_mode_inconnu"),
            (lambda: SeparateParams(mode="deux_stems",
                                    requested_stems=["vocals"], bit_depth=8),
             "profondeur_invalide"),
            (lambda: modele(weights_sha256="xyz"),
             "empreinte_poids_invalide"),
            (lambda: modele(vitesse_min_x_temps_reel=5.0,
                            vitesse_max_x_temps_reel=1.0),
             "mesures_incoherentes"),
            (lambda: modele(engine_kind="cloud"), "moteur_inconnu"),
        ]
        for fn, code in cas:
            self.assertRefus(code, fn)

    def test_mesures_et_parts_refus(self):
        base = dict(asset_id="mix-1", sample_rate_hz=48000, channels=2,
                    duration_s=60.0)
        self.assertRefus("mesures_incoherentes", lambda: DeclaredMeasurements(
            **base, peak_dbfs=-1.0))  # rms manquant
        self.assertRefus("mesures_incoherentes", lambda: DeclaredMeasurements(
            **base, peak_dbfs=-10.0, rms_dbfs=-5.0))
        self.assertRefus("hors_bornes", lambda: DeclaredMeasurements(
            **base, peak_dbfs=0.5, rms_dbfs=-5.0))
        self.assertRefus("parts_energie_incoherentes",
                         lambda: DeclaredMeasurements(
                             **base, peak_dbfs=-1.0, rms_dbfs=-14.0,
                             parts_energie={"vocals": 0.8,
                                            "accompaniment": 0.5}))
        self.assertRefus("hors_bornes", lambda: DeclaredMeasurements(
            **base, peak_dbfs=-1.0, rms_dbfs=-14.0,
            parts_energie={"vocals": 0.0, "accompaniment": 1.0}))
        # Parts ne couvrant pas exactement les stems demandés / silence+parts.
        self.assertRefus("parts_energie_incoherentes", lambda: demande(
            measurements=DeclaredMeasurements(
                **base, peak_dbfs=-1.0, rms_dbfs=-14.0,
                parts_energie={"vocals": 1.0})))
        self.assertRefus("parts_energie_incoherentes", lambda: demande(
            measurements=DeclaredMeasurements(
                **base, parts_energie={"vocals": 0.5,
                                       "accompaniment": 0.5})))

    def test_sorties_droits_source_refus(self):
        self.assertRefus("droits_non_confirmes",
                         lambda: demande(droits_source_confirmes=False))
        self.assertRefus("type_invalide",
                         lambda: demande(droits_source_confirmes="oui"))
        self.assertRefus("ecrasement_original", lambda: demande(
            output_asset_ids={"vocals": "mix-1",
                              "accompaniment": "a1"}))
        self.assertRefus("sorties_incoherentes", lambda: demande(
            output_asset_ids={"vocals": "meme", "accompaniment": "meme"}))
        self.assertRefus("sorties_incoherentes", lambda: demande(
            output_asset_ids={"vocals": "v1"}))
        self.assertRefus("asset_id_invalide", lambda: demande(
            source_asset_id="../mix.wav"))
        self.assertRefus("mesures_autre_asset", lambda: demande(
            measurements=DeclaredMeasurements(
                asset_id="autre", sample_rate_hz=48000, channels=2,
                duration_s=60.0)))

    def test_dicts_trafiques_refus(self):
        req = demande()
        d = req.to_dict()
        d["params"]["unites"]["overlap"] = "pourcent"
        self.assertRefus("unites_invalides", lambda: validate_request_dict(d))
        d = req.to_dict()
        d["champ_libre"] = "x"
        self.assertRefus("champs_invalides", lambda: validate_request_dict(d))
        d = req.to_dict()
        del d["model"]["licence_poids"]
        self.assertRefus("champs_invalides", lambda: validate_request_dict(d))
        d = req.to_dict()
        d["params"]["requested_stems"] = ["vocals", "synth"]
        self.assertRefus("stem_inconnu", lambda: validate_request_dict(d))
        d = req.measurements.to_dict()
        d["unites"]["duration_s"] = "ms"
        self.assertRefus("unites_invalides",
                         lambda: validate_measurements_dict(d))

    def test_grille_intervalles_ordonnes(self):
        for shifts in (0, 1, 5, 10):
            for overlap in (0.0, 0.25, 0.75):
                req = demande(params=SeparateParams(
                    mode="deux_stems",
                    requested_stems=["vocals", "accompaniment"],
                    shifts=shifts, overlap=overlap, bit_depth=24))
                prev = preview_separation(req)
                self.assertLessEqual(prev.compute_seconds_low,
                                     prev.compute_seconds_high)
                self.assertEqual(prev.total_estimated_bytes,
                                 2 * (2880000 * 2 * 3 + 44))


if __name__ == "__main__":
    unittest.main()
