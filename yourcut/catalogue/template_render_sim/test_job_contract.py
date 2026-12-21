"""Tests du prototype contrat rendu template Quantum (logique pure).

Aucun rendu, aucun fichier, aucun moteur : les aperçus sont des preuves
synthétiques fournies au store, comme l'hôte le ferait après un vrai
rendu EffectCraft (non prouvé, cf. docs/catalogue/template-render-sim.md).
"""
import math
import unittest

from yourcut.catalogue.template_render_sim.job_contract import (
    PREVIEW_TTL_SECONDS,
    QUANTUM_LICENCE_NOTE,
    RenderJobStore,
    TemplateRegistry,
    TemplateRenderError,
    quantum_descriptors,
    sign_descriptor,
)

SIGNER_KEY = b"cle-test-prototype-uniquement"
ATTRIBUTION = "Template « Stat bar » par Exemple Studio (CC-BY-4.0)"


def external_descriptor(**overrides):
    descriptor = {
        "schema": "yourcut.template-descriptor/1",
        "id": "stat-bar-exemple",
        "version": "2.1.0",
        "category": "stat",
        "origin": "external",
        "external_assets": True,
        "licence": {
            "licence_id": "CC-BY-4.0",
            "licence_note": "Assets tiers sous CC-BY-4.0, attribution requise.",
            "attribution_text": ATTRIBUTION,
            "commercial_use": False,
        },
        "params": [
            {"name": "label", "type": "text", "required": True,
             "max_chars": 30},
            {"name": "value_pct", "type": "number", "required": True,
             "min": 0, "max": 100},
            {"name": "bar_count", "type": "integer", "required": False,
             "min": 1, "max": 8, "default": 3},
            {"name": "animate", "type": "boolean", "required": False,
             "default": True},
            {"name": "style", "type": "enum", "required": False,
             "choices": ["flat", "glass"], "default": "flat"},
        ],
        "duration_frames_at_30fps": {"default": 90, "min": 60, "max": 120},
        "signer_id": "exemple-studio",
    }
    descriptor.update(overrides)
    return descriptor


def signed_external(**overrides):
    descriptor = external_descriptor(**overrides)
    descriptor["signature"] = sign_descriptor(descriptor, SIGNER_KEY)
    return descriptor


class ContractTestCase(unittest.TestCase):
    def setUp(self):
        self.registry = TemplateRegistry(
            trusted_signers={"exemple-studio": SIGNER_KEY})
        self.registry.register_quantum_templates()
        self.store = RenderJobStore(self.registry)

    def assertRefused(self, code, fn, *args, **kwargs):
        with self.assertRaises(TemplateRenderError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code, str(ctx.exception))
        return ctx.exception

    def submit_title(self, key="key-1", **params):
        base = {"title": "Bonjour Quantum"}
        base.update(params)
        return self.store.submit(idempotency_key=key,
                                 template_id="title-royal-center",
                                 params=base)

    def preview(self, job, now=1000, **overrides):
        proof = {"preview_asset_id": "preview_1",
                 "fingerprint": job["fingerprint"],
                 "width": job["width"], "height": job["height"],
                 "frame_count": job["frame_count"], "now": now}
        proof.update(overrides)
        return self.store.record_preview(job["job_id"], **proof)


class TestQuantumRegistry(ContractTestCase):
    def test_six_templates_originaux_enregistres(self):
        self.assertEqual(self.registry.ids(), [
            "lower-third-royal-glass", "lower-third-royal-pill",
            "outro-royal-credits", "outro-royal-cta",
            "title-royal-center", "title-royal-chapter"])
        for tid in self.registry.ids():
            descriptor = self.registry.get(tid)
            self.assertEqual(descriptor["origin"], "quantum_original")
            self.assertFalse(descriptor["external_assets"])
            self.assertEqual(descriptor["licence"]["licence_note"],
                             QUANTUM_LICENCE_NOTE)
            self.assertIsNone(descriptor["licence"]["attribution_text"])

    def test_usurpation_id_quantum_licence_modifiee_refusee(self):
        registry = TemplateRegistry()
        for descriptor in quantum_descriptors():
            if descriptor["id"] == "title-royal-center":
                descriptor["licence"]["licence_note"] = "Libre de tout."
                self.assertRefused("licence_pin_mismatch",
                                   registry.register, descriptor)

    def test_usurpation_id_quantum_assets_externes_refusee(self):
        registry = TemplateRegistry()
        for descriptor in quantum_descriptors():
            if descriptor["id"] == "outro-royal-cta":
                descriptor["external_assets"] = True
                self.assertRefused("licence_pin_mismatch",
                                   registry.register, descriptor)

    def test_origine_quantum_sur_id_inconnu_refusee(self):
        descriptor = external_descriptor(id="faux-quantum",
                                         origin="quantum_original")
        self.assertRefused("licence_pin_mismatch",
                           self.registry.register, descriptor)

    def test_double_enregistrement_refuse(self):
        self.assertRefused("duplicate_template", self.registry.register,
                           quantum_descriptors()[0])

    def test_mutation_descripteur_apres_enregistrement_sans_effet(self):
        descriptor = signed_external()
        self.registry.register(descriptor)
        descriptor["licence"]["commercial_use"] = True
        descriptor["params"][0]["max_chars"] = 9999
        stored = self.registry.get("stat-bar-exemple")
        self.assertFalse(stored["licence"]["commercial_use"])
        self.assertEqual(stored["params"][0]["max_chars"], 30)


