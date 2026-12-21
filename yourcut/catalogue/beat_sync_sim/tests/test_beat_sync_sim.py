"""Tests du contrat beat-sync simulé — fixtures calculées à la main.

Grille de référence : 120 BPM (période 1/2 s), premier beat à 1/4 s,
4 beats par mesure, timeline 8 s. Beats : 1/4, 3/4, 5/4, 7/4, 9/4…
(16 beats, dernier 31/4, downbeats aux indices 0, 4, 8, 12).
Coupes : a 7/25 -> 1/4 (déplacement -3/100, downbeat), b 13/10 ->
5/4 (-1/20), c 9/4 exact (downbeat mesure 1), d 31/10 next -> 13/4
(+3/20), e 39/10 previous -> 15/4 (-3/20).
"""

import copy
import json
import re
import unittest

from yourcut.catalogue.beat_sync_sim.contract import (
    PLAN_SCHEMA,
    UNDO_PLAN_SCHEMA,
    BeatSyncError,
    apply_beat_sync,
    propose_beat_sync,
    undo_beat_sync,
)


def r(num, den=1):
    return {"num": num, "den": den}


def request(**overrides):
    req = {
        "schema": "yourcut.beat-sync/1",
        "timeline_duration_seconds": r(8),
        "grid": {
            "bpm": r(120),
            "first_beat_seconds": r(1, 4),
            "beats_per_bar": 4,
            "confidence": r(19, 20),
            "method": "manual",
        },
        "snap_tolerance_seconds": r(1, 5),
        "min_cut_spacing_seconds": r(2, 5),
        "cuts": [
            {"cut_id": "a", "at_seconds": r(7, 25), "mode": "nearest"},
            {"cut_id": "b", "at_seconds": r(13, 10), "mode": "nearest"},
            {"cut_id": "c", "at_seconds": r(9, 4), "mode": "exact"},
            {"cut_id": "d", "at_seconds": r(31, 10), "mode": "next"},
            {"cut_id": "e", "at_seconds": r(39, 10), "mode": "previous"},
        ],
    }
    req.update(overrides)
    return req


def plan_for(proposal, **overrides):
    plan = {
        "schema": PLAN_SCHEMA,
        "proposal_id": proposal["proposal_id"],
        "decision": "approved",
        "approver": "Nlox",
        "approved_cuts": {
            cut["cut_id"]: cut["snapped_seconds"]
            for cut in proposal["preview"]["cuts"]
        },
    }
    plan.update(overrides)
    return plan


def undo_plan_for(applied, **overrides):
    plan = {
        "schema": UNDO_PLAN_SCHEMA,
        "proposal_id": applied["proposal_id"],
        "undo_id": applied["undo"]["undo_id"],
        "decision": "undo",
        "approver": "Nlox",
    }
    plan.update(overrides)
    return plan


