# Modèles IA YourCut — inventaire épinglé et notices

> Audit technique du 2026-12-21, zone « inventaire modèles IA
> épinglés/notices ». Complète `docs/licence/dependances.md` §6 (dont il
> corrige deux points, §5 ci-dessous). **Ce n'est pas un avis juridique
> définitif** : faits lus dans le dépôt à HEAD `c1b67d3`, écarts constatés,
> questions pour le juriste. Aucun commit, aucun code touché.

## 0. Périmètre lu et méthode

Lus : registre EffectCraft `craft/effectcraft/crates/segment/src/lib.rs`
(426 lignes, intégral), `crates/engine/src/analysis/models.rs`
(installation/téléchargement/notices), réglages UI EffectCraft
(`crates/ui-egui/src/panels/settings.rs`), catalogue Kokoro
`craft/filmcraft/crates/tts/src/catalog.rs` (intégral) + son README,
`crates/engine/src/speech_models.rs`, `crates/engine/src/narration.rs`
(extraits), panneaux UI `speech_model.rs`/`tts.rs`,
`craft/filmcraft/docs/transcripts.md`, les trois `craft/*/ATTRIBUTION.md`
(sections modèles) et `craft/*/NOTICE` (recherche modèles),
`LICENSES/craft/effectcraft-sam2-NOTICE.txt`, `yourcut/engines/voice/`
(catalogue, README), `yourcut/captions/` (README, job, lock), les trois
`Cargo.lock` (provenance `craft-asr`, `craft-ai-agents`), `packaging/` et
`scripts/` (recherche de poids embarqués).

Preuves d'exécution de cet audit : `git ls-files` filtré sur
`.onnx/.pt/.pth/.safetensors/.gguf/.tflite/.task` → **0 fichier de poids
versionné** ; aucun poids référencé dans `packaging/`/`scripts/` (seule
mention : « Whisper… » dans le texte généré de `scripts/licences.sh`) ;
cache local réel inspecté (`.cache/models/faster-whisper/`, venv captions)
pour le régime captions. Non vérifié : licences sur les sites amont
(aucune page externe ouverte), contenu des installeurs publiés,
comportement UI rendu (lu en code seulement), catalogue Whisper de
`craft-asr` (hors dépôt, §2.2), conditions des API distantes
`craft-ai-agents` (§2.6).

## 1. Vue d'ensemble : quatre régimes, zéro poids livré

| Régime | Modèles | Qui télécharge | Épinglage | Notice avant | Notice après |
|---|---|---|---|---|---|
| A. Registre EffectCraft | MobileSAM, SAM 2.1 ×4, MediaPipe Face | l'app (2 modèles) ou fichier fourni par l'utilisateur (SAM 2.1) | taille + SHA-256 par modèle ; SAM 2.1 par commit HF | Réglages : auteurs, licence, liens | `<fichier>.NOTICE.txt` à côté des poids |
| B. Téléchargement FilmCraft | Whisper tiny/base/small ; Kokoro-82M + 9 voix + CMUdict | l'app, après confirmation | révision + SHA-256 par fichier (Whisper : dans craft-asr, hors dépôt) | panneau de confirmation (taille, source, licences) | aucune notice fichier constatée (Whisper : sidecar craft-asr au contenu non lu) |
| C. Poids fournis par l'utilisateur | Kokoro ONNX, Pocket TTS (moteur voix YourCut) | personne : dossier externe imposé, garde anti-bundling | aucun (noms de fichiers attendus seulement) | README + `licence_note` générique | aucune |
| D. Environnement captions | faster-whisper `small` (Systran), Silero VAD v6 dans la wheel | `huggingface_hub` au premier usage | aucun dans le code (révision observée en cache, §2.4) | README (« poids Whisper MIT ») | aucune |

SoundCraft : aucun modèle, aucun téléchargement de modèle trouvé dans
`craft/soundcraft/crates/` (recherche `huggingface`/download-model vide).
Les moteurs « classiques » intégrés (graph-cut, suivi de visage par forme,
voix formant Basic Female/Male, diarisation MFCC) n'ont pas de poids
entraînés tiers : rien à noticer au-delà du code Craft MIT/Apache.

## 2. Inventaire épinglé, modèle par modèle

### 2.1 EffectCraft — registre `segment::MODELS` (6 modèles, tous Apache-2.0 déclarés)

