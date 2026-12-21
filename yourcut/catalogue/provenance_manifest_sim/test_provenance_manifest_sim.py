"""Tests du contrat pur « manifeste déclaratif de provenance »."""

import copy
import unittest

from yourcut.catalogue.provenance_manifest_sim import (
    SCHEMA, build_provenance_manifest,
)


def valid_request():
    return {
        "schema": SCHEMA,
        "export_id": "export_demo_1",
        "export_asset_id": "asset_final",
        "assets": [
            {"asset_id": "asset_camera", "kind": "video",
             "origin": "human_capture", "licence": "user_owned",
             "contains_ai": False},
            {"asset_id": "asset_music", "kind": "audio", "origin": "stock",
             "licence": "cc_by", "contains_ai": False},
            {"asset_id": "asset_voice_ai", "kind": "audio",
             "origin": "ai_generated", "licence": "commercial",
             "contains_ai": True},
            {"asset_id": "asset_final", "kind": "video",
             "origin": "user_import", "licence": "user_owned",
             "contains_ai": True},
        ],
        "operations": [
            {"operation_id": "op_voice_gen", "type": "ai_generation",
             "input_asset_ids": [], "output_asset_id": "asset_voice_ai"},
            {"operation_id": "op_export", "type": "export",
             "input_asset_ids": ["asset_camera", "asset_music",
                                 "asset_voice_ai"],
             "output_asset_id": "asset_final"},
        ],
        "disclosures": [
            {"disclosure_id": "disc_voice", "kind": "ai_voice",
             "wording_code": "synthetic_voice",
             "asset_ids": ["asset_voice_ai", "asset_final"]},
            {"disclosure_id": "disc_music", "kind": "licence_attribution",
             "wording_code": "attribution_required",
             "asset_ids": ["asset_music"]},
        ],
    }


