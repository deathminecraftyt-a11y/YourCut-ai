# Intégration vague E — Export / Publication / QA (plan, lecture seule)

Date : 2026-12-21. Zone exclusive de ce lot : ce seul fichier.
Aucun code touché, aucun commit : plan d'intégration à valider par le
coordinateur. Sources : `docs/catalogue/MATRICE-1320.md`,
`docs/catalogue/p0-export-pipeline.md`, `p0-apercus-jobs.md`,
`docs/parite/couleur-export.md`, `docs/progress.md` (HEAD `1709a71`,
arbre de travail sale : autres agents actifs, ne pas intégrer en aveugle).

## 1. Périmètre et état honnête (193 fonctionnalités)

| Domaine | IDs | Total | Prouvées IA | Codées non prouvées | À créer | Moteur séparé | Matériel/cloud/licence |
|---|---|---|---|---|---|---|---|
| 16. Formats et compatibilité | 771–830 | 60 | 4 | 43 | 9 | 3 | 1 |
| 17. Exportation et rendu | 831–890 | 60 | 0 | 46 | 8 | 4 | 2 |
| 18. Publication et réseaux sociaux | 891–930 | 40 | 0 | 29 | 7 | 2 | 2 |
| 28. Qualité et contrôle automatique | 1226–1258 | 33 | 0 | 30 | 3 | 0 | 0 |
| **Total vague E** | | **193** | **4** | **148** | **27** | **9** | **5** |

Prouvées IA : H.264 (771), HEVC (772), AV1 (773), ratio 16:9 (819) —
et rien d'autre. Le reste de la vague est un chantier de **branchement
et de preuve**, pas d'écriture ex nihilo : 148 fonctionnalités codées
quelque part (Craft, `yourcut/export/`, `yourcut/qa/`,
`yourcut/engines/ffmpeg/`, prototypes `agent_088`–`agent_106`,
`agent_140`–`agent_143`) mais jamais exercées bout en bout par l'IA.

Agents catalogue concernés : 88 (partiel)–106 et 140 (partiel)–143.

## 2. Existant réutilisable (ne pas réécrire)

- `yourcut/export/presets.py` : 7 presets de livraison (YouTube
  1080p/4K, Shorts/TikTok/Reels, Master ProRes, aperçu rapide),
  −14 LUFS, QA obligatoire, aucun filigrane.
- `yourcut/export/publish.py` (435 l.) : publication approuvée
  seulement, plan figé par SHA-256, preuve d'approbation signée,
  journal chaîné, usage unique, aucun publisher = refus. C'est la
  porte de publication de toute la vague (890, 891–930).
- `yourcut/export/interchange.py` : OTIO/EDL/FCPXML + pertes
  rapportées (842–844).
- `yourcut/engines/ffmpeg/` : moteur processus séparé, 11 presets,
  `encoders.py` (détection encodeurs), ducking/dialogue mesurés.
- `yourcut/qa/analyze.py` : probe, LUFS/true-peak, noir/gel/silence,
  SHA-256, `unverified` obligatoire ; 2 presets QA seulement
  (Shorts 30 fps forcé, podcast). `alpha_mire.py` prouvé.
- `docs/catalogue/p0-export-pipeline.md` + `yourcut/catalogue/p0_export/`
  (15 tests) : contrat unique preset → moteur → QA → manifeste SHA →
  porte publication. **Aucune des 7 routes n'est « ready »** (fps figé
  30 côté moteur, débit Mbps promis vs CRF livré, presets moteur
  TikTok/Reels/ProRes/aperçu absents, presets QA absents 6/7).
- `docs/catalogue/p0-apercus-jobs.md` + `p0_apercus/` (19 tests) :
  aperçus avant/après vus par l'IA et jobs persistants — prérequis
  des rendus longs (867–879) et de l'approbation éclairée (912, 1258).
- MCP local : `yourcut.render_create` déclaré (scope write,
  approbation renforcée) mais **refusé comme non branché** dans
  `yourcut/mcp/server.py`. Déploiement dans le MCP Quantum unique :
  dernière étape absolue, règle Nlox du 2026-12-21.

