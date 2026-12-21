"""Tests du contrat QC dynamique loudness (unittest, compatibles pytest)."""

import copy
import unittest
from fractions import Fraction

from .contract import (
    SCHEMA,
    LoudnessDynamicsContractError,
    assert_review_honest,
    build_review,
)


def seg(seg_id, start, end, lufs="-16", peak="-3", kind="mesure"):
    if kind == "silence":
        lufs = peak = None
    return {"id": seg_id, "start_ms": start, "end_ms": end, "kind": kind,
            "short_term_lufs": lufs, "true_peak_dbtp": peak}


def request(segments, duration_ms=12000, **target_over):
    target = {"target_lufs": "-16", "tolerance_lu": "2",
              "max_adjacent_jump_lu": "6", "max_true_peak_dbtp": "-1"}
    target.update(target_over)
    return {"schema": SCHEMA, "duration_ms": duration_ms,
            "target": target, "segments": segments}


def conforme_request():
    return request([
        seg("a", 0, 4000, "-17"),
        seg("b", 4000, 8000, "-15"),
        seg("c", 8000, 12000, "-16"),
    ])


class VerdictsTest(unittest.TestCase):
    def test_conforme(self):
        report = build_review(conforme_request())
        self.assertEqual(report["verdict"], "conforme")
        self.assertIs(report["proposition"]["appliquee"], False)
        self.assertEqual(report["proposition"]["actions_proposees"], [])
        assert_review_honest(report)

    def test_hors_plage_non_conforme_et_proposition(self):
        report = build_review(request([
            seg("a", 0, 6000, "-16"), seg("b", 6000, 12000, "-10"),
        ]))
        self.assertEqual(report["verdict"], "non_conforme")
        self.assertEqual(report["hors_plage"]["duree_ms"], 6000)
        self.assertEqual(report["hors_plage"]["ratio_duree_mesuree"], "1/2")
        self.assertEqual(report["hors_plage"]["segment_ids"], ["b"])
        codes = [a["code"] for a in report["proposition"]["actions_proposees"]]
        self.assertIn("relire_segment_hors_plage", codes)
        assert_review_honest(report)

    def test_bornes_plage_incluses(self):
        report = build_review(request([
            seg("a", 0, 6000, "-18"), seg("b", 6000, 12000, "-14"),
        ], max_adjacent_jump_lu="4"))
        self.assertEqual(report["verdict"], "conforme")

    def test_saut_raccord_exact_au_seuil_conforme_au_dela_non(self):
        ok = build_review(request([
            seg("a", 0, 6000, "-19"), seg("b", 6000, 12000, "-13"),
        ], tolerance_lu="3"))
        self.assertEqual(ok["pire_saut_raccord"]["saut_absolu_lu"], "6")
        self.assertEqual(ok["verdict"], "conforme")
        ko = build_review(request([
            seg("a", 0, 6000, "-19"), seg("b", 6000, 12000, "-12.999"),
        ], tolerance_lu="4"))
        self.assertEqual(ko["verdict"], "non_conforme")
        self.assertEqual(ko["pire_saut_raccord"]["saut_absolu_lu"], "6001/1000")

    def test_crete_au_dessus_plafond(self):
        report = build_review(request([seg("a", 0, 12000, "-16", "-0.5")]))
        self.assertEqual(report["verdict"], "non_conforme")
        crit = {c["critere"]: c["statut"] for c in report["criteres"]}
        self.assertEqual(crit["crete_max"], "non_conforme")

    def test_silence_seul_non_mesure_jamais_conforme(self):
        report = build_review(request([seg("s", 0, 12000, kind="silence")]))
        self.assertEqual(report["verdict"], "non_mesure")
        self.assertIsNone(report["statistiques"])
        assert_review_honest(report)

    def test_couverture_partielle_sans_echec(self):
        report = build_review(request([seg("a", 0, 6000, "-16")]))
        self.assertEqual(report["verdict"], "partiellement_mesure")
        self.assertEqual(report["couverture"]["non_couvert_ms"], 6000)
        self.assertEqual(report["couverture"]["ratio_couvert"], "1/2")

    def test_echec_prouve_domine_couverture_partielle(self):
        report = build_review(request([seg("a", 0, 6000, "-8")]))
        self.assertEqual(report["verdict"], "non_conforme")

    def test_silence_entre_mesures_pas_un_raccord(self):
        report = build_review(request([
            seg("a", 0, 4000, "-20"),
            seg("s", 4000, 6000, kind="silence"),
            seg("b", 6000, 12000, "-12"),
        ], tolerance_lu="4"))
        self.assertIsNone(report["pire_saut_raccord"])
        crit = {c["critere"]: c["statut"] for c in report["criteres"]}
        self.assertEqual(crit["sauts_raccords"], "non_evalue")
        self.assertEqual(report["verdict"], "conforme")
        self.assertEqual(report["couverture"]["silence_declare_ms"], 2000)

    def test_ecart_non_contigu_rapporte_pas_juge(self):
        report = build_review(request([
            seg("a", 0, 4000, "-20"), seg("b", 8000, 12000, "-12"),
        ], tolerance_lu="4"))
        self.assertIsNone(report["pire_saut_raccord"])
        codes = [w["code"] for w in report["avertissements"]]
        self.assertIn("ecart_mesure_non_contigu_pas_un_raccord", codes)
        self.assertEqual(report["transitions"][0]["delta_lu"], "8")
        self.assertEqual(report["verdict"], "partiellement_mesure")


