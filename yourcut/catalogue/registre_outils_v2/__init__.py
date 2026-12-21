"""Prototype registre outils v2 — invariants de statuts, alias unique,
expiration propose_hors_v2, fail-closed. Aucun enregistrement MCP.
Doc : ``docs/catalogue/registre-outils-v2.md``."""
from yourcut.catalogue.registre_outils_v2.validation_v2 import (
    B_REJECTED_NAMES, B_VALIDATED_NAMES, MAX_PROPOSE_HORIZON_DAYS,
    PALIERS, REQUIRED_DISCRIMINANTS_V2, SCENARIO_CEILINGS, STATUSES,
    STATUS_INVARIANTS, CallV2Result, ReferenceV2Result, RegistryV2Result,
    mcp_exposed_names, validate_b_names, validate_call_v2,
    validate_reference_v2, validate_registry_v2,
)

__all__ = [
    "B_REJECTED_NAMES", "B_VALIDATED_NAMES", "MAX_PROPOSE_HORIZON_DAYS",
    "PALIERS", "REQUIRED_DISCRIMINANTS_V2", "SCENARIO_CEILINGS",
    "STATUSES", "STATUS_INVARIANTS", "CallV2Result", "ReferenceV2Result",
    "RegistryV2Result", "mcp_exposed_names", "validate_b_names",
    "validate_call_v2", "validate_reference_v2", "validate_registry_v2",
]
