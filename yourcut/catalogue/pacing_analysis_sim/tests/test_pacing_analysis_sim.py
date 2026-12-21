"""Tests du prototype pacing_analysis_sim (logique pure, aucun média)."""

import copy
import json
import unittest

from yourcut.catalogue.pacing_analysis_sim import (
    MAX_OUTPUT_JSON_BYTES,
    SCHEMA,
    PacingAnalysisError,
    analyze_pacing,
)


def base(**over):
    req = {
        "schema": SCHEMA,
        "asset_id": "asset-1",
        "shots": [
            {"shot_id": "s1", "start_ms": 0, "duration_ms": 1200, "kind": "plan_large"},
            {"shot_id": "s2", "start_ms": 1200, "duration_ms": 800, "kind": "gros_plan"},
            {"shot_id": "s3", "start_ms": 2000, "duration_ms": 9000, "kind": "plan_moyen"},
            {"shot_id": "s4", "start_ms": 11000, "duration_ms": 200, "kind": "insert"},
        ],
        "target": {"profile": "short_dynamique"},
    }
    req.update(over)
    return req


def shots_of(durations, start=0):
    out, cursor = [], start
    for i, d in enumerate(durations):
        out.append({"shot_id": f"s{i}", "start_ms": cursor, "duration_ms": d})
        cursor += d
    return out


