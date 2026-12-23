# YourCut CLI — skill agent

CLI locale YourCut AI by Quantum. Même surface typée que les outils `yourcut.*` du MCP Quantum unique (déploiement en dernière étape). Jamais de commande brute Craft.

Installation : `pip install .` donne la commande `yourcut` (entry point console) ; sans installation, `python3 -m yourcut.cli` depuis le dépôt fait la même chose.

```bash
yourcut --root <bundles> tools list
yourcut --root <bundles> --json call yourcut.project_list --args '{}'
yourcut --root <bundles> approve list
# Montage complet (session : jobs en mémoire du serveur) :
# une session persistante, approbation en processus séparé.
yourcut --root <bundles> --scope quantum:yourcut:read --scope quantum:yourcut:write session
#   -> {"tool": "yourcut.plan_preview", "args": {...}}
#   (l'humain approuve : yourcut --root <bundles> approve approve <plan_id> --hash sha256:<hash exact>)
#   -> {"tool": "yourcut.timeline_apply_operations", "args": {...}}
#   -> {"tool": "yourcut.render_create", "args": {...}, "wait": 600}
# One-shot d'un job seulement : --wait attend la fin.
yourcut --root <bundles> --scope quantum:yourcut:write --wait 600 --json call yourcut.render_create --args '{...}'
```

Plans persistants (P1-6) : `plan_preview` one-shot dépose le plan dans `<root>/.yourcut-mcp/pending/` ; approbation humaine (`approve`, hash exact) puis outil d'écriture one-shot dans un autre processus l'appliquent (expiration 10 min, hash recalculé, rejeu/altération refusés). Les jobs vivent en mémoire du serveur : un job one-shot sans `--wait` meurt avec le processus ; `session` (ou `repl`) pour enchaîner montage + suivi de jobs. Scopes au lancement, défaut lecture seule ; codes de retour 0 ok, 1 refus/erreur, 2 usage.

Cœur gelé : 72 = 38 + 12 + 19 + 1 + 2. Compteur : {"formule": "72 = 38 + 12 + 19 + 1 + 2", "coeur": 72, "zones": {"base": 38, "ad": 12, "e": 19, "normalisation": 1, "h": 2}, "branche_reel": 85, "branche_base": 38, "branche_canonique": 34, "branche_hors_coeur": 13, "declare_non_branche": 0, "canonique_non_enregistre": 0, "hors_coeur_reserve": {"hors_i": 5, "hors_audio": 6, "hors_texte": 2, "hors_k": 2, "hors_systeme": 2, "hors_collab": 13}, "budgets_hors_coeur": {"i": 5, "k": 2, "collab": 13, "systeme": 2, "audio": 6, "texte": 2}, "plafond_dur": 120, "total_max_possible": 102}

