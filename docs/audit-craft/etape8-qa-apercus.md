# Étape 8, agent 3/3 — Aperçus, planche-contact et QA automatique YourCut

Skill appliqué : `in-this-town-qa-video` (regarder la vidéo entière, pas
seulement des captures ; durée/résolution/audio/noirs contrôlés ; lisibilité
téléphone ; lister honnêtement le non-vérifié ; jamais publier sans accord
explicite). Ce rapport prépare la partie QA de l'étape 8 (MCP Quantum
`yourcut.*`) : `plan_preview`, aperçus avant/après, planche-contact et
`qa_report`. Aucun code YourCut n'existe encore : c'est une spécification
prête à implémenter, avec une preuve technique réelle sur les outils.

## 1. Preuve technique réalisée pour ce rapport

Machine Muse, 2026-12-21 : FFmpeg/ffprobe 9.1 présents, filtres
`blackdetect`, `silencedetect`, `loudnorm`, `ebur128`, `freezedetect`,
`scdet`, `astats`, `signalstats`, `tile`, `drawbox` disponibles.

Vidéo synthétique de test générée dans `/tmp` (1080×1920, 30 fps, 2 s bleu +
1 s noir, sinus 440 Hz 2 s + 1 s silence), puis analysée :

- `ffprobe` JSON : h264 1080×1920 30/1, aac 48 kHz, durée 3,000 s.
- `blackdetect=d=0.5:pix_th=0.10` → `black_start:2 black_end:2.966667
  black_duration:0.966667` : le plan noir est détecté aux bons timecodes.
- `silencedetect=noise=-50dB:d=0.5` → `silence_start: 2`, `silence_end: 3`,
  durée 1 s : le silence est détecté aux bons timecodes.
- `loudnorm=print_format=json` → `input_i: -22.25 LUFS`,
  `input_tp: -17.84 dBTP`, `input_lra: 0.20 LU` : mesure LUFS/true-peak
  exploitable en JSON.

Conclusion : toute la chaîne QA décrite ci-dessous est réalisable avec
FFmpeg/ffprobe en processus séparé (moteur rajouté, jamais de code copié),
plus le rendu d'image FilmCraft déjà prouvé (`filmcraft-cli render`,
960×540 en ~102 ms sur le projet démo, voir `docs/OBJECTIFS.md`).

Non vérifié à ce stade : QA sur un vrai rendu FilmCraft complet, seuils sur
contenu réel (visages, sous-titres), zones sûres sur les apps réelles
(YouTube/TikTok/Instagram changent leurs interfaces), performance sur
vidéos longues, comportement Android/tablette.

## 2. Principe : aucun rendu « terminé » sans rapport QA

Flux imposé à chaque écriture et chaque export :

1. L'IA prépare un plan d'opérations (étape 8, agents 1-2 : correspondance
   commandes Craft, scopes, approbation par hash).
2. `yourcut.plan_preview` applique le plan sur une copie/snapshot, rend les
   aperçus avant/après et la planche-contact, calcule le diff et les
   risques, et renvoie un hash de plan.
3. L'utilisateur approuve le contenu exact (images + résumé). L'écriture
   vérifie hash et révision attendue.
4. Après écriture/export, `yourcut.qa_report` analyse le fichier réel
   produit (jamais seulement le projet) et joint le rapport au journal.
