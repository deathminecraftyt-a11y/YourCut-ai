"""Fixtures déterministes du prototype floutage vie privée.

Aucune vraie personne, aucune vraie plaque : boîtes déclarées fictives.
"""
from __future__ import annotations

import dataclasses
from datetime import date

from .contract import (
    Box, Consent, Effect, Keyframe, Plan, Region, make_preview_receipt,
)


def _face():
    return Region(
        region_id="visage-1", kind="face", start_frame=0, end_frame=90,
        keyframes=(
            Keyframe(0, Box(0.40, 0.30, 0.12, 0.16)),
            Keyframe(30, Box(0.43, 0.30, 0.12, 0.16)),
            Keyframe(60, Box(0.46, 0.31, 0.12, 0.16)),
            Keyframe(90, Box(0.48, 0.31, 0.12, 0.16)),
        ),
        source="manual_declaration", provenance="déclaration manuelle démo")


def _plate():
    return Region(
        region_id="plaque-1", kind="license_plate", start_frame=30,
        end_frame=120,
        keyframes=(
            Keyframe(30, Box(0.60, 0.70, 0.18, 0.06)),
            Keyframe(60, Box(0.59, 0.70, 0.18, 0.06)),
            Keyframe(90, Box(0.57, 0.71, 0.18, 0.06)),
            Keyframe(120, Box(0.56, 0.71, 0.18, 0.06)),
        ),
        source="declared_external",
        provenance="boîtes fournies par l'utilisateur (démo, non vérifiées)")


def valid_plan():
    """Plan complet : consentement, attestation, aperçu couvrant."""
    plan = Plan(
        clip_id="clip-demo", clip_frames=150, fps=30.0,
        regions=(_face(), _plate()),
        effect=Effect(kind="pixelate", strength=0.8, margin_ratio=0.2),
        completeness_attested=True, evaluation_date=date(2026, 12, 21),
        consent=Consent(granted_by_role="rights_holder",
                        scopes=("privacy_blur",),
                        valid_until=date(2027, 6, 1)))
    receipt = make_preview_receipt(
        plan, reviewer="relecteur-demo",
        previewed_frames=(0, 30, 60, 90, 120),
        all_regions_confirmed=True)
    return dataclasses.replace(plan, preview=receipt)


def broken_plan():
    """Une violation par famille : doit être refusé, jamais partiel."""
    plan = Plan(
        clip_id="clip-casse", clip_frames=150, fps=30.0,
        regions=(Region(
            region_id="visage-x", kind="face", start_frame=0, end_frame=149,
            keyframes=(Keyframe(10, Box(0.40, 0.30, 0.12, 0.16)),
                       Keyframe(140, Box(0.42, 0.30, 0.12, 0.16))),
            source="manual_declaration", provenance="",
            subject_minor_declared=True),),
        effect=Effect(kind="blur", strength=0.3, margin_ratio=0.02),
        completeness_attested=False, evaluation_date=date(2026, 12, 21),
        consent=Consent(granted_by_role="self", scopes=("export",),
                        valid_until=date(2026, 1, 1), revoked=True))
    return plan  # aperçu absent volontairement
