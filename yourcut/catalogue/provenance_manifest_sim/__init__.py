"""Prototype pur : manifeste déclaratif de provenance (simulation).

Proposition seulement — aucune signature, aucun C2PA, aucun embarquement
ni publication automatiques. Voir docs/catalogue/provenance-manifest-sim.md.
"""

from .contract import SCHEMA, build_provenance_manifest

__all__ = ["SCHEMA", "build_provenance_manifest"]