class TestNominal(unittest.TestCase):
    def test_stats_exactes(self):
        r = analyze_pacing(base())
        self.assertTrue(r["proposal_only"])
        self.assertFalse(r["applied"])
        self.assertTrue(r["requires_human_approval_for_any_change"])
        st = r["stats"]
        self.assertEqual(st["shot_count"], 4)
        self.assertEqual(st["timeline_duration_ms"], 11200)
        self.assertEqual(st["shots_duration_ms"], 11200)
        self.assertEqual(st["cut_count"], 3)
        # moyenne 11200/4 = 2800 ; médiane (800+1200)/2 = 1000
        self.assertEqual(st["mean_shot_ms"], {"num": 2800, "den": 1, "display": "2800.000"})
        self.assertEqual(st["median_shot_ms"]["num"], 1000)
        self.assertEqual((st["min_shot_ms"], st["max_shot_ms"]), (200, 9000))
        # coupes/min = 3*60000/11200 = 225/14 ≈ 16.071 (half-up)
        self.assertEqual(st["cuts_per_minute"], {"num": 225, "den": 14, "display": "16.071"})
        self.assertEqual(r["profile_gap"]["too_long_count"], 1)
        self.assertEqual(r["profile_gap"]["too_short_count"], 1)
        self.assertEqual(r["profile_gap"]["in_range_count"], 2)
        self.assertEqual(r["profile_gap"]["cuts_per_minute_status"], "below_target")

    def test_distribution_et_segments(self):
        r = analyze_pacing(base())
        counts = {d["bucket"]: d["count"] for d in r["distribution"]}
        self.assertEqual(counts["lt_500"], 1)
        self.assertEqual(counts["500_999"], 1)
        self.assertEqual(counts["1000_1999"], 1)
        self.assertEqual(counts["8000_14999"], 1)
        self.assertEqual(sum(counts.values()), 4)
        kinds = [s["kind"] for s in r["segments"]["items"]]
        self.assertEqual(kinds, ["trop_lent", "trop_rapide"])

    def test_recommandations_proposition_seulement(self):
        r = analyze_pacing(base())
        actions = {(x["action"], x["shot_id"]) for x in r["recommendations"]["items"]}
        self.assertIn(("decouper_a_revoir", "s3"), actions)  # 9000 > 2*3500
        self.assertIn(("allonger_a_revoir", "s4"), actions)
        self.assertIn(("revoir_densite_coupes", None), actions)
        for rec in r["recommendations"]["items"]:
            self.assertFalse(rec["applied"])
            self.assertTrue(rec["requires_human_approval"])
        blob = json.dumps(r).lower()
        for forbidden in ("supprim", "delete", "remove", "auto_apply"):
            self.assertNotIn(forbidden, blob)

    def test_raccourcir_si_pas_double(self):
        r = analyze_pacing(base(shots=shots_of([4000, 1000])))
        actions = [x["action"] for x in r["recommendations"]["items"]]
        self.assertIn("raccourcir_a_revoir", actions)
        self.assertNotIn("decouper_a_revoir", actions)

    def test_bornes_explicites_et_mediane_impaire(self):
        req = base(
            shots=shots_of([1000, 3000, 2000]),
            target={"bounds": {"min_shot_ms": 500, "max_shot_ms": 5000,
                               "min_cuts_per_minute_milli": 1000,
                               "max_cuts_per_minute_milli": 60000}},
        )
        r = analyze_pacing(req)
        self.assertIsNone(r["target"]["profile"])
        self.assertEqual(r["stats"]["median_shot_ms"]["num"], 2000)
        self.assertEqual(r["profile_gap"]["in_range_share"]["display"], "1.000")

    def test_plan_unique_zero_coupe(self):
        r = analyze_pacing(base(shots=shots_of([5000]),
                                 target={"profile": "documentaire"}))
        self.assertEqual(r["stats"]["cut_count"], 0)
        self.assertEqual(r["stats"]["cuts_per_minute"]["num"], 0)

    def test_trou_declare_et_marqueur_dans_trou(self):
        req = base(
            shots=[{"shot_id": "a", "start_ms": 1000, "duration_ms": 2000},
                   {"shot_id": "b", "start_ms": 5000, "duration_ms": 2000}],
            declared_gaps=[{"start_ms": 0, "duration_ms": 1000},
                           {"start_ms": 3000, "duration_ms": 2000}],
            markers=[{"marker_id": "m1", "at_ms": 3500, "kind": "respiration"}],
        )
        r = analyze_pacing(req)
        self.assertEqual(r["stats"]["timeline_duration_ms"], 7000)
        self.assertEqual(r["stats"]["shots_duration_ms"], 4000)
        self.assertEqual(r["stats"]["declared_gaps_duration_ms"], 3000)
        codes = [w["code"] for w in r["warnings"]["items"]]
        self.assertIn("MARKER_IN_GAP", codes)
        self.assertEqual(codes.count("DECLARED_GAP"), 2)

    def test_idempotence_non_mutation(self):
        req = base(markers=[{"marker_id": "m1", "at_ms": 2000}])
        snapshot = copy.deepcopy(req)
        r1, r2 = analyze_pacing(req), analyze_pacing(req)
        self.assertEqual(r1, r2)
        self.assertEqual(req, snapshot)
        json.dumps(r1)  # sérialisable

    def test_troncatures_signalees_totaux_reels(self):
        # 2000 plans trop longs pour short_dynamique : avertissements bornés.
        r = analyze_pacing(base(shots=shots_of([9000] * 2000)))
        self.assertEqual(r["warnings"]["total"], 2001)  # + densité coupes
        self.assertTrue(r["warnings"]["truncated"])
        self.assertEqual(len(r["warnings"]["items"]), 200)
        self.assertTrue(r["recommendations"]["truncated"])
        self.assertEqual(r["segments"]["total"], 1)
        seg = r["segments"]["items"][0]
        self.assertEqual(seg["shot_count"], 2000)
        self.assertTrue(seg["shot_ids_truncated"])
        self.assertEqual(len(seg["shot_ids"]), 20)
        size = len(json.dumps(r, ensure_ascii=False).encode())
        self.assertLessEqual(size, MAX_OUTPUT_JSON_BYTES)


    def test_segment_casse_par_trou_declare(self):
        # Deux plans trop lents séparés par un trou : deux segments, pas un.
        req = base(
            shots=[{"shot_id": "a", "start_ms": 0, "duration_ms": 9000},
                   {"shot_id": "b", "start_ms": 11000, "duration_ms": 9000}],
            declared_gaps=[{"start_ms": 9000, "duration_ms": 2000}],
        )
        r = analyze_pacing(req)
        self.assertEqual(r["segments"]["total"], 2)
        self.assertTrue(all(s["shot_count"] == 1 for s in r["segments"]["items"]))

    def test_frontiere_tranche_et_cles_uniformes(self):
        r = analyze_pacing(base(shots=shots_of([500, 499, 15000])))
        counts = {d["bucket"]: d["count"] for d in r["distribution"]}
        self.assertEqual((counts["lt_500"], counts["500_999"], counts["gte_15000"]),
                         (1, 1, 1))
        wkeys = {tuple(sorted(w)) for w in r["warnings"]["items"]}
        self.assertEqual(len(wkeys), 1)
        rkeys = {tuple(sorted(x)) for x in r["recommendations"]["items"]}
        self.assertEqual(len(rkeys), 1)

    def test_resultat_isole_des_profils(self):
        r = analyze_pacing(base())
        r["target"]["bounds"]["max_shot_ms"] = 1
        r2 = analyze_pacing(base())
        self.assertEqual(r2["target"]["bounds"]["max_shot_ms"], 3500)


