"""Démo : python3 -m yourcut.catalogue.compteur_outils_sim"""
from yourcut.catalogue.compteur_outils_sim.compteur import (
    evaluer, evaluer_formule_texte, formule_canonique,
)


def _ligne(titre, rapport):
    verdict = "OK   " if rapport.ok else "REFUS"
    print(f"{verdict} {titre} -> coeur={rapport.coeur} "
          f"hors={rapport.hors_coeur} total_local={rapport.total_local} "
          f"{list(rapport.codes)}")


def main():
    _ligne("canonique 72=38+12+19+1+2",
           evaluer_formule_texte("72=38+12+19+1+2"))
    _ligne("hors max sans collab (I4+K2)",
           evaluer(formule_canonique({"i": 4, "k": 2})))
    _ligne("hors tout max (I4+K2+collab13+systeme2)",
           evaluer(formule_canonique(
               {"i": 4, "k": 2, "collab": 13, "systeme": 2})))
    _ligne("somme juste, composition fausse 38+13+19+1+1",
           evaluer_formule_texte("72=38+13+19+1+1"))
    _ligne("decisions-v2 38+9+7+13+3 annonce 72",
           evaluer_formule_texte("72=38+9+7+13+3"))
    _ligne("collab partielle 5",
           evaluer(formule_canonique({"collab": 5})))


if __name__ == "__main__":
    main()
