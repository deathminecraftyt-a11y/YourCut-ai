"""Tests du contrat gestion LUT IA (prototype pur, aucun rendu)."""

import copy
import hashlib
import json
import math
import unittest

from yourcut.catalogue.lut_manager_sim import (
    LutContractError,
    LutLibrary,
    preview_application,
    validate_descriptor,
    verify_hash,
)

CONTENT = b'TITLE "synthetique"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
DIGEST = hashlib.sha256(CONTENT).hexdigest()
OTHER_DIGEST = hashlib.sha256(b"autre contenu").hexdigest()


def descriptor(**overrides):
    base = {
        "schema": "yourcut.lut-descriptor/1",
        "lut_id": "look-chaud-01",
        "name": "Look chaud synthétique",
        "kind": "lut_3d",
        "format": "cube",
        "size": 33,
        "role": "look",
        "origin": "imported",
        "input_color_space": "rec709",
        "output_color_space": "rec709",
        "hash": {"algorithm": "sha256", "digest": DIGEST,
                 "byte_size": len(CONTENT)},
        "licence": {"licence_id": "cc_by_4_0", "commercial_use": True,
                    "redistribution": True,
                    "attribution": "LUT synthétique de test"},
        "preview_anchors": [
            {"in": [0, 0, 0], "out": [0.05, 0.02, 0.0]},
            {"in": [0.5, 0.5, 0.5], "out": [0.6, 0.5, 0.4]},
            {"in": [1, 1, 1], "out": [1, 0.98, 0.95]},
        ],
    }
    base.update(overrides)
    return base


def proprietary(**overrides):
    desc = descriptor(licence={
        "licence_id": "proprietary", "commercial_use": False,
        "redistribution": False, "attribution": "Studio fictif"})
    desc.update(overrides)
    return desc


def application(**overrides):
    base = {
        "schema": "yourcut.lut-application/1",
        "lut_id": "look-chaud-01",
        "role": "look",
        "intensity": 0.5,
        "source_color_space": "rec709",
        "target_color_space": "rec709",
        "intended_use": "commercial",
        "probes": [[0.5, 0.5, 0.5]],
    }
    base.update(overrides)
    return base


def library_with(desc=None):
    library = LutLibrary()
    library.register(desc or descriptor())
    return library


class DescriptorTest(unittest.TestCase):
    def test_valid_descriptor_normalized(self):
        valid = validate_descriptor(descriptor(name="  Look  "))
        self.assertEqual(valid["name"], "Look")
        self.assertTrue(valid["licence"]["attribution_required"])
        self.assertEqual(valid["preview_anchors"][1]["in"],
                         [0.5, 0.5, 0.5])

    def test_input_not_mutated(self):
        desc = descriptor()
        snapshot = copy.deepcopy(desc)
        validate_descriptor(desc)
        self.assertEqual(desc, snapshot)

    def test_no_path_field_at_contract(self):
        # Référence par lut_id + empreinte uniquement, jamais path libre.
        with self.assertRaises(LutContractError) as caught:
            validate_descriptor(descriptor(path="/home/x/look.cube"))
        self.assertEqual(caught.exception.code, "unknown_keys")


