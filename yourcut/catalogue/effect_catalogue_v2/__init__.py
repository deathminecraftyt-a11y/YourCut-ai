"""Prototype corrigé v2 du catalogue d'effets (logique pure).

Budgets d'octets cohérents, détail borné/dégradé, catégorie slug
exact d'abord, arithmétique décimale honnête, doublons JSON rejetés,
NFC partout, entrées directes bornées, fixtures en copie profonde.
Doc : ``docs/catalogue/effect-catalogue-v2.md``. Aucun registre réel,
aucun outil MCP enregistré par ce paquet.
"""
from yourcut.catalogue.effect_catalogue_v2.catalogue import (
    DEFAULT_PAGE_SIZE, DETAIL_BUDGET_BYTES, ERRORS_BUDGET_BYTES,
    MAX_EFFECTS, MAX_LIMITS, MAX_NAME_LEN, MAX_OPTIONS, MAX_OPTION_LEN,
    MAX_PAGE_SIZE, MAX_PARAMS_PER_EFFECT, MAX_QUERY_LEN,
    MAX_REGISTRY_BYTES, PAGE_BUDGET_BYTES, SUMMARY_BUDGET_BYTES,
    SUPPORTED_VERSIONS, VALIDATE_BUDGET_BYTES,
    Catalogue, DetailResult, EffectSpec, Issue, Page, ParamSpec,
    ParamsResult, ParseResult, classify_param, parse_registry,
)
from yourcut.catalogue.effect_catalogue_v2.fixtures import (
    small_registry, synthetic_registry,
)

__all__ = [
    "SUPPORTED_VERSIONS",
    "PAGE_BUDGET_BYTES", "DETAIL_BUDGET_BYTES", "ERRORS_BUDGET_BYTES",
    "SUMMARY_BUDGET_BYTES", "VALIDATE_BUDGET_BYTES",
    "MAX_PAGE_SIZE", "DEFAULT_PAGE_SIZE", "MAX_QUERY_LEN",
    "MAX_REGISTRY_BYTES", "MAX_EFFECTS", "MAX_PARAMS_PER_EFFECT",
    "MAX_OPTIONS", "MAX_OPTION_LEN", "MAX_NAME_LEN", "MAX_LIMITS",
    "Catalogue", "DetailResult", "EffectSpec", "Issue", "Page",
    "ParamSpec", "ParamsResult", "ParseResult",
    "classify_param", "parse_registry",
    "small_registry", "synthetic_registry",
]
