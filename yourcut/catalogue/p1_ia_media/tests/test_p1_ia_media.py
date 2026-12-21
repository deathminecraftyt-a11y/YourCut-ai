"""Tests purs P1 IA média — aucun moteur, aucun réseau, aucune E/S."""

import unittest

from yourcut.catalogue.p1_ia_media import (
    ENGINE_REGISTRY,
    EngineSpec,
    IaMediaError,
    build_job,
    plan_broll,
    plan_caption_translation,
    plan_fond_ia,
    plan_upscale,
    validate_engine,
    validate_translated_captions,
)


class TestLicences(unittest.TestCase):
    def test_registry_kinds_closed(self):
        for spec in ENGINE_REGISTRY:
            self.assertIn(spec.kind, ("caption_translation", "broll", "fond_ia", "upscale"))

    def test_unverified_never_bundled_or_downloaded(self):
        for spec in ENGINE_REGISTRY:
            if not spec.licence_verified and spec.distribution in ("bundled", "download_first_run"):
                with self.assertRaises(IaMediaError):
                    validate_engine(spec)

    def test_copyleft_library_refused(self):
        spec = EngineSpec("x", "caption_translation", "copyleft", "cc_by",
                          "separate_process", linkage="library", licence_verified=True)
        with self.assertRaises(IaMediaError):
            validate_engine(spec)

    def test_copyleft_separate_process_ok(self):
        spec = EngineSpec("x", "caption_translation", "copyleft", "cc_by",
                          "separate_process", licence_verified=True)
        self.assertIs(validate_engine(spec), spec)

    def test_nc_weights_refused_when_monetised(self):
        # Le piège NLLB : code permissif, poids CC-BY-NC.
        with self.assertRaises(IaMediaError):
            plan_caption_translation("nllb-200", "cap1", "fr", "en")
        job = plan_caption_translation("nllb-200", "cap1", "fr", "en", monetised=False)
        self.assertEqual(job["weights_licence"], "cc_by_nc")

    def test_unknown_licence_refused(self):
        spec = EngineSpec("x", "upscale", "mystere", "permissive",
                          "separate_process", licence_verified=True)
        with self.assertRaises(IaMediaError):
            validate_engine(spec)

    def test_cloud_must_be_byok(self):
        spec = EngineSpec("x", "upscale", "proprietary_cloud", "proprietary_cloud",
                          "bundled", linkage="cloud_api", licence_verified=True)
        with self.assertRaises(IaMediaError):
            validate_engine(spec)


class TestCaptionTranslation(unittest.TestCase):
    def test_plan_local_blocked_until_verified(self):
        job = plan_caption_translation("argos-translate", "cap1", "fr", "en")
        self.assertTrue(job["requires_approval"])
        self.assertFalse(job["network"])
        self.assertIn("non revérifiée", job["execution_blocked"])
        self.assertEqual(len(job["job_hash"]), 64)

    def test_same_language_refused(self):
        with self.assertRaises(IaMediaError):
            plan_caption_translation("argos-translate", "cap1", "fr", "fr")

    def test_cloud_needs_consent_and_lists_data(self):
        with self.assertRaises(IaMediaError):
            plan_caption_translation("cloud-llm-byok", "cap1", "fr", "en")
        job = plan_caption_translation("cloud-llm-byok", "cap1", "fr", "en",
                                       cloud_consent=True)
        self.assertTrue(job["network"])
        self.assertEqual(job["data_sent"], ["caption_text", "segment_timecodes"])
        self.assertIsNone(job["execution_blocked"])

    def test_path_as_asset_refused(self):
        with self.assertRaises(IaMediaError):
            plan_caption_translation("argos-translate", "/home/x/cap.json", "fr", "en")

    def test_wrong_kind_engine_refused(self):
        with self.assertRaises(IaMediaError):
            plan_caption_translation("realesrgan", "cap1", "fr", "en")

    SRC = [{"id": "s1", "start_ms": 0, "end_ms": 2000, "text": "Bonjour le monde"},
           {"id": "s2", "start_ms": 2000, "end_ms": 3000, "text": "Merci"}]

    def test_translation_ok_with_cps_warning(self):
        dst = [{"id": "s1", "start_ms": 0, "end_ms": 2000, "text": "Hello world"},
               {"id": "s2", "start_ms": 2000, "end_ms": 3000,
                "text": "Thank you very much indeed my friend"}]
        out = validate_translated_captions(self.SRC, dst)
        self.assertEqual(out["segments"], 2)
        self.assertFalse(out["readable"])
        self.assertEqual(out["warnings"][0]["segment_id"], "s2")

    def test_timecode_or_id_change_refused(self):
        for dst in (
            [{"id": "s1", "start_ms": 10, "end_ms": 2000, "text": "Hi"},
             {"id": "s2", "start_ms": 2000, "end_ms": 3000, "text": "Thanks"}],
            [{"id": "s9", "start_ms": 0, "end_ms": 2000, "text": "Hi"},
             {"id": "s2", "start_ms": 2000, "end_ms": 3000, "text": "Thanks"}],
            [{"id": "s1", "start_ms": 0, "end_ms": 2000, "text": "  "},
             {"id": "s2", "start_ms": 2000, "end_ms": 3000, "text": "Thanks"}],
        ):
            with self.assertRaises(IaMediaError):
                validate_translated_captions(self.SRC, dst)


