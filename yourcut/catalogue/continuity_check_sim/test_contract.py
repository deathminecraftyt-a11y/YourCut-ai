"""Tests du contrat contrôle de continuité IA (logique pure déclarative)."""

import copy
import unittest

from .contract import (
    MAX_ALERTS_RETURNED,
    SCHEMA,
    ContinuityCheckError,
    check_continuity,
)


def rat(num, den=1):
    return {"num": num, "den": den}


def shot(shot_id="plan-1", scene="scene-1", start=0, duration=2, **over):
    base = {
        "shot_id": shot_id,
        "scene_id": scene,
        "start_s": rat(start) if isinstance(start, int) else start,
        "duration_s": rat(duration) if isinstance(duration, int) else duration,
        "gaze_direction": "left",
        "movement_direction": "static",
        "camera_axis_side": "left",
        "color_temperature_k": rat(5600),
        "luminance": rat(1, 2),
        "characters": [{
            "role_id": "role-1",
            "wardrobe_id": "tenue-1",
            "prop_ids": ["chapeau-1"],
        }],
        "continuity_events": [],
    }
    base.update(over)
    return base


ALL_RULES = {
    "enabled": ["direction_inversion", "camera_axis_jump",
                "light_color_shift", "prop_wardrobe_change", "short_cut"],
    "temperature_delta_k_max": rat(500),
    "luminance_delta_max": rat(1, 5),
    "min_shot_duration_s": rat(1),
}


def request(shots, rules=None):
    return {"schema": SCHEMA, "shots": shots,
            "rules": copy.deepcopy(rules or ALL_RULES)}


def pair(second_over=None, first_over=None, rules=None):
    return request([
        shot("plan-1", start=0, **(first_over or {})),
        shot("plan-2", start=2, **(second_over or {})),
    ], rules)


