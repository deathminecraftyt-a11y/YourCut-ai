"""Prototype gate runner captions+voix simulé (non câblé, aucun rendu).

Voir ``docs/catalogue/captions-runner-gate-sim.md``. Valide des
déclarations (transcription, zone sûre burn-in, consentement voix,
aperçu obligatoire) sans transcrire, sans modèle et sans rendre ;
aucun code produit n'importe ce package.
"""
from .fixtures import NOW, broken_plan, valid_plan
from .gate import (
    BurnIn, Consent, GateReport, JobPlan, Preview, Segment, Transcription,
    Violation, Voice, evaluate, plan_fingerprint,
)

__all__ = [
    "NOW", "BurnIn", "Consent", "GateReport", "JobPlan", "Preview",
    "Segment", "Transcription", "Violation", "Voice", "broken_plan",
    "evaluate", "plan_fingerprint", "valid_plan",
]
