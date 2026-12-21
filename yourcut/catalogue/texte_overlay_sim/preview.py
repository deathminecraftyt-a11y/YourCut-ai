"""Aperçu obligatoire (simulation) — aucun rendu réel branché.

Machine d'états fail-closed : un overlay valide produit un descripteur
d'aperçu lié à l'empreinte SHA-256 du payload canonique ; le « rendu »
simulé n'est possible qu'après confirmation explicite de **cette**
empreinte. Toute mutation du payload change l'empreinte et invalide la
confirmation. Sans aperçu confirmé : refus, jamais de contournement.
"""
from __future__ import annotations

import copy
import hashlib
import json

from .contract import ContractError, require_valid_overlay


def payload_hash(payload) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class OverlayPreviewSim:
    """Job simulé : preview_required -> preview_confirmed -> rendered_sim."""

    def __init__(self, payload):
        self._payload = copy.deepcopy(payload)
        self._report = require_valid_overlay(self._payload)
        self._hash = payload_hash(self._payload)
        self._state = "preview_required"
        self._confirmed_hash = None

    @property
    def state(self) -> str:
        return self._state

    def preview_descriptor(self) -> dict:
        """Ce que l'aperçu doit montrer : texte exact, boîte, zone sûre,
        contraste mesuré, encre estimée, licence déclarée, flags."""
        p, stats = self._payload, self._report["stats"]
        return {
            "payload_hash": self._hash,
            "kind": p["kind"],
            "lines": list(p["lines"]),
            "box": dict(p["box"]),
            "safe_zone": dict(stats["safe_zone"]),
            "font_family": p["style"]["font_family"],
            "font_size_px": p["style"]["font_size_px"],
            "font_licence_id": p["font_licence"]["licence_id"],
            "contrast_measured": stats["contrast_measured"],
            "ink_px_per_line": list(stats["ink_px_per_line"]),
            "needed_box_px": dict(stats["needed_box_px"]),
            "timing": dict(p["timing"]),
            "flags": list(self._report["flags"]),
            "render_real": False,
        }

    def confirm_preview(self, seen_hash: str) -> None:
        """Confirmation liée à l'empreinte vue dans l'aperçu."""
        if self._state != "preview_required":
            raise ContractError([f"confirm_not_allowed_in_{self._state}"])
        if seen_hash != self._hash:
            raise ContractError(["preview_hash_mismatch"])
        self._confirmed_hash = seen_hash
        self._state = "preview_confirmed"

    def mutate(self, payload) -> None:
        """Nouveau payload : revalidé, aperçu à refaire (confirmation
        précédente invalidée même si le texte semble proche)."""
        report = require_valid_overlay(payload)
        self._payload = copy.deepcopy(payload)
        self._report = report
        self._hash = payload_hash(self._payload)
        self._confirmed_hash = None
        self._state = "preview_required"

    def render_sim(self) -> dict:
        """Manifeste simulé uniquement — aucun pixel produit."""
        if self._state != "preview_confirmed" \
                or self._confirmed_hash != self._hash:
            raise ContractError(["preview_mandatory_not_confirmed"])
        self._state = "rendered_sim"
        return {
            "payload_hash": self._hash,
            "kind": self._payload["kind"],
            "lines": list(self._payload["lines"]),
            "contrast_measured": self._report["stats"]["contrast_measured"],
            "render_real": False,
            "flags": list(self._report["flags"])
            + ["simulated_manifest_no_pixels_rendered"],
        }