| Outil | Statut | Scope | Description |
|---|---|---|---|
| `yourcut.project_list` | branche | `quantum:yourcut:read` | Liste les projets YourCut liés (bundle local). |
| `yourcut.project_get` | branche | `quantum:yourcut:read` | Détail d'un projet : réglages, documents, compteurs, révision. |
| `yourcut.timeline_get` | branche | `quantum:yourcut:read` | Timeline d'un projet : pistes, clips en ticks, transitions, effets et textes du montage (relecture complète avant rendu) |
| `yourcut.asset_list` | branche | `quantum:yourcut:read` | Assets d'un projet (par asset_id, jamais par chemin). |
| `yourcut.asset_probe` | branche | `quantum:yourcut:read` | Probe mesuré à l'import (ffprobe : dimensions, fps, durée, codecs, canaux, rotation/orientation, frames, animé), présenc |
| `yourcut.effect_catalog` | branche | `quantum:yourcut:read` | Catalogue des effets (bundle si présent, sinon intégré). |
| `yourcut.transition_catalog` | branche | `quantum:yourcut:read` | Catalogue des transitions (bundle si présent, sinon intégré). |
| `yourcut.history_list` | branche | `quantum:yourcut:read` | Journal d'opérations du projet (append-only, lecture). |
| `yourcut.render_status` | branche | `quantum:yourcut:read` | État des rendus connus du bundle (aucun rendu lancé). |
| `yourcut.qa_report` | branche | `quantum:yourcut:read` | Rapport QA stocké, sinon contrôles d'intégrité du bundle étiquetés avec unverified explicite. |
| `yourcut.preview_frame` | branche | `quantum:yourcut:read` | Référence (id + hash) de l'aperçu stocké le plus proche ; preview_unavailable si aucun, jamais de rendu en lecture. |
| `yourcut.preview_contact_sheet` | branche | `quantum:yourcut:read` | Référence de planche-contact stockée et aperçus paginés. |
| `yourcut.audio_waveform` | branche | `quantum:yourcut:read` | Peaks de forme d'onde générés à l'import (décodage borné) ou stockés, réduits à buckets ; waveform_unavailable si aucun, |
| `yourcut.captions_get` | branche | `quantum:yourcut:read` | Pistes de sous-titres et cues en ticks, paginés par piste. |
| `yourcut.job_status` | branche | `quantum:yourcut:read` | État d'un job local : statut, progression 0..1, message, eta_s honnête (extrapolée si progression mesurable, sinon null  |
| `yourcut.job_list` | branche | `quantum:yourcut:read` | Liste les jobs locaux récents et les kinds disponibles. |
| `yourcut.plan_preview` | branche | `quantum:yourcut:write` | Prépare un plan d'écriture réel (diff + hash d'approbation) et dépose la demande d'approbation locale (effet de bord : c |
| `yourcut.project_create` | branche | `quantum:yourcut:write` | Crée un projet YourCut (bundle local). Approbation renforcée par approval_request_id : premier appel = demande déposée,  |
| `yourcut.asset_import` | branche | `quantum:yourcut:write` | Enregistre dans le projet un asset déjà déposé par l'utilisateur dans le registre confiné (CLI locale : yourcut import d |
| `yourcut.timeline_apply_operations` | branche | `quantum:yourcut:write` | Applique un lot atomique d'opérations de timeline (un seul pas d'undo). Vague 36 : effect.reorder (effect_order 0..999), |
| `yourcut.clip_split` | branche | `quantum:yourcut:write` | Coupe un clip en deux à at_ms (opération clip.split ; le segment droit garde l'offset source exact de la coupe). Exige u |
| `yourcut.clip_trim` | branche | `quantum:yourcut:write` | Raccourcit/allonge un clip (clip.trim ; start_ms, duration_ms et/ou source_in_ms — source_in_ms avance le point d'entrée |
| `yourcut.clip_move` | branche | `quantum:yourcut:write` | Déplace un clip sur une piste à start_ms (clip.move). Exige un plan approuvé par l'utilisateur (plan_preview avec les mê |
| `yourcut.transition_set` | branche | `quantum:yourcut:write` | Pose/modifie (upsert par transition_id) une transition entre deux clips adjacents de la même piste (transition.set ; dir |
| `yourcut.effect_add` | branche | `quantum:yourcut:write` | Ajoute un effet du catalogue à un clip (effect.add). Paramètres fins valides uniquement pour le kind qui les déclare (vo |
| `yourcut.effect_update` | branche | `quantum:yourcut:write` | Modifie un effet existant (paramètres fins valides uniquement pour le kind qui les déclare, voir effect_catalog ; typed_ |
| `yourcut.keyframe_set` | branche | `quantum:yourcut:write` | Pose/modifie (upsert par propriété+at_ms relatif au début du clip) une image-clé sur une propriété d'effet (keyframe.set |
| `yourcut.audio_mix_update` | branche | `quantum:yourcut:write` | Modifie le gain audio d'un clip en dB (audio.set_gain). Exige un plan approuvé par l'utilisateur (plan_preview avec les  |
| `yourcut.captions_update` | branche | `quantum:yourcut:write` | Crée/modifie (action=set : start_ms, end_ms, text) ou retire (action=remove) un sous-titre (caption.set/remove). Style o |
| `yourcut.color_update` | branche | `quantum:yourcut:write` | Étalonnage couleur d'un clip (effet color créé ou remplacé en lot atomique). Sans paramètre fin : intensity 0..1 legacy  |
| `yourcut.history_undo` | branche | `quantum:yourcut:write` | Annule le dernier lot appliqué (révision monotone). Approbation par approval_request_id, comme project_create. |
| `yourcut.history_redo` | branche | `quantum:yourcut:write` | Refait le dernier lot annulé. Approbation par approval_request_id. |
| `yourcut.project_snapshot` | branche | `quantum:yourcut:write` | Crée un instantané nommé du projet (copie du document maître, jamais d'écrasement). Approbation par approval_request_id. |
| `yourcut.job_start` | branche | `quantum:yourcut:write` | Démarre un job local long (kind allowlisté par le serveur, ex. qa_report) sans bloquer l'appel ; suivre avec job_status, |
| `yourcut.job_cancel` | branche | `quantum:yourcut:write` | Annule un job (coopératif : en file = jamais démarré, en cours = arrêt au prochain point de contrôle, aucun résultat par |
| `yourcut.voice_generate` | branche | `quantum:yourcut:write` | Génère une voix Kokoro locale (voix prédéfinie du catalogue fermé, poids externes provisionnés par l'hôte ; aucun clonag |
| `yourcut.render_create` | branche | `quantum:yourcut:write` | Lance un rendu vidéo local de la timeline (preset du catalogue fermé ou utilisateur user-* de preset_create, CRF recomma |
| `yourcut.export_interchange` | branche | `quantum:yourcut:write` | Exporte un fichier d'échange (OTIO/EDL/FCPXML/SRT/VTT/ASS) dans le bundle (exports/), avec rapport de pertes obligatoire |
| `yourcut.text_update` | branche | `quantum:yourcut:write` | Crée/modifie (action=set : track_id, start_ms, end_ms, text, template_id/position/reveal word_by_word/pop optionnels en  |
| `yourcut.clip_speed_set` | branche | `quantum:yourcut:write` | Pose la vitesse constante rationnelle exacte d'un clip (opération clip.set_speed : speed_num/speed_den réduits, ratio bo |
| `yourcut.color_scope_list` | branche | `quantum:yourcut:read` | Scopes numériques mesurés sur une image d'un asset vidéo/image du projet à at_ms (extraction en mémoire, aucun fichier p |
| `yourcut.lut_list` | branche | `quantum:yourcut:read` | LUT (.cube) présentes comme assets du projet : id, présence locale, hash déclaré, taille. Aucun catalogue global inventé |
| `yourcut.lut_diff_get` | branche | `quantum:yourcut:read` | Différence mesurée entre deux LUT .cube du projet (parseur borné : taille 3D, domaine, écart moyen/max par canal sur les |
| `yourcut.lut_apply` | branche | `quantum:yourcut:write` | Applique une LUT .cube du projet (lut_asset_id) à un asset vidéo/image du projet (ffmpeg lut3d, intensity 0..1 mélangée  |
| `yourcut.color_match_apply` | branche | `quantum:yourcut:write` | Correspondance couleur mesurée entre un asset et un asset de référence du projet : moyenne/écart-type par canal sur imag |
| `yourcut.audio_meter_list` | branche | `quantum:yourcut:read` | Mètres audio mesurés sur un asset audio/vidéo du projet (fenêtre start_ms/duration_ms optionnelle) : pic et RMS par cana |
| `yourcut.audio_ducking_create` | branche | `quantum:yourcut:write` | Mixage ducking sidechain réel (musique sous la voix, moteur ffmpeg du dépôt) + loudnorm mesurée, WAV publié dans le bund |
| `yourcut.audio_dialogue_restore_create` | branche | `quantum:yourcut:write` | Restauration dialogue réelle (passe-haut, anti-hum 50/60 Hz, déclick, réduction de bruit spectrale, limiteur, suppressio |
| `yourcut.template_list` | branche | `quantum:yourcut:read` | Catalogue réel des templates motion Quantum (validé). |
| `yourcut.template_render_create` | branche | `quantum:yourcut:write` | Rend un template motion du catalogue fermé (template_list) en PNG statique état final (formes + textes validés contre le |
| `yourcut.render_estimate_size` | branche | `quantum:yourcut:read` | Estimation de taille d'export depuis le débit du preset (duration_ms ou project_id, exactement un des deux). |
| `yourcut.render_estimate_time` | branche | `quantum:yourcut:read` | Intervalle de temps de rendu estimé, modèle non calibré déclaré (duration_ms ou project_id, exactement un). |
| `yourcut.render_batch_create` | branche | `quantum:yourcut:write` | Lot de rendus (1 à 8 presets du catalogue fermé ou utilisateur user-* de preset_create, mêmes paramètres que render_crea |
| `yourcut.export_preview` | branche | `quantum:yourcut:read` | Aperçu d'export sans mutation : paramètres validés, preset, taille estimée, avertissements. Le rendu réel reste render_c |
| `yourcut.interchange_import` | branche | `quantum:yourcut:write` | Importe un fichier d'échange confiné à la racine locale (OTIO JSON, EDL CMX 3600 ou FCPXML, parseurs bornés) en timeline |
| `yourcut.preset_list` | branche | `quantum:yourcut:read` | Les 7 presets de livraison fermés (yourcut.export) + presets utilisateur du store local (preset_create, source=user, con |
| `yourcut.preset_create` | branche | `quantum:yourcut:write` | Crée un preset de livraison utilisateur (id user-*, dérivé d'un preset du catalogue fermé, surcharges bornées dont conta |
| `yourcut.preset_delete` | branche | `quantum:yourcut:write` | Supprime un preset utilisateur du store local (id user-* uniquement ; le catalogue fermé est insupprimable). Approbation |
| `yourcut.job_priority_set` | branche | `quantum:yourcut:write` | Pose la priorité d'un job local en file (queued) : entier -10..10, plus haut = exécuté plus tôt, FIFO à priorité égale,  |
| `yourcut.publish_create` | branche | `quantum:yourcut:write` | Prépare un PAQUET LOCAL de publication (décision P1-10 A) : ZIP approuvé signé renforcé contenant la vidéo rendue (artif |
| `yourcut.publish_list` | branche | `quantum:yourcut:read` | Publications du projet lues au journal chaîné du bundle (événements publish.* de yourcut.export.publish) : un état par p |
| `yourcut.publish_metric_get` | branche | `quantum:yourcut:read` | Métriques plateforme d'une publication distante (remote_id du journal). Sans connecteur plateforme injecté côté hôte dan |
| `yourcut.publish_update` | branche | `quantum:yourcut:write` | Modifierait les métadonnées d'une publication distante via un connecteur plateforme hôte + approbation step-up en ligne. |
| `yourcut.publish_cancel` | branche | `quantum:yourcut:write` | Annulerait une publication distante via un connecteur plateforme hôte + approbation step-up en ligne. Les deux sont abse |
| `yourcut.publish_metadata_generate` | branche | `quantum:yourcut:write` | Génère des métadonnées de publication (titres, description, hashtags, chapitres dérivés des clips de la timeline au form |
| `yourcut.thumbnail_generate` | branche | `quantum:yourcut:write` | Miniature extraite d'un asset vidéo du projet à at_ms (largeur bornée), publiée dans le bundle avec id + sha256. format  |
| `yourcut.qa_check` | branche | `quantum:yourcut:read` | Contrôles d'intégrité du bundle d'un projet (pas une analyse de rendu ; voir qa_file_check). |
| `yourcut.qa_file_check` | branche | `quantum:yourcut:read` | Analyse QA réelle d'un fichier rendu confiné à la racine (ffprobe, noir/gel/silence, LUFS/true peak). |
| `yourcut.qa_catalog_list` | branche | `quantum:yourcut:read` | Presets QA et codes de contrôle réellement émis par yourcut.qa.analyze. |
| `yourcut.audio_normalize_create` | branche | `quantum:yourcut:write` | Normalisation loudness deux passes mesurée (loudnorm ffmpeg) d'un asset audio du projet vers target_lufs / true_peak_dbt |
| `yourcut.captions_generate` | branche | `quantum:yourcut:write` | Transcrit un asset audio/vidéo du projet en captions (faster-whisper local, moteur engines/captions) : artefact JSON du  |
| `yourcut.voice_synthesize` | branche | `quantum:yourcut:write` | Synthétise une voix Kokoro prédéfinie du catalogue fermé (ff_siwis fr, af_heart/am_michael/am_adam en ; aucun clonage),  |
| `yourcut.music_analyze` | branche | `quantum:yourcut:read` | Analyse complète d'une musique pour IA, JSON compact économe en tokens : BPM, grille beats/downbeats, drop, accents, sec |
| `yourcut.qa_sync` | branche | `quantum:yourcut:read` | QA sync P0-3 : cuts planifiés vs grille beats (music_offset_s = temps musique à 0 timeline, demi-beats optionnels) et vs |
| `yourcut.qa_freeze_check` | branche | `quantum:yourcut:read` | freezedetect direct sur un fichier rendu confiné racine : intervalles gelés (noise_db, min_duration_s), statut pass si a |
| `yourcut.qa_contact_sheet_generate` | branche | `quantum:yourcut:read` | Planche-contact d'un fichier rendu confiné racine (vignettes horodatées, plafond 60) pour prouver un edit sans sortir de |
| `yourcut.asset_scene_list` | branche | `quantum:yourcut:read` | Scènes et meilleurs segments animés d'un asset vidéo pour montage IA, JSON compact : cuts, durée, mouvement, freeze, tex |
| `yourcut.audio_session_get` | branche | `quantum:yourcut:read` | Session audio SoundCraft du projet (pistes, clips, inserts, sends, tempo, marqueurs) ou exists=false. Lecture seule. |
| `yourcut.audio_plugin_list` | branche | `quantum:yourcut:read` | Catalogue des 32 plugins built-in SoundCraft (EQ, compresseur, gate, de-esser, reverb, delay, chorus, saturator, pitch,  |
| `yourcut.audio_command_list` | branche | `quantum:yourcut:read` | Catalogue complet du moteur SoundCraft (524 commandes, lecture) + opérations typées exécutables via audio_session_update |
| `yourcut.audio_session_create` | branche | `quantum:yourcut:write` | Crée la session DAW SoundCraft du projet (multipiste, sample_rate/bit_depth). replace=true recrée et perd la session act |
| `yourcut.audio_session_update` | branche | `quantum:yourcut:write` | Édition pro musique/son SoundCraft : lot ordonné d'opérations typées appliqué en une approbation. kinds: track_create{tr |
| `yourcut.audio_bounce_create` | branche | `quantum:yourcut:write` | Bounce SoundCraft du mix ou des stems (wav/aiff/flac/mp3 — mp3 vague 13 : bounce moteur wav transcodé ffmpeg libmp3lame  |
| `yourcut.text_list` | branche | `quantum:yourcut:read` | Titres à l'écran du projet (section texts du bundle), lecture typée validée par le parseur de rendu (title_render) : id, |
| `yourcut.text_get` | branche | `quantum:yourcut:read` | Un titre à l'écran par text_id (même lecture typée validée rendu que text_list) ; absent = text_not_found typé, jamais u |

Écriture : plan_preview → approbation humaine (`approve`, contenu exact + hash) → outil d'écriture avec plan_id/plan_hash/expected_revision/idempotency_key (même session ou one-shot, plan persisté 10 min). Actions à approbation renforcée (project_create, asset_import, render_create, export_interchange…) : premier appel = `approval_required` + demande déposée, approbation humaine, réappel avec `approval_request_id` et la même `idempotency_key`.

Statuts du registre : `branche` = branché et appelable ; `declare_non_branche` = enregistré au serveur (statut en retard sur le réel : `render_create`/`export_interchange` sont prouvés par les tests jobs, `voice_generate` dépend du provisionnement de l'hôte) ; tout outil gelé mais non enregistré est refusé `not_registered_yet` (jamais simulé). Vérifier toujours `tools list` plutôt que le seul statut. Parité au moment de la génération : catalogue CLI 85 entrées (72 cœur + hors-cœur branchés), serveur 85 outils visibles en lecture+écriture.
