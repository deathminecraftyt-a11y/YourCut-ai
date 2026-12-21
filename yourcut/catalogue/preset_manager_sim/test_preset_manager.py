"""Tests unittest du contrat presets immuables IA (prototype pur)."""

import copy
import dataclasses
import hashlib
import math
import unittest

from yourcut.catalogue.preset_manager_sim import (
    PresetError,
    PresetManager,
    build_unsigned_preset,
    parse_version,
    validate_preset,
)

SIGNER = "quantum-official"
_SECRET = "secret-de-test-uniquement"


def fake_signature(signer_id, content_hash):
    """Signature factice déterministe (128 hex) pour les tests seulement."""
    return hashlib.sha512(
        f"{_SECRET}:{signer_id}:{content_hash}".encode()
    ).hexdigest()


def fake_verifier(signer_id, content_hash, signature):
    return signature == fake_signature(signer_id, content_hash)


def make_doc(**overrides):
    doc = build_unsigned_preset(
        preset_id=overrides.pop("preset_id", "cinematic-teal"),
        name=overrides.pop("name", "Cinématique sarcelle"),
        kind=overrides.pop("kind", "color"),
        version=overrides.pop("version", "1.0.0"),
        licence=overrides.pop("licence", {"id": "Apache-2.0"}),
        parameters=overrides.pop("parameters", [
            {"id": "intensity", "type": "number", "value": 0.75,
             "min": 0.0, "max": 1.0, "unit": "ratio"},
            {"id": "grain", "type": "integer", "value": 12,
             "min": 0, "max": 100, "unit": "percent"},
            {"id": "vignette", "type": "boolean", "value": True,
             "unit": "none"},
            {"id": "look", "type": "enum", "value": "teal",
             "options": ["teal", "warm"], "unit": "none"},
        ]),
    )
    doc.update(overrides)
    return doc


def sign(doc, signer_id=SIGNER):
    doc = copy.deepcopy(doc)
    doc["signature"] = {
        "algorithm": "ed25519",
        "signer_id": signer_id,
        "signature": fake_signature(signer_id, doc["content_hash"]),
        "signed_hash": doc["content_hash"],
    }
    return doc


def manager():
    return PresetManager(trusted_signers={SIGNER}, verifier=fake_verifier)


class TestImportHappyPath(unittest.TestCase):
    def test_import_get_latest_list(self):
        mgr = manager()
        result = mgr.import_preset(sign(make_doc()))
        self.assertEqual(result.status, "imported")
        preset = result.preset
        self.assertEqual(preset.version, "1.0.0")
        self.assertEqual(preset.licence_id, "Apache-2.0")
        self.assertEqual(len(preset.content_hash), 64)
        self.assertIs(mgr.get("cinematic-teal", "1.0.0"), preset)
        self.assertIs(mgr.latest("cinematic-teal"), preset)
        self.assertEqual(mgr.list_presets(), (preset,))
        self.assertIsNone(mgr.get("cinematic-teal", "9.9.9"))
        self.assertIsNone(mgr.latest("inconnu"))

    def test_validate_preset_alone_does_not_check_trust(self):
        preset = validate_preset(sign(make_doc(), signer_id="autre"))
        self.assertEqual(preset.signer_id, "autre")


