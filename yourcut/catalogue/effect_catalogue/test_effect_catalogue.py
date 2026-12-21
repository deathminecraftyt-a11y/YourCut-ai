"""Tests du prototype catalogue d'effets (fixtures synthétiques).

Lancer : python3 -m unittest yourcut.catalogue.effect_catalogue.test_effect_catalogue -v
"""
import copy
import json
import unittest

from yourcut.catalogue.effect_catalogue import (
    classify_param, parse_registry, small_registry, synthetic_registry,
)


def codes(result):
    return [e.code for e in result.errors]


class TestParse308(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = parse_registry(synthetic_registry())
        assert cls.result.ok, cls.result.errors
        cls.cat = cls.result.catalogue

    def test_308_unique_ids_and_summary(self):
        s = self.cat.summary()
        self.assertEqual(len(self.cat), 308)
        self.assertEqual(len(set(self.cat.ids)), 308)
        self.assertEqual(s["effects"], 308)
        self.assertEqual(s["gpu"], 280)
        self.assertEqual(s["params"], 644)
        self.assertEqual(s["effect_tiers"], {"P1": 279, "P2": 28, "P3": 1})
        # params : P3 = les 2 du partiel ; P2 = 18 layer_ref + 10 inconnus
        self.assertEqual(s["param_tiers"], {"P1": 614, "P2": 28, "P3": 2})
        self.assertEqual(s["writable"], 279)
        self.assertEqual(s["conditional"], 1)
        self.assertEqual(s["read_only"], 28)
        self.assertEqual(s["refusals_by_code"],
                         {"layer_reference": 18, "unknown_param_type": 10})
        self.assertEqual(s["registry_version"], "synthetic-308-v1")
        # chaque paramètre est classé ou porte un motif
        for eid in self.cat.ids:
            for p in self.cat.get_effect(eid).effect["params"]:
                self.assertIn(p["tier"], ("P1", "P2", "P3"))
                if p["tier"] == "P2":
                    self.assertTrue(p["motif"])

    def test_parse_json_text_and_list_forms(self):
        as_json = parse_registry(json.dumps(synthetic_registry()))
        self.assertTrue(as_json.ok)
        self.assertEqual(len(as_json.catalogue), 308)
        as_list = parse_registry(synthetic_registry()["effects"])
        self.assertTrue(as_list.ok)
        self.assertIsNone(as_list.catalogue.registry_version)

    def test_sorted_by_id(self):
        self.assertEqual(list(self.cat.ids), sorted(self.cat.ids))


class TestPaginationCompacte(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = parse_registry(synthetic_registry()).catalogue

    def test_default_page_compact_no_params_bounded(self):
        page = self.cat.list_effects()
        self.assertTrue(page.ok)
        self.assertEqual((page.total, page.pages, len(page.items)),
                         (308, 7, 50))
        self.assertTrue(page.has_next)
        self.assertFalse(page.has_prev)
        for item in page.items:
            self.assertNotIn("params", item)
            self.assertEqual(
                set(item),
                {"id", "name", "category", "category_slug", "gpu", "tier",
                 "exposure", "writable", "param_count"})
        # réponse bornée : une page compacte reste petite
        self.assertLess(len(json.dumps(page.to_dict())), 20_000)

    def test_last_page_and_full_coverage_no_overlap(self):
        seen = []
        for n in range(1, 8):
            page = self.cat.list_effects(page=n, page_size=50)
            self.assertTrue(page.ok)
            seen += [i["id"] for i in page.items]
        self.assertEqual(len(seen), 308)
        self.assertEqual(len(set(seen)), 308)
        last = self.cat.list_effects(page=7, page_size=50)
        self.assertEqual(len(last.items), 8)
        self.assertFalse(last.has_next)
        self.assertTrue(last.has_prev)

    def test_filters(self):
        blur = self.cat.list_effects(category="blur", page_size=100)
        self.assertTrue(blur.ok)
        self.assertTrue(all(i["category_slug"] == "blur" for i in blur.items))
        self.assertEqual(blur.total, 22)  # 307 synthétiques / 14 catégories
        by_display = self.cat.list_effects(category="Blur", page_size=100)
        self.assertEqual(by_display.total, blur.total)
        gpu = self.cat.list_effects(gpu_only=True, page_size=100)
        self.assertEqual(gpu.total, 280)
        p2 = self.cat.list_effects(tier="P2", page_size=100)
        self.assertEqual(p2.total, 28)
        self.assertTrue(all(not i["writable"] for i in p2.items))
        p3 = self.cat.list_effects(tier="P3")
        self.assertEqual([i["id"] for i in p3.items],
                         ["ec.sim.ccparticleworld"])
        writable = self.cat.list_effects(writable_only=True, page_size=100)
        self.assertEqual(writable.total, 279)
        query = self.cat.list_effects(query="synthetic effect 042")
        self.assertEqual(query.total, 1)
        empty = self.cat.list_effects(query="zzz-absent")
        self.assertTrue(empty.ok)
        self.assertEqual((empty.total, empty.pages, empty.items), (0, 0, ()))

    def test_pagination_refusals_honest_no_clamp(self):
        for kwargs, code in [
                ({"page": 0}, "invalid_page"),
                ({"page": "2"}, "invalid_page"),
                ({"page": True}, "invalid_page"),
                ({"page_size": 0}, "invalid_page_size"),
                ({"page_size": 101}, "invalid_page_size"),
                ({"page_size": 308}, "invalid_page_size"),
                ({"category": "nope"}, "unknown_category"),
                ({"tier": "P4"}, "unknown_tier"),
                ({"gpu_only": "yes"}, "invalid_filter"),
                ({"query": "x" * 129}, "invalid_query"),
                ({"page": 8, "page_size": 50}, "page_out_of_range")]:
            page = self.cat.list_effects(**kwargs)
            self.assertFalse(page.ok, kwargs)
            self.assertIn(code, codes(page), kwargs)
            self.assertEqual(page.items, ())


class TestClassification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = parse_registry(small_registry()).catalogue

    def test_p1_all_simple_types(self):
        detail = self.cat.get_effect("ec.blur.soft").effect
        self.assertEqual((detail["tier"], detail["exposure"]),
                         ("P1", "writable"))
        types = {p["id"]: p["type"] for p in detail["params"]}
        self.assertEqual(types, {
            "radius": "number", "passes": "integer",
            "repeat_edge": "boolean", "quality": "enum",
            "tint": "color", "center": "point"})
        radius = detail["params"][0]
        self.assertEqual(radius["quantization"], 0.001)  # milli défaut

    def test_p2_motifs_per_param(self):
        detail = self.cat.get_effect("ec.keying.advanced").effect
        self.assertEqual((detail["tier"], detail["exposure"]),
                         ("P2", "read_only"))
        refusals = {p["id"]: p.get("refusal_code") for p in detail["params"]}
        self.assertEqual(refusals, {
            "gain": None, "matte_layer": "layer_reference",
            "lut_file": "file_reference", "script": "expression"})
        self.assertEqual(len(detail["refusal_motifs"]), 3)
        unbounded = self.cat.get_effect("ec.color.unbounded").effect
        self.assertEqual(
            {p["id"]: p.get("refusal_code") for p in unbounded["params"]},
            {"exposure": "missing_bounds", "curve": "curve_not_modelled"})

    def test_p3_partial_conditional_and_undocumented_read_only(self):
        partial = self.cat.get_effect("ec.sim.ccparticleworld").effect
        self.assertEqual((partial["tier"], partial["exposure"]),
                         ("P3", "conditional"))
        self.assertEqual(partial["params"][0]["tier"], "P3")
        self.assertEqual(len(partial["limits"]), 2)
        undoc = self.cat.get_effect("ec.sim.undocumented_partial").effect
        self.assertEqual((undoc["tier"], undoc["exposure"]),
                         ("P3", "read_only"))
        self.assertTrue(any("limites" in m for m in undoc["refusal_motifs"]))

    def test_zero_param_effect_is_p1(self):
        solid = self.cat.get_effect("ec.generate.solid").effect
        self.assertEqual((solid["tier"], solid["param_count"]), ("P1", 0))

    def test_classify_param_edges(self):
        cases = [
            ({"id": "a", "type": "number", "min": 5, "max": 5,
              "default": 5}, "invalid_bounds"),
            ({"id": "a", "type": "number", "min": 0, "max": 1,
              "default": 2}, "invalid_default"),
            ({"id": "a", "type": "number", "min": 0, "max": 1},
             "missing_default"),
            ({"id": "a", "type": "enum", "default": "x"},
             "missing_enum_options"),
            ({"id": "a", "type": "enum", "options": ["x", "x"],
              "default": "x"}, "invalid_enum_options"),
            ({"id": "a", "type": "enum", "options": ["x"],
              "default": "y"}, "invalid_default"),
            ({"id": "a", "type": "color", "default": [2, 0, 0]},
             "invalid_default"),
            ({"id": "a", "type": "point", "min": 0, "max": 1,
              "default": [0.5]}, "invalid_default"),
            ({"id": "a", "type": "boolean", "default": 1},
             "invalid_default"),
            ({"id": "a", "type": "integer", "min": 0, "max": 3,
              "default": 1.5}, "invalid_default"),
            ({"id": "a", "type": "number", "min": 0, "max": 1,
              "default": 0.5, "quantization": 0},
             "invalid_quantization"),
            ({"id": "a", "type": "tracking"}, "tracking_reference"),
            ({"id": "a"}, "unknown_param_type"),
        ]
        for raw, code in cases:
            spec = classify_param(raw)
            self.assertEqual((spec.tier, spec.refusal_code), ("P2", code), raw)
            self.assertTrue(spec.motif)
        alias = classify_param({"id": "a", "type": "popup",
                                "options": ["x"], "default": "x"})
        self.assertEqual((alias.tier, alias.logical_type), ("P1", "enum"))


class TestValidateParams(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = parse_registry(small_registry()).catalogue

    def test_defaults_applied_and_values_normalized(self):
        r = self.cat.validate_params("ec.blur.soft", {"radius": 12.5})
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.normalized, {
            "radius": 12.5, "passes": 2, "repeat_edge": False,
            "quality": "draft", "tint": [1.0, 1.0, 1.0],
            "center": [0.5, 0.5]})
        partial = self.cat.validate_params(
            "ec.blur.soft", {"radius": 1}, apply_defaults=False)
        self.assertEqual(partial.normalized, {"radius": 1.0})

    def test_refusals_all_listed_fail_closed(self):
        r = self.cat.validate_params("ec.blur.soft", {
            "radius": 999, "passes": True, "quality": "ultra",
            "tint": [1, 2, 0], "center": [0.5], "nope": 1})
        self.assertFalse(r.ok)
        self.assertEqual(r.normalized, {})
        self.assertEqual(sorted(codes(r)), sorted([
            "out_of_bounds", "invalid_type", "invalid_enum",
            "out_of_bounds", "invalid_point", "unknown_param"]))

    def test_quantization_milli(self):
        bad = self.cat.validate_params("ec.blur.soft", {"radius": 1.2345})
        self.assertEqual(codes(bad), ["not_quantized"])
        good = self.cat.validate_params("ec.blur.soft", {"radius": 1.234})
        self.assertTrue(good.ok)

    def test_unknown_effect_with_suggestion(self):
        r = self.cat.validate_params("ec.blur.sof", {})
        self.assertEqual(codes(r), ["unknown_effect"])
        detail = self.cat.get_effect("ec.blur.sof")
        self.assertEqual(detail.suggestion, "ec.blur.soft")
        self.assertEqual(codes(self.cat.get_effect(None)), ["unknown_effect"])

    def test_p2_write_refused_even_empty(self):
        for params in ({}, {"gain": 1.0}):
            r = self.cat.validate_params("ec.keying.advanced", params)
            self.assertFalse(r.ok)
            self.assertEqual(codes(r), ["not_writable_p2"])
            self.assertIn("calque", r.errors[0].message)

    def test_p3_requires_acknowledged_limits(self):
        refused = self.cat.validate_params(
            "ec.sim.ccparticleworld", {"amount": 20})
        self.assertEqual(codes(refused), ["p3_limits_not_acknowledged"])
        self.assertEqual(len(refused.limits), 2)
        ok = self.cat.validate_params(
            "ec.sim.ccparticleworld", {"amount": 20},
            acknowledge_limits=True)
        self.assertTrue(ok.ok)
        self.assertEqual(ok.normalized, {"amount": 20.0})
        undoc = self.cat.validate_params(
            "ec.sim.undocumented_partial", {}, acknowledge_limits=True)
        self.assertEqual(codes(undoc), ["partial_limits_missing"])

    def test_invalid_argument_shapes(self):
        self.assertEqual(
            codes(self.cat.validate_params("ec.blur.soft", [("radius", 1)])),
            ["invalid_params"])
        self.assertEqual(
            codes(self.cat.validate_params(
                "ec.blur.soft", {}, acknowledge_limits="yes")),
            ["invalid_argument"])


class TestParseRefusals(unittest.TestCase):
    def test_unreadable_registries(self):
        for raw, code in [(None, "invalid_registry"),
                          (42, "invalid_registry"),
                          ("{pas json", "invalid_json"),
                          (b"\xff\xfe", "invalid_json"),
                          ([], "empty_registry"),
                          ({"effects": []}, "empty_registry"),
                          ({"nope": []}, "invalid_registry")]:
            r = parse_registry(raw)
            self.assertFalse(r.ok, raw)
            self.assertIsNone(r.catalogue)
            self.assertIn(code, codes(r), raw)

    def test_structural_errors_fail_closed(self):
        base = small_registry()
        dup = copy.deepcopy(base)
        dup["effects"].append(copy.deepcopy(dup["effects"][0]))
        self.assertIn("duplicate_effect_id", codes(parse_registry(dup)))

        bad_id = copy.deepcopy(base)
        bad_id["effects"][0]["id"] = "blur.soft"
        self.assertIn("invalid_effect_id", codes(parse_registry(bad_id)))

        dup_param = copy.deepcopy(base)
        dup_param["effects"][0]["params"].append(
            {"id": "radius", "type": "boolean", "default": True})
        self.assertIn("duplicate_param_id", codes(parse_registry(dup_param)))

        no_param_id = copy.deepcopy(base)
        no_param_id["effects"][0]["params"].append({"type": "boolean"})
        self.assertIn("invalid_param_id", codes(parse_registry(no_param_id)))

        for mutate in [
                lambda e: e.update(gpu="yes"),
                lambda e: e.update(status="beta"),
                lambda e: e.update(name=""),
                lambda e: e.update(params="radius")]:
            broken = copy.deepcopy(base)
            mutate(broken["effects"][0])
            r = parse_registry(broken)
            self.assertFalse(r.ok)
            self.assertIsNone(r.catalogue)

    def test_limits_on_complete_warns_not_fails(self):
        reg = small_registry()
        reg["effects"][0]["limits"] = ["ne devrait pas être là"]
        r = parse_registry(reg)
        self.assertTrue(r.ok)
        self.assertEqual([w.code for w in r.warnings], ["limits_on_complete"])
        self.assertEqual(
            r.catalogue.get_effect("ec.blur.soft").effect["limits"], [])

    def test_registry_not_mutated(self):
        reg = synthetic_registry()
        snapshot = copy.deepcopy(reg)
        parse_registry(reg)
        self.assertEqual(reg, snapshot)


if __name__ == "__main__":
    unittest.main()
