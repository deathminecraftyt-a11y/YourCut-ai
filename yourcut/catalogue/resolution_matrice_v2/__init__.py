"""Prototype de résolution ``ai_tool`` matrice v2 — registre à
invariants / alias unique / ``ui_only`` / refus, scénarios 70/72/82/85
rapportés non gelés. Logique pure, aucun branchement build_matrix/MCP,
aucune E/S. Doc : ``docs/catalogue/resolution-matrice-v2.md``."""
from yourcut.catalogue.resolution_matrice_v2.fixtures import (
    EXPECTED_COUNTERS_V2, FIXTURE_ALIASES_V2, FIXTURE_ROWS_V2,
    P0_ALIASES_V2, TODAY, build_fixture_entries, build_fixture_rapport_v2,
    build_p0_entries_v2,
)
from yourcut.catalogue.resolution_matrice_v2.resolution_v2 import (
    CATEGORIES, SCENARIOS_V2, SCENARIO_SOURCES, CompteursV2, IssueV2,
    LigneResolueV2, RapportResolutionV2, resolve_ai_tool_v2,
    resolve_matrice_v2, scenario_report_v2,
)

__all__ = [
    "CATEGORIES", "EXPECTED_COUNTERS_V2", "FIXTURE_ALIASES_V2",
    "FIXTURE_ROWS_V2", "P0_ALIASES_V2", "SCENARIOS_V2",
    "SCENARIO_SOURCES", "TODAY", "CompteursV2", "IssueV2",
    "LigneResolueV2", "RapportResolutionV2", "build_fixture_entries",
    "build_fixture_rapport_v2", "build_p0_entries_v2",
    "resolve_ai_tool_v2", "resolve_matrice_v2", "scenario_report_v2",
]
