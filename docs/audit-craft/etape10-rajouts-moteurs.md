# Étape 10, agent 2/3 — Rajouts en moteurs séparés : Blender, Natron, OBS, Ardour, MLT

Skill appliqué : `video-creator-ai` (pipeline par phases, preuves avant
livraison, QA ffprobe/images/niveaux, rien publié sans accord).
Contexte : décision de Nlox du 2026-12-21 — les Craft en premier
(FilmCraft/EffectCraft/SoundCraft, code Apache-2.0 repris et modifié,
style Quantum), les autres logiciels en rajout dessus comme **moteurs
séparés**, jamais de code GPL/AGPL copié ou lié dans YourCut, afin de
préserver la licence permanente sans vente de YourCut.

État vérifié sur la machine Muse le 2026-12-21 : Blender 4.0.2 présent,
`melt` 7.22.0 présent, FFmpeg 9.1 présent ; Natron, OBS et Ardour
**absents** (à installer et prouver avant de les annoncer).

## 1. Contrat commun d'adaptateur moteur

Chaque moteur est un processus externe piloté par un adaptateur YourCut.
Aucun adaptateur ne contient de code du moteur : seulement des appels
CLI/protocole documentés, des fichiers d'échange et des paramètres typés.

### Job JSON (entrée, généré par le noyau YourCut, jamais par l'IA en libre)

```json
{
  "job_id": "job_01J...",
  "engine": "blender|natron|obs|ardour|mlt",
  "operation": "render_composition",
  "project_revision": 42,
  "plan_hash": "sha256:...",
  "inputs": [{"asset_id": "asset_7", "role": "plate"}],
  "params": {"frame_start": 1, "frame_end": 90, "fps": {"num": 30, "den": 1}},
  "output": {"kind": "image_sequence", "format": "png", "alpha": true},
  "limits": {"timeout_s": 1800, "max_memory_mb": 4096, "network": false}
}
```

### Résultat JSON (sortie, journalisé avec le plan approuvé)

```json
{
  "job_id": "job_01J...",
  "status": "done|failed|cancelled",
  "engine_version": "4.0.2",
  "outputs": [{"asset_id": "asset_9", "path_role": "render", "frames": 90}],
  "qa": {"ffprobe_ok": true, "black_frames": 0, "loudness_lufs": -16.1},
  "log_tail": "...",
  "duration_s": 123
}
```

### Règles communes

1. **Aucun script libre venant de l'IA.** Blender/Natron/Ardour acceptent
   du Python/Lua : YourCut ne génère que des scripts depuis des
   **templates allowlistés et versionnés**, remplis avec des paramètres
   typés et validés. Jamais d'outil `python_eval`, `lua_eval`, `shell`.
2. **Assets par ID, jamais par chemin libre.** L'adaptateur résout les
   chemins dans le dossier projet, en lecture seule pour les entrées,
   écriture uniquement dans le dossier de job.
3. **Sandbox** : processus séparé, dossier temporaire isolé, limites
   CPU/mémoire/durée, pas de réseau par défaut (exception OBS locale,
   voir §4), variables d'environnement minimales, aucun secret transmis.
4. **Approbation avant écriture** : comme les autres services Quantum,
   `plan_preview` + hash approuvé avant tout job qui modifie le projet,
   démarre un enregistrement/direct, ou envoie des médias hors machine.
5. **QA systématique avant intégration au projet** (règle du skill) :
   ffprobe (durée, résolution, fps, flux audio), images extraites et
   planche-contact, détection écrans noirs/images gelées, loudness et
   crête pour l'audio, rapport joint au journal. Un rendu n'existe pour
   YourCut que lorsque le QA passe.
6. **Dégradation honnête** : moteur absent, version incompatible ou job
   échoué = erreur typée (`engine_not_installed`, `engine_failed`,
   `qa_failed`), jamais de résultat inventé ; le projet reste intact,
   annulation possible via le journal.
7. **Licences** : notices complètes des moteurs distribués, sources
   GPL fournies si on redistribue un binaire GPL, scripts
   Blender/Natron/Ardour distribués sous licence compatible GPL
   (ils utilisent les API de programmes GPL), aucun code GPL copié
   dans le noyau YourCut ni dans les adaptateurs.

### Outils MCP `yourcut.*` exposés (dans le MCP Quantum unique)

Lecture (`quantum:yourcut:read`) : `engine_list` (moteurs installés,
versions, capacités), `engine_job_status`, `engine_qa_report`.
Écriture (`quantum:yourcut:write`, plan approuvé + hash) :
`engine_job_create`, `engine_job_cancel`, et les opérations métier
ci-dessous par moteur. Le guide IA Quantum documente chaque outil ;
les annotations MCP ne remplacent ni les scopes ni l'approbation.

## 2. MLT / melt — moteur timeline de secours et d'échange

- **Licence** : framework LGPL-2.1, `melt` et certains modules GPL.
  Processus séparé uniquement ; ne pas lier libmlt dans le noyau.
