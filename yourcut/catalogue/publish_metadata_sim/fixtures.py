"""Fixtures déterministes du prototype métadonnées publication SEO."""
from __future__ import annotations

from .contract import Chapter, PublishMetadataProposal


def valid_proposal() -> PublishMetadataProposal:
    """Proposition conforme : titre/description/hashtags/chapitres
    bornés, divulgation IA présente, droits déclarés."""
    return PublishMetadataProposal(
        proposal_id="meta-valide-001",
        title="Koba danse avec un invité surprise",
        description=(
            "Nouvelle danse de Koba avec un invité surprise, filmée "
            "en studio. Contenu IA : la chorégraphie a été générée "
            "par IA puis relue avant publication manuelle.\n"
            "Chapitres ci-dessous pour retrouver chaque moment."
        ),
        video_duration_seconds=180.0,
        hashtags=("KobaDanse", "danse", "shorts"),
        chapters=(
            Chapter(0.0, "Introduction"),
            Chapter(30.0, "La danse commence"),
            Chapter(95.0, "Le final"),
        ),
        platform="youtube_shorts",
        language="fr",
        rights_declared=True,
        contains_ai_generated_content=True,
        ai_disclosure_declared=True,
    )


def broken_proposal() -> PublishMetadataProposal:
    """Proposition volontairement cassée : spam, fail-closed, bornes."""
    return PublishMetadataProposal(
        proposal_id="meta-cassee-001",
        title="DANSE DANSE DANSE CHOQUANT !!!!",
        description=(
            "danse danse danse danse danse danse danse danse\n"
            "danse danse danse danse danse danse danse danse"
        ),
        video_duration_seconds=120.0,
        hashtags=("danse", "#Danse", "danse!"),
        chapters=(
            Chapter(5.0, "Début"),
            Chapter(8.0, "Début"),
        ),
        platform="plateforme-inconnue",
        language="xx",
        rights_declared=False,
        contains_ai_generated_content=True,
        ai_disclosure_declared=False,
        misleading_declared=True,
        request_auto_publish=True,
    )
