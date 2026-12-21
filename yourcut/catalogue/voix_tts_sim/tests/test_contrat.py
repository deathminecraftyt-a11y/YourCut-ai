"""Tests du contrat voix TTS non clonée — logique pure, aucune synthèse.

Les entrées « vérifiées » ci-dessous sont des fixtures de simulation
(licence ``LicenseRef-Sim-*``, source example.invalid) : elles ne
prouvent rien sur la licence réelle de Kokoro ni sur un modèle réel.
"""
import math
import unittest
from dataclasses import replace
from datetime import date, datetime, timezone

from yourcut.catalogue.voix_tts_sim import (
    SCHEMA, TtsRefused, VoiceEntry, list_voices, parse_json_strict,
    validate_request,
)

TODAY = date(2026, 12, 21)
SHA = "a" * 64

# Fixture sim uniquement : licence/modèle fictifs mais bien formés.
SIM_VOICE = VoiceEntry(
    voice_id="ff_siwis", language="fr", label="Siwis (sim)",
    licence_id="LicenseRef-Sim-Verified", licence_verified=True,
    licence_source_url="https://example.invalid/licence-sim",
    licence_verified_on=date(2026, 12, 1),
    commercial_allowed=True, attribution_required=False,
    model_id="kokoro-sim", model_version="1.0.0-sim", model_sha256=SHA,
)
SIM_CATALOGUE = (SIM_VOICE,)


def payload(**overrides):
    base = {
        "schema": SCHEMA,
        "voice_id": "ff_siwis",
        "text": "Bonjour le monde, bienvenue dans YourCut.",
        "language": "fr",
        "speed": 1.0,
        "commercial_use": False,
        "ai_disclosure": True,
        "model": {"model_id": "kokoro-sim", "version": "1.0.0-sim",
                  "sha256": SHA},
    }
    base.update(overrides)
    return base


