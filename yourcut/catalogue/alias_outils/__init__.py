"""Prototype de la table d'alias des outils ``yourcut.*`` (plan §7).

Logique pure de résolution ancien nom -> outil canonique + arguments
imposés ; alias jamais exposé au MCP, jamais d'outil nouveau.
Aucun outil n'est enregistré dans le MCP par ce paquet.
"""
from yourcut.catalogue.alias_outils.fixtures_p0 import (
    ALIAS_CASES_P0, ALIAS_ENTRIES_P0, CANONICAL_FIXTURE_TOOLS,
    build_fixture_table,
)
from yourcut.catalogue.alias_outils.resolution import (
    AliasEntry, AliasIssue, AliasTable, ExposureResult, ResolutionResult,
    build_alias_table, mcp_tool_names, normalize_alias_name, resolve_alias,
    validate_mcp_exposure,
)

__all__ = [
    "ALIAS_CASES_P0", "ALIAS_ENTRIES_P0", "CANONICAL_FIXTURE_TOOLS",
    "AliasEntry", "AliasIssue", "AliasTable", "ExposureResult",
    "ResolutionResult", "build_alias_table", "build_fixture_table",
    "mcp_tool_names", "normalize_alias_name", "resolve_alias",
    "validate_mcp_exposure",
]