Source unique : `crates/segment/src/lib.rs`. Allow-list fermée
`ALLOWED_LICENCES` = MIT, Apache-2.0, BSD-2/3-Clause, ISC, Zlib, CC0-1.0,
contrôlée à l'exécution dans `load()` (licence hors liste = refus) et par
test de registre. Installation (`analysis/models.rs::install_bytes`) :
taille **et** SHA-256 vérifiés avant copie, notice écrite à côté,
suppression du modèle = suppression de sa notice.

| Id | Modèle (auteurs déclarés) | Fichier | Taille | SHA-256 (début) | Obtention |
|---|---|---|---|---|---|
| `mobilesam` | MobileSAM (Chaoning Zhang et al., sur SAM de Meta AI et TinyViT de Microsoft) | `mobile_sam.pt` | 40 728 226 o | `6dbb9052…` | téléchargement app (curl) depuis `raw.githubusercontent.com/ChaoningZhang/MobileSAM/master/weights/` — **branche `master`, non épinglée par commit** |
| `sam2.1-hiera-tiny` | SAM 2.1 Tiny (Meta AI, checkpoint HF transformers) | `sam2.1-hiera-tiny.safetensors` | 155 908 064 o | `48c14467…` | **pas de téléchargement app** (`url` vide) : Install from File, source épinglée `huggingface.co/facebook/sam2.1-hiera-tiny/blob/de431c40…/model.safetensors` |
| `sam2.1-hiera-small` | SAM 2.1 Small (idem) | `sam2.1-hiera-small.safetensors` | 184 305 280 o | `0a4067b1…` | idem, commit `ee5bba1d…` |
| `sam2.1-hiera-base-plus` | SAM 2.1 Base+ (idem) | `sam2.1-hiera-base-plus.safetensors` | 323 476 296 o | `2012733a…` | idem, commit `b7320756…` |
| `sam2.1-hiera-large` | SAM 2.1 Large (idem) | `sam2.1-hiera-large.safetensors` | 897 897 416 o | `dc407dce…` | idem, commit `665f8e2a…` |
| `mediapipe-face` | MediaPipe Face Landmarker — BlazeFace + Face Mesh V2 (Google LLC) | `face_landmarker.task` | 3 758 596 o | `64184e22…` | téléchargement app depuis `storage.googleapis.com/mediapipe-models/…/float16/1/face_landmarker.task` (version `1` dans le chemin, pas de commit) |

Points de vigilance :

- **MobileSAM** : l'URL `master` peut changer de contenu ou disparaître ;
  le SHA-256 fait échouer l'installation proprement (pas de risque de
  poids substitué en silence), mais la disponibilité et la licence
  affichée (`…/blob/master/LICENSE`, elle aussi sur `master`) ne sont pas
  figées. Épingler un commit, comme SAM 2.1.
- **SAM 2.1** : `licence_url` pointe le `LICENSE` de
  `facebookresearch/sam2` sur branche `main` (non épinglé), alors que les
  poids viennent des dépôts HF `facebook/sam2.1-hiera-*` épinglés par
  commit. La notice générée cite donc une licence lue sur une branche
  mobile pour des poids figés — à épingler aussi.
- **MediaPipe** : `licence_url` est une *model card* PDF (Face Mesh V2),
  pas un texte de licence ; le bundle contient aussi BlazeFace, dont la
  model card est citée dans `ATTRIBUTION.md` mais pas dans la notice
  générée. Licence Apache-2.0 des poids à confirmer sur texte amont.
  S'ajoute la question biométrie/RGPD du suivi de visage (déjà signalée
  dans `dependances.md` §6).
- Le téléchargement passe par le `curl` système (`analysis/models.rs`) :
  dépendance d'exécution non documentée côté licence, et message
  d'erreur qui renvoie vers Install from File — comportement sain, à
  garder en tête pour les paquets sans curl.

### 2.2 FilmCraft — Whisper tiny/base/small (transcription)

Catalogue **hors dépôt** : `craft_asr::transcribe::models` dans
craft-libs, épinglé par révision git `52b9746cbc2f…` dans
`craft/filmcraft/Cargo.toml` et le `Cargo.lock`. Ce dépôt ne contient que
les étiquettes de licence (`speech_models.rs`) et la documentation
(`docs/transcripts.md`, `ATTRIBUTION.md` § Downloaded at runtime) :

