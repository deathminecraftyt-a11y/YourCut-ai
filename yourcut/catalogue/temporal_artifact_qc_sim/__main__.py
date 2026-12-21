"""Démo rejouable : python3 -m yourcut.catalogue.temporal_artifact_qc_sim"""
from __future__ import annotations

import json

from .fixtures import (
    alert_request, calm_request, claimed_clean_but_alert_request,
    review_request,
)
from .qc import evaluate_temporal_artifact_qc


def main() -> None:
    for name, request in [
        ("calme", calm_request()),
        ("revue", review_request()),
        ("alerte", alert_request()),
        ("propre_revandique_mais_alerte",
         claimed_clean_but_alert_request()),
    ]:
        result = evaluate_temporal_artifact_qc(request)
        print(f"== {name} ==")
        print(json.dumps({
            "verdict": result["verdict"],
            "proportion_attention": result["proportion_attention"],
            "proportion_critique": result["proportion_critique"],
            "pire_segment": result["pire_segment"],
            "warnings": result["warnings"],
            "proposal_only": result["proposal_only"],
            "applied": result["applied"],
        }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
