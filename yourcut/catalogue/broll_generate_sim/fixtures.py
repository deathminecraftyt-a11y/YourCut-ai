"""Fixtures de test uniquement (modèle fictif ``sim-*``, example.invalid).

Aucun modèle réel, aucune licence réelle affirmée.
"""
from __future__ import annotations

import dataclasses
from datetime import date

from .contract import (
    BrollRequest, Disclosure, ModelLicence, PromptSpec, RiskDeclaration,
    make_preview_receipt,
)

TODAY = date(2026, 12, 21)


def valid_request() -> BrollRequest:
    req = BrollRequest(
        prompt=PromptSpec(
            prompt="Plan large d'une forêt brumeuse au lever du soleil, "
                   "caméra lente, aucun personnage",
            negative_prompt="texte, logo, visage",
            duration_seconds=5.0, aspect_ratio="16:9",
            resolution="1080p", fps=25, variants=2, seed=42),
        risks=RiskDeclaration(
            contains_real_person_likeness=False, contains_minor=False,
            contains_brand_or_logo=False,
            contains_copyrighted_character=False,
            contains_personal_data=False, prompt_rights_attested=True,
            likeness_consent_obtained=False),
        model=ModelLicence(
            model_id="sim-broll", model_version="1.2.3",
            distribution="local", licence_id="Apache-2.0", verified=True,
            source_url="https://example.invalid/sim-broll/licence",
            verified_on=date(2026, 12, 1),
            weights_sha256="a" * 64, commercial_video_use="allowed",
            attribution_required=False, restrictions=(),
            estimated_cost_units=10, cost_cap_units=100),
        disclosure=Disclosure(
            label_text="Vidéo générée par IA",
            placement="both", shown_whole_clip=True, metadata_flag=True,
            platform_disclosure=True, attribution_will_be_shown=False),
        monetized_intent=True)
    return dataclasses.replace(
        req, preview=make_preview_receipt(req, "relecteur", 5))


def broken_request() -> BrollRequest:
    """Tout inconnu/non sûr : doit être refusé avec de nombreux codes."""
    return BrollRequest(
        prompt=PromptSpec(prompt="Une ville la nuit sous la pluie"),
        risks=RiskDeclaration(),
        model=ModelLicence(model_id="sim-broll"),
        disclosure=Disclosure(),
        monetized_intent=True)
