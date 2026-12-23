# Agent 9/15 — Sécurité MCP YourCut (allowlist, approbations, chemins, ffmpeg, plugins, quotas)

Date : 2026-12-23 · Base auditée : HEAD `2c08953` + arbre de travail en cours
(18 entrées modifiées/non suivies au moment de l'audit, dont
`yourcut/mcp/soundcraft_tools.py` non suivi — audité tel quel, à re-vérifier
après commit des autres agents).
Méthode : skill `vibe-coding-security-audit` (27 points), lecture seule du vrai
code, aucun secret lu, aucun test exécuté, aucun code modifié.
Périmètre : `yourcut/mcp/`, `yourcut/cli/`, `yourcut/core/confinement.py`,
`yourcut/engines/_proc.py`, `_confinement.py`, `music/`, `scenes/`, `plugins/`.

## Verdict court

L'architecture est saine et défensive (allowlist typée, scope ≠ approbation,
assertion Ed25519 liée au hash exact, confinement `asset_id`, lanceur borné
`run_bounded`). **Une faille P1 confirmée dans le code** : `music_analyze`
contourne les deux protections que tous les autres moteurs appliquent
(refus des manifests imbriqués + `-protocol_whitelist file` + `run_bounded`).
Le reste est du durcissement P2 : plusieurs lanceurs MCP plafonnent la sortie
*après* lecture complète au lieu de streamer avec cap, SoundCraft fait
confiance au moteur pour les `plugin_id` libres, et il n'y a pas de quota
sur les lectures coûteuses.

## Ce qui est prouvé bon (✅, avec preuve)

| Zone | Preuve |
|---|---|
| Aucun `shell=True`/`os.system`/`eval` dans `yourcut/mcp/` ni `yourcut/engines/` (grep exhaustif) ; argv en liste partout | grep 2026-12-23, 0 occurrence |
| Garde anti-brut fail-closed, pliage casse/camel/séparateurs, scan récursif des clés d'arguments borné (profondeur 32, 200 k nœuds, refus au-delà) | `yourcut/mcp/guard.py:54-206` |
| Scope ≠ approbation ; outil inconnu/non classé refusé ; `tools/list` filtré par scope ; scope inconnu refusé sans interprétation bienveillante | `yourcut/mcp/scopes.py:302-411,416-455` |
| Écritures : plan exact + hash + révision, assertion Ed25519 clé appareil hors racine bundles, `jti` à usage unique durable, TTL ≤ 600 s, scopes publication/clonage fermés hors-ligne | `yourcut/mcp/approval.py:1-95`, `agent_loop.py:152-154,375-383` |
| Anti-DoS approbations : 64 demandes en attente max, purge des expirées, inbox 1 Mio | `agent_loop.py:152-154,354-383` |
| Jobs : kinds allowlistés, 2 workers, 16 actifs max, params ≤ 64 Kio, kinds sensibles refusés sans approbation via `job_start` direct | `yourcut/mcp/jobs.py:105,289-302,820-890` |
| Confinement chemins noyau : `asset_id` opaque scopé projet (IDOR), aucun symlink traversé, `openat`+`O_NOFOLLOW` POSIX, hash revérifié, écriture `O_EXCL`/rename atomique, racines trop larges refusées | `yourcut/core/confinement.py:1-45` |
| Lanceur borné de référence : env minimal allowlisté (secrets/`LD_*`/`PYTHONPATH` exclus), timeout dur, kill du groupe + subreaper Linux/Job Object Windows, caps stdout/stderr streamés, sorties surveillées anti-symlink/hardlink | `yourcut/engines/_proc.py:1-75,476-620` |
| Refus manifests imbriqués (HLS/DASH/concat/SDP/cue/MLT…, suffixe + sniff 64 Kio, séquences `%03d`) appliqué par ffmpeg/scenes/silences/captions/MLT/QA/previews/jobs_render | `yourcut/engines/_confinement.py:1-96` + appels grep |
| Adaptateur Craft : revalidation du `CraftCall` forgé, gate d'approbation injecté fail-closed, binaire absolu hors racines d'écriture, `HOME`/`TMPDIR` confinés, env expurgé, chemins serveur expurgés des sorties | `yourcut/mcp/craft_adapter.py:1-70,644-720` |
| Catalogue Craft niveau 0 : `plugin.*`/`script.*`/`ui.*`/`file.open`/`loadplugin`/`installplugin`/réseau jamais exposés | `yourcut/core/catalog.py:185-245` |
| Plugins tiers : `plugins/index.json` vide (`packages: []`), aucun chargement de plugin tiers dans le MCP ; SoundCraft = 32 built-in seulement côté catalogue | `plugins/index.json`, `soundcraft_tools.py:175-185` |
| Serveur stdio local, message ≤ 1 Mio, batch JSON-RPC refusé, initialize requis, erreurs internes génériques (type seul en stderr) | `yourcut/mcp/server.py:168,1036-1077,1889-1953` |
| Défaut lecture seule au lancement serveur et CLI | `server.py:1954-1987`, `cli/main.py:826-843` |
| `.gitignore` couvre `.env*`, clés, `*.token`, credentials (point 2 du skill) | `.gitignore:4-16` |
| Tests sécurité présents (non exécutés ici) : guard 20, critic final 10, agent_loop 21, confinement HLS/QA | `yourcut/mcp/tests/test_guard.py` etc. |

