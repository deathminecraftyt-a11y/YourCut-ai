"""Tests du prototype QC densité d'effets (logique pure, aucun média)."""
from __future__ import annotations

import copy
import unittest
from fractions import Fraction

from yourcut.catalogue.effect_density_qc_sim import (
    EFFECT_TYPES, EffectDensityQCError, dense_payload, evaluate,
    valid_payload,
)
from yourcut.catalogue.effect_density_qc_sim.qc import MAX_EFFECTS


def r(numerator, denominator=1):
    return {"numerator": numerator, "denominator": denominator}


class TestCalculsExacts(unittest.TestCase):
    def test_valide_dans_les_seuils(self):
        report = evaluate(valid_payload())
        self.assertEqual(report.verdict, "within_declared_limits")
        self.assertEqual(report.effect_count, 3)
        self.assertEqual(report.max_simultaneous, 2)
        self.assertEqual(report.max_intensity_sum, Fraction(3, 4))
        self.assertEqual(report.global_density, Fraction(1, 20))
        self.assertFalse(report.applied)
        self.assertFalse(report.auto_correction)
        self.assertEqual(report.violations, ())

    def test_par_type_compte_durees_part(self):
        report = evaluate(valid_payload())
        by_type = {s.type: s for s in report.per_type}
        self.assertEqual(by_type["blur"].count, 2)
        self.assertEqual(by_type["blur"].total_duration, Fraction(9))
        self.assertEqual(by_type["blur"].union_duration, Fraction(9))
        self.assertEqual(by_type["blur"].share, Fraction(3, 20))
        self.assertEqual(by_type["glow"].share, Fraction(1, 15))
        # Ordre fermé EFFECT_TYPES, types absents omis.
        self.assertEqual([s.type for s in report.per_type],
                         [t for t in EFFECT_TYPES if t in by_type])

    def test_union_chevauchement_meme_type(self):
        payload = valid_payload()
        payload["effects"] = [
            {"effect_id": "a", "type": "blur", "target_id": "clip-a",
             "start": r(0), "duration": r(10), "intensity": r(1, 2)},
            {"effect_id": "b", "type": "blur", "target_id": "clip-b",
             "start": r(5), "duration": r(10), "intensity": r(1, 2)},
        ]
        stats = evaluate(payload).per_type[0]
        self.assertEqual(stats.total_duration, Fraction(20))
        self.assertEqual(stats.union_duration, Fraction(15))
        self.assertEqual(stats.share, Fraction(1, 4))

    def test_dense_revue_requise_sans_application(self):
        report = evaluate(dense_payload())
        self.assertEqual(report.verdict, "review_required")
        self.assertEqual(report.max_simultaneous, 4)
        self.assertEqual(report.max_intensity_sum, Fraction(4))
        codes = {v.code for v in report.violations}
        self.assertIn("simultaneity_exceeded", codes)
        self.assertIn("intensity_sum_exceeded", codes)
        self.assertTrue(report.suggestions)
        as_dict = report.to_dict()
        self.assertFalse(as_dict["applied"])
        self.assertEqual(as_dict["review_proposal"]["action"],
                         "manual_review_only")
        self.assertFalse(as_dict["review_proposal"]["applied"])

    def test_pire_segment_exact(self):
        worst = evaluate(dense_payload()).worst_segment
        self.assertEqual((worst.start, worst.end),
                         (Fraction(3), Fraction(10)))
        self.assertEqual(worst.count, 4)
        self.assertEqual(worst.effect_ids,
                         ("fx-1", "fx-2", "fx-3", "fx-4"))
        self.assertFalse(worst.effect_ids_truncated)

    def test_adjacents_non_simultanes(self):
        payload = valid_payload()
        payload["effects"] = [
            {"effect_id": "a", "type": "blur", "target_id": "clip-a",
             "start": r(0), "duration": r(5), "intensity": r(1, 2)},
            {"effect_id": "b", "type": "glow", "target_id": "clip-a",
             "start": r(5), "duration": r(5), "intensity": r(1, 2)},
        ]
        self.assertEqual(evaluate(payload).max_simultaneous, 1)

    def test_densite_fenetre_borne_exclue(self):
        payload = valid_payload()  # fenêtre 10 s, semi-ouverte
        payload["effects"] = [
            {"effect_id": f"fx-{i}", "type": "grain",
             "target_id": f"clip-{i}", "start": r(start),
             "duration": r(1), "intensity": r(1, 4)}
            for i, start in enumerate((0, 5, 9, 10, 19))
        ]
        report = evaluate(payload)
        # [0,10) contient 0,5,9 ; le démarrage à 10 est exclu.
        self.assertEqual(report.max_starts_per_window, 3)
        self.assertEqual(report.densest_window_start, Fraction(0))

    def test_rationnels_fractionnaires_exacts(self):
        payload = valid_payload()
        payload["effects"][0]["start"] = r(1, 3)
        payload["effects"][0]["duration"] = r(1, 6)
        payload["effects"] = payload["effects"][:1]
        report = evaluate(payload)
        self.assertEqual(report.worst_segment.end, Fraction(1, 2))
        self.assertEqual(report.to_dict()["worst_segment"]["end"],
                         {"numerator": 1, "denominator": 2})

    def test_vide(self):
        payload = valid_payload()
        payload["effects"] = []
        report = evaluate(payload)
        self.assertEqual(report.verdict, "within_declared_limits")
        self.assertIsNone(report.worst_segment)
        self.assertIsNone(report.densest_window_start)
        self.assertEqual(report.global_density, Fraction(0))
        self.assertIn("no_effects_declared",
                      {w.code for w in report.warnings})

    def test_avertissement_pres_du_seuil(self):
        payload = dense_payload()
        payload["thresholds"]["max_simultaneous"] = 5  # 4/5 = 80 %
        payload["thresholds"]["max_intensity_sum"] = r(10)
        report = evaluate(payload)
        self.assertIn("near_declared_limit",
                      {w.code for w in report.warnings})

    def test_aucun_flottant_en_sortie(self):
        def walk(node):
            self.assertIsNot(type(node), float)
            if isinstance(node, dict):
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(evaluate(dense_payload()).to_dict())