| Id | Source déclarée | Révision (tronquée dans ATTRIBUTION) | Licence affichée |
|---|---|---|---|
| `whisper-tiny` | `huggingface.co/openai/whisper-tiny` | `169d4a43…` | poids MIT (OpenAI) + fichiers Apache-2.0 (étiquette HF) |
| `whisper-base` (défaut) | `huggingface.co/openai/whisper-base` | `e37978b9…` | idem |
| `whisper-small` | `huggingface.co/openai/whisper-small` | `973afd24…` | idem |

Fichiers par modèle : `model.safetensors`, `config.json`,
`generation_config.json`, `tokenizer.json`, chacun épinglé révision +
SHA-256 **dans craft-asr** (affirmé par `transcripts.md` ; les hash ne
sont pas lisibles depuis ce dépôt — un auditeur externe ne peut pas les
vérifier sans ouvrir craft-libs à la révision épinglée). Features :
`whisper` + `speech-download` activées par défaut dans les apps
`filmcraft`/`filmcraft-cli`. Double étiquette MIT/Apache honnêtement
divulguée avant téléchargement (panneau `speech_model.rs`, liens vers les
textes, ids d'automatisation `speechModel.license.weights/files`, test UI
dédié) et dans `transcript.models` (`licences`). Après téléchargement :
dossier `<data dir>/models/<id>/`, sidecar de provenance craft-asr
(`craft_asr::SIDECAR`, contenu non lu ici) — pas de fichier licence
constaté côté FilmCraft.

### 2.3 FilmCraft — Kokoro-82M, 9 voix, CMUdict (voix naturelles)

Catalogue dans le dépôt : `crates/tts/src/catalog.rs`, 12 fichiers,
total **335 543 900 o** (~336 Mo), chaque fichier épinglé révision +
SHA-256 + taille, test de catalogue qui l'impose. Pins déclarés vérifiés
le 2026-10-07 contre l'API HF et `sha256sum` (commentaire du fichier ;
non re-vérifiés par cet audit).

| Fichier | Source épinglée | Taille | SHA-256 (début) | Licence déclarée |
|---|---|---|---|---|
| `kokoro-v1_0.pth` + `config.json` | `huggingface.co/hexgrad/Kokoro-82M/resolve/f3ff3571…/` | 327 212 226 + 2 351 o | `496dba11…`, `5abb01e2…` | Apache-2.0 (model card hexgrad ; **aucun fichier LICENSE dans le dépôt amont**, signalé dans le catalogue et le README tts) |
| 9 voix `af_heart/af_bella/af_nicole/af_aoede/af_kore/af_sarah/am_michael/am_fenrir/am_puck.pt` | même révision HF, `voices/…` | ~523 420–523 435 o chacune | un hash par voix dans le catalogue | Apache-2.0 (idem) |
| `cmudict.dict` | `raw.githubusercontent.com/cmusphinx/cmudict/74790861…/` | 3 618 488 o | `81917843…` | « BSD-style » (Carnegie Mellon University) — texte exact non reproduit dans le dépôt |

Déclenchement : feature `neural-voices` (hors défaut de l'app ; les
paquets officiels l'activent selon `narration.rs`), confirmation dans le
panneau TTS affichant taille, source et licence (`panels/tts.rs:307-308`),
`tts.voices` expose `license` + `source` du paquet. Après téléchargement :
aucune notice fichier écrite constatée (contrairement à EffectCraft).
Voix limitées à l'anglais US dans ce catalogue (9 voix notées C+ ou mieux
sur la model card) — à ne pas confondre avec le régime C ci-dessous.

### 2.4 YourCut captions — faster-whisper `small` + Silero VAD

Régime le moins épinglé. `yourcut/captions/captions_job.py` passe un
**nom** de modèle (`--model small`, défaut) à faster-whisper 1.2.1
(lock Python épinglé, lui), qui résout et télécharge via
`huggingface_hub` dans `.cache/models/faster-whisper/`. Aucune révision,
aucun SHA dans le code ou le README. État réel observé sur cette machine
le 2026-12-21 : dépôt `Systran/faster-whisper-small`, snapshot
`536b0662742c02347bc0e980a01041f333bce120` (refs/main), fichiers
`model.bin`, `config.json`, `tokenizer.json`, `vocabulary.txt` — c'est
une **observation**, pas un épinglage : une autre machine, ou la même
après purge du cache, peut récupérer une autre révision. Licence
affirmée par le README : « faster-whisper MIT, poids Whisper MIT » ; la
conversion CTranslate2 de Systran et son étiquette propre ne sont pas
documentées.