- **Protocole** : CLI headless. YourCut compile son JSON en **MLT XML**
  déclaratif (producteurs, playlists, transitions luma/mix/composite,
  filtres, keyframes), puis `melt projet.mlt -consumer avformat:...`
  rend sans interface. Découverte des capacités par
  `melt -query producers|filters|transitions|consumers`.
- **Cas d'usage** : rendu timeline de secours si FilmCraft bloque sur un
  format/effet ; compatibilité projets Kdenlive (`.kdenlive`) et Shotcut
  (`.mlt`) en import/export ; effets frei0r via MLT ; rendus batch
  serveur sans GUI ; proxys et vignettes en complément de FFmpeg.
- **Entrées/sorties** : MLT XML généré (jamais source de vérité), médias
  par chemins résolus, sortie MP4/MOV/ProRes ou séquence d'images,
  rapport ffprobe.
- **Risques** : XML verbeux et complexe, écarts de rendu entre versions,
  licence par module à vérifier avant distribution, frei0r GPL via MLT
  seulement.
- **Preuve exigée** : même Shorts que la phase 0 rendue par melt,
  comparée image par image au rendu FilmCraft, QA joint.

## 3. Blender — 3D, compositing, tracking, motion avancé

- **Licence** : GPL (source GPL-2.0-or-later, binaires GPL-3.0-or-later ;
  Cycles Apache-2.0). Processus séparé ; les scripts Python distribués
  utilisant `bpy` doivent être sous licence compatible GPL.
- **Protocole** : CLI headless `blender --background [fichier.blend]
  --python script.py -- <params JSON>`, API `bpy` dans le script
  template ; rendu par `blender -b -a` ou via le script
  (Eevee/Cycles/Workbench), VSE et Compositor accessibles en Python.
  Pas de socket libre : un job = un processus, paramètres en JSON après
  `--`, résultat en fichiers + JSON de sortie écrit par le template.
- **Cas d'usage** : titres et logos 3D, intros Quantum, compositing
  nodal, tracking caméra et masques, fond vert, VFX, géométrie animée,
  mascotte 3D, rendus transparents (alpha) réintégrés comme clips dans
  FilmCraft/EffectCraft.
- **Entrées/sorties** : `.blend` template versionné ou scène construite
  par template, assets par ID, sortie séquence PNG/EXR avec alpha ou
  vidéo, passes de compositing si demandées.