class CalculsExactsTest(unittest.TestCase):
    def test_mediane_moyenne_ponderees_exactes(self):
        # Durées 2000/6000/4000, LUFS -20/-16/-10 : moitié mesurée = 6000,
        # cumul trié : 2000 puis 8000 -> médiane -16.
        # Moyenne pondérée : (-40000-96000-40000)/12000 = -44/3.
        report = build_review(request([
            seg("a", 0, 2000, "-20"), seg("b", 2000, 8000, "-16"),
            seg("c", 8000, 12000, "-10"),
        ], tolerance_lu="10", max_adjacent_jump_lu="10"))
        stats = report["statistiques"]
        self.assertEqual(stats["lufs_min"], "-20")
        self.assertEqual(stats["lufs_max"], "-10")
        self.assertEqual(stats["lufs_mediane_ponderee_duree"], "-16")
        self.assertEqual(
            stats["lufs_moyenne_arithmetique_ponderee_duree_pas_un_integre"],
            "-44/3")
        self.assertEqual(stats["etendue_lu"], "10")

    def test_rationnels_fraction_et_fraction_python(self):
        report = build_review(request([
            seg("a", 0, 6000, "-35/2"), seg("b", 6000, 12000, Fraction(-31, 2)),
        ]))
        self.assertEqual(report["statistiques"]["lufs_min"], "-35/2")
        self.assertEqual(report["transitions"][0]["delta_lu"], "2")

    def test_idempotence_et_non_mutation(self):
        req = conforme_request()
        snapshot = copy.deepcopy(req)
        first, second = build_review(req), build_review(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)

    def test_troncatures_signalees(self):
        segments = [seg(f"s{i}", i * 100, (i + 1) * 100, "-30")
                    for i in range(150)]
        report = build_review(request(segments, duration_ms=15000))
        self.assertEqual(report["transitions_total"], 149)
        self.assertTrue(report["transitions_tronquees"])
        self.assertEqual(len(report["transitions"]), 100)
        self.assertEqual(report["hors_plage"]["total_segments"], 150)
        self.assertTrue(report["hors_plage"]["tronque"])
        self.assertEqual(len(report["hors_plage"]["segment_ids"]), 50)
        self.assertTrue(report["proposition"]["actions_tronquees"])


