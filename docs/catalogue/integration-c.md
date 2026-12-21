# Intégration vague C — Audio MCP : ducking, meters, restauration

Plan d'intégration (2026-12-21, arbre de travail lu en lecture seule).
Zone exclusive de cette proposition : ce document. Aucun code modifié.
Périmètre catalogue : 500 (automation/ducking), 521–531 (restauration,
normalisation, crêtes, clipping), 537 (ducking automatique),
551–553 (monitoring, VU-mètres, LUFS).

## 1. Constat vérifié

### 1.1 Les moteurs existent, l'exposition MCP non

| Brique | État prouvé | Manque |
|---|---|---|
| Ducking sidechain FFmpeg | `yourcut/engines/ffmpeg/ducking.py` : `sidechaincompress` clé voix + loudnorm mesuré 2 passes, paramètres typés bornés, confinement asset_id, mesures avant/après sur fichiers rendus | Aucun outil `yourcut.*`, aucun kind de job, aucun pont bundle→registre |
| Restauration dialogue | `yourcut/engines/ffmpeg/dialogue.py` : highpass, notchs hum 50/60 Hz + harmoniques, `adeclick`, `afftdn`, limiteur, leveler statique mesuré optionnel | Idem ; pas de dé-esseur/dé-rustle/réparation spectrale (assumé dans le code) |
| Ducking automation SoundCraft | `craft/soundcraft/.../cmd/mix/ducking.rs` : `automation.ducking` écrit une lane volume éditable (−10 dB défaut, attack/release/merge_gap), préserve la courbe hors span, idempotent | Pas de sidechain réel (calculé depuis les clips voix), non exposé MCP, Rust non exécuté ici |
| Meters SoundCraft | `craft/soundcraft/crates/mix/src/meter.rs` : `StripMeter` peak par canal + gain reduction, `LoudnessReading` BS.1770 (momentary 400 ms, short-term 3 s, integrated gated, true peak) | Temps réel interne à la lecture SoundCraft seulement ; aucun pont vers le MCP Python ; peak ≠ VU balistique |
| LUFS/clipping hors ligne | `yourcut/qa/analyze.py` (loudnorm intégré/true peak, astats peak/clipping) exposé via `yourcut.qa_report` ; presets QA −14 LUFS Shorts, −16 podcast | Mesure globale d'un rendu stocké, pas de série temporelle par fenêtre, pas sur asset arbitraire |
| Forme d'onde MCP | `yourcut.audio_waveform` (lecture, peaks stockés, jamais de décodage) | Aucun niveau dB/LUFS |
| Mix MCP actuel | `yourcut.audio_mix_update` = `audio.set_gain` sur clip, plan approuvé | Rien d'autre en audio écriture |

Preuve relancée pour ce plan (2026-12-21) :
`python3 -m unittest yourcut.engines.ffmpeg.tests.test_ducking_loudness
yourcut.engines.ffmpeg.tests.test_dialogue_restoration` → **8 tests OK,
86,6 s**. Mesures synthétiques : ducking réduction musique fenêtre voix
**8,42 dB**, fenêtre calme **0,00 dB**, final **−13,98 LUFS / −9,04 dBTP** ;
restauration bruit **−8,55 dB**, bande 50 Hz **−44,18 dB**, pic de clic
**−22,93 dB**, voix **−0,15 dB** ; leveler voix −31,89 → −18,84 dB.
Qualité perceptuelle sur voix/musique réelles : **non vérifiée** (les deux
moteurs le déclarent eux-mêmes dans `unverified`).

### 1.2 Trois blocages d'intégration (à traiter avant les outils)

1. **Plan → job non branché.** `yourcut/mcp/jobs.py` refuse tout kind dont
   `approval_level != "none"` (`plan_approval_required`, fail-closed) :
   le branchement plan approuvé → job « viendra avec les moteurs ».
   Or un rendu ducking/restauration prend ~20 s même sur 6 s synthétiques
   (mesuré ci-dessus) : un outil plan synchrone bloquerait le transport
   stdio. La vague C doit donc d'abord livrer le lien plan→job (§3, lot C0),
   sinon les outils naîtront `write_not_available` comme
   `render_create`/`voice_generate` aujourd'hui.