**Silero VAD v6** : poids embarqué dans la wheel faster-whisper
(`faster_whisper/assets/silero_vad_v6.onnx`, 1 245 151 o, SHA-256 observé
`4cbf549b…` dans le venv local), utilisé pour filtrer les silences.
Aucune mention dans le dépôt YourCut ; la wheel cite
`github.com/snakers4/silero-vad` sans reproduire sa licence dans les
métadonnées lues. Tant que le venv n'est pas bundlé dans un installeur,
c'est un poids tiers téléchargé par l'environnement de l'utilisateur —
mais il doit figurer à l'inventaire (fait ici) avec licence vérifiée sur
texte amont.

### 2.5 Moteur voix YourCut — Kokoro ONNX et Pocket TTS (poids utilisateur)

`yourcut/engines/voice/catalog.py` (CATALOG_VERSION 1) : catalogue fermé
de 4 voix Kokoro prédéfinies (`ff_siwis` fr, `af_heart`, `am_michael`,
`am_adam` en), `weights_bundled=False` partout, garde d'exécution qui
refuse tout poids dans le paquet et tout dossier modèle interne au paquet
(`engine.py`). Attendus : `kokoro-v1.0.onnx` + `voices-v1.0.bin` (format
ONNX, **différent** du `kokoro-v1_0.pth` FilmCraft du §2.3 : deux
distributions du même modèle amont, deux catalogues de voix disjoints —
`ff_siwis`/`am_adam` ici, 9 voix US là-bas ; risque de confusion
documentaire réel). Pocket TTS : aucun fichier attendu nommé, le runner
hôte résout ses poids ; clonage sous consentement JSON complet lié au
SHA-256 de l'audio de référence (`consent.py`). Licences : seulement
« user-obtained under their upstream licence » — ni nom, ni version, ni
source attendue, pour Kokoro comme pour Pocket. Avant toute promesse
d'usage commercial des voix produites : nommer licence, source et
version attendues des deux, et le statut des voix prédéfinies (données
d'entraînement) et des voix clonées (droits de la personne, au-delà du
consentement technique déjà en place).

**Provisionnement Kokoro attendu (épinglé, pas encore exécuté)** :
release `model-files-v1.0` du dépôt `thewh1teagle/kokoro-onnx`,
`kokoro-v1.0.onnx` (~310 Mio) + `voices-v1.0.bin` (~27 Mio), soit
~337 Mio, destination durable hors dépôt
(`~/workspace/yourcut-modeles/kokoro`, jamais bundlés), via
`scripts/provision-kokoro.sh` qui refuse tout téléchargement sans
accord explicite (`--accord-telechargement-337-mio`). Modèle
Kokoro-82M Apache-2.0, wrapper kokoro-onnx MIT (venv épinglé :
kokoro-onnx 0.6.1, onnxruntime 1.32.0) ; phonémisation eSpeak NG
GPL-3.0 via espeakng-loader : usage local, à documenter avant toute
distribution. SHA-256 des deux fichiers : **à relever au
téléchargement** et à consigner ici (aucune empreinte n'est affirmée
avant exécution). Pocket TTS reste non épinglé (ci-dessus).

### 2.6 Modèles distants éventuels — `craft-ai-agents`

Les trois `Cargo.lock` contiennent `craft-ai-agents` 0.1.0 (git
`storytold/craft-ai-integrations` rév. `d94a3593…`), tiré par
`craft-control` dans les trois apps ; aucun usage direct trouvé dans le
code des apps (`grep craft_ai_agents` vide). Si cette couche appelle des
API IA distantes : modèles, fournisseurs, clés (BYOK ?), données
envoyées et conditions d'utilisation sont **inconnus depuis ce dépôt**.
À documenter avant activation : c'est le seul endroit où des « modèles »
pourraient être utilisés sans aucun épinglage ni notice dans YourCut.

## 3. Notices : ce qui est divulgué, où, et ce qui manque

### 3.1 Divulgation avant téléchargement (constatée en code)

