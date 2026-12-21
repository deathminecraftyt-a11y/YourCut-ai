"""Tests du contrat paramètres d'effet IA (prototype pur, synthétique).

Aucun registre EffectCraft réel, aucun rendu : descripteurs inventés.
"""
import copy
import json
import math
import unittest

from .contract import (
    MAX_PARAMS,
    MAX_RESPONSE_BYTES,
    EffetParamsError,
    describe_effect,
    preview,
    validate_params,
)


def blur():
    """Effet GPU synthétique avec repli CPU déclaré, 6 types."""
    return {
        "id": "ec.blur.soft", "gpu": True,
        "fallback": {"kind": "cpu", "reason": "même algorithme CPU"},
        "params": [
            {"id": "radius", "type": "number", "min": 0.0, "max": 50.0,
             "default": 5.0, "unit": "px", "step": 0.5},
            {"id": "passes", "type": "integer", "min": 1, "max": 8,
             "default": 2, "unit": "count"},
            {"id": "repeat_edge", "type": "boolean", "default": False},
            {"id": "quality", "type": "enum",
             "options": ["draft", "final"], "default": "draft"},
            {"id": "tint", "type": "color", "default": [1.0, 1.0, 1.0],
             "unit": "ratio"},
            {"id": "center", "type": "point", "min": 0.0, "max": 1.0,
             "default": [0.5, 0.5], "unit": "ratio"},
        ],
    }


def cpu_effect():
    return {
        "id": "ec.color.grade", "gpu": False,
        "params": [
            {"id": "exposure", "type": "number", "min": -2.0, "max": 2.0,
             "default": 0.0, "unit": "ratio"},
        ],
    }


