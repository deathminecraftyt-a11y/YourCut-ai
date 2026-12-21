import unittest
from datetime import datetime, timezone

from yourcut.catalogue.p0_captions_voix.pipeline import (
    JobError, ass_document, burn_in_argv, caption_layout, captions_qa,
    consent_gate, lufs_qa, publication_verdict, runner_plan, transition,
    validate_job,
)

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
SHA = "a" * 64


def consent(**over):
    doc = {
        "schema": "yourcut.voice-consent/2",
        "consent_id": "c1", "subject_id": "s1", "signed_name": "X Y",
        "voice_profile_id": "profil1", "reference_audio_sha256": SHA,
        "purposes": ["narration"], "languages": ["fr"],
        "commercial_use": True,
        "granted_at": "2026-12-01T00:00:00+00:00",
        "expires_at": "2027-12-01T00:00:00+00:00",
        "status": "granted", "revoked_at": None, "statement_version": 1,
        "attestations": {
            "is_voice_owner_or_authorized": True,
            "understands_synthetic_cloning": True,
            "acknowledges_ai_disclosure": True},
        "signature": {"algorithm": "ed25519", "signer_id": "sig1",
                      "key_id": "k1", "signed_at": "2026-12-01T00:00:00Z",
                      "signature": "c2ln"},
    }
    doc.update(over)
    return doc


def pocket_job(**over):
    job = {
        "schema": "yourcut.p0-captions-voix/1", "job_id": "job1",
        "mode": "voice_then_captions_burn_in", "language": "fr",
        "purpose": "narration", "commercial_use": True,
        "text": "Bonjour le monde.", "video_asset_id": "vid1",
        "voice": {"engine": "pocket", "voice_profile_id": "profil1",
                  "reference_asset_id": "ref1",
                  "reference_audio_sha256": SHA, "consent": consent()},
        "ai_disclosure": True,
    }
    job.update(over)
    return job


def kokoro_job(**over):
    job = pocket_job(voice={"engine": "kokoro", "voice_id": "ff_siwis"})
    job.update(over)
    return job


CAPS = [
    {"text": "Bonjour", "start_s": 0.0, "end_s": 0.8, "safe_zone": True},
    {"text": "le monde !", "start_s": 0.8, "end_s": 1.6,
     "safe_zone": True},
]


class TestValidateJob(unittest.TestCase):
    def test_pocket_ok_defaults(self):
        job = validate_job(pocket_job())
        self.assertEqual(job["frame"], {"width": 1080, "height": 1920,
                                        "fps": 30})
        self.assertEqual(job["style"]["anchor_y_pct"], 71.5)
        self.assertEqual(job["style"]["max_ink_width_pct"], 68.0)

    def test_unknown_field_and_path_id_refused(self):
        with self.assertRaises(JobError):
            validate_job(pocket_job(shell="rm -rf /"))
        with self.assertRaises(JobError) as cm:
            validate_job(pocket_job(video_asset_id="../etc/passwd"))
        self.assertEqual(cm.exception.code, "invalid_id")

    def test_kokoro_cannot_clone(self):
        with self.assertRaises(JobError) as cm:
            validate_job(kokoro_job(voice={
                "engine": "kokoro", "voice_id": "ff_siwis",
                "reference_asset_id": "ref1"}))
        self.assertEqual(cm.exception.code, "cloning_forbidden")
        with self.assertRaises(JobError):
            validate_job(kokoro_job(voice={"engine": "kokoro",
                                           "voice_id": "voix_inventee"}))

    def test_pocket_requires_consent_and_disclosure(self):
        job = pocket_job()
        del job["voice"]["consent"]
        with self.assertRaises(JobError) as cm:
            validate_job(job)
        self.assertEqual(cm.exception.code, "consent_required")
        with self.assertRaises(JobError) as cm:
            validate_job(pocket_job(ai_disclosure=False))
        self.assertEqual(cm.exception.code, "disclosure_required")

    def test_mode_coherence(self):
        with self.assertRaises(JobError):  # burn-in sans audio existant
            validate_job({"schema": "yourcut.p0-captions-voix/1",
                          "job_id": "j", "mode": "captions_burn_in",
                          "language": "fr", "video_asset_id": "v1"})
        job = validate_job({"schema": "yourcut.p0-captions-voix/1",
                            "job_id": "j", "mode": "captions_burn_in",
                            "language": "fr", "video_asset_id": "v1",
                            "audio_asset_id": "a1"})
        self.assertEqual(job["voice"]["engine"], "none")
        with self.assertRaises(JobError):  # paysage refusé en burn-in
            validate_job(pocket_job(frame={"width": 1920, "height": 1080,
                                           "fps": 30}))

    def test_style_cannot_escape_safe_zone(self):
        with self.assertRaises(JobError):
            validate_job(pocket_job(style={"max_ink_width_pct": 90}))
        with self.assertRaises(JobError):
            validate_job(pocket_job(style={"anchor_y_pct": 90}))


