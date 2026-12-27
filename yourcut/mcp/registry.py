"""Registre canonique gelé des outils ``yourcut.*`` (P0-7, 2026-12-21).

Décisions appliquées (options recommandées approuvées par Nlox) :

- **Cœur 72 exact** : ``38 + A–D 12 + E 19 + normalisation 1 + H 2``.
  Collaboration, lots I/K et système/intégration sont **hors cœur**,
  budgétés à part, jamais absorbés dans les 72.
- **Gel des noms** : convention plate
  ``yourcut.<objet singulier>[_<qualificatif>]_<verbe final>``, verbe
  fermé, suffixe ``_plan`` banni, ``_restore`` réservé aux archives,
  une valeur (codec, format, plateforme) = un argument ``enum``,
  jamais un outil. Alias de migration jamais exposés au MCP.
- **Compteur honnête strict** : un statut ``disponible_prouvee_ia``
  de la matrice n'est valide que si chaque outil cité est un outil
  **branché** du serveur local réel (pas déclaré-non-branché, pas un
  alias, pas un nom proposé). Voir :func:`valider_matrice`.

Ce module est le registre du produit (pas un prototype de catalogue) :
:func:`valider_serveur_reel` le confronte aux specs réelles de
``yourcut.mcp.server`` / ``yourcut.core.read_tools``. Il ne déploie
rien. Vagues 1+2+3 (tâche 6/6b/6c, 2026-12-21) + vitesse +
vague 4 + titres + job_priority_set + publish_* (2026-12-22) :
34 des 34 canoniques sont branchés par les adaptateurs
``yourcut.mcp.registry_tools`` et exposés dans ``tools/list`` du
serveur local (lecture dont scopes/mètres mesurés et publish_list
lu au journal du bundle ; écritures moteurs/parseurs/stores réels
en approbation renforcée signée, captions/voix seulement si
provisionnés par l'hôte ; ``clip_speed_set``/``text_update`` en
plan approuvé ; ``job_priority_set`` en file de jobs).
Publication honnête sans connecteur ni step-up (P1-10 A) :
``publish_create`` prépare un paquet local approuvé
(``published=false``, envoi manuel), ``publish_metric_get``/
``publish_update``/``publish_cancel`` refusent
``connector_unavailable`` avant toute approbation. Aucune
publication réelle. ``yourcut.*`` rejoindra le MCP Quantum unique
en toute dernière étape.

Plafond dur : 130 outils au total (cœur + hors-cœur ; 120 jusqu'au
2026-12-26, relevé à 130 le 2026-12-26 pour les 10 outils des
7 modes unifiés demandés par Mahmoudi, budget hors_modes). Cible
maturité ~103. Aucun nouvel enregistrement hors de ce registre : tout nom
absent d'ici est refusé par :func:`valider_enregistrement`.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

__all__ = [
    "ENTREES", "ALIAS", "BUDGETS_HORS_COEUR", "PLAFOND_DUR",
    "BRANCHES_CANONIQUES", "BRANCHES_HORS_COEUR",
    "FORMULE_COEUR", "Entree", "compteur", "valider_registre",
    "valider_serveur_reel", "valider_enregistrement",
    "valider_matrice", "resoudre_alias", "main",
]

# Intégration vague50 (2026-12-27) : plafond relevé du nombre exact
# d'outils ajoutés par les lots fusionnés, aucun outil perdu :
# 129 + 2 workspace (wave02) + 1 timeline_sync (lot06)
# + 7 automation (lot21/w08) + 8 wave12 (w12)
# + 1 transcript (w13) + 1 library_list (w17)
# + 18 scene3d/DNx (lot18/w18) = 167, + 2 interpolation
# (lot wave5 interp649, IDs 649/650) = 169.
PLAFOND_DUR = 169
FORMULE_COEUR = "72 = 38 + 12 + 19 + 1 + 2"
# Caps hors cœur (jamais dans les 72) : I ≤ 5 (P2-9 asset_scene_list,
# 2026-12-22, après music + 3 QA P0-3), K ≤ 2,
# collaboration 0 (ui_only, défaut) ou 13 (opt-in), système ≤ 2.
BUDGETS_HORS_COEUR = {"i": 5, "k": 2, "collab": 13, "systeme": 2,
                      "audio": 6,  # SoundCraft DAW 2026-12-23
                      "texte": 2,  # text_list/text_get vague 2
                      "proxy": 3,  # asset_proxy_* L15 2026-12-23
                      # Multicam L16 : create/get branchés, budget 4
                      # (réserve switch/preview, jamais dans les 72).
                      # 4 -> 2 le 2026-12-27 : réserve switch/preview
                      # réallouée au budget medias ci-dessous, plafond
                      # dur 130 inchangé.
                      "multicam": 2,
                      "lottie": 2,  # L18 lottie_import/export
                      # Audit MCP unique 2026-12-26 (demande Mahmoudi :
                      # chaque commande YourCut utilisable via le MCP) :
                      # surfaces CLI réelles sans outil (communauté,
                      # dépôts, crédits/preuves, stock, sources).
                      "cli": 8,
                      # 7 modes unifiés (2026-12-26, demande
                      # Mahmoudi : un seul logiciel, Montage
                      # central, export dans chaque mode, MCP
                      # partout) : les 10 commandes du noyau
                      # unifié branchées par modes_tools.
                      "modes": 10,
                      # Organisation médias + analyse timeline
                      # (2026-12-27, demande Mahmoudi : chaque
                      # fonctionnalité utilisable via le MCP).
                      "medias": 3,
                      # Espace de travail wave02 (2026-12-27).
                      "workspace": 2,
                      # Timeline sync/multicam lot06 (1 outil,
                      # plafond dur 130 atteint).
                      "timeline_sync": 1,
                      # Lot21 automatisation (IDs 1002,1014,
                      # 1016-1018,1020,1025, extra_tools).
                      "automation": 7,
                      # Lot 12 texte/couleur/audio (2026-12-27).
                      "wave12": 8,
                      # Transcription/monitoring wave50 lot13
                      # (2026-12-27) : 1 outil, plafond 130 atteint.
                      "transcript": 1,
                      # Scene 3D + DNxHD/DNxHR (lot 18).
                      "scene3d": 18,
                      # Interpolation d'images (wave5 interp649,
                      # IDs 649/650, interpolation_tools).
                      "interpolation": 2}

READ = "quantum:yourcut:read"
WRITE = "quantum:yourcut:write"

# Verbes finaux fermés pour tout nom NOUVEAU. Les 38 hérités sont
# gelés tels quels (exceptions historiques, jamais renommés).
VERBES = frozenset({
    "get", "list", "create", "update", "set", "apply", "preview",
    "generate", "synthesize", "check", "cancel", "delete", "import",
    "export",  # L18 lottie_export
    "revoke", "acquire", "release", "decide",  # collaboration (plan §5.3)
    "search",  # stock_search (audit MCP 2026-12-26)
    "restore",  # archives seulement, voir valider_registre
})
# Noms du plan gelés tels quels malgré un verbe hors liste.
EXCEPTIONS_VERBE = frozenset({
    "render_estimate_size", "render_estimate_time",
    "music_analyze",  # hors cœur I, demande Nlox 2026-12-21
    "qa_sync",  # hors cœur I, P0-3 edit Gojo 2026-12-22
    # L15 proxies (noms du plan agent-12/13, gelés tels quels) :
    # status = lecture d'état (comme render_status hérité),
    # toggle = bascule de mode projet, pas un _set d'asset.
    "asset_proxy_status", "asset_proxy_toggle",
    # Lots médias/timeline 2026-12-27 (noms du plan préparé).
    "media_organize", "timeline_analyze",
    # Lot21 automatisation : noms du plan matrice gelés tels quels.
    "shortcuts_validate", "automation_organize_plan",
    "automation_backup_policy", "automation_workflow_validate",
    # Lot 12 : noms du plan matrice gelés tels quels.
    "text_preset_save", "color_correction_track",
    "color_grade_versions", "audio_voice_record",
    "audio_multitrack_record", "audio_video_sync",
})


@dataclass(frozen=True)
class Entree:
    nom: str            # sans préfixe, ex. "project_create"
    zone: str           # base|ad|e|normalisation|h|hors_k|hors_systeme|hors_collab
    statut: str         # branche|declare_non_branche|canonique|candidat_hors_coeur
    scope: str
    vague: str          # propriétaire / lot

    @property
    def nom_complet(self) -> str:
        return f"yourcut.{self.nom}"

    @property
    def registered(self) -> bool:
        return self.statut in ("branche", "declare_non_branche")

    @property
    def coeur(self) -> bool:
        return self.zone in ("base", "ad", "e", "normalisation", "h")


def _e(nom, zone, statut, scope, vague):
    return Entree(nom, zone, statut, scope, vague)


# --- Base 38 : outils réels du serveur local (tools/list), gelés. ---
# 38 branchés (dont asset_import, transition_set/keyframe_set, et
# voice_generate/render_create/export_interchange routés par le
# serveur en approbation renforcée, exposés au MCP Quantum unique
# le 2026-12-23).
_BASE_READ = [
    "project_list", "project_get", "timeline_get", "asset_list",
    "asset_probe", "effect_catalog", "transition_catalog",
    "history_list", "render_status", "qa_report", "preview_frame",
    "preview_contact_sheet", "audio_waveform", "captions_get",
    "job_status", "job_list",
]
_BASE_WRITE_BRANCHES = [
    "plan_preview", "project_create", "asset_import",
    "timeline_apply_operations",
    "clip_split", "clip_trim", "clip_move", "transition_set",
    "effect_add", "effect_update", "keyframe_set",
    "audio_mix_update", "captions_update",
    "color_update", "history_undo", "history_redo",
    "project_snapshot", "job_start", "job_cancel",
    "voice_generate", "render_create", "export_interchange",
]
_BASE_DECLARE_NON_BRANCHES: list = []

# --- A–D 12 (8 canoniques du gel + 4 conformes inchangés). ---
_AD = [
    ("text_update", WRITE, "A"), ("clip_speed_set", WRITE, "A"),
    ("color_scope_list", READ, "B"), ("lut_list", READ, "B"),
    ("lut_diff_get", READ, "B"), ("lut_apply", WRITE, "B"),
    ("color_match_apply", WRITE, "B"),
    ("audio_meter_list", READ, "C"),
    ("audio_ducking_create", WRITE, "C"),
    ("audio_dialogue_restore_create", WRITE, "C"),
    ("template_list", READ, "D"),
    ("template_render_create", WRITE, "D"),
]

# --- E 19 = export/rendu/jobs 9 + publication 7 + QA 3. ---
_E = [
    ("render_estimate_size", READ, "E-export"),
    ("render_estimate_time", READ, "E-export"),
    ("render_batch_create", WRITE, "E-export"),
    ("export_preview", READ, "E-export"),
    ("interchange_import", WRITE, "E-export"),
    ("preset_list", READ, "E-export"),
    ("preset_create", WRITE, "E-export"),
    ("preset_delete", WRITE, "E-export"),
    ("job_priority_set", WRITE, "E-export"),
    ("publish_create", WRITE, "E-publication"),
    ("publish_list", READ, "E-publication"),
    ("publish_metric_get", READ, "E-publication"),  # singulier gelé
    ("publish_update", WRITE, "E-publication"),
    ("publish_cancel", WRITE, "E-publication"),
    ("publish_metadata_generate", WRITE, "E-publication"),
    ("thumbnail_generate", WRITE, "E-publication"),
    ("qa_check", READ, "E-qa"),
    ("qa_file_check", READ, "E-qa"),
    ("qa_catalog_list", READ, "E-qa"),
]

# --- Normalisation 1 : nom gelé ici (candidat proposé au gel par
# plan-synthese-v3, propriétaire C ; job produisant un asset = _create,
# même convention que audio_ducking_create). Mesure par qa_check (E). ---
_NORMALISATION = [("audio_normalize_create", WRITE, "C-normalisation")]

# --- H 2. ---
_H = [
    ("captions_generate", WRITE, "H"),
    ("voice_synthesize", WRITE, "H"),
]

# --- Hors cœur : noms réservés pour anti-doublon, jamais comptés
# dans les 72, non enregistrés. I (≤4) n'a pas de noms gelés. ---
_HORS = [
    ("music_analyze", "hors_i", READ, "I-musique"),
    # P0-3 (2026-12-22) : QA sync/freeze/planche, budget I.
    ("qa_sync", "hors_i", READ, "I-qa"),
    ("qa_freeze_check", "hors_i", READ, "I-qa"),
    ("qa_contact_sheet_generate", "hors_i", READ, "I-qa"),
    # P2-9 (2026-12-22) : scènes/meilleurs segments, budget I 5/5.
    ("asset_scene_list", "hors_i", READ, "I-scenes"),
    # SoundCraft DAW (2026-12-23, demande Nlox) : édition pro
    # musique/son pour IA, hors cœur audio (budget 6).
    ("audio_session_get", "hors_audio", READ, "audio-soundcraft"),
    ("audio_plugin_list", "hors_audio", READ, "audio-soundcraft"),
    ("audio_command_list", "hors_audio", READ, "audio-soundcraft"),
    ("audio_session_create", "hors_audio", WRITE, "audio-soundcraft"),
    ("audio_session_update", "hors_audio", WRITE, "audio-soundcraft"),
    ("audio_bounce_create", "hors_audio", WRITE, "audio-soundcraft"),
    # Texte (vague 2, intégrateur) : lecture dédiée des titres,
    # cœur filmcraft_text_ops, hors cœur texte (budget 2).
    ("text_list", "hors_texte", READ, "texte-vague2"),
    ("text_get", "hors_texte", READ, "texte-vague2"),
    # Proxies natifs bundle (L15, 2026-12-23) : compteur dispatch
    # 85 -> 88 signalé, cœur 72 inchangé, budget hors_proxy 3.
    ("asset_proxy_status", "hors_proxy", READ, "proxy-lot1"),
    ("asset_proxy_create", "hors_proxy", WRITE, "proxy-lot1"),
    ("asset_proxy_toggle", "hors_proxy", WRITE, "proxy-lot1"),
    # Multicam (L16, après proxies L15) : sync audio + timeline
    # aplatie bundle natif, hors cœur multicam (budget 4).
    ("multicam_create", "hors_multicam", WRITE, "multicam-L16"),
    ("multicam_get", "hors_multicam", READ, "multicam-L16"),
    # Lottie type (L18, 2026-12-23) : import/export EffectCraft en
    # approbation renforcee, hors coeur (budget 2).
    ("lottie_import", "hors_lottie", WRITE, "lottie"),
    ("lottie_export", "hors_lottie", WRITE, "lottie"),
    # Surfaces CLI réelles branchées MCP (audit 2026-12-26).
    ("community_item_list", "hors_cli", READ, "cli-communaute"),
    ("community_item_get", "hors_cli", READ, "cli-communaute"),
    ("asset_deposit_list", "hors_cli", READ, "cli-import"),
    ("asset_credit_get", "hors_cli", READ, "cli-import"),
    ("asset_proof_get", "hors_cli", READ, "cli-import"),
    ("stock_search", "hors_cli", READ, "cli-stock"),
    ("stock_import_create", "hors_cli", WRITE, "cli-stock"),
    ("source_catalog_list", "hors_cli", READ, "cli-sources"),
    # 7 modes unifiés (2026-12-26) : commandes du noyau unifié
    # (web/core.js) sous noms plats canoniques, modes_tools.
    ("mode_list", "hors_modes", READ, "modes-7"),
    ("mode_set", "hors_modes", WRITE, "modes-7"),
    ("project_unified_get", "hors_modes", READ, "modes-7"),
    ("clip_create", "hors_modes", WRITE, "modes-7"),
    ("clip_update", "hors_modes", WRITE, "modes-7"),
    ("clip_delete", "hors_modes", WRITE, "modes-7"),
    ("template_unified_list", "hors_modes", READ, "modes-7"),
    ("template_apply", "hors_modes", READ, "modes-7"),
    ("template_montage_create", "hors_modes", WRITE, "modes-7"),
    ("export_format_list", "hors_modes", READ, "modes-7"),
    # Organisation médias + analyse timeline (2026-12-27,
    # media_tools) : écriture approuvée persistée au bundle,
    # lecture d'analyse (timecode/vides/chevauchements/synchro).
    ("media_organize", "hors_medias", WRITE, "medias-20261227"),
    ("timeline_analyze", "hors_medias", READ, "medias-20261227"),
    # Espace de travail (2026-12-27, workspace_tools) : état
    # persistant fenêtres/espaces/panneaux/modes/raccourcis/prefs.
    ("workspace_get", "hors_workspace", READ, "workspace-wave02"),
    ("workspace_set", "hors_workspace", WRITE, "workspace-wave02"),
    # Timeline sync/multicam vague max50 lot06 (IDs 150-162).
    ("timeline_sync_update", "hors_timeline_sync", WRITE,
     "timeline-sync-lot06"),
    # Lot21 automatisation (2026-12-27, extra_tools).
    ("shortcuts_validate", "hors_automation", WRITE, "lot21"),
    ("automation_organize_plan", "hors_automation", WRITE, "lot21"),
    ("automation_backup_policy", "hors_automation", WRITE, "lot21"),
    ("automation_recurring_create", "hors_automation", WRITE, "lot21"),
    ("automation_trigger_create", "hors_automation", WRITE, "lot21"),
    ("automation_workflow_validate", "hors_automation", WRITE, "lot21"),
    ("automation_log_list", "hors_automation", READ, "lot21"),
    # Lot 12 texte/couleur/audio (2026-12-27, extra_tools).
    ("text_preset_save", "hors_wave12", WRITE, "wave12-20261227"),
    ("text_preset_list", "hors_wave12", READ, "wave12-20261227"),
    ("color_correction_track", "hors_wave12", WRITE, "wave12-20261227"),
    ("color_grade_versions", "hors_wave12", WRITE, "wave12-20261227"),
    ("color_grade_version_list", "hors_wave12", READ, "wave12-20261227"),
    ("audio_voice_record", "hors_wave12", WRITE, "wave12-20261227"),
    ("audio_multitrack_record", "hors_wave12", WRITE, "wave12-20261227"),
    ("audio_video_sync", "hors_wave12", WRITE, "wave12-20261227"),
    # Transcription/monitoring (wave50 lot13, ids 551/561-563/
    # 566-568/573) : 1 outil à opérations, transcript_tools.
    ("transcript_update", "hors_transcript", WRITE, "transcript-wave50-13"),
    ("library_list", "hors_medias", READ, "bibliotheque-lot17"),
    ("scene3d_scene_get", "hors_scene3d", READ, "scene3d-lot18"),
    ("scene3d_rotation_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_position_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_scale_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_material_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_texture_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_light_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_camera_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_shadows_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_reflections_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_dof_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_camera_animation_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_object_animation_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_character_animation_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_particles_set", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("scene3d_render_create", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("format_dnxhd_export", "hors_scene3d", WRITE, "scene3d-lot18"),
    ("format_dnxhr_export", "hors_scene3d", WRITE, "scene3d-lot18"),
    # Interpolation d'images (wave5 interp649, IDs 649/650).
    ("frame_interpolation_create", "hors_interpolation", WRITE,
     "interpolation-wave5-649"),
    ("inbetween_frame_generate", "hors_interpolation", WRITE,
     "interpolation-wave5-649"),
    ("marketplace_item_list", "hors_k", READ, "K"),
    ("plugin_list", "hors_k", READ, "K"),
    ("system_capability_list", "hors_systeme", READ, "systeme"),
    ("integration_account_list", "hors_systeme", READ, "systeme"),
] + [
    (nom, "hors_collab", scope, "collab")
    for nom, scope in [
        ("collab_member_update", WRITE), ("collab_permission_check", READ),
        ("collab_member_list", READ), ("comment_create", WRITE),
        ("comment_list", READ), ("comment_update", WRITE),
        ("share_link_create", WRITE), ("share_link_list", READ),
        ("share_link_revoke", WRITE), ("collab_lock_acquire", WRITE),
        ("collab_lock_release", WRITE), ("collab_review_create", WRITE),
        ("collab_review_decide", WRITE),
    ]
]

# Vagues 1+2+3 tâche 6 + vitesse + vague 4 + titres +
# job_priority_set + publish_* (2026-12-22) : 34 canoniques
# branchés par registry_tools (lecture + écriture approuvée signée
# renforcée dont publish_create en paquet local + plan + file de
# jobs + publish_update/cancel en refus sans connecteur).
# Doit égaler
# registry_tools.BRANCHED (vérifié par test) ; tout ajout exige
# adaptateur réel + schéma typé + test par outil.
BRANCHES_HORS_COEUR = frozenset({
    "music_analyze", "qa_sync", "qa_freeze_check",
    "qa_contact_sheet_generate", "asset_scene_list",
    "audio_session_get", "audio_plugin_list", "audio_command_list",
    "audio_session_create", "audio_session_update",
    "audio_bounce_create", "text_list", "text_get",
    "asset_proxy_status", "asset_proxy_create",
    "asset_proxy_toggle", "multicam_create", "multicam_get",
    "lottie_import", "lottie_export",
    # Audit MCP unique 2026-12-26 : les 17 candidats hors cœur
    # (collab 13 + K 2 + système 2) et les 8 surfaces CLI sont
    # branchés pour de vrai (extra_tools, magasin local).
    "collab_member_list", "collab_member_update",
    "collab_permission_check", "comment_create", "comment_list",
    "comment_update", "share_link_create", "share_link_list",
    "share_link_revoke", "collab_lock_acquire", "collab_lock_release",
    "collab_review_create", "collab_review_decide",
    "marketplace_item_list", "plugin_list",
    "system_capability_list", "integration_account_list",
    "community_item_list", "community_item_get",
    "asset_deposit_list", "asset_credit_get", "asset_proof_get",
    "stock_search", "stock_import_create", "source_catalog_list",
    # 7 modes unifiés (2026-12-26, modes_tools).
    "mode_list", "mode_set", "project_unified_get", "clip_create",
    "clip_update", "clip_delete", "template_unified_list",
    "template_apply", "template_montage_create",
    "export_format_list",
    # Organisation médias + analyse timeline (2026-12-27).
    "media_organize", "timeline_analyze",
    # Espace de travail wave02 (2026-12-27).
    "workspace_get", "workspace_set",
    "timeline_sync_update",
    # Lot21 automatisation (2026-12-27).
    "shortcuts_validate", "automation_organize_plan",
    "automation_backup_policy", "automation_recurring_create",
    "automation_trigger_create", "automation_workflow_validate",
    "automation_log_list",
    # Lot 12 texte/couleur/audio (2026-12-27).
    "text_preset_save", "text_preset_list",
    "color_correction_track", "color_grade_versions",
    "color_grade_version_list", "audio_voice_record",
    "audio_multitrack_record", "audio_video_sync",
    # Transcription/monitoring wave50 lot13 (transcript_tools).
    "transcript_update", "library_list",
    # Scene 3D + DNx (lot 18, 2026-12-27).
    "scene3d_scene_get", "scene3d_rotation_set", "scene3d_position_set", "scene3d_scale_set", "scene3d_material_set", "scene3d_texture_set", "scene3d_light_set", "scene3d_camera_set", "scene3d_shadows_set", "scene3d_reflections_set", "scene3d_dof_set", "scene3d_camera_animation_set", "scene3d_object_animation_set", "scene3d_character_animation_set", "scene3d_particles_set", "scene3d_render_create", "format_dnxhd_export", "format_dnxhr_export",
    # Interpolation d'images (wave5 interp649, IDs 649/650).
    "frame_interpolation_create", "inbetween_frame_generate"})
# Hors-coeur exposes en specs d'action serveur (patron asset_import),
# pas en specs canoniques registry_tools : parite serveur ci-dessous.
ACTION_HORS_COEUR = frozenset({
    "lottie_import", "lottie_export",
    # Specs d'action extra_tools (pas registry_tools) : même patron.
    "collab_member_list", "collab_member_update",
    "collab_permission_check", "comment_create", "comment_list",
    "comment_update", "share_link_create", "share_link_list",
    "share_link_revoke", "collab_lock_acquire", "collab_lock_release",
    "collab_review_create", "collab_review_decide",
    "marketplace_item_list", "plugin_list",
    "system_capability_list", "integration_account_list",
    "community_item_list", "community_item_get",
    "asset_deposit_list", "asset_credit_get", "asset_proof_get",
    "stock_search", "stock_import_create", "source_catalog_list",
    # Specs d'action modes_tools (pas registry_tools).
    "mode_list", "mode_set", "project_unified_get", "clip_create",
    "clip_update", "clip_delete", "template_unified_list",
    "template_apply", "template_montage_create",
    "export_format_list",
    # Specs d'action media_tools (pas registry_tools).
    "media_organize", "timeline_analyze",
    # Specs d'action workspace_tools (pas registry_tools).
    "workspace_get", "workspace_set",
    "timeline_sync_update",
    # Specs d'action extra_tools lot21 automatisation.
    "shortcuts_validate", "automation_organize_plan",
    "automation_backup_policy", "automation_recurring_create",
    "automation_trigger_create", "automation_workflow_validate",
    "automation_log_list",
    # Specs d'action extra_tools lot 12 (pas registry_tools).
    "text_preset_save", "text_preset_list",
    "color_correction_track", "color_grade_versions",
    "color_grade_version_list", "audio_voice_record",
    "audio_multitrack_record", "audio_video_sync",
    # Spec d'action transcript_tools (pas registry_tools).
    "transcript_update", "library_list",
    # Scene 3D + DNx (lot 18, 2026-12-27).
    "scene3d_scene_get", "scene3d_rotation_set", "scene3d_position_set", "scene3d_scale_set", "scene3d_material_set", "scene3d_texture_set", "scene3d_light_set", "scene3d_camera_set", "scene3d_shadows_set", "scene3d_reflections_set", "scene3d_dof_set", "scene3d_camera_animation_set", "scene3d_object_animation_set", "scene3d_character_animation_set", "scene3d_particles_set", "scene3d_render_create", "format_dnxhd_export", "format_dnxhr_export",
    # Interpolation d'images (wave5 interp649, IDs 649/650).
    "frame_interpolation_create", "inbetween_frame_generate"})
BRANCHES_CANONIQUES = frozenset({
    "template_list", "preset_list", "qa_catalog_list", "qa_check",
    "qa_file_check", "render_estimate_size", "render_estimate_time",
    "export_preview", "lut_list", "lut_diff_get",
    "color_scope_list", "audio_meter_list", "publish_list",
    "audio_ducking_create", "audio_dialogue_restore_create",
    "audio_normalize_create", "thumbnail_generate",
    "render_batch_create",
    "clip_speed_set", "text_update",
    # Vague 4 (2026-12-22).
    "lut_apply", "color_match_apply", "template_render_create",
    "interchange_import", "preset_create", "preset_delete",
    "publish_metadata_generate", "captions_generate",
    "voice_synthesize",
    # File de jobs (2026-12-22).
    "job_priority_set",
    # Publication P1-10 A (2026-12-22) : paquet local + refus
    # explicites sans connecteur, aucune publication réelle.
    "publish_create", "publish_metric_get",
    "publish_update", "publish_cancel",
})


def _statut_canonique(nom: str) -> str:
    return "branche" if nom in BRANCHES_CANONIQUES else "canonique"


ENTREES: tuple[Entree, ...] = tuple(
    [_e(n, "base", "branche", READ, "base") for n in _BASE_READ]
    + [_e(n, "base", "branche", WRITE, "base")
       for n in _BASE_WRITE_BRANCHES]
    + [_e(n, "base", "declare_non_branche", WRITE, "base")
       for n in _BASE_DECLARE_NON_BRANCHES]
    + [_e(n, "ad", _statut_canonique(n), s, v) for n, s, v in _AD]
    + [_e(n, "e", _statut_canonique(n), s, v) for n, s, v in _E]
    + [_e(n, "normalisation", _statut_canonique(n), s, v)
       for n, s, v in _NORMALISATION]
    + [_e(n, "h", _statut_canonique(n), s, v) for n, s, v in _H]
    + [_e(n, z, "branche" if n in BRANCHES_HORS_COEUR else "candidat_hors_coeur", s, v) for n, z, s, v in _HORS]
)

# Alias de migration matrice/docs : jamais exposés au MCP, jamais un
# outil, cible canonique directe. Valeur = (cible, arguments imposés).
ALIAS: Mapping[str, tuple[str, Mapping[str, Any]]] = {
    "scope_read": ("color_scope_list", {}),
    "scope_probe": ("color_scope_list", {}),
    "lut_compare": ("lut_diff_get", {}),
    "lut_probe": ("lut_diff_get", {}),
    "color_match_shots": ("color_match_apply", {}),
    "audio_meters_read": ("audio_meter_list", {}),
    "audio_ducking": ("audio_ducking_create", {}),
    "audio_dialogue_restore": ("audio_dialogue_restore_create", {}),
    "template_catalog": ("template_list", {}),
    "template_render": ("template_render_create", {}),
    "publish_metrics_get": ("publish_metric_get", {}),
    "project_open": ("project_get", {}),
    "media_missing_report": ("qa_report", {}),
    "audio.normalize": ("audio_normalize_create", {}),
    "export_h264": ("render_create", {"video_codec": "h264"}),
    "export_hevc": ("render_create", {"video_codec": "hevc"}),
    "export_av1": ("render_create", {"video_codec": "av1"}),
}

_PAR_NOM = {e.nom: e for e in ENTREES}
_NOM_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
_REF_RE = re.compile(r"yourcut\.([a-z][a-z0-9_.]*)")


def _normaliser(nom: str) -> str:
    """Forme anti-doublon : casse, accents, séparateurs effacés."""
    nfkd = unicodedata.normalize("NFKD", nom)
    ascii_ = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", ascii_.lower())


def _singulier(jeton: str) -> str:
    return jeton[:-1] if jeton.endswith("s") and len(jeton) > 3 else jeton


def compteur(lignes_matrice: Optional[Iterable[Mapping]] = None) -> dict:
    """Compteur honnête : jamais un total sans sa formule."""
    zones = Counter(e.zone for e in ENTREES if e.coeur)
    coeur = sum(zones.values())
    hors = Counter(e.zone for e in ENTREES if not e.coeur)
    resultat = {
        "formule": FORMULE_COEUR,
        "coeur": coeur,
        "zones": {z: zones.get(z, 0) for z in
                  ("base", "ad", "e", "normalisation", "h")},
        "branche_reel": sum(1 for e in ENTREES if e.statut == "branche"),
        "branche_base": sum(1 for e in ENTREES
                            if e.statut == "branche"
                            and e.zone == "base"),
        "branche_canonique": sum(1 for e in ENTREES
                                 if e.statut == "branche" and e.coeur
                                 and e.zone != "base"),
        "branche_hors_coeur": sum(1 for e in ENTREES
                                  if e.statut == "branche"
                                  and not e.coeur),
        "declare_non_branche": sum(
            1 for e in ENTREES if e.statut == "declare_non_branche"),
        "canonique_non_enregistre": sum(
            1 for e in ENTREES if e.statut == "canonique"),
        "hors_coeur_reserve": dict(hors),
        "budgets_hors_coeur": dict(BUDGETS_HORS_COEUR),
        "plafond_dur": PLAFOND_DUR,
        "total_max_possible": coeur + sum(BUDGETS_HORS_COEUR.values()),
    }
    if lignes_matrice is not None:
        statuts = Counter(str(r.get("status")) for r in lignes_matrice)
        resultat["matrice_statuts"] = dict(sorted(statuts.items()))
        resultat["prouvees_ia"] = statuts.get("disponible_prouvee_ia", 0)
    return resultat


def valider_registre(entrees=ENTREES, alias=ALIAS) -> list[str]:
    """Erreurs du registre lui-même (vide = gel cohérent)."""
    erreurs: list[str] = []
    noms = [e.nom for e in entrees]
    for nom, n in Counter(noms).items():
        if n > 1:
            erreurs.append(f"doublon_exact:{nom}")
    vus: dict[str, str] = {}
    for nom in noms:
        cle = _normaliser(nom)
        if cle in vus and vus[cle] != nom:
            erreurs.append(f"doublon_normalise:{vus[cle]}~{nom}")
        vus[cle] = nom
    # Quasi-homonymes : mêmes jetons réordonnés ou singulier/pluriel.
    signatures: dict[tuple, str] = {}
    for nom in noms:
        sig = tuple(sorted(_singulier(t) for t in nom.split("_")))
        if sig in signatures and signatures[sig] != nom:
            erreurs.append(f"quasi_homonyme:{signatures[sig]}~{nom}")
        signatures[sig] = nom
    zones = Counter(e.zone for e in entrees if e.coeur)
    attendu = {"base": 38, "ad": 12, "e": 19, "normalisation": 1, "h": 2}
    if dict(zones) != attendu:
        erreurs.append(f"composition_coeur:{dict(zones)}!={attendu}")
    if sum(zones.values()) != 72:
        erreurs.append(f"coeur!=72:{sum(zones.values())}")
    hors = Counter(e.zone for e in entrees if not e.coeur)
    caps = {"hors_i": 5, "hors_k": 2, "hors_systeme": 2,
            "hors_collab": 13, "hors_audio": 6, "hors_texte": 2,
            "hors_proxy": 3, "hors_multicam": 4, "hors_lottie": 2,
            "hors_cli": 8, "hors_modes": 10, "hors_medias": 3,
            "hors_workspace": 2,
            "hors_timeline_sync": 1,
            "hors_automation": 7,
            "hors_wave12": 8,
            "hors_transcript": 1,
            "hors_scene3d": 18,
            "hors_interpolation": 2}
    for zone, cap in caps.items():
        if hors.get(zone, 0) > cap:
            erreurs.append(f"hors_coeur_hors_cap:{zone}={hors[zone]}>{cap}")
    if len(entrees) > PLAFOND_DUR:
        erreurs.append(f"plafond_depasse:{len(entrees)}>{PLAFOND_DUR}")
    for e in entrees:
        if not _NOM_RE.match(e.nom):
            erreurs.append(f"nom_invalide:{e.nom}")
        if e.scope not in (READ, WRITE):
            erreurs.append(f"scope_invalide:{e.nom}:{e.scope}")
        if e.zone == "base":
            continue  # hérités gelés tels quels
        if e.nom.endswith("_plan") and e.nom not in EXCEPTIONS_VERBE:
            erreurs.append(f"suffixe_plan_banni:{e.nom}")
        verbe = e.nom.rsplit("_", 1)[-1]
        if verbe not in VERBES and e.nom not in EXCEPTIONS_VERBE:
            erreurs.append(f"verbe_hors_liste:{e.nom}")
        if verbe == "restore" and not e.nom.endswith("_archive_restore"):
            erreurs.append(f"restore_non_archive:{e.nom}")
    connus = set(noms)
    for source, (cible, _args) in alias.items():
        if source in connus:
            erreurs.append(f"alias_masque_canonique:{source}")
        if cible not in connus:
            erreurs.append(f"alias_cible_inconnue:{source}->{cible}")
        if cible in alias:
            erreurs.append(f"alias_chaine:{source}->{cible}")
        if _normaliser(source) in {_normaliser(n) for n in connus}:
            erreurs.append(f"alias_doublon_normalise:{source}")
    return erreurs


def valider_serveur_reel() -> list[str]:
    """Confronte la base 38 aux specs réelles du serveur local.

    Import paresseux : le serveur n'importe pas le registre (aucun
    cycle), le registre vérifie le serveur.
    """
    from yourcut.core.read_tools import tool_specs
    from yourcut.mcp.server import (
        CANONICAL_TOOL_SPECS, JOB_READ_SPECS, WRITE_TOOL_SPECS)

    reels = {}
    for spec in list(tool_specs()) + list(JOB_READ_SPECS) \
            + list(WRITE_TOOL_SPECS):
        reels[spec["name"].removeprefix("yourcut.")] = spec
    canoniques_reels = {
        spec["name"].removeprefix("yourcut."): spec
        for spec in CANONICAL_TOOL_SPECS}
    # Parité canonique exacte (durcissement tâche 6c) : le serveur
    # expose exactement les branchés du registre, scope aligné.
    if set(canoniques_reels) != (set(BRANCHES_CANONIQUES)
                                 | (set(BRANCHES_HORS_COEUR)
                                    - set(ACTION_HORS_COEUR))):
        erreurs_parite = [
            f"canoniques_serveur!={sorted(BRANCHES_CANONIQUES | BRANCHES_HORS_COEUR)}:"
            f"{sorted(canoniques_reels)}"]
    else:
        erreurs_parite = []
    for nom, spec in canoniques_reels.items():
        entree = _PAR_NOM.get(nom)
        if entree is not None and spec.get("scope") != entree.scope:
            erreurs_parite.append(
                f"scope_canonique_divergent:{nom}:"
                f"{spec.get('scope')}!={entree.scope}")
    erreurs: list[str] = list(erreurs_parite)
    base = {e.nom: e for e in ENTREES if e.zone == "base"}
    branches = {e.nom for e in ENTREES if e.registered}
    for nom in sorted(set(reels) - branches):
        erreurs.append(f"serveur_hors_registre:yourcut.{nom}")
    for nom in sorted(set(base) - set(reels)):
        erreurs.append(f"registre_absent_serveur:yourcut.{nom}")
    for nom, entree in base.items():
        spec = reels.get(nom)
        if spec is None:
            continue
        scope_reel = spec.get("_meta", {}).get("quantum/scope") \
            or spec.get("scope")
        if scope_reel and scope_reel != entree.scope:
            erreurs.append(
                f"scope_divergent:{nom}:{scope_reel}!={entree.scope}")
        if not entree.registered:
            erreurs.append(f"base_non_enregistree:{nom}")
    for e in ENTREES:
        if e.zone != "base" and e.nom in reels \
                and e.statut != "branche":
            # Exposer un canonique non branché = survente ; un
            # branché exposé est l'intégration attendue.
            erreurs.append(f"canonique_non_branche_expose:"
                           f"{e.nom_complet}")
        if e.nom in ALIAS and e.nom in reels:
            erreurs.append(f"alias_expose_mcp:{e.nom}")
    for source in ALIAS:
        if source in reels:
            erreurs.append(f"alias_expose_mcp:{source}")
    return erreurs


def valider_enregistrement(nom: str) -> list[str]:
    """Gel : seul un nom canonique du registre peut s'enregistrer."""
    court = nom.removeprefix("yourcut.")
    if court in ALIAS:
        return [f"alias_jamais_enregistre:{nom}->"
                f"yourcut.{ALIAS[court][0]}"]
    entree = _PAR_NOM.get(court)
    if entree is None:
        return [f"nom_hors_registre_gele:{nom}"]
    if entree.registered:
        return [f"deja_enregistre:{nom}"]
    return []


