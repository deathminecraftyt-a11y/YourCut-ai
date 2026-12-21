# Parité audio — SoundCraft (YourCut) vs Pro Tools / Fairlight

Date : 2026-12-21 · Agent 3/5 · Périmètre audité : `craft/soundcraft` (lecture seule, aucun commit).
Méthode : inventaire du code (commandes moteur, plugins DSP, hôtes de plugins, interchange),
recherches ciblées par fonction, lecture des implémentations ducking/loudness et de leurs tests.
Skill de référence lu : `video-sound-design` (ducking ≈ −10 dB sous la voix, stems séparés,
mesure LUFS plutôt qu'écoute).
Non vérifié par exécution : `cargo` absent de cette machine, les tests cités n'ont pas été relancés.

## Verdict court

SoundCraft est déjà un DAW post-production sérieux (playlists, clip gain/effects, Elastic Audio,
Beat Detective, strip silence, room tone, VCA, dossiers, aux/sends pré-post, compensation de
latence, freeze/commit, surround jusqu'au 9.1.6 + ambisonics, bounce stems, BWF horodaté).
L'écart avec Pro Tools / Fairlight ne se situe pas dans le montage ni le mixage de base, mais dans
**quatre familles** : (1) restauration/nettoyage de dialogue, (2) sidechain et traitement
dynamique moderne, (3) outils IA/texte (transcription, isolation de voix), (4) interchange et
immersif objet (AAF export, ADM/Atmos). Pour l'usage YourCut (voix + musique, Shorts/YouTube,
montage piloté par IA), les priorités 1 à 5 ci-dessous couvrent l'essentiel du manque réel.

## Vérification demandée : ducking et loudness (déjà codés)

### Ducking — présent, mais hors UI et basé sur les clips, pas sur le signal

- Implémenté : commande moteur `automation.ducking` « Duck Under Voice »
  (`crates/engine/src/cmd/mix/ducking.rs`). Défaut −10 dB (règle du skill), attack 100 ms,
  release 400 ms, fusion des phrases à moins de 250 ms (anti-pompage), automation de volume
  éditable écrite sur la piste musique, ancres préservant la courbe existante hors zone,
  ré-exécution idempotente. Tests unitaires présents dans le même fichier (plateau à −10 dB,
  fusion attack+release, voix à 0, conservation d'un ride hors zone).
- Limites prouvées :
  - **Aucune entrée sidechain** : le commentaire du fichier le dit explicitement. Le ducking est
    calculé depuis les plages de clips non mutés de la piste voix, pas depuis le niveau audio
    réel : un clip voix silencieux duck quand même, une voix forte hors clip ne duck pas.
    Pro Tools/Fairlight font du ducking par compresseur sidechain (ou Dialogue Leveler chez
    Fairlight) qui suit l'enveloppe réelle, avec seuil/ratio/lookahead.
  - **Pas d'UI** : la commande est déclarée sans menu (`[]`, `crates/engine/src/cmd/mix.rs`
    l.196-202) et aucun code `ui-egui` ne référence le ducking. Accessible seulement via
    CLI/MCP/agent — cohérent « fait pour les IA », mais invisible pour un humain dans l'app.
  - Une seule piste voix, plateau plat (pas de courbe proportionnelle au niveau de la voix),
    pas de ducking multibande (baisser seulement les fréquences de la voix, façon Fairlight/
    Pro Tools avec EQ dynamique sidechain).

### Loudness — présent au bounce, absent en temps réel

- Implémenté : `LoudnessMeter` ITU-R BS.1770 / EBU R128 (`crates/dsp/src/meter.rs`) :
  momentary 400 ms, short-term 3 s, intégré gated (−70 LUFS absolu, −10 LU relatif),
  true peak 4× oversamplé. Tests de calibration présents
  (`crates/dsp/tests/it/offline_meters.rs` : 997 Hz à −20 dBFS stéréo → −20 LUFS ±0,1).
- Au bounce (`crates/engine/src/io.rs`, `LoudnessPreset`) : 3 presets — Shorts/YouTube
  −14 LUFS, Podcast −16, Broadcast EBU R128 −23, plafond −1 dBTP, un seul gain linéaire
  (aucun limiteur, choix assumé et documenté), verdict pass/warn/fail, exposé dans le dialogue
  Bounce de l'UI (`crates/ui-egui/src/dialogs.rs`) et dans le MCP (`loudness_preset`).
  C'est au niveau de Fairlight (loudness au bounce) et mieux que Pro Tools natif (qui exige
  un plugin tiers type Insight/WLM pour la mesure, la normalisation restant manuelle).
