"""Démo du manifeste prototypes simulé (données fictives, aucun scan).

Usage : ``python3 -m yourcut.catalogue.manifeste_prototypes_sim.demo``
Affiche : manifeste valide (couverture 100 %), manifeste cassé
(violations par famille), dérive de hash d'un gelé, transitions.
"""
from __future__ import annotations

import hashlib

from .fixtures import manifeste_casse, manifeste_valide
from .manifeste import evaluer, valider_transition, verifier_hash_declares


def _afficher(titre: str, rapport) -> None:
    print(f"== {titre} ==")
    print(f"passed={rapport.passed} entrees={rapport.total_entrees} "
          f"inventaire={rapport.total_inventaire} "
          f"couverture={rapport.couverture_pct}%")
    if rapport.par_statut:
        print("par_statut:", dict(rapport.par_statut))
    for finding in rapport.violations:
        print(f"  VIOLATION {finding.code} {finding.chemin} — {finding.detail}")
    for finding in rapport.warnings:
        print(f"  warning   {finding.code} {finding.chemin} — {finding.detail}")
    print()


def main() -> int:
    entrees, inventaire = manifeste_valide()
    _afficher("Manifeste valide (fictif)", evaluer(entrees, inventaire))

    casse, inventaire_casse = manifeste_casse()
    _afficher("Manifeste cassé (fictif)", evaluer(casse, inventaire_casse))

    # Dérive simulée : le gelé v1 a changé depuis sa déclaration.
    observes = {e.chemin: e.sha256_arbre for e in entrees}
    observes["yourcut/catalogue/exemple_verificateur"] = hashlib.sha256(
        b"contenu modifie apres gel (simulation)").hexdigest()
    _afficher("Hash déclarés vs observés simulés (gelé modifié)",
              verifier_hash_declares(entrees, observes))

    print("== Transitions ==")
    for ancien, nouveau in [
            ("canonique", "gele"), ("canonique", "archive"),
            ("gele", "archive"), ("archive", "canonique"),
            ("reservoir", "canonique"), ("gele", "canonique")]:
        print(f"  {ancien} -> {nouveau} : "
              f"{'admis' if valider_transition(ancien, nouveau) else 'REFUSÉ'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
