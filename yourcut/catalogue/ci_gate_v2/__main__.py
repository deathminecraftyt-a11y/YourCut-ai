"""CLI du garde CI catalogue v2 : rapport lecture seule, sortie 0/1/2.

Exemples (depuis la racine du dépôt, aucun test du catalogue exécuté) :

    python3 -m yourcut.catalogue.ci_gate_v2
    python3 -m yourcut.catalogue.ci_gate_v2 --floor-only
    python3 -m yourcut.catalogue.ci_gate_v2 --json --propose-ci-step
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from .gate import DEFAULT_FLOOR, check, propose_ci_step

_MAX_DIFFS_SHOWN = 10


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m yourcut.catalogue.ci_gate_v2",
        description=(
            "Garde CI catalogue v2 : plancher de tests, imports bare/hacks, "
            "__init__ manquants, discover simulé, refus si l'arbre bouge."
        ),
    )
    parser.add_argument(
        "root",
        nargs="?",
        default="yourcut/catalogue",
        help="racine du catalogue (défaut : yourcut/catalogue)",
    )
    parser.add_argument(
        "--floor",
        type=int,
        default=DEFAULT_FLOOR,
        help=f"plancher de fonctions/cas de test (défaut : {DEFAULT_FLOOR})",
    )
    parser.add_argument(
        "--floor-only",
        action="store_true",
        help="plancher AST + erreurs de parse + arbre stable seulement "
        "(garde du plan §5, avant normalisation)",
    )
    parser.add_argument(
        "--propose-ci-step",
        action="store_true",
        help="afficher le YAML des steps CI séparés proposés (non appliqué), "
        "timeouts calculés depuis la durée mesurée du garde",
    )
    parser.add_argument(
        "--discover-seconds",
        type=float,
        default=None,
        help="durée locale mesurée du discover complet (plan §3 étape 4), "
        "pour calculer son timeout ; absent = 10 min par défaut signalé",
    )
    parser.add_argument("--json", action="store_true", help="rapport JSON")
    args = parser.parse_args(argv)

    try:
        outcome = check(args.root, floor=args.floor, strict=not args.floor_only)
    except OSError as error:
        print(f"erreur : {error}", file=sys.stderr)
        return 2
    report, simulation, result = outcome.report, outcome.simulation, outcome.result
    proposal = propose_ci_step(
        outcome.duration_seconds,
        floor=args.floor,
        discover_seconds=args.discover_seconds,
    )

    if args.json:
        payload = asdict(report)
        payload["bare_import_files"] = report.bare_import_files
        payload["discover_simulation"] = {
            "start_not_importable": simulation.start_not_importable,
            "discovered_files": len(simulation.discovered_files),
            "undiscovered_files": len(simulation.undiscovered_files),
            "predicted_failed_files": list(simulation.predicted_failed_files),
            "fragile_files": list(simulation.fragile_files),
            "discovered_cases": simulation.discovered_cases,
        }
        payload["tree_hash"] = outcome.tree_hash
        payload["duration_seconds"] = round(outcome.duration_seconds, 3)
        payload["gate"] = asdict(result)
        if args.propose_ci_step:
            payload["ci_step_proposal"] = asdict(proposal)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        mode = "plancher seul" if args.floor_only else "strict"
        print(f"catalogue : {report.root} (mode {mode}, plancher {args.floor})")
        print(f"  dossiers            : {report.directories}")
        print(f"  __init__.py manquant: {len(report.missing_init)}")
        print(f"  fichiers Python     : {report.python_files}")
        print(f"  fichiers de test    : {report.test_files}")
        print(f"  fonctions de test   : {report.test_functions}")
        print(
            f"  imports bare        : {report.bare_import_count} "
            f"dans {report.bare_import_files} fichier(s)"
        )
        print(f"  hacks sys.path      : {len(report.sys_path_hacks)}")
        print(f"  erreurs de parse    : {len(report.parse_errors)}")
        if simulation.start_not_importable:
            print(
                "  discover simulé     : racine non importable "
                f"({len(simulation.undiscovered_files)} fichier(s) de test "
                "inaccessibles, 0 cas)"
            )
        else:
            print(
                f"  discover simulé     : {len(simulation.discovered_files)} "
                f"fichier(s), {simulation.discovered_cases} cas, "
                f"{len(simulation.undiscovered_files)} sauté(s) en silence, "
                f"{len(simulation.predicted_failed_files)} échec(s) prédit(s), "
                f"{len(simulation.fragile_files)} fragile(s)"
            )
        print(
            f"  arbre               : sha256 {outcome.tree_hash[:12]}… "
            f"({'BOUGÉ pendant la mesure' if result.tree_moved else 'stable'}), "
            f"mesure {outcome.duration_seconds:.1f} s"
        )
        for diff in result.tree_diffs[:_MAX_DIFFS_SHOWN]:
            print(f"    écart : {diff}")
        if len(result.tree_diffs) > _MAX_DIFFS_SHOWN:
            print(f"    … et {len(result.tree_diffs) - _MAX_DIFFS_SHOWN} autre(s)")
        if result.passed:
            print("GARDE OK")
        else:
            print("GARDE ÉCHEC :")
            for failure in result.failures:
                print(f"  - {failure}")
        if args.propose_ci_step:
            print()
            print(
                "# Steps CI séparés proposés (non appliqués ; à brancher "
                "après normalisation, plan §3 étapes 1-4) :"
            )
            print(proposal.yaml, end="")
            for warning in proposal.warnings:
                print(f"# ⚠ {warning}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
