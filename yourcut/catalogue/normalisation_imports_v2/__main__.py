"""CLI v2 : dry-run complet, lecture seule, sortie 0/1/2.

Depuis la racine du dépôt, aucun fichier modifié, aucun test du
catalogue exécuté (loader seul, sur arbre virtuel) :

    python3 -m yourcut.catalogue.normalisation_imports_v2
    python3 -m yourcut.catalogue.normalisation_imports_v2 --json
    python3 -m yourcut.catalogue.normalisation_imports_v2 --no-importability

Sortie : 0 plan applicable, simulation + rollback + importabilité
propres et arbre inchangé du début à la fin ; 1 refus/résidu/arbre
changé/échec d'import simulé ; 2 racine invalide.
"""

from __future__ import annotations

import argparse
import json
import sys

from ..normalisation_imports.plan import DEFAULT_PREFIX
from .application import (
    application_refusals,
    prepare,
    simulate_importability,
    simulate_rollback,
)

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
        prog="python3 -m yourcut.catalogue.normalisation_imports_v2",
        description="Dry-run v2 : manifeste hash, plan, simulation, "
        "rollback et importabilité virtuelle (lecture seule).",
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
        "--no-importability",
        action="store_true",
        help="sauter la preuve d'importabilité virtuelle (sous-processus)",
    )
    args = parser.parse_args(argv)

    try:
        prepared = prepare(args.root, prefix=args.prefix)
    except (OSError, ValueError) as error:
        print(f"erreur : {error}", file=sys.stderr)
        return 2
    plan = prepared.plan
    simulation = prepared.simulation
    rollback = simulate_rollback(prepared)
    importability = None
    importability_error = ""
    if not args.no_importability:
        try:
            importability = simulate_importability(
                args.root, prefix=args.prefix, prepared=prepared
            )
        except (OSError, RuntimeError) as error:
            importability_error = str(error)
    # Gate final : re-hash après tout le reste, l'arbre doit être intact.
    refusals = application_refusals(prepared)
    ok = (
        not refusals
        and rollback.clean
        and not importability_error
        and (importability is None or importability.clean)
    )

    if args.json:
        payload = {
            "root": plan.root,
            "prefix": plan.prefix,
            "manifest": {
                "tree_hash": prepared.manifest.tree_hash,
                "directories": len(prepared.manifest.directories),
                "python_files": len(prepared.manifest.entries),
            },
            "directories": plan.directories,
            "python_files": plan.python_files,
            "missing_init": list(plan.missing_init),
            "bare_imports": plan.bare_imports,
            "bare_files": plan.bare_files,
            "counts": {kind: plan.count(kind) for kind in _KINDS},
            "files_to_modify": plan.files_to_modify,
            "benign_collisions": len(plan.benign_collisions),
            "simulation": {
                "modified_files": len(simulation.modified_texts),
                "created_inits": len(simulation.created_inits),
                "residual_bare": simulation.residual_bare,
                "residual_hacks": simulation.residual_hacks,
                "parse_errors": list(simulation.parse_errors),
                "clean": simulation.clean,
            },
            "rollback": {
                "entries": len(prepared.rollback),
                "restore_file": sum(
                    1 for e in prepared.rollback if e.kind == "restore_file"
                ),
                "delete_created": sum(
                    1 for e in prepared.rollback if e.kind == "delete_created"
                ),
                "simulated_restored": rollback.restored_files,
                "simulated_deleted": rollback.deleted_inits,
                "mismatches": list(rollback.mismatches),
                "clean": rollback.clean,
            },
            "importability": None
            if importability is None
            else {
                "normalized": importability.normalized,
                "test_modules": importability.test_modules,
                "imported_ok": importability.imported_ok,
                "test_cases": importability.test_cases,
                "blocked_missing_init": list(importability.blocked_missing_init),
                "failures": [list(item) for item in importability.failures],
                "clean": importability.clean,
            },
            "importability_error": importability_error,
            "refusals": list(refusals),
            "applicable": ok,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"catalogue : {plan.root} (dry-run v2, aucun fichier modifié)")
        print(f"  manifeste           : {prepared.manifest.tree_hash[:16]}… "
              f"({len(prepared.manifest.entries)} fichiers .py, "
              f"{len(prepared.manifest.directories)} dossiers)")
        print(f"  dossiers            : {plan.directories}")
        print(f"  fichiers Python     : {plan.python_files}")
        print(f"  __init__.py manquant: {len(plan.missing_init)}")
        print(f"  imports bare        : {plan.bare_imports} "
              f"dans {plan.bare_files} fichier(s)")
        for kind in _KINDS:
            print(f"  actions {kind:<20}: {plan.count(kind)}")
        print(f"  fichiers à modifier : {plan.files_to_modify}")
        print(f"  collisions bénignes : {len(plan.benign_collisions)} noms "
              "homonymes entre dossiers (plan §4)")
        print(f"  simulation mémoire  : {len(simulation.modified_texts)} "
              f"fichiers modifiés, {len(simulation.created_inits)} "
              f"__init__ créés, résidu bare={simulation.residual_bare} "
              f"hacks={simulation.residual_hacks} "
              f"parse={len(simulation.parse_errors)}")
        print(f"  rollback simulé     : {rollback.restored_files} fichiers "
              f"restaurés, {rollback.deleted_inits} __init__ supprimés, "
              f"écarts={len(rollback.mismatches)}")
        for mismatch in rollback.mismatches:
            print(f"    - {mismatch}")
        if importability is not None:
            print(f"  importabilité virt. : {importability.imported_ok}/"
                  f"{importability.test_modules} modules de test importés, "
                  f"{importability.test_cases} cas comptés (loader seul), "
                  f"bloqués sans __init__={len(importability.blocked_missing_init)}, "
                  f"échecs={len(importability.failures)}")
            for name, error in importability.failures[:10]:
                print(f"    - {name} : {error}")
        if importability_error:
            print(f"  importabilité virt. : ERREUR {importability_error}")
        if refusals:
            print(f"APPLICATION REFUSÉE : {len(refusals)} raison(s)")
            for refusal in refusals[:20]:
                print(f"  - {refusal}")
        elif ok:
            print("PLAN APPLICABLE EN SÉCURITÉ (dry-run : rien n'a été écrit, "
                  "arbre inchangé)")
        else:
            print("PLAN À CORRIGER (voir ci-dessus)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
