"""Tests du contrat QC jonction boucle — fixtures calculées à la main.

Fixture de référence (pass) : durée 15 s, fenêtre 1/2 s, confiance
19/20, seuils warn 1/10 / max 1/4.
Début : luminance 1/2, couleur (1/5, 2/5, 3/5), niveau audio 1/2,
texte complete, mouvement right vitesse 1/4.
Fin : luminance 51/100, couleur (21/100, 2/5, 59/100), niveau
49/100, texte complete, right vitesse 13/50.
Similarités : visuelle 99/100, audio 49/50, texte 1, mouvement 97/100.
Écarts exacts : visual 1/100, audio 1/50, luminance 1/100,
couleur canaux (1/100, 0, 1/100) donc color 1/100, audio_level
1/100, text 0, motion 3/100, motion_speed |1/4 - 13/50| = 1/100.
Pire écart : motion 3/100 <= warn 1/10, confiance >= 9/10 -> pass.
"""

import copy
import json
import re
import unittest

from yourcut.catalogue.loop_seam_qc_sim.contract import (
    MAX_WARNINGS,
    LoopSeamQcError,
    review_loop_seam,
)


def r(num, den=1):
    return {"num": num, "den": den}


def request(**overrides):
    req = {
        "schema": "yourcut.loop-seam-qc/1",
        "clip_id": "short-001",
        "duration_seconds": r(15),
        "seam_window_seconds": r(1, 2),
        "method": "ai_declared",
        "confidence": r(19, 20),
        "thresholds": {"warn_gap": r(1, 10), "max_gap": r(1, 4)},
        "start": {
            "luminance": r(1, 2),
            "color": {"r": r(1, 5), "g": r(2, 5), "b": r(3, 5)},
            "audio_level": r(1, 2),
            "text_state": "complete",
            "motion_direction": "right",
            "motion_speed": r(1, 4),
        },
        "end": {
            "luminance": r(51, 100),
            "color": {"r": r(21, 100), "g": r(2, 5), "b": r(59, 100)},
            "audio_level": r(49, 100),
            "text_state": "complete",
            "motion_direction": "right",
            "motion_speed": r(13, 50),
        },
        "similarities": {
            "visual": r(99, 100), "audio": r(49, 50),
            "text": r(1), "motion": r(97, 100),
        },
    }
    req.update(overrides)
    return req


