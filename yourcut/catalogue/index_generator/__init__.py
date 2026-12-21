"""Prototype générateur INDEX catalogue — logique pure, dry-run seulement."""

from .generator import (
    CHECKLIST_16,
    analyze,
    classify,
    dry_run,
    inventory,
    manifest,
    render_index,
)

__all__ = [
    "CHECKLIST_16",
    "analyze",
    "classify",
    "dry_run",
    "inventory",
    "manifest",
    "render_index",
]
