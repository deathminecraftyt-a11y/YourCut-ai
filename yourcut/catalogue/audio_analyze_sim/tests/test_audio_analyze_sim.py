"""Tests du prototype pur « contrat analyse audio IA » (aucune analyse)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.audio_analyze_sim import (
    AnalyseParams, AnalyzeRequest, AudioAnalyzeError, DeclaredMeasurements,
    ModelDescriptor, freeze_plan, preview_analyze, validate_preview_dict,
    validate_request_dict, validate_result_dict,
)


def mesures(**kw):
    base = dict(asset_id="rush-1", sample_rate_hz=48000, channels=2,
                duration_s=60.0, peak_dbfs=-3.0, rms_dbfs=-20.0,
                noise_floor_dbfs=-50.0, voice_rms_dbfs=-22.0,
                integrated_lufs=-16.0, silence_ratio=0.1,
                speech_ratio=0.6, music_ratio=0.3)
    base.update(kw)
    return DeclaredMeasurements(**base)


def demande(params=None, model=None, measurements=None):
    return AnalyzeRequest(
        asset_id="rush-1",
        model=model or ModelDescriptor("modele-x", "MIT", "Apache-2.0"),
        params=params or AnalyseParams(
            analyses=("parole_musique", "loudness", "silences")),
        measurements=measurements or mesures())


def resultat_valide():
    return {
        "asset_id": "rush-1",
        "segments": [
            {"analysis": "silences", "label": "silence",
             "start_s": 0.0, "end_s": 1.0, "confidence": 0.9},
            {"analysis": "parole_musique", "label": "parole",
             "start_s": 1.0, "end_s": 5.0, "confidence": 0.8},
        ],
        "metrics": {"integrated_lufs": -16.0, "true_peak_dbtp": None,
                    "clipping_ratio": None, "tempo_bpm": None,
                    "tonalite": None, "noise_floor_dbfs": None,
                    "nb_locuteurs": None},
        "provenance": "declaree_non_verifiee",
        "analysis_performed_by_prototype": False,
    }


class TestApercu(unittest.TestCase):
    def test_reference_analytique(self):
        # 60 s, fenêtre 1000 ms, pas 500 ms -> 119 fenêtres ;
        # coûts déclarés 0,2+0,5+2,0 = 2,7 ms/fenêtre -> 321,3 ms,
        # intervalle [0,5x ; 2x] ; 2 analyses à segments -> 238 max.
        req = demande()
        self.assertEqual(req.params.analyses,
                         ("loudness", "silences", "parole_musique"))
        pv = preview_analyze(req)
        self.assertEqual(pv.overall_status, "faisable")
        self.assertEqual(pv.estimated_windows, 119)
        self.assertEqual(pv.estimated_max_segments, 238)
        self.assertAlmostEqual(pv.compute_interval_s[0], 0.16065)
        self.assertAlmostEqual(pv.compute_interval_s[1], 0.6426)
        self.assertEqual(
            [(a.analysis, a.status, a.confidence_ceiling_interval)
             for a in pv.assessments],
            [("loudness", "faisable", (0.73, 0.98)),
             ("silences", "faisable", (0.70, 0.95)),
             ("parole_musique", "faisable", (0.65, 0.90))])
        self.assertEqual(pv.warnings, ())
        self.assertFalse(pv.analysis_performed)

    def test_silence_declare_sans_faux_nombre(self):
        req = demande(
            params=AnalyseParams(analyses=("loudness", "silences", "tempo_battements")),
            measurements=DeclaredMeasurements(
                asset_id="rush-1", sample_rate_hz=48000, channels=1,
                duration_s=10.0, silence=True, silence_ratio=1.0))
        pv = preview_analyze(req)
        self.assertEqual(pv.overall_status, "indetermine")
        statuts = {a.analysis: a.status for a in pv.assessments}
        self.assertEqual(statuts["silences"], "faisable")
        self.assertEqual(statuts["loudness"], "indetermine")
        self.assertIn("silence_declare_analyses_sans_signal", pv.warnings)

    def test_mesures_absentes_degrade_ou_indetermine(self):
        req = demande(
            params=AnalyseParams(analyses=("loudness", "parole_musique",
                                           "tempo_battements", "locuteurs"),
                                 consentement_voix=True),
            measurements=mesures(integrated_lufs=None, silence_ratio=None,
                                 speech_ratio=None, music_ratio=None))
        pv = preview_analyze(req)
        statuts = {a.analysis: a.status for a in pv.assessments}
        self.assertEqual(statuts, {"loudness": "degrade",
                                   "parole_musique": "indetermine",
                                   "tempo_battements": "degrade",
                                   "locuteurs": "indetermine"})
        self.assertEqual(pv.overall_status, "indetermine")
        for w in ("loudness_sans_mesure_lufs_declaree",
                  "ratios_parole_musique_non_declares",
                  "ratio_musique_non_declare", "ratio_parole_non_declare"):
            self.assertIn(w, pv.warnings)

    def test_clipping_et_moteur_separe(self):
        req = demande(
            params=AnalyseParams(analyses=("cretes_clipping",)),
            model=ModelDescriptor("modele-y", "GPL-3.0-only", "MIT",
                                  engine_kind="moteur_separe"),
            measurements=mesures(peak_dbfs=-0.1, clipping_ratio=0.01,
                                 true_peak_dbtp=0.4))
        pv = preview_analyze(req)
        self.assertTrue(pv.separate_engine_required)
        self.assertIn("moteur_separe_requis", pv.warnings)
        self.assertIn("risque_clipping_declare", pv.warnings)
        self.assertEqual(pv.assessments[0].status, "faisable")

    def test_fenetre_longue_et_plafond_segments(self):
        req = demande(
            params=AnalyseParams(analyses=("silences", "parole_musique"),
                                 window_ms=5000, hop_ms=5000,
                                 min_segment_ms=100, max_segments=3),
            measurements=mesures(duration_s=2.0))
        pv = preview_analyze(req)
        self.assertEqual(pv.estimated_windows, 1)
        self.assertIn("fenetre_plus_longue_que_duree_declaree", pv.warnings)
        req2 = demande(params=AnalyseParams(
            analyses=("silences", "parole_musique"), max_segments=10))
        pv2 = preview_analyze(req2)
        self.assertEqual(pv2.estimated_max_segments, 10)
        self.assertIn("plafond_segments_atteignable", pv2.warnings)

    def test_intervalles_ordonnes_grille(self):
        for duree in (0.5, 4.0, 60.0, 3600.0):
            for speech, music in ((None, None), (0.0, 0.0), (0.9, 0.1),
                                  (0.05, 0.9)):
                req = demande(
                    params=AnalyseParams(
                        analyses=("loudness", "silences", "parole_musique",
                                  "tempo_battements", "tonalite",
                                  "bruit_fond", "locuteurs"),
                        min_segment_ms=100, consentement_voix=True),
                    measurements=mesures(duration_s=duree, silence_ratio=0.0,
                                         speech_ratio=speech,
                                         music_ratio=music))
                pv = preview_analyze(req)
                for a in pv.assessments:
                    lo, hi = a.confidence_ceiling_interval
                    self.assertLessEqual(0.0, lo)
                    self.assertLessEqual(lo, hi)
                    self.assertLessEqual(hi, 0.99)
                self.assertLessEqual(pv.compute_interval_s[0],
                                     pv.compute_interval_s[1])

    def test_aller_retour_dict_json_et_plan_fige(self):
        req = demande()
        relu = validate_request_dict(json.loads(json.dumps(req.to_dict())))
        self.assertEqual(relu, req)
        pv = preview_analyze(req)
        self.assertEqual(
            validate_preview_dict(json.loads(json.dumps(pv.to_dict()))), pv)
        plan = freeze_plan(req, pv)
        self.assertEqual(plan.preview_id, pv.preview_id)
        self.assertFalse(plan.analysis_performed)

    def test_apercu_forge_refuse(self):
        req = demande()
        pv = preview_analyze(req)
        forge = copy.deepcopy(pv.to_dict())
        forge["overall_status"] = "faisable"
        forge["compute_interval_s"] = [0.0, 0.0]
        with self.assertRaises(AudioAnalyzeError) as ctx:
            validate_preview_dict(forge)
        self.assertEqual(ctx.exception.code, "apercu_incoherent")
        with self.assertRaises(AudioAnalyzeError) as ctx:
            freeze_plan(req, None)
        self.assertEqual(ctx.exception.code, "apercu_manquant")
        autre = preview_analyze(demande(
            params=AnalyseParams(analyses=("loudness",))))
        with self.assertRaises(AudioAnalyzeError) as ctx:
            freeze_plan(req, autre)
        self.assertEqual(ctx.exception.code, "apercu_incoherent")


class TestResultatDeclare(unittest.TestCase):
    def test_resultat_valide_forme_seulement(self):
        res = validate_result_dict(demande(), resultat_valide())
        self.assertEqual(len(res.segments), 2)
        self.assertEqual(res.metrics.integrated_lufs, -16.0)
        self.assertEqual(res.provenance, "declaree_non_verifiee")
        self.assertFalse(res.analysis_performed_by_prototype)
        relu = validate_result_dict(
            demande(), json.loads(json.dumps(res.to_dict())))
        self.assertEqual(relu, res)

    def test_locuteurs_anonymes_coherents(self):
        req = demande(params=AnalyseParams(
            analyses=("locuteurs",), consentement_voix=True))
        data = resultat_valide()
        data["segments"] = [
            {"analysis": "locuteurs", "label": "locuteur_1",
             "start_s": 0.0, "end_s": 2.0, "confidence": 0.9},
            {"analysis": "locuteurs", "label": "locuteur_2",
             "start_s": 2.0, "end_s": 4.0, "confidence": 0.85}]
        data["metrics"]["integrated_lufs"] = None
        data["metrics"]["nb_locuteurs"] = 2
        res = validate_result_dict(req, data)
        self.assertEqual(res.metrics.nb_locuteurs, 2)

    def test_resultats_incoherents_refuses(self):
        cas = []
        d = resultat_valide(); d["asset_id"] = "autre"; cas.append(d)
        d = resultat_valide(); d["provenance"] = "prouvee"; cas.append(d)
        d = resultat_valide()
        d["analysis_performed_by_prototype"] = True; cas.append(d)
        d = resultat_valide(); d["metrics"]["tempo_bpm"] = 120.0; cas.append(d)
        d = resultat_valide()
        d["segments"][1]["start_s"] = 0.5; cas.append(d)  # chevauche silence
        d = resultat_valide()
        d["segments"][1]["end_s"] = 61.0; cas.append(d)   # hors durée
        d = resultat_valide()
        d["segments"][1]["confidence"] = 0.4; cas.append(d)  # sous seuil 0,5
        d = resultat_valide()
        d["segments"][1]["label"] = "chant"; cas.append(d)
        d = resultat_valide()
        d["segments"].append({"analysis": "loudness", "label": "fort",
                              "start_s": 6.0, "end_s": 7.0,
                              "confidence": 0.9}); cas.append(d)
        d = resultat_valide(); d["champ_libre"] = 1; cas.append(d)
        for i, data in enumerate(cas):
            with self.subTest(cas=i):
                with self.assertRaises(AudioAnalyzeError):
                    validate_result_dict(demande(), data)

    def test_nom_locuteur_et_nb_incoherent_refuses(self):
        req = demande(params=AnalyseParams(
            analyses=("locuteurs",), consentement_voix=True))
        for label, nb in (("alice", 1), ("locuteur_1", 2),
                          ("locuteur_33", 1), ("locuteur_1", None),
                          ("locuteur_2", 1)):
            data = resultat_valide()
            data["segments"] = [{"analysis": "locuteurs", "label": label,
                                 "start_s": 0.0, "end_s": 2.0,
                                 "confidence": 0.9}]
            data["metrics"]["integrated_lufs"] = None
            data["metrics"]["nb_locuteurs"] = nb
            with self.subTest(label=label, nb=nb):
                with self.assertRaises(AudioAnalyzeError):
                    validate_result_dict(req, data)


class TestRefusFailClosed(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(AudioAnalyzeError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_params(self):
        self.assert_code("analyses_vides",
                         lambda: AnalyseParams(analyses=()))
        self.assert_code("analyse_inconnue",
                         lambda: AnalyseParams(analyses=("emotion",)))
        self.assert_code("analyse_inconnue",
                         lambda: AnalyseParams(analyses=("transcription",)))
        self.assert_code("analyses_dupliquees",
                         lambda: AnalyseParams(
                             analyses=("loudness", "loudness")))
        self.assert_code("hors_bornes",
                         lambda: AnalyseParams(window_ms=10))
        self.assert_code("hors_bornes",
                         lambda: AnalyseParams(window_ms=500, hop_ms=1000))
        self.assert_code("valeur_non_finie",
                         lambda: AnalyseParams(min_confidence=math.nan))
        self.assert_code("type_invalide",
                         lambda: AnalyseParams(min_confidence=True))
        self.assert_code("consentement_voix_requis",
                         lambda: AnalyseParams(analyses=("locuteurs",)))
        self.assert_code("consentement_superflu",
                         lambda: AnalyseParams(analyses=("loudness",),
                                               consentement_voix=True))

    def test_licences_code_et_poids(self):
        self.assert_code("licence_modele_inconnue",
                         lambda: ModelDescriptor("m", "Proprietary", "MIT"))
        self.assert_code("licence_modele_inconnue",
                         lambda: ModelDescriptor("m", "MIT", "CC-BY-NC-4.0"))
        self.assert_code("licence_modele_inconnue",
                         lambda: ModelDescriptor("m", "MIT", ""))
        self.assert_code("licence_moteur_separe_requis",
                         lambda: ModelDescriptor("m", "MIT", "AGPL-3.0-only"))

    def test_mesures_incoherentes(self):
        self.assert_code("mesures_incoherentes",
                         lambda: mesures(rms_dbfs=-1.0))  # rms > pic -3
        self.assert_code("mesures_incoherentes",
                         lambda: mesures(speech_ratio=0.8, music_ratio=0.3))
        self.assert_code("mesures_incoherentes",
                         lambda: mesures(silence_ratio=0.5))  # total > 1
        self.assert_code("mesures_incoherentes",
                         lambda: mesures(true_peak_dbtp=-5.0))
        self.assert_code("mesures_incoherentes",
                         lambda: mesures(clipping_ratio=0.1))
        self.assert_code("mesures_incoherentes",
                         lambda: mesures(silence=True))
        self.assert_code("hors_bornes",
                         lambda: mesures(integrated_lufs=3.0))
        self.assert_code("type_invalide",
                         lambda: mesures(channels=True))
        self.assert_code("asset_id_invalide",
                         lambda: mesures(asset_id="../rush.wav"))

    def test_demande_autre_asset_et_segment_impossible(self):
        self.assert_code("mesures_incoherentes", lambda: AnalyzeRequest(
            asset_id="rush-2",
            model=ModelDescriptor("m", "MIT", "MIT"),
            params=AnalyseParams(), measurements=mesures()))
        self.assert_code("hors_bornes", lambda: demande(
            params=AnalyseParams(analyses=("silences",),
                                 min_segment_ms=5000),
            measurements=mesures(duration_s=2.0)))

    def test_dicts_trafiques(self):
        data = demande().to_dict()
        data["params"]["units"]["window_ms"] = "s"
        self.assert_code("champs_invalides",
                         lambda: validate_request_dict(data))
        data = demande().to_dict()
        data["path"] = "/tmp/rush.wav"
        self.assert_code("champs_invalides",
                         lambda: validate_request_dict(data))
        data = demande().to_dict()
        del data["measurements"]["speech_ratio"]
        self.assert_code("champs_invalides",
                         lambda: validate_request_dict(data))
        data = demande().to_dict()
        data["params"]["analyses"] = ["loudness", "emotion"]
        self.assert_code("analyse_inconnue",
                         lambda: validate_request_dict(data))


if __name__ == "__main__":
    unittest.main()