class ProposeTests(unittest.TestCase):
    def assertCode(self, code, req):
        with self.assertRaises(BeatSyncError) as ctx:
            propose_beat_sync(req)
        self.assertEqual(ctx.exception.code, code)

    def test_preview_exact_values(self):
        prop = propose_beat_sync(request())
        self.assertFalse(prop["applied"])
        self.assertTrue(prop["requires_approved_plan"])
        self.assertEqual(prop["verdict"], "safe")
        self.assertEqual(prop["uncertainty_reasons"], [])
        grid = prop["grid"]
        self.assertEqual(grid["period_seconds"], r(1, 2))
        self.assertEqual(grid["beat_count"], 16)
        self.assertEqual(grid["last_beat_seconds"], r(31, 4))
        self.assertEqual(grid["downbeat_count"], 4)
        cuts = {c["cut_id"]: c for c in prop["preview"]["cuts"]}
        self.assertEqual(cuts["a"]["snapped_seconds"], r(1, 4))
        self.assertEqual(cuts["a"]["shift_seconds"], r(-3, 100))
        self.assertTrue(cuts["a"]["is_downbeat"])
        self.assertEqual((cuts["a"]["beat_index"], cuts["a"]["bar_index"]), (0, 0))
        self.assertEqual(cuts["b"]["snapped_seconds"], r(5, 4))
        self.assertEqual(cuts["b"]["shift_seconds"], r(-1, 20))
        self.assertEqual((cuts["b"]["beat_index"], cuts["b"]["beat_in_bar"]), (2, 2))
        self.assertEqual(cuts["c"]["shift_seconds"], r(0))
        self.assertTrue(cuts["c"]["is_downbeat"])
        self.assertEqual(cuts["c"]["bar_index"], 1)
        self.assertEqual(cuts["d"]["snapped_seconds"], r(13, 4))
        self.assertEqual(cuts["d"]["shift_seconds"], r(3, 20))
        self.assertEqual(cuts["e"]["snapped_seconds"], r(15, 4))
        self.assertEqual(cuts["e"]["shift_seconds"], r(-3, 20))
        summary = prop["preview"]["summary"]
        self.assertEqual(summary["cut_count"], 5)
        self.assertEqual(summary["moved_count"], 4)
        self.assertEqual(summary["downbeat_cut_count"], 2)
        self.assertEqual(summary["max_abs_shift_seconds"], r(3, 20))

    def test_undo_operations_reverse_order(self):
        prop = propose_beat_sync(request())
        ops = prop["undo_operations"]
        self.assertEqual([op["cut_id"] for op in ops],
                         ["e", "d", "c", "b", "a"])
        self.assertEqual(ops[0]["from_seconds"], r(15, 4))
        self.assertEqual(ops[0]["to_seconds"], r(39, 10))
        self.assertEqual(ops[-1]["from_seconds"], r(1, 4))
        self.assertEqual(ops[-1]["to_seconds"], r(7, 25))

    def test_period_exact_rational_90_bpm(self):
        req = request()
        req["grid"]["bpm"] = r(90)
        req["grid"]["first_beat_seconds"] = r(0)
        req["snap_tolerance_seconds"] = r(1, 3)
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(3, 5), "mode": "nearest"}]
        prop = propose_beat_sync(req)
        self.assertEqual(prop["grid"]["period_seconds"], r(2, 3))
        cut = prop["preview"]["cuts"][0]
        self.assertEqual(cut["snapped_seconds"], r(2, 3))
        self.assertEqual(cut["shift_seconds"], r(1, 15))

    def test_no_float_in_output_and_deterministic_id(self):
        prop = propose_beat_sync(request())
        blob = json.dumps(prop, sort_keys=True)
        self.assertIsNone(re.search(r"\d+\.\d+", blob))
        self.assertEqual(prop["proposal_id"],
                         propose_beat_sync(request())["proposal_id"])
        # Entrées non réduites normalisées : même proposition.
        req = request()
        req["grid"]["bpm"] = r(240, 2)
        req["cuts"][0]["at_seconds"] = r(14, 50)
        self.assertEqual(propose_beat_sync(req)["proposal_id"],
                         prop["proposal_id"])

    def test_request_not_mutated(self):
        req = request()
        snapshot = copy.deepcopy(req)
        propose_beat_sync(req)
        self.assertEqual(req, snapshot)

    def test_confidence_threshold_exact(self):
        req = request()
        req["grid"]["confidence"] = r(9, 10)
        self.assertEqual(propose_beat_sync(req)["verdict"], "safe")
        req["grid"]["confidence"] = r(89, 100)
        prop = propose_beat_sync(req)
        self.assertEqual(prop["verdict"], "uncertain")
        self.assertEqual(prop["uncertainty_reasons"], ["low_confidence"])

    def test_claimed_safe_below_threshold_refused(self):
        req = request(claimed_verdict="safe")
        req["grid"]["confidence"] = r(1, 2)
        self.assertCode("unsafe_claimed_safe", req)
        # Sous-estimer est sûr : revendiquer uncertain est accepté.
        req = request(claimed_verdict="uncertain")
        self.assertEqual(propose_beat_sync(req)["verdict"], "safe")
        self.assertCode("unknown_verdict", request(claimed_verdict="sur"))
        self.assertCode("unknown_verdict", request(claimed_verdict=True))

    def test_no_audio_analysis_surface(self):
        # Aucune analyse audio réelle : ni clé d'entrée audio, ni
        # méthode de mesure revendiquée.
        self.assertCode("unknown_key", request(audio_path="/tmp/x.wav"))
        self.assertCode("unknown_key", request(waveform=[0, 1]))
        req = request()
        req["grid"]["method"] = "audio_analysis"
        self.assertCode("unknown_method", req)
        req["grid"]["method"] = "waveform"
        self.assertCode("unknown_method", req)
        req["grid"]["method"] = ["manual"]
        self.assertCode("unknown_method", req)
        for method in ("manual", "metadata", "ai_declared"):
            req["grid"]["method"] = method
            self.assertEqual(propose_beat_sync(req)["grid"]["method"], method)

    def test_rational_refusals(self):
        for bad in (0.28, float("nan"), float("inf"), True, "7/25", 7):
            req = request()
            req["cuts"][0]["at_seconds"] = bad
            self.assertCode("not_an_object", req)
        for bad in ({"num": 1.5, "den": 2}, {"num": True, "den": 2},
                    {"num": 1, "den": 0}, {"num": 1, "den": -2},
                    {"num": 1, "den": 10 ** 10}, {"num": 10 ** 19, "den": 1}):
            req = request()
            req["cuts"][0]["at_seconds"] = bad
            with self.assertRaises(BeatSyncError):
                propose_beat_sync(req)
        req = request()
        req["grid"]["bpm"] = 120.0
        self.assertCode("not_an_object", req)

    def test_grid_bounds(self):
        for bpm, code in ((r(19), "bpm_out_of_bounds"),
                          (r(301), "bpm_out_of_bounds")):
            req = request()
            req["grid"]["bpm"] = bpm
            self.assertCode(code, req)
        # Bornes BPM incluses acceptées (grille et coupes adaptées).
        req = request()
        req["grid"]["bpm"] = r(20)          # période 3 s
        req["grid"]["first_beat_seconds"] = r(0)
        req["snap_tolerance_seconds"] = r(1)
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(29, 10), "mode": "next"}]
        self.assertEqual(propose_beat_sync(req)["preview"]["cuts"][0]
                         ["snapped_seconds"], r(3))
        for first in (r(1, 2), r(-1, 4), r(3, 4)):
            req = request()
            req["grid"]["first_beat_seconds"] = first
            self.assertCode("first_beat_out_of_bounds", req)
        for bpb in (0, 13, True, 4.0, "4"):
            req = request()
            req["grid"]["beats_per_bar"] = bpb
            self.assertCode("beats_per_bar_out_of_bounds", req)
        for conf in (r(-1, 10), r(11, 10)):
            req = request()
            req["grid"]["confidence"] = conf
            self.assertCode("confidence_out_of_bounds", req)

    def test_tolerance_and_spacing_bounds(self):
        # Tolérance = demi-période acceptée, au-delà refusée.
        req = request(snap_tolerance_seconds=r(1, 4))
        propose_beat_sync(req)
        self.assertCode("tolerance_out_of_bounds",
                        request(snap_tolerance_seconds=r(13, 50)))
        self.assertCode("tolerance_out_of_bounds",
                        request(snap_tolerance_seconds=r(0)))
        self.assertCode("min_spacing_out_of_bounds",
                        request(min_cut_spacing_seconds=r(0)))
        self.assertCode("duration_out_of_bounds",
                        request(timeline_duration_seconds=r(0)))
        self.assertCode("duration_out_of_bounds",
                        request(timeline_duration_seconds=r(86401)))

    def test_cut_bounds_and_order(self):
        self.assertCode("cut_count_out_of_bounds", request(cuts=[]))
        many = [{"cut_id": f"c{i}", "at_seconds": r(i + 1, 1000),
                 "mode": "nearest"} for i in range(513)]
        self.assertCode("cut_count_out_of_bounds",
                        request(cuts=many, timeline_duration_seconds=r(8)))
        for at in (r(0), r(8), r(-1), r(9)):
            req = request()
            req["cuts"] = [{"cut_id": "a", "at_seconds": at, "mode": "nearest"}]
            self.assertCode("cut_out_of_bounds", req)
        req = request()
        req["cuts"][1]["cut_id"] = "a"
        self.assertCode("duplicate_cut", req)
        req = request()
        req["cuts"] = list(reversed(req["cuts"]))
        self.assertCode("cuts_not_strictly_increasing", req)
        req = request()
        req["cuts"][1]["at_seconds"] = req["cuts"][0]["at_seconds"]
        self.assertCode("cuts_not_strictly_increasing", req)
        for bad_id in ("", "a b", "a/b", "x" * 65, 3):
            req = request()
            req["cuts"][0]["cut_id"] = bad_id
            self.assertCode("invalid_cut_id", req)
        req = request()
        req["cuts"][0]["mode"] = "closest"
        self.assertCode("unknown_snap_mode", req)
        req = request()
        req["cuts"][0]["extra"] = 1
        self.assertCode("unknown_key", req)

    def test_snap_refusals(self):
        # Déplacement au-delà de la tolérance : refus total.
        req = request()
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(1, 2), "mode": "next"}]
        # next beat 3/4, déplacement 1/4 > tolérance 1/5.
        self.assertCode("cut_out_of_snap_tolerance", req)
        # Exactement à mi-chemin en nearest : ambigu, refusé.
        req = request(snap_tolerance_seconds=r(1, 4))
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(1, 2), "mode": "nearest"}]
        self.assertCode("ambiguous_nearest_beat", req)
        # Exact hors beat.
        req = request()
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(1, 2), "mode": "exact"}]
        self.assertCode("exact_cut_off_beat", req)
        # Calée sur le bord final (beat == durée) : refusée.
        req = request(timeline_duration_seconds=r(33, 4))
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(81, 10), "mode": "next"}]
        self.assertCode("snapped_cut_out_of_bounds", req)
        # Calée sur 0 (premier beat à 0, mode previous) : refusée.
        req = request()
        req["grid"]["first_beat_seconds"] = r(0)
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(1, 10), "mode": "previous"}]
        self.assertCode("snapped_cut_out_of_bounds", req)

    def test_snapped_spacing_refused(self):
        # Origines espacées de 1/2, calées à 1/2 < espacement 3/5.
        req = request(min_cut_spacing_seconds=r(3, 5))
        req["cuts"] = [
            {"cut_id": "a", "at_seconds": r(7, 25), "mode": "nearest"},
            {"cut_id": "b", "at_seconds": r(19, 25), "mode": "nearest"},
        ]
        self.assertCode("snapped_spacing_too_small", req)
        # Espacement calé exactement au minimum : accepté.
        req["min_cut_spacing_seconds"] = r(1, 2)
        propose_beat_sync(req)

    def test_on_beat_previous_next_stay(self):
        for mode in ("previous", "next", "nearest", "exact"):
            req = request()
            req["cuts"] = [{"cut_id": "a", "at_seconds": r(5, 4), "mode": mode}]
            cut = propose_beat_sync(req)["preview"]["cuts"][0]
            self.assertEqual(cut["snapped_seconds"], r(5, 4))
            self.assertEqual(cut["shift_seconds"], r(0))

    def test_no_beats_and_grid_too_dense(self):
        req = request(timeline_duration_seconds=r(1, 5),
                      snap_tolerance_seconds=r(1, 10),
                      min_cut_spacing_seconds=r(1, 20))
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(1, 10), "mode": "nearest"}]
        self.assertCode("no_beats_in_timeline", req)
        req = request(timeline_duration_seconds=r(86400))
        req["cuts"] = [{"cut_id": "a", "at_seconds": r(7, 25), "mode": "nearest"}]
        self.assertCode("grid_too_dense", req)

    def test_schema_and_unknown_keys(self):
        self.assertCode("unknown_schema", request(schema="yourcut.beat-sync/2"))
        req = request()
        del req["grid"]
        self.assertCode("missing_key", req)
        req = request()
        req["grid"]["extra"] = 1
        self.assertCode("unknown_key", req)
        self.assertCode("not_an_object", [])
        self.assertCode("not_a_list", request(cuts={}))


