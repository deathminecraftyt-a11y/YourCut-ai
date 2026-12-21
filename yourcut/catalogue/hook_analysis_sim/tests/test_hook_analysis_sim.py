"""Tests du prototype pur hook_analysis_sim (aucun média, aucune prédiction)."""

import copy
import json
import unittest

from yourcut.catalogue.hook_analysis_sim import HookAnalysisError, SCHEMA, analyze_hook


def event(event_id="e1", kind="sujet", channel="visuel", start=0, duration=1000, **extra):
    base = {
        "event_id": event_id,
        "kind": kind,
        "channel": channel,
        "start_ms": start,
        "duration_ms": duration,
    }
    base.update(extra)
    return base


def request(events=None, **extra):
    base = {
        "schema": SCHEMA,
        "asset_id": "short-1",
        "project_id": "projet-1",
        "window": {"start_ms": 0, "duration_ms": 5000},
        "events": events
        if events is not None
        else [
            event("e1", "question", "texte", 0, 900,
                  scores={"lisibilite": {"numerateur": 9, "denominateur": 10}}),
            event("e2", "sujet", "visuel", 900, 1100),
            event("e3", "promesse", "sonore", 2000, 1200),
            event("e4", "preuve", "mixte", 3200, 1800,
                  scores={"lisibilite": {"numerateur": 2, "denominateur": 3}}),
        ],
    }
    base.update(extra)
    return base


