"""Sources libres de droits YourCut : catalogue typé lecture seule.

Clips/musique/SFX avec licence, attribution, limites
gratuit/payant, plateformes, accès API/manuel et statut
(Pixabay en pause décision Nlox 2026-12-15, clés Pexels en
pause). Aucun réseau, aucune clé, aucun achat. CLI locale :
``yourcut sources list|show|check``. MCP : non enregistré,
registre gelé (voir catalogue.MCP_TOOL_PROPOSAL).
"""

from .catalogue import (
    CATALOGUE_DATE, CATALOGUE_VERSION, MCP_TOOL_PROPOSAL, SOURCES,
    Access, Attribution, Commercial, Kind, Status, StockSource,
    check_usage, get_source, list_sources, validate_catalogue,
)

__all__ = [
    "CATALOGUE_DATE", "CATALOGUE_VERSION", "MCP_TOOL_PROPOSAL",
    "SOURCES", "Access", "Attribution", "Commercial", "Kind",
    "Status", "StockSource", "check_usage", "get_source",
    "list_sources", "validate_catalogue",
]
