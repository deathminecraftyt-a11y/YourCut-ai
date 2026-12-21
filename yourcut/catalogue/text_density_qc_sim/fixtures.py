"""Fixtures synthétiques : aucun média réel, aucun chemin, aucun secret."""


def rationnel(numerateur: int, denominateur: int = 1) -> dict:
    return {"numerateur": numerateur, "denominateur": denominateur}


def politique(**remplacements) -> dict:
    base = {
        "aire_bloc_max": rationnel(1, 4),
        "aire_simultanee_max": rationnel(1, 3),
        "mots_par_seconde_max": rationnel(4),
        "blocs_simultanes_max": 3,
        "chevauchement": "autorise",
        "seuil_avertissement": rationnel(4, 5),
    }
    base.update(remplacements)
    return base


def bloc(identifiant="b1", **remplacements) -> dict:
    base = {
        "id": identifiant,
        "role": "sous_titre",
        "debut_ms": 0,
        "fin_ms": 2000,
        "boite": {
            "x": rationnel(1, 10),
            "y": rationnel(4, 5),
            "largeur": rationnel(4, 5),
            "hauteur": rationnel(1, 10),
        },
        "texte": "Bonjour le monde entier",
    }
    base.update(remplacements)
    return base


def requete_conforme() -> dict:
    return {
        "duree_totale_ms": 10_000,
        "politique": politique(),
        "blocs": [bloc()],
    }
