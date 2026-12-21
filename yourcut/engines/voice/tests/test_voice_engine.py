import copy
import hashlib
import json
import struct
import sys
import tempfile
import unittest
import wave
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.voice import (  # noqa: E402
    MODEL_SPECS, ConsentError, ConsentTrust, EngineKind, Purpose,
    TrustedSigner, VoiceEngine, VoiceError, VoiceJob,
    bundled_weight_files, ed25519_public_key, parse_consent, sign_consent,
    split_blocks)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
# Test-only signer seed (never a real subject key).
SIGNER_SEED = bytes(range(32))


def write_wav(path, seconds=5.0, rate=24000):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack("<%dh" % frames, *([0] * frames)))


class FakeRunner:
    """Stands in for the host kokoro/pocket process. No real synthesis."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, request):
        self.calls.append(request)
        if self.fail:
            raise RuntimeError("synthesis crashed")
        write_wav(request.output_path, seconds=1.0)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.reference = self.assets / "ref.wav"
        write_wav(self.reference, seconds=5.0)
        self.ref_sha = hashlib.sha256(self.reference.read_bytes()).hexdigest()
        self.kokoro_dir = self.root / "kokoro-weights"
        self.kokoro_dir.mkdir()
        for name in MODEL_SPECS[EngineKind.KOKORO].expected_files:
            (self.kokoro_dir / name).write_bytes(b"user-obtained-placeholder")
        self.pocket_dir = self.root / "pocket-weights"
        self.pocket_dir.mkdir()
        self.runner = FakeRunner()
        self.trust = ConsentTrust(signers=(TrustedSigner(
            signer_id="signer-001", key_id="key-001",
            algorithm="ed25519", key=ed25519_public_key(SIGNER_SEED),
            subject_id="subject-001"),))
        self.engine = VoiceEngine(
            self.assets, self.root / "jobs", {"ref1": "ref.wav"},
            model_dirs={EngineKind.KOKORO: self.kokoro_dir,
                        EngineKind.POCKET: self.pocket_dir},
            runner=self.runner, now=lambda: NOW,
            consent_trust=self.trust)

    def tearDown(self):
        self.tmp.cleanup()

    def consent(self, **overrides):
        doc = {
            "schema": "yourcut.voice-consent/1",
            "consent_id": "consent-001",
            "subject_id": "subject-001",
            "signed_name": "Personne Exemple",
            "voice_profile_id": "profile-001",
            "reference_audio_sha256": self.ref_sha,
            "purposes": ["narration"],
            "languages": ["fr"],
            "commercial_use": False,
            "granted_at": "2026-12-01T10:00:00+01:00",
            "expires_at": "2027-12-01T10:00:00+01:00",
            "status": "granted",
            "revoked_at": None,
            "statement_version": 1,
            "attestations": {
                "is_voice_owner_or_authorized": True,
                "understands_synthetic_cloning": True,
                "acknowledges_ai_disclosure": True,
            },
        }
        doc.update(overrides)
        return self.sign(doc)

    def sign(self, doc):
        try:
            signed_at = datetime.fromisoformat(
                doc["granted_at"].replace("Z", "+00:00"))
            if signed_at.tzinfo is None:
                signed_at = NOW
        except (KeyError, ValueError, AttributeError):
            signed_at = NOW
        return sign_consent(
            doc, signer_id="signer-001", key_id="key-001",
            algorithm="ed25519", key=SIGNER_SEED, signed_at=signed_at)

    def pocket_job(self, **overrides):
        kwargs = dict(engine=EngineKind.POCKET, text="Bonjour le monde.",
                      language="fr", output_name="voix",
                      voice_profile_id="profile-001",
                      reference_asset_id="ref1")
        kwargs.update(overrides)
        return VoiceJob(**kwargs)

    def kokoro_job(self, **overrides):
        kwargs = dict(engine=EngineKind.KOKORO, text="Bonjour le monde.",
                      language="fr", output_name="voix",
                      voice_id="ff_siwis")
        kwargs.update(overrides)
        return VoiceJob(**kwargs)


class KokoroContractTests(Fixture):
    def test_predefined_voice_accepted(self):
        result = self.engine.run(self.kokoro_job())
        self.assertEqual(result.voice_id, "ff_siwis")
        self.assertIsNone(result.consent_id)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIsNone(self.runner.calls[0].reference_path)
        self.assertTrue(Path(result.output_path).is_file())
        self.assertEqual(result.target_loudness_lufs, -16.0)

    def test_unknown_voice_refused_before_runner(self):
        with self.assertRaises(ValueError):
            self.engine.run(self.kokoro_job(voice_id="celebrity-clone"))
        self.assertEqual(self.runner.calls, [])

    def test_language_mismatch_refused(self):
        with self.assertRaises(VoiceError):
            self.engine.run(self.kokoro_job(language="en"))
        self.assertEqual(self.runner.calls, [])

    def test_kokoro_cannot_carry_reference_or_profile(self):
        with self.assertRaises(ValueError):
            self.kokoro_job(reference_asset_id="ref1")
        with self.assertRaises(ValueError):
            self.kokoro_job(voice_profile_id="profile-001")

    def test_kokoro_takes_no_consent_document(self):
        with self.assertRaises(VoiceError):
            self.engine.run(self.kokoro_job(), self.consent())
        self.assertEqual(self.runner.calls, [])


class PocketConsentAcceptedTests(Fixture):
    def test_complete_consent_accepted_dict_and_json_string(self):
        for document in (self.consent(), json.dumps(self.consent())):
            runner = FakeRunner()
            self.engine.runner = runner
            result = self.engine.run(self.pocket_job(), document)
            self.assertEqual(result.consent_id, "consent-001")
            self.assertEqual(result.voice_profile_id, "profile-001")
            self.assertEqual(len(runner.calls), 1)
            self.assertEqual(runner.calls[0].reference_path,
                             self.reference.resolve())
            self.assertNotIn("Personne", json.dumps(result.__dict__,
                                                     default=str))

    def test_plan_validates_consent_without_synthesizing(self):
        plan = self.engine.plan(self.pocket_job(), self.consent())
        self.assertEqual(plan.consent_id, "consent-001")
        self.assertEqual(plan.reference_sha256, self.ref_sha)
        self.assertFalse(plan.weights_bundled)
        self.assertEqual(self.runner.calls, [])


class PocketConsentRefusedTests(Fixture):
    def assert_blocked(self, document, code, job=None):
        with self.assertRaises(ConsentError) as ctx:
            self.engine.run(job or self.pocket_job(), document)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self.runner.calls, [],
                         "runner must never be reached on refused consent")
        jobs = self.root / "jobs"
        self.assertFalse(jobs.exists() and any(jobs.iterdir()))

    def test_missing_consent_blocked(self):
        self.assert_blocked(None, "consent_missing")

    def test_malformed_json_blocked(self):
        self.assert_blocked("{not json", "consent_malformed")
        self.assert_blocked('{"a":1,"a":2}', "consent_malformed")

    def test_each_missing_field_blocked(self):
        for field_name in list(self.consent()):
            doc = self.consent()
            del doc[field_name]
            with self.subTest(missing=field_name):
                self.assert_blocked(doc, "consent_incomplete")

    def test_unknown_field_blocked(self):
        self.assert_blocked(self.consent(extra="smuggled"),
                            "consent_incomplete")

    def test_false_attestation_blocked(self):
        doc = self.consent()
        doc["attestations"]["is_voice_owner_or_authorized"] = False
        self.assert_blocked(self.sign(doc), "consent_incomplete")

    def test_expired_and_not_yet_valid_blocked(self):
        self.assert_blocked(
            self.consent(expires_at="2026-12-21T11:59:00+00:00"),
            "consent_expired")
        self.assert_blocked(
            self.consent(granted_at="2026-12-22T10:00:00+01:00"),
            "consent_not_yet_valid")

    def test_revoked_blocked(self):
        self.assert_blocked(self.consent(status="revoked"), "consent_revoked")
        self.assert_blocked(
            self.consent(revoked_at="2026-12-10T10:00:00+01:00"),
            "consent_revoked")

    def test_reference_or_profile_mismatch_blocked(self):
        self.assert_blocked(
            self.consent(reference_audio_sha256="0" * 64),
            "consent_reference_mismatch")
        self.assert_blocked(self.consent(voice_profile_id="profile-999"),
                            "consent_profile_mismatch")

    def test_scope_blocked(self):
        self.assert_blocked(self.consent(), "consent_scope",
                            job=self.pocket_job(purpose=Purpose.DIALOGUE))
        self.assert_blocked(self.consent(), "consent_scope",
                            job=self.pocket_job(language="en"))
        self.assert_blocked(self.consent(), "consent_scope",
                            job=self.pocket_job(commercial_use=True))

    def test_perpetual_or_naive_dates_blocked(self):
        self.assert_blocked(self.consent(expires_at="2099-01-01T00:00:00Z"),
                            "consent_incomplete")
        self.assert_blocked(self.consent(granted_at="2026-12-01T10:00:00"),
                            "consent_incomplete")

    def test_parse_consent_rejects_bool_statement_version(self):
        with self.assertRaises(ConsentError):
            parse_consent(self.consent(statement_version=True))


class WeightsAndJobTests(Fixture):
    def test_no_bundled_weights_anywhere(self):
        self.assertEqual(bundled_weight_files(), [])
        for spec in MODEL_SPECS.values():
            self.assertFalse(spec.weights_bundled)

    def test_unconfigured_weights_block_without_download(self):
        engine = VoiceEngine(self.assets, self.root / "jobs",
                             {"ref1": "ref.wav"}, runner=self.runner,
                             now=lambda: NOW)
        with self.assertRaises(VoiceError):
            engine.run(self.kokoro_job())
        self.assertEqual(self.runner.calls, [])

    def test_model_dir_inside_package_refused(self):
        package = Path(__file__).resolve().parents[1]
        engine = VoiceEngine(
            self.assets, self.root / "jobs", {"ref1": "ref.wav"},
            model_dirs={EngineKind.POCKET: package}, runner=self.runner,
            now=lambda: NOW, consent_trust=self.trust)
        with self.assertRaises(VoiceError):
            engine.run(self.pocket_job(), self.consent())
        self.assertEqual(self.runner.calls, [])

    def test_missing_kokoro_weight_file_blocked(self):
        (self.kokoro_dir / "voices-v1.0.bin").unlink()
        with self.assertRaises(VoiceError):
            self.engine.run(self.kokoro_job())
        self.assertEqual(self.runner.calls, [])

    def test_no_runner_means_no_generation(self):
        engine = VoiceEngine(
            self.assets, self.root / "jobs", {"ref1": "ref.wav"},
            model_dirs={EngineKind.POCKET: self.pocket_dir},
            now=lambda: NOW, consent_trust=self.trust)
        with self.assertRaises(VoiceError):
            engine.run(self.pocket_job(), self.consent())

    def test_runner_failure_leaves_no_partial_output(self):
        self.engine.runner = FakeRunner(fail=True)
        with self.assertRaises(RuntimeError):
            self.engine.run(self.pocket_job(), self.consent())
        jobs = self.root / "jobs"
        self.assertFalse(jobs.exists() and any(jobs.iterdir()))

    def test_reference_confinement_and_duration(self):
        engine = VoiceEngine(
            self.assets, self.root / "jobs", {"evil": "../ref.wav"},
            model_dirs={EngineKind.POCKET: self.pocket_dir},
            runner=self.runner, now=lambda: NOW,
            consent_trust=self.trust)
        with self.assertRaises(VoiceError):
            engine.run(self.pocket_job(reference_asset_id="evil"),
                       self.consent())
        write_wav(self.reference, seconds=1.0)  # too short to clone from
        doc = self.consent(reference_audio_sha256=hashlib.sha256(
            self.reference.read_bytes()).hexdigest())
        with self.assertRaises(VoiceError):
            self.engine.run(self.pocket_job(), doc)
        self.assertEqual(self.runner.calls, [])

    def test_typed_job_validation(self):
        for bad in ("../x", "/etc/passwd", "a/b", "", "CON"):
            with self.assertRaises(ValueError):
                self.kokoro_job(output_name=bad)
        with self.assertRaises(ValueError):
            self.kokoro_job(text="  ")
        with self.assertRaises(ValueError):
            self.kokoro_job(speed=True)
        with self.assertRaises(ValueError):
            self.pocket_job(voice_id="ff_siwis")

    def test_blocks_split_at_2500_chars(self):
        text = "\n".join(["Phrase courte."] * 400)
        blocks = split_blocks(text)
        self.assertTrue(all(len(b) <= 2500 for b in blocks))
        self.assertGreater(len(blocks), 1)
        self.assertEqual(sum(b.count("Phrase") for b in blocks), 400)

    def test_consent_document_not_mutated(self):
        doc = self.consent()
        snapshot = copy.deepcopy(doc)
        self.engine.run(self.pocket_job(), doc)
        self.assertEqual(doc, snapshot)


if __name__ == "__main__":
    unittest.main()
