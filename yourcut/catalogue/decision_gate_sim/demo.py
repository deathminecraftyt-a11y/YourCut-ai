"""Démo du parser de décisions — aucun effet, affichage seul.

    python3 -m yourcut.catalogue.decision_gate_sim.demo
"""
from __future__ import annotations

from .parser import evaluate_gate, format_copiable, parse_decision_reply

CASES: tuple[tuple[str, str], ...] = (
    ("complète, recommandations", "P0-1 A, P0-7 A, P0-9 A, G-oui"),
    ("complète, choix B mixtes", "P0-1 B, P0-7 A, P0-9 B, G-non"),
    ("partielle (P0-9/G absents)", "P0-1 A, P0-7 A"),
    ("gel + report explicite", "G-oui, décisions plus tard"),
    ("« oui aux A » (périmètre ambigu)", "oui aux A"),
    ("placeholder non remplacé", "P0-1 _, P0-7 _, P0-9 _, G-oui"),
    ("contradictoire", "P0-1 A, P0-1 B, P0-7 A, P0-9 A, G-oui"),
    ("hors périmètre (P0-2)", "P0-1 A, P0-2 A, P0-7 A, P0-9 A, G-oui"),
    ("conditionnelle", "P0-1 A si le scan est propre, G-oui"),
)


def main() -> None:
    for label, reply in CASES:
        result = parse_decision_reply(reply)
        gate = evaluate_gate(result)
        print(f"— {label}\n  réponse : {reply!r}")
        print(f"  statut  : {result.status}  "
              f"choix={result.choices}  manquantes={result.missing}  "
              f"reportées={result.deferred}")
        for error in result.errors:
            print(f"  refus   : [{error.code}] {error.detail} "
                  f"(fragment : {error.fragment!r})")
        for warning in result.warnings:
            print(f"  alerte  : {warning}")
        print(f"  porte   : gel={gate.freeze_active}  "
              f"replan={gate.replan_required}  "
              f"exécution autorisée={gate.execution_authorized}")
        for blocker in gate.blockers:
            print(f"    bloqueur : {blocker}")
        if result.status != "refused":
            print(f"  copiable régénérée : {format_copiable(result)}")


if __name__ == "__main__":
    main()