class TestExternalSignature(ContractTestCase):
    def test_externe_non_signe_refuse(self):
        self.assertRefused("unsigned_external", self.registry.register,
                           external_descriptor())

    def test_externe_signataire_inconnu_refuse(self):
        descriptor = signed_external(signer_id="inconnu")
        self.assertRefused("unknown_signer", self.registry.register,
                           descriptor)

    def test_externe_signature_invalide_refusee(self):
        descriptor = signed_external()
        descriptor["signature"] = "0" * 64
        self.assertRefused("bad_signature", self.registry.register, descriptor)

    def test_descripteur_modifie_apres_signature_refuse(self):
        descriptor = signed_external()
        descriptor["licence"]["commercial_use"] = True  # après signature
        self.assertRefused("bad_signature", self.registry.register, descriptor)

    def test_externe_signe_accepte(self):
        self.assertEqual(self.registry.register(signed_external()),
                         "stat-bar-exemple")

    def test_licence_absente_refusee_meme_signee(self):
        descriptor = external_descriptor()
        del descriptor["licence"]
        descriptor["signature"] = sign_descriptor(descriptor, SIGNER_KEY)
        self.assertRefused("licence_missing", self.registry.register,
                           descriptor)

    def test_attribution_vide_refusee(self):
        descriptor = external_descriptor()
        descriptor["licence"]["attribution_text"] = "   "
        descriptor["signature"] = sign_descriptor(descriptor, SIGNER_KEY)
        self.assertRefused("licence_missing", self.registry.register,
                           descriptor)

    def test_spec_parametre_invalide_refusee(self):
        for params in (
            [{"name": "x", "type": "number", "required": True,
              "min": 10, "max": 1}],                       # bornes inversées
            [{"name": "x", "type": "integer", "required": False,
              "min": 0, "max": 5, "default": 99}],         # défaut hors bornes
            [{"name": "fps", "type": "integer", "required": False,
              "min": 0, "max": 5}],                        # nom réservé
            [{"name": "x", "type": "enum", "required": False,
              "choices": []}],                             # enum vide
            [{"name": "x", "type": "text", "required": False,
              "max_chars": 10, "min": 0}],                 # clé hors type
            [{"name": "x", "type": "text", "required": False,
              "max_chars": 99999}],                        # plafond sanité
        ):
            descriptor = signed_external(params=params)
            self.assertRefused("bad_param_spec", self.registry.register,
                               descriptor)