- **EffectCraft** : Réglages Roto Brush / Face Tracking affichent par
  modèle auteurs, licence, taille, source et liens « Project page » /
  « Licence » (`settings.rs:627-635`) ; `roto.model.*`/`face.model.*`
  (commandes/MCP) exposent les mêmes champs + SHA-256. SAM 2.1 n'offre
  pas de bouton Download (test UI dédié) : Install from File seulement.
- **FilmCraft Whisper** : notice dans l'onglet Transcript avant tout
  téléchargement (nom, taille, source, les deux licences liées, audio
  local), annulation possible, fichier compté seulement une fois complet
  et SHA vérifié.
- **FilmCraft Kokoro** : confirmation panneau TTS (taille, source HF +
  CMUdict, licence, « checked against a pinned SHA-256 »).
- **Captions / voix YourCut** : README seulement ; aucun écran, le job
  télécharge au premier usage sans confirmation affichée.

### 3.2 Notice persistante après installation

- **EffectCraft** : `<fichier>.NOTICE.txt` générée par `segment::notice()`
  (nom, auteurs, licence + lien SPDX + lien auteurs, source, SHA-256,
  page projet, « installed unmodified, not affiliated »), écrite à
  l'installation, supprimée avec le modèle, couverte par tests
  (`crates/engine/src/tests/models.rs`). C'est le meilleur régime des
  quatre — à généraliser.
- **FilmCraft** : pas d'équivalent constaté pour Kokoro/CMUdict ; pour
  Whisper, seul le sidecar craft-asr (contenu non lu). La licence reste
  retrouvable via `transcript.models`/`tts.voices`, pas dans le dossier
  des poids.
- **Captions/voix** : rien.

### 3.3 Trous dans les attributions livrées avec le produit

Vérifiés par recherche dans les fichiers, le 2026-12-21 :

1. `craft/effectcraft/ATTRIBUTION.md` § Trained models ne liste que
   MobileSAM et MediaPipe — **les 4 SAM 2.1 sont absents** (recherche
   `sam2` : 0 occurrence), alors que le registre les propose. Le portage
   de code SAM 2 est, lui, noticé (`LICENSES/craft/effectcraft-sam2-NOTICE.txt`,
   en-têtes « modified work » dans 13 fichiers de `crates/sam2/src/`).
2. `craft/filmcraft/ATTRIBUTION.md` liste Whisper (§ Downloaded at
   runtime) mais **ni Kokoro ni CMUdict** (0 occurrence), alors que le
   paquet voix est téléchargeable depuis l'app.
3. Aucun des 6+3+1 modèles téléchargeables ne figure dans le `NOTICE`
   racine, `LICENSES/` ni `THIRD-PARTY.md` (seul le portage SAM 2 y est) :
   un utilisateur qui lit les licences du paquet installé n'y trouve pas
   les modèles que l'app lui proposera de télécharger. Les copies
   `LICENSES/craft/*-ATTRIBUTION.md` livrées dans les paquets héritent
   des trous 1 et 2 (et sont par ailleurs périmées, cf.
   `dependances.md` §2.4).
