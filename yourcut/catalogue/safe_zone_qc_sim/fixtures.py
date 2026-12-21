"""Fixtures déterministes du prototype QC zones sûres (aucun média réel)."""


def vertical_conforme() -> dict:
    """Texte et logo au centre du profil vertical provisoire : conforme."""
    return {
        "contract_version": "safe-zone-qc/1",
        "mode": "revue_seulement",
        "profile": "vertical_9_16_provisoire",
        "elements": [
            {"id": "titre", "role": "texte", "criticality": "critique",
             "box": {"x_min": "1/4", "y_min": "1/4",
                     "x_max": "3/4", "y_max": "1/3"}},
            {"id": "logo", "role": "logo", "criticality": "important",
             "box": {"x_min": "1/4", "y_min": "1/2",
                     "x_max": "1/2", "y_max": "3/5"}},
        ],
    }


def vertical_a_revoir() -> dict:
    """Sous-titre critique dans la bande basse, décor dans le rail droit."""
    return {
        "contract_version": "safe-zone-qc/1",
        "mode": "revue_seulement",
        "profile": "vertical_9_16_provisoire",
        "elements": [
            {"id": "sous-titre", "role": "sous_titre",
             "criticality": "critique",
             "box": {"x_min": "1/4", "y_min": "3/4",
                     "x_max": "3/4", "y_max": "7/8"}},
            {"id": "decor", "role": "decor", "criticality": "decoratif",
             "box": {"x_min": "3/4", "y_min": "1/2",
                     "x_max": "1", "y_max": "3/5"}},
        ],
    }


def marges_declarees() -> dict:
    """Marges exactes déclarées : sujet qui mord sur la marge gauche."""
    return {
        "contract_version": "safe-zone-qc/1",
        "mode": "revue_seulement",
        "profile": "marges_declarees",
        "declared_margins": {"gauche": "1/10", "droite": "0",
                             "haut": "0", "bas": "1/5"},
        "elements": [
            {"id": "sujet", "role": "sujet", "criticality": "important",
             "box": {"x_min": "0", "y_min": "1/4",
                     "x_max": "1/2", "y_max": "1/2"}},
        ],
    }
