"""Fixture déterministe du prototype « résumé vidéo IA » (données fictives)."""

from __future__ import annotations

from .contract import Segment, SummaryRequest, TranscriptInput

__all__ = ["fixture_transcript", "fixture_request", "EXPECTED_POINT_IDS"]


def fixture_transcript() -> TranscriptInput:
    """60 s fictives, 5 segments fr-BE, importances déclarées variées."""
    return TranscriptInput(
        asset_id="asset_demo_001",
        duration_ms=60_000,
        language="fr-BE",
        segments=(
            Segment("seg_001", 0, 8_000,
                    "Bienvenue, aujourd'hui on monte une vidéo courte.", 400),
            Segment("seg_002", 8_000, 20_000,
                    "On commence par retirer les silences et les hésitations.", 900),
            Segment("seg_003", 20_000, 32_000,
                    "Ensuite on ajoute des sous-titres lisibles sur mobile.", 700),
            Segment("seg_004", 32_000, 45_000,
                    "Petit aparté sur le choix de la musique libre de droits.", 200),
            Segment("seg_005", 45_000, 60_000,
                    "On exporte en vertical et on vérifie le rendu final.", 850),
        ),
    )


def fixture_request() -> SummaryRequest:
    return SummaryRequest(max_points=3, max_total_chars=1_200, style="points")


# Sélection extractive attendue : importances 900, 850, 700,
# réordonnées chronologiquement.
EXPECTED_POINT_IDS = ("seg_002", "seg_003", "seg_005")
