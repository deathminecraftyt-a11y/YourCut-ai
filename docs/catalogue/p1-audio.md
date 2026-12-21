# P1 audio — sidechain natif, restauration dialogue, transcription branchée

Date : 2026-12-21 · Zone : `docs/catalogue/p1-audio.md` +
`yourcut/catalogue/p1_audio/` (logique pure, tests purs, aucun commit).
Source du constat : `docs/parite/audio.md` (P1 restauration, P2
sidechain, P3 transcription).

## Constat de départ (prouvé par l'audit parité)

1. **Sidechain absent** : le ducking existant est calculé depuis les
   plages de clips de la piste voix — un clip silencieux duck quand
   même, une voix forte hors clip ne duck pas. Les hôtes VST3/AU
   gardent leurs bus aux inactifs.
2. **Restauration dialogue : rien** — ni réduction de bruit, ni
   dé-click/dé-hum/dé-plosive, ni dialogue leveler.
3. **Transcription : coquille vide** — `setup.transcription_settings`
   ne stocke que `{enabled, language}` et une lane d'affichage, alors
   que le moteur réel existe déjà côté YourCut
   (`yourcut/captions/captions_job.py`, faster-whisper en processus
   séparé, sortie `yourcut.words/1`).

## Ce qui est livré ici

Bibliothèque standard uniquement, aucune E/S, aucun processus, aucun
chemin de fichier : des échantillons flottants normalisés entrent, un
résultat + un rapport sortent, l'entrée n'est jamais mutée. C'est le
contrat et le DSP de référence que le moteur Rust et le MCP brancheront
(voir « Reste à brancher » — hors de cette zone).

### 1. Sidechain natif — `p1_audio/sidechain.py`

- Clé = **signal réel** d'une autre piste : détecteur d'enveloppe,
  passe-haut de clé 24 dB/oct (2 biquads en cascade, anti-pompage
  grave), gain de clé.
- Modes `duck` (plafond de réduction, makeup interdit), `compress`
  (+ makeup), `gate` (expandeur piloté par la clé).
- Knee doux, attack/hold/release portés par le gain (le hold est le
  délai après la chute de la clé, il ne bloque jamais l'ouverture
  d'un gate), lookahead hors-ligne (la réduction commence avant le
  transitoire), gain lié entre canaux (image stéréo préservée).
- Routage typé `SidechainRoute` + `validate_routes` : auto-sidechain
  refusé (c'est un compresseur ordinaire), cycle de feedback refusé,
  piste inconnue et `processor_id` en double refusés.
- Presets : `preset_ducking_voix_musique` (≈ −10 dB au plateau,
  règle sound-design), `preset_compresseur_voix`,
  `preset_gate_dialogue`.
- `automation_points()` exporte la courbe en points `time_s/gain_db`
  élagués, écrivables dans la lane d'automation existante (éditable,
  ré-exécution idempotente côté appelant).

### 2. Restauration dialogue — `p1_audio/dialogue.py`

Chaîne à ordre fixe, chaque étage débrayable, rapport avant/après
systématique (`config_hash`, peak/RMS/DC, compteurs, warnings) :

1. dé-click (pic isolé interpolé, la pente légitime d'une voix n'est
   pas confondue avec un click) ;
2. passe-haut biquad (ronronnement, plosives, DC) ;
3. dé-hum : notches 50/60 Hz + harmoniques (Q 12 par défaut : assez
   étroit, transitoire court), réduction mesurée par Goertzel dans le
   rapport ;
4. réduction de bruit spectrale (STFT radix-2, Hann, overlap-add,
   gain de Wiener borné, lissage anti-artefacts musicaux), profil
   **appris sur une sélection de bruit seul** (`noise_range_s`) ou
   estimé par percentile bas — le rapport dit lequel, et l'estimation
   déclenche un warning d'écoute ;
5. dé-esseur dynamique (atténue la composante haute fréquence quand
   elle domine) ;
6. dialogue leveler (gain lent vers un RMS cible, **jamais de
   remontée du silence**) ;
7. plafond de sortie avec comptage des échantillons limités.

Presets : `preset_dialogue_leger`, `preset_dialogue_telephone(hum_hz)`,
`preset_dialogue_voix_ia`.

Honnêteté intégrée : l'écrêtage source est compté et signalé comme
non restaurable, le silence total est signalé, un profil de bruit
fourni avec la réduction éteinte est refusé plutôt qu'ignoré.

### 3. Transcription branchée au contrat — `p1_audio/transcription.py`

La porte entre le moteur existant et la lane, fail-closed :

- `TranscriptionSettings` = miroir typé de la coquille SoundCraft
  `{enabled, language}` ; désactivé = refus typé, pas un silence.