5. Statuts possibles : `pass`, `warn` (livrable avec réserves listées),
   `fail` (bloquant : le rendu n'est pas présenté comme terminé).
6. La publication reste une action séparée, approuvée explicitement,
   jamais automatique après un QA vert (règle du skill).

La QA automatique ne remplace pas le visionnage humain/IA de la vidéo
entière pour la preuve finale (règle du skill) : elle sert de filet
objectif et reproductible, le visionnage reste exigé avant livraison
importante.

## 3. Aperçus avant/après (`plan_preview`)

### Quels instants rendre
- Pour chaque opération du plan : image **avant** et **après** au même
  timecode, choisi au centre du clip touché (ou au point d'effet maximal
  pour une transition : début, milieu, fin).
- Pour un plan qui touche beaucoup de clips : échantillonnage plafonné
  (défaut 12 paires), en priorisant les plus gros changements (durée,
  recadrage, couleur, texte), plus première et dernière image de la
  timeline.
- Timecodes toujours en temps rationnel (images + fps) dans le JSON,
  secondes seulement en affichage.

### Comment rendre
- Image unique : moteur Craft (`filmcraft-cli render --seconds S --out
  f.png --scale f`, déjà prouvé) sur le snapshot avant et après.
- Échelle par défaut 0,5 (ex. 540×960 pour du 1080×1920) : assez lisible
  sur téléphone, léger à transmettre via MCP. Échelle 1,0 sur demande.
- Surimpression optionnelle des zones sûres (voir §7) et des boîtes de
  sous-titres/titres, désactivable, jamais incrustée dans l'export.
- Chaque image est référencée par ID d'artefact + hash SHA-256, pas par
  chemin libre (règle sécurité du plan : l'IA manipule des IDs).

### Sortie JSON de `plan_preview` (proposition)
```json
{
  "plan_hash": "sha256:…",
  "revision_before": 42,
  "revision_after_preview": 43,
  "summary_fr": "3 coupes, 1 transition, sous-titres ajoutés",
  "diff": {"clips_added": 0, "clips_removed": 1, "duration_before_s": 31.2,
           "duration_after_s": 28.7, "tracks_touched": ["V1", "A1", "C1"]},
  "previews": [
    {"timecode_frames": 450, "fps": {"num": 30, "den": 1},
     "before_artifact": "art_…", "after_artifact": "art_…",
     "reason": "transition fondu au milieu"}
  ],
  "contact_sheet_artifact": "art_…",
  "risks": [{"code": "safe_zone_text", "severity": "warn",
             "detail": "Sous-titre dans la zone basse Shorts à 00:12"}]
}
```

## 4. Planche-contact (`preview_contact_sheet`)

- Une image unique en grille qui résume toute la timeline : 1 vignette par
  plan (détection de plans ou bornes de clips), sinon échantillonnage
  régulier (défaut 1 image / 2 s, plafond 60 vignettes).
- Chaque vignette porte son timecode incrusté en petit (lisible en zoom,
  pas gênant en vue d'ensemble) ; bordure rouge sur les vignettes en
  échec QA (noir, gel, zone sûre), orange en avertissement.
- Génération : extraction d'images FFmpeg (`fps`/`select` + `tile`) ou
  rendus Craft par plan, assemblage `tile`/`xstack`, échelle adaptée pour
  rester sous ~2 Mo en JPEG qualité 80.
- Usages : approbation rapide par Nlox sur téléphone, contrôle par l'IA
  vision sans regarder 60 images séparées, preuve jointe au journal.
- Variante avant/après : deux planches alignées sur les mêmes timecodes
  quand le plan change l'ordre ou la durée (alignement par clip ID, pas
  par seconde, pour rester comparable après coupes).

## 5. QA automatique du rendu (`qa_report`)

Analyse du fichier exporté réel, en processus FFmpeg/ffprobe séparé,
paramètres typés et validés (aucune commande libre exposée à l'IA).

### 5.1 ffprobe — conformité du conteneur
Commande de référence :
`ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,sample_rate,channels,bit_rate -show_entries format=duration,size,bit_rate -of json <fichier>`
Contrôles (comparaison demandé vs obtenu) :
- durée à ±0,1 s de la timeline (ou ±2 images) ;
- résolution et fps exacts du preset (ex. 1080×1920, 30/1) ;
- codecs attendus (h264/aac pour Shorts/TikTok/Reels par défaut) ;
- piste audio présente si la timeline en a une, 48 kHz, stéréo ;
- rotation/métadonnées parasites signalées ;
- fichier lisible de bout en bout (décodage complet en `null`, erreurs de
  décodage = `fail`).

### 5.2 Plans noirs et images gelées
- `blackdetect=d=0.5:pix_th=0.10` (seuils configurables par preset) :
  tout intervalle noir ≥ 0,5 s non déclaré intentionnel = `warn`,
  ≥ 2 s ou en tout début/fin = `fail` sauf fondu au noir explicite dans
  le projet (les fondus connus sont whitelistés par timecode).
- `freezedetect` : image gelée ≥ 2 s hors plan fixe déclaré = `warn`
  (peut être un titre ou un plan volontaire : jamais `fail` automatique).
- Première et dernière image extraites et jointes au rapport : un export
  qui commence/finit sur du noir involontaire se voit immédiatement.

### 5.3 Silences et audio
- `silencedetect=noise=-50dB:d=0.8` : silence ≥ 0,8 s au milieu d'une
  phrase ou ≥ 1,5 s n'importe où = `warn` ; piste entièrement silencieuse
  alors que la timeline a du son = `fail`.
- Début/fin : silence initial > 0,5 s signalé (mauvais pour les Shorts).
- `astats` : niveau RMS/crête par canal, détection d'écrêtage
  (échantillons à 0 dBFS répétés = `warn`, massif = `fail`).
- Déséquilibre gauche/droite > 6 dB sur voix centrée = `warn`.

### 5.4 Loudness LUFS
- Mesure `loudnorm=print_format=json` (ou `ebur128=peak=true`) :
  intégré (LUFS), true peak (dBTP), LRA.
- Cibles par preset, configurables : Shorts/TikTok/Reels/YouTube
  **−14 LUFS ±1, true peak ≤ −1 dBTP** (aligné sur la normalisation des
  plateformes) ; podcast/voix seule −16 LUFS ; diffusion EBU R128 −23 LUFS.
- Hors cible de > 2 LU ou true peak > −0,3 dBTP = `warn` avec la
  correction proposée (gain en dB) ; true peak ≥ 0 dBTP = `fail`.
- La QA mesure, elle ne renormalise jamais en silence : toute correction
  repasse par un plan approuvé.

### 5.5 Sous-titres et texte
- Piste de sous-titres présente si demandée ; chevauchements, durées
  < 0,8 s ou > 7 s, vitesse de lecture > 20 caractères/s = `warn`.
- Une seule langue par piste (règle du skill : voix dans une seule langue,
  aucun sous-titre doublé) : détection de doublons exacts et de pistes
  dupliquées incrustées + séparées en même temps.
- Boîtes de texte vérifiées contre les zones sûres (§7) et la lisibilité
  téléphone : hauteur de texte < ~2,5 % de la hauteur d'image en 9:16 =
  `warn` (illisible en petit format).

### 5.6 Divers
- `scdet` : nombre de plans cohérent avec la timeline (± transitions).
- `signalstats` : images anormalement sombres/claires (YAVG extrême)
  signalées en `warn`.
- Poids du fichier vs preset (limites d'upload plateforme) = `warn`.

## 6. Rapport QA — format de sortie

```json
{
  "render_artifact": "art_…",
  "file_sha256": "…",
  "preset": "shorts-1080x1920-30",
  "status": "warn",
  "probe": {"duration_s": 28.7, "width": 1080, "height": 1920,
            "fps": "30/1", "vcodec": "h264", "acodec": "aac",
            "sample_rate": 48000, "channels": 2},
  "loudness": {"integrated_lufs": -15.8, "true_peak_dbtp": -1.2,
               "lra_lu": 4.1, "target_lufs": -14},
  "checks": [
    {"code": "black_interval", "severity": "warn",
     "start_s": 12.0, "end_s": 12.7, "detail": "Plan noir 0,7 s"},
    {"code": "silence", "severity": "ok"},
    {"code": "safe_zone", "severity": "warn",
     "detail": "Titre dans la zone haute Shorts à 00:03"}
  ],
  "contact_sheet_artifact": "art_…",
  "first_frame_artifact": "art_…", "last_frame_artifact": "art_…",
  "unverified": ["Visionnage complet humain", "Rendu sur appareil réel"]
}
```
Chaque contrôle a un code stable, une sévérité (`ok|warn|fail`), des
timecodes rationnels et un détail en français simple. Le champ
`unverified` est obligatoire (règle du skill : dire honnêtement ce qui
n'a pas été vérifié).

## 7. Zones sûres (Shorts / TikTok / Reels)

Les interfaces des plateformes recouvrent les bords de la vidéo 9:16.
Profils configurables (pourcentages de la hauteur/largeur, à revalider
périodiquement car les apps évoluent ; valeurs de départ prudentes) :

| Profil | Haut | Bas | Droite (boutons) | Gauche |
|---|---|---|---|---|
| YouTube Shorts | ~10 % | ~22 % | ~12 % | ~4 % |
| TikTok | ~12 % | ~25 % | ~14 % | ~4 % |
| Instagram Reels | ~12 % | ~28 % | ~14 % | ~4 % |
| 16:9 YouTube | ~5 % | ~10 % (barre de progression) | ~5 % | ~5 % |

- Contrôle : boîtes de titres/sous-titres/logos connues du projet JSON
  intersectées avec les zones du profil choisi ; intersection = `warn`
  avec l'image de preuve surimprimée (grille des zones dessinée par
  `drawbox` sur une copie d'aperçu, jamais sur l'export).
- Visages : si une détection de visage est disponible (module IA rajouté),
  visage coupé par la zone basse/droite = `warn` ; sinon marqué
  `unverified`, jamais inventé.
- Le profil est choisi par le preset d'export ; l'utilisateur peut
  désactiver un profil, la désactivation est journalisée.

## 8. Points d'accroche pour l'implémentation

- **Rendu d'images** : `filmcraft-cli render` (prouvé) pour avant/après et
  vignettes par plan ; FFmpeg pour extraction massive et planche-contact.
- **Analyse** : module YourCut `qa` qui lance ffprobe/ffmpeg en processus
  séparés, paramètres construits depuis des types validés (seuils bornés),
  timeouts et limites CPU, sortie parsée en JSON structuré.
- **Artefacts** : images/planches/rapports stockés par ID + hash, joints
  au journal d'opérations, purgeables, jamais de chemin libre côté IA.
- **Outils MCP** : `yourcut.plan_preview` (lecture, produit le hash),
  `yourcut.preview_frame`, `yourcut.preview_contact_sheet`,
  `yourcut.qa_report` (lecture sur artefact existant ; le rendu qui le
  précède reste une écriture approuvée).
- **Seuils** : fichier de presets versionné (`presets/qa/*.json`) pour
  ajuster LUFS/zones/seuils sans recompiler ; chaque rapport cite la
  version des seuils utilisés.
- **Tests** : vidéos synthétiques générées par lavfi (noir, silence,
  gel, écrêtage, mauvaise résolution) comme celle de la preuve §1,
  assertions sur les codes/sévérités ; un vrai Shorts de phase 0 comme
  test d'acceptation final, visionné en entier.

## 9. Limites honnêtes

- Seuils et zones sûres sont des valeurs de départ à calibrer sur de
  vraies vidéos et les apps réelles de Nlox ; rien n'est prouvé sur
  appareil à ce stade.
- La QA automatique ne juge ni le sens, ni l'humour, ni si le personnage
  agit chaque beat (règle du skill) : visionnage complet toujours requis
  avant livraison importante, publication jamais sans accord explicite.
- FilmCraft alpha : le rendu d'image est prouvé sur la démo, pas encore
  sur un projet YourCut complet avec effets/sous-titres.
