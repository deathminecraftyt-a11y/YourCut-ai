"""Tests du contrat QC distorsion audio IA — rapports déclarés synthétiques.

Valeurs de référence calculées à la main (voir
``docs/catalogue/audio-distortion-qc-sim.md``), pas recopiées de la sortie.
Aucun audio réel : uniquement des mesures déclarées.
"""

import copy
import unittest
from fractions import Fraction

from yourcut.catalogue.audio_distortion_qc_sim import (
    AudioDistortionQcError,
    DistortionSegment,
    evaluate_distortion_qc,
    format_rational,
    parse_rational,
    validate_report_dict,
)
from yourcut.catalogue.audio_distortion_qc_sim.__main__ import DEMO_REPORT


def thresholds(**kw):
    base = {
        "peak_warn_dbfs": "-3",
        "peak_fail_dbfs": "-0.3",
        "thd_warn_ratio": "1/100",
        "thd_fail_ratio": "5/100",
        "clipped_warn_fraction": "1/1000",
        "clipped_fail_fraction": "1/100",
    }
    base.update(kw)
    return base


def segment(segment_id="seg-1", start_ms=0, end_ms=1000, channel="mono", **kw):
    base = {
        "segment_id": segment_id,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "channel": channel,
        "peak_dbfs": "-6.5",
        "thd_ratio": "1/500",
        "clipped_fraction": "0",
        "clipped_samples": 0,
        "total_samples": 48000,
    }
    base.update(kw)
    return base


def report(segments, duration_ms=1000, **kw):
    base = {
        "schema": "yourcut.audio_distortion_qc.v1",
        "asset_id": "voix-1",
        "duration_ms": duration_ms,
        "thresholds": thresholds(),
        "segments": segments,
    }
    base.update(kw)
    return base


def failing_segment(segment_id, start_ms, end_ms, channel="mono"):
    return segment(
        segment_id, start_ms, end_ms, channel,
        peak_dbfs="-0.1", thd_ratio="3/50",
        clipped_fraction="1/50", clipped_samples=960, total_samples=48000,
    )


class QcTestCase(unittest.TestCase):
    def assert_code(self, code, fn, *args):
        with self.assertRaises(AudioDistortionQcError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)