2. **Pas de pont bundle ↔ moteurs FFmpeg.** `FfmpegEngine` exige un registre
   `asset_id → chemin relatif sous assets_root` construit par l'appelant ;
   personne ne le construit depuis un bundle (`grep` : seuls les tests
   instancient `DuckingMixer`/`DialogueRestorer`). Symétriquement, le WAV
   produit atterrit dans un dossier de job isolé et n'est jamais réenregistré
   comme asset du bundle (`asset_import` est lui-même non branché).
   `yourcut/core/assets.py` a déjà la pièce manquante côté registre
   (`AssetRegistry.resolve_for_engine`, copie par hash, approbation par plan),
   mais elle n'est reliée ni au serveur MCP ni aux moteurs.
3. **Nommage matrice incompatible.** La matrice propose
   `yourcut.audio.noise_reduce`, `yourcut.audio.declick`, etc. La regex des
   scopes (`yourcut/mcp/scopes.py` : `^yourcut\.[a-z][a-z0-9_]*$`) refuse un
   second point : ces noms seraient rejetés `unknown_tool`. La vague C retient
   la convention existante `yourcut.audio_*` et **3 outils** au lieu d'une
   dizaine (un par ligne catalogue) : les lignes 521/523/524/526/527 sont des
   presets d'une même chaîne, pas cinq outils.

### 1.3 Annulation coopérative absente côté processus

`yourcut/engines/_proc.py::run_bounded` borne timeout/sorties/fichiers mais
n'accepte pas d'événement d'annulation : `job_cancel` sur un ducking en cours
ne pourra tuer FFmpeg qu'au prochain point de contrôle entre passes.
À corriger dans le lot C0 (paramètre `cancel_event` optionnel, kill du groupe
de processus déjà implémenté) ou à documenter comme limite honnête du job.

## 2. Outils proposés (contrat)

Principes repris de l'existant, non négociables : paramètres typés bornés
(jamais chemin, URL, filtergraph, shell — déjà refusés par
`_FORBIDDEN_ARG_KEYS`), scope ≠ approbation, approbation humaine hors MCP sur
plan exact + hash, sortie = **nouvel asset**, l'original n'est jamais écrasé,
mesures retournées prises sur le fichier réellement rendu, `warnings` et
`unverified` propagés tels quels, aucun chemin serveur dans les résultats.

### 2.1 `yourcut.audio_meters_read` — lecture (lot C1)

- Scope `quantum:yourcut:read`, approbation `none`, `readOnlyHint=true`.
  Couvre 552/553 (et la détection clipping 531 en lecture).
- Entrée : `project_id`, exactement un de `asset_id` / `render_id`,
  `window_ms` (100–5000, défaut 400), `max_windows` (≤ 600, pagination par
  `offset_ms`). Aucun décodage si l'asset n'a pas de piste audio → erreur
  typée `no_audio_stream`.
- Moteur : nouvelle fonction hors ligne dans `yourcut/qa/` (réutiliser le
  runner borné de `analyze.py`) : `ebur128` pour momentary/short-term/
  integrated/true peak par fenêtre, `astats` pour peak/RMS par canal et
  comptage d'échantillons écrêtés. Ne pas dupliquer `qa_report` : celui-ci
  reste le verdict global d'un rendu ; `meters_read` est la série temporelle
  qui permet à l'IA de décider *où* agir (fenêtres voix/bruit pour §2.2/2.3).
- Sortie : `windows[] {start_ms, peak_dbfs[], rms_dbfs, momentary_lufs,
  short_term_lufs}`, `integrated_lufs`, `true_peak_dbtp`, `clipping
  {samples, first_at_ms}`, `source: "measured"`. Silence = `null`, jamais
  −inf ni sentinelle `MIN_DB` exposée.