## Failles et durcissements, par gravité

### P1 — `music_analyze` : manifest/ffmpeg hors confinement (confirmé, déjà signalé par l'audit 7 agents, toujours présent)

- `yourcut/engines/music/analyze.py:170-203` lance ffmpeg en
  `subprocess.run(capture_output=True, timeout=120)` **sans**
  `reject_nested_manifest()`, **sans** `-protocol_whitelist file`, **sans**
  `run_bounded` (donc environnement parent complet hérité, sortie non
  plafonnée pendant l'exécution, pas de kill de groupe).
- Le handler confine bien le chemin initial sous la racine
  (`registry_tools.py:3985-4015`, symlink final refusé, `resolve()` + parents),
  mais un `.m3u8`/`.mpd`/ffconcat déguisé en `.mp4` **dans** la racine fait
  ouvrir par ffmpeg des segments `../`, absolus ou **distants (http)** :
  lecture hors racine + egress réseau depuis un outil classé lecture seule,
  sans approbation (`scopes.py:143-151`). C'est exactement l'attaque que
  `_confinement.py:1-14` documente et que tous les autres moteurs bloquent.
- Aggravant : `_loudness` (`analyze.py:193-203`) n'ajoute `-t` que si
  `duration_s` est fourni — sans durée, loudnorm parcourt le fichier entier
  (seul le timeout 120 s borne) ; `_decode` plafonne à 600 s
  (`MAX_DURATION_S`, `analyze.py:71,174`) mais bufferise ~53 Mio de PCM en RAM
  via `capture_output`, stderr non borné.
- Correctif proposé (pas de code ici) : dans `analyze_music`, appeler
  `reject_nested_manifest(path)` avant tout décodage, ajouter
  `-protocol_whitelist file` avant `-i` dans `_decode` et `_loudness`,
  passer par `run_bounded(binary=True, max_stdout_bytes=…)` avec cap calculé
  (600 s × 22050 × 4 o + marge), `-t` systématique dans `_loudness`.
  Ajouter le test miroir de `qa/tests/test_confinement.py` pour music.

### P2 — Lanceurs MCP qui plafonnent après coup (pas le lanceur borné)

Le plafond vérifié après `communicate()`/`capture_output` ne borne pas la
mémoire pendant l'exécution ; un moteur/ffmpeg qui inonde stdout est arrêté
par le timeout, pas par le cap. La limite est d'ailleurs assumée en
commentaire dans l'adaptateur Craft (`craft_adapter.py:67-70`).

- `craft_adapter.py:670-700` : `Popen` + `communicate(timeout)`, cap
  `_max_output` (16 Mio) vérifié après. Timeout + killpg présents, env propre.
- `soundcraft_tools.py:110-140` : `subprocess.run(capture_output=True,
  timeout=300)`, cap stdout 8 Mio après, **stderr non plafonné**, pas de
  `start_new_session`/kill de groupe (un petit-fils survit au timeout),
  `HOME`/`TMPDIR` **hérités de l'hôte** (contrairement à `craft_adapter.py`
  qui les confine) — SoundCraft peut donc lire/écrire dans le vrai HOME.
- `previews.py:361-378` et `jobs_render.py:487-510` (`_run_simple`) : même
  schéma, cap 8 Mio après, env réduit à `PATH` (bien), timeout présent.