class TestConsentGate(unittest.TestCase):
    def gate(self, doc, **job_over):
        job = validate_job(pocket_job(**job_over))
        job["voice"]["consent"] = doc
        return consent_gate(job, NOW)

    def test_authorized_provenance_without_personal_data(self):
        out = self.gate(consent())
        self.assertTrue(out["authorized"])
        self.assertNotIn("signed_name", out)
        self.assertEqual(out["signature_verified_by"],
                         "yourcut.engines.voice.consent")

    def test_kokoro_needs_no_consent(self):
        out = consent_gate(validate_job(kokoro_job()), NOW)
        self.assertFalse(out["required"])

    def test_legacy_v1_never_authorizes(self):
        with self.assertRaises(JobError) as cm:
            self.gate(consent(schema="yourcut.voice-consent/1"))
        self.assertEqual(cm.exception.code, "consent_unauthenticated")

    def test_expired_revoked_unsigned(self):
        for doc, code in (
                (consent(expires_at="2026-12-20T00:00:00+00:00"),
                 "consent_expired"),
                (consent(status="revoked"), "consent_revoked"),
                (consent(signature=None), "consent_unauthenticated")):
            with self.assertRaises(JobError) as cm:
                self.gate(doc)
            self.assertEqual(cm.exception.code, code)

    def test_scope_profile_hash_purpose_language_commercial(self):
        cases = [
            consent(voice_profile_id="autre"),
            consent(reference_audio_sha256="b" * 64),
            consent(purposes=["podcast"]),
            consent(languages=["en"]),
            consent(commercial_use=False),
        ]
        for doc in cases:
            with self.assertRaises(JobError) as cm:
                self.gate(doc)
            self.assertEqual(cm.exception.code, "consent_scope")

    def test_attestation_missing(self):
        doc = consent()
        doc["attestations"]["acknowledges_ai_disclosure"] = False
        with self.assertRaises(JobError):
            self.gate(doc)


class TestSafeZone(unittest.TestCase):
    def test_nominal_caption_safe(self):
        out = caption_layout(frame_width=1080, frame_height=1920,
                             ink_width_px=600, cap_height_px=44)
        self.assertTrue(out["safe_zone"], out)
        self.assertLessEqual(out["ink_width_pct"], 68.0)
        self.assertLessEqual(out["bottom_pct"], 75.0)
        self.assertLessEqual(out["right_pct"], 84.0)

    def test_wide_caption_shrinks_within_bound(self):
        out = caption_layout(frame_width=1080, frame_height=1920,
                             ink_width_px=760, cap_height_px=44)
        self.assertTrue(out["safe_zone"], out)
        self.assertGreaterEqual(out["shrink"], 0.75)
        self.assertLess(out["shrink"], 1.0)

    def test_huge_caption_must_resplit(self):
        out = caption_layout(frame_width=1080, frame_height=1920,
                             ink_width_px=1400, cap_height_px=44)
        self.assertFalse(out["safe_zone"])
        self.assertIn("caption_too_wide_resplit", out["blockers"])

    def test_captions_qa_overlap_and_unsafe(self):
        self.assertTrue(captions_qa(CAPS)["passed"])
        bad = [dict(CAPS[0]), dict(CAPS[1], start_s=0.5)]
        self.assertIn("caption_overlap", captions_qa(bad)["blockers"])
        unsafe = [dict(CAPS[0], safe_zone=False)]
        self.assertFalse(captions_qa(unsafe)["passed"])
        self.assertFalse(captions_qa([])["passed"])