class LibraryTest(unittest.TestCase):
    def test_register_get_list_remove(self):
        library = LutLibrary()
        summary = library.register(descriptor())
        self.assertEqual(summary["lut_id"], "look-chaud-01")
        self.assertEqual(summary["anchor_count"], 3)
        library.register(descriptor(
            lut_id="aaa-technique", role="technical",
            hash={"algorithm": "sha256", "digest": OTHER_DIGEST,
                  "byte_size": 13}))
        listing = library.list()
        self.assertEqual(listing["count"], 2)
        self.assertEqual([lut["lut_id"] for lut in listing["luts"]],
                         ["aaa-technique", "look-chaud-01"])
        self.assertEqual(listing["total_byte_size"],
                         len(CONTENT) + 13)
        removed = library.remove("aaa-technique")
        self.assertEqual(removed["lut_id"], "aaa-technique")
        self.assertEqual(library.list()["count"], 1)

    def test_reregister_same_id_same_hash_idempotent(self):
        library = library_with()
        again = library.register(descriptor(name="Autre nom"))
        # Métadonnées d'origine conservées, pas d'écrasement silencieux.
        self.assertEqual(again["name"], "Look chaud synthétique")
        self.assertEqual(library.list()["count"], 1)

    def test_conflicts_fail_closed(self):
        library = library_with()
        cases = [
            ("lut_id_conflict", descriptor(hash={
                "algorithm": "sha256", "digest": OTHER_DIGEST,
                "byte_size": 13})),
            ("hash_conflict", descriptor(lut_id="copie-01")),
        ]
        for code, desc in cases:
            with self.assertRaises(LutContractError) as caught:
                library.register(desc)
            self.assertEqual(caught.exception.code, code)

    def test_unknown_lut_refused(self):
        library = LutLibrary()
        for action in (library.get, library.remove):
            with self.assertRaises(LutContractError) as caught:
                action("absente")
            self.assertEqual(caught.exception.code, "lut_not_found")
        with self.assertRaises(LutContractError) as caught:
            library.get(None)
        self.assertEqual(caught.exception.code, "lut_not_found")


class HashTest(unittest.TestCase):
    def test_verify_hash_accepts_exact_content(self):
        self.assertTrue(verify_hash(descriptor(), CONTENT))
        self.assertTrue(verify_hash(descriptor(), bytearray(CONTENT)))

    def test_verify_hash_refusals(self):
        cases = [
            ("hash_size_mismatch", CONTENT + b"x"),
            ("hash_mismatch", b"X" * len(CONTENT)),
            ("content_invalid", CONTENT.decode()),
            ("content_invalid", None),
        ]
        for code, content in cases:
            with self.assertRaises(LutContractError) as caught:
                verify_hash(descriptor(), content)
            self.assertEqual(caught.exception.code, code)


class PreviewTest(unittest.TestCase):
    def test_intensity_blend_and_stats(self):
        preview = preview_application(library_with(), application())
        probe = preview["probes"][0]
        self.assertEqual(probe["in"], [0.5, 0.5, 0.5])
        self.assertEqual(probe["anchor_out"], [0.6, 0.5, 0.4])
        self.assertEqual(probe["out"], [0.55, 0.5, 0.45])
        self.assertEqual(preview["stats"]["max_delta"], 0.05)
        self.assertEqual(preview["stats"]["mean_delta"], 0.033333)
        self.assertFalse(preview["is_noop"])
        self.assertTrue(preview["attribution_required"])
        self.assertEqual(preview["attribution"],
                         "LUT synthétique de test")

    def test_intensity_bounds_zero_and_one(self):
        library = library_with()
        zero = preview_application(library, application(intensity=0))
        self.assertEqual(zero["probes"][0]["out"], [0.5, 0.5, 0.5])
        self.assertTrue(zero["is_noop"])
        one = preview_application(library, application(intensity=1))
        self.assertEqual(one["probes"][0]["out"], [0.6, 0.5, 0.4])

    def test_preview_without_probes_and_deterministic(self):
        library = library_with()
        req = application()
        del req["probes"]
        first = preview_application(library, req)
        self.assertEqual(first["probes"], [])
        self.assertEqual(first["stats"],
                         {"probe_count": 0, "max_delta": 0.0,
                          "mean_delta": 0.0})
        self.assertEqual(first, preview_application(library, req))

    def test_output_size_bounded_at_maximum_probes(self):
        preview = preview_application(
            library_with(),
            application(probes=[[0.5, 0.5, 0.5]] * 32))
        self.assertLess(len(json.dumps(preview)), 16384)

    def test_personal_use_of_proprietary_lut_allowed(self):
        library = library_with(proprietary())
        preview = preview_application(
            library, application(intended_use="personal"))
        self.assertEqual(preview["intended_use"], "personal")


