"""Fixtures P0 de la table d'alias — lignes §7 tirées des 8 conflits §6.

Les alias sémantiques de ``registre_outils/fixtures_p0.py`` (forme valide
mais absorbée, ou forme invalide résolue par la matrice) sont ici écrits
en lignes structurées ``ancien -> canonique + arguments imposés``, plus
l'exemple §7 ``export.mp4 -> render_create{container:mp4}``.

Deux lignes restent volontairement ``alias_incomplet`` (on ne devine pas) :
``render_estimate`` (P0.1 : taille ou temps, cible ambiguë) et
``checklist`` (P0.6 : phase absente de la fonctionnalité d'origine).
``captions_export``/``export_subtitles`` (P0.4) exigent ``format`` de
l'appel (srt|vtt non devinable). ``qc_montage`` et consorts (P0.2)
imposent ``kind`` ; la ``phase`` discriminante de ``qa_check`` doit venir
de l'appel, sinon résolution bloquée ``alias_incomplet``.
"""
from __future__ import annotations

from yourcut.catalogue.alias_outils.resolution import AliasTable
from yourcut.catalogue.registre_outils.fixtures_p0 import P0_FIXTURES
from yourcut.catalogue.registre_outils.validation import EXISTING_TOOLS

# Canoniques des fixtures : les 38 existants + les noms canoniques
# acceptés des 8 P0 + publish_list (cible P0.6, plan §5.2).
CANONICAL_FIXTURE_TOOLS = tuple(sorted(
    set(EXISTING_TOOLS)
    | {name for fixture in P0_FIXTURES for name in fixture["accepted"]}
    | {"publish_list"}
))

ALIAS_ENTRIES_P0 = (
    # P0.1 — scindé taille/temps : cible ambiguë, incomplet.
    {"alias": "render_estimate", "target": None,
     "incomplete_reason": "P0.1 : render_estimate_size (disque) ou "
                          "render_estimate_time (temps), unité absente de "
                          "la fonctionnalité d'origine"},
    # P0.2 — détections vers qa_check{kind=…}, phase à fournir à l'appel.
    {"alias": "qc_montage", "target": "qa_check",
     "arguments": {"kind": "edit"}},
    {"alias": "compatibility_check", "target": "qa_check",
     "arguments": {"kind": "compatibility"}},
    {"alias": "a11y_audit", "target": "qa_check",
     "arguments": {"kind": "accessibility"}},
    # P0.3 — ETA : render_estimate_time (+ champ eta_ms déclaré de
    # job_status, qui n'est pas un second outil cible de l'alias).
    {"alias": "job_eta_get", "target": "render_estimate_time"},
    # P0.4 — sous-titres vers l'export d'échange, format non devinable.
    {"alias": "captions_export", "target": "export_interchange",
     "required_arguments": ("format",)},
    {"alias": "export_subtitles", "target": "export_interchange",
     "required_arguments": ("format",)},
    # P0.5 — singulier, objet avant verbe.
    {"alias": "jobs_set_priority", "target": "job_priority_set"},
    {"alias": "job_set_priority", "target": "job_priority_set"},
    # P0.6 — checklist sans phase : incomplet ; file de publication.
    {"alias": "checklist", "target": "qa_check",
     "arguments": {"kind": "checklist"},
     "incomplete_reason": "P0.6 : phase (pre_edit|pre_export|pre_publish) "
                          "absente de la fonctionnalité d'origine"},
    {"alias": "publish_queue", "target": "publish_list",
     "arguments": {"status": "queued"}},
    # P0.7 — outils cachés marketplace écrits en toutes lettres.
    {"alias": "marketplace_plugin_list", "target": "marketplace_item_list",
     "arguments": {"kind": "plugin"}},
    {"alias": "marketplace_template_install",
     "target": "marketplace_item_install",
     "arguments": {"kind": "template"}},
    # P0.8 — propriété unique au registre.
    {"alias": "project_archive", "target": "project_archive_create"},
    # §7 — valeur-déguisée-en-outil, ancien nom non plat.
    {"alias": "export.mp4", "target": "render_create",
     "arguments": {"container": "mp4"}},
)

# Cas de résolution : (ancien nom, arguments d'appel, code d'erreur attendu
# ou None, canonique attendu, arguments fusionnés attendus si succès).
ALIAS_CASES_P0 = (
    ("render_estimate", {}, "alias_incomplet", "", None),
    ("qc_montage", {"phase": "pre_export"}, None, "qa_check",
     {"kind": "edit", "phase": "pre_export"}),
    ("qc_montage", {}, "alias_incomplet", "qa_check", None),
    ("compatibility_check", {"phase": "pre_export"}, None, "qa_check",
     {"kind": "compatibility", "phase": "pre_export"}),
    ("a11y_audit", {"phase": "pre_publish"}, None, "qa_check",
     {"kind": "accessibility", "phase": "pre_publish"}),
    ("job_eta_get", {"job_id": "j1"}, None, "render_estimate_time",
     {"job_id": "j1"}),
    ("captions_export", {"format": "srt"}, None, "export_interchange",
     {"format": "srt"}),
    ("captions_export", {}, "alias_incomplet", "export_interchange", None),
    ("export_subtitles", {"format": "vtt"}, None, "export_interchange",
     {"format": "vtt"}),
    ("jobs_set_priority", {"job_id": "j1", "priority": 3}, None,
     "job_priority_set", {"job_id": "j1", "priority": 3}),
    ("job_set_priority", {"job_id": "j1", "priority": 3}, None,
     "job_priority_set", {"job_id": "j1", "priority": 3}),
    ("checklist", {"phase": "pre_export"}, "alias_incomplet", "qa_check",
     None),
    ("publish_queue", {}, None, "publish_list", {"status": "queued"}),
    ("marketplace_plugin_list", {}, None, "marketplace_item_list",
     {"kind": "plugin"}),
    ("marketplace_template_install", {"item_id": "t1"}, None,
     "marketplace_item_install", {"item_id": "t1", "kind": "template"}),
    ("project_archive", {"project_id": "p1"}, None,
     "project_archive_create", {"project_id": "p1"}),
    ("export.mp4", {"project_id": "p1"}, None, "render_create",
     {"project_id": "p1", "container": "mp4"}),
)


def build_fixture_table(mcp_exposed=()):
    """Table P0 validée : aucune erreur, 2 avertissements alias_incomplet."""
    return AliasTable(ALIAS_ENTRIES_P0, CANONICAL_FIXTURE_TOOLS, mcp_exposed)
