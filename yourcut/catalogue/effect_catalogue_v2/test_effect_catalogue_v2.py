"""Tests du prototype corrigé v2 (fixtures synthétiques, aucun réel).

Lancer : python3 -m unittest \
  yourcut.catalogue.effect_catalogue_v2.test_effect_catalogue_v2 -v
"""
import copy
import json
import math
import unicodedata
import unittest
from decimal import Decimal

from yourcut.catalogue.effect_catalogue_v2 import (
    DETAIL_BUDGET_BYTES, ERRORS_BUDGET_BYTES, PAGE_BUDGET_BYTES,
    SUMMARY_BUDGET_BYTES, VALIDATE_BUDGET_BYTES,
    Catalogue, classify_param, parse_registry, small_registry,
    synthetic_registry,
)

EMOJI = "\U0001F600"


def sizes(obj):
    """Tailles JSON compactes dans les deux modes d'encodage."""
    return (
        len(json.dumps(obj, ensure_ascii=False,
                       separators=(",", ":")).encode("utf-8")),
        len(json.dumps(obj, ensure_ascii=True,
                       separators=(",", ":")).encode("utf-8")),
    )


def assert_under(test, obj, budget):
    for size in sizes(obj):
        test.assertLessEqual(size, budget)


def codes(result):
    return [e.code for e in result.errors]


def effect(**over):
    base = {"id": "ec.blur.soft", "name": "Soft Blur", "category": "Blur",
            "gpu": True, "status": "complete",
            "params": [{"id": "radius", "type": "number", "min": 0.0,
                        "max": 50.0, "default": 5.0}]}
    base.update(over)
    return base


def registry(*effects):
    return {"version": "1", "effects": list(effects)}


def catalogue_of(*effects):
    result = parse_registry(registry(*effects))
    assert result.ok, result.errors
    return result.catalogue


