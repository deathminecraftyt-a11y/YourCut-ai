"""Prototype de mapping pur des champs ``ai_tool`` composites.

Décompose ``ai_tool`` en canonique + liste d'outils + paramètres + note,
``raw`` préservé. Aucun JSON réel lu/modifié, aucun outil MCP enregistré.
"""
from yourcut.catalogue.ai_tool_mapping.fixtures_categories import FIXTURES
from yourcut.catalogue.ai_tool_mapping.mapping import (
    PREFIX, AiToolMapping, MappingIssue, ToolRef, map_ai_tool, map_many,
)

__all__ = [
    "FIXTURES", "PREFIX", "AiToolMapping", "MappingIssue", "ToolRef",
    "map_ai_tool", "map_many",
]