class TestRefus(unittest.TestCase):
    def assert_code(self, code, req):
        with self.assertRaises(PacingAnalysisError) as ctx:
            analyze_pacing(req)
        self.assertEqual(ctx.exception.code, code)

    def test_schema_et_champs(self):
        self.assert_code("INVALID_SCHEMA", base(schema="autre"))
        self.assert_code("UNKNOWN_FIELD", base(extra=1))
        self.assert_code("FORBIDDEN_FIELD", base(path="/tmp/x.mp4"))
        self.assert_code("FORBIDDEN_FIELD", base(target={"profile": "tutoriel",
                                                          "auto_apply": True}))
        req = base()
        req["shots"][0]["delete"] = True
        self.assert_code("FORBIDDEN_FIELD", req)
        req = base()
        req["shots"][0]["confiance"] = 0.9
        self.assert_code("UNKNOWN_FIELD", req)

    def test_nombres_stricts(self):
        for bad in (True, 1200.0, "1200", None, float("nan")):
            req = base()
            req["shots"][0]["duration_ms"] = bad
            self.assert_code("INVALID_NUMBER", req)
        req = base()
        req["shots"][0]["duration_ms"] = 0
        self.assert_code("OUT_OF_BOUNDS", req)
        req = base()
        req["shots"][0]["duration_ms"] = -5
        self.assert_code("OUT_OF_BOUNDS", req)
        req = base()
        req["shots"][0]["start_ms"] = 10**30
        self.assert_code("OUT_OF_BOUNDS", req)

    def test_ordre_chevauchement_trous(self):
        req = base(shots=[{"shot_id": "a", "start_ms": 0, "duration_ms": 2000},
                          {"shot_id": "b", "start_ms": 1000, "duration_ms": 2000}])
        self.assert_code("SHOT_OVERLAP", req)
        req = base(shots=[{"shot_id": "b", "start_ms": 2000, "duration_ms": 1000},
                          {"shot_id": "a", "start_ms": 0, "duration_ms": 1000}])
        self.assert_code("NON_MONOTONE_ORDER", req)
        req = base(shots=[{"shot_id": "a", "start_ms": 0, "duration_ms": 1000},
                          {"shot_id": "b", "start_ms": 3000, "duration_ms": 1000}])
        self.assert_code("UNDECLARED_GAP", req)
        req["declared_gaps"] = [{"start_ms": 1000, "duration_ms": 999}]
        self.assert_code("GAP_MISMATCH", req)
        req = base(declared_gaps=[{"start_ms": 0, "duration_ms": 10}])
        self.assert_code("GAP_MISMATCH", req)  # trou déclaré sans trou réel

    def test_ids_labels_doublons(self):
        self.assert_code("INVALID_ID", base(asset_id="../secret"))
        self.assert_code("INVALID_ID", base(asset_id="a/b"))
        self.assert_code("INVALID_ID", base(asset_id="x" * 65))
        req = base()
        req["shots"][1]["shot_id"] = "s1"
        self.assert_code("DUPLICATE_SHOT_ID", req)
        req = base()
        req["shots"][0]["label"] = "/home/user/video.mp4"
        self.assert_code("INVALID_LABEL", req)
        req = base()
        req["shots"][0]["label"] = "ok\u202eevil"
        self.assert_code("INVALID_LABEL", req)
        req = base()
        req["shots"][0]["kind"] = "drone"
        self.assert_code("UNKNOWN_SHOT_KIND", req)

    def test_cible(self):
        self.assert_code("UNKNOWN_PROFILE", base(target={"profile": "pub"}))
        self.assert_code("INVALID_TARGET", base(target={}))
        self.assert_code("INVALID_TARGET", base(target={
            "profile": "tutoriel",
            "bounds": {"min_shot_ms": 1, "max_shot_ms": 2,
                       "min_cuts_per_minute_milli": 1,
                       "max_cuts_per_minute_milli": 2}}))
        self.assert_code("INVALID_TARGET", base(target={"bounds": {
            "min_shot_ms": 5000, "max_shot_ms": 1000,
            "min_cuts_per_minute_milli": 1000, "max_cuts_per_minute_milli": 2000}}))
        self.assert_code("INVALID_NUMBER", base(target={"bounds": {
            "min_shot_ms": True, "max_shot_ms": 1000,
            "min_cuts_per_minute_milli": 1000, "max_cuts_per_minute_milli": 2000}}))

    def test_marqueurs_et_bornes(self):
        self.assert_code("MARKER_OUT_OF_TIMELINE",
                         base(markers=[{"marker_id": "m", "at_ms": 99999}]))
        self.assert_code("NON_MONOTONE_ORDER", base(markers=[
            {"marker_id": "m1", "at_ms": 5000}, {"marker_id": "m2", "at_ms": 100}]))
        self.assert_code("INVALID_SHOTS", base(shots=[]))
        self.assert_code("INVALID_SHOTS", base(shots=shots_of([1000] * 2001)))
        self.assert_code("INVALID_REQUEST", [])
        self.assert_code("INVALID_REQUEST", {"schema": SCHEMA})


if __name__ == "__main__":
    unittest.main()
