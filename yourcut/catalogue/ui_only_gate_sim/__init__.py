"""Prototype garde ``ui_only`` collab/marketplace, simulé (non câblé).

Voir ``docs/catalogue/ui-only-gate-sim.md``. Aucun outil enregistré,
aucun ``tools/list`` réel lu : validateur pur fail-closed.
"""
from .gate import (
    MARKETPLACE_READ_TOOLS, MARKETPLACE_WRITE_TOOLS, Decision, GateRefusal,
    GateRequest, GateState, authorize, bare_name, family_of, tool_visibility,
    validate_tools_list, visible_tools,
)

__all__ = [
    "MARKETPLACE_READ_TOOLS", "MARKETPLACE_WRITE_TOOLS", "Decision",
    "GateRefusal", "GateRequest", "GateState", "authorize", "bare_name",
    "family_of", "tool_visibility", "validate_tools_list", "visible_tools",
]
