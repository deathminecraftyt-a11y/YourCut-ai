"""Prototype du registre canonique des outils ``yourcut.*``.

Logique pure de validation des noms (plan : ``docs/catalogue/plan-registre-outils.md``,
prototype : ``docs/catalogue/registre-outils-prototype.md``).
Aucun outil n'est enregistré dans le MCP par ce paquet.
"""
from yourcut.catalogue.registre_outils.fixtures_p0 import P0_FIXTURES
from yourcut.catalogue.registre_outils.validation import (
    EXISTING_TOOLS, FROZEN_LEGACY, MAX_TOOLS, VERBS,
    Issue, RegistryResult, ValidationResult,
    fingerprint, jaro_winkler, normalize_name, split_verb,
    validate_ai_tool_reference, validate_call, validate_registry,
    validate_tool_name,
)

__all__ = [
    "P0_FIXTURES", "EXISTING_TOOLS", "FROZEN_LEGACY", "MAX_TOOLS", "VERBS",
    "Issue", "RegistryResult", "ValidationResult",
    "fingerprint", "jaro_winkler", "normalize_name", "split_verb",
    "validate_ai_tool_reference", "validate_call", "validate_registry",
    "validate_tool_name",
]