- Limites prouvées :
  - **Aucun meter loudness temps réel dans l'UI** : `LoudnessMeter` n'est utilisé que par le
    bounce (`crates/engine/src/io.rs`) et les tests ; rien dans `ui-egui` ni `mix/meter.rs`.
    Fairlight affiche momentary/short-term/intégré en continu pendant le mix.
  - Pas de **LRA** (loudness range), pas de loudness **dialogue-gated** (cible Netflix −27 LUFS
    dialogue, ATSC A/85 −24 LKFS absents des presets), pas de preset libre (cible/tolérance
    personnalisées), pas d'historique/graphe de loudness, pas d'analyse d'un fichier importé
    sans bounce (Fairlight/Pro Tools via plugins : mesure sur clip).

## Ce qui est déjà au niveau (ne pas refaire)

- Montage : playlists et comping, clip gain + enveloppe, clip effects, fades 5 formes,
  strip silence, room tone fill, heal, consolidate, Elastic Audio, Beat Detective, tab to
  transient, quantize, time-stretch/pitch-shift/varispeed/speed ramp offline (AudioSuite-like,
  `crates/engine/src/cmd/audiosuite.rs`).
- Mixage : aux/bus, sends pré/post-fader avec pan surround, VCA, dossiers, master faders,
  automation (modes, trim, coalesce clip gain↔volume, thin), compensation de latence plugin,
  freeze/commit, formats mono→9.1.6 + ambisonics 1er ordre, panner XYZ/divergence/centre/LFE
  (`crates/engine/src/cmd/surround.rs`).
- Plugins intégrés (32, `crates/dsp/src/plugins.rs`) : EQ 1/7 bandes + CleanQ (EQ dynamique
  par bande), compresseur, expander/gate, dé-esseur (EQ dynamique), maximizer, channel strip,
  reverbs room/plate, delay, chorus/flanger/phaser, saturateur, pitch shifter, dither, synthé,
  drums, sampler. Hôtes tiers : VST3, CLAP, AU (macOS).
- Livraison : bounce mix + stems par bus, WAV/AIFF/FLAC 16/24/32f, dither, fold-down stéréo
  ITU, BWF avec TimeReference timecode, normalisation crête ou loudness (ci-dessus).
- Divers pro : import AAF (médias externes ou embarqués, relink), import/export session data,
  audio→MIDI (`pitch_detect`), score export, vidéo de référence.

## Manques prioritaires (prouvés par absence dans le code)

### P1 — Nettoyage/restauration de dialogue : rien

Aucune réduction de bruit, aucun dé-click/dé-crackle/dé-hum/dé-plosive/dé-rustle, aucune
réparation spectrale (recherches `noise reduc`, `declick`, `spectral` : 0 résultat utile ;
`spectral` n'existe que pour la détection de transients). Fairlight intègre Noise Reduction,
De-Hummer, De-Esser avancé, Dialogue Processor ; Pro Tools s'appuie sur RX (ARA/AudioSuite).
Pour YourCut (voix IA, enregistrements téléphone/tablette), c'est le manque le plus visible :
un souffle ou un ronflement ne peut pas être traité sans plugin tiers — et encore, sans
sidechain ni ARA (voir P2/P4), l'intégration reste basique.
Effort : dé-hum + gate spectral simple (soustraction spectrale avec profil de bruit appris sur
une sélection) = **M (1-2 sem.)** en réutilisant la FFT existante ; réparation spectrale
interactive façon RX = **XL**, à ne pas viser.

### P2 — Sidechain : absent partout

Documenté dans le code : VST3 « sidechain (aux buses are kept inactive) »
(`crates/vst3-host/src/lib.rs`), AU « sidechain/extra buses » non hébergés
(`crates/au-host/src/lib.rs`), ducking sans sidechain (ci-dessus). Le compresseur intégré n'a
qu'un sidechain high-pass interne. Conséquences : pas de ducking temps réel, pas de
compresseur déclenché par la voix, pas de gate sidechain, plugins tiers de ducking (TrackSpacer
etc.) inutilisables. Pro Tools et Fairlight le font nativement sur chaque dynamique.
Effort : **L (3-6 sem.)** — routage d'un bus de clé dans `crates/mix`, entrée aux dans les
hôtes VST3/CLAP/AU, UI de sélection de clé. C'est le chantier structurant qui débloque aussi
le ducking « vrai ».

### P3 — Transcription et édition par le texte : coquille vide

`setup.transcription_settings` ne stocke que deux flags (`enabled`, `language: 'en'` —
`crates/engine/src/cmd/setup_more.rs` l.122-130) et une lane d'affichage ; aucun moteur de
speech-to-text, aucune recherche dans la transcription, aucun sous-titre. Pro Tools a la
transcription intégrée (recherche, édition par texte) ; Fairlight/DaVinci a les sous-titres
auto et l'édition texte. Pour YourCut (Shorts, voix off, sous-titres), c'est un manque direct,
d'autant que le pipeline vidéo a déjà besoin de sous-titres.
Effort : **M-L (2-4 sem.)** avec un modèle local libre (whisper.cpp/équivalent) en moteur
séparé, lane de transcription + export SRT ; l'édition par le texte (couper le clip en coupant
le texte) = +**M**.

