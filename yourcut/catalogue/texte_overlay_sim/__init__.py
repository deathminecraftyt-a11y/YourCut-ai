"""Prototype pur « contrat titre/texte overlay » : texte borné NFC
anti-injection, zone sûre, contraste mesuré, police à licence déclarée,
débordement refusé (jamais silencieux), aperçu obligatoire lié par
empreinte. Aucun rendu réel branché."""
from .contract import (  # noqa: F401
    ALLOWED_LICENCES, CONTRAST_MIN, FRAMES, KIND_LIMITS, SCHEMA,
    ContractError, estimate_line_ink_px, measured_contrast,
    require_valid_overlay, safe_zone, validate_overlay,
)
from .preview import OverlayPreviewSim, payload_hash  # noqa: F401