## 3. Principe d'intégration (un seul chemin)

```
plan typé fermé (preset livraison + révision + fps séquence + SHA entrée)
→ approbation sur plan_hash (+ pair_hash aperçu si visuel)
→ job persistant (file, priorité, reprise, annulation, progression)
→ moteur séparé FFmpeg épinglé (jamais filtre/commande libre)
→ QA obligatoire (spec dérivée du preset, fps = séquence)
→ manifeste SHA-256 figé (entrée, sortie, versions, rapport QA)
→ publication = geste séparé approuvé sur output_sha256 exact
```

UI = CLI = MCP : mêmes ids, mêmes seuils, mêmes états. Toute route
bloquée = refus typé, jamais de substitution silencieuse (ex. preset
Shorts réutilisé pour TikTok). QA `fail` ⇒ fichier non publiable,
partiel supprimé ; QA `warn` ⇒ acquittement explicite.

## 4. Lots séquencés (ordre = dépendances, pas préférence)

### E0 — Débloquer les 7 routes P0 (prérequis de tout le reste)
Zones : `yourcut/engines/ffmpeg/`, `yourcut/export/`, `yourcut/qa/`.
1. Trancher (décision Nlox, §6) : débit Mbps + audio 320 kbps promis
   **ou** CRF — un seul texte reste écrit dans les 7 presets.
2. Moteur : `sequence_fps` borné typé (fin du 30 figé) ; presets
   TikTok, Reels, Master ProRes 422 HQ + PCM 24-bit, aperçu scale 0.5.
3. QA : 6 presets versionnés depuis les `qa_spec` dérivées, fps QA =
   séquence (le Shorts 30 forcé disparaît).
4. Preuve : les 15 tests `p0_export` passent avec 7 routes `ready`,
   puis **un export réel par route** (fichier + ffprobe + rapport QA
   + manifeste vérifié). Sans cela, aucun statut de la matrice ne bouge.

### E1 — Jobs de rendu persistants (867–879, 889)
Brancher le store de `p0_apercus/jobs.py` à la place du `JobManager`
mémoire : file d'attente, multi-projets/séquences, lots, arrière-plan,
rendu partiel/zone (872–873), annulation (875), estimation temps/
espace (877–878), historique (879). À créer dans ce lot : reprise
d'un rendu interrompu (874, checkpoint par segment, jamais de partiel
publié) et priorité des tâches (876). Preuve : tuer le serveur en
plein rendu, redémarrer, reprise ou échec propre prouvés ; idempotence
durable (même clé = même job après redémarrage).

### E2 — Formats et conteneurs (771–830, 831–841, 849–866)
Par famille, un export réel + ffprobe par format revendiqué :
- Vidéo : H.264/HEVC/AV1 déjà prouvés ; WebM/VP8/VP9, DNxHD/HR,
  MPEG-2, Motion JPEG à prouver ; **ProRes (774) à créer** (preset
  Master E0) ; ProRes RAW (775), CineForm (778), MPEG-4 Part 2 (780) :
  ne pas promettre sans encodeur libre vérifié — statut honnête
  « non pris en charge » plutôt que faux support.
- Image/audio : GIF (785/835, à créer côté export), APNG, TIFF, PNG,
  JPEG, EXR/OpenEXR, séquences d'images (838) ; WAV, MP3, AAC, FLAC,
  AIFF, PCM, OGG/Opus/AC-3 (moteur séparé), E-AC-3. Dolby Atmos (802) :
  bloqué licence, hors promesse.
- Conteneurs : MP4/MKV/WebM (moteur séparé), **MOV (832) à créer**,
  audio seule, images fixes, sous-titres séparés (839), pistes/stems
  (840–841).
