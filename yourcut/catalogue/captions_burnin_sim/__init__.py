"""Prototype pur « contrat captions burn-in » : segments mot à mot
validés, zone sûre Shorts 1080×1920, style Quantum à contraste mesuré,
SRT/ASS aller-retour sans perte, job burn-in idempotent à aperçu
obligatoire, langue/RTL signalés. Aucun rendu réel branché."""
from .contract import (  # noqa: F401
    DEFAULT_STYLE, SCHEMA, ContractError, direction_for, estimate_ink_px,
    layout_cue, measured_contrast, require_valid_style, require_valid_track,
    validate_style, validate_track,
)
from .formats import export_ass, export_srt, parse_ass, parse_srt  # noqa: F401
from .jobs import BurnInSim, payload_hash  # noqa: F401
