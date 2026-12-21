"""Prototype pur « contrat mélange audio automation IA » (non branché).

Voir ``docs/catalogue/audio-automation-sim.md`` : points volume/pan
rationnels exacts et bornés, aperçu aux positions d'échantillon,
refus fail-closed, aucun traitement audio réel.
"""

from .contract import (
    AutomationError, AutomationLane, AutomationPoint, MixAutomationPlan,
    canonical_plan_json, parse_rational, plan_digest, validate_plan_dict,
)
from .preview import (
    AutomationPreview, SamplePreview, balance_gains, evaluate_lane,
    preview_samples, validate_preview_dict, verify_preview,
)

__all__ = [
    "AutomationError", "AutomationLane", "AutomationPoint",
    "AutomationPreview", "MixAutomationPlan", "SamplePreview",
    "balance_gains", "canonical_plan_json", "evaluate_lane", "parse_rational",
    "plan_digest", "preview_samples", "validate_plan_dict",
    "validate_preview_dict", "verify_preview",
]
