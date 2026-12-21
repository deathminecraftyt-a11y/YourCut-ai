"""Prototype v2 de mapping pur des champs ``ai_tool`` composites.

Successeur de ``ai_tool_mapping`` : pertes/inventions silencieuses
codées, note en ordre d'apparition (spans), mentions structurées,
JSON strict. Aucun JSON réel lu/modifié, aucun outil MCP enregistré.
Contrat complet : ``docs/catalogue/ai-tool-mapping-v2.md``.
"""
from yourcut.catalogue.ai_tool_mapping_v2.fixtures_categories import FIXTURES
from yourcut.catalogue.ai_tool_mapping_v2.mapping import (
    ALL_CODES, EMPTY, EMPTY_PARENTHESES, ERROR_CODES, GLUED_SUFFIX,
    MENTIONED_SLASH_EXPANDED, MENTIONED_TOOL_NOT_PROMOTED,
    MENTIONED_TOOL_TRUNCATED, NON_FLAT_NAME, NOT_A_STRING, NO_TOOL_FOUND,
    ORIGIN_NO_TOOL_SEGMENT, ORIGIN_PARENTHESIZED, ORIGIN_TAIL,
    ORPHAN_PARAM, PARAM_CONFLICT, PREFIX, SLASH_SUFFIX_EXPANDED,
    UNBALANCED_PARENTHESES, UNBALANCED_QUOTE,
    AiToolMapping, MappingIssue, MentionedRef, ToolRef,
    map_ai_tool, map_many,
)

__all__ = [
    "FIXTURES", "PREFIX", "AiToolMapping", "MappingIssue", "MentionedRef",
    "ToolRef", "map_ai_tool", "map_many",
    "ALL_CODES", "ERROR_CODES",
    "NOT_A_STRING", "EMPTY", "NO_TOOL_FOUND", "GLUED_SUFFIX",
    "NON_FLAT_NAME", "SLASH_SUFFIX_EXPANDED", "ORPHAN_PARAM",
    "PARAM_CONFLICT", "MENTIONED_TOOL_NOT_PROMOTED",
    "MENTIONED_TOOL_TRUNCATED", "MENTIONED_SLASH_EXPANDED",
    "UNBALANCED_PARENTHESES", "EMPTY_PARENTHESES", "UNBALANCED_QUOTE",
    "ORIGIN_PARENTHESIZED", "ORIGIN_TAIL", "ORIGIN_NO_TOOL_SEGMENT",
]
