"""Fixtures de résolution matrice — une ligne par verdict attendu.

Registre et alias = fixtures P0 des prototypes registre/alias (38
existants + canoniques P0, 15 lignes d'alias). Les formes en texte libre
reprennent les motifs réels de la matrice (commentaire entre
parenthèses, deux outils joints par ``+``, paramètre ``mode=…``,
slash get/set) sans recopier de ligne réelle.
"""
from __future__ import annotations

from yourcut.catalogue.alias_outils.fixtures_p0 import build_fixture_table

# (ligne de matrice, catégorie attendue, canonique attendu, code d'erreur
# attendu ou None)
FIXTURE_ROWS = (
    # registre : identité, préfixe ou nom nu, hérité gelé en avertissement
    ({"id": 1, "ai_tool": "yourcut.render_create"}, "registre",
     "render_create", None),
    ({"id": 2, "ai_tool": "timeline_get"}, "registre", "timeline_get", None),
    ({"id": 3, "ai_tool": "yourcut.qa_report"}, "registre", "qa_report", None),
    # alias : arguments imposés fusionnés, discriminant fourni
    ({"id": 4, "ai_tool": "yourcut.export.mp4"}, "alias",
     "render_create", None),
    ({"id": 5, "ai_tool": "qc_montage",
      "ai_tool_arguments": {"phase": "pre_export"}}, "alias",
     "qa_check", None),
    ({"id": 6, "ai_tool": "yourcut.jobs_set_priority"}, "alias",
     "job_priority_set", None),
    # ui_only exact
    ({"id": 7, "ai_tool": "ui_only"}, "ui_only", "", None),
    # refus : alias incomplet / discriminant absent (on ne devine pas)
    ({"id": 8, "ai_tool": "yourcut.render_estimate"}, "refuse", "",
     "alias_incomplet"),
    ({"id": 9, "ai_tool": "yourcut.qc_montage"}, "refuse", "qa_check",
     "alias_incomplet"),
    ({"id": 10, "ai_tool": "captions_export"}, "refuse",
     "export_interchange", "alias_incomplet"),
    ({"id": 11, "ai_tool": "checklist",
      "ai_tool_arguments": {"phase": "pre_export"}}, "refuse", "qa_check",
     "alias_incomplet"),
    # refus : inconnu bien formé, aucun outil nouveau
    ({"id": 12, "ai_tool": "yourcut.ai.sharpen"}, "refuse", "",
     "unknown_tool"),
    ({"id": 13, "ai_tool": "yourcut.export_mp4"}, "refuse", "",
     "unknown_tool"),
    ({"id": 14, "ai_tool": "yourcut.jobs_list"}, "refuse", "",
     "unknown_tool"),
    # refus : texte libre (motifs réels de la matrice)
    ({"id": 15, "ai_tool": "yourcut.project_open (alias propose de "
                           "yourcut.project_get)"}, "refuse", "", "free_text"),
    ({"id": 16, "ai_tool": "yourcut.project_template_list + "
                           "yourcut.project_create_from_template"},
     "refuse", "", "free_text"),
    ({"id": 17, "ai_tool": "yourcut.workspace_mode_set mode=fullscreen"},
     "refuse", "", "free_text"),
    ({"id": 18, "ai_tool": "yourcut.workspace_layout_get/set"},
     "refuse", "", "free_text"),
    ({"id": 19, "ai_tool": "Yourcut.Render_Create"}, "refuse", "",
     "free_text"),
    # refus : ui_only déguisé, valeur absente/illisible
    ({"id": 20, "ai_tool": "yourcut.ui_only"}, "refuse", "",
     "invalid_format"),
    ({"id": 21, "ai_tool": ""}, "refuse", "", "invalid_ai_tool"),
    ({"id": 22}, "refuse", "", "missing_ai_tool"),
)

# Compteurs attendus sur FIXTURE_ROWS (vérifiés par les tests).
EXPECTED_COUNTERS = {
    "total": 22,
    "par_categorie": {"registre": 3, "alias": 3, "ui_only": 1, "refuse": 15},
}


def build_fixture_rapport():
    """Rapport de résolution des fixtures contre la table P0."""
    from yourcut.catalogue.resolution_matrice.resolution import (
        resolve_matrice,
    )
    return resolve_matrice([row for row, *_ in FIXTURE_ROWS],
                           alias_table=build_fixture_table())