class TestFixtures308(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = parse_registry(synthetic_registry())
        assert cls.result.ok, cls.result.errors
        cls.cat = cls.result.catalogue

    def test_summary_exact(self):
        s = self.cat.summary()
        self.assertEqual(len(self.cat), 308)
        self.assertEqual(s["registry_version"], "1")
        self.assertEqual((s["effects"], s["gpu"], s["params"]), (308, 280, 644))
        self.assertEqual(s["effect_tiers"], {"P1": 279, "P2": 28, "P3": 1})
        self.assertEqual(s["param_tiers"], {"P1": 614, "P2": 28, "P3": 2})
        self.assertEqual((s["writable"], s["conditional"], s["read_only"]),
                         (279, 1, 28))
        self.assertEqual(s["refusals_by_code"],
                         {"layer_reference": 18, "unknown_param_type": 10})
        self.assertEqual((s["degraded"], s["params_omitted"]), (0, 0))
        self.assertEqual(s["categories_total"], 15)
        self.assertFalse(s["categories_truncated"])
        assert_under(self, s, SUMMARY_BUDGET_BYTES)

    def test_category_slug_exact_first(self):
        # Slug exact sensible à la casse d'abord, sinon affichage.
        self.assertEqual(self.cat.list_effects(category="simulation").total, 22)
        self.assertEqual(self.cat.list_effects(category="Simulation").total, 23)
        self.assertEqual(self.cat.list_effects(category="sim").total, 1)
        self.assertEqual(self.cat.list_effects(category="SIMULATION").total, 23)
        self.assertEqual(self.cat.list_effects(category="blur").total, 22)
        self.assertEqual(self.cat.list_effects(category="Blur").total, 22)
        writable = self.cat.list_effects(category="Simulation",
                                         writable_only=True)
        self.assertEqual(writable.total, 20)  # 20 P1, 2 P2, 1 P3
        self.assertEqual(self.cat.list_effects(
            category="simulation", writable_only=True).total, 20)
        unknown = self.cat.list_effects(category="Sim")
        self.assertEqual(codes(unknown), ["unknown_category"])
        self.assertLessEqual(len(unknown.errors[0].message), 256)

    def test_pagination_coverage_and_refusals(self):
        seen = []
        for n in range(1, 8):
            page = self.cat.list_effects(page=n, page_size=50)
            self.assertTrue(page.ok)
            seen += [i["id"] for i in page.items]
            assert_under(self, page.to_dict(), PAGE_BUDGET_BYTES)
        self.assertEqual((len(seen), len(set(seen))), (308, 308))
        for kwargs, code in [
                ({"page": 0}, "invalid_page"),
                ({"page": 10 ** 5000}, "invalid_page"),
                ({"page": True}, "invalid_page"),
                ({"page_size": 51}, "invalid_page_size"),
                ({"page_size": 10 ** 5000}, "invalid_page_size"),
                ({"tier": "P4"}, "unknown_tier"),
                ({"tier": 10 ** 5000}, "unknown_tier"),
                ({"gpu_only": "yes"}, "invalid_filter"),
                ({"query": "x" * 100000}, "invalid_query"),
                ({"category": "x" * 100000}, "unknown_category"),
                ({"page": 8, "page_size": 50}, "page_out_of_range")]:
            page = self.cat.list_effects(**kwargs)
            self.assertFalse(page.ok, kwargs)
            self.assertIn(code, codes(page), kwargs)
            self.assertEqual(page.items, ())
            assert_under(self, page.to_dict(), PAGE_BUDGET_BYTES)

    def test_fixtures_deep_copy_isolation(self):
        first = synthetic_registry()
        for eff in first["effects"]:
            eff["name"] = "MUTATED"
            for param in eff["params"]:
                if param.get("type") == "enum":
                    param["options"].append("HACK")
                if param.get("type") == "color":
                    param["default"].append(9.9)
            if eff.get("limits"):
                eff["limits"].append("HACK")
        first["effects"].clear()
        fresh = synthetic_registry()
        self.assertEqual(len(fresh["effects"]), 308)
        self.assertNotIn("MUTATED", [e["name"] for e in fresh["effects"]])
        for eff in fresh["effects"]:
            for param in eff["params"]:
                self.assertNotIn("HACK", param.get("options", []))
            self.assertNotIn("HACK", eff.get("limits", []))
        small = small_registry()
        small["effects"][0]["params"][3]["options"].append("HACK")
        self.assertEqual(
            small_registry()["effects"][0]["params"][3]["options"],
            ["draft", "final"])

    def test_parse_and_outputs_do_not_share_mutable_state(self):
        reg = synthetic_registry()
        snapshot = copy.deepcopy(reg)
        cat = parse_registry(reg).catalogue
        self.assertEqual(reg, snapshot)
        detail = cat.get_effect("ec.sim.ccparticleworld").effect
        detail["limits"].append("HACK")
        detail["params"].clear()
        again = cat.get_effect("ec.sim.ccparticleworld").effect
        self.assertEqual(len(again["limits"]), 2)
        self.assertEqual(len(again["params"]), 2)
        page = cat.list_effects()
        page.items[0]["name"] = "HACK"
        self.assertNotEqual(cat.list_effects().items[0]["name"], "HACK")
        summary = cat.summary()
        summary["categories"].append("HACK")
        self.assertNotIn("HACK", cat.summary()["categories"])


class TestBudgetsWorstCase(unittest.TestCase):
    def test_page_full_worst_legitimate_accepted(self):
        effects = []
        for i in range(50):
            slug = f"c{i:02d}" + "x" * 21  # slug 24 caractères
            effects.append({
                "id": f"ec.{slug}.effect_{i:02d}",
                "name": EMOJI * 48, "category": EMOJI * 24,
                "gpu": True, "status": "complete",
                "params": [{"id": f"p{j:02d}", "type": "boolean",
                            "default": True} for j in range(64)],
            })
        cat = catalogue_of(*effects)
        page = cat.list_effects(page=1, page_size=50)
        self.assertTrue(page.ok)
        self.assertEqual(len(page.items), 50)
        self.assertTrue(all(i["writable"] for i in page.items))
        assert_under(self, page.to_dict(), PAGE_BUDGET_BYTES)

    def _enum_params(self, count):
        params = []
        for i in range(count):
            options = [EMOJI * 22 + f"{j:02d}" for j in range(32)]
            params.append({"id": f"mode_{i:02d}", "type": "enum",
                           "options": options, "default": options[0]})
        return params

    def test_detail_worst_legitimate_accepted_writable(self):
        cat = catalogue_of(effect(params=self._enum_params(7)))
        detail = cat.get_effect("ec.blur.soft")
        self.assertTrue(detail.ok)
        self.assertEqual(detail.effect["exposure"], "writable")
        self.assertEqual(detail.effect["params_omitted"], 0)
        assert_under(self, detail.to_dict(), DETAIL_BUDGET_BYTES)

    def test_detail_over_budget_degraded_and_truncated(self):
        cat = catalogue_of(effect(params=self._enum_params(20)))
        detail = cat.get_effect("ec.blur.soft").effect
        self.assertEqual((detail["tier"], detail["exposure"],
                          detail["degraded"]), ("P2", "read_only", True))
        self.assertIn("detail_budget_exceeded", detail["refusal_codes"])
        self.assertEqual(detail["params_total"], 20)
        self.assertGreater(detail["params_omitted"], 0)
        self.assertEqual(detail["param_count"] + detail["params_omitted"], 20)
        assert_under(self, detail, DETAIL_BUDGET_BYTES)
        refused = cat.validate_params("ec.blur.soft", {})
        self.assertEqual(codes(refused), ["not_writable_p2"])

    def test_normalized_and_limits_worst_accepted(self):
        params = []
        for i in range(64):
            pid = ("p" + f"{i:02d}" + "x" * 29)[:32]
            params.append({"id": pid, "type": "enum",
                           "options": [EMOJI * 24], "default": EMOJI * 24})
        cat = catalogue_of(effect(
            status="partial", limits=[EMOJI * 96] * 4, params=params))
        result = cat.validate_params("ec.blur.soft", {},
                                     acknowledge_limits=True)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(len(result.normalized), 64)
        assert_under(self, result.to_dict(), VALIDATE_BUDGET_BYTES)
        assert_under(self, cat.get_effect("ec.blur.soft").to_dict(),
                     DETAIL_BUDGET_BYTES)

    def test_errors_and_summary_worst_bounded(self):
        bad = registry(*[effect(id=f"bad-{i}") for i in range(100)])
        result = parse_registry(bad)
        self.assertFalse(result.ok)
        self.assertEqual(len(result.errors), 20)  # marqueur inclus
        self.assertEqual(result.errors[-1].code, "errors_truncated")
        self.assertGreaterEqual(result.errors_total, 100)
        assert_under(self, result.to_dict(), ERRORS_BUDGET_BYTES)

        many = []
        for i in range(1024):
            slug = (f"c{i:04d}" + "x" * 20)[:24]
            many.append(effect(id=f"ec.{slug}.a", name="A",
                               category="Cat", params=[]))
        summary = catalogue_of(*many).summary()
        self.assertEqual(summary["categories_total"], 1024)
        self.assertEqual(len(summary["categories"]), 32)
        self.assertTrue(summary["categories_truncated"])
        assert_under(self, summary, SUMMARY_BUDGET_BYTES)

        cat = catalogue_of(effect())
        refused = cat.validate_params(
            "ec.blur.soft", {f"unknown_{i}": 1 for i in range(128)})
        self.assertEqual(len(refused.errors), 20)
        self.assertEqual(refused.errors_total, 128)
        self.assertEqual(refused.normalized, {})
        assert_under(self, refused.to_dict(), VALIDATE_BUDGET_BYTES)


class TestArithmeticHonest(unittest.TestCase):
    def _number_cat(self, default=0, lo=0, hi=10 ** 10, step=0.001):
        return catalogue_of(effect(params=[{
            "id": "a", "type": "number", "min": lo, "max": hi,
            "default": default, "quantization": step}]))

    def test_scale_probes_default_and_explicit(self):
        bad_default = parse_registry(registry(effect(params=[{
            "id": "a", "type": "number", "min": 0, "max": 10,
            "default": 0.3000000009, "quantization": 0.001}])))
        detail = bad_default.catalogue.get_effect("ec.blur.soft").effect
        self.assertEqual(detail["params"][0]["refusal_code"],
                         "invalid_default")
        cat = self._number_cat(default=999999999.999)
        self.assertTrue(cat.validate_params(
            "ec.blur.soft", {"a": 999999999.999}).ok)
        self.assertEqual(codes(cat.validate_params(
            "ec.blur.soft", {"a": 0.3000000009})), ["not_quantized"])
        # 0.1+0.2 : 17 chiffres significatifs, au-dessus du plafond de
        # précision borné -> invalid_number (jamais accepté en silence).
        self.assertEqual(codes(cat.validate_params(
            "ec.blur.soft", {"a": 0.1 + 0.2})), ["invalid_number"])
        self.assertTrue(cat.validate_params(
            "ec.blur.soft", {"a": Decimal("0.3")}).ok)

    def test_json_decimal_exact_at_source(self):
        text = ('{"version":"1","effects":[{"id":"ec.blur.a","name":"A",'
                '"category":"Blur","gpu":true,"status":"complete",'
                '"params":[{"id":"a","type":"number","min":0,"max":10,'
                '"default":1.0000000000000001,"quantization":0.001}]}]}')
        detail = parse_registry(text).catalogue.get_effect(
            "ec.blur.a").effect
        # En float, 1.0000000000000001 s'effondrerait en 1.0 (P1) ;
        # Decimal à la source + plafond de précision : P2 honnête.
        self.assertEqual(detail["params"][0]["tier"], "P2")
        ok_text = text.replace("1.0000000000000001", "1.001")
        detail = parse_registry(ok_text).catalogue.get_effect(
            "ec.blur.a").effect
        self.assertEqual(detail["params"][0]["tier"], "P1")

    def test_negative_zero_normalized_everywhere(self):
        cat = catalogue_of(effect(params=[{
            "id": "a", "type": "number", "min": -0.0, "max": 1.0,
            "default": -0.0}]))
        detail = cat.get_effect("ec.blur.soft").effect
        self.assertEqual(json.dumps(detail["params"][0]["min"]), "0.0")
        self.assertEqual(json.dumps(detail["params"][0]["default"]), "0.0")
        result = cat.validate_params("ec.blur.soft", {"a": -0.0})
        self.assertTrue(result.ok)
        self.assertEqual(math.copysign(1.0, result.normalized["a"]), 1.0)

    def test_bounds_and_step_edges(self):
        cases = [
            # bornes hors pas
            ({"id": "a", "type": "number", "min": 0.0004, "max": 1,
              "default": 0.001}, "invalid_bounds"),
            # étendue inférieure au pas effectif
            ({"id": "a", "type": "number", "min": 0, "max": 1e-12,
              "default": 0}, "invalid_quantization"),
            # pas au-dessus de l'étendue
            ({"id": "a", "type": "number", "min": 0, "max": 100,
              "default": 0, "quantization": 200}, "invalid_quantization"),
            # pas minuscule / énorme / non fini
            ({"id": "a", "type": "number", "min": 0, "max": 1,
              "default": 0, "quantization": 5e-324},
             "invalid_quantization"),
            ({"id": "a", "type": "number", "min": 0, "max": 1,
              "default": 0, "quantization": 1e308},
             "invalid_quantization"),
            ({"id": "a", "type": "number", "min": 0, "max": 1,
              "default": 0, "quantization": float("nan")},
             "invalid_quantization"),
            # color : pas 0.3 ne divise pas 1 ; défaut hors milli sans pas
            ({"id": "a", "type": "color", "default": [0, 0, 0],
              "quantization": 0.3}, "invalid_quantization"),
            ({"id": "a", "type": "color", "default": [0.1234, 0, 0]},
             "invalid_default"),
            ({"id": "a", "type": "point", "min": 0, "max": 1,
              "default": [0.1234, 0]}, "invalid_default"),
            # bornes infinies en float
            ({"id": "a", "type": "number", "min": -1e308, "max": 1e308,
              "default": 0}, "invalid_bounds"),
        ]
        for raw, code in cases:
            spec = classify_param(raw)
            self.assertEqual((spec.tier, spec.refusal_code),
                             ("P2", code), raw)
        ok = classify_param({"id": "a", "type": "color",
                             "default": [0.25, 0.5, 1],
                             "quantization": 0.25})
        self.assertEqual(ok.tier, "P1")

    def test_step_matrix_boolean_enum_integer(self):
        for logical, base in [
                ("boolean", {"default": True}),
                ("enum", {"options": ["x"], "default": "x"})]:
            for step, tier in [(None, "P1"), (0, "P1"), (0.5, "P1"),
                               ("abc", "P2"), (True, "P2"),
                               (float("nan"), "P2"), (10 ** 400, "P2"),
                               (-1, "P2")]:
                raw = {"id": "a", "type": logical, **base}
                if step is not None:
                    raw["quantization"] = step
                spec = classify_param(raw)
                self.assertEqual(spec.tier, tier, (logical, step))
                self.assertIsNone(spec.quantization)  # ignoré, non stocké
        for step, tier in [(None, "P1"), (1, "P1"), (1.0, "P1"),
                           (True, "P2"), (2, "P2"), (0, "P2"), (0.5, "P2")]:
            raw = {"id": "a", "type": "integer", "min": 0, "max": 3,
                   "default": 1}
            if step is not None:
                raw["quantization"] = step
            spec = classify_param(raw)
            self.assertEqual(spec.tier, tier, step)
            self.assertIsNone(spec.quantization)


class TestStrictContract(unittest.TestCase):
    def test_duplicate_json_keys_all_levels(self):
        texts = [
            '{"version":"1","version":"1","effects":[]}',
            '{"version":"1","effects":[{"id":"ec.blur.a","name":"A",'
            '"category":"Blur","gpu":true,"status":"complete",'
            '"params":[{"id":"l","type":"layer_ref"}],"params":[]}]}',
            '{"version":"1","effects":[{"id":"ec.blur.a","name":"A",'
            '"category":"Blur","gpu":true,"status":"complete",'
            '"params":[{"id":"a","type":"boolean","default":true,'
            '"default":false}]}]}',
            # doublon dans un objet inconnu / P2 : structurel aussi
            '{"version":"1","effects":[{"id":"ec.blur.a","name":"A",'
            '"category":"Blur","gpu":true,"status":"complete",'
            '"params":[{"id":"l","type":"layer_ref",'
            '"default":{"x":1,"x":2}}]}]}',
        ]
        for text in texts:
            result = parse_registry(text)
            self.assertFalse(result.ok, text)
            self.assertIsNone(result.catalogue)
            self.assertIn("duplicate_key", codes(result), text)
            self.assertLessEqual(len(result.errors[0].path), 96)

    def test_version_negotiated(self):
        for raw, code in [
                (synthetic_registry()["effects"], "invalid_registry"),
                ({"effects": [effect()]}, "missing_version"),
                ({"version": "synthetic-308-v1", "effects": [effect()]},
                 "unsupported_version"),
                ({"version": "2", "effects": [effect()]},
                 "unsupported_version"),
                ({"version": " ", "effects": [effect()]},
                 "unsupported_version"),
                ({"version": 1, "effects": [effect()]},
                 "unsupported_version"),
                ({"version": "1", "effects": [effect()], "extra": 1},
                 "unknown_root_field")]:
            result = parse_registry(raw)
            self.assertFalse(result.ok, raw)
            self.assertIn(code, codes(result), raw)
        spaced = parse_registry({"version": " 1 ", "effects": [effect()]})
        self.assertTrue(spaced.ok)
        self.assertEqual(spaced.catalogue.registry_version, "1")

    def test_relevance_matrix_complete(self):
        bases = {
            "number": {"min": 0, "max": 1, "default": 0.5},
            "integer": {"min": 0, "max": 3, "default": 1},
            "boolean": {"default": True},
            "enum": {"options": ["x"], "default": "x"},
            "color": {"default": [0, 0, 0]},
            "point": {"min": 0, "max": 1, "default": [0.5, 0.5]},
        }
        irrelevant = {
            "number": ["options"],
            "integer": ["options"],
            "boolean": ["min", "max", "options", "unit"],
            "enum": ["min", "max", "unit"],
            "color": ["min", "max", "options", "unit"],
            "point": ["options"],
        }
        values = {"min": 0, "max": 1, "options": ["x"], "unit": "px"}
        for logical, base in bases.items():
            ok = classify_param({"id": "a", "type": logical, **base})
            self.assertEqual(ok.tier, "P1", logical)
            for field_name in irrelevant[logical]:
                spec = classify_param({"id": "a", "type": logical, **base,
                                       field_name: values[field_name]})
                self.assertEqual(spec.tier, "P2", (logical, field_name))
                self.assertIn("irrelevant_field", spec.refusal_codes)
            spec = classify_param({"id": "a", "type": logical, **base,
                                   "typo_field": 1})
            self.assertIn("unknown_param_field", spec.refusal_codes)
        # Types P2/inconnus : champs en trop signalés, motif principal gardé.
        for raw, primary in [
                ({"id": "a", "type": "layer_ref", "min": "zzz",
                  "default": 1, "options": ["x"], "unit": 123},
                 "layer_reference"),
                ({"id": "a", "type": "hologram", "default": 1},
                 "unknown_param_type")]:
            spec = classify_param(raw)
            self.assertEqual(spec.tier, "P2")
            self.assertIn(primary, spec.refusal_codes)
            self.assertIn("irrelevant_field", spec.refusal_codes)

    def test_aliases(self):
        self.assertEqual(classify_param(
            {"id": "a", "name": "a", "type": "boolean",
             "kind": "boolean", "default": True}).tier, "P1")
        for raw in [
                {"id": "a", "name": "b", "type": "boolean",
                 "default": True},
                {"id": "a", "type": "boolean", "kind": "enum",
                 "default": True},
                {"id": ["x"], "name": ["x"], "type": "boolean",
                 "default": True},
                {"id": "a", "type": "number", "min": 0, "max": 1,
                 "default": 0, "quantization": 0.001, "step": 0.01}]:
            spec = classify_param(raw)
            self.assertEqual(spec.tier, "P2", raw)
            self.assertIn("alias_conflict", spec.refusal_codes, raw)
        # params + parameters : parameters inconnu, effet dégradé.
        cat = catalogue_of(effect(parameters=[]))
        detail = cat.get_effect("ec.blur.soft").effect
        self.assertEqual(detail["exposure"], "read_only")
        self.assertIn("unknown_effect_field", detail["refusal_codes"])
        # param: (faute de frappe) : double signal structurel.
        broken = effect()
        broken["param"] = broken.pop("params")
        result = parse_registry(registry(broken))
        self.assertFalse(result.ok)
        self.assertIn("missing_effect_field", codes(result))
        self.assertIn("unknown_effect_field", codes(result))

    def test_nfc_everywhere(self):
        nfd_cafe = unicodedata.normalize("NFD", "Café")
        nfc_cafe = unicodedata.normalize("NFC", "Café")
        cat = catalogue_of(effect(name=nfd_cafe, category=nfd_cafe))
        detail = cat.get_effect("ec.blur.soft").effect
        self.assertEqual(detail["name"], nfc_cafe)
        self.assertEqual(detail["category"], nfc_cafe)
        self.assertEqual(cat.list_effects(category=nfd_cafe).total, 1)
        self.assertEqual(cat.list_effects(category=nfc_cafe).total, 1)
        self.assertEqual(cat.list_effects(query=nfd_cafe).total, 1)
        # Options NFC/NFD = doublon après NFC ; défaut NFD accepté.
        dup = classify_param({"id": "a", "type": "enum",
                              "options": [nfc_cafe, nfd_cafe],
                              "default": nfc_cafe})
        self.assertEqual(dup.refusal_code, "invalid_enum_options")
        ok = classify_param({"id": "a", "type": "enum",
                             "options": [nfc_cafe], "default": nfd_cafe})
        self.assertEqual((ok.tier, ok.default), ("P1", nfc_cafe))
        cat2 = catalogue_of(effect(params=[{
            "id": "mode", "type": "enum", "options": [nfc_cafe],
            "default": nfc_cafe}]))
        result = cat2.validate_params("ec.blur.soft", {"mode": nfd_cafe})
        self.assertTrue(result.ok)
        self.assertEqual(result.normalized["mode"], nfc_cafe)

    def test_alphabet_and_category_coherence(self):
        for bad_name in ["\ud800", "a\u202eb", "a\u200bb", "a\x7fb",
                         "a\tb"]:
            cat = catalogue_of(effect(name=bad_name))
            detail = cat.get_effect("ec.blur.soft").effect
            self.assertEqual(detail["exposure"], "read_only", repr(bad_name))
            self.assertIn("effect_invalid_characters",
                          detail["refusal_codes"])
            json.dumps(detail, ensure_ascii=False).encode("utf-8")
        spec = classify_param({"id": "a", "type": "enum",
                               "options": ["a\u202e"], "default": "a\u202e"})
        self.assertEqual(spec.tier, "P2")
        # Même slug, affichages casefold égaux : cohérent.
        cat = catalogue_of(
            effect(id="ec.blur.a", category="Blur"),
            effect(id="ec.blur.b", category="blur"))
        self.assertEqual(cat.summary()["writable"], 2)
        # Même slug, affichages distincts : dégradés.
        cat = catalogue_of(
            effect(id="ec.blur.a", category="Blur"),
            effect(id="ec.blur.b", category="Flou"))
        self.assertEqual(cat.summary()["writable"], 0)
        self.assertEqual(cat.summary()["degraded"], 2)
        detail = cat.get_effect("ec.blur.a").effect
        self.assertIn("inconsistent_category", detail["refusal_codes"])


class TestDegradationVsStructural(unittest.TestCase):
    def test_size_ceilings_degrade_not_kill(self):
        cases = [
            (effect(name="x" * 100000), "effect_field_too_long"),
            (effect(category="x" * 1000), "effect_field_too_long"),
            (effect(unknown_field=1), "unknown_effect_field"),
            (effect(limits=["limite"]), "limits_on_complete"),
            (effect(status="partial", limits=["x"] * 10),
             "too_many_limits"),
            (effect(params=[{"id": f"p{i}", "type": "boolean",
                             "default": True} for i in range(65)]),
             "too_many_params"),
        ]
        for raw, code in cases:
            result = parse_registry(registry(raw))
            self.assertTrue(result.ok, (code, result.errors))
            detail = result.catalogue.get_effect("ec.blur.soft").effect
            self.assertEqual((detail["tier"], detail["exposure"]),
                             ("P2", "read_only"), code)
            self.assertIn(code, detail["refusal_codes"], code)
            self.assertLessEqual(len(detail["name"]), 48)
            self.assertLessEqual(len(detail["category"]), 24)
            assert_under(self, detail, DETAIL_BUDGET_BYTES)
            refused = result.catalogue.validate_params("ec.blur.soft", {})
            self.assertFalse(refused.ok, code)

    def test_structural_identity_and_shape(self):
        dup = registry(effect(), effect())
        self.assertIn("duplicate_effect_id", codes(parse_registry(dup)))
        for mutate in [
                lambda e: e.update(id="blur.soft"),
                lambda e: e.update(id=10 ** 5000),
                lambda e: e.update(gpu="yes"),
                lambda e: e.update(status="beta"),
                lambda e: e.update(name=""),
                lambda e: e.update(params="radius"),
                lambda e: e.pop("name")]:
            broken = effect()
            mutate(broken)
            result = parse_registry(registry(broken))
            self.assertFalse(result.ok)
            self.assertIsNone(result.catalogue)
        dup_param = effect(params=[
            {"id": "a", "type": "boolean", "default": True},
            {"id": "a", "type": "boolean", "default": False}])
        self.assertIn("duplicate_param_id",
                      codes(parse_registry(registry(dup_param))))

    def test_partial_and_p2_exposure(self):
        cat = parse_registry(small_registry()).catalogue
        self.assertEqual(codes(cat.validate_params(
            "ec.sim.ccparticleworld", {"amount": 1})),
            ["p3_limits_not_acknowledged"])
        ok = cat.validate_params("ec.sim.ccparticleworld", {"amount": 1},
                                 acknowledge_limits=True)
        self.assertTrue(ok.ok)
        self.assertEqual(codes(cat.validate_params(
            "ec.sim.undocumented_partial", {}, acknowledge_limits=True)),
            ["partial_limits_missing"])
        self.assertEqual(codes(cat.validate_params(
            "ec.keying.advanced", {})), ["not_writable_p2"])
        detail = cat.get_effect("ec.keying.advanced").effect
        self.assertEqual(len(detail["refusal_motifs"]), 3)


class TestDirectEntriesBounded(unittest.TestCase):
    HOSTILE = [10 ** 5000, "x" * 100000, list(range(10000)), None, True,
               float("nan"), float("inf"), {"nested": [1, 2]}, b"x"]

    def test_classify_direct_caps(self):
        spec = classify_param({
            "id": "x" * 100000, "type": "enum",
            "options": ["y" * 100000], "default": "y" * 100000,
            "unit": "u" * 100000})
        self.assertEqual(spec.tier, "P2")
        self.assertLessEqual(len(spec.id), 32)
        self.assertEqual(spec.options, ())
        self.assertIsNone(spec.unit)
        spec = classify_param({"id": "a", "type": "t" * 100000})
        self.assertEqual(spec.raw_type, "<too_long>")
        spec = classify_param({"id": "a", "type": 10 ** 5000})
        self.assertEqual((spec.tier, spec.raw_type), ("P2", "<invalid>"))
        for raw in [None, 42, "x", [], {"id": "a"}]:
            self.assertEqual(classify_param(raw).tier, "P2", raw)

    def test_classify_field_sweep_no_exception(self):
        base = {"id": "a", "type": "number", "min": 0, "max": 10,
                "default": 1, "quantization": 0.001, "unit": "px"}
        for field_name in base:
            for hostile in self.HOSTILE:
                raw = dict(base)
                raw[field_name] = hostile
                spec = classify_param(raw)  # ne doit pas lever
                self.assertIn(spec.tier, ("P1", "P2"), (field_name, hostile))
                if hostile is None and field_name in ("unit",
                                                      "quantization"):
                    self.assertEqual(spec.tier, "P1", field_name)
                elif field_name == "type" and hostile is True:
                    self.assertEqual(spec.tier, "P2")
        # Nombre de champs borné avant boucle.
        raw = dict(base)
        raw.update({f"extra_{i}": i for i in range(20)})
        self.assertIn("too_many_fields", classify_param(raw).refusal_codes)

    def test_parse_direct_bounds_before_loops(self):
        self.assertIn("registry_too_large", codes(parse_registry(
            {"version": "1", "effects": [None] * 1025})))
        self.assertIn("invalid_registry", codes(parse_registry(
            {"version": "1", "effects": [effect()],
             **{f"x{i}": i for i in range(8)}})))
        big_effect = effect()
        big_effect.update({f"x{i}": i for i in range(30)})
        self.assertIn("invalid_effect",
                      codes(parse_registry(registry(big_effect))))
        for raw in [None, 42, 10 ** 5000, b"\xff\xfe", "{pas json",
                    "[" * 10000 + "]" * 10000, "\ud800",
                    "x" * (4 * 1024 * 1024 + 1)]:
            result = parse_registry(raw)
            self.assertFalse(result.ok, type(raw))
            self.assertIsNone(result.catalogue)
            for issue in result.errors:
                self.assertLessEqual(len(issue.message), 256)
                self.assertLessEqual(len(issue.path), 96)

    def test_call_arguments_bounded(self):
        cat = catalogue_of(effect())
        for bad_id in [None, 42, 10 ** 5000, "x" * 1000000, ["ec.blur.soft"],
                       {"id": 1}, ("ec.blur.soft",)]:
            detail = cat.get_effect(bad_id)
            self.assertFalse(detail.ok)
            self.assertEqual(codes(detail), ["unknown_effect"])
            self.assertIsNone(detail.suggestion)
        close = cat.get_effect("ec.blur.sof")
        self.assertEqual(close.suggestion, "ec.blur.soft")
        for params, code in [
                ([("radius", 1)], "invalid_params"),
                ({10 ** 5000: 1}, "unknown_param"),
                ({("a", 10 ** 5000): 1}, "unknown_param"),
                ({"x" * 100000: 1}, "unknown_param"),
                ({f"k{i}": i for i in range(129)}, "too_many_params"),
                ({"radius": 10 ** 5000}, "invalid_number"),
                ({"radius": "x" * 100000}, "invalid_type")]:
            result = cat.validate_params("ec.blur.soft", params)
            self.assertFalse(result.ok, code)
            self.assertIn(code, codes(result), params if code !=
                          "unknown_param" else code)
            for issue in result.errors:
                self.assertLessEqual(len(issue.message), 256)
                self.assertLessEqual(len(issue.path), 96)
            assert_under(self, result.to_dict(), VALIDATE_BUDGET_BYTES)
        self.assertEqual(codes(cat.validate_params(
            "ec.blur.soft", {}, acknowledge_limits="yes")),
            ["invalid_argument"])

    def test_catalogue_direct_construction_refused(self):
        with self.assertRaises(ValueError):
            Catalogue(())


class TestValidateParams(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = parse_registry(small_registry()).catalogue

    def test_defaults_and_refusals_fail_closed(self):
        result = self.cat.validate_params("ec.blur.soft", {"radius": 12.5})
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.normalized, {
            "radius": 12.5, "passes": 2, "repeat_edge": False,
            "quality": "draft", "tint": [1.0, 1.0, 1.0],
            "center": [0.5, 0.5]})
        refused = self.cat.validate_params("ec.blur.soft", {
            "radius": 999, "passes": True, "quality": "ultra",
            "tint": [1, 2, 0], "center": [0.5], "nope": 1})
        self.assertFalse(refused.ok)
        self.assertEqual(refused.normalized, {})
        self.assertEqual(sorted(codes(refused)), sorted([
            "out_of_bounds", "invalid_type", "invalid_enum",
            "out_of_bounds", "invalid_point", "unknown_param"]))
        # Le message invalid_enum ne recopie plus les options.
        enum_issue = [e for e in refused.errors
                      if e.code == "invalid_enum"][0]
        self.assertNotIn("draft", enum_issue.message)


if __name__ == "__main__":
    unittest.main()
