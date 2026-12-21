"""Prototype pur « contrat sous-titres traduction IA » : segments
monotones, langue cible fermée, gate licence modèle, aperçu hashé
obligatoire, refus fail-closed. Aucun modèle réel branché."""
from .contract import (  # noqa: F401
    ALLOWED_LICENCES, LANGUAGES, PREVIEW_SCHEMA, RTL_LANGUAGES, SCHEMA,
    apply_preview, build_preview, validate_request,
)
