"""Voice engine: Kokoro predefined voices, Pocket consent-gated cloning.

Synthesis itself is delegated to a host-injected ``runner`` (separate
process / optional dependency, user-obtained weights in an external
model directory). This package bundles no weights, downloads nothing,
and — for Pocket — validates the complete consent JSON against the
exact reference recording *before* the runner can be reached. A
refused consent therefore cannot produce audio, not even partially:
the isolated job directory is removed on any failure.
"""
import hashlib
import math
import shutil
import time
import uuid
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .catalog import MODEL_SPECS, get_kokoro_voice
from .consent import ConsentError, authorize, parse_consent
from .types import (MAX_OUTPUT_BYTES, MAX_OUTPUT_DURATION_S, EngineKind,
                    VoiceJob, VoicePlan, VoiceResult)

_PACKAGE_DIR = Path(__file__).resolve().parent
_WEIGHT_SUFFIXES = {".onnx", ".bin", ".safetensors", ".pt", ".pth",
                    ".ckpt", ".gguf", ".npz"}
MIN_REFERENCE_S, MAX_REFERENCE_S = 3.0, 120.0
MAX_REFERENCE_BYTES = 50 * 1024**2


class VoiceError(RuntimeError):
    pass


@dataclass(frozen=True)
class SynthesisRequest:
    """What the host runner receives — resolved paths stay host-side."""
    engine: EngineKind
    blocks: tuple
    language: str
    speed: float
    output_path: Path
    model_dir: Path | None
    voice_id: str | None = None            # Kokoro predefined voice
    reference_path: Path | None = None     # Pocket only, consent-checked


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024**2), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bundled_weight_files():
    """Weight-like files inside this package. Must always be empty."""
    return sorted(p for p in _PACKAGE_DIR.rglob("*")
                  if p.is_file() and p.suffix.lower() in _WEIGHT_SUFFIXES)


