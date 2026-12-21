"""Prototype QC déclaratif d'intégrité de timeline (logique pure)."""
from .contract import SCHEMA, TimelineQCRefusal, evaluate, evaluate_json

__all__ = ["SCHEMA", "TimelineQCRefusal", "evaluate", "evaluate_json"]