- Réglages : codec/conteneur/résolution/FPS/débit CBR/VBR/qualité,
  multipasse, fréquence audio, profondeur de couleur, métadonnées de
  sortie (866), timecode (827), espaces colorimétriques (829).
  Résolutions à créer : 720p (804), 1440p (806), 5K/6K (808–809) ;
  8K (810) et personnalisées (811) à prouver sur machine cible.
  FPS 24/25/30/50/60/120 + personnalisé (812–818) : preuve par
  séquence réelle à chaque fps, pas par preset seul. VFR (825, à
  créer) : détection `r_frame_rate` + verdict vfr/cfr à l'import,
  conversion explicite, jamais silencieuse. HDR (830, 865 à créer) :
  métadonnées PQ/HLG traversantes ou refus typé — pas de tonemapping
  silencieux. Encodage matériel/GPU (857, 859) : détection par
  `encoders.py`, repli logiciel annoncé, preuve sur le matériel réel
  seulement (sinon `materiel_cloud_licence` assumé).
- Profils personnalisés (848, à créer) : dérivés des presets fermés,
  bornés, versionnés, jamais de filtre libre. Médias consolidés (846,
  à créer) et projet complet (845) : manifeste hashé + aller-retour
  import. Filigrane (884, à créer) : option explicite du plan approuvé ;
  sans filigrane (885) reste le défaut de tous les presets.

### E3 — QA avant/après export (1226–1258) — la porte, pas un rapport
1. **Contrôle qualité avant export (1256, à créer)** : pièce maîtresse.
   Sur la timeline (pas encore le fichier) : clips trop courts/longs,
   plans répétés, transitions brutales, sauts visuels, continuité,
   luminosité/couleur, netteté/flou, cadrage/sujets coupés, textes
   illisibles, sous-titres désynchronisés/hors écran, erreurs audio
   (niveaux, saturation, bruits), pistes/images manquantes. Chaque
   anomalie : gravité (1252), timecode, suggestion (1253).
2. Contrôle après export (1257) : brancher `qa/analyze.py` sur chaque
   route E0 + vérification fichier final (880), erreurs d'encodage
   (881), lecture du fichier exporté (882), comparaison timeline
   (883) et **comparaison à un fichier de référence (1255, à créer)** :
   PSNR/SSIM ou diff d'images échantillonnées, seuils écrits.
3. **Corrections automatiques réversibles (1254, à créer)** : chaque
   correction = opération journalisée annulable (undo existant),
   jamais d'écriture directe ; **validation humaine obligatoire (1258)**
   pour toute correction importante, sur aperçu avant/après
   (`pair_hash`, p0-apercus). Rapport qualité exportable (1251) :
   JSON + résumé français, `unverified` présent même vide.
Preuve : jeu de médias synthétiques fautifs (un défaut planté par
détecteur, comme `qa/tests/test_synthetic.py`) + un montage réel ;
faux positifs mesurés, pas seulement vrais positifs.

### E4 — Publication approuvée (890–930)
1. D'abord les gardes, ensuite les plateformes : adaptation aux
   limites de chaque plateforme (920, à créer : durée, dimensions,
   codec, taille, titre/description par plateforme, table versionnée),
   vérifications dimensions/durée/codecs (921–923) branchées sur le
   manifeste QA, prévisualisation (912) = plan `publish.py` existant.
2. Plateformes par ordre de valeur pour Nlox : YouTube + Shorts
   (891–892, routine existante), TikTok (893), Instagram Reels (895) ;
   Instagram (894), Facebook/Reels (896–897), X (898), LinkedIn (899),
   autres (900) : à créer, seulement après les gardes, un connecteur
   par plateforme, OAuth (901) fait par Nlox lui-même, comptes/chaînes
   (902–903) sans secret dans le code ni le chat.
3. Métadonnées générées (904–909, 926–928) : titres, descriptions,
   hashtags, mots-clés, tags, chapitres, variantes, miniatures
   (910 moteur séparé, 911, 927) — proposées dans l'aperçu, jamais
   publiées sans l'approbation sur le plan exact.
4. File/programmation/calendrier/historique/erreurs/réessai/suivi
   (913–919, 929) : sur le store de jobs persistant E1, réessai borné,
   jamais de double publication (usage unique `publish.py`).