class ApplyUndoTests(unittest.TestCase):
    def assertApplyCode(self, code, proposal, plan):
        with self.assertRaises(BeatSyncError) as ctx:
            apply_beat_sync(proposal, plan)
        self.assertEqual(ctx.exception.code, code)

    def assertUndoCode(self, code, applied, plan):
        with self.assertRaises(BeatSyncError) as ctx:
            undo_beat_sync(applied, plan)
        self.assertEqual(ctx.exception.code, code)

    def test_apply_simulated_and_proposal_untouched(self):
        prop = propose_beat_sync(request())
        snapshot = copy.deepcopy(prop)
        applied = apply_beat_sync(prop, plan_for(prop))
        self.assertEqual(prop, snapshot)
        self.assertTrue(applied["applied"])
        self.assertTrue(applied["simulated"])
        self.assertEqual(applied["verdict"], "safe")
        self.assertEqual([c["at_seconds"] for c in applied["cuts"]],
                         [r(1, 4), r(5, 4), r(9, 4), r(13, 4), r(15, 4)])
        self.assertEqual(applied["undo"]["operations"], prop["undo_operations"])
        blob = json.dumps(applied, sort_keys=True)
        self.assertIsNone(re.search(r"\d+\.\d+", blob))

    def test_undo_restores_originals(self):
        prop = propose_beat_sync(request())
        applied = apply_beat_sync(prop, plan_for(prop))
        undone = undo_beat_sync(applied, undo_plan_for(applied))
        self.assertTrue(undone["undone"])
        self.assertTrue(undone["simulated"])
        self.assertEqual(
            [(c["cut_id"], c["at_seconds"]) for c in undone["restored_cuts"]],
            [("a", r(7, 25)), ("b", r(13, 10)), ("c", r(9, 4)),
             ("d", r(31, 10)), ("e", r(39, 10))])

    def test_undo_originals_closer_than_min_spacing(self):
        # Non-régression : l'espacement minimal borne les coupes
        # calées, pas les origines. Origines à 8/25 (< 2/5), calées
        # à 1/2 : proposition et undo doivent réussir.
        req = request()
        req["cuts"] = [
            {"cut_id": "a", "at_seconds": r(7, 25), "mode": "nearest"},
            {"cut_id": "b", "at_seconds": r(3, 5), "mode": "nearest"},
        ]
        prop = propose_beat_sync(req)
        applied = apply_beat_sync(prop, plan_for(prop))
        undone = undo_beat_sync(applied, undo_plan_for(applied))
        self.assertEqual([c["at_seconds"] for c in undone["restored_cuts"]],
                         [r(7, 25), r(3, 5)])

    def test_plan_refusals(self):
        prop = propose_beat_sync(request())
        self.assertApplyCode("plan_not_approved", prop,
                             plan_for(prop, decision="rejected"))
        self.assertApplyCode("plan_not_approved", prop,
                             plan_for(prop, decision="Approved"))
        self.assertApplyCode("plan_proposal_mismatch", prop,
                             plan_for(prop, proposal_id="0" * 64))
        self.assertApplyCode("invalid_approver", prop,
                             plan_for(prop, approver="  "))
        plan = plan_for(prop)
        del plan["approved_cuts"]["e"]
        self.assertApplyCode("plan_cuts_mismatch", prop, plan)
        plan = plan_for(prop)
        plan["approved_cuts"]["z"] = r(1)
        self.assertApplyCode("plan_cuts_mismatch", prop, plan)
        plan = plan_for(prop)
        plan["approved_cuts"]["a"] = r(250001, 1000000)   # != 1/4
        self.assertApplyCode("plan_cuts_mismatch", prop, plan)
        plan = plan_for(prop)
        plan["approved_cuts"]["a"] = 0.25
        self.assertApplyCode("not_an_object", prop, plan)
        self.assertApplyCode("unknown_schema", prop,
                             plan_for(prop, schema="yourcut.beat-sync-plan/2"))
        plan = plan_for(prop)
        plan["extra"] = 1
        self.assertApplyCode("unknown_key", prop, plan)

    def test_uncertain_requires_acknowledgement(self):
        req = request()
        req["grid"]["confidence"] = r(1, 2)
        prop = propose_beat_sync(req)
        self.assertApplyCode("uncertain_not_acknowledged", prop, plan_for(prop))
        self.assertApplyCode(
            "uncertain_not_acknowledged", prop,
            plan_for(prop, acknowledge_uncertain=1))   # truthy non booléen
        applied = apply_beat_sync(
            prop, plan_for(prop, acknowledge_uncertain=True))
        # Le verdict uncertain est porté tel quel, jamais blanchi.
        self.assertEqual(applied["verdict"], "uncertain")

    def test_tampered_proposal_refused(self):
        prop = propose_beat_sync(request())
        for mutate in (
            lambda p: p["preview"]["cuts"][0].update(
                snapped_seconds=r(3, 4)),
            lambda p: p.update(verdict="uncertain"),
            lambda p: p.update(uncertainty_reasons=["low_confidence"]),
            lambda p: p["preview"]["summary"].update(moved_count=0),
            lambda p: p["undo_operations"][0].update(to_seconds=r(4)),
            lambda p: p.update(extra="x"),
            lambda p: p["grid"].update(beat_count=15),
        ):
            forged = copy.deepcopy(prop)
            mutate(forged)
            self.assertApplyCode("proposal_tampered", forged, plan_for(prop))
        forged = copy.deepcopy(prop)
        forged["applied"] = True
        self.assertApplyCode("proposal_already_applied", forged, plan_for(prop))
        forged = copy.deepcopy(prop)
        del forged["preview"]
        self.assertApplyCode("malformed_proposal", forged, plan_for(prop))

    def test_undo_refusals(self):
        prop = propose_beat_sync(request())
        applied = apply_beat_sync(prop, plan_for(prop))
        self.assertUndoCode("undo_not_decided", applied,
                            undo_plan_for(applied, decision="approved"))
        self.assertUndoCode("undo_plan_mismatch", applied,
                            undo_plan_for(applied, undo_id="0" * 64))
        self.assertUndoCode("undo_plan_mismatch", applied,
                            undo_plan_for(applied, proposal_id="0" * 64))
        self.assertUndoCode("invalid_approver", applied,
                            undo_plan_for(applied, approver=""))
        # Proposition non appliquée : pas annulable.
        with self.assertRaises(BeatSyncError):
            undo_beat_sync(prop, undo_plan_for(applied))
        # Opération undo altérée sans mettre à jour undo_id.
        forged = copy.deepcopy(applied)
        forged["undo"]["operations"][0]["to_seconds"] = r(4)
        self.assertUndoCode("undo_tampered", forged, undo_plan_for(applied))
        # from_seconds incohérent avec le temps appliqué.
        forged = copy.deepcopy(applied)
        forged["undo"]["operations"][0]["from_seconds"] = r(7, 2)
        self.assertUndoCode("undo_operations_mismatch", forged,
                            undo_plan_for(applied))
        # Temps appliqué altéré : from_seconds ne concorde plus.
        forged = copy.deepcopy(applied)
        forged["cuts"][0]["at_seconds"] = r(3, 4)
        with self.assertRaises(BeatSyncError):
            undo_beat_sync(forged, undo_plan_for(applied))
        # Clé inconnue dans l'enregistrement.
        forged = copy.deepcopy(applied)
        forged["extra"] = 1
        self.assertUndoCode("unknown_key", forged, undo_plan_for(applied))


if __name__ == "__main__":
    unittest.main()
