import copy
import json
import unittest

from yourcut.catalogue.timeline_qc_sim.contract import (
    TimelineQCRefusal, evaluate, evaluate_json)


def r(num, den=1):
    return {"num": num, "den": den}


def base():
    return {
        "schema": "yourcut.timeline-qc/1",
        "timeline_duration": r(10),
        "assets": [{"asset_id": "asset-a", "duration": r(30)}],
        "tracks": [{"track_id": "v1", "kind": "video", "clips": [
            {"clip_id": "c1", "asset_id": "asset-a",
             "start": r(0), "duration": r(5)},
            {"clip_id": "c2", "asset_id": "asset-a",
             "start": r(5), "duration": r(5), "source_offset": r(5)},
        ]}],
        "policy": {"gap": "forbid", "overlap": "forbid",
                   "orphan_clip": "forbid"},
    }


class TestCalculs(unittest.TestCase):
    def test_timeline_parfaite(self):
        out = evaluate(base())
        self.assertEqual(out["verdict"], "no_issue_on_declared_data")
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["tracks"][0]["coverage_ratio"], r(1))
        self.assertEqual(out["last_clip_end"], r(10))
        self.assertFalse(out["applied"])
        self.assertFalse(out["auto_repair"])
        self.assertEqual(out["auto_delete_clip_ids"], [])
        self.assertEqual(out["confidence"], "declared_unverified")

    def test_trou_exact_rationnel(self):
        p = base()
        p["tracks"][0]["clips"][1]["start"] = r(11, 2)  # trou [5, 5.5)
        p["tracks"][0]["clips"][1]["duration"] = r(9, 2)
        out = evaluate(p)
        self.assertEqual(out["verdict"], "fail_on_declared_data")
        gap = out["findings"][0]
        self.assertEqual(gap["kind"], "gap")
        self.assertEqual((gap["start"], gap["end"], gap["duration"]),
                         (r(5), r(11, 2), r(1, 2)))
        self.assertEqual(out["tracks"][0]["coverage_ratio"], r(19, 20))

    def test_trous_de_bord_et_piste_vide(self):
        p = base()
        p["tracks"].append({"track_id": "a1", "kind": "audio", "clips": []})
        p["policy"]["gap"] = "warn"
        out = evaluate(p)
        gaps = [f for f in out["findings"] if f["kind"] == "gap"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual((gaps[0]["start"], gaps[0]["end"]), (r(0), r(10)))
        self.assertEqual(out["verdict"], "warnings_on_declared_data")

    def test_chevauchement_segment_exact(self):
        p = base()
        p["tracks"][0]["clips"][1]["start"] = r(4)  # overlap [4,5)
        p["tracks"][0]["clips"][1]["duration"] = r(6)
        out = evaluate(p)
        ov = [f for f in out["findings"] if f["kind"] == "overlap"]
        self.assertEqual(len(ov), 1)
        self.assertEqual(ov[0]["clip_ids"], ["c1", "c2"])
        self.assertEqual(ov[0]["duration"], r(1))
        self.assertEqual(ov[0]["severity"], "critical")
        # Couverture = union, pas somme des clips (11).
        self.assertEqual(out["tracks"][0]["covered_duration"], r(10))

    def test_chevauchement_triple_un_segment(self):
        p = base()
        p["tracks"][0]["clips"] = [
            {"clip_id": f"c{i}", "asset_id": "asset-a",
             "start": r(0), "duration": r(10)} for i in range(3)]
        out = evaluate(p)
        ov = [f for f in out["findings"] if f["kind"] == "overlap"]
        self.assertEqual(len(ov), 1)
        self.assertEqual(ov[0]["clip_ids"], ["c0", "c1", "c2"])

    def test_adjacence_pas_un_chevauchement(self):
        out = evaluate(base())  # c2 commence exactement à la fin de c1
        self.assertNotIn("overlap", out["counts_total"])

    def test_orphelin_declare_selon_politique(self):
        for policy, verdict in (("forbid", "fail_on_declared_data"),
                                ("warn", "warnings_on_declared_data"),
                                ("allow", "no_issue_on_declared_data")):
            p = base()
            p["tracks"][0]["clips"][0]["asset_id"] = None
            p["policy"]["orphan_clip"] = policy
            out = evaluate(p)
            self.assertEqual(out["verdict"], verdict, policy)
            self.assertEqual(out["tracks"][0]["orphan_clip_ids"], ["c1"])

    def test_asset_inutilise_avertissement(self):
        p = base()
        p["assets"].append({"asset_id": "asset-b", "duration": r(3)})
        out = evaluate(p)
        self.assertEqual(out["unused_asset_ids"], ["asset-b"])
        self.assertEqual(out["verdict"], "warnings_on_declared_data")

    def test_min_gap_strict(self):
        p = base()
        p["tracks"][0]["clips"][1]["start"] = r(11, 2)
        p["tracks"][0]["clips"][1]["duration"] = r(9, 2)
        p["policy"]["min_gap_duration"] = r(1, 2)  # trou == seuil : ignoré
        self.assertEqual(evaluate(p)["findings"], [])
        p["policy"]["min_gap_duration"] = r(1, 3)  # trou > seuil : signalé
        self.assertEqual(len(evaluate(p)["findings"]), 1)

    def test_politique_allow_liste_en_info(self):
        p = base()
        p["tracks"][0]["clips"] = p["tracks"][0]["clips"][:1]
        p["policy"]["gap"] = "allow"
        out = evaluate(p)
        self.assertEqual(out["findings"][0]["severity"], "info")
        self.assertEqual(out["verdict"], "no_issue_on_declared_data")

    def test_troncature_signalee_et_totaux(self):
        p = base()
        p["tracks"] = [{"track_id": f"t{i}", "kind": "video", "clips": []}
                       for i in range(5)]
        p["assets"] = []
        p["policy"]["max_findings"] = 2
        out = evaluate(p)
        self.assertEqual(out["findings_total"], 5)
        self.assertEqual(out["findings_returned"], 2)
        self.assertTrue(out["findings_truncated"])
        self.assertEqual(out["counts_total"]["gap"], 5)
        self.assertEqual(out["counts_returned"]["gap"], 2)

    def test_recommandations_bornees_jamais_appliquees(self):
        p = base()
        p["tracks"] = [{"track_id": f"t{i}", "kind": "video", "clips": []}
                       for i in range(32)]
        p["assets"] = []
        out = evaluate(p)
        self.assertLessEqual(len(out["recommendations"]), 50)
        self.assertTrue(all(not rec["applied"]
                            for rec in out["recommendations"]))

    def test_idempotence_et_non_mutation(self):
        p = base()
        snapshot = copy.deepcopy(p)
        first, second = evaluate(p), evaluate(p)
        self.assertEqual(first, second)
        self.assertEqual(p, snapshot)


class TestRefus(unittest.TestCase):
    def assertRefusal(self, payload, code):
        with self.assertRaises(TimelineQCRefusal) as ctx:
            evaluate(payload)
        self.assertEqual(ctx.exception.code, code)

    def test_champ_inconnu_et_manquant(self):
        p = base(); p["extra"] = 1
        self.assertRefusal(p, "unknown_field")
        p = base(); del p["policy"]["gap"]
        self.assertRefusal(p, "missing_field")
        p = base(); p["tracks"][0]["clips"][0]["label"] = "x"
        self.assertRefusal(p, "unknown_field")

    def test_chemin_reparation_verdict_interdits(self):
        for key, code in (("path", "forbidden_path_field"),
                          ("url", "forbidden_path_field"),
                          ("auto_fix", "forbidden_auto_repair"),
                          ("delete", "forbidden_auto_repair"),
                          ("verdict", "forbidden_claimed_verdict"),
                          ("safe", "forbidden_claimed_verdict")):
            p = base(); p["tracks"][0]["clips"][0][key] = True
            self.assertRefusal(p, code)

    def test_id_ressemblant_a_un_chemin(self):
        for bad in ("/tmp/a.mp4", "..\\a", "a:b", "a b", "", "-x", "é"):
            p = base(); p["assets"][0]["asset_id"] = bad
            self.assertRefusal(p, "invalid_opaque_id")

    def test_booleen_deguise_et_flottant(self):
        p = base(); p["timeline_duration"] = {"num": True, "den": 1}
        self.assertRefusal(p, "expected_exact_int")
        p = base(); p["timeline_duration"] = 10.0
        self.assertRefusal(p, "ambiguous_number")
        p = base(); p["policy"]["max_findings"] = True
        self.assertRefusal(p, "expected_exact_int")

    def test_doublons(self):
        p = base(); p["assets"].append(dict(p["assets"][0]))
        self.assertRefusal(p, "duplicate_asset_id")
        p = base(); p["tracks"].append(copy.deepcopy(p["tracks"][0]))
        self.assertRefusal(p, "duplicate_track_id")
        p = base()
        p["tracks"].append({"track_id": "a1", "kind": "audio", "clips": [
            {"clip_id": "c1", "asset_id": "asset-a",
             "start": r(0), "duration": r(1)}]})
        self.assertRefusal(p, "duplicate_clip_id")

    def test_reference_inconnue(self):
        p = base(); p["tracks"][0]["clips"][0]["asset_id"] = "asset-zzz"
        self.assertRefusal(p, "unknown_asset_reference")

    def test_clip_hors_duree_timeline_et_asset(self):
        p = base(); p["tracks"][0]["clips"][1]["duration"] = r(6)
        self.assertRefusal(p, "clip_beyond_timeline_duration")
        p = base(); p["tracks"][0]["clips"][0]["source_offset"] = r(26)
        self.assertRefusal(p, "clip_beyond_asset_duration")

    def test_bornes(self):
        p = base(); p["tracks"][0]["clips"][0]["start"] = r(-1)
        self.assertRefusal(p, "clip_start_out_of_bounds")
        p = base(); p["tracks"][0]["clips"][0]["duration"] = r(0)
        self.assertRefusal(p, "clip_duration_out_of_bounds")
        p = base(); p["timeline_duration"] = r(0)
        self.assertRefusal(p, "timeline_duration_out_of_bounds")
        p = base(); p["tracks"] = []
        self.assertRefusal(p, "list_size_out_of_bounds")
        p = base(); p["policy"]["gap"] = "sometimes"
        self.assertRefusal(p, "unknown_policy")
        p = base(); p["tracks"][0]["kind"] = "magic"
        self.assertRefusal(p, "unknown_track_kind")
        p = base(); p["schema"] = "autre/9"
        self.assertRefusal(p, "unknown_schema")
        p = base(); p["timeline_duration"] = {"num": 10, "den": 0}
        self.assertRefusal(p, "non_positive_denominator")

    def test_imbrication_profonde_refusee(self):
        deep = current = {}
        for _ in range(40):
            current["x"] = {}
            current = current["x"]
        p = base(); p["tracks"][0]["clips"][0]["start"] = deep
        self.assertRefusal(p, "nesting_too_deep")

    def test_bords_exacts_acceptes(self):
        p = base()  # fin de clip == fin timeline, source == fin asset
        p["tracks"][0]["clips"][1]["source_offset"] = r(25)
        self.assertEqual(evaluate(p)["verdict"],
                         "no_issue_on_declared_data")

    def test_json_borne_doublons_constantes(self):
        self.assertEqual(evaluate_json(json.dumps(base()))["verdict"],
                         "no_issue_on_declared_data")
        with self.assertRaises(TimelineQCRefusal) as ctx:
            evaluate_json('{"schema": "x", "schema": "y"}')
        self.assertEqual(ctx.exception.code, "duplicate_json_key")
        with self.assertRaises(TimelineQCRefusal) as ctx:
            evaluate_json('{"schema": NaN}')
        self.assertEqual(ctx.exception.code, "ambiguous_number")
        with self.assertRaises(TimelineQCRefusal) as ctx:
            evaluate_json(" " * (256 * 1024 + 1))
        self.assertEqual(ctx.exception.code, "json_too_large")
        with self.assertRaises(TimelineQCRefusal) as ctx:
            evaluate_json("{pas du json")
        self.assertEqual(ctx.exception.code, "invalid_json")


if __name__ == "__main__":
    unittest.main()