- `engines/scenes/analyze.py:97,137` : protocol whitelist présente (bien),
  mais `capture_output` non borné + env hérité ; décodage rawvideo bufferisé
  en entier (borné indirectement par durée/fps validés).
- `jobs_render.py:1375-1445` (`_track_frames`) : boucle `stdout.read()` **sans
  timeout** (le `wait(timeout=120)` n'arrive qu'après EOF), `stderr=PIPE`
  jamais drainé → ffmpeg bloqué sur pipe plein = job pendu indéfiniment,
  pas de groupe de processus. Cap 1800 frames présent mais inopérant si
  ffmpeg ne produit rien.
- `asset_import.py:104-140` : le probe ffprobe audio-only tourne **avant**
  `import_asset` (donc avant le sniff du registre), sans
  `-protocol_whitelist file`, sans refus manifest, env hérité. Source =
  geste utilisateur local (dépôt), risque moindre, mais un manifest déguisé
  déposé de bonne foi déclenche la même évasion.
- `reframe/core.py:205` : `subprocess.run` sans timeout — non atteignable
  depuis le dispatch MCP vérifié (seul le graphe `reframe_blur_graph` est
  utilisé), à borner quand même si réexposé.
- Correctif proposé : router ces lanceurs sur `run_bounded` (ou son
  équivalent streamé) ; pour `_track_frames`, deadline sur la boucle +
  stderr vers fichier/DEVNULL + `start_new_session` + killpg ; pour
  SoundCraft, confiner `HOME`/`TMPDIR` dans le bundle comme Craft.

### P2 — SoundCraft : identifiants libres délégués au moteur

- `insert_create.plugin_id`, `track_create.instrument`, `track_input.input`,
  `send_create.bus` : chaînes libres ≤ 128 car. sans regex ni liste fermée
  (`soundcraft_tools.py:330-343,355-420`), transmises telles quelles au
  moteur. `process_apply.process` a une regex `[a-z][a-z0-9_]*` mais n'est
  **pas** limité à `PROCESS_KINDS` (`soundcraft_tools.py:472-485`) malgré
  l'annonce « processus fermé ». Si le moteur résout un `plugin_id` vers un
  plugin tiers installé sur l'hôte (VST/CLAP…) ou un `input` vers le micro,
  l'allowlist YourCut est contournée par le bas — non vérifié côté moteur
  Rust dans cet audit.
- Correctif proposé : liste fermée des 32 `plugin_id` built-in (déjà
  exposée par `audio_plugin_list`), `process` ∈ `PROCESS_KINDS` ∪ built-in,
  `input`/`instrument`/`bus` en énumérations ou regex stricte ; test négatif
  `plugin_id="../../x"` et plugin tiers fictif.

### P2 — Quotas : lectures coûteuses sans limite de débit

- Aucun rate-limit/quota par acteur ou projet sur les lectures coûteuses :
  `music_analyze` (jusqu'à 2×120 s ffmpeg), previews, QA, `asset_scene_list`
  sont en scope read, approbation aucune, répétables sans borne
  (grep `rate_limit|quota|throttl` : seuls jobs/plans/assets sont plafonnés).
  Mitigations réelles : stdio séquentiel en local, relais en poll séquentiel,
  jobs 16 actifs/2 workers, plans 64, assets quota projet
  (`core/assets.py:482,956-967`). Le risque est donc surtout cloud/relais
  partagé : un client read peut saturer CPU en boucle.
- Correctif proposé : budget simple par session (ex. N analyses coûteuses /
  minute, file d'attente 1 pour music/preview), ou passer ces outils par le
  JobManager existant qui a déjà les plafonds.

### P2 — Relais : scope write par défaut

- `relay_daemon.py:223` : scopes `[SCOPE_WRITE]` sauf `--read-only`, alors
  que serveur et CLI démarrent en lecture seule. Les écritures restent
  gatées par approbation signée, mais `plan_preview`, `job_start`,
  `job_cancel`, `job_priority_set` sont sans approbation
  (`scopes.py:220-230`) : un appareil appairé peut donc créer des plans,
  lancer des jobs QA et annuler des jobs sans geste humain.
- Correctif proposé : défaut read pour le relais aussi, write explicite à
  l'appairage (l'écran de consentement Quantum est le bon endroit), ou
  documenter le choix comme décision Nlox dans le guide MCP.

### P3 — Divers

- `cloud_relay.py:151-195` : `/health` public sans auth expose `device_id`,
  statut d'appairage, âge du heartbeat. Pas de secret, mais empreinte
  d'appareil énumérable ; envisager de ne renvoyer que `status`.
- `server.py:858-880` : `_validate_args` ignore les clés inconnues
  (`prop is None → continue`) alors que les schémas annoncent
  `additionalProperties: false` ; le catalogue canonique, lui, refuse
  (`registry_tools.py:1322-1325`). Les clés brutes restent bloquées par
  `guard.py` et `_FORBIDDEN_ARG_KEYS` n'est appliqué qu'en écriture
  (`server.py:1292,1379`). Aligner : refuser l'inconnu partout.
- Chemins `file` de `music_analyze`/`qa_sync`/`asset_scene_list` confinés à
  la **racine** entière, pas au projet : un client read peut analyser un
  fichier d'un autre projet sous la même racine (symlink intermédiaire vers
  un autre dossier de la racine accepté après `resolve()`). Cohérent avec
  « confiné racine » annoncé, mais plus large que le modèle `asset_id`
  scopé projet ; à assumer ou resserrer.