class VoiceEngine:
    def __init__(self, assets_root, jobs_root, registry, *,
                 model_dirs=None, runner=None, now=None,
                 consent_trust=None):
        """``registry``: asset_id -> path relative to assets_root.
        ``model_dirs``: {EngineKind: external dir with user-obtained
        weights}. ``runner``: callable(SynthesisRequest) -> None,
        must write a WAV to request.output_path. ``now``: callable
        returning an aware datetime (tests / clock injection).
        ``consent_trust``: ConsentTrust with the trusted consent
        signers/revocations; without it Pocket cloning is refused
        (fail-closed, legacy v1 never authorizes)."""
        self.assets_root = Path(assets_root).resolve()
        self.jobs_root = Path(jobs_root).resolve()
        self.registry = dict(registry)
        self.model_dirs = {kind: Path(p).resolve()
                           for kind, p in (model_dirs or {}).items()}
        self.runner = runner
        self.consent_trust = consent_trust
        self._now = now or (lambda: datetime.now(timezone.utc))
        stray = bundled_weight_files()
        if stray:  # defence in depth: weights must never ship here
            raise VoiceError("bundled model weights detected in package")

    # -- confinement ----------------------------------------------------
    def _resolve_reference(self, asset_id):
        if asset_id not in self.registry:
            raise VoiceError("unknown reference asset_id")
        path = (self.assets_root / self.registry[asset_id]).resolve()
        if not path.is_relative_to(self.assets_root):
            raise VoiceError("reference asset escapes assets_root")
        if not path.is_file() or path.suffix.lower() != ".wav":
            raise VoiceError("reference asset must be an existing .wav file")
        if path.stat().st_size > MAX_REFERENCE_BYTES:
            raise VoiceError("reference asset too large")
        try:
            with wave.open(str(path), "rb") as wav:
                duration = wav.getnframes() / wav.getframerate()
        except (wave.Error, EOFError, ZeroDivisionError):
            raise VoiceError("reference asset is not a readable WAV")
        if not MIN_REFERENCE_S <= duration <= MAX_REFERENCE_S:
            raise VoiceError(
                f"reference recording must be {MIN_REFERENCE_S:.0f}-"
                f"{MAX_REFERENCE_S:.0f}s")
        return path

    def _model_dir(self, kind):
        spec = MODEL_SPECS[kind]
        model_dir = self.model_dirs.get(kind)
        if model_dir is None:
            raise VoiceError(
                f"{kind.value} weights not configured: YourCut bundles "
                "and downloads no weights; supply an external model dir")
        if model_dir.is_relative_to(_PACKAGE_DIR):
            raise VoiceError("model dir must be outside the YourCut package")
        if not model_dir.is_dir():
            raise VoiceError("model dir does not exist")
        for name in spec.expected_files:
            if not (model_dir / name).is_file():
                raise VoiceError(f"missing user-obtained weight file: {name}")
        return model_dir

    # -- validation shared by plan() and run() --------------------------
    def _validate(self, job, consent_document):
        """Returns (consent_record|None, reference_path|None, sha|None)."""
        if not isinstance(job, VoiceJob):
            raise VoiceError("job must be a VoiceJob")
        if job.engine is EngineKind.KOKORO:
            if consent_document is not None:
                raise VoiceError(
                    "kokoro predefined voices take no consent document; "
                    "cloning is pocket-only")
            voice = get_kokoro_voice(job.voice_id)
            if voice.language != job.language.split("-")[0]:
                raise VoiceError(
                    "kokoro voice language does not match job language")
            return None, None, None
        # Pocket: signed consent first, before anything synthesis-adjacent.
        record = parse_consent(consent_document,
                               trust=self.consent_trust)
        reference = self._resolve_reference(job.reference_asset_id)
        reference_sha = _sha256_file(reference)
        trust = self.consent_trust
        authorize(record,
                  voice_profile_id=job.voice_profile_id,
                  reference_sha256=reference_sha,
                  purpose=job.purpose, language=job.language,
                  commercial_use=job.commercial_use, now=self._now(),
                  revoked_consent_ids=(trust.revoked_consent_ids
                                       if trust else ()),
                  revoked_key_ids=(trust.revoked_key_ids
                                   if trust else ()))
        return record, reference, reference_sha

    def plan(self, job, consent_document=None):
        """Validate everything (incl. consent) without synthesizing."""
        record, _reference, reference_sha = self._validate(
            job, consent_document)
        return VoicePlan(
            engine=job.engine, voice_id=job.voice_id,
            voice_profile_id=job.voice_profile_id, language=job.language,
            character_count=job.character_count,
            block_count=len(job.blocks),
            consent_id=record.consent_id if record else None,
            reference_sha256=reference_sha, weights_bundled=False)

    # -- execution --------------------------------------------------------
    def run(self, job, consent_document=None):
        record, reference, _sha = self._validate(job, consent_document)
        model_dir = self._model_dir(job.engine)
        if self.runner is None:
            raise VoiceError(
                "no synthesis runner configured (host must inject the "
                "kokoro/pocket process); nothing was generated")
        job_dir = self.jobs_root / uuid.uuid4().hex
        job_dir.mkdir(parents=True)
        started = time.monotonic()
        try:
            output = job_dir / f"{job.output_name}.wav"
            self.runner(SynthesisRequest(
                engine=job.engine, blocks=tuple(job.blocks),
                language=job.language, speed=job.speed,
                output_path=output, model_dir=model_dir,
                voice_id=job.voice_id, reference_path=reference))
            if not output.is_file() or output.stat().st_size == 0:
                raise VoiceError("runner produced no audio")
            if output.stat().st_size > MAX_OUTPUT_BYTES:
                raise VoiceError("runner output exceeds size limit")
            try:
                with wave.open(str(output), "rb") as wav:
                    duration = wav.getnframes() / wav.getframerate()
                    sample_rate = wav.getframerate()
            except (wave.Error, EOFError, ZeroDivisionError):
                raise VoiceError("runner output is not a readable WAV")
            if not math.isfinite(duration) or duration <= 0 \
                    or duration > MAX_OUTPUT_DURATION_S:
                raise VoiceError("runner output duration out of bounds")
            if not 8_000 <= sample_rate <= 192_000:
                raise VoiceError("runner output sample rate absurd")
            return VoiceResult(
                output_path=str(output), engine=job.engine,
                voice_id=job.voice_id,
                voice_profile_id=job.voice_profile_id,
                consent_id=record.consent_id if record else None,
                language=job.language,
                character_count=job.character_count,
                block_count=len(job.blocks), duration_s=round(duration, 3),
                sample_rate=sample_rate,
                size_bytes=output.stat().st_size,
                output_sha256=_sha256_file(output),
                duration_ms=int((time.monotonic() - started) * 1000),
                unverified=["loudness not measured here: -16 LUFS "
                            "target belongs to the mixing/QA stage",
                            "synthesis quality not listened to"])
        except BaseException:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
