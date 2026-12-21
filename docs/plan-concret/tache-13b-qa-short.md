# Tâche 13b — QA locale du Short v2 de préparation (2026-12-21)

**Statut : QA LOCALE FAITE, RIEN PUBLIÉ, AUCUN UPLOAD.** Suite de
`tache-13-short.md`. Objet audité : la reconstruction ffmpeg v2 de
préparation (explicitement PAS le montage MCP officiel). Le Short officiel
attend toujours : déploiement `yourcut.*` dans le MCP Quantum unique →
re-montage via cette chaîne → re-QA complète sur le nouveau fichier →
approbation explicite de Nlox sur le hash exact. Aucun outil MCP appelé,
aucune vidéo envoyée nulle part par cette tâche.

## Fichier audité (identité prouvée)

- `.cache/short-officiel-prep/yourcut-short-prep-v2.mp4` (non commité,
  `.cache/` ignoré par git — vérifié `git check-ignore`)
- SHA256 recalculé : `6501d0f4bf1f56081003c442a14d919cb8e0f2ec46b64dfe92be029053e84aed`
  (identique à `tache-13-short.md`) ; 8 593 650 octets.
- ffprobe frais : 1080×1920 (9:16), H.264 High, 30 fps, 697 frames,
  vidéo 23,233 s, ~2,63 Mb/s ; audio AAC LC 48 kHz stéréo, 23,210 s,
  ~320 kb/s. Aucune piste de sous-titres embarquée (captions brûlées),
  métadonnées conteneur = encodeur seulement (aucun titre/description
  embarqués, aucun secret).

## Visionnage intégral par frames échantillonnées

Planches générées dans `.cache/short-officiel-prep/qa-13b/` (non commitées) :

- `planche-integrale-0.5s.png` — 47 frames, une toutes les 0,5 s de
  0,00 à 23,00 s (couverture intégrale de la durée).
- `planche-cues-zones-sures.png` — 29 frames au milieu de chaque cue,
  avec gabarit zones sûres superposé (rouge : boutons droite ≥84 %
  largeur, bas ≥75 % hauteur, haut ≤8 % hauteur).
- `planche-raccords.png` — frames à ±0,12 s de chaque raccord
  (2,98 / 8,04 / 10,78 / 13,54 / 19,56 s) + première/dernière image.
- `cue04/10/15/25-bande-captions.png` — bande captions pleine résolution
  des 4 cues les plus larges, gabarit superposé.

Verdict planche intégrale (47 frames visionnées une à une) :

- Plein cadre 9:16 sur tous les plans, canyon inclus : plus aucun
  letterbox ✔ ; aucun titre doublant les captions ✔ (seul le logo Y
  ouvre/ferme).
- Captions : une seule ligne, centrées, à ~71–74 % de hauteur sur
  toutes les frames ; lisibles même en vignette, y compris sur le
  canyon clair (14–19 s) et sur les traînées lumineuses chargées
  (8,5–10,5 s) — la boîte rendue paraît quasi opaque à l'œil, plus
  sombre que les 33 % théoriques de l'alpha ASS.
- Raccords visibles aux bons endroits entre frames voisines
  (nuages→traînées entre 8,0 et 8,5 s ; traînées→étoiles entre 10,5 et
  11,0 s ; étoiles→canyon entre 13,5 et 14,0 s ; canyon→logo entre
  19,5 et 20,0 s), cohérents avec le plan par plans de la tâche 13.
- Première frame : logo + « ET SI » (accroche immédiate, pas de noir
  vide) ; dernière frame : logo seul propre, boucle logo→logo nette.
- Points d'attention (non bloquants pour une v2 de préparation) :
  logo statique ~3,0 s en ouverture et ~3,7 s en fermeture (dont
  0,82 s après la dernière caption) — rythme lent assumé ou à animer
  au re-montage MCP ; canyon visiblement plus doux (upscale 640×360,
  limite déjà assumée tâche 13) ; plan traînées lumineuses très chargé
  derrière les captions (lisibilité sauvée par la boîte).

