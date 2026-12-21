"""Fixtures déterministes du contrat simulé (aucun média réel).

Scénario : un asset de 60 s, 3 scènes, 3 silences, 5 sous-titres.
Avec le brief fixture (cible 45 s ± 3 s) : les silences retirent
6 600 ms, puis le segment le moins important est raccourci de
8 400 ms pour tomber exactement sur 45 000 ms. Un sous-titre enjambe
un silence (découpé en deux), un autre tombe dans la partie
raccourcie (hors plan, avertissement).
"""

from __future__ import annotations

import hashlib

from .contract import (
    AnalysisBundle,
    Asset,
    AutoEditPlan,
    Brief,
    Caption,
    PreviewBinding,
    Scene,
    Silence,
)


def fixture_bundle() -> AnalysisBundle:
    return AnalysisBundle(
        assets=(
            Asset(
                asset_id="asset_demo_001",
                duration_ms=60_000,
                licence="propriete-utilisateur",
            ),
        ),
        scenes=(
            Scene("scene_001", "asset_demo_001", 0, 20_000, 900),
            Scene("scene_002", "asset_demo_001", 20_000, 40_000, 500),
            Scene("scene_003", "asset_demo_001", 40_000, 60_000, 800),
        ),
        silences=(
            Silence("asset_demo_001", 5_000, 7_000),
            Silence("asset_demo_001", 25_000, 29_000),
            Silence("asset_demo_001", 50_000, 51_500),
        ),
        captions=(
            Caption("cap_001", "asset_demo_001", 1_000, 4_000,
                    "Bonjour, on commence le montage."),
            Caption("cap_002", "asset_demo_001", 4_500, 8_000,
                    "On retire les silences."),
            Caption("cap_003", "asset_demo_001", 32_000, 35_000,
                    "Ce passage sera raccourci."),
            Caption("cap_004", "asset_demo_001", 41_000, 44_000,
                    "On garde l'essentiel."),
            Caption("cap_005", "asset_demo_001", 52_000, 55_000,
                    "Et on termine proprement."),
        ),
    )


def fixture_brief() -> Brief:
    return Brief(target_duration_ms=45_000, tolerance_ms=3_000)


def _pv_ref(seed: str) -> str:
    return "pv_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()


def fixture_preview(
    plan: AutoEditPlan, *, created_at_s: int = 1_000, ttl_s: int = 600
) -> PreviewBinding:
    """Aperçu simulé lié au plan (références de graines synthétiques)."""
    return PreviewBinding(
        preview_id="preview_demo_001",
        plan_hash=plan.plan_hash,
        before_ref=_pv_ref("auto-edit-plan-sim/avant"),
        after_ref=_pv_ref("auto-edit-plan-sim/apres"),
        created_at_s=created_at_s,
        expires_at_s=created_at_s + ttl_s,
    )