class TestRefusNommes(unittest.TestCase):
    def assert_refused(self, payload, code):
        with self.assertRaises(EffectDensityQCError) as caught:
            evaluate(payload)
        self.assertEqual(caught.exception.code, code)

    def test_champ_inconnu(self):
        payload = valid_payload()
        payload["commentaire"] = "x"
        self.assert_refused(payload, "unknown_field")

    def test_champ_inconnu_effet(self):
        payload = valid_payload()
        payload["effects"][0]["preset"] = "doux"
        self.assert_refused(payload, "unknown_field")

    def test_champ_manquant(self):
        payload = valid_payload()
        del payload["window"]
        self.assert_refused(payload, "missing_field")

    def test_schema_inconnu(self):
        payload = valid_payload()
        payload["schema"] = "autre.v9"
        self.assert_refused(payload, "unknown_schema")

    def test_review_only_obligatoire(self):
        for bad in (False, 1, "true", None):
            payload = valid_payload()
            payload["review_only"] = bad
            self.assert_refused(payload, "review_only_required")

    def test_correction_auto_interdite(self):
        payload = valid_payload()
        payload["auto_fix"] = True
        self.assert_refused(payload, "auto_correction_forbidden")
        payload = valid_payload()
        payload["effects"][0]["delete"] = True
        self.assert_refused(payload, "auto_correction_forbidden")

    def test_chemin_interdit(self):
        payload = valid_payload()
        payload["effects"][0]["target_id"] = "/home/user/clip.mp4"
        self.assert_refused(payload, "path_forbidden")
        payload = valid_payload()
        payload["media_path"] = "clip.mp4"
        self.assert_refused(payload, "path_forbidden")
        payload = valid_payload()
        payload["effects"][0]["target_id"] = "https://exemple.test/x"
        self.assert_refused(payload, "path_forbidden")

    def test_secret_interdit(self):
        payload = valid_payload()
        payload["api_key"] = "x"
        self.assert_refused(payload, "secret_forbidden")

    def test_flottant_ambigu(self):
        for bad in (1.0, 0.5, float("nan"), float("inf")):
            payload = valid_payload()
            payload["effects"][0]["intensity"] = bad
            self.assert_refused(payload, "float_ambiguous")

    def test_booleen_deguise(self):
        payload = valid_payload()
        payload["thresholds"]["max_simultaneous"] = True
        self.assert_refused(payload, "boolean_disguised")
        payload = valid_payload()
        payload["effects"][0]["start"] = {"numerator": True,
                                         "denominator": 1}
        self.assert_refused(payload, "boolean_disguised")

    def test_chaine_numerique_refusee(self):
        payload = valid_payload()
        payload["thresholds"]["max_simultaneous"] = "3"
        self.assert_refused(payload, "invalid_integer")

    def test_rationnel_non_reduit(self):
        payload = valid_payload()
        payload["effects"][0]["intensity"] = r(2, 4)
        self.assert_refused(payload, "rational_not_reduced")

    def test_denominateur_invalide(self):
        for bad in (0, -2, 1001):
            payload = valid_payload()
            payload["window"] = r(1, bad) if bad > 0 else {
                "numerator": 1, "denominator": bad}
            with self.assertRaises(EffectDensityQCError):
                evaluate(payload)

    def test_type_inconnu(self):
        payload = valid_payload()
        payload["effects"][0]["type"] = "explosion"
        self.assert_refused(payload, "unknown_effect_type")

    def test_non_ordonne(self):
        payload = valid_payload()
        payload["effects"] = list(reversed(payload["effects"]))
        self.assert_refused(payload, "effects_unordered")

    def test_doublon_id(self):
        payload = valid_payload()
        payload["effects"][1]["effect_id"] = "fx-1"
        payload["effects"][1]["start"] = r(2)
        # Tri (start, id) respecté, doublon d'id détecté.
        self.assert_refused(payload, "duplicate_effect_id")

    def test_doublon_effet(self):
        payload = valid_payload()
        twin = copy.deepcopy(payload["effects"][0])
        twin["effect_id"] = "fx-9"
        twin["intensity"] = r(1, 4)
        payload["effects"].insert(1, twin)
        self.assert_refused(payload, "duplicate_effect")

    def test_hors_duree(self):
        payload = valid_payload()
        payload["effects"][2]["start"] = r(58)
        payload["effects"][2]["duration"] = r(5)
        self.assert_refused(payload, "effect_out_of_timeline")

    def test_debut_negatif_et_duree_nulle(self):
        payload = valid_payload()
        payload["effects"][0]["start"] = r(-1)
        self.assert_refused(payload, "effect_out_of_timeline")
        payload = valid_payload()
        payload["effects"][0]["duration"] = r(0)
        self.assert_refused(payload, "effect_duration_invalid")

    def test_intensite_hors_bornes(self):
        for bad in (r(0), r(3, 2)):
            payload = valid_payload()
            payload["effects"][0]["intensity"] = bad
            self.assert_refused(payload, "intensity_out_of_bounds")

    def test_fenetre_trop_grande(self):
        payload = valid_payload()
        payload["window"] = r(61)
        self.assert_refused(payload, "window_exceeds_timeline")

    def test_trop_d_effets(self):
        payload = valid_payload()
        payload["effects"] = [
            {"effect_id": f"fx-{i}", "type": "grain",
             "target_id": f"clip-{i}", "start": r(0),
             "duration": r(1), "intensity": r(1, 4)}
            for i in range(MAX_EFFECTS + 1)
        ]
        self.assert_refused(payload, "too_many_effects")

    def test_payload_non_objet(self):
        for bad in (None, [], "x", 42, True):
            with self.assertRaises(EffectDensityQCError):
                evaluate(bad)

    def test_grand_entier_borne(self):
        payload = valid_payload()
        payload["timeline_duration"] = r(10 ** 30)
        self.assert_refused(payload, "integer_out_of_bounds")