Verdict planche cues + zones sûres (29/29 cues visionnés au milieu de
chaque cue, gabarit rouge superposé) : texte exact partout, aucune
caption dans les zones boutons droite (≥84 %), bas (≥75 %) ni haut
(≤8 %) ; les cues les plus larges (c04, c10) approchent la ligne 84 %
sans la toucher ✔. Planche raccords (12 frames ±0,12 s) : coupes
franches aux 5 raccords, caption du nouveau plan déjà en place après
chaque coupe, aucune frame noire ou déchirée aux transitions ✔.

Contrôles automatiques image : `blackdetect` (d=0,3 s, pix_th=0,10) →
aucune plage noire ; `freezedetect` (n=−60 dB, d=2 s) → aucune image
figée ≥2 s au seuil −60 dB (les captions qui changent suffisent à
éviter le déclenchement sur les plans logo statiques).

## Captions — lisibilité et zones sûres (mesuré)

- Source : `captions-v2.srt` (SHA256 `c232a3ce…febb0`, identique au SRT
  corrigé phase 0, `cmp` OK) + `captions-v2.ass` (SHA256 `332623d0…cbc2`).
- 29 cues, monotones, aucun chevauchement ; premier 0,00 s, dernier
  21,40–22,41 s, marge 0,82 s avant la fin vidéo (23,233 s) ✔.
- Texte des cues = script parlé mot pour mot (comparaison automatique,
  seule différence : espaces avant « ? »/« : ») ✔. Aucune faute relevée.
- Durées : min 0,24 s (c14 « TITRE, »), max 1,31 s, moyenne 0,73 s.
  2 cues < 0,4 s (c07 « UN MONTAGE » 0,38 s, c14 0,24 s) : rythme
  karaoké assumé, lisible parce que la voix porte le sens, mais ce sont
  les deux cues les plus exigeants en lecture sans son.
- Vitesse de lecture : max 26,3 caractères/s (c07), c03/c14 à 25,0 ;
  le reste ≤ 23,9. Au-dessus du confort de lecture (~20 car/s) sur les
  cues courts — acceptable en captions mot-à-mot synchronisées voix,
  à revalider au visionnage sans son de Nlox.
- Style ASS : DejaVu Sans gras 57 (= 2,97 % de la hauteur, sous la
  recommandation ≤57), blanc, contour noir 3, boîte noire translucide
  (BorderStyle 3, BackColour `&HAA000000`), centré bas (alignement 2),
  marges L/R 175 px, MarginV 500.
- Zones sûres (théorique, bornes dures du style) : largeur utile
  730 px = 67,6 % ; bord droit maximal possible 905 px = **83,8 % <
  84 %** (zone boutons) ✔ ; bas de boîte à 1420 px = **74,0 % < 75 %**
  (zone titre/chaîne) ✔ ; haut de boîte ≈ 1350 px ≈ 70 % (loin de la
  barre haute ≤8 %) ✔. Aucun pop/échelle animée dans l'ASS, donc pas
  de dépassement dynamique comme redouté en v1.
