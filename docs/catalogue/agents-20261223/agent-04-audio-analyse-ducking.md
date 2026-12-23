# Agent 4/15 — music_analyze + ducking + analyse audio (kick/snare/hat, puissance par bande, shakes)

Date : 2026-12-23. Lecture seule, aucun code modifié, aucun push.
Skill lu : `~/workspace/custom-skills/yourcut-edit-sync-nlox/SKILL.md` (méthode Gojo v2 de Nlox).
Base lue : HEAD `2c08953`, music_analyze amélioré au commit `3626f92`
(« puissance par beat et shakes les plus forts seulement »).
Attention : l'arbre de travail était déjà modifié par d'autres agents de la vague
(`yourcut/mcp/registry_tools.py` +278 lignes non commitées au moment de la lecture) ;
les numéros de ligne ci-dessous valent pour cet instantané.

## Preuves exécutées

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.engines.music.tests.test_music_analyze \
  yourcut.engines.music.tests.test_sfx \
  yourcut.engines.music.tests.test_cut_recommendations \
  yourcut.engines.ffmpeg.tests.test_ducking_loudness
→ Ran 31 tests in 94.675s — OK
  [real] LUFS music=-20.35 voice=-18.95 unducked=-18.43 ducked=-19.47
         final=-13.97 tp=-8.99 ; réduction musique fenêtre voix 8.42 dB ;
         quiet-window change 0.00 dB ; warnings=[]
