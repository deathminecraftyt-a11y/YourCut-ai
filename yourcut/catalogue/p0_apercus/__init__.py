"""P0 aperçus avant/après + jobs persistants — contrat en logique pure.

Voir ``docs/catalogue/p0-apercus-jobs.md``. Aucun branchement MCP ici :
zone exclusive de l'audit P0, intégration à décider par le coordinateur.
"""

from .jobs import JOB_KINDS_SENSITIVE, MAX_ATTEMPTS, JobError, JobRecord, JobStore
from .previews import (
    MAX_PREVIEW_BYTES,
    ApprovalReceipt,
    PreviewAsset,
    PreviewError,
    PreviewPair,
    approve_pair,
    asset_id_for,
    build_pair,
    image_content_block,
    verify_asset_bytes,
)

__all__ = [
    "JOB_KINDS_SENSITIVE",
    "MAX_ATTEMPTS",
    "MAX_PREVIEW_BYTES",
    "ApprovalReceipt",
    "JobError",
    "JobRecord",
    "JobStore",
    "PreviewAsset",
    "PreviewError",
    "PreviewPair",
    "approve_pair",
    "asset_id_for",
    "build_pair",
    "image_content_block",
    "verify_asset_bytes",
]