- `yourcut/catalogue/normalisation_imports_v2/application.py:433,482` contient
  `exec(compile(...))`/`__import__` (prototype catalogue) : non importé par
  `mcp/`, `cli/` ni `core/` (grep négatif), donc hors dispatch — à garder
  hors du paquet livré ou à marquer prototype non exécutable.
- Binaire SoundCraft cherché aussi dans le PATH et via
  `YOURCUT_SOUNDCRAFT_BIN` (`soundcraft_tools.py:86-105`, symlink refusé,
  bien) : un PATH empoisonné par un autre programme local reste possible,
  même modèle de menace que ffmpeg/ffprobe par nom.

## Mapping skill 27 points (adapté MCP local, pas web)

✅ prouvés : 1-2 (pas de clé client, `.gitignore`), 4 (erreurs sans secret/
chemin, expurgation Craft), 9-10 (admin/approbation serveur, IDOR asset),
13 (validation serveur schémas + catalogue typé), 15 (uploads confinés,
quota, sniff — sauf probe P2 ci-dessus), 20 partiel (jobs/plans oui,
lectures coûteuses non), 21 (erreurs génériques), 25 (quotas jobs/assets).
⚠️ non applicables ou hors périmètre : 3 (historique Git non scanné ici),
5-8, 11-12, 14, 16-19, 23-24, 26-27 (auth web/paiements/CORS : serveur
stdio + relais sortant, pas d'écoute entrante sauf `/health` cloud P3).
❌ : point 15/20 sur `music_analyze` (P1) — entrée média non confinée au
décodage et coût non quoté.

## Non vérifié (explicite)

- Aucun test exécuté (lecture seule demandée) : les ✅ sont des lectures de
  code, pas des preuves d'exécution ; l'arbre de travail bougeait pendant
  l'audit (agents parallèles), re-vérifier après commit.
- Moteur SoundCraft/FilmCraft/EffectCraft Rust non audité : résolution réelle
  des `plugin_id`/`input`, confinement couche 2 côté moteur (absent en mode
  `exec`/`run`, assumé `craft_adapter.py:55-66`), TOCTOU chemin→ouverture.
- Côté Quantum MCP distant (auth, consentement, rate-limit serveur) : hors
  dépôt, non vérifié ; idem déploiement Render cloud réel.
- Windows/macOS : confinement `openat` POSIX seulement, repli non prouvé
  (assumé `core/confinement.py:38-41`) ; kill de groupe SoundCraft absent
  partout.
- Historique Git secrets (gitleaks) non relancé dans cet audit.

## Priorité proposée

1. P1 music_analyze (manifest + whitelist + run_bounded + test) — avant
   toute exposition read à un client non local.
2. P2 lanceurs : `_track_frames` deadline, SoundCraft HOME/groupe/caps,
   probe asset_import whitelist.
3. P2 plugin_id liste fermée + process fermé.
4. P2 quota lectures coûteuses + défaut read relais (décision Nlox).
5. P3 health minimal, clés inconnues refusées partout.
