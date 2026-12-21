"""Prototype pur « contrat rendu template Quantum » (simulation, aucun rendu)."""
from .job_contract import (
    FPS_SUPPORTED,
    FORMATS,
    PREVIEW_TTL_SECONDS,
    QUANTUM_LICENCE_NOTE,
    RenderJobStore,
    TemplateRegistry,
    TemplateRenderError,
    quantum_descriptors,
    sign_descriptor,
)

__all__ = [
    "FPS_SUPPORTED", "FORMATS", "PREVIEW_TTL_SECONDS",
    "QUANTUM_LICENCE_NOTE", "RenderJobStore", "TemplateRegistry",
    "TemplateRenderError", "quantum_descriptors", "sign_descriptor",
]