- Honnêteté d'étiquette : c'est un **peak meter hors ligne**, pas un VU
  balistique et pas du temps réel. Le temps réel SoundCraft
  (`StripMeter`/`LoudnessReading`) est un lot séparé (C4, §3) car il exige
  une session de lecture vivante et un pont Rust→MCP qui n'existe pas ;
  `reset_levels` y est destructif pour les autres lecteurs, donc lecture
  par snapshot non destructif obligatoire le jour venu.

### 2.2 `yourcut.audio_ducking` — écriture, job (lot C2)

- Scope write, approbation **plan** (nouvel asset, aucune sortie externe,
  original intact ; pas d'approbation renforcée, contrairement à
  `render_create` qui peut envoyer des médias). Kind de job `audio_ducking`.
- Entrée = miroir typé de `DuckingJob` : `project_id`, `voice_asset_id`,
  `music_asset_id`, `output_name` (nom sûr validé), paramètres bornés aux
  mêmes plages que `DuckingParams` (threshold 0,001–0,5 ; ratio 1–20 ;
  attack 0,1–500 ms ; release 10–3000 ms ; `target_lufs` −40…−5 défaut −14 ;
  `true_peak_dbtp` −9…0 défaut −1), `voice_window`/`quiet_window` en ms
  entières (conversion s côté serveur, jamais de flottant libre du client
  pour les temps — cohérent avec le catalogue d'opérations).
- Sortie job : `output_asset_id` + hash, mesures du `DuckingResult`
  (LUFS avant/après, réduction fenêtre voix, changement fenêtre calme,
  true peak final), `warnings`, `unverified`. Réduction < 3 dB = warning
  déjà émis par le moteur, pas un échec silencieux ni un faux succès.
- Pose sur timeline : **hors outil**. Le mix ducké est un asset ; le placer
  reste une opération de plan ordinaire (`clip.add` via
  `timeline_apply_operations`), approuvée séparément. Même règle pour §2.3.
- Variante éditable (500) : la lane d'automation SoundCraft
  (`automation.ducking`) est le bon défaut *dans* une session SoundCraft
  (réversible, points éditables), le sidechain FFmpeg le bon défaut pour un
  mix voix+musique autonome. Ne pas fusionner les deux dans un `mode` :
  dispatch, undo et preuves diffèrent. Outil séparé
  `yourcut.audio_ducking_automation` en lot C4, via `craft_adapter` +
  règle sémantique allowlistée, quand le pont Craft sera branché au serveur
  (aujourd'hui `craft_adapter.py` n'est référencé que par ses tests).

### 2.3 `yourcut.audio_dialogue_restore` — écriture, job (lot C3)

- Scope write, approbation plan, kind `audio_dialogue_restore`.
  Couvre 521/523/524/526/527 comme **presets nommés** + paramètres bornés :
  `preset ∈ {dialogue_clean (défaut), noise_reduce, declick, hum_remove,
  voice_enhance}` ; chaque preset fixe les défauts de `DialogueParams`,
  tout dépassement reste dans les plages du moteur (highpass 20–150 Hz,
  hum 0/50/60, harmoniques 1–5, seuil declick 1–20, réduction 0–40 dB,
  plancher −80…−20 dB, leveler booléen + cible/plafond, ceiling 0,5–1,0).
  `voice_enhance` = `dialogue_clean` + leveler ; ne pas promettre
  dé-esseur/dé-rustle (absents, à annoncer dans la description de l'outil).
- Entrée : `project_id`, `asset_id`, `output_name`, `noise_window_ms`,
  `voice_window_ms` optionnelle. Si l'IA ne sait pas où sont bruit/voix,
  elle les obtient de `audio_meters_read` (§2.1) — c'est la raison d'être
  de l'ordre C1 avant C3.
- Sortie job : `output_asset_id` + hash, mesures du `DialogueResult`
  (réduction bruit/ronflement/clics, changement voix, LUFS avant/après,
  gain leveler, pic de sortie), `warnings`, `unverified` (qualité
  perceptuelle non jugée, tant qu'aucune QA d'écoute réelle n'a eu lieu).

## 3. Lots, dans l'ordre

- **C0 — Prérequis (bloquant).** (a) Lien plan→job dans `jobs.py`/`server.py` :
  `job_start` accepte `plan_id`/`plan_hash`/`expected_revision`, vérifie que
  les paramètres du job sont exactement ceux du plan approuvé (hash canonique
  déjà calculé par `JobManager`), consomme l'approbation une seule fois,
  refuse tout écart ; les kinds `audio_ducking`/`audio_dialogue_restore`
  déclarés `approval_level="plan"`. (b) Pont asset : construire le registre
  `FfmpegEngine` depuis le bundle via `AssetRegistry.resolve_for_engine`
  (hash revérifié), réenregistrer le WAV de sortie comme asset du projet
  (copie par hash, provenance `derived_from: [asset_ids]`, paramètres et
  mesures dans les métadonnées), jamais de chemin exposé. (c) `cancel_event`
  dans `run_bounded` ou limite documentée. (d) Enregistrement des 3 outils
  dans `scopes.py` (38 → 41 outils, compteurs et tests de scopes mis à jour),
  schémas dans `server.py`, descriptions FR honnêtes (limites incluses).
- **C1 — `audio_meters_read`** (lecture seule, aucun risque d'écriture,
  débloque le choix de fenêtres pour C2/C3).
- **C2 — `audio_ducking`** sur `DuckingMixer` inchangé.
- **C3 — `audio_dialogue_restore`** sur `DialogueRestorer` inchangé.
- **C4 — Différé, décisions séparées** : lane automation SoundCraft,
  meters temps réel, dé-esseur, séparation de stems (532–536, moteur
  séparé type Demucs, licence/poids à vérifier — hors vague C),
  débreath/résonances (522/525, `a_creer` dans la matrice).

Chaque lot : un seul push complet, tests d'abord, aucun déploiement dans le
MCP Quantum unique (dernière étape, décision Nlox inchangée).

## 4. Preuves exigées par lot (pas de « terminé » sans sortie réelle)

- C0 : tests négatifs — job sans plan refusé, paramètres ≠ plan refusés,
  approbation rejouée refusée, asset d'un autre projet refusé, sortie
  réenregistrée relue par `asset_list`/`asset_probe` avec hash concordant.
- C1 : asset synthétique à niveaux connus (sinus −20 dBFS, silence, pic
  écrêté) → peak/RMS/LUFS par fenêtre dans ±0,5 dB, clipping détecté,
  silence en `null`, pagination respectée.
- C2 : bout en bout MCP (plan_preview → approbation hors MCP → job_start →
  job_status) sur voix+musique synthétiques : réduction fenêtre voix ≥ 3 dB,
  fenêtre calme |Δ| ≤ 0,5 dB, LUFS final cible ±1, true peak ≤ plafond,
  idempotence (même clé = même job/asset, pas de double rendu).
- C3 : idem sur dialogue synthétique bruit+ronflement+clics : réductions
  mesurées > 0 dans les trois bandes, voix déplacée ≤ 6 dB sans leveler,
  pic de sortie ≤ ceiling, preset `voice_enhance` rapproche le RMS voix de
  la cible sans dépasser le plafond de gain.
- Tous : refus typés pour paramètres hors bornes, IDs à traversée, clés
  interdites (`path`, `filtergraph`, `approved`…) ; scopes lecture seule →
  outils d'écriture ni listés ni appelables.
- **Non vérifié à annoncer tant que ce n'est pas fait** : qualité
  perceptuelle sur voix/musique/dialogue réels, comportement sur longs
  fichiers (timeout moteur), appareil réel, UI (aucune dans cette vague).

## 5. Décisions à trancher par le parent / Nlox

1. Approbation **plan** (proposé) vs renforcée pour C2/C3 — argument plan :
   nouvel asset local, original intact, aucun envoi externe.
2. Presets de restauration (§2.3) vs paramètres seuls — proposé : presets
   nommés, paramètres bornés en surcharge, un seul outil.
3. Ordre C1→C2→C3 vs ducking d'abord — proposé : meters d'abord (lecture
   seule, sert aux deux autres), sauf si la priorité produit est le mix
   voix+musique des Shorts, auquel cas C2 avant C1 sans autre changement.