- Contraste : l'alpha ASS `&HAA000000` vaudrait ~33 % d'opacité en
  théorie, mais le rendu brûlé montre une boîte **noire opaque**
  (vérifié pleine résolution sur c15 traînées lumineuses et c25 canyon
  clair : blanc sur noir franc, contraste maximal, bord droit nettement
  à gauche de la ligne 84 %, bas de boîte ~20 px au-dessus de la ligne
  75 %). Aucun correctif de contraste nécessaire sur la v2 ; au
  re-montage MCP, revérifier que le moteur de rendu produit la même
  boîte opaque (un autre moteur pourrait honorer l'alpha).

## Audio — loudness, silences, clipping (remesuré sur la v2)

- Loudness (`loudnorm`, mesure) : **−14,18 LUFS intégrés, true peak
  −3,15 dBTP, LRA 3,10 LU** → cible Shorts ≈ −14 LUFS ✔, TP ≤ −1 ✔
  (marge 2,15 dB). Identique à la v1, cohérent avec `-c:a copy`.
- Clipping : décodage f32 complet (1 114 080 échantillons/canal) →
  **0 échantillon ≥ 0,80**, donc 0 à 0,99/0,999/1,0 ; pic échantillon
  0,696 = −3,15 dBFS ; `astats` flat factor 0, aucun NaN/Inf. Aucune
  saturation ✔.
- Silences : `silencedetect` d=0,3 s → **aucun silence ≥0,3 s** aux
  seuils −50, −40, −35, −30, −28 et même −25 dB (tapis musical
  continu, aucun trou mort) ✔.
- Niveaux par tranches de 0,5 s : RMS entre −13,7 et −19,2 dB,
  pics entre −3,1 et −8,1 dB ; pas de chute ni de saut brutal entre
  tranches voisines (écart max ~1,5 dB RMS) ✔.
- Début : voix dès 0,00 s (première fenêtre 50 ms à −19,8 dB RMS,
  montée immédiate, pas de blanc d'attaque) — accroche directe,
  cohérente avec le cue c01 à 0,00 s.
- Fin : dernière fenêtre 50 ms à −18,8 dB RMS, dernier échantillon
  ≈ 0,0007 (pas de clic de coupure), mais le tapis musical est encore
  audible à la coupure (pas de fondu de sortie mesurable) : la boucle
  Shorts repartira sur l'accroche, acceptable, fondu à envisager au
  re-montage MCP si Nlox le souhaite.
- Non fait : écoute casque/haut-parleur (pas d'oreille humaine ici) ;
  intelligibilité voix vs musique jugée seulement par les niveaux.

## Métadonnées YouTube préparées (sans upload, à approuver)

Base `docs/shorts-test.md` relue et **corrigée sur deux points** avant
préparation : (1) sa description affirmait « montage réalisé avec
YourCut AI lui-même » — faux pour la v2 ffmpeg, vrai seulement après
le re-montage MCP prouvé ; (2) hashtag `#OpenSource` ambigu (YourCut
est source-available, seuls les Craft sont Apache-2.0) — retiré.

### Titre (proposé, 62 caractères, ≤100 ✔)

```
Et si ton logiciel de montage travaillait pour toi ? 🎬 #Shorts
```

Variante marque (43 caractères) : `YourCut AI : le montage qui t'obéit #Shorts`

### Description — variante A (officielle, seulement si re-montage MCP prouvé)

```
YourCut AI, par Quantum : un montage complet pensé d'abord pour les
intelligences artificielles. Tu décris, l'IA coupe, titre, sous-titre
et mixe — chaque action est journalisée, annulable et vérifiée.

FilmCraft, EffectCraft, SoundCraft : la base open source, le style
Quantum.

Montage de ce Short réalisé par une IA via YourCut AI (MCP Quantum).
Voix synthétique générée localement (Kokoro).

#Shorts #YourCutAI #Quantum #MontageVideo #IA
```

### Description — variante B (honnête si la v2 était un jour uploadée telle quelle ; non recommandé)

```
YourCut AI, par Quantum : un montage complet pensé d'abord pour les
intelligences artificielles. Tu décris, l'IA coupe, titre, sous-titre
et mixe — chaque action est journalisée, annulable et vérifiée.

FilmCraft, EffectCraft, SoundCraft : la base open source, le style
Quantum.

⚠️ Vidéo de test de préparation : voix synthétique générée localement
(Kokoro), montage de préparation, version officielle à venir.

#Shorts #YourCutAI #Quantum #MontageVideo #IA
```

### Hashtags, commentaire épinglé, réglages

- Hashtags : `#Shorts #YourCutAI #Quantum #MontageVideo #IA`
  (5 ; YouTube affiche les 3 premiers au-dessus du titre).
- Commentaire épinglé (préparé, variante A) : « Ce Short a été monté
  par une IA avec YourCut AI, via le MCP Quantum : elle a décrit, coupé,
  titré, sous-titré et mixé, chaque action journalisée. 🎬 » — à
  n'utiliser que si la chaîne MCP l'a réellement produit.
- Visibilité : **non répertoriée d'abord**, public après visionnage de
  Nlox sur son téléphone. Audience : « Non, ce n'est pas conçu pour les
  enfants ». Déclaration contenu modifié/synthétique : à cocher (voix
  Kokoro) — libellé exact à confirmer dans YouTube Studio le jour J.
  Langue : français. Catégorie proposée : Sciences et technologies.
- Sous-titres : brûlés dans la vidéo ; piste séparée possible avec
  `captions-v2.srt` (corrigé, timings ≤ durée — l'ancien SRT fautif
  jusqu'à 25,30 s ne doit pas être uploadé).
- Miniature : première frame = logo Y sur noir (lisible en petit
  format, aucun texte coupé) ; choix final à l'upload.
- Chaîne de destination : **non confirmée** dans cette tâche (checklist
  §0) ; aucun horaire décidé ; anti-doublon SHA256 vs Shorts
  publiés/programmés à faire juste avant tout upload (hash v2 ≠ hash v1
  `9d409f32…f2776`, mais les files Koba/Nlox Animation n'ont pas été
  consultées ici).
- Claims relus : « base open source » = les Craft Apache-2.0 ✔ ;
  « journalisée, annulable, vérifiée » et « l'IA coupe… » = promesses
  produit à ne publier qu'une fois la chaîne MCP prouvée ; aucune
  promesse chiffrée ; ne jamais écrire « YourCut open source ».

## Verdict QA v2

**PRÊTE comme référence de rendu cible, PAS publiable comme Short
officiel.** Aucun défaut bloquant trouvé sur la v2 : identité/hash,
plein cadre, captions 29/29 lisibles en zones sûres, loudness
−14,18 LUFS / TP −3,15 dBTP, zéro clipping, zéro silence mort,
métadonnées préparées et corrigées. Réserves non bloquantes : logo
statique ~3,0 s + ~3,7 s, canyon doux (upscale assumé), 2 cues très
courts (0,38 s / 0,24 s), pas de fondu audio de sortie, écoute et
appareil réel de Nlox non faits. Le blocage reste entier et hors QA :
cette v2 est un montage ffmpeg de préparation — le Short officiel
exige le re-montage via `yourcut.*` du MCP Quantum unique, une re-QA
sur le nouveau hash, puis l'approbation de Nlox. **Rien publié, aucun
upload, aucun commentaire.**

## Ce qui attend le MCP (inchangé, bloquant)

1. Déploiement `yourcut.*` dans le MCP Quantum unique + `tools/list`
   public daté (tâche 12 : manifeste prêt, rien déployé).
2. Auth Compte Quantum bout-en-bout pour un client IA réel, écritures
   sous approbation du contenu exact.
3. Re-montage du Short par cette chaîne (journal conservé), ré-export,
   puis **re-QA complète** : les mesures ci-dessus valent pour la v2
   ffmpeg, pas pour le futur fichier MCP (nouveau hash = nouvelle QA).
4. Visionnage entier de Nlox (téléphone + bureau + sans son + son seul)
   et approbation explicite : fichier, titre, description, chaîne,
   visibilité, horaire. Silence = refus. **Rien n'a été publié.**

## Non vérifié (explicite)

- Rendu/lisibilité sur l'appareil réel de Nlox (taille 57 ; boîte
  opaque vérifiée pleine résolution ici, pas sur son écran) ; écoute
  humaine casque/haut-parleur.
- Synchronisation fine voix/captions à l'oreille (timings prouvés par
  corrélation croisée antérieure + cues cohérents, pas ré-écoutés).
- Libellés exacts YouTube Studio au jour de l'upload ; chaîne cible ;
  anti-doublon contre les files de publication existantes.
- Droits assets : repris de `tache-13-short.md` (CC0/domaine public
  vérifiés le 2026-12-14), non revérifiés à la source dans cette tâche.
