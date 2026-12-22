"""Assets stock libres sans clé : Openverse + Wikimedia (ressources §4).

Recherche/import gratuits sans clé ni achat, licence vérifiée par
asset (CC0/domaine public par défaut, CC BY sur accord avec crédit,
NC/ND toujours refusés, SA refusée sans accord explicite), preuve
de licence portée par le dépôt confiné (``rights`` §2). Pixabay
reste en pause (décision Nlox 2026-12-15) ; voir ``sources`` pour le
catalogue typé complet.
"""

from yourcut.stock.clients import StockError
from yourcut.stock.licences import classify_licence
from yourcut.stock.service import import_stock, project_credits, search_stock
from yourcut.stock.sources import SOURCES, active_api_sources, source_by_id

__all__ = [
    "StockError", "classify_licence", "search_stock", "import_stock",
    "project_credits", "SOURCES", "active_api_sources", "source_by_id",
]
