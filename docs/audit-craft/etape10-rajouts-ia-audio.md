# Étape 10 — Rajouts moteurs séparés IA / audio (agent 1/3, skill captions)

Préparation du 2026-12-21. Base : Craft d'abord (FilmCraft/EffectCraft/
SoundCraft, Apache-2.0), les moteurs ci-dessous se branchent **par-dessus,
en processus séparés** : aucun de leur code n'entre dans le noyau YourCut,
chacun garde sa licence, YourCut ne parle qu'en JSON typé (jamais de
commande libre pour l'IA, médias par `asset_id`, journal + approbation).

État vérifié sur la machine Muse le 2026-12-21 : FFmpeg/ffprobe 9.1
présents (build `--enable-gpl`) ; faster-whisper, PySceneDetect,
auto-editor et Kokoro **absents** du Python système — à installer dans un
environnement dédié YourCut, pas à annoncer comme prêts.

## 1. Les six moteurs

| Moteur | Licence | Rôle dans YourCut | Interface |
|---|---|---|---|
| **FFmpeg/ffprobe** | LGPL-2.1+ par défaut ; **GPL si `--enable-gpl`** (x264/x265…) ; `--enable-nonfree` = non redistribuable | Probe, proxies, vignettes, waveform, loudness, détection noir/silence, encodage final, QA | Processus séparé, filtergraphs générés par YourCut depuis des paramètres typés et une liste blanche de codecs/filtres |
| **faster-whisper** | MIT (code) ; poids Whisper MIT | Transcription + timestamps mot à mot → sous-titres, édition par texte | Sidecar Python, entrée WAV 16 kHz mono, sortie JSON segments/mots |
| **PySceneDetect** | BSD-3-Clause | Détection de plans, découpage auto, planche-contact | Sidecar Python, sortie JSON des scènes (début/fin en images) |
| **auto-editor** | Unlicense (domaine public) | Premier montage auto : silences, jump cuts, activité audio/mouvement | CLI séparée, sortie segments JSON à valider (jamais appliquée sans aperçu) |
| **Kokoro-82M** | Apache-2.0 (code et poids) | Voix prédéfinies FR/EN, CPU léger, narration | Sidecar Python, texte → WAV + timestamps estimés par phrase |
| **Pocket TTS** | Code MIT ; **poids CC BY 4.0** (attribution) | Clonage vocal CPU, streaming | Sidecar Python, référence vocale + texte → WAV ; **consentement obligatoire** pour cloner une voix, attribution des poids dans NOTICE |

