# Parité YourCut — IA / MCP local vs OpenChatCut / CapCut

Agent 5/5, audit du 2026-12-21, HEAD `c1b67d3`. Zone : ce rapport
seulement. Aucun commit, aucun déploiement MCP, CI/release non touchées.
Méthode : skill `critic-loop` (passe adversariale : exactitude, cas
limites, sécurité, performance, cohérence avec la demande), preuves par
exécution locale ci-dessous, jamais par les seuls README.

## Verdict en une phrase

YourCut a les **moteurs** (captions, voix, scènes, silences, QA) et une
**coquille MCP sûre**, mais pas la **boucle agent** d'OpenChatCut ni le
**geste unique** de CapCut : une IA connectée en MCP local peut lire un
bundle, elle ne peut **rien écrire, rien générer, rien lancer** — tout
appel d'écriture est refusé, et aucun moteur n'est branché au serveur.

## Preuves fraîches (2026-12-21, cette machine)

- Sonde MCP réelle (`McpServer` instancié, `initialize` + `tools/list`
  + `tools/call`) : scope read = **14 outils**, scope write = **34
  outils listés**, mais `yourcut.plan_preview` →
  `write_not_available`, `yourcut.voice_generate` (plan bien formé) →
  `plan_not_approved`. Le serveur le dit lui-même
  (`yourcut/mcp/server.py`, docstring : « aucune écriture n'est
  branchée dans ce lot »).
- Tests ciblés verts : MCP **108**, scènes **11**, silences **11**,
  voix **28**, QA **15**, captions **18** (venv dédié présent).
  Vert = contrats et synthétique, pas surface réelle (voir critic-loop).
- Grep de branchement : `write_path`, `captions_job`, moteurs
  voix/scènes/silences et `qa.analyze` ne sont importés **ni** par
  `yourcut/mcp/server.py` **ni** par `relay.py` (hors tests).
  `relay.py` n'annonce que **9 capacités** (`project_list/get`,
  `timeline_get`, `asset_list`, `history_list`, `render_status`,
  `qa_report`, `plan_preview`, `plan_apply`).
- Catalogue d'opérations réel (`yourcut/core/operations.py`) :
  **10 kinds** seulement (`clip.add/split/trim/move/remove`,
  `audio.set_gain`, `caption.set/remove`, `effect.add/remove`).
- Journal (`docs/progress.md`, checkpoints 03:45/06:20) : PySceneDetect
  0.7.4 réel prouvé (6 scènes exactes), voix Kokoro locale et Shorts
  QA existent en `.cache/` — artefacts locaux, pas des outils MCP.

## Références comparées

- **OpenChatCut** (AGPL-3.0, local-first) : agent intégré et agents MCP
  externes partagent **les mêmes outils d'écriture** sur une vraie
  timeline multipiste éditable ; transcription mot à mot, montage par
  le texte, gestion des pauses, locuteurs, captions liées avec styles
  nommés et traduction, jobs de génération (image/vidéo/voix/musique)
  avec progression, aperçus, undo/redo, export MP4/captions/FCPXML.
  Sources : https://github.com/0xsline/OpenChatCut ,
  https://www.opensourcedrop.com/tools/0xsline/OpenChatCut
- **CapCut** : auto-captions, text-to-speech et Auto Cut en un geste
  dans l'app, templates Shorts, suppression des mots de remplissage,
  traduction multilingue, beat sync. Source officielle :
  https://www.capcut.com/resource/how-to-edit-videos-with-ai-on-your-phone
  (disponibilité variable selon version/compte, une partie en Pro).

## Manques prioritaires, prouvés

### P0-1. Écriture MCP : déclarée, refusée, schémas vides

- 20 outils d'écriture listés (plan_preview + 19), **0 exécutable** :
  `WritePath` (plan, approbation par hash, idempotence, journal)
  existe et est testé, mais le serveur ne l'instancie pas et ne connaît
  aucun plan approuvé ; le canal d'approbation humaine n'existe pas
  côté serveur local.
- Pire : les schémas d'entrée sont quasi vides. `_write_spec` ne met
  que `project_id` + champs de plan ; `clip_split`, `clip_trim`,
  `clip_move`, `transition_set`, `effect_add/update`,
  `keyframe_set`, `audio_mix_update`, `captions_update`,
  `color_update`, `voice_generate` n'ont **aucun paramètre métier**
  (pas de `clip_id`, pas de texte, pas de `voice_id`). Même branchés,
  ces outils ne pourraient pas exprimer l'action.
- Écart opérations/outils : transition, keyframe, couleur, mixage,
  voix, rendu, export, undo/redo, snapshot n'ont pas de kind dans
  `operations.py` ; à l'inverse `clip.remove`/`caption.remove`
  existent sans outil MCP dédié listé (`clip_delete`/
  `captions_delete` ne sont que dans le guide IA).
