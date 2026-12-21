"""Fixtures de la garde thème clair/FR/identité.

Tokens repris du thème livré ``yourcut/theme/quantum.royal.json``
(variantes ``light``/``dark``) et des surfaces verre du style Quantum bleu
royal translucide (clair : blanc alpha 0,52 ; sombre : #0F172A alpha 0,48).
Le voile est posé exactement à la borne du contrat (alpha 0,45) pour que
la fixture prouve la borne, pas une marge confortable.

``CONTRASTES_EXACTS`` fige les ratios calculés par la formule WCAG 2.x ;
les tests les comparent à 1e-9 près. Ancres externes connues : noir/blanc
= 21,0 exactement ; #767676 sur blanc = 4,5422… (plus clair gris tenant AA
sur blanc) ; #777777 sur blanc = 4,4780… (échoue AA).
"""
from __future__ import annotations

import copy

from .gate import enregistrer_choix

# (avant-plan, fond) -> ratio WCAG exact attendu.
CONTRASTES_EXACTS = {
    ("#000000", "#FFFFFF"): 21.0,
    ("#767676", "#FFFFFF"): 4.542224959605253,
    ("#777777", "#FFFFFF"): 4.478089453577214,
    # Variante claire (tokens quantum.royal light)
    ("#0F172A", "#E8EFFC"): 15.458099229290847,   # text.normal / surface.background
    ("#0F172A", "#F4F7FE"): 16.64712879282063,    # text.normal / surface.panel
    ("#334155", "#F4F7FE"): 9.655591554493842,    # text.muted / surface.panel
    ("#475569", "#F4F7FE"): 7.06601880599348,     # text.faint / surface.panel
    ("#1E3A8A", "#F4F7FE"): 9.65860954042075,     # accent.text / surface.panel
    ("#FFFFFF", "#1D4ED8"): 6.701618401398807,    # text.on_accent / accent.solid
    # Variante sombre (tokens quantum.royal dark)
    ("#F8FAFC", "#060A14"): 18.912577589094862,   # text.normal / surface.background
    ("#F8FAFC", "#0D1426"): 17.526919323606123,   # text.normal / surface.panel
    ("#CBD5E1", "#0D1426"): 12.351292696971992,   # text.muted / surface.panel
    ("#A8B8CC", "#0D1426"): 9.075636873250666,    # text.faint / surface.panel
    ("#BFDBFE", "#0D1426"): 12.905607640347299,   # accent.text / surface.panel
    ("#0B1222", "#3B82F6"): 5.080549067693581,    # text.on_accent / accent.solid
    # Contre-exemples : le --text-muted du skill style (#64748B) échoue AA
    # sur les panneaux des deux variantes ; la garde doit le refuser.
    ("#64748B", "#F4F7FE"): 4.4375249206145195,
    ("#64748B", "#0D1426"): 3.8534560665357813,
}
def instantane_valide() -> dict:
    """Instantané simulé conforme au contrat (copie profonde à chaque appel)."""
    magasin: dict = {}
    enregistrer_choix("light", magasin)
    return copy.deepcopy({
        "variantes": {
            "light": {
                "tokens": {
                    "surface.background": "#E8EFFC",
                    "surface.panel": "#F4F7FE",
                    "text.normal": "#0F172A",
                    "text.muted": "#334155",
                    "text.faint": "#475569",
                    "accent.text": "#1E3A8A",
                    "accent.solid": "#1D4ED8",
                    "text.on_accent": "#FFFFFF",
                },
                "surface_verre": [255, 255, 255, 0.52],
                "voile": [255, 255, 255, 0.45],
                "surfaces_neutres": {
                    "moniteur": {"couleur": "#101010", "alpha": 1.0},
                    "scopes": {"couleur": "#141414", "alpha": 1.0},
                },
            },
            "dark": {
                "tokens": {
                    "surface.background": "#060A14",
                    "surface.panel": "#0D1426",
                    "text.normal": "#F8FAFC",
                    "text.muted": "#CBD5E1",
                    "text.faint": "#A8B8CC",
                    "accent.text": "#BFDBFE",
                    "accent.solid": "#3B82F6",
                    "text.on_accent": "#0B1222",
                },
                "surface_verre": [15, 23, 42, 0.48],
                "voile": [6, 10, 20, 0.45],
                "surfaces_neutres": {
                    "moniteur": {"couleur": "#101010", "alpha": 1.0},
                    "scopes": {"couleur": "#141414", "alpha": 1.0},
                },
            },
        },
        "persistance": {
            "choix": "light",
            "applique": "light",
            "pref": "light",
            "store": "light",
            "magasin": magasin,
        },
        "i18n": {
            "cles_requises": [
                "menu.file", "menu.edit", "menu.export", "theme.light",
                "theme.dark", "project.untitled", "export.done", "app.name",
            ],
            "cles_invariantes": ["app.name"],
            "en": {
                "menu.file": "File",
                "menu.edit": "Edit",
                "menu.export": "Export",
                "theme.light": "Light theme",
                "theme.dark": "Dark theme",
                "project.untitled": "Untitled project",
                "export.done": "Export finished: {name}",
                "app.name": "YourCut AI by Quantum",
            },
            "fr": {
                "menu.file": "Fichier",
                "menu.edit": "Édition",
                "menu.export": "Exporter",
                "theme.light": "Thème clair",
                "theme.dark": "Thème sombre",
                "project.untitled": "Projet sans titre",
                "export.done": "Export terminé : {name}",
                "app.name": "YourCut AI by Quantum",
            },
        },
        "chaines_visibles": [
            {"contexte": "ui", "texte": "YourCut AI by Quantum — Montage"},
            {"contexte": "ui", "texte": "Projet sans titre"},
            {"contexte": "ui", "texte": "Thème clair"},
            {"contexte": "attribution",
             "texte": "Basé sur des composants sous licence Apache-2.0"},
        ],
    })