class TestTypedBoundedParams(ContractTestCase):
    def test_job_nominal_defauts_explicites(self):
        job = self.submit_title()
        self.assertEqual(job["state"], "awaiting_preview")
        self.assertEqual(job["status"], "simulated_not_rendered")
        self.assertEqual((job["width"], job["height"]), (1920, 1080))
        self.assertEqual(job["frame_count"], 105)
        self.assertEqual(job["defaults_applied"],
                         ["duration_frames_at_30fps", "format_id", "fps",
                          "reduced_motion"])
        self.assertNotIn("eyebrow", job["params"])  # optionnel sans défaut

    def test_template_inconnu_refuse(self):
        self.assertRefused("unknown_template", self.store.submit,
                           idempotency_key="k", template_id="nope", params={})

    def test_parametre_inconnu_refuse(self):
        self.assertRefused("param_unknown", self.submit_title, couleur="rouge")

    def test_requis_absent_ou_vide_refuse(self):
        self.assertRefused("param_missing", self.store.submit,
                           idempotency_key="k1",
                           template_id="title-royal-center", params={})
        self.assertRefused("param_missing", self.submit_title, key="k2",
                           title="   ")

    def test_texte_trop_long_refuse_pas_tronque(self):
        error = self.assertRefused("param_too_long", self.submit_title,
                                   title="x" * 49)
        self.assertIn("pas tronqué", str(error))

    def test_texte_non_strippe(self):
        job = self.submit_title(title="  Titre  ")
        self.assertEqual(job["params"]["title"], "  Titre  ")

    def test_caracteres_de_controle_refuses_sauf_credits_multiline(self):
        self.assertRefused("param_type", self.submit_title,
                           title="a\nb")
        job = self.store.submit(
            idempotency_key="credits-1", template_id="outro-royal-credits",
            params={"brand": "Quantum", "credits": "Montage : A\nMusique : B"})
        self.assertIn("\n", job["params"]["credits"])
        self.assertRefused("param_type", self.store.submit,
                           idempotency_key="credits-2",
                           template_id="outro-royal-credits",
                           params={"brand": "Quantum", "credits": "a\tb"})

    def test_duree_hors_bornes_refusee_pas_clampee(self):
        for duration in (74, 121):
            error = self.assertRefused(
                "param_out_of_bounds", self.submit_title,
                key=f"dur-{duration}", duration_frames_at_30fps=duration)
            self.assertIn("pas clampé", str(error))

    def test_fps_hors_liste_refuse_pas_arrondi(self):
        self.assertRefused("param_out_of_bounds", self.submit_title, fps=31)
        job = self.submit_title(key="fps60", fps=60)
        self.assertEqual(job["frame_count"], 210)

    def test_types_stricts_bool_int_nombre(self):
        self.assertRefused("param_type", self.submit_title, fps=True)
        self.assertRefused("param_type", self.submit_title, fps=30.0)
        self.assertRefused("param_type", self.submit_title, reduced_motion=1)
        self.assertRefused("param_type", self.submit_title, title=42)
        self.assertRefused("param_out_of_bounds", self.submit_title,
                           format_id="carre_4_3")

    def test_parametres_types_template_externe(self):
        self.registry.register(signed_external())
        job = self.store.submit(
            idempotency_key="ext-1", template_id="stat-bar-exemple",
            params={"label": "Vues", "value_pct": 42})
        self.assertEqual(job["params"]["value_pct"], 42.0)  # normalisé float
        self.assertEqual(job["params"]["bar_count"], 3)
        for params, code in (
            ({"label": "Vues", "value_pct": 100.1}, "param_out_of_bounds"),
            ({"label": "Vues", "value_pct": -1}, "param_out_of_bounds"),
            ({"label": "Vues", "value_pct": math.nan}, "param_type"),
            ({"label": "Vues", "value_pct": math.inf}, "param_type"),
            ({"label": "Vues", "value_pct": True}, "param_type"),
            ({"label": "Vues", "value_pct": 10, "bar_count": 9},
             "param_out_of_bounds"),
            ({"label": "Vues", "value_pct": 10, "bar_count": 2.5},
             "param_type"),
            ({"label": "Vues", "value_pct": 10, "animate": "oui"},
             "param_type"),
            ({"label": "Vues", "value_pct": 10, "style": "neon"},
             "param_out_of_bounds"),
        ):
            self.assertRefused(code, self.store.submit,
                               idempotency_key="ext-x",
                               template_id="stat-bar-exemple", params=params)


