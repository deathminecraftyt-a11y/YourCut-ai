# Étape 3 — Audit SoundCraft : contrôle agent/MCP et synchronisation FilmCraft

Agent 3/3, skill **critic-loop**. Audit en lecture seule via `gh api`
(storytold/soundcraft, Apache-2.0, main poussé le 2026-12-20, ~19 Mo,
900 fichiers). Aucun code exécuté, aucun push.

## 1. Surfaces de contrôle agent

SoundCraft est, comme FilmCraft, pensé pour les agents dès la conception :
« Every menu item, button, mouse gesture and keystroke maps to a command »
(docs/control-protocol.md). Cinq surfaces :

| Surface | Mécanisme | Usage YourCut |
|---|---|---|
| CLI headless | `soundcraft-cli run/script/convert/info`, commandes moteur JSON, bounce | Rendu audio IA sans fenêtre |
| MCP headless confiné | `soundcraft-cli mcp --automation-read-root/--automation-write-root` | **Route recommandée** pour le MCP Quantum |
| MCP fenêtre ouverte | `soundcraft-cli mcp` plain, canal agents loopback + token, dossiers agents | Co-édition humain + IA visible |
| Canal contrôle desktop | `soundcraft --control <port>`, JSON lines TCP 127.0.0.1, token par run | Opérateur local, non confiné |
| MCP `--connect` | pont vers `--control`, déprécié | À éviter |

Architecture : `crates/automation` (L5) au-dessus de `engine` (L4),
`Backend` trait avec `Headless` (moteur en processus) et `Remote` (app en
cours). Le serveur MCP stdio s'appuie sur `craft_mcp_server` partagé
(craft-libs), comme les autres Craft : un seul socle MCP à adapter pour
YourCut, pas trois implémentations.

Outils MCP exposés : `list_commands`, `execute`, `batch` (≤1000 appels,
arrêt à la première erreur sauf keep_going), `inspect_session`,
`new_session`, `open_session`, `save_session`, `import_audio`,
`bounce_mix`, `parity`, `agent_folders`, plus outils UI fenêtre
(`screenshot`, `ui_inspect`, `ui_set`, `menu_invoke`, `click`, `drag`,
`key`, `text`). Chaque outil porte un `Effect` (ReadOnly/Files) : base
directe pour mapper les scopes `quantum:yourcut:read|write`.

Positions : échantillons entiers, `{"seconds": x}`, ou chaînes timebase
(`bars_beats:`, `min_secs:`, `timecode:`, `samples:`). Pistes par id ou
nom, clips par id d'`inspect_session`.

## 2. Sécurité (passe critic-loop)

Points forts vérifiés dans la doc et le code :
- Agents **désactivés par défaut** ; activation explicite dans
  Preferences › AI Agents ou interrupteur du Launcher ; coupure immédiate.
- Token par run, fichier 0600, jamais imprimé/journalisé ; handshake
  challenge qui ne révèle pas le token ; auth obligatoire avant toute
  requête, délai 10 s, lignes ≤1 Mio, fermeture après 10 min d'inactivité.
- Confinement fichiers par racines lecture/écriture séparées, liens
  suivis et refusés s'ils sortent, chemins réseau/device Windows refusés
  par leur nom avant tout accès, erreurs lisibles par l'agent.
- Entrées synthétiques bornées (4096 événements, gestes annulés après
  15 s), captures bornées en mémoire et en file.
- AAF traité comme entrée hostile : bornes de parsing, locators locaux
  seulement, médias manquants rapportés par fichier.

Failles et limites à documenter pour YourCut :
1. Le canal `--control` authentifié n'est **pas confiné** : accès fichiers
   partout où le compte peut aller. Ne jamais l'exposer au MCP Quantum ;
   utiliser le MCP confiné ou le canal agents.
2. Confinement par chemins : risque résiduel TOCTOU (lien échangé entre
   contrôle et ouverture), reconnu par l'équipe. Acceptable en local,
   pas pour un service multi-utilisateur.
3. MCP plain sans agents activés = headless **sans confinement**. Le
   wrapper YourCut doit toujours passer les racines d'automatisation.
4. Le token protège l'opérateur local, pas l'identité Quantum : la
   couche approbation/hash du MCP Quantum reste indispensable au-dessus.
5. Plugins hébergés (CLAP/VST3/AU, unsafe confiné aux FFI) : code natif
   tiers dans le processus audio. Allowlist obligatoire côté YourCut.

## 3. Synchronisation avec la timeline FilmCraft