### P4 — ARA et correction de pitch : placeholder

Le catalogue de parité marque « ARA Plugins > Melodyne » en placeholder non interactif
(`crates/engine/src/catalog.rs` l.86-92, 121-122 : « no plug-in extension host in the engine
yet »). Pas de correction de hauteur note à note, pas d'alignement vocal (VocAlign), pas de
time-stretch par phonème. Pro Tools : ARA 2 (Melodyne, RX, Auto-Tune) ; Fairlight : pitch
correction intégrée. `pitch_detect` existe déjà (audio→MIDI) : une correction de pitch simple
(détection + pitch-shift par segment, façon Fairlight) est faisable sans ARA.
Effort : correction pitch intégrée basique **M-L (2-4 sem.)** ; hôte ARA 2 complet **XL**,
à écarter sauf demande explicite.

### P5 — Dialogue leveler / isolation de voix : rien

Aucun équivalent du Dialogue Leveler Fairlight (gain riding automatique de la voix) ni
d'isolation de voix type DaVinci Voice Isolation / Pro Tools via plugins IA ; aucune
séparation de stems (voix/musique) sur un fichier importé. Pour des vidéos IA où la musique
et la voix arrivent parfois déjà mixées, la séparation de stems est très demandée.
Effort : leveler (enveloppe + gain cible, proche du ducking existant) **S-M (3-5 j)** ;
séparation de stems via modèle libre en moteur séparé **M (1-2 sem.)** + poids/licence à valider.

### P6 — Interchange post : import seulement

AAF en import uniquement (aucun `export_aaf`), pas d'OMF, pas d'EDL, pas de reconform
(change list) quand le montage image change, conversion de sample rate non implémentée dans
l'import AAF (`crates/engine/src/aaf.rs` l.91). Fairlight/Pro Tools échangent AAF/OMF dans
les deux sens et Pro Tools a le reconform via Field Recorder workflows ; aucun workflow
Field Recorder / métadonnées BWF iXML (recherche de prises par métadonnées) ici.
Effort : export AAF **L (3-5 sem.)** ; reconform basique (décalage de clips selon EDL)
**M** ; priorité basse tant que YourCut reste mono-poste, haute dès qu'un aller-retour avec
un monteur externe est requis.

### P7 — Immersif objet / Atmos : formats oui, objets non