class TestBornesEtProprietes(unittest.TestCase):
    def test_troncature_avertissements_signalee(self):
        payload = valid_payload()
        payload["thresholds"]["max_simultaneous"] = MAX_EFFECTS
        payload["thresholds"]["max_starts_per_window"] = MAX_EFFECTS
        payload["thresholds"]["max_intensity_sum"] = r(MAX_EFFECTS)
        payload["effects"] = [
            {"effect_id": f"fx-{i:03d}", "type": "grain",
             "target_id": f"clip-{i}", "start": r(i % 50),
             "duration": r(1), "intensity": r(1)}
            for i in range(100)
        ]
        payload["effects"].sort(
            key=lambda e: (e["start"]["numerator"], e["effect_id"]))
        report = evaluate(payload)
        self.assertGreater(report.warnings_total, 32)
        self.assertEqual(len(report.warnings), 32)
        self.assertTrue(report.warnings_truncated)

    def test_troncature_ids_pire_segment(self):
        payload = valid_payload()
        payload["thresholds"]["max_simultaneous"] = MAX_EFFECTS
        payload["thresholds"]["max_starts_per_window"] = MAX_EFFECTS
        payload["thresholds"]["max_intensity_sum"] = r(MAX_EFFECTS)
        payload["effects"] = [
            {"effect_id": f"fx-{i:03d}", "type": "grain",
             "target_id": f"clip-{i}", "start": r(0),
             "duration": r(10), "intensity": r(1, 4)}
            for i in range(40)
        ]
        worst = evaluate(payload).worst_segment
        self.assertEqual(worst.effect_ids_total, 40)
        self.assertEqual(len(worst.effect_ids), 32)
        self.assertTrue(worst.effect_ids_truncated)

    def test_idempotence_et_non_mutation(self):
        payload = dense_payload()
        snapshot = copy.deepcopy(payload)
        first = evaluate(payload)
        second = evaluate(payload)
        self.assertEqual(payload, snapshot)
        self.assertEqual(first, second)
        self.assertEqual(first.to_dict(), second.to_dict())
        # Muter le dict de sortie ne contamine pas l'évaluation suivante.
        exported = first.to_dict()
        exported["violations"].append({"code": "faux"})
        self.assertEqual(evaluate(payload).to_dict(), first.to_dict())

    def test_fixtures_fraiches(self):
        self.assertIsNot(valid_payload(), valid_payload())
        self.assertEqual(valid_payload(), valid_payload())