class ContinuityCheckTest(unittest.TestCase):
    def assertCode(self, code, req):
        with self.assertRaises(ContinuityCheckError) as ctx:
            check_continuity(req)
        self.assertEqual(ctx.exception.code, code)

    # ---------------------------------------------------------- nominal
    def test_no_alerts_is_not_a_safe_verdict(self):
        result = check_continuity(pair())
        self.assertEqual(result["status"], "no_alerts_on_declared_data")
        self.assertEqual(result["confidence"], "declared_unverified")
        self.assertFalse(result["applied"])
        self.assertFalse(result["auto_correction"])
        self.assertEqual(result["alerts_total"], 0)
        self.assertEqual(result["correction_policy"]["auto_delete_shot_ids"],
                         [])
        self.assertTrue(result["correction_policy"]
                        ["requires_human_approval"])

    def test_single_shot_no_pair(self):
        result = check_continuity(request([shot()]))
        self.assertEqual(result["adjacent_pairs_checked"], 0)
        self.assertEqual(result["alerts_total"], 0)

    def test_all_rules_fire_and_sort_by_severity(self):
        result = check_continuity(pair({
            "gaze_direction": "right",
            "movement_direction": "right",
            "camera_axis_side": "right",
            "color_temperature_k": rat(3200),
            "luminance": rat(1, 10),
            "duration_s": rat(1, 2),
            "characters": [{"role_id": "role-1",
                            "wardrobe_id": "tenue-2", "prop_ids": []}],
        }, first_over={"movement_direction": "left"}))
        # gaze + mouvement + axe + température + luminance + tenue
        # + accessoire disparu + durée courte (1/2 = min/2 -> high)
        self.assertEqual(result["alerts_total"], 8)
        severities = [a["severity"] for a in result["alerts"]]
        rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        self.assertEqual(severities,
                         sorted(severities, key=lambda s: -rank[s]))
        for alert in result["alerts"]:
            self.assertEqual(alert["shot_ids"], ["plan-1", "plan-2"])
            self.assertEqual(alert["scene_id"], "scene-1")
        self.assertEqual(
            result["counters_total"]["by_rule"]["direction_inversion"], 2)
        self.assertEqual(
            result["counters_total"]["by_rule"]["light_color_shift"], 2)

    def test_neutral_directions_never_invert(self):
        for gaze in ("center", "up", "down", "none"):
            result = check_continuity(pair({"gaze_direction": gaze}))
            self.assertEqual(result["alerts_total"], 0, gaze)
        for axis in ("on_axis", "none"):
            result = check_continuity(pair({"camera_axis_side": axis}))
            self.assertEqual(result["alerts_total"], 0, axis)

    def test_threshold_equality_is_tolerated(self):
        result = check_continuity(pair({
            "color_temperature_k": rat(6100),      # delta = seuil 500
            "luminance": rat(7, 10),               # delta = seuil 1/5
            "duration_s": rat(1),                  # durée = minimum
        }))
        self.assertEqual(result["alerts_total"], 0)

    def test_severity_ratio_boundaries_exact(self):
        # delta température 1000 = 2 x seuil -> high ; 2000 = 4x -> critical
        high = check_continuity(pair({"color_temperature_k": rat(6600)}))
        self.assertEqual(high["alerts"][0]["severity"], "high")
        crit = check_continuity(pair({"color_temperature_k": rat(7600)}))
        self.assertEqual(crit["alerts"][0]["severity"], "critical")
        # durée 1/4 = min/4 -> critical
        short = check_continuity(pair({"duration_s": rat(1, 4)}))
        self.assertEqual(short["alerts"][0]["severity"], "critical")

    def test_scene_change_skips_everything(self):
        result = check_continuity(pair({
            "scene_id": "scene-2", "gaze_direction": "right",
            "camera_axis_side": "right",
            "color_temperature_k": rat(3200), "duration_s": rat(1, 10),
            "characters": [],
        }))
        self.assertEqual(result["alerts_total"], 0)
        self.assertEqual(result["cross_scene_pairs_skipped"], 1)
        self.assertEqual(result["same_scene_pairs_checked"], 0)

    def test_role_absent_one_side_not_flagged(self):
        result = check_continuity(pair({"characters": []}))
        self.assertEqual(result["alerts_total"], 0)

    def test_declared_events_excuse_exact_changes(self):
        result = check_continuity(pair({
            "characters": [{"role_id": "role-1", "wardrobe_id": None,
                            "prop_ids": ["parapluie-1"]}],
            "continuity_events": [
                {"kind": "prop_disappears", "role_id": "role-1",
                 "item_id": "chapeau-1"},
                {"kind": "prop_appears", "role_id": "role-1",
                 "item_id": "parapluie-1"},
                {"kind": "wardrobe_changed", "role_id": "role-1",
                 "item_id": "tenue-1"},  # nouvelle tenue None -> ancienne
            ],
        }))
        self.assertEqual(result["alerts_total"], 0)

    def test_gap_and_adjacency_allowed(self):
        result = check_continuity(request([
            shot("plan-1", start=0, duration=2),
            shot("plan-2", start=5, duration=2),
        ]))
        self.assertEqual(result["alerts_total"], 0)

    def test_rational_canonicalised_in_output(self):
        result = check_continuity(pair({
            "color_temperature_k": rat(12400, 2),  # 6200, delta 600
        }))
        declared = result["alerts"][0]["declared_values"]
        self.assertEqual(declared["to"], {"num": 6200, "den": 1})
        self.assertEqual(declared["delta"], {"num": 600, "den": 1})

    def test_truncation_signalled_with_real_totals(self):
        shots = []
        for i in range(12):
            shots.append(shot(
                f"plan-{i}", start=i * 2,
                gaze_direction="left" if i % 2 == 0 else "right"))
        rules = {"enabled": ["direction_inversion"], "max_alerts": 3}
        result = check_continuity(request(shots, rules))
        self.assertEqual(result["alerts_total"], 11)
        self.assertEqual(result["alerts_returned"], 3)
        self.assertTrue(result["alerts_truncated"])
        self.assertEqual(result["counters_total"]["by_rule"]
                         ["direction_inversion"], 11)
        self.assertEqual(result["counters_returned"]["by_rule"]
                         ["direction_inversion"], 3)
        self.assertEqual(len(result["recommendations"]), 3)
        # total réel des recommandations potentielles, pas le retourné
        self.assertEqual(result["recommendations_total"], 11)
        self.assertTrue(result["recommendations_truncated"])

    def test_idempotent_and_non_mutating(self):
        req = pair({"gaze_direction": "right"})
        snapshot = copy.deepcopy(req)
        first = check_continuity(req)
        second = check_continuity(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)

    # ----------------------------------------------------------- refus
    def test_forbidden_keys_named(self):
        cases = [
            ("safe", "claimed_verdict_forbidden"),
            ("verdict", "claimed_verdict_forbidden"),
            ("auto_fix", "auto_correction_forbidden"),
            ("delete_shot", "auto_correction_forbidden"),
            ("path", "path_forbidden"),
            ("url", "path_forbidden"),
            ("face_id", "identity_forbidden"),
            ("person_name", "identity_forbidden"),
        ]
        for key, code in cases:
            req = pair()
            req["shots"][0]["characters"][0][key] = "x"
            self.assertCode(code, req)

    def test_unknown_and_missing_fields(self):
        req = pair()
        req["extra"] = 1
        self.assertCode("unknown_field", req)
        req = pair()
        del req["shots"][0]["gaze_direction"]
        self.assertCode("missing_field", req)
        req = pair()
        req["schema"] = "autre/9"
        self.assertCode("unknown_schema", req)
        self.assertCode("invalid_type", [1, 2])

    def test_bool_float_string_numbers_refused(self):
        for bad in (True, 1.0, "2", None):
            req = pair()
            req["shots"][0]["duration_s"] = {"num": bad, "den": 1}
            self.assertCode("invalid_rational", req)
        req = pair()
        req["rules"]["max_alerts"] = True
        self.assertCode("max_alerts_out_of_bounds", req)
        req = pair()
        req["shots"][0]["duration_s"] = 2.0
        self.assertCode("invalid_type", req)

    def test_rational_bounds(self):
        for bad in (rat(1, 0), rat(1, -2), rat(1, 10**7), rat(10**13)):
            req = pair()
            req["shots"][0]["start_s"] = bad
            with self.assertRaises(ContinuityCheckError):
                check_continuity(req)

    def test_shot_ordering_and_duplicates(self):
        self.assertCode("duplicate_shot_id", request(
            [shot("plan-1", start=0), shot("plan-1", start=2)]))
        self.assertCode("shots_overlap", request(
            [shot("plan-1", start=0, duration=3),
             shot("plan-2", start=2)]))
        self.assertCode("shots_not_monotone", request(
            [shot("plan-1", start=4), shot("plan-2", start=0)]))
        self.assertCode("shot_time_out_of_bounds", request(
            [shot("plan-1", start=0, duration=0)]))
        self.assertCode("empty_list", request([]))

    def test_path_like_ids_refused(self):
        for bad in ("../plan", "/etc/passwd", "a/b", "a\\b", "C:plan",
                    "plan..1", "", "-plan", "plan 1", "plän-1", "x" * 65):
            req = pair()
            req["shots"][0]["shot_id"] = bad
            self.assertCode("invalid_opaque_id", req)

    def test_value_bounds(self):
        self.assertCode("temperature_out_of_bounds",
                        pair({"color_temperature_k": rat(999)}))
        self.assertCode("temperature_out_of_bounds",
                        pair({"color_temperature_k": rat(12001)}))
        self.assertCode("luminance_out_of_bounds",
                        pair({"luminance": rat(3, 2)}))
        self.assertCode("invalid_enum", pair({"gaze_direction": "nord"}))

    def test_rules_closed_and_thresholds_explicit(self):
        self.assertCode("invalid_enum", pair(rules={"enabled": ["tout"]}))
        self.assertCode("duplicate_rule", pair(rules={
            "enabled": ["short_cut", "short_cut"],
            "min_shot_duration_s": rat(1)}))
        self.assertCode("empty_list", pair(rules={"enabled": []}))
        self.assertCode("missing_threshold", pair(rules={
            "enabled": ["light_color_shift"],
            "temperature_delta_k_max": rat(500)}))
        self.assertCode("unused_threshold", pair(rules={
            "enabled": ["direction_inversion"],
            "min_shot_duration_s": rat(1)}))
        self.assertCode("threshold_out_of_bounds", pair(rules={
            "enabled": ["short_cut"], "min_shot_duration_s": rat(0)}))
        self.assertCode("threshold_out_of_bounds", pair(rules={
            "enabled": ["light_color_shift"],
            "temperature_delta_k_max": rat(5001),
            "luminance_delta_max": rat(1, 5)}))
        for bad in (0, MAX_ALERTS_RETURNED + 1, 1.5):
            self.assertCode("max_alerts_out_of_bounds", pair(rules={
                "enabled": ["direction_inversion"], "max_alerts": bad}))

    def test_inconsistent_or_misplaced_events_refused(self):
        # événement sans changement correspondant : excuse en blanc
        self.assertCode("inconsistent_declared_event", pair({
            "continuity_events": [{"kind": "prop_appears",
                                   "role_id": "role-1",
                                   "item_id": "chapeau-1"}]}))
        # mauvais sens
        self.assertCode("inconsistent_declared_event", pair({
            "characters": [{"role_id": "role-1",
                            "wardrobe_id": "tenue-1", "prop_ids": []}],
            "continuity_events": [{"kind": "prop_appears",
                                   "role_id": "role-1",
                                   "item_id": "chapeau-1"}]}))
        # événement sur le premier plan / après changement de scène
        self.assertCode("event_without_same_scene_cut", request([
            shot("plan-1", start=0, continuity_events=[
                {"kind": "prop_appears", "role_id": "role-1",
                 "item_id": "x-1"}])]))
        self.assertCode("event_without_same_scene_cut", pair({
            "scene_id": "scene-2",
            "continuity_events": [{"kind": "prop_appears",
                                   "role_id": "role-1",
                                   "item_id": "x-1"}]}))
        # doublon d'événement
        event = {"kind": "prop_disappears", "role_id": "role-1",
                 "item_id": "chapeau-1"}
        self.assertCode("duplicate_event", pair({
            "characters": [{"role_id": "role-1",
                            "wardrobe_id": "tenue-1", "prop_ids": []}],
            "continuity_events": [event, dict(event)]}))

    def test_character_bounds_and_duplicates(self):
        char = {"role_id": "role-1", "wardrobe_id": None, "prop_ids": []}
        self.assertCode("duplicate_role_id",
                        pair({"characters": [char, dict(char)]}))
        self.assertCode("duplicate_prop_id", pair({"characters": [
            {"role_id": "role-1", "wardrobe_id": None,
             "prop_ids": ["a-1", "a-1"]}]}))
        self.assertCode("too_many_items", pair({"characters": [
            {"role_id": f"role-{i}", "wardrobe_id": None, "prop_ids": []}
            for i in range(9)]}))
        self.assertCode("too_many_items", pair({"characters": [
            {"role_id": "role-1", "wardrobe_id": None,
             "prop_ids": [f"p-{i}" for i in range(17)]}]}))

    def test_label_bounds(self):
        for bad in ("", "x" * 81, "plan\n2", "http://exemple", "/plan",
                    "café", "plan‮2"):
            self.assertCode("invalid_label", pair({"label": bad}))
        result = check_continuity(pair({"label": "Plan large café"}))
        self.assertEqual(result["alerts_total"], 0)

    def test_too_many_shots_and_oversized_input(self):
        shots = [shot(f"plan-{i}", start=i * 2) for i in range(201)]
        self.assertCode("too_many_items", request(shots))
        # entrée JSON démesurée via accessoires bornés mais nombreux
        big_chars = [{
            "role_id": f"role-{r}", "wardrobe_id": "t" * 64,
            "prop_ids": [f"p{r}-{i}-" + "x" * 50 for i in range(16)],
        } for r in range(8)]
        shots = [shot(f"plan-{i}", start=i * 2, characters=copy.deepcopy(
            big_chars)) for i in range(60)]
        self.assertCode("input_too_large", request(shots))


    def test_adversarial_structures_refused(self):
        # NaN / infini : JSON strict refusé, jamais une décision dessus
        req = pair()
        req["shots"][0]["luminance"] = float("nan")
        self.assertCode("invalid_type", req)
        req = pair()
        req["shots"][0]["luminance"] = float("inf")
        self.assertCode("invalid_type", req)
        # imbrication profonde dans un champ inconnu
        deep = current = {}
        for _ in range(30):
            current["x"] = {}
            current = current["x"]
        req = pair()
        req["shots"][0]["label"] = deep
        with self.assertRaises(ContinuityCheckError):
            check_continuity(req)
        # référence circulaire : le balayage borné termine en refus
        req = pair()
        req["shots"][0]["label"] = req
        with self.assertRaises(ContinuityCheckError):
            check_continuity(req)
        # chaînes là où des listes sont attendues
        req = pair()
        req["rules"]["enabled"] = "short_cut"
        self.assertCode("invalid_type", req)
        req = pair()
        req["shots"][0]["characters"][0]["prop_ids"] = "chapeau-1"
        self.assertCode("invalid_type", req)


if __name__ == "__main__":
    unittest.main()