class TestVerdictEtCalculs(QcTestCase):
    def test_demo_valeurs_exactes(self):
        result = evaluate_distortion_qc(copy.deepcopy(DEMO_REPORT))
        self.assertEqual(result["verdict"], "non_conforme")
        self.assertEqual(result["counts"],
                         {"conforme": 1, "a_revoir": 1, "non_conforme": 1})
        self.assertEqual(result["couverture_ms"], 4000)
        self.assertEqual(result["proportion_couverture"], "1")
        self.assertEqual(result["duree_affectee_ms"], 2000)
        self.assertEqual(result["proportion_affectee"], "1/2")
        self.assertEqual(result["duree_non_conforme_ms"], 1000)
        self.assertEqual(result["proportion_non_conforme"], "1/4")
        self.assertEqual(result["pire_segment"]["segment_id"], "seg-2")
        self.assertEqual(result["pire_segment"]["clipped_fraction"], "1/50")
        peak = result["par_metrique"]["peak_dbfs"]
        self.assertEqual(peak["duree_au_dela_avertissement_ms"], 2000)
        self.assertEqual(peak["proportion_au_dela_avertissement"], "1/2")
        self.assertEqual(peak["duree_au_dela_echec_ms"], 1000)
        thd = result["par_metrique"]["thd_ratio"]
        self.assertEqual(thd["duree_au_dela_avertissement_ms"], 1000)
        self.assertEqual(thd["proportion_au_dela_echec"], "1/4")
        self.assertEqual(result["avertissements_total"], 4)
        self.assertFalse(result["avertissements_tronques"])
        self.assertEqual(result["proposition_revue"]["segment_ids"],
                         ["seg-2", "seg-3"])
        self.assertFalse(result["proposition_revue"]["applied"])
        self.assertFalse(result["proposition_revue"]["auto_correction"])
        self.assertFalse(result["proposition_revue"]["suppression_automatique"])

    def test_conforme_couverture_complete(self):
        result = evaluate_distortion_qc(report([segment()]))
        self.assertEqual(result["verdict"], "conforme")
        self.assertEqual(result["duree_affectee_ms"], 0)
        self.assertEqual(result["avertissements"], [])
        self.assertEqual(result["proposition_revue"]["segment_ids"], [])

    def test_couverture_partielle_jamais_conforme(self):
        # Segment propre mais moitié seulement mesurée : a_revoir.
        result = evaluate_distortion_qc(
            report([segment(end_ms=500)], duration_ms=1000))
        self.assertEqual(result["verdict"], "a_revoir")
        self.assertEqual(result["proportion_couverture"], "1/2")
        self.assertEqual(result["avertissements"][0]["code"],
                         "couverture_partielle")
        self.assertEqual(result["proposition_revue"]["segment_ids"], [])

    def test_aucun_segment_indetermine(self):
        result = evaluate_distortion_qc(report([]))
        self.assertEqual(result["verdict"], "indetermine")
        self.assertIsNone(result["pire_segment"])
        self.assertEqual(result["pire_par_metrique"]["peak_dbfs"], None)
        self.assertEqual(result["avertissements"][0]["code"], "aucun_segment")

    def test_seuil_atteint_a_egalite(self):
        # peak == seuil d'avertissement exactement : atteint (>=).
        result = evaluate_distortion_qc(report([segment(peak_dbfs="-3")]))
        self.assertEqual(result["verdict"], "a_revoir")
        self.assertEqual(
            result["par_metrique"]["peak_dbfs"]
                  ["duree_au_dela_avertissement_ms"], 1000)
        # THD == seuil d'échec exactement : non_conforme.
        result = evaluate_distortion_qc(report([segment(thd_ratio="1/20")]))
        self.assertEqual(result["verdict"], "non_conforme")

    def test_union_stereo_sans_double_compte(self):
        # left [0,1000) et right [500,1500) en échec : union 1500 ms,
        # pas 2000. Couverture 1500/2000 = 3/4.
        result = evaluate_distortion_qc(report(
            [failing_segment("g", 0, 1000, "left"),
             failing_segment("d", 500, 1500, "right")],
            duration_ms=2000))
        self.assertEqual(result["couverture_union_ms"], 1500)
        # Couverture effective = minimum par canal attendu (1000 chacun).
        self.assertEqual(result["couverture_ms"], 1000)
        self.assertEqual(result["couverture_par_canal_ms"],
                         {"left": 1000, "right": 1000})
        self.assertEqual(result["duree_affectee_ms"], 1500)
        self.assertEqual(result["proportion_affectee"], "3/4")
        self.assertEqual(result["duree_non_conforme_ms"], 1500)

    def test_pire_segment_egalite_plus_tot(self):
        result = evaluate_distortion_qc(report(
            [failing_segment("b-tard", 1000, 2000),
             failing_segment("a-tot", 0, 1000)][::-1],
            duration_ms=2000))
        self.assertEqual(result["pire_segment"]["segment_id"], "a-tot")

    def test_pire_par_metrique(self):
        result = evaluate_distortion_qc(report([
            segment("calme", 0, 1000, peak_dbfs="-20", thd_ratio="1/10"),
            segment("fort", 1000, 2000, peak_dbfs="-1", thd_ratio="0"),
        ], duration_ms=2000))
        self.assertEqual(result["pire_par_metrique"]["peak_dbfs"],
                         {"segment_id": "fort", "valeur": "-1"})
        self.assertEqual(result["pire_par_metrique"]["thd_ratio"],
                         {"segment_id": "calme", "valeur": "1/10"})

    def test_avertissements_bornes_et_troncature_signalee(self):
        # 30 segments contigus en avertissement crête : 30 avertissements,
        # 20 montrés, 10 omis, troncature signalée. Revue bornée à 50 :
        # les 30 ids tiennent.
        segments = [
            segment(f"seg-{i}", i * 100, (i + 1) * 100, peak_dbfs="-2")
            for i in range(30)
        ]
        result = evaluate_distortion_qc(report(segments, duration_ms=3000))
        self.assertEqual(result["avertissements_total"], 30)
        self.assertEqual(len(result["avertissements"]), 20)
        self.assertTrue(result["avertissements_tronques"])
        self.assertEqual(result["avertissements_omis"], 10)
        self.assertEqual(result["proposition_revue"]["segment_ids_total"], 30)
        self.assertFalse(result["proposition_revue"]["tronque"])

    def test_revue_bornee_et_troncature_signalee(self):
        segments = [
            segment(f"seg-{i}", i * 100, (i + 1) * 100, peak_dbfs="-2")
            for i in range(60)
        ]
        result = evaluate_distortion_qc(report(segments, duration_ms=6000))
        revue = result["proposition_revue"]
        self.assertEqual(len(revue["segment_ids"]), 50)
        self.assertEqual(revue["segment_ids_total"], 60)
        self.assertTrue(revue["tronque"])
        self.assertEqual(revue["omis"], 10)

    def test_idempotence_et_non_mutation(self):
        doc = copy.deepcopy(DEMO_REPORT)
        snapshot = copy.deepcopy(doc)
        first = evaluate_distortion_qc(doc)
        second = evaluate_distortion_qc(doc)
        self.assertEqual(first, second)
        self.assertEqual(doc, snapshot)
        # L'objet validé donne le même résultat que le dict.
        self.assertEqual(evaluate_distortion_qc(validate_report_dict(doc)),
                         first)


