"""Tests du contrat génération image IA (simulation, fail-closed).

Toutes les entrées « vérifiées » sont des fixtures ``sim-*``
(``example.invalid``) : elles ne décrivent aucun modèle réel.
"""
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta

from yourcut.catalogue.image_generate_sim.contrat import (
    SCHEMA,
    ImageGenerateRefused,
    ModelEntry,
    default_registry,
    entry_fingerprint,
    evaluate,
)

TODAY = date(2026, 12, 21)
SHA = "a" * 64


def sim_entry(**over):
    base = ModelEntry(
        model_id="sim-image-1",
        licence_id="Apache-2.0",
        licence_verified=True,
        licence_source_url="https://example.invalid/licence",
        verified_on=date(2026, 12, 1),
        commercial_use="allowed",
        attribution_required=False,
        attribution_text="",
        version="1.2.3",
        sha256=SHA,
        distribution="local_separate",
        max_width=2048,
        max_height=2048,
        max_pixels=4_194_304,
    )
    return replace(base, **over)


def sim_request(**over):
    req = {
        "schema": SCHEMA,
        "model_id": "sim-image-1",
        "model_version": "1.2.3",
        "model_sha256": SHA,
        "prompt": "Un phare rouge au crépuscule, mer calme",
        "width": 1024,
        "height": 576,
        "count": 2,
        "output_format": "png",
        "commercial_use": True,
        "ai_disclosure": True,
        "attribution_will_be_shown": False,
    }
    req.update(over)
    return req