def resoudre_alias(nom: str) -> Optional[tuple[str, dict]]:
    """Résolution interne matrice/docs seulement, jamais un outil."""
    court = nom.removeprefix("yourcut.")
    if court not in ALIAS:
        return None
    cible, args = ALIAS[court]
    return f"yourcut.{cible}", dict(args)


def valider_matrice(lignes: Iterable[Mapping]) -> dict:
    """Anti-doublon + compteur strict sur les lignes de la matrice.

    - id de fonctionnalité en double = erreur ;
    - ligne ``disponible_prouvee_ia`` citant autre chose qu'un outil
      branché réel (alias, déclaré-non-branché, proposé, inconnu)
      = erreur ``prouvee_sur_vendue`` ;
    - les autres références sont classées, pas promues : un nom
      proposé reste proposé tant qu'il n'est pas au registre gelé.
    """
    lignes = list(lignes)
    erreurs: list[str] = []
    ids = Counter(r.get("id") for r in lignes)
    for fid, n in ids.items():
        if n > 1:
            erreurs.append(f"matrice_id_doublon:{fid}")
    classes: Counter = Counter()
    inconnus: Counter = Counter()
    for r in lignes:
        refs = _REF_RE.findall(str(r.get("ai_tool", "")))
        prouvee = r.get("status") == "disponible_prouvee_ia"
        if prouvee and not refs:
            erreurs.append(f"prouvee_sans_outil:id={r.get('id')}")
        for ref in refs:
            ref = ref.rstrip(".")
            entree = _PAR_NOM.get(ref)
            if entree is not None:
                classe = entree.statut
            elif ref in ALIAS:
                classe = "alias"
            else:
                classe = "propose_hors_registre"
                inconnus[ref] += 1
            classes[classe] += 1
            if prouvee and classe != "branche":
                erreurs.append(
                    f"prouvee_sur_vendue:id={r.get('id')}:"
                    f"yourcut.{ref}:{classe}")
    return {
        "ok": not erreurs,
        "erreurs": erreurs,
        "lignes": len(lignes),
        "references_par_classe": dict(sorted(classes.items())),
        "noms_proposes_hors_registre": len(inconnus),
        "compteur": compteur(lignes),
    }


def main() -> int:
    import json
    import pathlib

    erreurs = valider_registre() + valider_serveur_reel()
    racine = pathlib.Path(__file__).resolve().parents[2]
    lignes: list[dict] = []
    for chemin in sorted(
            (racine / "docs/catalogue/agents").glob("agent-*.json")):
        data = json.loads(chemin.read_text(encoding="utf-8"))
        lignes += data if isinstance(data, list) else data.get(
            "features", data.get("entries", []))
    rapport = valider_matrice(lignes)
    print(json.dumps({
        "registre_erreurs": erreurs,
        "matrice_ok": rapport["ok"],
        "matrice_erreurs": rapport["erreurs"],
        "references_par_classe": rapport["references_par_classe"],
        "noms_proposes_hors_registre":
            rapport["noms_proposes_hors_registre"],
        "compteur": rapport["compteur"],
    }, ensure_ascii=False, indent=2))
    return 0 if not erreurs and rapport["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
