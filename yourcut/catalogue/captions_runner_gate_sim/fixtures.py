"""Plans d'exemple pour le gate runner captions+voix (déclarations fictives)."""
from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone

from .gate import (
    BurnIn, Consent, JobPlan, Preview, Segment, Transcription, Voice,
    plan_fingerprint,
)

NOW = datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc)


def _segments() -> tuple[Segment, ...]:
    return (
        Segment(0, 1200, "Bonjour tout le monde", speaker="narrateur"),
        Segment(1200, 2600, "Aujourd'hui on teste", speaker="narrateur"),
        Segment(2600, 4000, "les sous-titres gravés", speaker="narrateur"),
    )


def valid_plan() -> JobPlan:
    """Plan conforme aux quatre verrous (aperçu approuvé, empreinte à jour)."""
    plan = JobPlan(
        job_id="job-demo-1",
        duration_ms=4000,
        transcription=Transcription(
            source="asr_declared", language="fr-BE", segments=_segments(),
            human_reviewed=True, engine_declared="moteur-asr-declare 1.0",
        ),
        burn_in=BurnIn(
            frame_width=1080, frame_height=1920,
            box_left=0.16, box_right=0.84, box_top=0.60, box_bottom=0.72,
            font_px=61.0, declared_contrast=5.71,
        ),
        voice=Voice(
            mode="cloned", disclosure_declared=True, commercial_use=True,
            consent=Consent(
                subject_id="voix-nlox", scopes=frozenset(
                    {"voice_clone", "voice_clone_commercial"}),
                proof_ref="consentement-2026-001",
                granted_at=NOW - timedelta(days=30),
                expires_at=NOW + timedelta(days=335),
            ),
        ),
    )
    preview = Preview(
        plan_fingerprint=plan_fingerprint(plan),
        generated_at=NOW - timedelta(hours=1),
        approved_at=NOW - timedelta(minutes=30),
        approved_by="nlox",
        covers_full_duration=True,
    )
    return dataclasses.replace(plan, preview=preview)


def broken_plan() -> JobPlan:
    """Plan cumulant une violation par verrou (démo du refus)."""
    plan = valid_plan()
    return dataclasses.replace(
        plan,
        transcription=dataclasses.replace(
            plan.transcription, human_reviewed=False, engine_declared=None),
        burn_in=dataclasses.replace(plan.burn_in, box_bottom=0.92),
        voice=dataclasses.replace(
            plan.voice, disclosure_declared=False, consent=None),
        preview=None,
    )
