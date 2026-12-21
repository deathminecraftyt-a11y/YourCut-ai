"""CLI du garde CI catalogue : rapport lecture seule, code de sortie 0/1/2.

Exemples (depuis la racine du dépôt, aucun test du catalogue exécuté) :

    python3 -m yourcut.catalogue.ci_gate
    python3 -m yourcut.catalogue.ci_gate --floor-only
    python3 -m yourcut.catalogue.ci_gate --json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from .gate import DEFAULT_FLOOR, evaluate, scan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m yourcut.catalogue.ci_gate",
        description="Garde CI catalogue : comptages AST, plancher de tests.",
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
        help=f"plancher de fonctions de test (défaut : {DEFAULT_FLOOR})",
    )
    parser.add_argument(
        "--floor-only",
        action="store_true",
        help="plancher + erreurs de parse seulement (garde du plan §5), "
        "sans exiger __init__.py ni zéro import bare",
    )
    parser.add_argument("--json", action="store_true", help="rapport JSON")
    args = parser.parse_args(argv)

    try:
        report = scan(args.root)
    except OSError as error:
        print(f"erreur : {error}", file=sys.stderr)
        return 2
    result = evaluate(report, floor=args.floor, strict=not args.floor_only)

    if args.json:
        payload = asdict(report)
        payload["bare_import_files"] = report.bare_import_files
        payload["gate"] = asdict(result)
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
        if result.passed:
            print("GARDE OK")
        else:
            print("GARDE ÉCHEC :")
            for failure in result.failures:
                print(f"  - {failure}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
