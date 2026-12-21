"""CLI du plan de normalisation : dry-run lecture seule, sortie 0/1/2.

Exemples (depuis la racine du dépôt, aucun fichier modifié, aucun test
du catalogue exécuté) :

    python3 -m yourcut.catalogue.normalisation_imports
    python3 -m yourcut.catalogue.normalisation_imports --json
    python3 -m yourcut.catalogue.normalisation_imports --show-actions 20

Sortie : 0 plan applicable et simulation propre, 1 refus ou résidu
après simulation, 2 racine invalide.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from .plan import DEFAULT_PREFIX, build_plan, simulate

_KINDS = (
    "create_init",
    "rewrite_import",
    "remove_sys_path",
    "trim_unused_import",
    "remove_fallback",
    "fix_docstring",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m yourcut.catalogue.normalisation_imports",
        description="Plan dry-run de normalisation des imports du catalogue "
        "(AST, lecture seule, aucun fichier modifié).",
    )
    parser.add_argument(
        "root",
        nargs="?",
        default="yourcut/catalogue",
        help="racine du catalogue (défaut : yourcut/catalogue)",
    )
    parser.add_argument(
        "--prefix",
        default=DEFAULT_PREFIX,
        help=f"package de la racine (défaut : {DEFAULT_PREFIX})",
    )
    parser.add_argument("--json", action="store_true", help="rapport JSON")
    parser.add_argument(
        "--show-actions",
        type=int,
        default=0,
        metavar="N",
        help="afficher les N premières actions (avant -> après)",
    )
    parser.add_argument(
        "--no-simulate",
        action="store_true",
        help="ne pas simuler l'application en mémoire",
    )
    args = parser.parse_args(argv)

    try:
        plan = build_plan(args.root, prefix=args.prefix)
    except (OSError, ValueError) as error:
        print(f"erreur : {error}", file=sys.stderr)
        return 2
    simulation = None if args.no_simulate else simulate(plan)
    ok = plan.applicable and (simulation is None or simulation.clean)

    if args.json:
        payload = asdict(plan)
        payload["applicable"] = plan.applicable
        payload["counts"] = {kind: plan.count(kind) for kind in _KINDS}
        payload["files_to_modify"] = plan.files_to_modify
        if simulation is not None:
            payload["simulation"] = {
                "modified_files": len(simulation.modified_texts),
                "created_inits": len(simulation.created_inits),
                "residual_bare": simulation.residual_bare,
                "residual_hacks": simulation.residual_hacks,
                "parse_errors": list(simulation.parse_errors),
                "clean": simulation.clean,
            }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"catalogue : {plan.root} (dry-run, aucun fichier modifié)")
        print(f"  dossiers            : {plan.directories}")
        print(f"  fichiers Python     : {plan.python_files}")
        print(f"  __init__.py manquant: {len(plan.missing_init)}")
        print(
            f"  imports bare        : {plan.bare_imports} "
            f"dans {plan.bare_files} fichier(s)"
        )
        for kind in _KINDS:
            print(f"  actions {kind:<20}: {plan.count(kind)}")
        print(f"  fichiers à modifier : {plan.files_to_modify}")
        print(
            f"  collisions bénignes : {len(plan.benign_collisions)} noms "
            "homonymes entre dossiers (plan §4)"
        )
        if simulation is not None:
            print(
                f"  simulation mémoire  : {len(simulation.modified_texts)} "
                f"fichiers modifiés, {len(simulation.created_inits)} "
                f"__init__ créés, résidu bare={simulation.residual_bare} "
                f"hacks={simulation.residual_hacks} "
                f"parse={len(simulation.parse_errors)}"
            )
        if args.show_actions > 0:
            for action in plan.actions[: args.show_actions]:
                print(
                    f"  [{action.kind}] {action.path}:"
                    f"{action.start_line}-{action.end_line}"
                )
                for line in action.before.split("\n"):
                    print(f"    - {line}")
                for line in action.after.split("\n") if action.after else []:
                    print(f"    + {line}")
        if plan.refusals:
            print(f"PLAN NON APPLICABLE : {len(plan.refusals)} refus")
            for refusal in plan.refusals:
                where = refusal.path
                if refusal.line:
                    where += f":{refusal.line}"
                print(f"  - {where} : {refusal.reason} {refusal.detail}".rstrip())
        elif simulation is not None and not simulation.clean:
            print("PLAN À CORRIGER : résidu après simulation en mémoire")
            for error in simulation.parse_errors:
                print(f"  - parse : {error}")
        else:
            print("PLAN APPLICABLE (dry-run : rien n'a été écrit)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
