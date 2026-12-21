"""Démo : verdict de la garde sur des stagings simulés.

Lancer depuis la racine du dépôt :
    python3 -m yourcut.catalogue.notices_commit_gate_sim.demo
"""
from __future__ import annotations

from . import fixtures
from .gate import check_staging

SCENARIOS = [
    ("staging exact (9/9, hash déclarés)", fixtures.exact_staging),
    ("un fichier en trop", fixtures.staging_with_extra),
    ("un fichier manquant", fixtures.staging_missing_one),
    ("un contenu modifié (hash)", fixtures.staging_tampered_hash),
    ("variante de casse", fixtures.staging_case_variant),
    ("préfixe ./", fixtures.staging_dot_slash),
    ("doublon", fixtures.staging_duplicate),
    ("staging vide", fixtures.staging_empty),
]


def main() -> int:
    for label, build in SCENARIOS:
        result = check_staging(build())
        verdict = "ACCEPTÉ" if result.ok else "REFUSÉ "
        print("%s  %s" % (verdict, label))
        for v in result.violations:
            print("         %s %s %s" % (v.code, v.path, v.detail))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