### Ce qui existe déjà
- **Piste vidéo SoundCraft** : `crates/video` décode MP4/MOV
  H.264/ProRes/MJPEG en RGBA via craft-video partagé, vignettes timeline,
  fenêtre vidéo. SoundCraft peut donc afficher l'image FilmCraft en
  référence pendant le mixage.
- **AAF des deux côtés** : SoundCraft importe l'AAF (subset strict +
  turnover WAV/MXF OP-Atom, gains/fades/transitions perdus avec warnings) ;
  FilmCraft a `crates/interchange` avec AAF, OMF et EDL. C'est le pont
  d'échange pro existant, mais **avec pertes** : pas de sync vivante.
- **Temps rationnel partagé** : craft-time en dessous des deux apps ;
  FilmCraft compte en ticks (254 016 000 000/s, divisible par tous les
  fps et fréquences d'échantillonnage), SoundCraft en échantillons.
  Conversion exacte possible sans flottants : échantillon ↔ tick par
  rationnels, à condition de fixer la fréquence de session (48 kHz vidéo).
- **Bounce/stems** : `bounce_mix`, `file.bounce_stems`, export clips/MIDI :
  le retour SoundCraft → FilmCraft se fait par stems WAV alignés au
  timecode, réimportés comme pistes audio verrouillées.
- Session `.scraft` = JSON + dossier `Audio Files/` : lisible et
  diffable par le noyau YourCut, comme le projet FilmCraft.

### Ce qui n'existe pas (à construire dans YourCut)
1. **Aucune synchronisation vivante** FilmCraft ↔ SoundCraft : pas de
   transport partagé, pas de playhead commun, pas de MTC/LTC vérifié.
   Le noyau YourCut doit devenir le maître d'horloge : une seule
   timeline JSON, deux moteurs commandés par leurs canaux de contrôle,
   positions converties ticks ↔ échantillons.
2. **Pas d'aller-retour sans perte** : AAF perd gains, fades, inserts,
   automation. Le format maître YourCut doit porter ces données et
   régénérer les sessions des deux côtés, l'AAF restant un export pro.
3. **Pas de mapping d'identité** clip FilmCraft ↔ clip SoundCraft :
   ajouter des IDs stables YourCut dans les métadonnées des deux
   sessions pour suivre un plan après recoupe.
4. **Latence et compensation** : SoundCraft compense les délais plugins
   (master inclus) ; le bounce offline est la référence fiable, la
   lecture temps réel ne doit pas servir de preuve de sync.
5. **Fréquence et pull** : verrouiller 48 kHz, gérer 44,1 kHz par
   conversion explicite journalisée, jamais silencieuse.

### Plan de sync recommandé
1. Timeline maître YourCut JSON (ticks FilmCraft comme unité).
2. Export FilmCraft → session SoundCraft générée (clips audio + vidéo de
   référence + marqueurs), via commandes MCP confinées.
3. Mixage IA/humain dans SoundCraft, journal des opérations.
4. Bounce stems WAV 48 kHz alignés, réimport FilmCraft, QA : offset
   mesuré par corrélation, niveau LUFS, durée exacte en échantillons.
5. Toute recoupe FilmCraft régénère la session SoundCraft depuis le
   maître, jamais d'édition divergente des deux côtés.

## 4. Passe adversariale finale

« Qu'est-ce qui ferait échouer ceci chez l'utilisateur ? »
- Alpha jeune : commandes et formats bougent chaque semaine ; épingler
  les versions Craft et tester la sync à chaque montée.
- Session SoundCraft ouverte par l'humain pendant que l'IA écrit :
  révision attendue obligatoire côté YourCut, comme prévu au plan.
- Média manquant ou renommé : SoundCraft charge sans l'audio et le liste
  sous `missing` ; le QA YourCut doit bloquer le bounce dans ce cas.
- Plugin absent sur la machine de rendu : bounce différent sans erreur
  fatale possible ; inventaire plugins dans le rapport QA.
- Dérive d'horloge sur longue durée : vérifier par marqueurs début/fin,
  pas seulement l'offset initial.

## Conclusion

SoundCraft apporte à YourCut un DAW complet déjà pilotable par IA
(CLI, MCP confiné, canal agents sécurisé, undo par snapshots), sous
licence Apache-2.0 intégrable. La synchronisation avec FilmCraft
n'existe pas en vivant : elle se construit dans le noyau YourCut
(timeline maître en ticks, sessions régénérées, stems alignés, QA
d'offset), l'AAF servant d'export professionnel avec pertes connues.