class TestRationnels(QcTestCase):
    def test_formats_acceptes_exact(self):
        lo, hi = Fraction(-120), Fraction(12)
        self.assertEqual(parse_rational("x", -3, lo, hi, "dBFS"), Fraction(-3))
        self.assertEqual(parse_rational("x", "-0.3", lo, hi, "dBFS"),
                         Fraction(-3, 10))
        self.assertEqual(parse_rational("x", "1/50", lo, hi, "dBFS"),
                         Fraction(1, 50))
        self.assertEqual(format_rational(Fraction(6, 4)), "3/2")
        self.assertEqual(format_rational(Fraction(-4, 2)), "-2")

    def test_flottant_ambigu_refuse(self):
        doc = report([segment(peak_dbfs=-0.1)])
        self.assert_code("flottant_ambigu", evaluate_distortion_qc, doc)
        doc = report([segment(start_ms=0.0)])
        self.assert_code("flottant_ambigu", evaluate_distortion_qc, doc)

    def test_booleen_deguise_refuse(self):
        doc = report([segment(clipped_samples=True)])
        self.assert_code("booleen_deguise", evaluate_distortion_qc, doc)
        doc = report([segment(thd_ratio=False)])
        self.assert_code("booleen_deguise", evaluate_distortion_qc, doc)
        doc = report([segment()], duration_ms=True)
        self.assert_code("booleen_deguise", evaluate_distortion_qc, doc)

    def test_rationnels_invalides_refuses(self):
        for bad in ("1e-3", " 1/2", "+1", "01", "-0", "-0.0", "1/0",
                    "0,5", "1.1234567", "", "abc"):
            doc = report([segment(thd_ratio=bad)])
            self.assert_code("rationnel_invalide", evaluate_distortion_qc, doc)

    def test_hors_bornes_sans_clamp(self):
        self.assert_code("hors_bornes", evaluate_distortion_qc,
                         report([segment(peak_dbfs="12.1")]))
        self.assert_code("hors_bornes", evaluate_distortion_qc,
                         report([segment(peak_dbfs="-121")]))
        self.assert_code("hors_bornes", evaluate_distortion_qc,
                         report([segment(thd_ratio="11")]))
        self.assert_code("hors_bornes", evaluate_distortion_qc,
                         report([segment()], duration_ms=86_400_001))
        self.assert_code("hors_bornes", evaluate_distortion_qc,
                         report([segment(total_samples=0)]))

    def test_construction_directe_flottant_refuse(self):
        self.assert_code(
            "flottant_ambigu", DistortionSegment,
            "s", 0, 1000, "mono", -6.5, "0", "0", 0, 48000)


