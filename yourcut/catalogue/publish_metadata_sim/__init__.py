"""Prototype contrat métadonnées publication SEO IA simulé.

Voir ``docs/catalogue/publish-metadata-sim.md``. Titre, description,
hashtags et chapitres bornés, anti-spam, préparation seulement sans
publication, refus fail-closed. Aucun code produit n'importe ce
package ; le MCP reste la dernière étape.
"""
from .contract import (
    Chapter, Finding, HumanReviewApproval, PreparedMetadata,
    PublishMetadataProposal, PublishMetadataReport, confirm_human_review,
    evaluate, format_timestamp, prepare,
)
from .fixtures import broken_proposal, valid_proposal

__all__ = [
    "Chapter", "Finding", "HumanReviewApproval", "PreparedMetadata",
    "PublishMetadataProposal", "PublishMetadataReport",
    "broken_proposal", "confirm_human_review", "evaluate",
    "format_timestamp", "prepare", "valid_proposal",
]