class TestLufsQa(unittest.TestCase):
    def test_targets_voice_and_final(self):
        self.assertTrue(lufs_qa(integrated_lufs=-16.4,
                                true_peak_dbtp=-1.5, stage="voice")["passed"])
        self.assertTrue(lufs_qa(integrated_lufs=-14.0,
                                true_peak_dbtp=-1.0)["passed"])

    def test_off_target_and_peak(self):
        out = lufs_qa(integrated_lufs=-20.0, true_peak_dbtp=-0.2)
        self.assertFalse(out["passed"])
        self.assertEqual(set(out["blockers"]),
                         {"lufs_off_target", "true_peak_over"})
        self.assertEqual(out["gain_needed_db"], 6.0)
        self.assertTrue(out["limiter_required"])

    def test_unmeasurable_fails_closed(self):
        out = lufs_qa(integrated_lufs=None, true_peak_dbtp=None)
        self.assertFalse(out["passed"])
        self.assertEqual(out["blockers"], ["loudness_unmeasurable"])


class TestPlanAssVerdict(unittest.TestCase):
    def test_plan_order_pocket(self):
        steps = [s["step"] for s in runner_plan(validate_job(pocket_job()))]
        self.assertEqual(steps, [
            "validate_job", "consent_gate", "synthesize_voice",
            "voice_lufs_qa", "transcribe_align", "chunk_captions",
            "safe_zone_qa", "render_ass", "burn_in", "mix_loudnorm",
            "final_qa", "deliver_video"])

    def test_plan_kokoro_no_consent_step_and_voice_only_short(self):
        steps = [s["step"] for s in runner_plan(validate_job(kokoro_job()))]
        self.assertNotIn("consent_gate", steps)
        job = validate_job(kokoro_job(mode="voice_only",
                                      video_asset_id=None))
        steps = [s["step"] for s in runner_plan(job)]
        self.assertEqual(steps[-1], "deliver_audio")
        self.assertNotIn("burn_in", steps)

    def test_burn_in_argv_no_shell_no_path(self):
        argv = burn_in_argv(validate_job(pocket_job()))
        self.assertEqual(argv[0], "ffmpeg")
        self.assertIn("{asset:vid1}", argv)
        self.assertTrue(all(";" not in a and "&&" not in a for a in argv))

    def test_ass_document_escaped_and_uppercase(self):
        job = validate_job(pocket_job())
        caps = [dict(CAPS[0], text="Bonjour {\\pos(0,0)}"),
                dict(CAPS[1])]
        doc = ass_document(job, caps)
        self.assertIn("PlayResX: 1080", doc)
        self.assertIn("BONJOUR \\{\\\\POS(0,0)\\}", doc)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:00.80", doc)

    def test_ass_refuses_unsafe_track(self):
        job = validate_job(pocket_job())
        with self.assertRaises(JobError):
            ass_document(job, [dict(CAPS[0], safe_zone=False)])

    def test_transitions(self):
        self.assertEqual(transition("validating", "blocked"), "blocked")
        with self.assertRaises(JobError):
            transition("blocked", "synthesizing")
        with self.assertRaises(JobError):
            transition("queued", "done")

    def test_publication_verdict(self):
        job = validate_job(pocket_job())
        ok = publication_verdict(
            job=job, consent=consent_gate(job, NOW), captions=CAPS,
            voice_lufs=lufs_qa(integrated_lufs=-16.0, true_peak_dbtp=-2.0,
                               stage="voice"),
            final_lufs=lufs_qa(integrated_lufs=-14.2, true_peak_dbtp=-1.3))
        self.assertTrue(ok["ready_to_publish"], ok)
        ko = publication_verdict(job=job, consent={"required": True,
                                                   "authorized": False},
                                 captions=CAPS, voice_lufs=None,
                                 final_lufs=None)
        self.assertFalse(ko["ready_to_publish"])
        self.assertIn("consent_not_authorized", ko["blockers"])


if __name__ == "__main__":
    unittest.main()
