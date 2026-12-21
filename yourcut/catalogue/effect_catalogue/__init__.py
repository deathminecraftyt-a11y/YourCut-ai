"""Prototype catalogue d'effets généré (intégration D, logique pure).

Parse un registre injecté, classification P1/P2/P3, pagination
compacte, refus honnêtes. Aucun accès EffectCraft, aucun outil MCP
enregistré par ce paquet. Doc : ``docs/catalogue/effect-catalogue-prototype.md``.
"""
from yourcut.catalogue.effect_catalogue.catalogue import (
    DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, MAX_QUERY_LEN,
    Catalogue, DetailResult, EffectSpec, Issue, Page, ParamSpec,
    ParamsResult, ParseResult, classify_param, parse_registry,
)
from yourcut.catalogue.effect_catalogue.fixtures_308 import (
    small_registry, synthetic_registry,
)

__all__ = [
    "DEFAULT_PAGE_SIZE", "MAX_PAGE_SIZE", "MAX_QUERY_LEN",
    "Catalogue", "DetailResult", "EffectSpec", "Issue", "Page",
    "ParamSpec", "ParamsResult", "ParseResult",
    "classify_param", "parse_registry",
    "small_registry", "synthetic_registry",
]