- Dérive documentaire prouvée par grep : `docs/guide-ia/
  06-yourcut-montage.md` décrit `transcript_generate`,
  `voice_catalog`, `audio_levels`, `command_catalog`,
  `asset_proxy_create`, `marker_delete`, `motion_apply` — **absents**
  du serveur. (Mise à jour L15 2026-12-23 : `asset_proxy_create` +
  `asset_proxy_status`/`asset_proxy_toggle` sont désormais branchés
  en natif bundle, compteur dispatch 85 -> 88, puis L16
  `multicam_create`/`multicam_get` branchés, 88 -> 90, puis L18
  `lottie_import`/`lottie_export` branchés, 90 -> 92 ; le reste de cette
  liste reste absent.) `semantic.toml` met `plan_preview` en scope read, le
  serveur en write (le guide signale lui-même l'écart). Une IA qui lit
  le guide appellera des outils inexistants.

### P0-2. Aucun modèle de jobs : captions/voix/rendu inlançables par l'IA

OpenChatCut et CapCut lancent des jobs avec progression ; YourCut n'a
ni outil `*_generate`/`*_detect` branché, ni `job_status`/`job_cancel`,
ni progression. Le transport stdio synchrone (ligne bornée 1 Mio)
n'a pas de canal d'événements : une transcription de 11,5 s (preuve
captions) ou un rendu bloquerait l'appel sans retour. C'est le
prérequis commun captions/voix/scènes/QA/rendu.

### P1-3. Captions : moteur fort, surface IA absente

Acquis réels : faster-whisper `small` int8 CPU prouvé (53 mots,
29 captions, zéro warning zone sûre, alignement script, recalage
offset/échelle, quantification frames, SRT/VTT, `captions.json`
éditable). Manques vs références :

- Pas d'outil MCP de transcription ni d'import des captions dans le
  bundle/timeline ; `captions_get` ne lit que du stocké,
  `captions_update` est refusé et `caption.set` ne porte ni mots,
  ni style, ni karaoké mot à mot, ni position/zone sûre.
- Pas de montage par le texte (supprimer des mots = couper), pas de
  locuteurs/diarisation, pas de suppression des remplissages
  (« euh »), pas de traduction des captions, pas d'évitement du
  visage (segmentation OpenChatCut), un seul style Shorts codé.
- Le job est un CLI à chemins de fichiers, pas un contrat
  `asset_id` confiné comme scènes/silences/voix.

### P1-4. Voix : contrat et consentement exemplaires, génération absente

Acquis : Kokoro prédéfini vs Pocket clonage disjoint, consentement
JSON bloquant lié au SHA-256 de la référence, aucun poids bundlé.
Manques :

- Aucun runner hôte branché : sans poids externes fournis par
  l'utilisateur et runner injecté, **rien ne se génère** ; pas de
  parcours d'installation/provisionnement guidé des poids.
- Catalogue fermé minuscule : **4 voix** (1 FR `ff_siwis`, 3 EN),
  contre des bibliothèques TTS CapCut/OpenChatCut multilingues ;
  pas de `voice_catalog` MCP, pas d'aperçu/écoute avant pose,
  pas de vitesse/émotion/pause, pas de doublage/traduction,
  pas de divulgation « voix IA » portée dans l'export.
- LUFS cible portée mais mesurée ailleurs ; qualité non écoutée
  (`unverified` assumé dans le README voix).

### P1-5. Scènes et auto-edit : détection sans montage

Acquis : scènes (PySceneDetect prouvé réel selon progress.md,
repli FFmpeg, sortie contiguë typée) et silences (propositions
`pending_approval`, jamais appliquées, marges de respiration).
Manques :

- Aucun outil MCP `scenes_detect`/`silences_propose`, et surtout
  aucune application : pas d'opération ripple-delete (les clips
  suivants ne se resserrent pas), pas de split-aux-scènes en lot,
  pas de compression des pauses liée à la transcription.
- Pas d'auto-edit au sens CapCut/OpenChatCut : assemblage de clips,
  beat sync musique, sélection de moments forts (clipper),
  reframe 9:16 suivi de sujet/visage, B-roll/stock, script →
  timeline, templates appliqués par l'IA. `yourcut/shorts/` = 2
  scripts shell phase 0 sur projet `.cache`, pas un pipeline IA.
- README scènes périmé (« PySceneDetect absent de la machine »)
  alors que progress.md prouve l'inverse : risque de fausse
  conclusion pour le prochain agent.

### P2-6. QA : analyse réelle, mais lecture de stock seulement

Acquis : `qa/analyze.py` (probe, noirs, gels, silences, LUFS/true
peak, écrêtage, presets versionnés), mire alpha mesurée,
`mcp/previews.py` (planche-contact, avant/après, zones sûres).
Manques :

- `qa_report`/`preview_frame`/`preview_contact_sheet`/
  `audio_waveform` ne lisent que des artefacts **déjà stockés**
  dans le bundle (`qa_unavailable`/`preview_unavailable` sinon) ;
  ni `analyze` ni `previews` ne sont branchés : l'IA ne peut pas
  demander « QA ce rendu » ni « montre-moi la frame à 5 s ».
