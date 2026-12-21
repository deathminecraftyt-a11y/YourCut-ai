"""P1 IA média — traduction captions, B-roll, fond IA, upscale.

Contrat en logique pure des moteurs séparés et de leurs licences.
Voir ``docs/catalogue/p1-ia-media.md``. Aucun branchement MCP ici :
zone exclusive P1, intégration à décider par le coordinateur.
"""

from .contract import (
    DISTRIBUTION_MODES,
    ENGINE_REGISTRY,
    JOB_KINDS,
    LICENCE_CLASSES,
    EngineSpec,
    IaMediaError,
    build_job,
    plan_broll,
    plan_caption_translation,
    plan_fond_ia,
    plan_upscale,
    validate_engine,
    validate_translated_captions,
)

__all__ = [
    "DISTRIBUTION_MODES",
    "ENGINE_REGISTRY",
    "JOB_KINDS",
    "LICENCE_CLASSES",
    "EngineSpec",
    "IaMediaError",
    "build_job",
    "plan_broll",
    "plan_caption_translation",
    "plan_fond_ia",
    "plan_upscale",
    "validate_engine",
    "validate_translated_captions",
]