class TestContratFailClosed(QcTestCase):
    def test_schema_invalide(self):
        doc = report([segment()], schema="autre.v9")
        self.assert_code("schema_invalide", evaluate_distortion_qc, doc)

    def test_champ_inconnu_a_chaque_niveau(self):
        doc = report([segment()], extra=1)
        self.assert_code("champ_inconnu", evaluate_distortion_qc, doc)
        doc = report([segment()])
        doc["thresholds"]["extra"] = "1"
        self.assert_code("champ_inconnu", evaluate_distortion_qc, doc)
        doc = report([segment(extra=1)])
        self.assert_code("champ_inconnu", evaluate_distortion_qc, doc)

    def test_champ_manquant(self):
        doc = report([segment()])
        del doc["segments"][0]["thd_ratio"]
        self.assert_code("champ_manquant", evaluate_distortion_qc, doc)

    def test_correction_automatique_refusee_nommmement(self):
        for key in ("auto_correct", "declip", "correction_automatique",
                    "delete_segment"):
            doc = report([segment()])
            doc[key] = True
            self.assert_code("correction_automatique_interdite",
                             evaluate_distortion_qc, doc)
        doc = report([segment(repair=True)])
        self.assert_code("correction_automatique_interdite",
                         evaluate_distortion_qc, doc)

    def test_chemins_refuses(self):
        doc = report([segment()], asset_id="../secret.wav")
        self.assert_code("chemin_interdit", evaluate_distortion_qc, doc)
        doc = report([segment()], asset_id="https://exemple.test/a.wav")
        self.assert_code("chemin_interdit", evaluate_distortion_qc, doc)
        doc = report([segment()])
        doc["path"] = "/tmp/a.wav"
        self.assert_code("chemin_interdit", evaluate_distortion_qc, doc)
        doc = report([segment(segment_id="a/b")])
        self.assert_code("chemin_interdit", evaluate_distortion_qc, doc)

    def test_canal_ferme(self):
        doc = report([segment(channel="center")])
        self.assert_code("canal_invalide", evaluate_distortion_qc, doc)

    def test_melange_mono_stereo_refuse(self):
        doc = report([segment("a", 0, 500, "mono"),
                      segment("b", 500, 1000, "left")])
        self.assert_code("canaux_incoherents", evaluate_distortion_qc, doc)

    def test_segments_desordonnes_refuses(self):
        doc = report([segment("b", 500, 1000), segment("a", 0, 500)])
        self.assert_code("segments_desordonnes", evaluate_distortion_qc, doc)
        # Même début : right avant left est désordonné.
        doc = report([segment("d", 0, 1000, "right"),
                      segment("g", 0, 1000, "left")])
        self.assert_code("segments_desordonnes", evaluate_distortion_qc, doc)

    def test_chevauchement_meme_canal_refuse_adjacence_ok(self):
        doc = report([segment("a", 0, 600), segment("b", 500, 1000)])
        self.assert_code("chevauchement_segments", evaluate_distortion_qc, doc)
        ok = evaluate_distortion_qc(
            report([segment("a", 0, 500), segment("b", 500, 1000)]))
        self.assertEqual(ok["verdict"], "conforme")

    def test_doublons_refuses(self):
        doc = report([segment("a", 0, 500), segment("a", 500, 1000)])
        self.assert_code("segment_duplique", evaluate_distortion_qc, doc)
        doc = report([segment("a", 0, 1000), segment("b", 0, 1000)])
        self.assert_code("segment_duplique", evaluate_distortion_qc, doc)

    def test_segment_hors_duree_et_invalide(self):
        doc = report([segment(end_ms=1001)], duration_ms=1000)
        self.assert_code("segment_hors_duree", evaluate_distortion_qc, doc)
        doc = report([segment(start_ms=500, end_ms=500)])
        self.assert_code("segment_invalide", evaluate_distortion_qc, doc)

    def test_trop_de_segments(self):
        segments = [segment(f"s{i}", i, i + 1) for i in range(513)]
        doc = report(segments, duration_ms=1000)
        self.assert_code("trop_de_segments", evaluate_distortion_qc, doc)

    def test_seuils_incoherents(self):
        doc = report([segment()])
        doc["thresholds"] = thresholds(peak_warn_dbfs="-0.3",
                                       peak_fail_dbfs="-3")
        self.assert_code("seuils_incoherents", evaluate_distortion_qc, doc)
        doc = report([segment()])
        doc["thresholds"] = thresholds(thd_warn_ratio="0")
        self.assert_code("seuils_incoherents", evaluate_distortion_qc, doc)
        doc = report([segment()])
        doc["thresholds"] = thresholds(clipped_warn_fraction="1/100",
                                       clipped_fail_fraction="1/100")
        self.assert_code("seuils_incoherents", evaluate_distortion_qc, doc)

    def test_mesures_incoherentes(self):
        # Fraction déclarée != écrêtés/total exactement.
        doc = report([segment(clipped_fraction="1/100",
                              clipped_samples=960, total_samples=48000,
                              peak_dbfs="-0.1", thd_ratio="1/10")])
        self.assert_code("mesures_incoherentes", evaluate_distortion_qc, doc)
        # Écrêtés > total.
        doc = report([segment(clipped_fraction="1", clipped_samples=48001,
                              peak_dbfs="-0.1", thd_ratio="1/10")])
        self.assert_code("mesures_incoherentes", evaluate_distortion_qc, doc)
        # Écrêtage déclaré mais crête basse.
        doc = report([segment(clipped_fraction="1/50", clipped_samples=960,
                              peak_dbfs="-6", thd_ratio="1/10")])
        self.assert_code("mesures_incoherentes", evaluate_distortion_qc, doc)
        # Écrêtage déclaré mais THD nul.
        doc = report([segment(clipped_fraction="1/50", clipped_samples=960,
                              peak_dbfs="-0.1", thd_ratio="0")])
        self.assert_code("mesures_incoherentes", evaluate_distortion_qc, doc)
        # Silence au plancher mais THD non nul.
        doc = report([segment(peak_dbfs="-120", thd_ratio="1/100")])
        self.assert_code("mesures_incoherentes", evaluate_distortion_qc, doc)

    def test_canal_stereo_non_mesure_jamais_conforme(self):
        # left propre couvrant tout, right absent : pas « conforme ».
        result = evaluate_distortion_qc(
            report([segment("g", 0, 1000, "left")]))
        self.assertEqual(result["verdict"], "a_revoir")
        self.assertEqual(result["couverture_ms"], 0)
        self.assertEqual(result["couverture_union_ms"], 1000)
        self.assertEqual(result["couverture_par_canal_ms"],
                         {"left": 1000, "right": 0})
        self.assertEqual(result["avertissements"][0]["code"],
                         "couverture_partielle")

    def test_echec_visible_malgre_troncature(self):
        # 25 avertissements puis 1 échec : l'échec doit apparaître dans
        # les 20 avertissements montrés et en tête de la revue.
        segments = [
            segment(f"s{i}", i * 100, (i + 1) * 100, peak_dbfs="-2",
                    total_samples=4800)
            for i in range(25)
        ]
        segments.append(failing_segment("echec", 2500, 2600))
        segments[-1]["total_samples"] = 4800
        segments[-1]["clipped_samples"] = 96
        result = evaluate_distortion_qc(report(segments, duration_ms=2600))
        self.assertTrue(any(w["segment_id"] == "echec"
                            for w in result["avertissements"]))
        self.assertEqual(result["proposition_revue"]["segment_ids"][0],
                         "echec")

    def test_cle_correction_avec_tiret_refusee(self):
        doc = report([segment()])
        doc["auto-correct"] = True
        self.assert_code("correction_automatique_interdite",
                         evaluate_distortion_qc, doc)

    def test_echantillons_impossibles_pour_duree(self):
        doc = report([segment(end_ms=1, total_samples=10**9)],
                     duration_ms=1000)
        self.assert_code("mesures_incoherentes", evaluate_distortion_qc, doc)

    def test_fraction_directe_geante_refusee(self):
        self.assert_code(
            "rationnel_invalide", parse_rational,
            "x", Fraction(1, 10**100), Fraction(0), Fraction(1), "ratio")

    def test_sortie_json_serialisable_sans_flottant(self):
        import json
        result = evaluate_distortion_qc(copy.deepcopy(DEMO_REPORT))
        encoded = json.dumps(result, sort_keys=True)
        self.assertEqual(json.loads(encoded), result)

    def test_types_invalides(self):
        self.assert_code("type_invalide", evaluate_distortion_qc, "rapport")
        self.assert_code("type_invalide", evaluate_distortion_qc,
                         report("segments"))
        doc = report([segment()])
        doc["segments"] = {"seg-1": segment()}
        self.assert_code("type_invalide", evaluate_distortion_qc, doc)


if __name__ == "__main__":
    unittest.main()