4. En-têtes des portages segment : `mobilesam.rs`, `mediapipe.rs`,
   `tflite.rs` citent auteurs et Apache-2.0 en tête de module, sans la
   mention « modified work » explicite que `crates/sam2/` porte fichier
   par fichier. Si ce code dérive des références Apache (le README
   d'attribution dit « follows … graph/architectures », pas « copied »),
   la frontière doit être dite aussi nettement que pour SAM 2.

## 4. Écarts classés et actions proposées (aucune faite ici)

**P0 avant release publique proposant ces téléchargements**

- [ ] Ajouter SAM 2.1 ×4 à `craft/effectcraft/ATTRIBUTION.md` et
      Kokoro/CMUdict à `craft/filmcraft/ATTRIBUTION.md` ; régénérer les
      copies `LICENSES/craft/` ; ajouter une section modèles au `NOTICE`
      racine ou à `THIRD-PARTY.md` (renvoi vers les registres).
- [ ] Épingler MobileSAM par commit (URL poids + URL licence) et la
      licence SAM 2 sur le commit des poids ou un texte figé.
- [ ] Vérifier la licence des poids MediaPipe Face Landmarker sur texte
      amont (pas model card) ; inclure BlazeFace dans la notice générée.
- [ ] Épingler le modèle captions (révision Systran + SHA de `model.bin`)
      ou passer par le catalogue Whisper déjà épinglé ; inventorier
      Silero VAD avec sa licence vérifiée.
- [ ] Nommer licence/source/version attendues Kokoro ONNX et Pocket TTS
      dans `yourcut/engines/voice/catalog.py` et son README.

**P1**

- [ ] Notice fichier à côté des poids FilmCraft (Kokoro, CMUdict,
      Whisper) sur le modèle EffectCraft `<fichier>.NOTICE.txt`.
- [ ] Reproduire ou lier le texte exact de la licence CMUdict
      (« BSD-style » ne suffit pas comme notice) ; documenter l'absence
      de LICENSE amont Kokoro et la base de l'étiquette Apache-2.0.
- [ ] Rendre les hash Whisper vérifiables depuis ce dépôt (recopier
      révisions complètes + SHA dans `ATTRIBUTION.md`, ou générer
      l'inventaire depuis craft-asr à la révision épinglée).
- [ ] Documenter `craft-ai-agents` : fournisseurs/modèles distants,
      clés, données, conditions — ou prouver qu'il n'appelle rien.
- [ ] Étendre l'allow-list `ALLOWED_LICENCES` d'EffectCraft comme
      politique commune (captions, voix, futurs modèles) ; tout modèle à
      licence restrictive (non commerciale, « open weights ») exige une
      décision écrite de Nlox, jamais un contournement.

## 5. Corrections à `dependances.md` §6

Deux affirmations de l'audit dépendances sont à nuancer après lecture du
code d'installation et des UI :

1. « L'utilisateur qui télécharge un poids depuis l'app devrait voir
   auteur, licence et lien avant/pendant le téléchargement, et la notice
   Apache devrait rester accessible après » — **c'est déjà le cas pour
   EffectCraft** (Réglages + `<fichier>.NOTICE.txt`, §3.1/3.2 ci-dessus)
   et pour la divulgation avant téléchargement côté FilmCraft
   (Whisper/Kokoro). Le manque réel est : notice persistante FilmCraft,
   et absence des modèles dans `NOTICE`/`LICENSES/`/`THIRD-PARTY.md`.
2. « SAM 2 épinglé par commit Hugging Face » téléchargé par l'app — en
   fait **SAM 2.1 n'a aucun téléchargement app** (`url` vide, Install
   from File vérifié par SHA) ; seuls MobileSAM et MediaPipe se
   téléchargent depuis l'app. Le régime de responsabilité n'est pas le
   même (fourniture facilitée vs vérification d'un fichier apporté).

Le reste du §6 (MobileSAM sur `master`, model card MediaPipe, licences
Kokoro/Pocket génériques, Whisper captions non épinglé, Silero non
inventorié) est confirmé et détaillé ci-dessus.

## 6. Questions pour le juriste (volet modèles)

1. Téléchargement facilité par l'app (MobileSAM, MediaPipe, Whisper,
   Kokoro) vs Install from File vérifié (SAM 2.1) vs poids fournis par
   l'utilisateur (Pocket) : obligations de notice et responsabilité dans
   chaque cas, pour un logiciel gratuit dont la vente est interdite ?
2. Licence des sorties : vidéos monétisées contenant voix Kokoro/Pocket,
   mattes SAM, sous-titres Whisper — les licences Apache/MIT des poids
   suffisent-elles, et que vaut l'étiquette Apache-2.0 de Kokoro sans
   fichier LICENSE amont ?
3. MediaPipe Face Landmarker : licence réelle des poids, et obligations
   RGPD/consentement pour l'analyse de visage sur la machine de
   l'utilisateur ?
4. Voix clonées Pocket : le consentement JSON technique suffit-il comme
   preuve, et quelles mentions dans les vidéos exportées (sachant que la
   licence YourCut interdit d'imposer un crédit dans les vidéos) ?
5. Modèles futurs à licence restrictive ou API distantes
   (`craft-ai-agents`) : cadre à poser avant toute activation ?

## 7. Non vérifié dans cet audit

Licences et model cards sur les sites amont (aucune page externe
ouverte) ; catalogue et hash Whisper dans craft-asr (hors dépôt) ;
contenu du sidecar craft-asr ; rendu réel des écrans de confirmation
(lus en code, tests UI existants non exécutés ici) ; contenu des
installeurs déjà publiés ; licence Silero sur texte amont ; conditions
des fournisseurs éventuels de `craft-ai-agents` ; données d'entraînement
et statut des voix prédéfinies Kokoro/Pocket.
