"""Prototype pur « contrat reframe vertical IA » : crop 9:16 borné zone
sûre captions, keyframes monotones à vitesse bornée, aperçu avant/après
obligatoire, refus crop hors image/NaN/sujet perdu sans politique,
jamais de letterbox silencieux. Aucun rendu réel branché."""
from .contract import (  # noqa: F401
    CAPTION_BAND_BOTTOM_PX, CAPTION_BAND_TOP_PX, SAFE_SIDE_PX, SAFE_TOP_PX,
    SCHEMA, TARGET_H, TARGET_W, ContractError, ReframeJobSim,
    build_preview, crop_size, plan_reframe, validate_plan, validate_request,
)