Alertes licences : le FFmpeg installé ici est un build GPL — utilisable en
processus séparé, mais un binaire distribué avec YourCut devra soit être un
build LGPL propre, soit respecter la GPL pour ce composant (sources,
notices). Ne jamais redistribuer un build `--enable-nonfree`. Pour chaque
modèle IA, vérifier séparément code, poids et voix (Pocket TTS en est
l'exemple). La licence sans vente de YourCut ne couvre que le code de
Nlox ; ces moteurs restent réutilisables selon leurs propres licences.

## 2. Contrat d'interface commun (sidecars)

Chaque moteur est un **job** lancé par le noyau, jamais par l'IA directement :

```json
{
  "job_id": "job_123",
  "engine": "faster-whisper",
  "operation": "transcribe",
  "inputs": {"asset_id": "asset_42"},
  "params": {"language": "fr", "model": "medium", "word_timestamps": true},
  "output_dir": "<dossier temporaire isolé du job>",
  "limits": {"timeout_s": 600, "network": false}
}
```

Réponse : JSON de résultat + fichiers produits dans le dossier du job +
rapport QA. Règles : paramètres typés validés, listes blanches, pas de
chemin arbitraire fourni par l'IA, pas de réseau par défaut, limites
CPU/mémoire/durée, journal de chaque job (moteur, version, paramètres,
résultat), annulation possible, résultat intégré au projet seulement après
aperçu et approbation quand il modifie la timeline.

Correspondance MCP Quantum (outils `yourcut.*`, scopes
`quantum:yourcut:read|write`, plan_preview + approbation avant écriture) :
`asset_probe` (FFmpeg), `captions_generate` (faster-whisper),
`scenes_detect` (PySceneDetect), `rough_cut_propose` (auto-editor, lecture
seule : proposition de segments), `voice_generate` (Kokoro/Pocket TTS),
`render_create` + `qa_report` (FFmpeg).

## 3. Pipeline sous-titres (skill captions)

C'est le premier rajout visible pour l'utilisateur, donc le plus cadré :

1. FFmpeg extrait l'audio voix en WAV 16 kHz mono depuis la timeline.
2. faster-whisper transcrit avec timestamps mot à mot ; si un script existe,
   alignement sur l'orthographe du script → `words.json`
   (`{word, start, end}` par mot).
3. Découpage en captions **2-3 mots max**, jamais à cheval sur une phrase,
   une virgule ou une pause, jamais finissant sur un mot de liaison, noms
   propres jamais coupés, ponctuation conservée.
4. Style par défaut Shorts : blanc majuscules, contour noir, ombre dure,
   centré bas, **zone sûre Shorts** respectée (droite 16 %, bas 25 %,
   haut 8 % libres), contrôle automatique de chaque caption avec
   avertissement si elle sort de la zone — jamais livrer avec un warning.
5. Dans YourCut, les captions vivent comme **piste éditable** du projet
   JSON (texte, début, fin, style), pas brûlées d'office. Exports au choix :
   SRT/VTT/ASS, incrustées dans le rendu, ou clip séparé fond vert/alpha
   pour retouche externe (usage du skill captions d'origine).
6. QA : chevauchements, durée min/max, caractères par seconde, captions
   orphelines, aperçu images avant/après au même timecode.

## 4. Voix : Kokoro d'abord, Pocket TTS ensuite

- **Kokoro** en premier : Apache-2.0 complet, CPU, français inclus, aucune
  question de droits sur les voix prédéfinies. Idéal pour narration,
  doublage de brouillon et vidéos automatiques.
- **Pocket TTS** ensuite : clonage de la voix de l'utilisateur ou d'une voix
  autorisée uniquement, consentement enregistré dans le projet, attribution
  CC BY 4.0 des poids dans NOTICE et l'écran À propos. Aucun clonage de voix
  tierce sans licence prouvée.
- Les deux produisent WAV + le texte source ; les timestamps mot à mot sont
  ensuite obtenus par faster-whisper sur la voix générée, ce qui alimente
  directement le pipeline captions ci-dessus. Ducking musique sous voix et
  loudness final via FFmpeg (loudnorm) en attendant SoundCraft/Ardour.

## 5. Ordre d'ajout recommandé

1. **FFmpeg/ffprobe** — déjà présent ; probe, proxies, QA, encodage.
   Fondation de tous les autres rajouts. Décider du build distribué (LGPL).
2. **faster-whisper + pipeline captions** — valeur immédiate Shorts,
   MIT, CPU possible en int8. Preuve : captions mot à mot sur une vraie
   voix FR, zone sûre vérifiée, piste éditable dans le projet.
3. **PySceneDetect** — BSD-3, léger ; plans, découpage, planche-contact
   pour les aperçus IA.
4. **auto-editor** — Unlicense ; proposition de premier montage
   (silences/jump cuts) présentée en diff à approuver, jamais appliquée
   en silence.
5. **Kokoro** — voix prédéfinies Apache-2.0, boucle voix → captions.
6. **Pocket TTS** — clonage autorisé, après le cadre consentement +
   attribution. En dernier car c'est le seul avec une condition de droits
   à gérer dans l'interface.

Chaque rajout suit la même preuve avant d'être annoncé : installation dans
l'environnement dédié, job réel sur un média de test, sortie vérifiée
(ffprobe/images/écoute de niveaux), licence et notice ajoutées au dépôt,
limites dites. Rien n'est « intégré » sur la seule base de cette fiche.