class RefusalTest(unittest.TestCase):
    def assertDescriptorRefused(self, code, desc):
        with self.assertRaises(LutContractError) as caught:
            validate_descriptor(desc)
        self.assertEqual(caught.exception.code, code)

    def assertApplicationRefused(self, code, req, library=None):
        with self.assertRaises(LutContractError) as caught:
            preview_application(library or library_with(), req)
        self.assertEqual(caught.exception.code, code)

    def test_schema_and_shape(self):
        self.assertDescriptorRefused(
            "schema_mismatch", descriptor(schema="autre/1"))
        self.assertDescriptorRefused("request_invalid", ["pas", "objet"])
        self.assertDescriptorRefused(
            "unknown_keys", descriptor(render=True))
        self.assertApplicationRefused(
            "schema_mismatch", application(schema="autre/1"))
        self.assertApplicationRefused(
            "unknown_keys", application(path="/tmp/x.cube"))

    def test_identity_fields_closed(self):
        for bad_id in ("", "-debut", "Majuscule", "avec/espace",
                       "a" * 65, 42, None):
            self.assertDescriptorRefused(
                "lut_id_invalid", descriptor(lut_id=bad_id))
        for field, code in (("kind", "kind_unknown"),
                            ("format", "format_unknown"),
                            ("role", "role_unknown"),
                            ("origin", "origin_unknown")):
            self.assertDescriptorRefused(code, descriptor(**{field: "x"}))
        self.assertDescriptorRefused(
            "name_invalid", descriptor(name="   "))
        self.assertDescriptorRefused(
            "name_invalid", descriptor(name="a" * 81))
        self.assertDescriptorRefused(
            "name_invalid", descriptor(name="ligne\nsaut"))

    def test_size_bounds_by_kind(self):
        for bad in (1, 65, 33.0, True, "33"):
            self.assertDescriptorRefused(
                "size_invalid", descriptor(size=bad))
        validate_descriptor(descriptor(size=2))
        validate_descriptor(descriptor(size=64))
        validate_descriptor(descriptor(kind="lut_1d", size=65536))
        self.assertDescriptorRefused(
            "size_invalid", descriptor(kind="lut_1d", size=65537))

    def test_color_spaces_closed_and_exact(self):
        self.assertDescriptorRefused(
            "unknown_color_space",
            descriptor(input_color_space="Rec709"))
        self.assertDescriptorRefused(
            "unknown_color_space",
            descriptor(output_color_space=None))
        # Conversion implicite refusée dans les deux sens.
        self.assertApplicationRefused(
            "color_space_mismatch",
            application(source_color_space="srgb"))
        self.assertApplicationRefused(
            "color_space_mismatch",
            application(target_color_space="acescg"))
        self.assertApplicationRefused(
            "unknown_color_space",
            application(source_color_space="bt709"))

    def test_hash_fields_fail_closed(self):
        def with_hash(**overrides):
            hash_block = {"algorithm": "sha256", "digest": DIGEST,
                          "byte_size": len(CONTENT)}
            hash_block.update(overrides)
            return descriptor(hash=hash_block)

        self.assertDescriptorRefused(
            "hash_algorithm_unsupported", with_hash(algorithm="md5"))
        for bad_digest in (DIGEST.upper(), DIGEST[:63], "z" * 64, None):
            self.assertDescriptorRefused(
                "hash_digest_invalid", with_hash(digest=bad_digest))
        for bad_size in (0, -1, 64 * 1024 * 1024 + 1, True, 12.0):
            self.assertDescriptorRefused(
                "hash_byte_size_invalid", with_hash(byte_size=bad_size))
        desc = descriptor()
        del desc["hash"]
        self.assertDescriptorRefused("request_invalid", desc)
        desc = with_hash()
        desc["hash"]["url"] = "https://exemple.invalid/x.cube"
        self.assertDescriptorRefused("unknown_keys", desc)

    def test_licence_fail_closed(self):
        def with_licence(**overrides):
            licence = {"licence_id": "cc_by_4_0",
                       "commercial_use": True, "redistribution": True,
                       "attribution": "Quelqu'un"}
            licence.update(overrides)
            return descriptor(licence=licence)

        self.assertDescriptorRefused(
            "licence_unknown", with_licence(licence_id="unknown"))
        self.assertDescriptorRefused(
            "licence_unknown", with_licence(licence_id=None))
        # Droits incohérents avec la licence déclarée : refusés.
        self.assertDescriptorRefused(
            "licence_inconsistent", with_licence(commercial_use=False))
        self.assertDescriptorRefused(
            "licence_inconsistent", with_licence(
                licence_id="cc0_1_0", redistribution=False,
                attribution=None))
        self.assertDescriptorRefused(
            "licence_rights_invalid", with_licence(commercial_use=1))
        self.assertDescriptorRefused(
            "licence_attribution_invalid", with_licence(attribution=None))
        self.assertDescriptorRefused(
            "licence_attribution_invalid", with_licence(attribution=" "))
        # CC0 sans attribution : accepté, attribution non requise.
        valid = validate_descriptor(with_licence(
            licence_id="cc0_1_0", attribution=None))
        self.assertFalse(valid["licence"]["attribution_required"])

    def test_licence_gate_on_application(self):
        library = library_with(proprietary())
        self.assertApplicationRefused(
            "licence_forbids_commercial",
            application(intended_use="commercial"), library)
        self.assertApplicationRefused(
            "licence_forbids_redistribution",
            application(intended_use="redistribution"), library)
        self.assertApplicationRefused(
            "intended_use_unknown",
            application(intended_use="revente"))

    def test_role_must_match_descriptor(self):
        self.assertApplicationRefused(
            "role_mismatch", application(role="input"))
        self.assertApplicationRefused(
            "role_unknown", application(role="Look"))

    def test_intensity_explicit_and_bounded(self):
        req = application()
        del req["intensity"]
        self.assertApplicationRefused("intensity_missing", req)
        for bad, code in ((math.nan, "nan_or_inf"),
                          (math.inf, "nan_or_inf"),
                          (True, "intensity_out_of_range"),
                          ("0.5", "intensity_out_of_range"),
                          (10 ** 400, "intensity_out_of_range"),
                          (-0.1, "intensity_out_of_range"),
                          (1.1, "intensity_out_of_range")):
            self.assertApplicationRefused(
                code, application(intensity=bad))

    def test_anchors_fail_closed(self):
        self.assertDescriptorRefused(
            "too_many_anchors",
            descriptor(preview_anchors=[
                {"in": [i / 16, 0, 0], "out": [0, 0, 0]}
                for i in range(17)]))
        self.assertDescriptorRefused(
            "anchor_duplicate",
            descriptor(preview_anchors=[
                {"in": [0, 0, 0], "out": [0, 0, 0]},
                {"in": [0.0, 0, 0], "out": [1, 1, 1]}]))
        self.assertDescriptorRefused(
            "anchor_out_of_range",
            descriptor(preview_anchors=[
                {"in": [0, 0, 1.2], "out": [0, 0, 0]}]))
        self.assertDescriptorRefused(
            "nan_or_inf",
            descriptor(preview_anchors=[
                {"in": [0, 0, 0], "out": [math.nan, 0, 0]}]))
        self.assertDescriptorRefused(
            "anchors_invalid",
            descriptor(preview_anchors=[{"in": [0, 0, 0]}]))
        self.assertDescriptorRefused(
            "unknown_keys",
            descriptor(preview_anchors=[
                {"in": [0, 0, 0], "out": [0, 0, 0], "label": "noir"}]))
        # Ancres absentes : descripteur valide, aperçu sans sonde seul.
        validate_descriptor(descriptor(preview_anchors=None))

    def test_probes_fail_closed(self):
        self.assertApplicationRefused(
            "too_many_probes",
            application(probes=[[0.5, 0.5, 0.5]] * 33))
        self.assertApplicationRefused(
            "probe_out_of_range", application(probes=[[0.5, 0.5]]))
        self.assertApplicationRefused(
            "probe_out_of_range",
            application(probes=[(0.5, 0.5, 0.5)]))  # JSON : listes
        self.assertApplicationRefused(
            "nan_or_inf", application(probes=[[0.5, math.nan, 0.5]]))
        # Sonde valide mais sans ancre exacte : aucune invention.
        self.assertApplicationRefused(
            "probe_not_anchored",
            application(probes=[[0.25, 0.25, 0.25]]))

    def test_application_unknown_lut(self):
        self.assertApplicationRefused(
            "lut_not_found", application(lut_id="absente"))


if __name__ == "__main__":
    unittest.main()