- 2 presets seulement ; pas de QA captions sur frames rendues
  (OCR/lisibilité/zone sûre réelle), pas de première/dernière
  image jointe (le README QA le liste non vérifié), pas de boucle
  correction (loudness mesuré → gain proposé → re-QA), seuils non
  validés sur contenu réel ni appareil de Nlox.

## Ce qu'il ne faut pas perdre (avantage YourCut)

Scopes fail-closed, garde anti-`command_run`, confinement
`asset_id`, plan + hash d'approbation + idempotence + journal,
consentement voix bloquant, `unverified` obligatoire : OpenChatCut
écrit directement, CapCut envoie au cloud. La parité à viser est
fonctionnelle, **pas** l'abandon de l'approbation — mais aujourd'hui
la sécurité vaut refus total, donc inutilisabilité agent.

## Ordre et effort recommandé

Effort : S ≤ 1 jour-agent, M = quelques jours, L = semaine+,
XL = chantier. Chaque étape = preuve sur surface réelle, pas
seulement tests verts.

| # | Étape | Effort | Preuve d'acceptation |
|---|---|---|---|
| 1 | Brancher `WritePath` au serveur local + canal d'approbation humaine (CLI/GUI) + schémas métier complets des 20 outils, aligner guide/semantic.toml sur le réel | M | Sonde MCP : plan_preview → approbation → `caption.set` appliqué, undo, journal ; guide sans outil fantôme (grep croisé en test) |
| 2 | Modèle de jobs MCP (`job_start/status/cancel`, progression, résultat par `asset_id`) partagé captions/voix/scènes/rendu/QA | M | Job long annulable, progression visible, échec sans partiel |
| 3 | Captions IA de bout en bout : `transcript_generate` confiné → captions dans bundle → style karaoké paramétrable → export SRT/VTT + burn-in | M | Shorts réelle transcrite via MCP, captions relues en images extraites, zéro warning zone sûre |
| 4 | Voix utilisable : runner Kokoro provisionné guidé, `voice_catalog` + aperçu, pose timeline + ducking + divulgation export ; Pocket seulement après | M | Voix FR générée via MCP, écoutée, LUFS mesuré après mix |
| 5 | Auto-edit v1 : `scenes_detect` + `silences_propose` MCP, opération ripple-delete, appliquer un lot approuvé (coupes silences + split scènes) | M | Vidéo réelle resserrée par l'IA, diff approuvé, durée avant/après mesurée |
| 6 | QA à la demande : `qa_run` + aperçus générés (frame/planche/avant-après) branchés sur `analyze`/`previews`, boucle loudness | S–M | `qa_report` frais sur un rendu sans artefact pré-stocké, frames jointes vues |
| 7 | Montage par le texte + remplissages + locuteurs (sur transcription mot à mot) | L | Supprimer des mots dans le transcript coupe la vidéo, captions resynchronisées |
| 8 | Parité CapCut étendue : traduction/doublage captions+voix, beat sync, reframe suivi sujet, moments forts, templates IA | XL | Un cas réel par fonction, jamais annoncée avant preuve appareil |

Hors périmètre de ce rapport (décisions Nlox déjà prises) :
déploiement `yourcut.*` dans le MCP Quantum unique **en toute
dernière étape**, génération image/vidéo/musique type OpenChatCut
(à décider : moteurs séparés BYOK, jamais copier le code AGPL
d'OpenChatCut dans YourCut).

## Critic-loop — passes adversariales

- **Exactitude** : les compteurs ci-dessus viennent d'exécution
  (sonde MCP, tests, grep), pas des README ; deux dérives doc
  prouvées (guide IA, README scènes) listées en P0-1/P1-5.
- **Cas limites** : bundle vide → lectures `*_unavailable` honnêtes
  (bien) ; mais aucun chemin ne crée le premier artefact, donc
  l'état vide est terminal pour une IA seule.
- **Sécurité** : rien à relâcher ; le risque inverse est documenté —
  approbation renforcée (`voice_generate`) sans UX d'approbation
  définie poussera à contourner. Définir l'UX avant de brancher.
- **Performance** : tests MCP 73 s et QA 102 s sur cette machine ;
  jobs synchrones stdio inadaptés aux moteurs lents (P0-2).
- **« Qu'est-ce qui échoue chez l'utilisateur ? »** : Nlox connecte
  une IA au MCP local, demande « mets des captions et coupe les
  silences » → 34 outils affichés, refus systématique, guide qui
  promet des outils absents. C'est l'échec n°1, avant tout manque
  de fonction avancée.
- **Non vérifié ici** : GUI des 3 apps, appareil réel, MCP Quantum
  live (volontairement non déployé), qualité voix écoutée,
  transcription sur voix réelle non synthétique, seuils QA sur
  contenu réel, fonctions CapCut selon compte/version de Nlox.