class RefusTest(unittest.TestCase):
    def assert_refused(self, req, code):
        with self.assertRaises(LoudnessDynamicsContractError) as ctx:
            build_review(req)
        self.assertEqual(ctx.exception.code, code)

    def test_champ_inconnu(self):
        req = conforme_request()
        req["commentaire"] = "x"
        self.assert_refused(req, "champ_inconnu")

    def test_champ_inconnu_segment(self):
        req = conforme_request()
        req["segments"][0]["label"] = "x"
        self.assert_refused(req, "champ_inconnu")

    def test_chemin_interdit_cle_et_valeur(self):
        req = conforme_request()
        req["output_path"] = "sortie.wav"
        self.assert_refused(req, "chemin_interdit")
        req = conforme_request()
        req["segments"][0]["id"] = "../a"
        self.assert_refused(req, "chemin_interdit")

    def test_correction_automatique_interdite(self):
        for key in ("normalize", "gain_db", "apply", "loudnorm"):
            req = conforme_request()
            req["target"][key] = True
            self.assert_refused(req, "correction_automatique_interdite")

    def test_booleens_deguises(self):
        req = conforme_request()
        req["duration_ms"] = True
        self.assert_refused(req, "booleen_deguise")
        req = conforme_request()
        req["segments"][0]["short_term_lufs"] = True
        self.assert_refused(req, "booleen_deguise")
        req = conforme_request()
        req["segments"][0]["start_ms"] = False
        self.assert_refused(req, "booleen_deguise")

    def test_flottants_ambigus(self):
        req = conforme_request()
        req["segments"][0]["short_term_lufs"] = -17.0
        self.assert_refused(req, "flottant_ambigu")
        req = conforme_request()
        req["target"]["tolerance_lu"] = 2.0
        self.assert_refused(req, "flottant_ambigu")

    def test_rationnels_invalides(self):
        for bad in ("-16,5", "1e1", " -16", "+3", "-16.1234", "1/0", "abc"):
            req = conforme_request()
            req["segments"][0]["short_term_lufs"] = bad
            self.assert_refused(req, "rationnel_invalide")

    def test_chevauchement_ordre_duplique_hors_duree(self):
        self.assert_refused(request([
            seg("a", 0, 6000), seg("b", 5000, 12000)]),
            "segments_chevauchants")
        self.assert_refused(request([
            seg("a", 6000, 12000), seg("b", 0, 6000)]),
            "segments_non_ordonnes")
        self.assert_refused(request([
            seg("a", 0, 6000), seg("a", 6000, 12000)]),
            "segment_duplique")
        self.assert_refused(request([seg("a", 0, 12001)]),
                            "segment_hors_duree")
        self.assert_refused(request([seg("a", -1, 6000)]),
                            "segment_hors_duree")

    def test_mesures_incoherentes(self):
        req = conforme_request()
        req["segments"][0]["end_ms"] = 0
        self.assert_refused(req, "mesure_incoherente")
        # Silence avec valeurs numériques.
        bad = seg("s", 0, 12000, kind="silence")
        bad["short_term_lufs"] = "-60"
        self.assert_refused(request([bad]), "mesure_incoherente")
        # Mesure sans valeur : silence non déclaré.
        bad = seg("a", 0, 12000)
        bad["short_term_lufs"] = None
        self.assert_refused(request([bad]), "mesure_absente_non_declaree")
        # Crête très inférieure au LUFS du même segment.
        self.assert_refused(request([seg("a", 0, 12000, "-10", "-30")]),
                            "mesure_incoherente")

    def test_bornes(self):
        self.assert_refused(request([seg("a", 0, 12000, "-81")]),
                            "valeur_hors_bornes")
        self.assert_refused(request([seg("a", 0, 12000, "-16", "13")]),
                            "valeur_hors_bornes")
        self.assert_refused(
            request([seg("a", 0, 12000)], tolerance_lu="-1"),
            "valeur_hors_bornes")
        self.assert_refused(request([], duration_ms=12000), "segments_vides")
        many = [seg(f"s{i}", i, i + 1) for i in range(513)]
        self.assert_refused(request(many, duration_ms=1000),
                            "trop_de_segments")

    def test_schema_et_types(self):
        req = conforme_request()
        req["schema"] = "autre"
        self.assert_refused(req, "schema_invalide")
        self.assert_refused([], "type_invalide")
        req = conforme_request()
        req["segments"] = tuple(req["segments"])
        self.assert_refused(req, "type_invalide")


class CriticLoopTest(unittest.TestCase):
    def test_egalite_min_max_segment_le_plus_tot(self):
        report = build_review(request([
            seg("premier", 0, 6000, "-14"), seg("second", 6000, 12000, "-14"),
        ]))
        self.assertEqual(report["statistiques"]["lufs_max_segment"], "premier")
        self.assertEqual(report["statistiques"]["lufs_min_segment"], "premier")

    def test_structure_profonde_refusee_nommement(self):
        deep, cursor = {}, None
        cursor = deep
        for _ in range(200):
            cursor["a"] = {}
            cursor = cursor["a"]
        with self.assertRaises(LoudnessDynamicsContractError) as ctx:
            build_review(deep)
        self.assertEqual(ctx.exception.code, "structure_trop_grande")

    def test_rapport_un_seul_critere_refuse(self):
        fake = {"schema": SCHEMA, "verdict": "conforme",
                "criteres": [{"critere": "x", "statut": "conforme"}],
                "statistiques": {},
                "proposition": {"type": "revue_humaine_seulement",
                                "appliquee": False}}
        with self.assertRaises(LoudnessDynamicsContractError) as ctx:
            assert_review_honest(fake)
        self.assertEqual(ctx.exception.code, "rapport_invalide")


class RapportForgeTest(unittest.TestCase):
    def test_conforme_forge_refuse(self):
        report = build_review(request([
            seg("a", 0, 6000, "-16"), seg("b", 6000, 12000, "-10")]))
        report["verdict"] = "conforme"
        with self.assertRaises(LoudnessDynamicsContractError) as ctx:
            assert_review_honest(report)
        self.assertEqual(ctx.exception.code, "verdict_forge")

    def test_proposition_appliquee_refusee(self):
        report = build_review(conforme_request())
        report["proposition"]["appliquee"] = True
        with self.assertRaises(LoudnessDynamicsContractError):
            assert_review_honest(report)

    def test_non_mesure_forge_refuse(self):
        report = build_review(conforme_request())
        report["verdict"] = "non_mesure"
        with self.assertRaises(LoudnessDynamicsContractError) as ctx:
            assert_review_honest(report)
        self.assertEqual(ctx.exception.code, "verdict_forge")


if __name__ == "__main__":
    unittest.main()