class TestCriticLoop(unittest.TestCase):
    """Failles cherchées en passe hostile, corrigées et verrouillées."""

    def assert_refused(self, payload, code):
        with self.assertRaises(EffectDensityQCError) as caught:
            evaluate(payload)
        self.assertEqual(caught.exception.code, code)

    def test_cycle_refuse_sans_boucle_infinie(self):
        payload = valid_payload()
        payload["effects"][0]["start"] = payload  # cycle
        with self.assertRaises(EffectDensityQCError):
            evaluate(payload)

    def test_chaine_geante_bornee(self):
        payload = valid_payload()
        payload["effects"][0]["target_id"] = "x" * 100_000
        self.assert_refused(payload, "string_too_long")

    def test_sous_classes_deguisees_refusees(self):
        class FauxInt(int):
            pass

        class FausseChaine(str):
            pass

        payload = valid_payload()
        payload["thresholds"]["max_simultaneous"] = FauxInt(3)
        self.assert_refused(payload, "invalid_value_type")
        payload = valid_payload()
        payload["effects"][0]["type"] = FausseChaine("blur")
        self.assert_refused(payload, "invalid_value_type")

    def test_homoglyphe_et_controle_refuses(self):
        payload = valid_payload()
        payload["effects"][0]["type"] = "bl\u0443r"  # cyrillique déguisé
        self.assert_refused(payload, "unknown_effect_type")
        payload = valid_payload()
        payload["effects"][0]["target_id"] = "clip\x00a"
        self.assert_refused(payload, "invalid_identifier")

    def test_egalites_aux_bornes_autorisees(self):
        payload = valid_payload()
        payload["window"] = r(60)               # fenêtre == montage
        payload["effects"][2]["start"] = r(55)
        payload["effects"][2]["duration"] = r(5)  # finit exactement à 60
        payload["thresholds"]["max_simultaneous"] = 2  # égalité, pas dépassé
        report = evaluate(payload)
        self.assertNotIn("simultaneity_exceeded",
                         {v.code for v in report.violations})

    def test_violations_fenetre_et_part_de_type(self):
        payload = valid_payload()
        payload["thresholds"]["max_starts_per_window"] = 1
        payload["thresholds"]["max_type_share"] = r(1, 10)
        codes = {v.code for v in evaluate(payload).violations}
        self.assertIn("window_density_exceeded", codes)
        self.assertIn("type_share_exceeded", codes)

    def test_pire_segment_egalite_plus_tot(self):
        payload = valid_payload()
        payload["effects"] = [
            {"effect_id": "a", "type": "blur", "target_id": "clip-a",
             "start": r(0), "duration": r(5), "intensity": r(1, 2)},
            {"effect_id": "b", "type": "glow", "target_id": "clip-a",
             "start": r(0), "duration": r(5), "intensity": r(1, 2)},
            {"effect_id": "c", "type": "blur", "target_id": "clip-b",
             "start": r(30), "duration": r(5), "intensity": r(1, 2)},
            {"effect_id": "d", "type": "glow", "target_id": "clip-b",
             "start": r(30), "duration": r(5), "intensity": r(1, 2)},
        ]
        self.assertEqual(evaluate(payload).worst_segment.start, Fraction(0))

    def test_max_effets_borne_haute(self):
        payload = valid_payload()
        payload["thresholds"]["max_simultaneous"] = MAX_EFFECTS
        payload["thresholds"]["max_starts_per_window"] = MAX_EFFECTS
        payload["thresholds"]["max_intensity_sum"] = r(MAX_EFFECTS)
        payload["effects"] = [
            {"effect_id": f"fx-{i:03d}", "type": "grain",
             "target_id": f"clip-{i}", "start": r(0),
             "duration": r(10), "intensity": r(1, 4)}
            for i in range(MAX_EFFECTS)
        ]
        report = evaluate(payload)
        self.assertEqual(report.max_simultaneous, MAX_EFFECTS)
        self.assertTrue(report.worst_segment.effect_ids_truncated)


if __name__ == "__main__":
    unittest.main()
