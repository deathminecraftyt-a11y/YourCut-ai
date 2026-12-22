"""Tests garde-fous licences assets (ressources corrigées §3).

Un test par garde : NC, ND, SA, Mixkit Restricted, attribution
manquante, audio-only avec image, source en pause Pixabay, Voicy
gratuit, crédit exact Uppbeat, plateforme seule YouTube/TikTok.
Lancer : python3 -m unittest yourcut.core.tests.test_licence_guards -v
"""
import unittest

from yourcut.core.licence_guards import (
    LicenceGuardError, enforce_licence_guards, evaluate_licence_guards)


def codes(result):
    return {f["code"]: f["severity"] for f in result["findings"]}


class LicenceGuardsTest(unittest.TestCase):
    def test_cc0_allow(self):
        r = evaluate_licence_guards(
            {"source": "Openverse", "licence": "CC0 1.0"},
            target_platform="tiktok")
        self.assertEqual(r["decision"], "allow")
        self.assertEqual(r["findings"], [])

    def test_nc_refused_when_monetized(self):
        r = evaluate_licence_guards(
            {"source": "Freesound", "licence": "CC BY-NC 4.0",
             "credit": "Son par X (CC BY-NC)"})
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["non_commercial"], "refuse")

    def test_nc_long_form_and_warn_when_not_monetized(self):
        r = evaluate_licence_guards(
            {"source": "Wikimedia Commons",
             "licence": "Creative Commons Attribution-NonCommercial 4.0",
             "credit": "Photo par X"}, monetized=False)
        self.assertEqual(r["decision"], "warn")
        self.assertEqual(codes(r)["non_commercial"], "warn")

    def test_nd_refused_when_modified(self):
        r = evaluate_licence_guards(
            {"source": "Wikimedia Commons", "licence": "CC BY-ND 4.0",
             "credit": "Clip par X"}, modified=True)
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["no_derivatives"], "refuse")

    def test_nd_warn_when_unmodified(self):
        r = evaluate_licence_guards(
            {"source": "Wikimedia Commons", "licence": "CC BY-ND 4.0",
             "credit": "Clip par X"}, modified=False)
        self.assertEqual(r["decision"], "warn")

    def test_sa_refused_without_explicit_acceptance(self):
        r = evaluate_licence_guards(
            {"source": "Wikimedia Commons", "licence": "CC BY-SA 4.0",
             "credit": "Clip par X"})
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["share_alike"], "refuse")

    def test_sa_warn_when_accepted(self):
        r = evaluate_licence_guards(
            {"source": "Wikimedia Commons", "licence": "CC BY-SA 4.0",
             "credit": "Clip par X"}, share_alike_accepted=True)
        self.assertEqual(r["decision"], "warn")
        self.assertEqual(codes(r)["share_alike"], "warn")

    def test_mixkit_restricted_refused_free_allowed(self):
        bad = evaluate_licence_guards(
            {"source": "Mixkit", "licence": "Mixkit Restricted License"})
        self.assertEqual(bad["decision"], "refuse")
        self.assertEqual(codes(bad)["restricted_licence"], "refuse")
        ok = evaluate_licence_guards(
            {"source": "Mixkit", "licence": "Mixkit Free License"})
        self.assertEqual(ok["decision"], "allow")

    def test_attribution_missing_refused_cc_by(self):
        # BY implique attribution même si le flag est absent/faux.
        r = evaluate_licence_guards(
            {"source": "Openverse", "licence": "CC BY 4.0",
             "attribution_required": False})
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["attribution_missing"], "refuse")

    def test_attribution_present_allow(self):
        r = evaluate_licence_guards(
            {"source": "Openverse", "licence": "CC BY 4.0",
             "credit": "« Titre » par X, CC BY 4.0, lien source"})
        self.assertEqual(r["decision"], "allow")

    def test_audio_only_licence_with_image_refused(self):
        r = evaluate_licence_guards(
            {"source": "NCS", "licence": "NCS licence",
             "scope": "audio_only", "credit": "Track: X [NCS Release]"},
            has_image=True)
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["audio_only_with_image"], "refuse")

    def test_audio_only_asset_with_video_stream_refused(self):
        r = evaluate_licence_guards(
            {"source": "Openverse", "licence": "CC0 1.0"},
            kind="audio_only", probe={"has_video": True})
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["audio_only_with_image"], "refuse")

    def test_audio_only_without_image_allow(self):
        r = evaluate_licence_guards(
            {"source": "Openverse", "licence": "CC0 1.0"},
            kind="audio_only", probe={"audio_only": True})
        self.assertEqual(r["decision"], "allow")

    def test_pixabay_paused_refused_at_import(self):
        r = evaluate_licence_guards(
            {"source": "Pixabay", "licence": "Pixabay Content License"})
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["source_paused"], "refuse")

    def test_pixabay_publish_warn_and_override_warn(self):
        rights = {"source": "pixabay_video",
                  "licence": "Pixabay Content License"}
        pub = evaluate_licence_guards(rights, phase="publish")
        self.assertEqual(pub["decision"], "warn")
        self.assertEqual(codes(pub)["source_paused"], "warn")
        forced = evaluate_licence_guards(
            rights, paused_source_override=True)
        self.assertEqual(forced["decision"], "warn")
        self.assertIn("source_paused_override", codes(forced))

    def test_voicy_free_warn_premium_allow(self):
        free = evaluate_licence_guards(
            {"source": "Voicy", "licence": "Voicy free", "plan": "free"})
        self.assertEqual(free["decision"], "warn")
        self.assertEqual(codes(free)["voicy_free_risk"], "warn")
        premium = evaluate_licence_guards(
            {"source": "Voicy", "licence": "Voicy Premium",
             "plan": "premium"})
        self.assertEqual(premium["decision"], "allow")

    def test_voicy_warn_acknowledgeable_but_refuse_never(self):
        r = evaluate_licence_guards(
            {"source": "Voicy", "licence": "Voicy free"},
            acknowledged=["voicy_free_risk"])
        self.assertEqual(r["decision"], "allow")
        self.assertTrue(r["findings"][0]["acknowledged"])
        bad = evaluate_licence_guards(
            {"source": "Mixkit", "licence": "Restricted"},
            acknowledged=["restricted_licence"])
        self.assertEqual(bad["decision"], "refuse")

    def test_uppbeat_credit_missing_refused(self):
        r = evaluate_licence_guards(
            {"source": "Uppbeat", "licence": "Uppbeat free licence"})
        self.assertEqual(r["decision"], "refuse")
        self.assertEqual(codes(r)["attribution_missing"], "refuse")

    def test_uppbeat_exact_credit_in_description_allow(self):
        credit = "Music from Uppbeat: https://uppbeat.io/t/x/y"
        r = evaluate_licence_guards(
            {"source": "Uppbeat", "licence": "Uppbeat free licence",
             "credit": credit, "exact_credit": credit},
            phase="publish", target_platform="youtube",
            credits_text=f"Ma vidéo\n{credit}\n#shorts")
        self.assertEqual(r["decision"], "allow")

    def test_uppbeat_credit_absent_or_altered_refused(self):
        credit = "Music from Uppbeat: https://uppbeat.io/t/x/y"
        rights = {"source": "Uppbeat",
                  "licence": "Uppbeat free licence",
                  "credit": credit, "exact_credit": credit}
        absent = evaluate_licence_guards(
            rights, phase="publish", credits_text="Ma vidéo #shorts")
        self.assertEqual(absent["decision"], "refuse")
        self.assertEqual(
            codes(absent)["credit_not_in_description"], "refuse")
        altered = evaluate_licence_guards(
            {**rights, "credit": "Musique Uppbeat"},
            phase="publish", credits_text="Musique Uppbeat")
        self.assertEqual(altered["decision"], "refuse")
        self.assertEqual(codes(altered)["credit_not_exact"], "refuse")
        unverified = evaluate_licence_guards(rights, phase="publish")
        self.assertEqual(unverified["decision"], "refuse")

    def test_youtube_library_platform_only(self):
        rights = {"source": "youtube_audio_library",
                  "licence": "YouTube Audio Library",
                  "attribution_required": True,
                  "credit": "Titre par X (YouTube Audio Library)"}
        ok = evaluate_licence_guards(rights, target_platform="youtube")
        self.assertEqual(ok["decision"], "allow")
        bad = evaluate_licence_guards(rights, target_platform="tiktok")
        self.assertEqual(bad["decision"], "refuse")
        self.assertEqual(codes(bad)["platform_only"], "refuse")
        unknown = evaluate_licence_guards(rights)
        self.assertEqual(unknown["decision"], "warn")
        self.assertIn("platform_only_undeclared", codes(unknown))

    def test_tiktok_library_platform_only(self):
        rights = {"source": "tiktok_commercial_music_library",
                  "licence": "TikTok Commercial Music Library"}
        ok = evaluate_licence_guards(rights, target_platform="tiktok")
        self.assertEqual(ok["decision"], "allow")
        bad = evaluate_licence_guards(rights, target_platform="youtube")
        self.assertEqual(bad["decision"], "refuse")

    def test_explicit_platforms_list(self):
        r = evaluate_licence_guards(
            {"source": "Coverr", "licence": "Coverr licence",
             "platforms": ["youtube", "instagram"]},
            target_platform="tiktok")
        self.assertEqual(r["decision"], "refuse")

    def test_rights_missing_import_warn_publish_refuse(self):
        imp = evaluate_licence_guards(None)
        self.assertEqual(imp["decision"], "warn")
        pub = evaluate_licence_guards(None, phase="publish")
        self.assertEqual(pub["decision"], "refuse")
        self.assertEqual(codes(pub)["rights_missing"], "refuse")

    def test_enforce_raises_with_all_refusals(self):
        with self.assertRaises(LicenceGuardError) as ctx:
            enforce_licence_guards(
                {"source": "Pixabay", "licence": "CC BY-NC-ND 4.0"})
        refused = {f.code for f in ctx.exception.findings
                   if f.severity == "refuse"}
        self.assertTrue({"source_paused", "non_commercial",
                         "no_derivatives",
                         "attribution_missing"} <= refused)


if __name__ == "__main__":
    unittest.main()
