"""Prototype porte de décisions — simulation, logique pure, non câblé.

Parse la réponse copiable ``P0-1 A, P0-7 A, P0-9 A, G-oui``
(``docs/catalogue/message-gel-nlox.md``), refuse toute formulation
ambiguë et n'invente aucune décision absente. Voir
``docs/catalogue/decision-gate-sim.md``. Aucun code produit n'importe
ce package ; parser une réponse n'autorise aucune exécution.
"""
from .parser import (
    DECISION_DEPENDENCIES, DECISION_GATE_SIM_VERSION, DECISION_OPTIONS,
    DECISION_ORDER, MAX_INPUT_CHARS, DecisionEntry, GateSummary,
    ParseError, ParseResult, evaluate_gate, format_copiable,
    parse_decision_reply,
)

__all__ = [
    "DECISION_DEPENDENCIES", "DECISION_GATE_SIM_VERSION",
    "DECISION_OPTIONS", "DECISION_ORDER", "MAX_INPUT_CHARS",
    "DecisionEntry", "GateSummary", "ParseError", "ParseResult",
    "evaluate_gate", "format_copiable", "parse_decision_reply",
]