```

31 tests verts, mais 95 s pour 4 modules : la suite audio est lente
(analyses synthétiques 16-24 s répétées, ffmpeg réels), à garder en tête pour la CI.

## État prouvé (ce qui marche vraiment)

- `yourcut.music_analyze` (MCP lecture seule, hors cœur I) et CLI
  `yourcut music analyze <fichier> --json` partagent le même moteur
  (`yourcut/engines/music/analyze.py`, 993 lignes, ffmpeg + numpy, aucun réseau).
  Confinement fichier/asset vérifié par test (`../` refusé).
- Datation P0-1 : onset raffiné par bande (grave 20-160 Hz kick, médium
  160-4000 Hz accent), latence compensée, recalage grille double-croches
  seulement si BPM conf ≥ 0,5 et fit ≥ 0,6 ; sinon temps brut + `ecart_ms`/`conf`
  honnêtes. Test synthétique type Gojo (96 BPM, phase 0,078) vert.
- Puissance (3626f92) : `beat_power` aligné sur `beats`, `accent_power_top`
  (12 max), shakes limités aux plus puissants (auto ≈ durée/1,6, borné 5-40,
  `max_shakes` 0-100), séparation min 0,24-0,40 s, rotation ≤ 0,65°,
  amp 16-36 px, decay 0,15-0,24 s. L'ancien bug « 40 premiers accents,
  rotation 2,4° » est corrigé et testé.
- SFX large bande (`sfx.py`, 369 lignes) séparé des beats/cuts : impact/boom/
  pop/whoosh/riser en `[t,force,type,conf,dur_s]`, outlier vs pattern répété.
- Ducking moteur (`yourcut/engines/ffmpeg/ducking.py`) : sidechaincompress
  réel (clé = voix), loudnorm 2 passes mesurée, mesures avant/après sur les
  fichiers rendus, QA finale qui lève si LUFS hors ±2 ou TP au-dessus du plafond
  +0,3. Test réel synthétique : réduction 8,42 dB sous la voix, 0,00 dB hors voix.
- Normalisation (`_run_normalize`, registry_tools.py:2530) : loudnorm 2 passes
  mesurée, refus typé si loudness non mesurable avant demande d'approbation.

## Constats classés

### P0 — WAV détachés : ducking/normalisation ne rejoignent jamais le montage

`audio_ducking_create` et `audio_normalize_create` produisent un WAV publié par
`_publish_artifact` (registry_tools.py:1928) dans `<bundle>/exports/art_*.wav`
+ sidecar JSON. Rien d'autre : pas d'entrée asset dans le document projet,
pas de clip timeline, pas de révision incrémentée, et l'`artifact_id` n'est
accepté par aucun outil de montage (seul `publish_create` résout un artefact
d'export, pour une vidéo). Une IA qui duck/normalise obtient donc un fichier
orphelin qu'elle ne peut ni poser sur la timeline ni réutiliser comme asset
sans réimport manuel hors MCP. C'est le trou principal de la zone : le moteur
est réel et mesuré, le branchement produit ne l'est pas.
Correctif attendu : option `attach` (défaut vrai ?) qui enregistre le WAV comme
asset du projet (kind audio, provenance outil+params+sha256) et/ou remplace le
clip musique ciblé sur la timeline, révision incrémentée, le tout dans la même
approbation signée. À défaut, documenter honnêtement « artefact détaché » dans
la description de l'outil et le guide.

### P0 — Mesures « 1re seconde » suspectes : fenêtre voix codée en dur à (0, 1 s)

Côté MCP, la fenêtre de mesure du ducking est forcée :
`window = min(1.0, durée voix)` puis `voice_window=(0.0, max(window, 0.1))`
(registry_tools.py:2466-2475). Même pattern pour le dialogue
(`noise_window=(0.0, …)`, ligne 2495-2503). Conséquences :

- Si la voix commence après 1 s (intro, silence, clap), `music_reduction_db`
  mesure une zone sans voix : réduction ≈ 0, warning « weak ducking » mensonger,
  ou pire réduction fortuite présentée comme preuve.
- `quiet_window` n'est jamais exposé côté MCP : la preuve « ce n'est pas une
  simple baisse de volume » (0,00 dB hors voix dans le test moteur) est
  inaccessible à l'IA cliente ; `quiet_change_db` n'est même pas renvoyé.
- Aucun offset voix/musique : les deux assets démarrent à 0, `amix=duration=longest`
  (ducking.py:171,177). Impossible de ducker une voix posée à 3,2 s sur la
  timeline, ni de borner la sortie à la durée du clip. Le mix produit ne
  correspond à aucune position de timeline réelle.
- Le RMS « avant » est mesuré sur le fichier musique source, le « après » sur
  le stem resamplé 48 kHz stéréo : comparable en pratique, mais ce n'est pas
  le même signal de référence (canaux/fréquence différents).

Correctif : exposer `voice_window`/`quiet_window` optionnels bornés, sinon
détecter automatiquement la fenêtre voix la plus énergique (RMS par 100 ms sur
l'asset voix) et une fenêtre calme, et renvoyer les fenêtres utilisées dans
`measurements`. Ajouter `voice_offset_s`/`music_offset_s`/`duration_s` bornés.

### P1 — Pas de classification kick/snare/hat : seulement kick/accent

`_accents` (analyze.py:336) étiquette `kick` si le grave de la frame dépasse le
80e percentile global du morceau, sinon `accent`. Aucune distinction snare
(bruit + corps 150-250 Hz + présence) ni hat (haut 6-10,5 kHz, decay court),
alors que les 6 bandes de puissance existent déjà en interne
(`POWER_BANDS`, analyze.py:98 : 20-80, 80-160, 160-500, 500-2000, 2000-6000,
6000-10500) mais ne sont **pas exposées** : l'IA reçoit un scalaire
`beat_power`/`accent_power_top` sans savoir quelle bande porte la puissance.
Un shake « bass » sur un hat fort ou un cut calé sur une snare sont donc
indécidables depuis la sortie. Limites associées : décodage mono 22 050 Hz
(`-ac 1 -ar 22050`) — Nyquist 11 025 Hz, l'air des hats/cymbales est tronqué,
la stéréo (pan, largeur) est perdue ; étiquette relative au morceau (un kick
d'intro dans un morceau au drop très grave devient « accent »).
Correctif : exposer la puissance par bande compacte (ex. `band_power_top` ou
6 valeurs 0-1 par accent du top / par beat en détail full), classifier
kick/snare/hat/accent par profil spectral + decay, avec `conf` par type.

### P1 — Shakes : mieux dosés, mais pas encore la recette du skill

Par rapport au skill (moyen = drop + downbeats post-drop seulement, ±0,55°,
punch +6,5 % ; petit = accents forts choisis, ±0,30° ; **rien sur intro/build**) :

- `rec.shakes` (analyze.py:724+) ne filtre que l'outro : des shakes peuvent
  tomber sur l'intro/build, cassant le contraste du drop.
- Pas d'ancrage downbeat/drop : classement purement par puissance relative.
  La puissance est normalisée par percentiles du morceau (le plus fort ≈ 1 par
  construction) : un morceau calme sans drop produit quand même des shakes
  « impact » power ≥ 0,8, sans porte absolue en dB (seul le silence ≤ -80 dBFS
  est gardé).
- Amplitude max 0,65° / punch 9 % > recette moyen (0,55° / 6,5 %) ;
  `amp_px` 16-36 suppose une largeur ~1080 sans paramètre de résolution.
- Un shake recommandé n'est pas garanti d'être sur un cut de `cuts_s`
  (deux listes indépendantes) ; les SFX détectés ne sont pas fusionnés aux
  shakes/textes recommandés, alors que le skill demande cut+shake+texte
  synchronisés sur le SFX déjà présent, sans doublon.
- `rec.velocity` au drop propose `zoom_pct: 145, rot_deg: 6`
  (analyze.py:801) : contraire au skill (zoom modéré 1,08×, tête entière,
  shake ±0,55°). Une IA qui suit la reco produit exactement l'edit rejeté v1.

Correctif : aligner `rec.shakes`/`rec.velocity` sur la recette (post-drop,
downbeats d'abord, plafonds 0,55°/6,5 %, intro/build exclus sauf demande),
fusionner SFX→shake/texte, garantir shake ⊆ cuts ou signaler l'écart.

### P1 — Couverture accents : plafond global et distance min

- `max_accents=80` par défaut, sélection des plus forts **globalement**
  (`_accents`) : sur 60 s à 120 BPM (120 beats), les zones calmes perdent tous
  leurs accents, les cuts recommandés y ont des trous non signalés comme tels.
  Pas de quota par section/seconde.
- Distance min 0,18 s entre accents : à 180 BPM, un demi-beat = 167 ms,
  les demi-beats forts (≥ 0,70 dans le skill) sont structurellement manqués ;
  à 150+ BPM les double-croches (100 ms) aussi.
- `_drop` (analyze.py:690) cherche à partir de 1 s et exige 2 s après :
  un drop de hook à 0,5 s ou en fin de Short est invisible. Première seconde
  aussi fragile côté puissance : `_power_features` (analyze.py:363) avec
  `pre = slice(max(0,i-4), max(1,i))` inclut la frame elle-même pour i=0,
  contraste/band_rise biaisés au tout début (et symétriquement en fin).
- Temps relatifs à `start_s` sans avertissement : avec `start_s=10`, tous les
  beats/cuts sont relatifs au segment, seul `src.start_s` le dit ; une IA peut
  poser les cuts 10 s trop tôt. Ajouter un `warn` explicite ou des temps absolus.

### P2 — Normalisation sans porte QA de sortie

`_run_normalize` mesure avant/après mais ne lève jamais si la sortie est loin
de la cible ou au-dessus du true peak (contrairement au ducking) : elle renvoie
le WAV avec les mesures, à l'IA de remarquer. `linear=true` forcé sans repli
documenté quand le plafond TP empêche la normalisation linéaire. Sortie
`pcm_s16le` 48 kHz figée (pas de 24 bits comme le bounce SoundCraft).
Correctif : même QA que le ducking (échec typé ou warning explicite dans
`measurements.warnings` si |LUFS-cible| > 1 ou TP > plafond).

### P2 — Divers

- Schéma de sortie MCP de `music_analyze` incomplet (registry_tools.py:945) :
  déclare schema/bpm/beats/accents/sfx/drop/sections/rec, pas `beat_power`,
  `accent_power_top`, `grid`, `loud`, `warn` — un client strict peut les ignorer.
- `_loudness` (analyze.py) ne mappe pas `0:a:0` (contrairement au ducking) :
  sur une vidéo multi-pistes, la piste mesurée n'est pas garantie être celle analysée.
- Sections à granularité 1 s, labels heuristiques (énergie normalisée p99) :
  utilisables comme indication, pas comme vérité de structure ; déjà présenté
  avec `conf`/`warn`, c'est honnête.
- `DuckingOperation`/`ducking_envelope` (craft_adapter_operations.py:983,1053)
  savent écrire une enveloppe de volume sur un clip timeline — le chemin
  « attaché » existe en interne mais n'est branché à aucun outil MCP ; c'est le
  candidat naturel pour corriger le P0 détaché sans nouveau moteur.
- Aucun test ne couvre : voix commençant après 1 s (fenêtre MCP), drop < 1 s,
  morceau > 80 accents, snare/hat (inexistants), shake sur intro, réutilisation
  de l'artefact ducking/normalize dans un montage.

## Plan de correction proposé (ordre)

1. **Fenêtres de mesure honnêtes** (ducking + dialogue) : détection auto
   fenêtre voix/calme ou paramètres bornés exposés, fenêtres renvoyées,
   `quiet_change_db` exposé. Test : voix à 2,5 s, réduction mesurée là, pas à 0-1 s.
2. **Rattacher les WAV** : asset projet + pose/remplacement clip timeline dans
   la même approbation (ou enveloppe `DuckingOperation` sur le clip musique),
   révision incrémentée. Test bout en bout MCP : duck → clip présent → render.
3. **Puissance par bande exposée + types kick/snare/hat** avec conf, en gardant
   la sortie compacte (top accents + beats en full). Tests synthétiques
   kick/snare/hat séparés et en pattern.
4. **Recos alignées skill** : shakes post-drop/downbeats, plafonds recette,
   velocity sans zoom 145 %/rot 6°, SFX fusionnés shake/texte, shake ⊆ cuts.
5. **Couverture** : quota d'accents par section, distance min adaptée au BPM,
   drop dès 0 s, garde `_power_features` aux bords, warn temps relatifs.
6. **QA normalisation** + schéma de sortie MCP complet + `-map 0:a:0` loudness.

## Non vérifié

- Aucun fichier réel de Nlox analysé (musiques Gojo absentes de ce périmètre) :
  chiffres ci-dessus = tests synthétiques du dépôt, rejoués verts.
- Qualité perceptuelle du ducking sur voix/musique réelles : non jugée
  (le moteur le dit lui-même dans `unverified`).
- Comportement en production MCP Quantum (relais, scopes) : hors zone, lecture
  du seul code local.
- L'arbre bougeait pendant l'audit (autres agents) : revérifier les lignes
  registry_tools.py avant correction.
