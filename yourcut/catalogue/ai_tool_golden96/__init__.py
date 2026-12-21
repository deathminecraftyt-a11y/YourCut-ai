"""Prototype golden 96 ``ai_tool_calls`` (dry-run, lecture seule).

Golden nominatif des 96 ``ai_tool`` non canoniques du catalogue :
id, ``ai_tool_raw`` verbatim, appels structurés proposés (schéma
F3+G3), ``required_params``/``free_params``, notes, empreintes du
corpus. Aucun JSON source modifié, aucun outil MCP enregistré,
étape 2 (registre) non appliquée.
"""
from yourcut.catalogue.ai_tool_golden96.golden import (
    ALIAS_INCOMPLET, ALIAS_INCOMPLET_IDS, CALL_FIELDS, CANONICAL_RE,
    CATEGORIES, EXPECTED_HASH_96, EXPECTED_HASH_1320, GOLDEN_PATH,
    INTERPRETED_IDS, SPEC, build_golden, corpus_hash, read_corpus,
    validate_golden,
)

__all__ = [
    "ALIAS_INCOMPLET", "ALIAS_INCOMPLET_IDS", "CALL_FIELDS",
    "CANONICAL_RE", "CATEGORIES", "EXPECTED_HASH_96",
    "EXPECTED_HASH_1320", "GOLDEN_PATH", "INTERPRETED_IDS", "SPEC",
    "build_golden", "corpus_hash", "read_corpus", "validate_golden",
]
