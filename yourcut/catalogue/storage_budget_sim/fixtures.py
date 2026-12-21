"""Fixtures déclaratives rejouables (aucune donnée réelle, aucun disque)."""

HOTE_DEMO = {
    "budget_total_octets": 100_000_000_000,
    "marge_securite_octets": 10_000_000_000,
    "elements": [
        {
            "id": "assets-principaux",
            "categorie": "asset",
            "nombre_elements": 120,
            "taille_unitaire_octets": 250_000_000,
            "retention_jours": 365,
        },
        {
            "id": "proxies-montage",
            "categorie": "proxy",
            "nombre_elements": 120,
            "taille_unitaire_octets": 20_000_000,
            "retention_jours": 90,
        },
        {
            "id": "rendus-exports",
            "categorie": "rendu",
            "nombre_elements": 8,
            "taille_unitaire_octets": 1_500_000_000,
            "retention_jours": 180,
        },
        {
            "id": "cache-apercu",
            "categorie": "cache",
            "nombre_elements": 4000,
            "taille_unitaire_octets": 500_000,
            "retention_jours": 30,
        },
        {
            "id": "sauvegardes-projet",
            "categorie": "sauvegarde",
            "nombre_elements": 10,
            "taille_unitaire_octets": 300_000_000,
            "retention_jours": 730,
        },
    ],
}

DEMANDE_DEMO = {"horizon": "90j", "politique_alerte": "standard"}
