"""Démo rejouable : python3 -m yourcut.catalogue.flash_qc_sim"""
from __future__ import annotations

import json

from .fixtures import (
    calm_request, claimed_safe_but_flashing_request, flashing_request,
    red_flash_request,
)
from .qc import evaluate_flash_qc


def main() -> None:
    for name, request in [
        ("calme", calm_request()),
        ("clignotant", flashing_request()),
        ("rouge_sature", red_flash_request()),
        ("safe_revandique_mais_clignotant",
         claimed_safe_but_flashing_request()),
    ]:
        result = evaluate_flash_qc(request)
        print(f"== {name} ==")
        print(json.dumps({
            "verdict": result["verdict"],
            "max_transitions_dans_fenetre":
                result["max_transitions_dans_fenetre"],
            "pire_fenetre": result["pire_fenetre"],
            "segments_a_risque": result["segments_a_risque"],
            "warnings": result["warnings"],
            "proposal_only": result["proposal_only"],
            "applied": result["applied"],
        }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