class ContractTest(unittest.TestCase):
    def assert_code(self, code, fn, *args):
        with self.assertRaises(EffetParamsError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    # --- chemins valides -------------------------------------------------
    def test_describe_gpu_with_fallback(self):
        out = describe_effect(blur())
        self.assertEqual(out["effect_id"], "ec.blur.soft")
        self.assertEqual(out["fallback"]["kind"], "cpu")
        self.assertEqual(len(out["params"]), 6)
        self.assertLessEqual(out["response_bytes"], MAX_RESPONSE_BYTES)

    def test_validate_resolves_defaults(self):
        out = validate_params(blur(), {"radius": {"value": 12.5,
                                                   "unit": "px"}})
        self.assertEqual(out["values"]["radius"], 12.5)
        self.assertEqual(out["values"]["passes"], 2)       # défaut
        self.assertEqual(out["values"]["quality"], "draft")
        self.assertEqual(out["values"]["tint"], [1.0, 1.0, 1.0])

    def test_bounds_are_inclusive(self):
        out = validate_params(cpu_effect(), {
            "exposure": {"value": -2.0, "unit": "ratio"}})
        self.assertEqual(out["values"]["exposure"], -2.0)
        out = validate_params(cpu_effect(), {
            "exposure": {"value": 2.0, "unit": "ratio"}})
        self.assertEqual(out["values"]["exposure"], 2.0)

    def test_negative_zero_normalized(self):
        out = validate_params(cpu_effect(), {
            "exposure": {"value": -0.0, "unit": "ratio"}})
        self.assertEqual(math.copysign(1.0, out["values"]["exposure"]), 1.0)

    def test_preview_before_after_with_deltas(self):
        out = preview(blur(), {"radius": {"value": 5.0, "unit": "px"}},
                      {"radius": {"value": 12.5, "unit": "px"},
                       "quality": "final",
                       "center": {"value": [0.25, 0.75], "unit": "ratio"}})
        self.assertFalse(out["noop"])
        self.assertEqual(out["preview_kind"], "parameters_only_no_render")
        self.assertEqual(out["before"]["radius"], 5.0)
        self.assertEqual(out["after"]["radius"], 12.5)
        # Ordre du descripteur : radius, quality, center.
        self.assertEqual([c["param"] for c in out["changes"]],
                         ["radius", "quality", "center"])
        self.assertEqual(out["changes"][0]["delta"], 7.5)
        self.assertEqual(out["changes"][0]["unit"], "px")
        self.assertNotIn("delta", out["changes"][1])
        self.assertEqual(out["changes"][2]["delta"], [-0.25, 0.25])
        # Paramètres non touchés : identiques avant/après.
        self.assertEqual(out["before"]["passes"], out["after"]["passes"])

    def test_preview_noop(self):
        out = preview(blur(), {}, {"radius": {"value": 5.0, "unit": "px"}})
        self.assertTrue(out["noop"])
        self.assertEqual(out["changes"], [])
        self.assertEqual(out["before"], out["after"])

    def test_preview_deterministic_and_json_bounded(self):
        args = (blur(), {}, {"passes": {"value": 8, "unit": "count"}})
        first, second = preview(*args), preview(*args)
        self.assertEqual(first, second)
        payload = json.dumps(first, separators=(",", ":")).encode()
        self.assertLessEqual(len(payload), MAX_RESPONSE_BYTES)

    def test_worst_case_response_within_budget(self):
        # 64 paramètres numériques, tous changés : pire cas du budget.
        effect = {"id": "ec.test.worst", "gpu": False, "params": [
            {"id": f"param_{i:02d}_abcdefghij", "type": "number",
             "min": -1000000.0, "max": 1000000.0, "default": -999999.5,
             "unit": "percent"} for i in range(MAX_PARAMS)]}
        proposed = {p["id"]: {"value": 999999.5, "unit": "percent"}
                    for p in effect["params"]}
        out = preview(effect, {}, proposed)
        self.assertEqual(len(out["changes"]), MAX_PARAMS)
        self.assertLessEqual(out["response_bytes"], MAX_RESPONSE_BYTES)

    def test_input_not_mutated(self):
        effect, values = blur(), {"tint": {"value": [0.1, 0.2, 0.3],
                                            "unit": "ratio"}}
        snapshot = (copy.deepcopy(effect), copy.deepcopy(values))
        validate_params(effect, values)
        self.assertEqual((effect, values), snapshot)

    # --- aucun clamp / aucun snap ---------------------------------------
    def test_out_of_range_refused_not_clamped(self):
        exc = self.assert_code(
            "out_of_range", validate_params, blur(),
            {"radius": {"value": 50.5, "unit": "px"}})
        self.assertEqual(exc.param, "radius")
        self.assert_code("out_of_range", validate_params, blur(),
                         {"radius": {"value": -0.5, "unit": "px"}})
        self.assert_code("out_of_range", validate_params, blur(),
                         {"passes": {"value": 9, "unit": "count"}})

    def test_off_step_refused_not_snapped(self):
        self.assert_code("off_step", validate_params, blur(),
                         {"radius": {"value": 12.3, "unit": "px"}})

    def test_color_and_point_components_bounded(self):
        self.assert_code("out_of_range", validate_params, blur(),
                         {"tint": {"value": [1.0, 1.2, 0.0],
                                   "unit": "ratio"}})
        self.assert_code("out_of_range", validate_params, blur(),
                         {"center": {"value": [0.5, -0.1],
                                     "unit": "ratio"}})

    def test_atomic_refusal_no_partial_result(self):
        # Une valeur valide + une invalide : tout est refusé.
        self.assert_code("out_of_range", preview, blur(), {},
                         {"radius": {"value": 10.0, "unit": "px"},
                          "passes": {"value": 99, "unit": "count"}})

    # --- NaN / Inf / types ----------------------------------------------
    def test_nan_and_inf_refused_everywhere(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            self.assert_code("nan_or_inf", validate_params, blur(),
                             {"radius": {"value": bad, "unit": "px"}})
            self.assert_code("nan_or_inf", validate_params, blur(),
                             {"tint": {"value": [bad, 0.0, 0.0],
                                       "unit": "ratio"}})
        effect = blur()
        effect["params"][0]["max"] = float("inf")
        self.assert_code("nan_or_inf", describe_effect, effect)
        effect = blur()
        effect["params"][0]["default"] = float("nan")
        self.assert_code("nan_or_inf", describe_effect, effect)
        effect = blur()
        effect["params"][0]["step"] = float("nan")
        self.assert_code("nan_or_inf", describe_effect, effect)

    def test_bool_is_not_a_number_and_string_is_not_a_number(self):
        self.assert_code("type_mismatch", validate_params, blur(),
                         {"radius": {"value": True, "unit": "px"}})
        self.assert_code("type_mismatch", validate_params, blur(),
                         {"radius": {"value": "12.5", "unit": "px"}})
        self.assert_code("type_mismatch", validate_params, blur(),
                         {"passes": {"value": 2.0, "unit": "count"}})
        self.assert_code("type_mismatch", validate_params, blur(),
                         {"repeat_edge": 1})

    def test_giant_int_refused_by_magnitude(self):
        self.assert_code("out_of_range", validate_params, blur(),
                         {"passes": {"value": 10 ** 10000,
                                     "unit": "count"}})

    # --- paramètre inconnu / schéma fermé --------------------------------
    def test_unknown_param_refused(self):
        self.assert_code("unknown_param", validate_params, blur(),
                         {"sharpen": {"value": 1.0, "unit": "ratio"}})
        self.assert_code("unknown_param", preview, blur(), {},
                         {"sharpen": 1.0})
        self.assert_code("unknown_param", preview, blur(),
                         {"sharpen": 1.0}, {})

    def test_unknown_keys_refused(self):
        effect = blur()
        effect["path"] = "/tmp/x"
        self.assert_code("unknown_keys", describe_effect, effect)
        self.assert_code("unknown_keys", validate_params, blur(),
                         {"radius": {"value": 5.0, "unit": "px",
                                     "clamp": True}})

    def test_unit_required_and_must_match(self):
        self.assert_code("missing_unit", validate_params, blur(),
                         {"radius": {"value": 5.0}})
        self.assert_code("type_mismatch", validate_params, blur(),
                         {"radius": 5.0})
        # percent != px : aucune conversion silencieuse.
        self.assert_code("unit_mismatch", validate_params, blur(),
                         {"radius": {"value": 25.0, "unit": "percent"}})

    def test_enum_option_must_exist_exact_case(self):
        self.assert_code("invalid_option", validate_params, blur(),
                         {"quality": "Final"})
        self.assert_code("invalid_option", validate_params, blur(),
                         {"quality": "ultra"})

    # --- GPU sans repli ---------------------------------------------------
    def test_gpu_without_fallback_refused(self):
        for fallback in (None, {"kind": "none"}, {"kind": "magic"}, {}):
            effect = blur()
            if fallback is None:
                del effect["fallback"]
            else:
                effect["fallback"] = fallback
            self.assert_code("gpu_without_fallback", describe_effect, effect)
            self.assert_code("gpu_without_fallback", validate_params,
                             effect, {})
            self.assert_code("gpu_without_fallback", preview,
                             effect, {}, {})

    def test_gpu_with_each_declared_fallback_accepted(self):
        for kind in ("cpu", "reduced_quality_cpu", "proxy"):
            effect = blur()
            effect["fallback"] = {"kind": kind}
            self.assertEqual(describe_effect(effect)["fallback"]["kind"],
                             kind)

    def test_cpu_effect_needs_no_fallback(self):
        out = validate_params(cpu_effect(), {})
        self.assertIsNone(out["fallback"])
        self.assertEqual(out["values"]["exposure"], 0.0)

    # --- descripteur invalide --------------------------------------------
    def test_unbounded_or_incoherent_param_refused(self):
        effect = cpu_effect()
        del effect["params"][0]["max"]
        self.assert_code("unbounded_param", describe_effect, effect)
        effect = cpu_effect()
        effect["params"][0]["min"] = 2.0  # min == max
        self.assert_code("invalid_bounds", describe_effect, effect)
        effect = cpu_effect()
        effect["params"][0]["default"] = 99.0  # défaut hors bornes
        self.assert_code("out_of_range", describe_effect, effect)
        effect = cpu_effect()
        effect["params"][0]["unit"] = "furlongs"
        self.assert_code("unknown_unit", describe_effect, effect)
        effect = cpu_effect()
        effect["params"][0]["type"] = "hologram"
        self.assert_code("unknown_param_type", describe_effect, effect)

    def test_duplicate_param_and_too_many_params(self):
        effect = cpu_effect()
        effect["params"].append(dict(effect["params"][0]))
        self.assert_code("duplicate_param", describe_effect, effect)
        effect = {"id": "ec.test.many", "gpu": False, "params": [
            {"id": f"p{i}", "type": "boolean", "default": False}
            for i in range(MAX_PARAMS + 1)]}
        self.assert_code("invalid_params", describe_effect, effect)

    def test_non_dict_and_non_string_keys_refused(self):
        self.assert_code("type_mismatch", validate_params, blur(), [])
        self.assert_code("unknown_param", validate_params, blur(), {1: 2})
        self.assert_code("type_mismatch", describe_effect, "ec.blur.soft")
        self.assert_code("invalid_effect_id", describe_effect,
                         {"id": ["ec.blur.soft"], "gpu": False,
                          "params": []})


if __name__ == "__main__":
    unittest.main()


class CriticLoopRegressionTest(unittest.TestCase):
    """Failles trouvées en passe critique, corrigées avec preuve."""

    def assert_code(self, code, fn, *args):
        with self.assertRaises(EffetParamsError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)

    def test_surrogate_text_refused_not_crash(self):
        effect = blur()
        effect["fallback"]["reason"] = "\ud800x"
        self.assert_code("invalid_fallback", describe_effect, effect)
        effect = blur()
        effect["params"][3]["options"] = ["\ud800"]
        effect["params"][3]["default"] = "\ud800"
        self.assert_code("invalid_options", describe_effect, effect)

    def test_integer_bounds_and_step_must_be_integral(self):
        effect = {"id": "ec.test.i", "gpu": False, "params": [
            {"id": "n", "type": "integer", "min": 0.5, "max": 8.5,
             "default": 2, "unit": "count"}]}
        self.assert_code("invalid_bounds", describe_effect, effect)
        effect["params"][0].update(min=0, max=8, step=0.5)
        self.assert_code("invalid_step", describe_effect, effect)

    def test_point_components_honour_step(self):
        effect = {"id": "ec.test.p", "gpu": False, "params": [
            {"id": "c", "type": "point", "min": 0, "max": 1,
             "default": [0.5, 0.5], "unit": "ratio", "step": 0.25}]}
        self.assert_code("off_step", validate_params, effect,
                         {"c": {"value": [0.3, 0.5], "unit": "ratio"}})
        out = validate_params(effect,
                              {"c": {"value": [0.25, 0.75],
                                     "unit": "ratio"}})
        self.assertEqual(out["values"]["c"], [0.25, 0.75])

    def test_response_bytes_is_exact_serialized_size(self):
        out = preview(blur(), {}, {"radius": {"value": 12.5,
                                               "unit": "px"}})
        for ascii_only in (False, True):
            actual = len(json.dumps(
                out, ensure_ascii=ascii_only,
                separators=(",", ":")).encode(
                    "ascii" if ascii_only else "utf-8"))
            self.assertLessEqual(actual, out["response_bytes"])
        self.assertEqual(
            out["response_bytes"],
            max(len(json.dumps(out, ensure_ascii=a,
                               separators=(",", ":")).encode(
                                   "ascii" if a else "utf-8"))
                for a in (False, True)))

    def test_enum_heavy_descriptor_refused_by_budget_not_truncated(self):
        effect = {"id": "ec.test.enums", "gpu": False, "params": [
            {"id": f"p{i:02d}", "type": "enum",
             "options": [f"option_{j:02d}_abcdefghijkl"
                         for j in range(32)],
             "default": "option_00_abcdefghijkl"} for i in range(64)]}
        self.assert_code("response_budget_exceeded",
                         describe_effect, effect)

    def test_before_after_lists_not_aliased(self):
        out = preview(blur(), {}, {})
        self.assertIsNot(out["before"]["tint"], out["after"]["tint"])
        out["after"]["tint"][0] = 0.0
        self.assertEqual(out["before"]["tint"][0], 1.0)