class TestRefusalsSignatureLicenceHash(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(PresetError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_unsigned_refused(self):
        self.assert_code("unsigned",
                         lambda: manager().import_preset(make_doc()))

    def test_missing_licence_refused(self):
        doc = make_doc()
        doc["licence"] = None
        self.assert_code("missing_licence",
                         lambda: manager().import_preset(sign(doc)))

    def test_unknown_licence_refused(self):
        with self.assertRaises(PresetError) as ctx:
            make_doc(licence={"id": "Propriétaire-Tout-Droits"})
        self.assertEqual(ctx.exception.code, "licence_not_allowed")

    def test_attribution_required(self):
        with self.assertRaises(PresetError) as ctx:
            make_doc(licence={"id": "CC-BY-4.0"})
        self.assertEqual(ctx.exception.code, "missing_attribution")
        doc = make_doc(licence={"id": "YourCut-Source-Available",
                                "attribution": "Basé sur YourCut AI by "
                                               "Quantum, créé par Nlox"})
        self.assertEqual(manager().import_preset(sign(doc)).status, "imported")

    def test_tampered_content_hash_mismatch(self):
        doc = sign(make_doc())
        doc["parameters"][0]["value"] = 0.5  # altération après signature
        self.assert_code("hash_mismatch",
                         lambda: manager().import_preset(doc))

    def test_missing_hash_refused(self):
        doc = sign(make_doc())
        del doc["content_hash"]
        self.assert_code("missing_hash",
                         lambda: manager().import_preset(doc))

    def test_signature_on_other_hash_refused(self):
        doc = sign(make_doc())
        doc["signature"]["signed_hash"] = "0" * 64
        self.assert_code("signature_hash_mismatch",
                         lambda: manager().import_preset(doc))

    def test_untrusted_signer_refused(self):
        doc = sign(make_doc(), signer_id="inconnu")
        self.assert_code("untrusted_signer",
                         lambda: manager().import_preset(doc))

    def test_invalid_signature_refused(self):
        doc = sign(make_doc())
        doc["signature"]["signature"] = "a" * 128
        self.assert_code("signature_invalid",
                         lambda: manager().import_preset(doc))

    def test_no_verifier_refused(self):
        mgr = PresetManager(trusted_signers={SIGNER}, verifier=None)
        self.assert_code("unsigned",
                         lambda: mgr.import_preset(sign(make_doc())))

    def test_verifier_exception_and_truthy_non_true_refused(self):
        def boom(*_args):
            raise RuntimeError("panne")
        mgr = PresetManager(trusted_signers={SIGNER}, verifier=boom)
        self.assert_code("signature_invalid",
                         lambda: mgr.import_preset(sign(make_doc())))
        mgr2 = PresetManager(trusted_signers={SIGNER},
                             verifier=lambda *a: 1)  # truthy mais pas True
        self.assert_code("signature_invalid",
                         lambda: mgr2.import_preset(sign(make_doc())))

    def test_empty_trusted_signers_refuses_all(self):
        mgr = PresetManager(trusted_signers=(), verifier=fake_verifier)
        self.assert_code("untrusted_signer",
                         lambda: mgr.import_preset(sign(make_doc())))


class TestBoundedParameters(unittest.TestCase):
    def assert_build_code(self, code, parameters):
        with self.assertRaises(PresetError) as ctx:
            make_doc(parameters=parameters)
        self.assertEqual(ctx.exception.code, code)

    def test_out_of_range_no_clamp(self):
        self.assert_build_code("out_of_range", [
            {"id": "x", "type": "number", "value": 1.5,
             "min": 0.0, "max": 1.0, "unit": "ratio"}])

    def test_unbounded_param_refused(self):
        self.assert_build_code("unbounded_param", [
            {"id": "x", "type": "number", "value": 0.5, "unit": "ratio"}])

    def test_nan_inf_and_bool_as_number_refused(self):
        self.assert_build_code("nan_or_inf", [
            {"id": "x", "type": "number", "value": math.nan,
             "min": 0.0, "max": 1.0, "unit": "ratio"}])
        self.assert_build_code("nan_or_inf", [
            {"id": "x", "type": "number", "value": math.inf,
             "min": 0.0, "max": 1.0, "unit": "ratio"}])
        self.assert_build_code("type_mismatch", [
            {"id": "x", "type": "number", "value": True,
             "min": 0.0, "max": 1.0, "unit": "ratio"}])

    def test_integer_rejects_float_and_huge(self):
        self.assert_build_code("type_mismatch", [
            {"id": "x", "type": "integer", "value": 2.0,
             "min": 0, "max": 10, "unit": "count"}])
        self.assert_build_code("out_of_range", [
            {"id": "x", "type": "integer", "value": 10**30,
             "min": 0, "max": 10**16, "unit": "count"}])

    def test_enum_value_outside_options(self):
        self.assert_build_code("out_of_range", [
            {"id": "x", "type": "enum", "value": "Teal",
             "options": ["teal"], "unit": "none"}])

    def test_duplicate_param_and_unknown_keys(self):
        param = {"id": "x", "type": "boolean", "value": True, "unit": "none"}
        self.assert_build_code("duplicate_param", [param, dict(param)])
        self.assert_build_code("unknown_keys", [
            {"id": "x", "type": "number", "value": 0.5, "min": 0.0,
             "max": 1.0, "unit": "ratio", "clamp": True}])

    def test_unknown_type_unit_kind_schema(self):
        self.assert_build_code("invalid_param_type", [
            {"id": "x", "type": "code", "value": "evil", "unit": "none"}])
        self.assert_build_code("invalid_unit", [
            {"id": "x", "type": "number", "value": 0.5, "min": 0.0,
             "max": 1.0, "unit": "parsecs"}])
        with self.assertRaises(PresetError) as ctx:
            make_doc(kind="plugin-binaire")
        self.assertEqual(ctx.exception.code, "invalid_kind")
        doc = sign(make_doc())
        doc["schema"] = "yourcut.preset/999"
        with self.assertRaises(PresetError) as ctx:
            validate_preset(doc)
        self.assertEqual(ctx.exception.code, "invalid_schema")

    def test_canonical_budget_exceeded(self):
        params = [
            {"id": f"p{i}", "type": "enum", "value": "a" * 64,
             "options": ["a" * 64] + [f"{j:064d}" for j in range(31)],
             "unit": "none"}
            for i in range(64)
        ]
        self.assert_build_code("response_budget_exceeded", params)

    def test_negative_zero_normalized(self):
        doc = make_doc(parameters=[
            {"id": "x", "type": "number", "value": -0.0,
             "min": -1.0, "max": 1.0, "unit": "ratio"}])
        preset = manager().import_preset(sign(doc)).preset
        self.assertEqual(preset.parameters[0].value, 0.0)
        self.assertEqual(math.copysign(1.0, preset.parameters[0].value), 1.0)


class TestVersionAndImmutability(unittest.TestCase):
    def test_strict_semver(self):
        self.assertEqual(parse_version("1.10.2"), (1, 10, 2))
        for bad in ("1.0", "v1.0.0", "01.0.0", "1.0.0-beta", "", None, 1):
            with self.assertRaises(PresetError) as ctx:
                parse_version(bad)
            self.assertEqual(ctx.exception.code, "invalid_version")

    def test_reimport_same_content_idempotent(self):
        mgr = manager()
        first = mgr.import_preset(sign(make_doc()))
        second = mgr.import_preset(sign(make_doc()))
        self.assertEqual(second.status, "already_present")
        self.assertIs(second.preset, first.preset)
        self.assertEqual(len(mgr.list_presets()), 1)

    def test_same_version_different_content_conflict(self):
        mgr = manager()
        mgr.import_preset(sign(make_doc()))
        changed = make_doc(name="Autre nom, même version")
        with self.assertRaises(PresetError) as ctx:
            mgr.import_preset(sign(changed))
        self.assertEqual(ctx.exception.code, "version_conflict")
        # L'original est intact.
        self.assertEqual(mgr.get("cinematic-teal", "1.0.0").name,
                         "Cinématique sarcelle")

    def test_new_version_allowed_old_kept_latest_semver(self):
        mgr = manager()
        mgr.import_preset(sign(make_doc(version="1.9.0")))
        mgr.import_preset(sign(make_doc(version="1.10.0", name="V2")))
        self.assertEqual(mgr.latest("cinematic-teal").version, "1.10.0")
        self.assertIsNotNone(mgr.get("cinematic-teal", "1.9.0"))
        self.assertEqual([p.version for p in mgr.list_presets()],
                         ["1.9.0", "1.10.0"])

    def test_returned_preset_is_frozen(self):
        preset = manager().import_preset(sign(make_doc())).preset
        with self.assertRaises(dataclasses.FrozenInstanceError):
            preset.name = "modifié"
        with self.assertRaises(TypeError):
            preset.parameter_map()["intensity"] = None
        self.assertIsInstance(preset.parameters, tuple)

    def test_input_mutation_after_import_has_no_effect(self):
        mgr = manager()
        doc = sign(make_doc())
        preset = mgr.import_preset(doc).preset
        doc["parameters"][0]["value"] = 0.1
        doc["name"] = "altéré"
        stored = mgr.get("cinematic-teal", "1.0.0")
        self.assertIs(stored, preset)
        self.assertEqual(stored.parameters[0].value, 0.75)
        self.assertEqual(stored.name, "Cinématique sarcelle")

    def test_no_mutation_or_mcp_api(self):
        mgr = manager()
        for forbidden in ("update", "delete", "remove", "register",
                          "register_mcp", "set_preset"):
            self.assertFalse(hasattr(mgr, forbidden), forbidden)


if __name__ == "__main__":
    unittest.main()
