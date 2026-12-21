"""Fixtures de résolution matrice v2 — un verdict par statut/règle.

Deux registres :

- ``build_fixture_entries()`` : petit registre couvrant les cinq
  statuts v2 (branche, canonique_v2, canonique_maturite,
  propose_hors_v2, deprecie encore registered) + table d'alias ;
- ``build_p0_entries_v2()`` : les 60 noms des fixtures P0 v1 écrits en
  entrées v2 (38 existants en ``branche``, 22 canoniques P0 en
  ``canonique_v2``) pour la mesure réelle des 1320 lignes à noms
  constants. ``branche`` y est déclaratif (fixtures), pas une preuve
  de branchement MCP réel.
"""
from __future__ import annotations

import copy
from datetime import date

from yourcut.catalogue.alias_outils.fixtures_p0 import (
    ALIAS_ENTRIES_P0, CANONICAL_FIXTURE_TOOLS,
)
from yourcut.catalogue.registre_outils.validation import EXISTING_TOOLS

TODAY = date(2026, 12, 21)


def _entry(name, status, **over):
    base = {
        "branche": dict(palier="v2", enveloppe="existant",
                        proprietaire="fixtures-v2", registered=True),
        "canonique_v2": dict(palier="v2", enveloppe="p0",
                             proprietaire="fixtures-v2", registered=False,
                             justification="argument insuffisant : effet "
                                           "et scope distincts"),
        "canonique_maturite": dict(palier="maturite", enveloppe="systeme",
                                   proprietaire="fixtures-v2",
                                   registered=False,
                                   justification="argument insuffisant"),
        "propose_hors_v2": dict(palier="hors", enveloppe=None,
                                proprietaire="fixtures-v2",
                                registered=False,
                                justification="spéculatif, à prouver",
                                echeance_revue="2027-03-01"),
        "deprecie": dict(palier="hors", enveloppe=None,
                         proprietaire="fixtures-v2", registered=True,
                         remplacant="qa_check"),
    }[status]
    return {"name": name, "status": status, **base, **over}


def build_fixture_entries():
    """Registre v2 minimal valide : 3 branche, 5 canonique_v2,
    1 canonique_maturite, 1 propose, 1 deprecie registered.
    v2_count = 8, plafond_count = 10 (deprecie registered compris)."""
    return [
        _entry("render_create", "branche"),
        _entry("job_list", "branche"),
        _entry("qa_report", "branche"),          # hérité gelé
        _entry("qa_check", "canonique_v2"),
        _entry("asset_import", "canonique_v2"),
        _entry("template_apply", "canonique_v2"),
        _entry("color_denoise_update", "canonique_v2"),
        _entry("color_scope_list", "canonique_v2"),
        _entry("system_capability_list", "canonique_maturite"),
        _entry("lut_remove", "propose_hors_v2"),
        _entry("old_qa_check", "deprecie"),
    ]


FIXTURE_ALIASES_V2 = (
    {"alias": "qc_montage", "target": "qa_check",
     "arguments": {"kind": "edit"}},
    {"alias": "scope_read", "target": "color_scope_list"},
    {"alias": "export.mp4", "target": "render_create",
     "arguments": {"container": "mp4"}},
    {"alias": "render_estimate", "target": None,
     "incomplete_reason": "cible ambiguë taille/temps, non devinée"},
)

# (ligne, catégorie attendue, statut attendu, code d'erreur ou None)
FIXTURE_ROWS_V2 = (
    ({"id": 1, "ai_tool": "yourcut.render_create"}, "registre",
     "branche", None),
    ({"id": 2, "ai_tool": "qa_check"}, "registre", "canonique_v2", None),
    ({"id": 3, "ai_tool": "yourcut.system_capability_list"}, "registre",
     "canonique_maturite", None),
    ({"id": 4, "ai_tool": "lut_remove"}, "registre",
     "propose_hors_v2", None),               # avertissement propose
    ({"id": 5, "ai_tool": "yourcut.qa_report"}, "registre",
     "branche", None),                       # avertissement legacy
    ({"id": 6, "ai_tool": "qc_montage",
      "ai_tool_arguments": {"phase": "pre_export"}}, "alias",
     "canonique_v2", None),
    ({"id": 7, "ai_tool": "yourcut.scope_read"}, "alias",
     "canonique_v2", None),
    ({"id": 8, "ai_tool": "yourcut.export.mp4"}, "alias",
     "branche", None),
    ({"id": 9, "ai_tool": "ui_only"}, "ui_only", "", None),
    ({"id": 10, "ai_tool": "old_qa_check"}, "refuse",
     "deprecie", "deprecated_tool"),
    ({"id": 11, "ai_tool": "yourcut.jobs_list"}, "refuse", "",
     "unknown_tool"),
    ({"id": 12, "ai_tool": "yourcut.project_open (alias propose)"},
     "refuse", "", "free_text"),
    ({"id": 13, "ai_tool": "yourcut.ui_only"}, "refuse", "",
     "invalid_format"),
    ({"id": 14, "ai_tool": "render_estimate"}, "refuse", "",
     "alias_incomplet"),
    ({"id": 15, "ai_tool": "qc_montage"}, "refuse",
     "canonique_v2", "alias_incomplet"),     # phase absente
    ({"id": 16, "ai_tool": "asset_import",
      "ai_tool_arguments": {}}, "refuse", "canonique_v2",
     "missing_discriminant"),
    ({"id": 17, "ai_tool": "asset_import",
      "ai_tool_arguments": {"kind": "lut"}}, "registre",
     "canonique_v2", None),
    ({"id": 18, "ai_tool": "template_apply",
      "ai_tool_arguments": {"kind": "genre"}}, "refuse",
     "canonique_v2", "discriminant_renamed"),
    ({"id": 19, "ai_tool": "color_denoise_update",
      "ai_tool_arguments": {"kind": "chroma"}}, "registre",
     "canonique_v2", None),
    ({"id": 20}, "refuse", "", "missing_ai_tool"),
)

EXPECTED_COUNTERS_V2 = {
    "total": 20,
    "par_categorie": {"registre": 7, "alias": 3, "ui_only": 1,
                      "refuse": 9},
    "par_statut": {"branche": 3, "canonique_maturite": 1,
                   "canonique_v2": 5, "deprecie": 1,
                   "propose_hors_v2": 1},
    "inconnus_distincts": 1,
    "inconnus": {"jobs_list": 1},
}


def build_fixture_rapport_v2():
    from yourcut.catalogue.resolution_matrice_v2.resolution_v2 import (
        resolve_matrice_v2,
    )
    return resolve_matrice_v2(
        [copy.deepcopy(row) for row, *_ in FIXTURE_ROWS_V2],
        build_fixture_entries(), alias_entries=FIXTURE_ALIASES_V2,
        aujourd_hui=TODAY)


def build_p0_entries_v2():
    """60 noms P0 v1 en entrées v2 : 38 branche + 22 canonique_v2,
    v2_count = plafond_count = 60, mcp_names = les 38 branche."""
    entries = []
    for name in CANONICAL_FIXTURE_TOOLS:
        status = "branche" if name in EXISTING_TOOLS else "canonique_v2"
        entries.append(_entry(name, status))
    return entries


P0_ALIASES_V2 = ALIAS_ENTRIES_P0
