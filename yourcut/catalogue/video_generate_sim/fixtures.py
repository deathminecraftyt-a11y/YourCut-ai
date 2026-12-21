"""Fixtures de test uniquement (modèle fictif ``sim-*``, example.invalid).

Aucun modèle réel, aucune licence réelle affirmée, aucun média.
"""
from __future__ import annotations

import dataclasses
from datetime import date

from .contract import (
    Disclosure, GenerationSpec, ModelLicence, RiskDeclaration, SourceMedia,
    VideoGenerateRequest, make_preview_receipt,
)

TODAY = date(2026, 12, 21)


def _model(**over):
    base = dict(
        model_id="sim-video", model_version="2.0.1", distribution="local",
        licence_id="Apache-2.0", verified=True,
        source_url="https://example.invalid/sim-video/licence",
        verified_on=date(2026, 12, 1), weights_sha256="b" * 64,
        supported_modes=("text_to_video", "image_to_video",
                         "video_to_video", "complementary", "extend"),
        max_duration_seconds=30.0, max_width=3840, max_height=2160,
        commercial_video_use="allowed", attribution_required=False,
        restrictions=(), estimated_cost_units=10, cost_cap_units=100)
    base.update(over)
    return ModelLicence(**base)


def _risks(**over):
    base = dict(contains_real_person_likeness=False, contains_minor=False,
                contains_brand_or_logo=False,
                contains_copyrighted_character=False,
                contains_personal_data=False, prompt_rights_attested=True,
                likeness_consent_obtained=False)
    base.update(over)
    return RiskDeclaration(**base)


def _disclosure(**over):
    base = dict(label_text="Vidéo générée par IA", placement="both",
                shown_whole_clip=True, metadata_flag=True,
                platform_disclosure=True, attribution_will_be_shown=False)
    base.update(over)
    return Disclosure(**base)


def valid_request(mode="text_to_video") -> VideoGenerateRequest:
    """Demande complète pour chacun des cinq modes."""
    spec_kw = dict(mode=mode,
                   prompt="Plan large d'une forêt brumeuse au lever du "
                          "soleil, caméra lente, aucun personnage",
                   negative_prompt="texte, logo, visage",
                   duration_seconds=5.0, width=1920, height=1080, fps=25,
                   variants=2, seed=42)
    source = None
    if mode == "image_to_video":
        source = SourceMedia(kind="image", sha256="c" * 64, width=1920,
                             height=1080, rights_attested=True,
                             ai_generated=False)
    elif mode in ("video_to_video", "complementary", "extend"):
        source = SourceMedia(kind="video", sha256="d" * 64, width=1920,
                             height=1080, duration_seconds=60.0,
                             rights_attested=True, ai_generated=False)
    if mode == "video_to_video":
        spec_kw["strength"] = 0.6
    if mode == "complementary":
        spec_kw["insert_at_seconds"] = 30.0
    req = VideoGenerateRequest(
        spec=GenerationSpec(**spec_kw), source=source, risks=_risks(),
        model=_model(), disclosure=_disclosure(), monetized_intent=True)
    return dataclasses.replace(
        req, preview=make_preview_receipt(req, "relecteur", 5))


def broken_request() -> VideoGenerateRequest:
    """Tout inconnu/non sûr : refusé avec de nombreux codes."""
    return VideoGenerateRequest(
        spec=GenerationSpec(mode="image_to_video",
                            prompt="Une ville la nuit sous la pluie"),
        risks=RiskDeclaration(), model=ModelLicence(model_id="sim-video"),
        disclosure=Disclosure(), monetized_intent=True)
