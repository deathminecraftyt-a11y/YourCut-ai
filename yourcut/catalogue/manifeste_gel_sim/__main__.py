"""Démo en mémoire : deux manifestes déclarés, verdicts, comparaison, refus.

    python3 -m yourcut.catalogue.manifeste_gel_sim

Aucun fichier lu ou écrit, aucun git lancé : que des déclarations.
"""
from __future__ import annotations

import hashlib

from .manifeste import ClasseGit, Entree, ManifesteGel, ManifesteRefuse, comparer


def _h(texte: str) -> str:
    return hashlib.sha256(texte.encode()).hexdigest()


def _manifeste_avant() -> ManifesteGel:
    return ManifesteGel([
        Entree("yourcut/catalogue/ci_gate/gate.py", ClasseGit.SUIVI_PROPRE,
               9037, _h("gate v1")),
        Entree("docs/catalogue/INDEX.md", ClasseGit.SUIVI_MODIFIE,
               1200, _h("index v2")),
        Entree("yourcut/catalogue/nouveau_sim/sim.py",
               ClasseGit.NOUVEAU_NON_SUIVI, 640, _h("sim v1")),
        Entree("yourcut/catalogue/__pycache__/gate.cpython-312.pyc",
               ClasseGit.IGNORE, 15000, _h("pyc")),
        Entree("notes-brouillon.md", ClasseGit.IGNORE, 300, _h("brouillon")),
        Entree("ancien-module.py", ClasseGit.SUPPRIME),
    ])


def _manifeste_apres() -> ManifesteGel:
    return ManifesteGel([
        Entree("yourcut/catalogue/ci_gate/gate.py", ClasseGit.SUIVI_PROPRE,
               9037, _h("gate v1")),
        Entree("docs/catalogue/INDEX.md", ClasseGit.INDEXE,
               1250, _h("index v3")),
        Entree("yourcut/catalogue/nouveau_sim/sim.py", ClasseGit.INDEXE,
               640, _h("sim v1")),
        Entree("docs/catalogue/nouveau-sim.md", ClasseGit.NOUVEAU_NON_SUIVI,
               800, _h("doc sim")),
        Entree("yourcut/catalogue/__pycache__/gate.cpython-312.pyc",
               ClasseGit.IGNORE, 15100, _h("pyc2")),
        Entree("notes-brouillon.md", ClasseGit.IGNORE, 300, _h("brouillon")),
    ])


def _afficher(titre: str, manifeste: ManifesteGel) -> None:
    verdict = manifeste.verdict()
    print(f"{titre} : empreinte {manifeste.empreinte()}")
    print(f"  résumé  : {manifeste.resume()}")
    print(f"  verdict : {verdict.statut}")
    for motif in verdict.motifs:
        print(f"    - {motif}")
    for ignore in verdict.ignores:
        print(f"    ignoré {ignore.verdict:11s} {ignore.chemin} ({ignore.motif})")


def main() -> int:
    avant, apres = _manifeste_avant(), _manifeste_apres()
    _afficher("avant", avant)
    _afficher("après", apres)

    ecart = comparer(avant, apres)
    print(f"comparaison : {ecart.statut}")
    print(f"  ajoutés (gel)   : {list(ecart.ajoutes)}")
    print(f"  retirés (gel)   : {list(ecart.retires)}")
    for changement in ecart.modifies:
        print(f"  modifié         : {changement.chemin} {list(changement.champs)}")
    print(f"  inchangés       : {list(ecart.inchanges)}")
    print(f"  ignorés modifiés: {[c.chemin for c in ecart.ignores_modifies]}")

    print("refus attendus :")
    for chemin, classe in [("/home/nlox/secret.txt", ClasseGit.SUIVI_PROPRE),
                           ("config/.env", ClasseGit.NOUVEAU_NON_SUIVI),
                           ("../hors-depot.py", ClasseGit.SUIVI_MODIFIE),
                           ("cles/id_rsa", ClasseGit.IGNORE)]:
        try:
            Entree(chemin, classe, 10, _h("x"))
            print(f"  !! ACCEPTÉ À TORT : {chemin}")
        except ManifesteRefuse as refus:
            print(f"  refusé [{refus.porte}] {chemin}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