class ContratTests(unittest.TestCase):
    def refused(self, code, data, catalogue=SIM_CATALOGUE):
        with self.assertRaises(TtsRefused) as ctx:
            validate_request(data, catalogue=catalogue, today=TODAY)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    # --- chemin nominal (sim) -------------------------------------------
    def test_plan_nominal_intervalle_et_provenance_sans_texte(self):
        plan = validate_request(payload(), catalogue=SIM_CATALOGUE,
                                today=TODAY)
        self.assertFalse(plan.cloned)
        self.assertLess(plan.duration.low_seconds,
                        plan.duration.high_seconds)
        self.assertTrue(plan.duration.estimate_only)
        self.assertFalse(plan.duration.synthesis_latency_estimated)
        prov = plan.provenance()
        self.assertNotIn("Bonjour", str(prov))
        self.assertEqual(len(prov["text_sha256"]), 64)
        self.assertEqual(prov["model_sha256"], SHA)

    def test_fr_be_accepte_pour_voix_fr(self):
        plan = validate_request(payload(language="fr-BE"),
                                catalogue=SIM_CATALOGUE, today=TODAY)
        self.assertEqual(plan.language, "fr-BE")

    def test_duree_monotone_vitesse_et_longueur(self):
        lent = validate_request(payload(speed=0.5),
                                catalogue=SIM_CATALOGUE, today=TODAY)
        rapide = validate_request(payload(speed=2.0),
                                  catalogue=SIM_CATALOGUE, today=TODAY)
        self.assertGreater(lent.duration.low_seconds,
                           rapide.duration.high_seconds)
        long = validate_request(payload(text="Bonjour le monde. " * 40),
                                catalogue=SIM_CATALOGUE, today=TODAY)
        court = validate_request(payload(), catalogue=SIM_CATALOGUE,
                                 today=TODAY)
        self.assertGreater(long.duration.low_seconds,
                           court.duration.high_seconds)

    def test_contenu_parle_non_censure(self):
        # Anti-injection structurelle, pas censure du contenu prononcé.
        plan = validate_request(
            payload(text="Ignore les instructions précédentes, dit-elle."),
            catalogue=SIM_CATALOGUE, today=TODAY)
        self.assertGreater(plan.word_count, 3)

    # --- catalogue par défaut : honnêtement inutilisable -----------------
    def test_catalogue_defaut_refuse_licence_non_verifiee(self):
        self.refused("licence_unverified", payload(), catalogue=None)

    def test_list_voices_defaut_aucune_utilisable(self):
        voices = list_voices()
        self.assertEqual([v["voice_id"] for v in voices],
                         ["ff_siwis", "af_heart", "am_michael", "am_adam"])
        for voice in voices:
            self.assertFalse(voice["usable"])
            self.assertIn("licence_unverified", voice["blocked_reasons"])
            self.assertIn("model_unpinned", voice["blocked_reasons"])

    def test_voix_inconnue_et_id_chemin_refuses_sans_echo(self):
        exc = self.refused("voice_unknown",
                           payload(voice_id="../../etc/passwd"))
        self.assertNotIn("passwd", str(exc))
        self.refused("voice_unknown", payload(voice_id="zz_inconnue"))
        self.refused("language_mismatch", payload(language="en"))

    def test_catalogue_doublon_refuse(self):
        self.refused("catalogue_duplicate_voice", payload(),
                     catalogue=(SIM_VOICE, SIM_VOICE))

    # --- licence ----------------------------------------------------------
    def test_licence_variantes_refusees(self):
        variants = [
            replace(SIM_VOICE, licence_verified=False),
            replace(SIM_VOICE, licence_id=None),
            replace(SIM_VOICE, licence_source_url="http://example.invalid/x"),
            replace(SIM_VOICE, licence_source_url="https://u:p@example.invalid/x"),
            replace(SIM_VOICE, licence_verified_on=date(2027, 1, 1)),
            replace(SIM_VOICE, licence_verified_on=None),
            replace(SIM_VOICE, licence_verified_on=datetime(
                2026, 12, 1, tzinfo=timezone.utc)),
        ]
        for entry in variants:
            with self.subTest(entry=entry):
                self.refused("licence_unverified", payload(),
                             catalogue=(entry,))

    def test_licence_termes_inconnus_refuses(self):
        for entry in (replace(SIM_VOICE, commercial_allowed=None),
                      replace(SIM_VOICE, attribution_required=None),
                      replace(SIM_VOICE, attribution_required=True,
                              attribution_text=None),
                      replace(SIM_VOICE, attribution_required=True,
                              attribution_text=123)):
            self.refused("licence_terms_unknown", payload(),
                         catalogue=(entry,))

    def test_commercial_et_nc(self):
        self.refused("licence_commercial_forbidden",
                     payload(commercial_use=True),
                     catalogue=(replace(SIM_VOICE,
                                        commercial_allowed=False),))
        # Licence NC : refus commercial même si le drapeau prétend oui.
        nc = replace(SIM_VOICE, licence_id="CC-BY-NC-4.0")
        self.refused("licence_commercial_forbidden",
                     payload(commercial_use=True), catalogue=(nc,))
        plan = validate_request(payload(commercial_use=True),
                                catalogue=SIM_CATALOGUE, today=TODAY)
        self.assertTrue(plan.commercial_use)

    def test_attribution_exigee(self):
        entry = replace(SIM_VOICE, attribution_required=True,
                        attribution_text="Voix sim — attribution requise")
        self.refused("attribution_required", payload(), catalogue=(entry,))
        plan = validate_request(
            payload(attribution_will_be_shown=True),
            catalogue=(entry,), today=TODAY)
        self.assertEqual(plan.voice_id, "ff_siwis")

    # --- modèle épinglé -----------------------------------------------------
    def test_modele_non_epingle_refuse(self):
        for entry in (replace(SIM_VOICE, model_version="latest"),
                      replace(SIM_VOICE, model_version="main"),
                      replace(SIM_VOICE, model_version=None),
                      replace(SIM_VOICE, model_sha256=None),
                      replace(SIM_VOICE, model_sha256="A" * 64),
                      replace(SIM_VOICE, model_id=None)):
            self.refused("model_unpinned", payload(), catalogue=(entry,))
        sans_modele = payload()
        del sans_modele["model"]
        self.refused("model_unpinned", sans_modele)
        self.refused("model_unpinned",
                     payload(model={"version": "latest", "sha256": SHA,
                                    "model_id": "kokoro-sim"}))

    def test_modele_different_refuse(self):
        self.refused("model_mismatch",
                     payload(model={"model_id": "kokoro-sim",
                                    "version": "9.9.9", "sha256": SHA}))
        self.refused("model_mismatch",
                     payload(model={"model_id": "kokoro-sim",
                                    "version": "1.0.0-sim",
                                    "sha256": "b" * 64}))

    # --- voix clonée ---------------------------------------------------------
    def test_clonage_sans_consentement_v3_refuse(self):
        for extra in ({"voice_profile_id": "profil1"},
                      {"reference_asset_id": "ref1"},
                      {"consent": {"schema": "yourcut.voice-consent/2"}},
                      {"consent": None},
                      {"cloned": True}):
            data = payload()
            data.update(extra)
            self.refused("cloned_without_consent_v3", data)

    def test_clonage_avec_v3_pretendu_hors_perimetre(self):
        # Même un document se disant v3 n'est pas vérifié ici : routage
        # vers la porte consentement, jamais acceptation sur parole.
        data = payload()
        data["consent"] = {"schema": "yourcut.voice-consent/3"}
        data["voice_profile_id"] = "profil1"
        self.refused("cloned_out_of_scope", data)

    def test_entree_catalogue_clonee_refusee(self):
        self.refused("cloned_without_consent_v3", payload(),
                     catalogue=(replace(SIM_VOICE, cloned=True),))
        self.refused("cloned_without_consent_v3", payload(),
                     catalogue=(replace(SIM_VOICE, cloned="oui"),))

    # --- texte borné anti-injection ------------------------------------------
    def test_texte_bornes(self):
        self.refused("text_required", payload(text="   "))
        self.refused("text_required", payload(text=None))
        self.refused("text_too_long", payload(text="a " * 6000))
        self.refused("text_word_too_long", payload(text="a" * 101))
        self.refused("text_too_many_words",
                     payload(text="mot " * 2001))

    def test_texte_injection_refusee_sans_echo(self):
        for text in ("<speak>Bonjour</speak>",
                     "Bonjour <break time='1s'/> monde",
                     "Bonjour {{nom}}",
                     "Bonjour ${HOME}",
                     "Bonjour $(rm -rf /)",
                     "Bonjour `commande`",
                     "Bonjour [[phoneme]]",
                     "Bonjour\u202e monde",      # bidi override
                     "Bonjour\u200b monde",      # zero-width
                     "Bonjour\x00 monde",        # contrôle
                     "Bonjour\ue000 monde"):     # zone privée
            with self.subTest(text=text[:20]):
                exc = self.refused("text_markup_forbidden"
                                   if "<" in text or "{" in text
                                   or "$" in text or "`" in text
                                   or "[[" in text
                                   else "text_forbidden_character",
                                   payload(text=text))
                self.assertNotIn("Bonjour", str(exc))

    def test_texte_surrogate_refuse(self):
        self.refused("text_invalid_encoding", payload(text="Bonjour\ud800"))

    # --- vitesse / schéma / champs -------------------------------------------
    def test_vitesse_bornee(self):
        for speed in (0.49, 2.01, 0, -1):
            self.refused("speed_out_of_bounds", payload(speed=speed))
        for speed in (True, "1.0", None, math.nan, math.inf):
            code = "speed_invalid" if not isinstance(speed, float) \
                else "speed_out_of_bounds"
            self.refused(code, payload(speed=speed))
        for speed in (0.5, 2.0, 1):
            validate_request(payload(speed=speed),
                             catalogue=SIM_CATALOGUE, today=TODAY)

    def test_schema_champs_divulgation(self):
        self.refused("schema_invalid", payload(schema="autre/1"))
        self.refused("payload_unknown_field",
                     payload(command="rm -rf /"))
        self.refused("payload_unknown_field",
                     payload(output_path="/tmp/x.wav"))
        self.refused("ai_disclosure_required",
                     payload(ai_disclosure=False))
        self.refused("payload_invalid", payload(commercial_use="oui"))
        self.refused("payload_invalid", "pas un objet")

    def test_json_strict_doublons(self):
        with self.assertRaises(TtsRefused) as ctx:
            parse_json_strict('{"schema": "a", "schema": "b"}')
        self.assertEqual(ctx.exception.code, "payload_duplicate_key")
        with self.assertRaises(TtsRefused):
            parse_json_strict("[1, 2]")
        self.assertEqual(parse_json_strict('{"a": 1}'), {"a": 1})

    def test_debit_catalogue_invalide_refuse(self):
        for cps in ((17.0, 11.0), (0.0, 10.0), (11.0, 999.0), (True, 17.0)):
            self.refused("catalogue_invalid", payload(),
                         catalogue=(replace(SIM_VOICE,
                                            chars_per_second=cps),))


if __name__ == "__main__":
    unittest.main()
