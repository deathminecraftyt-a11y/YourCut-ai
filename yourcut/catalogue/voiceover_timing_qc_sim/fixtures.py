"""Fixtures déterministes du prototype QC timing voix off (déclaratif)."""
from __future__ import annotations


def clean_voiceover() -> dict:
    """Voix off régulière : 150 mots/min, pauses saines, plans alignés."""
    return {
        "duration_ms": 20_000,
        "declared_wpm": 150,
        "shots": [
            {"shot_id": "plan-1", "start_ms": 0, "end_ms": 10_000},
            {"shot_id": "plan-2", "start_ms": 10_000, "end_ms": 20_000},
        ],
        "segments": [
            {"segment_id": "seg-1", "start_ms": 500, "end_ms": 4500,
             "word_count": 10, "shot_id": "plan-1"},
            {"segment_id": "seg-2", "start_ms": 5000, "end_ms": 9000,
             "text": "dix mots exactement dans ce segment de voix off test",
             "shot_id": "plan-1"},
            {"segment_id": "seg-3", "start_ms": 10_500, "end_ms": 14_500,
             "word_count": 10, "shot_id": "plan-2"},
            {"segment_id": "seg-4", "start_ms": 15_000, "end_ms": 19_000,
             "word_count": 10, "shot_id": "plan-2"},
        ],
    }


def broken_voiceover() -> dict:
    """Une violation par famille : débit, pause, plan, couverture, déclaré."""
    return {
        "duration_ms": 30_000,
        "declared_wpm": 150,
        "thresholds": {"min_coverage_permille": 800},
        "shots": [
            {"shot_id": "plan-1", "start_ms": 0, "end_ms": 10_000},
        ],
        "segments": [
            # 30 mots en 4 s = 450 mots/min : trop rapide, déborde du plan.
            {"segment_id": "seg-rapide", "start_ms": 8000, "end_ms": 12_000,
             "word_count": 30, "shot_id": "plan-1"},
            # Pause de 8 s, puis 2 mots en 4 s = 30 mots/min : trop lent.
            {"segment_id": "seg-lent", "start_ms": 20_000, "end_ms": 24_000,
             "word_count": 2},
        ],
    }
