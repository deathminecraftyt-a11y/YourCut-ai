"""Prototype pur « garde metainfo honnête » (voir
docs/catalogue/metainfo-gate-sim.md). Aucun branchement packaging :
intégration au coordinateur."""

from .gate import (  # noqa: F401
    FEATURE_PROMISES, Finding, GateResult, KNOWN_LICENCES,
    evaluate_metainfo,
)