5. Droits musicaux (924) et performances via API (930) :
   `materiel_cloud_licence`, API autorisée seulement, aucun contournement.
   Content Credentials (925, moteur séparé) : signer si l'outil libre
   le permet, sinon le dire.
Règle non négociable : **rien n'est publié sans approbation explicite
de Nlox sur le contenu exact** (SHA), y compris en test.

### E5 — Multi-versions et automatisation (886–889)
Plusieurs ratios (886), langues (887), versions (888) simultanés :
un plan parent approuvé, N jobs enfants E1, N manifestes, QA par
sortie ; un échec enfant n'invalide pas les autres mais est rapporté.
Export automatisé (889) : déclencheurs bornés (fin de rendu, dossier
surveillé) qui préparent un plan — l'approbation reste humaine pour
toute publication.

### E6 — Installeur FFmpeg et licences (bloquant distribution)
`packaging/` ne mentionne pas FFmpeg : l'installeur dépend du FFmpeg
système sans le dire. Épinglage par plateforme (version + SHA binaire
+ SHA sources), `--enable-nonfree` interdit, binaire GPL (libx264/
libx265) ⇒ sources correspondantes + notices, processus séparé.
Brevets H.264/HEVC : validation juridique, comme la licence YourCut.
Repli honnête : FFmpeg système détecté et journalisé dans le
manifeste, sinon refus clair. Détail : `p0-export-pipeline.md` §7.

### E7 — Exposition MCP (dernière étape absolue)
Brancher `yourcut.render_create` + `job_status`/`job_cancel` sur le
contrat E0–E3 dans le MCP local, prouver bout en bout (plan → aperçu
→ approbation → rendu → QA → manifeste), puis seulement déployer
`yourcut.*` dans le MCP Quantum unique et retester en live. Aucun
outil `ffmpeg_raw`/shell/filtre libre, aucun deuxième MCP.

## 5. Preuves exigées par lot (evidence-based-completion)

- Local d'abord (minutes GitHub épuisées, ordre Nlox 2026-12-21
  14:04 ; push `[skip ci]`, GitHub seulement Windows/macOS réel +
  confirmation finale). Un commit par tâche, zones exclusives.
- Chaque fonctionnalité qui change de statut dans la matrice exige :
  test exécuté (commande + résultat), fichier réel produit et
  `ffprobe` pour tout format/conteneur, rapport QA + manifeste SHA
  pour tout export, capture pour toute surface UI (clair/sombre,
  390/800/1280), `unverified` explicite. « Codée » ≠ « prouvée ».
- Non vérifiable ici et à dire tel quel : encodage matériel/GPU,
  5K–8K sur machine cible, HDR sur écran HDR, OAuth plateformes,
  appareil réel de Nlox, conclusions juridiques licences/brevets.

## 6. Décisions en attente de Nlox

1. Débit Mbps promis vs CRF livré (E0.1) — bloque les 7 routes.
2. ProRes/ProRes RAW/CineForm/Dolby Atmos : promettre, différer ou
   refuser explicitement (licences/brevets).
3. Plateformes de publication prioritaires après YouTube/TikTok/Reels,
   et comptes OAuth à connecter par lui.
4. FFmpeg embarqué épinglé (GPL + sources) vs dépendance système
   déclarée dans l'installeur.
5. Seuils QA bloquants vs avertissements (loudness ±1/±2 LU proposés,
   gravités E3) et corrections automatiques autorisées sans validation.

## 7. Risques principaux

- Substitution silencieuse (preset/fps/débit) : déjà le défaut P0
  constaté ; refus typé partout, tests de non-substitution.
- Publication non approuvée ou double : porte `publish.py` + usage
  unique + journal ; aucun chemin automatisé ne la contourne.
- Licences/brevets : FFmpeg GPL, encodeurs H.264/HEVC, formats
  propriétaires, droits musicaux — ne rien distribuer avant E6.
- Arbre de travail sale et agents parallèles : intégrer par lots
  relus, jamais de commit global ; resync avant tout push.
- Matrice optimiste : 148 « codées non prouvées » ne valent pas
  promesse produit tant que E0–E3 ne les ont pas exercées.
