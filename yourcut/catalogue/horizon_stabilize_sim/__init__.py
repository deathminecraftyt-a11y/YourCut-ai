"""Prototype pur « contrat stabilisation horizon IA » : angle borné
jamais clampé en silence, crop sûr centré sans coins noirs à taille
constante, horizon perdu sous politique obligatoire, aperçu avant/après
obligatoire, refus fail-closed. Aucun rendu réel branché."""
from .contract import (  # noqa: F401
    DEADBAND_DEG, DEFAULT_MAX_ANGLE_DEG, HARD_MAX_ANGLE_DEG,
    PLAN_SCHEMA, RESIDUAL_TOLERANCE_DEG, SCHEMA, ContractError,
    HorizonJobSim, build_preview, plan_stabilize, safe_crop_scale,
    safe_crop_size, validate_plan, validate_request,
)