Les formats de canal existent (jusqu'à 9.1.6) mais le catalogue le dit : « object routing
isn't implemented: no immersive renderer yet » (`catalog.rs` l.119). Pas d'objets audio,
pas d'export ADM BWF, pas de renderer binaural, pas de re-renders. Pro Tools (Atmos natif)
et Fairlight (immersif complet) sont loin devant.
Effort : **XL** (renderer + ADM + binaural). À ne lancer que si une livraison Atmos est
demandée ; le 5.1/7.1 canal suffit pour l'instant.

### P8 — Bounce et formats de livraison incomplets

WAV/AIFF/FLAC seulement : pas de MP3/AAC/Opus (Pro Tools et Fairlight exportent les formats
compressés, Fairlight directement dans la livraison vidéo). Pas de file de bounces multiples
(multi-mix : full/stems/M&E en une passe), pas de bounce « loudness » sur les stems,
AudioSuite limité aux plugins intégrés (« offline processing runs built-in plugins only »,
`audiosuite.rs` l.69) alors que Pro Tools rend les plugins tiers hors ligne.
Effort : MP3/AAC/Opus via encodeur libre **S-M (2-4 j)** ; file multi-bounce **S** ;
AudioSuite tiers **M** (dépend de la stabilité des hôtes hors ligne).

### P9 — Reverb à convolution, multibande, match EQ : absents

Reverbs algorithmiques room/plate seulement (aucune convolution/IR), pas de compresseur
multibande, pas de match EQ (copier l'EQ d'une référence — utile pour raccorder des voix IA).
Fairlight et Pro Tools (plugins stock) couvrent les trois.
Effort : convolution **M (1-2 sem.)** ; multibande **S-M** (réutilise CleanQ + dynamique) ;
match EQ **S-M**.

### P10 — ADR / Foley / bibliothèque de sons : absents

Aucun système de cues ADR (bips de départ, streamer, liste de cues, enregistrement en boucle
sur cue), aucun sampler Foley piloté, aucune bibliothèque d'effets sonores cherchable par
métadonnées (Fairlight : Sound Library + Foley sampler ; Pro Tools : Workspace/SoundBase).
Le sampler intégré existe mais sans bibliothèque. Pour YourCut, une banque SFX cherchable
(les 58 effets synthétisés du skill `video-sound-design` en seraient un bon contenu de départ,
libre de droits) vaut plus que l'ADR complet.
Effort : bibliothèque SFX + recherche **M** ; ADR cues basiques **M** ; Foley sampler **M-L**.

### P11 — Hôtes de plugins : limites documentées

Pas d'AAX (format Pro Tools — normal, propriétaire), AU sans éditeurs Cocoa ni AUv3,
VST3 sans traitement 64-bit ni `IMessage`, CLAP éditeurs embarqués non hébergés sur macOS,
crash d'un plugin = crash de l'app (in-process, documenté dans les trois hôtes).
Effort : isolation par processus **L** ; éditeurs AU **M** ; priorité selon retours utilisateurs.

## Ordre recommandé (impact YourCut / effort)

| # | Chantier | Effort | Pourquoi d'abord |
|---|----------|--------|------------------|
| 1 | UI du ducking existant + ducking sur enveloppe réelle (analyse du niveau voix, pas des clips) | S (2-4 j) | Le moteur existe ; le rendre visible et juste suffit pour 90 % des cas voix/musique |
| 2 | Meter loudness temps réel dans l'UI + presets libres + LRA | S-M (3-6 j) | `LoudnessMeter` existe ; Fairlight-parité immédiate pendant le mix |
| 3 | Dialogue leveler (gain riding voix) | S-M (3-5 j) | Même famille que le ducking, très utilisé en voix off Shorts |
| 4 | Dé-hum + réduction de bruit spectrale à profil appris | M (1-2 sem.) | Le manque P1 le plus fréquent sur voix réelle/IA |
| 5 | Export MP3/AAC/Opus + file multi-bounce | S-M (3-5 j) | Livraison directe sans conversion externe |
| 6 | Transcription locale + export SRT (lane existante) | M-L (2-4 sem.) | Sous-titres Shorts + recherche dans la voix |
| 7 | Séparation de stems voix/musique (moteur séparé) | M (1-2 sem.) | Récupère les mixes déjà fusionnés |
| 8 | Sidechain complet (mix + hôtes + UI) | L (3-6 sem.) | Structurant, débloque ducking temps réel et plugins tiers |
| 9 | Bibliothèque SFX cherchable (contenu du skill sound-design) | M (1-2 sem.) | Bruitages sans droits, cohérent avec le pipeline vidéo |
| 10 | Correction de pitch intégrée basique | M-L (2-4 sem.) | Parité Fairlight sans ARA |
| 11 | Convolution reverb + multibande + match EQ | M (2-3 sem. cumulées) | Complète la boîte à outils stock |
| 12 | Export AAF, reconform, ADR/Foley, Atmos objet, ARA | L-XL chacun | Seulement sur demande de livraison externe précise |

Efforts = ordres de grandeur développeur, tests inclus, hors QA appareil réel.

## Honnêteté des preuves

- Ducking/loudness : code et tests lus ligne à ligne, non exécutés (pas de `cargo` ici).
- Absences : recherches par mots-clés sur `crates/` + `apps/` (`.rs`) et lecture des
  placeholders/limites que le code documente lui-même (`catalog.rs`, en-têtes des hôtes).
  Une fonction présente sous un nom inattendu pourrait échapper à la recherche ; les
  conclusions P1-P11 sont néanmoins corroborées par le catalogue de parité interne.
- Comparaison Pro Tools/Fairlight : connaissance des fonctions publiques des deux produits,
  non revérifiée en ligne pour ce rapport.
