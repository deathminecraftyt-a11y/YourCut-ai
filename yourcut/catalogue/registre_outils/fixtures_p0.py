"""Fixtures des 8 conflits P0 du plan §6 — cas de test minimaux du §8.

Chaque fixture décrit la résolution canonique et ce que le validateur doit
accepter/rejeter. ``rejected`` : (nom proposé, code d'erreur attendu).
``accepted`` : noms canoniques valides tels quels. ``aliases`` : noms dont la
forme est valide mais qui sont absorbés sémantiquement (alias du §7, jamais
enregistrés comme outils) — le validateur de noms ne peut pas les rejeter,
c'est le registre/matrice qui les résout. ``calls`` : (outil, arguments,
code attendu ou None si l'appel est valide).
"""
from __future__ import annotations

P0_FIXTURES = (
    {
        "id": "P0.1",
        "title": "render_estimate = disque (878) vs temps (1282) : scindé, "
                 "l'unité vit dans le nom, pas de kind discriminant",
        "accepted": ("render_estimate_size", "render_estimate_time"),
        "rejected": (("render_estimate", "verb_not_closed"),),
        "aliases": {"render_estimate": "render_estimate_size|render_estimate_time"},
        "calls": (),
    },
    {
        "id": "P0.2",
        "title": "qa_report x17, 4 domaines : rapport stocké gelé, détections "
                 "vers qa_check/qa_file_check(kind=…) ; qc banni",
        "accepted": ("qa_report", "qa_check", "qa_file_check", "qa_catalog_list"),
        "rejected": (("qc_montage", "banned_abbreviation"),
                     ("a11y_audit", "banned_abbreviation"),
                     ("qc_check", "banned_abbreviation")),
        "aliases": {"qc_montage": "qa_check{kind:edit}",
                    "compatibility_check": "qa_check{kind:compatibility}",
                    "a11y_audit": "qa_check{kind:accessibility}"},
        "calls": (("qa_check", {"kind": "loudness", "phase": "pre_export"}, None),
                  ("qa_check", {"phase": "pre_export"}, "missing_discriminant")),
    },
    {
        "id": "P0.3",
        "title": "job_status détourné pour l'ETA ; asset_probe étendu en "
                 "silence : ETA vers render_estimate_time + champ eta_ms "
                 "déclaré, extension de schéma déclarée et versionnée",
        "accepted": ("job_status", "render_estimate_time", "asset_probe"),
        "rejected": (("job_eta_get", None),),  # forme valide, voir aliases
        "aliases": {"job_eta_get": "render_estimate_time + job_status.eta_ms"},
        "calls": (),
    },
    {
        "id": "P0.4",
        "title": "export_interchange réclamé pour timecode et import : "
                 "import vers interchange_import, export d'échange seul",
        "accepted": ("export_interchange", "interchange_import"),
        "rejected": (("export_mp4", "value_as_tool"),
                     ("audio_mp3", "value_as_tool"),
                     ("export_youtube", "value_as_tool")),
        "aliases": {"captions_export": "export_interchange{format:srt|vtt}",
                    "export_subtitles": "export_interchange{format:srt|vtt}"},
        "calls": (),
    },
    {
        "id": "P0.5",
        "title": "job_set_priority vs jobs_set_priority : job_priority_set "
                 "seul (singulier, objet avant verbe)",
        "accepted": ("job_priority_set",),
        "rejected": (("jobs_set_priority", "plural_object"),
                     ("job_set_priority", "quasi_homonym")),
        "aliases": {"jobs_set_priority": "job_priority_set",
                    "job_set_priority": "job_priority_set"},
        "calls": (),
        # quasi-homonyme jugé contre le nom canonique déjà au registre
        "existing": ("job_priority_set",),
    },
    {
        "id": "P0.6",
        "title": "checklist 2 phases, review_decide 2 cibles, share_link "
                 "détourné, render_batch hors lot : discriminants "
                 "obligatoires phase/target_type, list/revoke, execution=",
        "accepted": ("share_link_create", "share_link_list", "share_link_revoke",
                     "render_batch_create", "collab_review_create",
                     "collab_review_decide"),
        "rejected": (("checklist", "verb_not_closed"),
                     ("publish_queue", "verb_not_closed"),
                     ("archive_manage", "banned_segment"),
                     ("export_plan", "banned_segment")),
        "aliases": {"checklist": "qa_check{kind:checklist, phase:…}",
                    "publish_queue": "publish_list{status:queued}"},
        "calls": (("qa_check", {"kind": "checklist"}, "missing_discriminant"),
                  ("qa_check", {"kind": "checklist", "phase": "pre_publish"}, None),
                  ("collab_review_create", {}, "missing_discriminant"),
                  ("collab_review_create", {"target_type": "export"}, None),
                  ("collab_review_create", {"target_type": "media"},
                   "invalid_discriminant")),
    },
    {
        "id": "P0.7",
        "title": "Outils cachés derrière les slashs marketplace + ai_tool en "
                 "texte libre : 2 outils explicites kind=…, nom nu seul",
        "accepted": ("marketplace_item_list", "marketplace_item_install"),
        "rejected": (("marketplace list/install", "format"),
                     ("publish_create(platform=youtube)", "format"),
                     ("collab.comment_create", "not_flat"),
                     ("yourcut.collab.comment_create", "not_flat")),
        "aliases": {"marketplace_plugin_list": "marketplace_item_list{kind:plugin}",
                    "marketplace_template_install":
                        "marketplace_item_install{kind:template}"},
        "calls": (("marketplace_item_install", {}, "missing_discriminant"),
                  ("marketplace_item_install", {"kind": "plugin"}, None)),
    },
    {
        "id": "P0.8",
        "title": "Re-propositions 1-90 : propriété unique au registre, "
                 "project_archive devient project_archive_create",
        "accepted": ("plugin_list", "project_duplicate", "project_export",
                     "project_archive_create", "project_archive_list",
                     "project_archive_restore"),
        "rejected": (("project_archive", "verb_not_closed"),
                     ("idees_videos", "french_segment"),
                     ("personnages_list", "french_segment")),
        "aliases": {"project_archive": "project_archive_create"},
        "calls": (),
    },
)
