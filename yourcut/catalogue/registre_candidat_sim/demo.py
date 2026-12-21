"""Démo du prototype : entrées déclarées d'exemple, aucun outil réel.

Lancer : python3 -m yourcut.catalogue.registre_candidat_sim.demo
"""
from __future__ import annotations

from .registre import (
    SCOPE_READ, SCOPE_WRITE, Entree, RegistreInvalide, charger, construire,
    empreinte, serialiser,
)

# Exemples déclarés pour la simulation — ce n'est PAS le registre réel
# YourCut et aucun de ces noms n'est gelé ni enregistré nulle part.
EXEMPLES = (
    Entree("yourcut.projet_lister", "branche", "socle", SCOPE_READ,
           "read", "none", "exemple", "Lister les projets (exemple déclaré).",
           alias=("yourcut.projets_lister",)),
    Entree("yourcut.projet_creer", "branche", "socle", SCOPE_WRITE,
           "write", "plan", "exemple", "Créer un projet (exemple déclaré)."),
    Entree("yourcut.rendu_lancer", "branche", "v2", SCOPE_WRITE,
           "write", "enhanced", "exemple", "Lancer un rendu (exemple déclaré)."),
    Entree("yourcut.sous_titres_traduire", "candidat", "maturite", SCOPE_WRITE,
           "write", "plan", "exemple", "Traduire les sous-titres (exemple).",
           justification="candidat déclaré, non branché"),
    Entree("yourcut.voix_cloner", "propose", "hors", SCOPE_WRITE,
           "write", "enhanced", "exemple", "Cloner une voix (exemple).",
           justification="proposition hors plafond, à trancher"),
    Entree("yourcut.projet_exporter_v1", "deprecie", "hors", SCOPE_WRITE,
           "write", "plan", "exemple", "Ancien export (exemple).",
           remplacant="yourcut.rendu_lancer"),
)


def main() -> int:
    registre = construire(EXEMPLES, plafond=120)
    texte = serialiser(registre)
    recharge = charger(texte)
    assert recharge.noms() == registre.noms()
    exposes = registre.noms_exposes()
    assert "yourcut.projets_lister" not in exposes  # alias jamais exposé
    assert registre.resoudre_alias("yourcut.projets_lister") == \
        "yourcut.projet_lister"
    print("compteurs :", dict(registre.rapport.compteurs))
    print("exposés (branche seulement, zéro alias) :", exposes)
    print("empreinte sha256 :", empreinte(registre))
    print("json canonique :", texte)

    # Refus démontrés : quasi-homonyme et alias masquant un canonique.
    for mauvais in (
        Entree("yourcut.projets_lister", "candidat", "v2", SCOPE_READ,
               "read", "none", "exemple", "Pluriel quasi-homonyme.",
               justification="démo refus"),
        Entree("yourcut.timeline_lire", "candidat", "v2", SCOPE_READ,
               "read", "none", "exemple", "Alias masquant un canonique.",
               alias=("yourcut.projet_creer",),
               justification="démo refus"),
    ):
        try:
            construire(EXEMPLES + (mauvais,))
        except RegistreInvalide as exc:
            print("refus attendu :", mauvais.nom, "->", exc.rapport.codes())
        else:  # pragma: no cover
            raise AssertionError(f"{mauvais.nom} aurait dû être refusé")
    print("démo OK — prototype seulement, aucun outil enregistré")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