class ProvenanceManifestSimTests(unittest.TestCase):
    def refusal(self, request):
        result = build_provenance_manifest(request)
        self.assertFalse(result["ok"], result)
        self.assertIsNone(result["manifest"])
        return result["refusal"]

    def test_valid_manifest_proposal_only_not_signed_not_c2pa(self):
        result = build_provenance_manifest(valid_request())
        self.assertTrue(result["ok"], result)
        m = result["manifest"]
        self.assertEqual(m["status"], "proposal_only")
        self.assertFalse(m["embedded_automatically"])
        self.assertFalse(m["published_automatically"])
        self.assertFalse(m["declarations_verified"])
        fp = m["coherence_fingerprint"]
        self.assertEqual(fp["algorithm"], "sha256")
        self.assertEqual(len(fp["value"]), 64)
        self.assertFalse(fp["is_signature"])
        self.assertFalse(fp["is_c2pa"])
        self.assertEqual(fp["scope"], "manifest_internal_coherence_only")

    def test_graph_counters_obligations_deterministic(self):
        m = build_provenance_manifest(valid_request())["manifest"]
        self.assertEqual(m["obligations"], [
            "attribution", "disclose_ai_content", "keep_licence_proof",
        ])
        self.assertEqual(m["counters"]["assets"], 4)
        self.assertEqual(m["counters"]["ai_assets"], 2)
        self.assertEqual(m["counters"]["ai_operations"], 1)
        self.assertEqual(m["counters"]["graph_edges"], 3)
        self.assertEqual(m["counters"]["max_depth"], 1)
        self.assertEqual(m["graph"]["roots"],
                         ["asset_camera", "asset_music", "asset_voice_ai"])
        self.assertEqual(m["graph"]["leaves"], ["asset_final"])
        topo = m["graph"]["topological_asset_order"]
        self.assertLess(topo.index("asset_voice_ai"), topo.index("asset_final"))
        codes = [w["code"] for w in m["warnings"]]
        self.assertIn("declarations_not_verified", codes)
        self.assertIn("not_signed_not_c2pa", codes)
        self.assertFalse(m["warnings_truncated"])

    def test_idempotent_and_asset_order_permutation_same_fingerprint(self):
        first = build_provenance_manifest(valid_request())
        second = build_provenance_manifest(valid_request())
        self.assertEqual(first, second)
        shuffled = valid_request()
        shuffled["assets"] = list(reversed(shuffled["assets"]))
        shuffled["operations"] = list(reversed(shuffled["operations"]))
        shuffled["disclosures"] = list(reversed(shuffled["disclosures"]))
        other = build_provenance_manifest(shuffled)
        self.assertEqual(
            first["manifest"]["coherence_fingerprint"]["value"],
            other["manifest"]["coherence_fingerprint"]["value"],
        )

    def test_non_mutation(self):
        request = valid_request()
        snapshot = copy.deepcopy(request)
        build_provenance_manifest(request)
        self.assertEqual(request, snapshot)

    def test_unknown_and_missing_fields_refused(self):
        req = valid_request(); req["extra"] = 1
        self.assertTrue(self.refusal(req).startswith("unknown_field:request."))
        req = valid_request(); del req["assets"]
        self.assertTrue(self.refusal(req).startswith("missing_field:request."))
        req = valid_request(); req["assets"][0]["note"] = "x"
        self.assertTrue(self.refusal(req).startswith("unknown_field:asset."))
        req = valid_request(); req["schema"] = "autre-9"
        self.assertEqual(self.refusal(req), "schema_mismatch")

    def test_secret_identity_path_url_refused(self):
        req = valid_request(); req["api_key"] = "x"
        self.assertEqual(self.refusal(req), "secret_field_forbidden")
        req = valid_request(); req["assets"][0]["author"] = "quelqu_un"
        self.assertEqual(self.refusal(req), "identity_field_forbidden")
        for bad in ("/home/x/video.mp4", "https://exemple.test/v",
                    "a@exemple.test", "..\\secret", "Bearer abc"):
            req = valid_request(); req["export_id"] = bad
            self.assertIn(self.refusal(req), {
                "path_url_or_identity_forbidden", "secret_value_forbidden",
            }, bad)

    def test_bool_disguised_refused(self):
        for bad in (1, 0, "true", None):
            req = valid_request(); req["assets"][0]["contains_ai"] = bad
            self.assertEqual(self.refusal(req), "contains_ai_not_bool")
        req = valid_request()
        req["policy"] = {"require_ai_disclosure": 1}
        self.assertEqual(self.refusal(req), "require_ai_disclosure_not_bool")
        req = valid_request()
        req["policy"] = {"require_ai_disclosure": False}
        self.assertEqual(self.refusal(req), "ai_disclosure_cannot_be_disabled")

    def test_duplicates_and_unknown_references_refused(self):
        req = valid_request()
        req["assets"].append(dict(req["assets"][0]))
        self.assertEqual(self.refusal(req), "asset_id_duplicate")
        req = valid_request()
        req["operations"][1]["input_asset_ids"].append("asset_camera")
        self.assertEqual(self.refusal(req), "input_asset_ids_duplicate")
        req = valid_request()
        req["operations"][1]["input_asset_ids"] = ["asset_absent"]
        self.assertEqual(self.refusal(req), "operation_reference_unknown")
        req = valid_request()
        req["disclosures"][0]["asset_ids"] = ["asset_absent"]
        self.assertEqual(self.refusal(req), "disclosure_reference_unknown")
        req = valid_request(); req["export_asset_id"] = "asset_absent"
        self.assertEqual(self.refusal(req), "export_asset_unknown")
        req = valid_request()
        req["operations"].append({
            "operation_id": "op_double", "type": "edit",
            "input_asset_ids": ["asset_camera"],
            "output_asset_id": "asset_final"})
        self.assertEqual(self.refusal(req), "asset_produced_twice_ambiguous")

    def test_cycles_refused(self):
        req = valid_request()
        req["assets"][3]["contains_ai"] = False
        req["operations"] = [
            {"operation_id": "op_a", "type": "edit",
             "input_asset_ids": ["asset_final"],
             "output_asset_id": "asset_camera"},
            {"operation_id": "op_b", "type": "edit",
             "input_asset_ids": ["asset_camera"],
             "output_asset_id": "asset_final"},
        ]
        self.assertEqual(self.refusal(req), "provenance_cycle")
        req = valid_request()
        req["operations"][1]["input_asset_ids"] = ["asset_final"]
        self.assertEqual(self.refusal(req), "operation_self_cycle")

    def test_ai_without_disclosure_refused(self):
        req = valid_request(); req["disclosures"] = req["disclosures"][1:]
        self.assertEqual(self.refusal(req), "ai_content_without_disclosure")
        req = valid_request()
        req["disclosures"][0]["asset_ids"] = ["asset_voice_ai"]
        self.assertEqual(self.refusal(req), "ai_content_without_disclosure")

    def test_attribution_licence_without_disclosure_refused(self):
        req = valid_request(); req["disclosures"] = req["disclosures"][:1]
        self.assertEqual(
            self.refusal(req), "attribution_licence_without_disclosure")

    def test_ai_consistency_refused(self):
        req = valid_request(); req["assets"][2]["contains_ai"] = False
        self.assertEqual(self.refusal(req), "ai_origin_without_ai_flag")
        req = valid_request(); req["assets"][0]["contains_ai"] = True
        self.assertEqual(
            self.refusal(req), "human_capture_with_ai_flag_contradiction")
        req = valid_request(); req["assets"][3]["contains_ai"] = False
        self.assertEqual(
            self.refusal(req), "ai_content_not_propagated_to_output")
        req = valid_request(); req["assets"][2]["origin"] = "stock"
        self.assertEqual(
            self.refusal(req), "ai_generation_output_origin_not_ai")

    def test_closed_enums_refused(self):
        for mutate, code in (
            (lambda r: r["assets"][0].update(kind="hologramme"),
             "asset_kind_not_closed"),
            (lambda r: r["assets"][0].update(origin="pirate"),
             "asset_origin_not_closed"),
            (lambda r: r["assets"][0].update(licence="gratuite"),
             "asset_licence_not_closed"),
            (lambda r: r["operations"][0].update(type="magie"),
             "operation_type_not_closed"),
            (lambda r: r["disclosures"][0].update(kind="pub"),
             "disclosure_kind_not_closed"),
            (lambda r: r["disclosures"][0].update(wording_code="libre"),
             "disclosure_wording_not_closed"),
            (lambda r: r.update(policy={"unknown_licence": "ignorer"}),
             "policy_value_not_closed"),
        ):
            req = valid_request(); mutate(req)
            self.assertEqual(self.refusal(req), code)

    def test_unknown_licence_and_origin_policy(self):
        req = valid_request(); req["assets"][1]["licence"] = "unknown"
        req["disclosures"] = req["disclosures"][:1]
        self.assertEqual(
            self.refusal(req), "unknown_licence_refused_by_policy")
        req["policy"] = {"unknown_licence": "warn"}
        result = build_provenance_manifest(req)
        self.assertTrue(result["ok"], result)
        m = result["manifest"]
        self.assertIn("verify_licence_before_publication", m["obligations"])
        self.assertIn("unknown_licence_declared",
                      [w["code"] for w in m["warnings"]])
        req = valid_request(); req["assets"][0]["origin"] = "unknown"
        self.assertEqual(
            self.refusal(req), "unknown_origin_refused_by_policy")
        req["policy"] = {"unknown_origin": "warn"}
        self.assertTrue(build_provenance_manifest(req)["ok"])

    def test_bounds_refused(self):
        req = valid_request(); req["assets"] = []
        self.assertEqual(self.refusal(req), "assets_count_out_of_bounds")
        req = valid_request()
        req["assets"] = [
            {"asset_id": f"asset_{i:03d}", "kind": "video",
             "origin": "human_capture", "licence": "user_owned",
             "contains_ai": False} for i in range(65)
        ]
        self.assertEqual(self.refusal(req), "assets_count_out_of_bounds")
        req = valid_request()
        req["operations"] = req["operations"] * 65
        self.assertEqual(self.refusal(req), "operations_count_out_of_bounds")
        req = valid_request(); req["export_id"] = "x" * 200
        self.assertEqual(self.refusal(req), "string_too_long")
        self.assertEqual(self.refusal("pas un objet"), "request_not_object")
        self.assertEqual(self.refusal({"a": {"b": {"c": {"d": {"e": {
            "f": {"g": {"h": {"i": 1}}}}}}}}}), "input_nesting_too_deep")

    def test_warnings_truncation_signalled(self):
        assets = [
            {"asset_id": f"asset_{i:03d}", "kind": "video",
             "origin": "unknown", "licence": "unknown",
             "contains_ai": False} for i in range(30)
        ]
        assets.append({"asset_id": "asset_final", "kind": "video",
                       "origin": "human_capture", "licence": "user_owned",
                       "contains_ai": False})
        req = {
            "schema": SCHEMA, "export_id": "export_demo_1",
            "export_asset_id": "asset_final", "assets": assets,
            "operations": [], "disclosures": [],
            "policy": {"unknown_licence": "warn", "unknown_origin": "warn"},
        }
        m = build_provenance_manifest(req)["manifest"]
        self.assertTrue(m["warnings_truncated"])
        self.assertGreater(m["warnings_total"], len(m["warnings"]))
        self.assertEqual(len(m["warnings"]), 16)

    def test_unconnected_asset_warned_not_blocking(self):
        req = valid_request()
        req["assets"].append(
            {"asset_id": "asset_orphelin", "kind": "image",
             "origin": "ai_generated", "licence": "user_owned",
             "contains_ai": True})
        result = build_provenance_manifest(req)
        self.assertTrue(result["ok"], result)
        warnings = {(w["code"], w["subject"])
                    for w in result["manifest"]["warnings"]}
        self.assertIn(("asset_not_connected_to_export", "asset_orphelin"),
                      warnings)

    def test_export_operation_mismatch_refused(self):
        req = valid_request()
        req["operations"][1]["input_asset_ids"] = ["asset_music"]
        req["operations"][1]["output_asset_id"] = "asset_camera"
        # asset_camera n'est produit par aucune autre opération.
        self.assertEqual(
            self.refusal(req), "export_operation_output_mismatch")


    def test_critic_loop_cases(self):
        # Tuple hôte refusé (listes seulement), pas de coercition.
        req = valid_request(); req["assets"] = tuple(req["assets"])
        self.assertEqual(self.refusal(req), "assets_not_list")
        # Collision d'identifiant entre espaces asset/divulgation.
        req = valid_request()
        req["disclosures"][0]["disclosure_id"] = "asset_camera"
        self.assertEqual(self.refusal(req), "disclosure_id_duplicate")
        # Sans opération, un export IA exige toujours sa divulgation.
        req = valid_request(); req["operations"] = []
        req["disclosures"] = req["disclosures"][1:]
        self.assertEqual(self.refusal(req), "ai_content_without_disclosure")
        # L'empreinte change si une déclaration change (cohérence).
        base = build_provenance_manifest(valid_request())["manifest"]
        req = valid_request(); req["assets"][1]["licence"] = "cc0"
        req["disclosures"] = req["disclosures"][:1]
        other = build_provenance_manifest(req)["manifest"]
        self.assertNotEqual(
            base["coherence_fingerprint"]["value"],
            other["coherence_fingerprint"]["value"])


if __name__ == "__main__":
    unittest.main()