class TestIdempotence(ContractTestCase):
    def test_meme_cle_memes_params_meme_job(self):
        first = self.submit_title()
        replay = self.submit_title()
        self.assertEqual(replay["job_id"], first["job_id"])
        self.assertTrue(replay["deduplicated"])
        self.assertFalse(first["deduplicated"])

    def test_ordre_params_et_defauts_explicites_meme_empreinte(self):
        first = self.store.submit(
            idempotency_key="ord-1", template_id="title-royal-center",
            params={"title": "T", "fps": 30, "format_id": "landscape_16_9"})
        replay = self.store.submit(
            idempotency_key="ord-1", template_id="title-royal-center",
            params={"format_id": "landscape_16_9", "title": "T"})
        self.assertEqual(replay["job_id"], first["job_id"])
        self.assertTrue(replay["deduplicated"])

    def test_meme_cle_params_differents_conflit_original_intact(self):
        first = self.submit_title()
        self.preview(first)
        self.assertRefused("idempotency_conflict", self.submit_title,
                           title="Autre titre")
        stored = self.store.get(first["job_id"])
        self.assertEqual(stored["params"]["title"], "Bonjour Quantum")
        self.assertEqual(stored["state"], "preview_ready")

    def test_meme_cle_autre_template_conflit(self):
        self.submit_title()
        self.assertRefused("idempotency_conflict", self.store.submit,
                           idempotency_key="key-1",
                           template_id="title-royal-chapter",
                           params={"chapter": "01", "title": "Chapitre"})

    def test_cle_differente_memes_params_nouveau_job(self):
        first = self.submit_title(key="a")
        second = self.submit_title(key="b")
        self.assertNotEqual(first["job_id"], second["job_id"])
        self.assertEqual(first["fingerprint"], second["fingerprint"])

    def test_refus_validation_ne_consomme_pas_la_cle(self):
        self.assertRefused("param_too_long", self.submit_title,
                           key="retry", title="x" * 100)
        job = self.submit_title(key="retry")
        self.assertEqual(job["state"], "awaiting_preview")

    def test_cle_invalide_refusee(self):
        for key in ("", "../etc", "a b", None, 42):
            self.assertRefused("invalid_key", self.store.submit,
                               idempotency_key=key,
                               template_id="title-royal-center",
                               params={"title": "T"})

    def test_mutation_job_retourne_sans_effet_sur_store(self):
        job = self.submit_title()
        job["params"]["title"] = "piraté"
        job["state"] = "applied"
        stored = self.store.get(job["job_id"])
        self.assertEqual(stored["params"]["title"], "Bonjour Quantum")
        self.assertEqual(stored["state"], "awaiting_preview")