class HookAnalysisTests(unittest.TestCase):
    def assert_refused(self, req, code):
        with self.assertRaises(HookAnalysisError) as ctx:
            analyze_hook(req)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    # --- chemin nominal et calculs exacts ---
    def test_nominal_delays_density_coverage(self):
        result = analyze_hook(request())
        self.assertEqual(result["delays"]["premier_sujet_ms"], 900)
        self.assertEqual(result["delays"]["premiere_promesse_ms"], 2000)
        self.assertEqual(result["delays"]["premiere_preuve_ms"], 3200)
        self.assertEqual(result["delays"]["premier_texte_ms"], 0)
        # 4 événements / 5 s = 4/5 par seconde, exact.
        self.assertEqual(
            result["density_events_per_second"], {"numerateur": 4, "denominateur": 5}
        )
        self.assertEqual(result["density_events_per_second_milli"], 800)
        self.assertEqual(result["coverage"], {"numerateur": 1, "denominateur": 1})
        self.assertEqual(result["verdict"], "conforme_aux_cibles_declarees")
        self.assertFalse(result["applique"])
        self.assertTrue(result["proposition_revue_seulement"])
        self.assertTrue(result["aucune_prediction"])
        self.assertEqual(result["counts_by_kind"]["sujet"], 1)
        self.assertEqual(result["counts_by_channel"]["sonore"], 1)

    def test_score_mean_exact_rational(self):
        result = analyze_hook(request())
        # (9/10 + 2/3) / 2 = 47/60, exact, jamais flottant.
        self.assertEqual(
            result["scores"]["lisibilite"]["moyenne"],
            {"numerateur": 47, "denominateur": 60},
        )
        self.assertEqual(
            result["scores"]["lisibilite"]["minimum"],
            {"numerateur": 2, "denominateur": 3},
        )
        self.assertEqual(result["scores"]["clarte"]["declares"], 0)
        self.assertIsNone(result["scores"]["clarte"]["moyenne"])

    def test_gaps_head_internal_tail(self):
        result = analyze_hook(request(events=[
            event("e1", "sujet", "visuel", 500, 500),
            event("e2", "promesse", "sonore", 2500, 500),
        ]))
        self.assertEqual(result["gaps"]["trou_initial_ms"], 500)
        self.assertEqual(result["gaps"]["plus_grand_trou_interne_ms"], 1500)
        self.assertEqual(result["gaps"]["trou_final_ms"], 2000)
        self.assertEqual(result["gaps"]["trous_internes_apres_cible"], 1)
        self.assertEqual(result["verdict"], "a_revoir")
        codes = {w["code"] for w in result["warnings"]}
        self.assertIn("trou_interne_apres_cible", codes)
        self.assertIn("preuve_non_declaree_dans_fenetre", codes)

    def test_missing_subject_or_promise_is_insufficient_data(self):
        result = analyze_hook(request(events=[event("e1", "question", "texte", 0, 1000,
                                                     scores={"lisibilite": {"numerateur": 1, "denominateur": 1}})]))
        self.assertEqual(result["verdict"], "donnees_insuffisantes")
        self.assertIsNone(result["delays"]["premier_sujet_ms"])

    def test_priority_review_when_far_past_target(self):
        result = analyze_hook(request(events=[
            event("e1", "autre", "visuel", 0, 3400),
            event("e2", "sujet", "visuel", 3400, 100),
            event("e3", "promesse", "sonore", 3500, 100),
        ]))
        # sujet à 3400 > 2 × 1500 (cible short_standard).
        self.assertEqual(result["verdict"], "a_revoir_prioritaire")

    def test_delay_exactly_on_target_is_conforming(self):
        result = analyze_hook(request(events=[
            event("e1", "autre", "visuel", 0, 1500),
            event("e2", "sujet", "visuel", 1500, 500),
            event("e3", "promesse", "sonore", 2000, 1000),
            event("e4", "preuve", "mixte", 3000, 1000,
                  scores={"lisibilite": {"numerateur": 1, "denominateur": 2}}),
        ]))
        self.assertEqual(result["verdict"], "conforme_aux_cibles_declarees")

    def test_window_not_at_zero_warns_and_delays_relative(self):
        req = request(events=[event("e1", "sujet", "visuel", 2000, 500),
                              event("e2", "promesse", "sonore", 2500, 500)])
        req["window"] = {"start_ms": 2000, "duration_ms": 3000}
        result = analyze_hook(req)
        self.assertEqual(result["delays"]["premier_sujet_ms"], 0)
        self.assertIn("fenetre_ne_commence_pas_a_zero",
                      {w["code"] for w in result["warnings"]})

    def test_profile_and_target_override(self):
        req = request(profile="short_rapide",
                      targets={"sujet_max_ms": 1000, "promesse_max_ms": 2500,
                               "preuve_max_ms": 3500})
        result = analyze_hook(req)
        self.assertEqual(result["targets"]["sujet_max_ms"], 1000)
        self.assertEqual(result["targets"]["promesse_max_ms"], 2500)
        self.assertEqual(result["targets"]["trou_max_ms"], 600)
        self.assertEqual(result["verdict"], "conforme_aux_cibles_declarees")

    def test_adjacent_events_and_window_end_allowed(self):
        result = analyze_hook(request(events=[
            event("e1", "sujet", "visuel", 0, 2500),
            event("e2", "promesse", "sonore", 2500, 2500),
        ]))
        self.assertEqual(result["gaps"]["trou_final_ms"], 0)
        self.assertEqual(result["coverage"], {"numerateur": 1, "denominateur": 1})

    def test_weak_declared_scores_warn_and_recommend_review_only(self):
        result = analyze_hook(request(events=[
            event("e1", "sujet", "texte", 0, 1000,
                  scores={"lisibilite": {"numerateur": 1, "denominateur": 4},
                          "clarte": {"numerateur": 1, "denominateur": 3}}),
            event("e2", "promesse", "sonore", 1000, 1000),
        ]))
        codes = {w["code"] for w in result["warnings"]}
        self.assertIn("lisibilite_declaree_faible", codes)
        self.assertIn("clarte_declaree_faible", codes)
        self.assertTrue(all(r["action"] == "a_revoir" for r in result["recommendations"]))
        self.assertEqual(result["verdict"], "a_revoir")

    def test_warnings_truncation_signalled(self):
        events = [
            event(f"e{i}", "autre", "texte", i * 30, 30)  # lisibilité non déclarée ×128
            for i in range(128)
        ]
        req = request(events=events)
        req["window"] = {"start_ms": 0, "duration_ms": 5000}
        result = analyze_hook(req)
        self.assertTrue(result["warnings_truncated"])
        self.assertEqual(len(result["warnings"]), 64)
        self.assertGreater(result["warnings_total"], 64)

    def test_idempotent_and_non_mutating(self):
        req = request()
        snapshot = copy.deepcopy(req)
        first = analyze_hook(req)
        second = analyze_hook(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)
        json.dumps(first, sort_keys=True)  # sortie JSON-sérialisable

    def test_label_never_echoed_in_output(self):
        secret = "libelle-prive-xyz"
        result = analyze_hook(request(events=[
            event("e1", "sujet", "visuel", 0, 1000, label=secret),
            event("e2", "promesse", "sonore", 1000, 1000),
        ]))
        self.assertNotIn(secret, json.dumps(result))

    # --- refus fail-closed ---
    def test_unknown_and_missing_fields(self):
        self.assert_refused(request(extra_field=1), "champ_inconnu")
        req = request()
        del req["events"]
        self.assert_refused(req, "champ_manquant")
        req = request(events=[event()])
        req["events"][0]["surprise"] = 1
        self.assert_refused(req, "champ_inconnu")

    def test_forbidden_and_prediction_keys_any_depth(self):
        self.assert_refused(request(path="/tmp/x.mp4"), "champ_interdit")
        req = request()
        req["events"][0]["url"] = "https://example.invalid"
        self.assert_refused(req, "champ_interdit")
        self.assert_refused(request(retention_garantie=90), "prediction_interdite")
        req = request()
        req["events"][0]["scores"] = {"score_viral": 1}
        self.assert_refused(req, "prediction_interdite")
        self.assert_refused(request(auto_apply=True), "champ_interdit")

    def test_bool_float_and_string_numbers_refused(self):
        req = request()
        req["events"][0]["start_ms"] = True
        self.assert_refused(req, "booleen_deguise")
        req = request()
        req["events"][0]["duration_ms"] = 900.0
        self.assert_refused(req, "flottant_interdit")
        req = request()
        req["window"]["duration_ms"] = "5000"
        self.assert_refused(req, "type_invalide")
        req = request(events=[event("e1", "sujet", "texte", 0, 1000,
                                     scores={"lisibilite": {"numerateur": True,
                                                            "denominateur": 2}})])
        self.assert_refused(req, "booleen_deguise")

    def test_schema_profile_kind_channel_closed(self):
        self.assert_refused(request(schema="autre"), "schema_invalide")
        self.assert_refused(request(profile="viral"), "profil_inconnu")
        self.assert_refused(request(events=[event(kind="accroche")]),
                            "type_evenement_inconnu")
        self.assert_refused(request(events=[event(channel="odeur")]), "canal_inconnu")

    def test_window_bounds(self):
        req = request()
        req["window"] = {"start_ms": 0, "duration_ms": 100}
        self.assert_refused(req, "entier_hors_bornes")
        req = request()
        req["window"] = {"start_ms": -1, "duration_ms": 5000}
        self.assert_refused(req, "entier_hors_bornes")
        req = request()
        req["window"] = {"start_ms": 0, "duration_ms": 60000}
        self.assert_refused(req, "entier_hors_bornes")

    def test_empty_and_too_many_events(self):
        self.assert_refused(request(events=[]), "evenements_vides")
        many = [event(f"e{i}", "autre", "visuel", i * 10, 10) for i in range(129)]
        self.assert_refused(request(events=many), "trop_evenements")

    def test_out_of_window_overlap_unordered_duplicate(self):
        self.assert_refused(
            request(events=[event("e1", "sujet", "visuel", 4500, 1000)]),
            "evenement_hors_fenetre",
        )
        self.assert_refused(
            request(events=[event("e1", "sujet", "visuel", 0, 1000),
                            event("e2", "promesse", "texte", 500, 1000,
                                  scores={"lisibilite": {"numerateur": 1, "denominateur": 1}})]),
            "chevauchement",
        )
        self.assert_refused(
            request(events=[event("e1", "sujet", "visuel", 2000, 500),
                            event("e2", "promesse", "sonore", 0, 500)]),
            "evenements_non_ordonnes",
        )
        self.assert_refused(
            request(events=[event("e1", "sujet", "visuel", 0, 500),
                            event("e1", "promesse", "sonore", 500, 500)]),
            "doublon_identifiant",
        )

    def test_zero_duration_refused(self):
        self.assert_refused(request(events=[event(duration=0)]), "entier_hors_bornes")

    def test_score_bounds_and_coherence(self):
        def with_score(score, channel="texte"):
            return request(events=[event("e1", "sujet", channel, 0, 1000,
                                         scores={"lisibilite": score})])

        self.assert_refused(with_score({"numerateur": 3, "denominateur": 2}),
                            "score_invalide")
        self.assert_refused(with_score({"numerateur": 1, "denominateur": 0}),
                            "entier_hors_bornes")
        self.assert_refused(with_score({"numerateur": 1, "denominateur": 1001}),
                            "entier_hors_bornes")
        self.assert_refused(with_score(0.9), "score_invalide")
        self.assert_refused(
            with_score({"numerateur": 1, "denominateur": 2}, channel="sonore"),
            "score_incoherent",
        )
        self.assert_refused(
            request(events=[event("e1", "sujet", "texte", 0, 1000,
                                  scores={"beaute": {"numerateur": 1, "denominateur": 2}})]),
            "champ_inconnu",
        )

    def test_label_bounds_path_control_and_no_echo_in_error(self):
        secret = "x" * 200
        exc = self.assert_refused(
            request(events=[event(label=secret)]), "texte_trop_long"
        )
        self.assertNotIn(secret, str(exc))
        self.assert_refused(request(events=[event(label="/home/user/video.mp4")]),
                            "chemin_interdit")
        self.assert_refused(request(events=[event(label="a\nb")]), "texte_invalide")
        self.assert_refused(request(events=[event(label="a\u200bb")]), "texte_invalide")

    def test_identifier_path_like_refused(self):
        self.assert_refused(request(asset_id="../video"), "identifiant_invalide")
        self.assert_refused(request(project_id=""), "identifiant_invalide")
        self.assert_refused(request(asset_id="a" * 65), "identifiant_invalide")

    def test_targets_invalid(self):
        self.assert_refused(request(targets={"sujet_max_ms": 9000}), "cibles_invalides")
        self.assert_refused(request(targets={}), "cibles_invalides")
        self.assert_refused(request(targets={"vues_max": 10}), "champ_inconnu")
        self.assert_refused(request(targets={"sujet_max_ms": -5}), "entier_hors_bornes")

    def test_non_dict_and_tuple_events_refused(self):
        self.assert_refused([], "type_invalide")
        self.assert_refused(request(events=(event(),)), "type_invalide")

    def test_recommendations_truncation_signalled(self):
        events = [
            event(f"e{i}", "autre", "visuel", i * 30, 30,
                  scores={"clarte": {"numerateur": 1, "denominateur": 4}})
            for i in range(128)
        ]
        result = analyze_hook(request(events=events))
        self.assertTrue(result["recommendations_truncated"])
        self.assertEqual(len(result["recommendations"]), 64)
        self.assertGreater(result["recommendations_total"], 64)

    def test_huge_nested_input_refused_without_echo(self):
        nested = current = {}
        for _ in range(5000):
            current["a"] = {}
            current = current["a"]
        # Profondeur bornée : refus nommé, jamais RecursionError.
        self.assert_refused(request(extra=nested), "entree_trop_grande")


if __name__ == "__main__":
    unittest.main()