class TestBroll(unittest.TestCase):
    def test_query_slot_plan(self):
        job = plan_broll("stock-pexels",
                         [{"start_ms": 0, "end_ms": 3000, "query": "ville nuit pluie"}],
                         cloud_consent=True)
        self.assertEqual(job["params"]["slots"][0]["status"], "a_chercher")

    def test_asset_without_provenance_refused(self):
        with self.assertRaises(IaMediaError):
            plan_broll("stock-pexels",
                       [{"start_ms": 0, "end_ms": 3000, "asset_id": "clip1"}],
                       cloud_consent=True)

    def test_cc_by_needs_attribution(self):
        slot = {"start_ms": 0, "end_ms": 3000, "asset_id": "clip1",
                "licence_record": {"source": "Openverse", "licence": "cc_by"}}
        with self.assertRaises(IaMediaError):
            plan_broll("stock-openverse", [slot], cloud_consent=True)
        slot["licence_record"]["attribution"] = "Photo par X, CC BY"
        job = plan_broll("stock-openverse", [slot], cloud_consent=True)
        self.assertTrue(job["attribution_required"])

    def test_nc_media_refused_when_monetised(self):
        slot = {"start_ms": 0, "end_ms": 3000, "asset_id": "clip1",
                "licence_record": {"source": "Openverse", "licence": "cc_by_nc",
                                   "attribution": "X"}}
        with self.assertRaises(IaMediaError):
            plan_broll("stock-openverse", [slot], cloud_consent=True)

    def test_overlapping_slots_refused(self):
        with self.assertRaises(IaMediaError):
            plan_broll("stock-pexels",
                       [{"start_ms": 0, "end_ms": 3000, "query": "a"},
                        {"start_ms": 2000, "end_ms": 4000, "query": "b"}],
                       cloud_consent=True)

    def test_url_in_query_refused(self):
        with self.assertRaises(IaMediaError):
            plan_broll("stock-pexels",
                       [{"start_ms": 0, "end_ms": 3000, "query": "voir https://x.example"}],
                       cloud_consent=True)


class TestFondIa(unittest.TestCase):
    def test_remove_alpha_only(self):
        job = plan_fond_ia("rembg-u2net", "clip1", "remove")
        self.assertEqual(job["params"]["mode"], "remove")
        with self.assertRaises(IaMediaError):
            plan_fond_ia("rembg-u2net", "clip1", "remove", prompt="plage")

    def test_generate_needs_prompt_and_seed(self):
        with self.assertRaises(IaMediaError):
            plan_fond_ia("sd-inpaint-local", "clip1", "generate", prompt="plage")
        job = plan_fond_ia("sd-inpaint-local", "clip1", "generate",
                           prompt="plage au coucher du soleil", seed=42)
        self.assertEqual(job["weights_licence"], "open_rail")
        self.assertEqual(job["params"]["seed"], 42)

    def test_replace_needs_background_asset(self):
        with self.assertRaises(IaMediaError):
            plan_fond_ia("rembg-u2net", "clip1", "replace")
        job = plan_fond_ia("rembg-u2net", "clip1", "replace",
                           background_asset_id="fond1")
        self.assertEqual(job["params"]["background_asset_id"], "fond1")


class TestUpscale(unittest.TestCase):
    def test_even_output_and_hash_stable(self):
        a = plan_upscale("realesrgan", "clip1", 641, 361, 2.0)
        b = plan_upscale("realesrgan", "clip1", 641, 361, 2.0)
        self.assertEqual(a["params"]["output"], {"width": 1282, "height": 722})
        self.assertEqual(a["job_hash"], b["job_hash"])

    def test_factor_closed_and_cap(self):
        with self.assertRaises(IaMediaError):
            plan_upscale("realesrgan", "clip1", 640, 360, 3.0)
        with self.assertRaises(IaMediaError):
            plan_upscale("realesrgan", "clip1", 3840, 2160, 4.0)


class TestDispatch(unittest.TestCase):
    def test_build_job(self):
        job = build_job("upscale", "realesrgan", asset_id="c1",
                        width=640, height=360, factor=2.0)
        self.assertEqual(job["kind"], "upscale")
        with self.assertRaises(IaMediaError):
            build_job("inconnu", "realesrgan")


if __name__ == "__main__":
    unittest.main()