class TestPreviewBeforeApply(ContractTestCase):
    def test_apply_sans_apercu_refuse(self):
        job = self.submit_title()
        self.assertRefused("preview_required", self.store.apply,
                           job["job_id"], target_clip_id="clip_1", now=1000)

    def test_apercu_puis_apply_nominal_manifeste_licence(self):
        job = self.submit_title()
        ready = self.preview(job)
        self.assertEqual(ready["state"], "preview_ready")
        applied = self.store.apply(job["job_id"], target_clip_id="clip_1",
                                   now=1100, commercial_use=True)
        self.assertEqual(applied["state"], "applied")
        manifest = applied["applied"]["manifest"]
        self.assertEqual(manifest["licence_note"], QUANTUM_LICENCE_NOTE)
        self.assertIsNone(manifest["attribution_text"])
        self.assertEqual(manifest["preview_asset_id"], "preview_1")
        self.assertEqual(manifest["fingerprint"], job["fingerprint"])

    def test_apercu_autres_params_refuse_etat_inchange(self):
        job = self.submit_title()
        other = self.submit_title(key="other", title="Autre")
        self.assertRefused("preview_mismatch", self.preview, job,
                           fingerprint=other["fingerprint"])
        self.assertEqual(self.store.get(job["job_id"])["state"],
                         "awaiting_preview")

    def test_apercu_geometrie_differente_refuse(self):
        job = self.submit_title()
        self.assertRefused("preview_mismatch", self.preview, job,
                           width=1080, height=1920)
        self.assertRefused("preview_mismatch", self.preview, job,
                           frame_count=job["frame_count"] - 1)

    def test_apercu_asset_id_chemin_refuse(self):
        job = self.submit_title()
        self.assertRefused("invalid_asset_id", self.preview, job,
                           preview_asset_id="/tmp/preview.mp4")

    def test_apercu_expire_apply_refuse_puis_reapercu(self):
        job = self.submit_title()
        self.preview(job, now=1000)
        self.assertRefused("preview_expired", self.store.apply,
                           job["job_id"], target_clip_id="clip_1",
                           now=1000 + PREVIEW_TTL_SECONDS + 1)
        self.assertEqual(self.store.get(job["job_id"])["state"],
                         "awaiting_preview")
        self.preview(job, now=5000)
        applied = self.store.apply(job["job_id"], target_clip_id="clip_1",
                                   now=5000 + PREVIEW_TTL_SECONDS)
        self.assertEqual(applied["state"], "applied")

    def test_double_apply_meme_cible_idempotent_autre_cible_conflit(self):
        job = self.submit_title()
        self.preview(job)
        self.store.apply(job["job_id"], target_clip_id="clip_1", now=1100)
        replay = self.store.apply(job["job_id"], target_clip_id="clip_1",
                                  now=1200)
        self.assertTrue(replay["deduplicated"])
        self.assertRefused("already_applied_conflict", self.store.apply,
                           job["job_id"], target_clip_id="clip_2", now=1200)

    def test_apercu_apres_apply_refuse(self):
        job = self.submit_title()
        self.preview(job)
        self.store.apply(job["job_id"], target_clip_id="clip_1", now=1100)
        self.assertRefused("invalid_state", self.preview, job, now=1200)

    def test_cancel_bloque_apercu_et_apply(self):
        job = self.submit_title()
        self.store.cancel(job["job_id"])
        self.assertRefused("invalid_state", self.preview, job)
        self.assertRefused("invalid_state", self.store.apply, job["job_id"],
                           target_clip_id="clip_1", now=1000)

    def test_reapercu_avant_apply_remplace_le_precedent(self):
        job = self.submit_title()
        self.preview(job, now=1000)
        ready = self.preview(job, now=2000, preview_asset_id="preview_2")
        self.assertEqual(ready["preview"]["preview_asset_id"], "preview_2")
        applied = self.store.apply(job["job_id"], target_clip_id="clip_1",
                                   now=2000 + PREVIEW_TTL_SECONDS)
        self.assertEqual(applied["applied"]["manifest"]["preview_asset_id"],
                         "preview_2")

    def test_horloge_a_rebours_refusee(self):
        job = self.submit_title()
        self.preview(job, now=1000)
        self.assertRefused("preview_mismatch", self.store.apply,
                           job["job_id"], target_clip_id="clip_1", now=999)

    def test_commercial_use_non_booleen_refuse(self):
        job = self.submit_title()
        self.preview(job)
        self.assertRefused("param_type", self.store.apply, job["job_id"],
                           target_clip_id="clip_1", now=1100,
                           commercial_use="oui")

    def test_rejeu_cle_apres_cancel_retourne_job_annule(self):
        job = self.submit_title()
        self.store.cancel(job["job_id"])
        replay = self.submit_title()
        self.assertEqual(replay["job_id"], job["job_id"])
        self.assertEqual(replay["state"], "cancelled")
        self.assertTrue(replay["deduplicated"])

    def test_cle_param_non_chaine_refusee_proprement(self):
        self.assertRefused("param_type", self.store.submit,
                           idempotency_key="k", template_id="title-royal-center",
                           params={"title": "T", 1: "x"})

    def test_job_inconnu_refuse(self):
        self.assertRefused("unknown_job", self.store.get, "job_nope")
        self.assertRefused("unknown_job", self.store.apply, "job_nope",
                           target_clip_id="clip_1", now=0)


class TestLicenceAttributionApply(ContractTestCase):
    def setUp(self):
        super().setUp()
        self.registry.register(signed_external())
        self.job = self.store.submit(
            idempotency_key="ext-apply", template_id="stat-bar-exemple",
            params={"label": "Vues", "value_pct": 42})
        self.preview(self.job)

    def test_attribution_non_acquittee_refusee(self):
        self.assertRefused("attribution_required", self.store.apply,
                           self.job["job_id"], target_clip_id="clip_1",
                           now=1100)
        self.assertRefused("attribution_required", self.store.apply,
                           self.job["job_id"], target_clip_id="clip_1",
                           now=1100, attribution_ack="Merci Exemple Studio")
        self.assertEqual(self.store.get(self.job["job_id"])["state"],
                         "preview_ready")

    def test_usage_commercial_interdit_par_licence_refuse(self):
        self.assertRefused("commercial_use_forbidden", self.store.apply,
                           self.job["job_id"], target_clip_id="clip_1",
                           now=1100, commercial_use=True,
                           attribution_ack=ATTRIBUTION)

    def test_apply_externe_conforme_manifeste_attribution_exacte(self):
        applied = self.store.apply(self.job["job_id"],
                                   target_clip_id="clip_1", now=1100,
                                   attribution_ack=ATTRIBUTION)
        manifest = applied["applied"]["manifest"]
        self.assertEqual(manifest["attribution_text"], ATTRIBUTION)
        self.assertEqual(manifest["licence_id"], "CC-BY-4.0")


if __name__ == "__main__":
    unittest.main()