- `TranscriptionRequest` par `asset_id` + `asset_sha256` (jamais un
  chemin libre), modèle en liste fermée
  (`tiny|base|small|medium|large-v3`), `word_timestamps` obligatoire,
  local par défaut — un moteur non local exige `allow_cloud=True`
  explicite. `job_key()` = clé d'idempotence déterministe.
- Moteur injecté par protocole (`transcribe(request) -> document`) :
  l'adaptateur de production enveloppe le job faster-whisper
  existant ; les tests prouvent le branchement avec un faux moteur,
  sans modèle ni processus.
- `validate_words_document` avant toute entrée en lane : schéma
  `yourcut.words/1` exact, mots monotones dans la durée déclarée,
  probabilités bornées, ids uniques, **source provisoire refusée**
  (timings estimés ≠ transcription), toute clé `path/url/token/
  secret/...` refusée récursivement, langue rendue ≠ langue demandée
  refusée, modèle rendu ≠ palier demandé refusé, durée incohérente
  avec l'asset refusée.
- Produits dérivés purs : `cues()` (jamais à cheval sur pause >
  0,8 s ni ponctuation finale, locuteur préfixé si diarisation),
  `to_srt()`/`to_vtt()` assainis (le texte transcrit est une donnée,
  jamais du balisage), `search()` insensible aux accents,
  `low_confidence_words()`, et `cut_plan(word_ids)` — édition par le
  texte : mots supprimés → plages à couper fusionnées + complément à
  garder, en plan à approuver, aucune coupe appliquée ici.

## Preuves

```bash
python3 -m unittest yourcut.catalogue.p1_audio.tests.test_p1_audio -v
# Ran 26 tests — OK (signaux synthétiques déterministes, aucune E/S)
```

Couverture saillante : clé silencieuse = aucun duck (régression vs
ducking par clips), ducking voix→musique mesuré en dB, lookahead
avant transitoire, hold après chute, gain stéréo lié, gate qui se
referme, passe-haut de clé contre le grave, cycles de routage
refusés ; click réparé, hum 50 Hz + harmonique réduits > 15 dB voix
préservée, bruit appris réduit voix préservée, leveler qui ne
remonte pas le silence, dé-esseur sélectif, écrêtage signalé ;
transcription branchée de bout en bout sur faux moteur, recherche
accent-insensible, SRT/VTT, plan de coupe fusionné, provisoire/
chemin/cloud/modèle refusés.

Quatre échecs initiaux ont corrigé le DSP, pas les tests : dé-click
trop strict sur pente de voix, notch Q 30 au transitoire trop long,
release de gate porté par le détecteur au lieu du gain, passe-haut
de clé 1 pôle trop faible (→ 24 dB/oct). Un cinquième : le hold
bloquait l'ouverture du gate.

## Limites assumées (non vérifié / hors périmètre)

- **Performance** : DSP Python pur de référence — correct et testé,
  mais pas temps réel ni adapté aux longs fichiers 48 kHz stéréo
  (surtout la STFT). Le portage Rust dans SoundCraft est le chemin
  de production ; ce module fixe le comportement et les oracles.
- Pas de réparation spectrale interactive type RX, pas d'isolation
  de voix IA, pas de séparation de stems, pas de dé-rustle/dé-crackle
  fin, pas de ducking multibande.
- Aucune écoute réelle, aucun appareil réel, aucun modèle whisper
  exécuté ici : qualité audio et transcription réelle non prouvées.
- Diarisation : le contrat transporte `speaker`, le moteur qui le
  produit reste à brancher.

## Reste à brancher (autres zones, pour le parent)

1. **Moteur SoundCraft** : bus de clé dans `crates/mix`, processeurs
   duck/compress/gate + chaîne dialogue dans `crates/dsp` en suivant
   ces oracles, bus aux sidechain VST3/CLAP/AU, UI de sélection de
   clé et du preset dialogue (style Quantum), lane de transcription
   alimentée par `cues()`.
2. **Adaptateur transcription** : envelopper
   `yourcut/captions/captions_job.py` derrière le protocole (résolution
   `asset_id` → fichier dans la couche job, jamais dans le contrat),
   brancher `setup.transcription_settings` sur
   `TranscriptionSettings`.
3. **MCP** : outils `yourcut.audio_sidechain_*`,
   `yourcut.dialogue_restore`, `yourcut.transcription_*` derrière
   plan + approbation, en exposant `summary()`/rapport et jamais de
   chemin ; déploiement MCP toujours en dernière étape.
4. **QA** : écoute avant/après sur voix téléphone réelle, ducking sur
   mix voix+musique réel, transcription FR réelle avec le modèle
   `small`, captures UI clair/sombre multi-écrans.
