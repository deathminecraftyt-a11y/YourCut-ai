"""P0 captions burn-in + voix : contrat job, consentement, zone sûre,
QA LUFS et plan runner IA — logique pure, aucun moteur touché."""
from .pipeline import (  # noqa: F401
    SCHEMA_JOB, JobError, ass_document, burn_in_argv, caption_layout,
    captions_qa, consent_gate, lufs_qa, publication_verdict,
    runner_plan, transition, validate_job,
)
