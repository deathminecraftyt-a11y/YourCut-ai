"""Fixtures v2 par catégorie (formes v1, notes vérifiées sous v2).

Fixtures par catégorie de champ ``ai_tool`` composite.

Formes relevées dans les rapports du catalogue (lecture seule, aucun JSON
réel copié en bloc ni modifié) : simple, pointé, ``+``, ``/`` liste,
suffixe ``get/set``, ``;``, paramètre nu, paramètre parenthésé, note de
statut, alias cité en parenthèse, texte libre après l'outil, invalide.

Chaque cas : ``(raw, canonical, tools, params, note, category)``.
"""

FIXTURES = (
    # simple
    ("yourcut.project_create",
     "project_create", ("project_create",), {}, "", "simple"),
    # pointé (sous-espace effects.*)
    ("yourcut.effects.noise.apply",
     "effects.noise.apply", ("effects.noise.apply",), {}, "", "dotted"),
    # plus : deux outils enchaînés
    ("yourcut.project_template_list + yourcut.project_create_from_template",
     "project_template_list",
     ("project_template_list", "project_create_from_template"),
     {}, "", "plus"),
    # slash liste + note de statut commune
    ("yourcut.history_undo / yourcut.history_redo (existants)",
     "history_undo", ("history_undo", "history_redo"),
     {}, "existants", "slash_list"),
    # suffixe slash développé get/set
    ("yourcut.workspace_layout_get/set (proposé)",
     "workspace_layout_get",
     ("workspace_layout_get", "workspace_layout_set"),
     {}, "proposé", "slash_suffix"),
    # suffixe slash list/install
    ("yourcut.marketplace_plugin_list/install (proposes, bloques)",
     "marketplace_plugin_list",
     ("marketplace_plugin_list", "marketplace_plugin_install"),
     {}, "proposes bloques", "slash_suffix"),
    # point-virgule : second outil + notes des deux segments
    ("yourcut.qa_report (existant); yourcut.audio_loudness_read (propose temps reel)",
     "qa_report", ("qa_report", "audio_loudness_read"),
     {}, "existant ; propose temps reel", "semicolon"),
    # point-virgule : segment sans outil -> note, pas un outil deviné
    ("yourcut.color_update sections.hsl luma (propose); mode luma-only a creer moteur",
     "color_update", ("color_update",),
     {}, "sections.hsl luma ; propose ; mode luma-only a creer moteur",
     "semicolon"),
    # paramètre nu + note
    ("yourcut.workspace_mode_set mode=fullscreen (proposé)",
     "workspace_mode_set", ("workspace_mode_set",),
     {"mode": "fullscreen"}, "proposé", "with_params"),
    # paramètre parenthésé
    ("yourcut.track_add (kind=audio)",
     "track_add", ("track_add",), {"kind": "audio"}, "", "with_params"),
    # paramètre parenthésé sur le second outil d'un plus
    ("yourcut.export_encoders_list + yourcut.export_encoding_plan (preference=hardware)",
     "export_encoders_list",
     ("export_encoders_list", "export_encoding_plan"),
     {"preference": "hardware"}, "", "plus"),
    # paramètre à valeur énumérée + reste en note
    ("yourcut.export_encoding_plan (bitrate_mode=crf|cqp, crf)",
     "export_encoding_plan", ("export_encoding_plan",),
     {"bitrate_mode": "crf|cqp"}, "crf", "with_params"),
    # note de statut seule
    ("yourcut.workspace_panel_resize (proposé)",
     "workspace_panel_resize", ("workspace_panel_resize",),
     {}, "proposé", "with_note"),
    # alias cité en parenthèse : mentioned, pas dans tools
    ("yourcut.project_open (alias propose de yourcut.project_get)",
     "project_open", ("project_open",),
     {}, "alias propose de yourcut.project_get", "with_note"),
    # texte libre après l'outil, + collé non séparateur
    ("yourcut.color_update sections.hsl+hsl_show_mask (propose)",
     "color_update", ("color_update",),
     {}, "sections.hsl+hsl_show_mask ; propose", "with_note"),
    # plus dans une parenthèse : pas un séparateur
    ("yourcut.color_skin_detect (propose, lecture: part peau + teinte moyenne)",
     "color_skin_detect", ("color_skin_detect",),
     {}, "propose lecture: part peau + teinte moyenne", "with_note"),
    # slash dont le second segment cite un outil sans être en tête :
    # mentioned + note, jamais promu dans tools
    ("yourcut.project_create (width=1080,height=1920) / preset propose yourcut.format_preset",
     "project_create", ("project_create",),
     {"width": 1080, "height": 1920},
     "preset propose yourcut.format_preset", "slash_list"),
    # paramètre numérique et booléen typés
    ("yourcut.render_create width=1920 draft=true",
     "render_create", ("render_create",),
     {"width": 1920, "draft": True}, "", "with_params"),
)