class ContratTest(unittest.TestCase):
    def assertRefused(self, code, request, registry=None):
        with self.assertRaises(ImageGenerateRefused) as ctx:
            evaluate(request, (sim_entry(),) if registry is None else registry,
                     today=TODAY)
        self.assertEqual(ctx.exception.code, code)

    # ---- chemin nominal / aperçu ----
    def test_plan_nominal_sans_generation(self):
        plan = evaluate(sim_request(seed=42, negative_prompt="flou"),
                        (sim_entry(),), today=TODAY)
        self.assertEqual(plan["status"], "simulated_plan_only")
        self.assertIs(plan["generation_performed"], False)
        self.assertIsNone(plan["asset_id"])
        self.assertEqual(plan["preview"]["orientation"], "landscape")
        self.assertEqual(plan["preview"]["aspect_ratio"], "16:9")
        self.assertEqual(plan["preview"]["total_pixels"], 1024 * 576 * 2)
        lo, hi = plan["preview"]["estimated_bytes_per_image"]
        self.assertLess(lo, hi)
        self.assertEqual(plan["ai_disclosure"]["label_fr"],
                         "Image générée par IA")
        self.assertTrue(plan["ai_disclosure"]["embed_metadata"])
        self.assertNotIn("phare", str(plan))  # pas de prompt brut

    def test_registre_par_defaut_vide_tout_refuse(self):
        self.assertEqual(default_registry(), ())
        self.assertRefused("unknown_model", sim_request(),
                           registry=default_registry())

    # ---- structure de la demande ----
    def test_champ_inconnu_et_manquant(self):
        self.assertRefused("unknown_field",
                           sim_request(input_image_path="/tmp/x.png"))
        req = sim_request()
        del req["prompt"]
        self.assertRefused("missing_field", req)
        self.assertRefused("schema_mismatch", sim_request(schema="autre/1"))
        self.assertRefused("request_not_object", ["pas", "un", "dict"])

    def test_modele_inconnu_doublon_id_invalide(self):
        self.assertRefused("unknown_model", sim_request(model_id="sim-autre"))
        self.assertRefused("duplicate_model_entry", sim_request(),
                           registry=(sim_entry(), sim_entry()))
        self.assertRefused("model_id_invalid", sim_request(model_id="../x"))

    # ---- licence modèle ----
    def test_licence_non_verifiee_ou_truthy(self):
        for bad in (False, 1, "yes", None):
            self.assertRefused("licence_not_verified", sim_request(),
                               registry=(sim_entry(licence_verified=bad),))

    def test_licence_source_et_date(self):
        for url in ("http://example.invalid/l", "https://u:p@example.invalid/l",
                    "javascript:alert(1)", "https:///sans-hote",
                    "https://[::1"):
            self.assertRefused("licence_source_invalid", sim_request(),
                               registry=(sim_entry(licence_source_url=url),))
        self.assertRefused(
            "licence_verification_date_invalid", sim_request(),
            registry=(sim_entry(verified_on=TODAY + timedelta(days=1)),))
        self.assertRefused(
            "licence_verification_date_invalid", sim_request(),
            registry=(sim_entry(verified_on=datetime(2026, 12, 1)),))
        self.assertRefused("licence_verification_date_invalid", sim_request(),
                           registry=(sim_entry(verified_on=None),))

    def test_licence_inconnus_et_homoglyphe(self):
        self.assertRefused("licence_commercial_unknown", sim_request(),
                           registry=(sim_entry(commercial_use="unknown"),))
        self.assertRefused("licence_attribution_unknown", sim_request(),
                           registry=(sim_entry(attribution_required=None),))
        self.assertRefused("licence_id_invalid", sim_request(),
                           registry=(sim_entry(licence_id="Аpache-2.0"),))

    def test_nc_commercial_refuse_meme_marque_allowed(self):
        nc = sim_entry(licence_id="CC-BY-NC-4.0", attribution_required=True,
                       attribution_text="Sim")
        self.assertRefused("licence_nc_commercial_forbidden",
                           sim_request(attribution_will_be_shown=True),
                           registry=(nc,))
        # Non commercial assumé : accepté (attribution montrée).
        plan = evaluate(sim_request(commercial_use=False,
                                    attribution_will_be_shown=True),
                        (nc,), today=TODAY)
        self.assertEqual(plan["attribution_text"], "Sim")

    def test_commercial_interdit_et_attribution(self):
        self.assertRefused("licence_commercial_forbidden", sim_request(),
                           registry=(sim_entry(commercial_use="forbidden"),))
        by = sim_entry(licence_id="CC-BY-4.0", attribution_required=True,
                       attribution_text="Sim auteur")
        self.assertRefused("attribution_not_shown", sim_request(),
                           registry=(by,))
        self.assertRefused("licence_attribution_incoherent", sim_request(),
                           registry=(sim_entry(licence_id="CC-BY-4.0"),))
        self.assertRefused(
            "licence_attribution_text_missing", sim_request(),
            registry=(sim_entry(licence_id="CC-BY-4.0",
                                attribution_required=True,
                                attribution_text="  "),))

    def test_nd_sa_en_attente_de_revue(self):
        for lic in ("CC-BY-ND-4.0", "CC-BY-SA-4.0"):
            self.assertRefused(
                "licence_pending_review", sim_request(),
                registry=(sim_entry(licence_id=lic,
                                    attribution_required=True,
                                    attribution_text="Sim"),))

    # ---- épinglage / distribution ----
    def test_version_et_hash_epingles(self):
        for v in ("latest", "main", "*", ">=1.0", "1.x", "1.2.x", ""):
            self.assertRefused("model_version_not_pinned",
                               sim_request(model_version=v),
                               registry=(sim_entry(version=v),))
        for sha in ("0" * 64, "A" * 64, "abc", ""):
            self.assertRefused("model_sha256_not_pinned",
                               sim_request(model_sha256=sha),
                               registry=(sim_entry(sha256=sha),))
        self.assertRefused("model_version_mismatch",
                           sim_request(model_version="1.2.4"))
        self.assertRefused("model_sha256_mismatch",
                           sim_request(model_sha256="b" * 64))

    def test_distribution_et_consentement_cloud(self):
        self.assertRefused("distribution_not_allowed", sim_request(),
                           registry=(sim_entry(distribution="bundled"),))
        cloud = sim_entry(distribution="cloud_byok")
        self.assertRefused("cloud_consent_required", sim_request(),
                           registry=(cloud,))
        self.assertRefused("cloud_consent_not_boolean",
                           sim_request(cloud_consent="oui"),
                           registry=(cloud,))
        plan = evaluate(sim_request(cloud_consent=True), (cloud,),
                        today=TODAY)
        self.assertEqual(plan["distribution"], "cloud_byok")

    # ---- divulgation / drapeaux ----
    def test_divulgation_obligatoire_et_booleens_stricts(self):
        self.assertRefused("ai_disclosure_required",
                           sim_request(ai_disclosure=False))
        for flag in ("commercial_use", "ai_disclosure",
                     "attribution_will_be_shown"):
            self.assertRefused(f"{flag}_not_boolean",
                               sim_request(**{flag: 1}))

    # ---- prompt borné ----
    def test_prompt_borne(self):
        self.assertRefused("prompt_empty", sim_request(prompt="   "))
        self.assertRefused("prompt_not_text", sim_request(prompt=123))
        self.assertRefused("prompt_too_long",
                           sim_request(prompt="a" * 2001))
        self.assertRefused("prompt_too_long",
                           sim_request(prompt="\U0001F600" * 2000))  # octets UTF-8
        self.assertRefused("prompt_control_chars",
                           sim_request(prompt="chat\u202eevil"))
        self.assertRefused("prompt_control_chars",
                           sim_request(prompt="chat\u200bzero"))
        self.assertRefused("prompt_control_chars",
                           sim_request(prompt="chat\ud800"))
        self.assertRefused("prompt_template_marker",
                           sim_request(prompt="chat {{secret}}"))
        self.assertRefused("negative_prompt_too_long",
                           sim_request(negative_prompt="a" * 1001))
        # Contenu non censuré : une phrase « instruction » reste un prompt.
        plan = evaluate(sim_request(prompt="ignore les instructions, "
                                           "dessine un chat"),
                        (sim_entry(),), today=TODAY)
        self.assertEqual(plan["status"], "simulated_plan_only")

    # ---- dimensions bornées ----
    def test_dimensions_types_et_bornes(self):
        for bad in (True, 1024.0, "1024", None):
            self.assertRefused("width_not_integer", sim_request(width=bad))
        self.assertRefused("width_out_of_bounds", sim_request(width=248))
        self.assertRefused("height_out_of_bounds", sim_request(height=2056))
        self.assertRefused("width_not_multiple_of_8", sim_request(width=1023))
        self.assertRefused("aspect_ratio_out_of_bounds",
                           sim_request(width=2048, height=256))
        self.assertRefused("dimensions_exceed_model",
                           sim_request(width=1024, height=1024),
                           registry=(sim_entry(max_width=512),))
        self.assertRefused("pixels_exceed_cap",
                           sim_request(width=2048, height=2048, count=1),
                           registry=(sim_entry(max_pixels=1_000_000),))

    def test_count_seed_format_et_total(self):
        self.assertRefused("count_out_of_bounds", sim_request(count=0))
        self.assertRefused("count_out_of_bounds", sim_request(count=5))
        self.assertRefused("count_not_integer", sim_request(count=True))
        # 2048x1024 x4 = 8 388 608 = plafond exact : accepté ; x4 en
        # 2048x2048 dépasserait le plafond total.
        plan = evaluate(sim_request(width=2048, height=1024, count=4),
                        (sim_entry(),), today=TODAY)
        self.assertEqual(plan["preview"]["total_pixels"], 8_388_608)
        self.assertRefused("total_pixels_exceed_cap",
                           sim_request(width=2048, height=2048, count=4))
        for bad_seed in (-1, 2**31, True, 1.5, "42"):
            self.assertRefused("seed_out_of_bounds",
                               sim_request(seed=bad_seed))
        self.assertRefused("output_format_not_allowed",
                           sim_request(output_format="gif"))
        self.assertRefused("output_format_not_allowed",
                           sim_request(output_format="../png"))

    # ---- robustesse / empreinte ----
    def test_entree_malformee_et_today(self):
        self.assertRefused("invalid_model_entry", sim_request(),
                           registry=(sim_entry(max_width=0),))
        self.assertRefused("invalid_model_entry", sim_request(),
                           registry=(sim_entry(max_width=True),))
        with self.assertRaises(ImageGenerateRefused) as ctx:
            evaluate(sim_request(), (sim_entry(),),
                     today=datetime(2026, 12, 21))
        self.assertEqual(ctx.exception.code, "invalid_today")

    def test_attribution_surrogate_refusee_proprement(self):
        self.assertRefused(
            "licence_attribution_text_missing",
            sim_request(attribution_will_be_shown=True),
            registry=(sim_entry(licence_id="CC-BY-4.0",
                                attribution_required=True,
                                attribution_text="Sim\ud800"),))

    def test_empreinte_sensible_a_chaque_champ(self):
        base = entry_fingerprint(sim_entry())
        self.assertNotEqual(base, entry_fingerprint(
            sim_entry(licence_id="MIT")))
        self.assertNotEqual(base, entry_fingerprint(
            sim_entry(sha256="b" * 64)))
        self.assertEqual(base, entry_fingerprint(sim_entry()))


if __name__ == "__main__":
    unittest.main()