- **Risques** : lourd (GPU/RAM), temps de rendu Cycles, écarts d'API
  entre versions majeures, scripts = code exécuté donc templates
  allowlistés uniquement, aucun `.blend` non fiable ouvert sans sandbox
  (les fichiers Blender peuvent embarquer des scripts : auto-run Python
  désactivé par défaut dans l'adaptateur).
- **Preuve exigée** : intro 3D courte rendue headless depuis un template,
  alpha vérifié, réintégrée dans la timeline, QA images.

## 4. OBS Studio — capture et direct

- **Licence** : GPL-2.0-or-later. Processus séparé, aucun code copié.
- **Protocole** : **obs-websocket v5** intégré depuis OBS 28, WebSocket
  JSON, port 4455 par défaut, authentification challenge-réponse
  SHA-256 (mot de passe au coffre, jamais dans le chat ni le projet).
  Requêtes : `GetVersion`, `GetSceneList`, `SetCurrentProgramScene`,
  `StartRecord`/`StopRecord` (retourne le chemin du fichier),
  `StartStream`/`StopStream`, sources, volumes, événements. Lancement
  par CLI : `obs --profile X --collection Y --scene Z
  --startrecording` (le mot de passe websocket ne doit pas passer en
  argument visible dans la liste des processus).
- **Sécurité réseau** : obs-websocket écoute sur toutes les interfaces ;
  pare-feu ou tunnel SSH obligatoire, jamais exposé publiquement,
  connexion locale uniquement depuis l'adaptateur.
- **Cas d'usage** : enregistrement écran/caméra/micro en scènes
  préparées par l'IA, tutoriels, réactions, lives YouTube/Twitch avec
  scènes Quantum, caméra virtuelle, replay buffer, capture tablette.
  Le fichier enregistré devient un asset du projet, monté ensuite dans
  FilmCraft.
- **Approbations séparées** : démarrer un enregistrement et surtout un
  **direct public** exigent une approbation explicite distincte du plan
  de montage ; rien n'est publié/diffusé sans accord de Nlox.
- **Risques** : absent de la machine Muse (à installer/prouver),
  sources navigateur = contenu non fiable, clés de stream = secrets
  (coffre uniquement, jamais journalisées), stabilité live.
- **Preuve exigée** : scène de test créée par l'adaptateur, enregistrement
  10 s démarré/arrêté via websocket, fichier récupéré, ffprobe OK,
  aucun direct public pendant le test.

## 5. Ardour — audio avancé type Fairlight

- **Licence** : GPL-2.0-or-later (plugins sous toute licence autorisés).
  Binaires officiels payants, source gratuite à compiler : distribution
  à cadrer, installation par l'utilisateur ou build maison.
- **Protocoles** : trois voies, par ordre de préférence.
  1. **MCP HTTP expérimental opt-in depuis Ardour 9.5** (Edit >
     Preferences > Control Surfaces > « MCP HTTP Server »), pensé pour
     un LLM local : à tester en conditions réelles avant toute promesse.
  2. **OSC** (port 3819 par défaut) : transport, mixeur, marqueurs,
     feedback.
  3. **Lua** : scripts dans l'éditeur et runner headless pour créer une
     session, importer des stems, poser des marqueurs, exporter.
     Templates allowlistés uniquement, comme Blender/Natron.
- **Cas d'usage** : mixage multipiste pro, mastering, loudness
  EBU R128/LUFS, stems voix/musique/SFX, ducking fin, plugins LV2,
  enregistrement voix, restauration, session audio synchronisée à la
  timeline vidéo (timeline vidéo d'Ardour pour le scoring).
  SoundCraft reste l'audio intégré de base ; Ardour est le rajout pro.
- **Entrées/sorties** : stems WAV par asset ID, session Ardour dans le
  dossier projet, export WAV/FLAC master + stems, rapport loudness/crête
  (cible skill : −16 LUFS, crête ≤ −1,5 dBFS, ajustable par preset
  plateforme).
- **Risques** : absent de la machine Muse, MCP expérimental, binaires
  payants, courbe d'apprentissage, plugins tiers aux licences variées
  (allowlist), latence/périphériques audio en enregistrement.
- **Preuve exigée** : session créée headless par template Lua, 3 stems
  importés, export master, loudness mesuré et conforme, puis mix
  réintégré dans FilmCraft.

## 6. Natron — compositing nodal type Fusion

- **Licence** : source GPL-2.0-or-later, binaires distribués GPL-3.0
  comme ensemble. Processus séparé, scripts sous licence compatible.
- **Protocole** : `NatronRenderer` headless, sans affichage.
  `NatronRenderer projet.ntp` rend les nœuds Write ;
  `-w <nœud> [sortie] [plage]` cible un Write, `-i <reader> <fichier>`
  remplace une entrée, script Python de construction de graphe, mode
  interpréteur `-t`, et projets sauvegardés en Python (`.py` avec
  en-tête `# Natron Project`) générables par programme puis rendus.
  Code de sortie 0/1 exploitable par l'adaptateur.
- **Cas d'usage** : compositing nodal 32-bit float linéaire, OpenColorIO/
  OpenImageIO, EXR, roto, tracking, OpenFX, keying avancé, plans VFX
  que EffectCraft/Blender ne couvrent pas encore.
- **Entrées/sorties** : projet `.ntp` ou `.py` généré depuis template,
  séquences EXR/PNG, sortie séquence d'images, statistiques de rendu
  optionnelles (`-s`).
- **Risques** : maintenance lente (stable 2.5.0 de 2022, branche 2.6 en
  préversion), absent de la machine Muse, recouvrement fort avec
  EffectCraft et le Compositor Blender : valeur ajoutée à prouver avant
  d'investir.
- **Preuve exigée** : seulement si un cas VFX réel échoue dans
  EffectCraft/Blender : même plan rendu par NatronRenderer, comparé,
  QA images.

## 7. Ordre d'intégration recommandé

| Ordre | Moteur | Pourquoi cet ordre | Dépendance |
|---|---|---|---|
| 1 | **MLT/melt** | Déjà installé et prouvé, filet de sécurité timeline et compatibilité Kdenlive/Shotcut dès le MVP | Aucune |
| 2 | **Blender** | Déjà installé, valeur immédiate (intros 3D, VFX, alpha), CLI headless mature | Templates + sandbox `.blend` |
| 3 | **OBS** | Capture/direct = nouvelle capacité complète, protocole websocket propre ; installation et sécurité réseau à faire | Installation, coffre pour mot de passe, pare-feu |
| 4 | **Ardour** | Audio pro au-delà de SoundCraft, MCP expérimental prometteur mais à prouver, binaires payants | Installation/build, test MCP 9.5+ |
| 5 | **Natron** | Recouvrement EffectCraft/Blender, maintenance lente, absent : seulement sur besoin VFX prouvé | Installation, cas d'usage réel |

Chaque moteur suit le même cycle : adaptateur + templates allowlistés →
job de preuve réel → QA joint au journal → outil MCP documenté dans le
guide IA → annonce seulement après preuve. Aucun moteur n'est requis
pour le montage de base : YourCut reste fonctionnel sans eux, ils
s'ajoutent en rajout dessus, comme décidé.

## 8. Non vérifié / limites de ce rapport

- Natron, OBS et Ardour absents de la machine Muse : protocoles lus dans
  la documentation et l'inventaire du 2026-12-21, **non exécutés ici**.
- MCP Ardour 9.5+ expérimental : périmètre réel des outils à tester.
- Versions citées : Blender 4.0.2 et melt 7.22.0 mesurés localement ;
  les versions récentes amont (Blender 5.x, MLT 7.42, Ardour 9.x,
  OBS 33) peuvent changer les API : épingler une version par moteur et
  tester à chaque montée de version.
- Ce rapport prépare les protocoles et l'ordre ; aucun adaptateur n'est
  encore codé, aucun push fait.