class LoopSeamQcTest(unittest.TestCase):
    def assert_refused(self, req, code):
        with self.assertRaises(LoopSeamQcError) as ctx:
            review_loop_seam(req)
        self.assertEqual(ctx.exception.code, code)

    # --- verdicts calculés -------------------------------------------

    def test_reference_pass_exact_gaps(self):
        review = review_loop_seam(request())
        self.assertEqual(review["verdict"], "pass")
        self.assertEqual(review["gaps"], {
            "visual": r(1, 100), "audio": r(1, 50),
            "luminance": r(1, 100), "color": r(1, 100),
            "audio_level": r(1, 100), "text": r(0),
            "motion": r(3, 100), "motion_speed": r(1, 100),
        })
        self.assertEqual(review["color_channel_gaps"],
                         {"r": r(1, 100), "g": r(0), "b": r(1, 100)})
        self.assertEqual(review["worst_gap"], r(3, 100))
        self.assertEqual(review["worst_dimensions"], ["motion"])
        self.assertEqual(review["warnings"], [])
        self.assertFalse(review["warnings_truncated"])
        self.assertEqual(review["warnings_omitted_count"], 0)
        self.assertEqual(review["review_suggestions"],
                         ["human_visual_check_of_seam"])

    def test_review_only_never_applied_no_retention(self):
        review = review_loop_seam(request())
        self.assertIs(review["applied"], False)
        self.assertIs(review["auto_correction"], False)
        self.assertIs(review["requires_human_review"], True)
        self.assertEqual(review["retention_prediction"], "not_predicted")
        # Aucune fonction d'application/correction n'existe.
        import yourcut.catalogue.loop_seam_qc_sim.contract as contract
        for name in ("apply_loop_seam", "correct_loop_seam", "fix_loop_seam"):
            self.assertFalse(hasattr(contract, name), name)

    def test_gap_between_warn_and_max_is_review(self):
        req = request()
        req["similarities"]["visual"] = r(4, 5)   # écart 1/5 : warn < 1/5 <= max
        review = review_loop_seam(req)
        self.assertEqual(review["verdict"], "review")
        self.assertEqual(review["worst_gap"], r(1, 5))
        self.assertEqual(review["worst_dimensions"], ["visual"])
        self.assertEqual(review["warnings"], ["visual_gap_above_warn"])
        self.assertEqual(review["review_suggestions"],
                         ["inspect_first_last_frames"])

    def test_gap_above_max_is_fail_and_ties_listed(self):
        req = request()
        req["similarities"]["visual"] = r(1, 2)   # écart 1/2
        req["similarities"]["audio"] = r(1, 2)    # écart 1/2, égalité
        review = review_loop_seam(req)
        self.assertEqual(review["verdict"], "fail")
        self.assertEqual(review["worst_gap"], r(1, 2))
        self.assertEqual(review["worst_dimensions"], ["visual", "audio"])
        self.assertEqual(review["warnings"],
                         ["visual_gap_above_max", "audio_gap_above_max"])
        self.assertEqual(review["review_suggestions"],
                         ["inspect_first_last_frames", "listen_to_seam_join"])

    def test_exact_threshold_boundaries(self):
        req = request()
        req["similarities"]["visual"] = r(9, 10)  # écart = warn exactement
        self.assertEqual(review_loop_seam(req)["verdict"], "pass")
        req["similarities"]["visual"] = r(3, 4)   # écart = max exactement
        self.assertEqual(review_loop_seam(req)["verdict"], "review")

    def test_low_confidence_downgrades_pass_to_review(self):
        req = request(confidence=r(9, 10))        # seuil exact : pass
        self.assertEqual(review_loop_seam(req)["verdict"], "pass")
        req = request(confidence=r(89, 100))
        review = review_loop_seam(req)
        self.assertEqual(review["verdict"], "review")
        self.assertEqual(review["warnings"], ["low_confidence"])
        self.assertEqual(review["review_suggestions"],
                         ["confirm_declared_measures"])

    def test_categorical_warnings_force_review(self):
        req = request()
        req["end"]["text_state"] = "partial"
        req["similarities"]["text"] = r(19, 20)
        review = review_loop_seam(req)
        self.assertEqual(review["verdict"], "review")
        self.assertEqual(review["warnings"],
                         ["text_partial_at_end", "text_state_change"])
        self.assertIn("check_text_across_seam", review["review_suggestions"])

    def test_direction_change_and_mixed_force_review(self):
        req = request()
        req["end"]["motion_direction"] = "mixed"
        review = review_loop_seam(req)
        self.assertEqual(review["verdict"], "review")
        self.assertEqual(review["warnings"],
                         ["motion_mixed_at_end", "motion_direction_change"])

    def test_warnings_bounded_and_truncation_signalled(self):
        # Les 8 dimensions au-dessus de max + 2 catégoriels = 10
        # avertissements, bornés à MAX_WARNINGS, troncature signalée.
        req = request()
        req["start"].update({
            "luminance": r(0), "color": {"r": r(0), "g": r(0), "b": r(0)},
            "audio_level": r(0), "text_state": "absent",
            "motion_direction": "right", "motion_speed": r(1),
        })
        req["end"].update({
            "luminance": r(1), "color": {"r": r(1), "g": r(1), "b": r(1)},
            "audio_level": r(1), "text_state": "complete",
            "motion_direction": "left", "motion_speed": r(1, 10),
        })
        req["similarities"] = {"visual": r(0), "audio": r(0),
                               "text": r(0), "motion": r(0)}
        review = review_loop_seam(req)
        self.assertEqual(review["verdict"], "fail")
        self.assertEqual(len(review["warnings"]), MAX_WARNINGS)
        self.assertTrue(review["warnings_truncated"])
        self.assertEqual(review["warnings_omitted_count"], 2)
        # Les écarts complets restent présents malgré la troncature.
        self.assertEqual(len(review["gaps"]), 8)
        self.assertEqual(review["gaps"]["motion_speed"], r(9, 10))

    def test_claimed_verdict_optimistic_refused_pessimistic_ok(self):
        self.assertEqual(
            review_loop_seam(request(claimed_verdict="pass"))["verdict"],
            "pass")
        self.assertEqual(
            review_loop_seam(request(claimed_verdict="fail"))["verdict"],
            "pass")  # plus pessimiste : accepté, verdict calculé gardé
        req = request(claimed_verdict="pass", confidence=r(1, 2))
        self.assert_refused(req, "unsafe_claimed_verdict")
        req = request(claimed_verdict="review")
        req["similarities"]["visual"] = r(0)
        self.assert_refused(req, "unsafe_claimed_verdict")
        self.assert_refused(request(claimed_verdict="guaranteed_retention"),
                            "unknown_verdict")
        self.assert_refused(request(claimed_verdict=True), "unknown_verdict")
        self.assert_refused(request(claimed_verdict=None), "unknown_verdict")

    # --- refus : clés, chemins, correction auto, prédiction ----------

    def test_unknown_keys_paths_autocorrect_prediction_refused(self):
        for key in ("file_path", "media_path", "frames", "auto_correct",
                    "apply_fix", "retention_prediction", "guaranteed_views",
                    "predicted_retention", "path", "url"):
            req = request()
            req[key] = "x"
            self.assert_refused(req, "unknown_key")
        req = request()
        req["start"]["frame_path"] = "/tmp/a.png"
        self.assert_refused(req, "unknown_key")
        req = request()
        req["similarities"]["retention"] = r(1)
        self.assert_refused(req, "unknown_key")
        req = request()
        del req["end"]
        self.assert_refused(req, "missing_key")

    def test_clip_id_is_not_a_path(self):
        for bad in ("../etc/passwd", "a/b", "a.mp4", "", "x" * 65, 42, True):
            self.assert_refused(request(clip_id=bad), "invalid_clip_id")

    def test_closed_types(self):
        self.assert_refused(request(method="media_analysis"), "unknown_method")
        self.assert_refused(request(method=["manual"]), "unknown_method")
        req = request()
        req["start"]["text_state"] = "subtitle"
        self.assert_refused(req, "unknown_text_state")
        req = request()
        req["end"]["motion_direction"] = "diagonal"
        self.assert_refused(req, "unknown_motion_direction")
        self.assert_refused(request(schema="yourcut.loop-seam-qc/2"),
                            "unknown_schema")
        self.assert_refused([], "not_an_object")
        self.assert_refused(request(start=[]), "not_an_object")

    # --- refus : exactitude ------------------------------------------

    def test_floats_bools_strings_refused(self):
        for bad in (0.99, float("nan"), float("inf"), "99/100", True, 1):
            req = request()
            req["similarities"]["visual"] = bad
            self.assert_refused(req, "not_an_object" if not isinstance(bad, dict)
                                else "not_exact_rational")
        for bad_num in (0.99, True, "99"):
            req = request()
            req["similarities"]["visual"] = {"num": bad_num, "den": 100}
            self.assert_refused(req, "not_exact_rational")
        req = request()
        req["confidence"] = {"num": 1, "den": 0}
        self.assert_refused(req, "not_exact_rational")
        req = request()
        req["confidence"] = {"num": 1, "den": -2}
        self.assert_refused(req, "not_exact_rational")
        req = request()
        req["confidence"] = {"num": 1, "den": 10 ** 10}
        self.assert_refused(req, "rational_out_of_bounds")

    def test_measure_bounds(self):
        req = request()
        req["similarities"]["audio"] = r(101, 100)
        self.assert_refused(req, "measure_out_of_bounds")
        req = request()
        req["start"]["luminance"] = r(-1, 100)
        self.assert_refused(req, "measure_out_of_bounds")
        req = request()
        req["end"]["color"]["g"] = r(2)
        self.assert_refused(req, "measure_out_of_bounds")
        self.assert_refused(request(confidence=r(3, 2)),
                            "measure_out_of_bounds")
        self.assert_refused(request(duration_seconds=r(0)),
                            "duration_out_of_bounds")
        self.assert_refused(request(duration_seconds=r(3601)),
                            "duration_out_of_bounds")
        self.assert_refused(request(seam_window_seconds=r(0)),
                            "seam_window_out_of_bounds")

    def test_seam_window_overlap_refused_boundary_ok(self):
        # 2 × 15/2 = 15 = durée : accepté. Au-delà : chevauchement.
        review_loop_seam(request(seam_window_seconds=r(15, 2)))
        self.assert_refused(request(seam_window_seconds=r(751, 100)),
                            "seam_window_overlap")

    def test_incoherent_thresholds_refused(self):
        req = request(thresholds={"warn_gap": r(1, 2), "max_gap": r(1, 4)})
        self.assert_refused(req, "incoherent_thresholds")
        req = request(thresholds={"warn_gap": r(1, 4), "max_gap": r(1, 4)})
        review_loop_seam(req)  # égalité acceptée

    # --- refus : mesures incohérentes --------------------------------

    def test_incoherent_text(self):
        req = request()
        req["start"]["text_state"] = "absent"     # similarité texte 1 > 0
        self.assert_refused(req, "incoherent_text_similarity")
        req = request()
        req["start"]["text_state"] = "absent"
        req["end"]["text_state"] = "absent"
        req["similarities"]["text"] = r(1, 2)     # absent des deux : doit valoir 1
        self.assert_refused(req, "incoherent_text_similarity")
        req["similarities"]["text"] = r(1)
        review_loop_seam(req)

    def test_incoherent_motion(self):
        req = request()
        req["start"]["motion_direction"] = "still"   # vitesse 1/4 > 0
        self.assert_refused(req, "incoherent_motion_speed")
        req = request()
        req["start"]["motion_speed"] = r(0)          # right avec vitesse 0
        self.assert_refused(req, "incoherent_motion_speed")
        req = request()
        for side in ("start", "end"):
            req[side]["motion_direction"] = "still"
            req[side]["motion_speed"] = r(0)
        req["similarities"]["motion"] = r(97, 100)   # immobiles : doit valoir 1
        self.assert_refused(req, "incoherent_motion_similarity")
        req["similarities"]["motion"] = r(1)
        self.assertEqual(review_loop_seam(req)["verdict"], "pass")
        req = request()
        req["end"]["motion_direction"] = "left"      # opposé, similarité 97/100
        self.assert_refused(req, "incoherent_motion_similarity")
        req["similarities"]["motion"] = r(1, 2)      # borne exacte acceptée
        review_loop_seam(req)
        req = request()
        req["end"]["motion_direction"] = "still"
        req["end"]["motion_speed"] = r(0)            # immobile contre mobile
        self.assert_refused(req, "incoherent_motion_similarity")

    def test_incoherent_visual_and_audio(self):
        req = request()
        req["end"]["luminance"] = r(0)
        req["start"]["luminance"] = r(1)             # écart 1, visuelle 99/100
        self.assert_refused(req, "incoherent_visual_similarity")
        req = request()
        req["end"]["color"] = {"r": r(1), "g": r(2, 5), "b": r(3, 5)}
        req["start"]["color"]["r"] = r(0)            # canal r écart 1
        self.assert_refused(req, "incoherent_visual_similarity")
        req = request()
        req["start"]["audio_level"] = r(1)
        req["end"]["audio_level"] = r(0)             # écart 1, audio 49/50
        self.assert_refused(req, "incoherent_audio_similarity")

    # --- exactitude, idempotence, non-mutation ------------------------

    def test_unreduced_rationals_normalized_same_review_id(self):
        req = request()
        req["similarities"]["visual"] = r(198, 200)
        req["duration_seconds"] = r(30, 2)
        self.assertEqual(review_loop_seam(req), review_loop_seam(request()))

    def test_idempotent_and_no_mutation(self):
        req = request()
        snapshot = copy.deepcopy(req)
        first = review_loop_seam(req)
        second = review_loop_seam(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)
        first["warnings"].append("tampered")
        self.assertEqual(review_loop_seam(req)["warnings"], [])

    def test_no_float_in_output_json(self):
        req = request()
        req["similarities"]["visual"] = r(1, 3)
        blob = json.dumps(review_loop_seam(req))
        self.assertIsNone(re.search(r"\d\.\d", blob))

    def test_review_id_changes_with_measures(self):
        req = request()
        req["similarities"]["motion"] = r(96, 100)
        self.assertNotEqual(review_loop_seam(req)["review_id"],
                            review_loop_seam(request())["review_id"])


if __name__ == "__main__":
    unittest.main()
