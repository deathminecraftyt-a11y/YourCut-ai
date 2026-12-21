"""Fixtures déterministes : aucune horloge, aucun aléatoire, aucun média."""

from __future__ import annotations

import copy

from .contract import (
    MediaMeta,
    Mode,
    ModelPin,
    PreviewPlan,
    StabilisationRequest,
)

# Empreinte fictive mais bien formée (modèle simulé, aucun modèle réel visé).
FIXTURE_SHA256 = "a" * 64


def valid_model() -> ModelPin:
    return ModelPin(model_id="quantum-stabilise-denoise-sim", version="1.2.3",
                    sha256=FIXTURE_SHA256, licence_id="Apache-2.0",
                    separate_engine=False)


def valid_request() -> StabilisationRequest:
    return StabilisationRequest(
        asset_id="asset-video-001", mode=Mode.BOTH,
        stabilise_strength=0.6, denoise_strength=0.4,
        temporal_radius=2, preserve_detail=0.8,
        media=MediaMeta(duration_ms=10_000, width=1920, height=1080, fps=30.0),
        model=valid_model(),
        preview=PreviewPlan(before_after=True, sample_count=4,
                            sample_duration_ms=1000),
        max_cost_units=1_000_000,
    )


def valid_dict() -> dict:
    """Même demande, forme sérialisée (copie fraîche à chaque appel)."""
    return copy.deepcopy({
        "asset_id": "asset-video-001", "mode": "both",
        "stabilise_strength": 0.6, "denoise_strength": 0.4,
        "temporal_radius": 2, "preserve_detail": 0.8,
        "media": {"duration_ms": 10_000, "width": 1920, "height": 1080, "fps": 30.0},
        "model": {"model_id": "quantum-stabilise-denoise-sim", "version": "1.2.3",
                  "sha256": FIXTURE_SHA256, "licence_id": "Apache-2.0",
                  "separate_engine": False},
        "preview": {"before_after": True, "sample_count": 4,
                    "sample_duration_ms": 1000},
        "max_cost_units": 1_000_000,
    })
