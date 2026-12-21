# Short de test YourCut AI — métadonnées honnêtes (tâche 13c)

Mise à jour le 2026-12-21 (suite des tâches 13 et 13b, voir
`docs/plan-concret/tache-13-short.md` et `tache-13b-qa-short.md`).
**Rien n'a été publié, aucun upload, aucun commentaire.** Cette fiche
prépare les métadonnées ; elle ne vaut pas autorisation de publier.

## Règle d'honnêteté (à ne pas enfreindre)

- La vidéo v2 de préparation a été reconstruite avec **ffmpeg**, hors
  chaîne MCP. Elle ne prouve donc pas que YourCut a monté ce Short :
  aucune métadonnée ne doit l'affirmer pour ce fichier.
- YourCut AI est **source-available** (vente du logiciel interdite,
  voir la licence du dépôt) ; seuls FilmCraft, EffectCraft et
  SoundCraft sont la « base open source » (Apache-2.0). Ne jamais
  présenter YourCut lui-même comme open source, ni en hashtag.
- La variante A ci-dessous n'est utilisable que pour un futur fichier
  réellement monté par une IA via les outils `yourcut.*` du MCP
  Quantum unique, journal à l'appui. Pour tout autre fichier, seule
  la variante B est honnête — et son upload n'est pas recommandé :
  le Short officiel attend le re-montage MCP.

## Fichiers concernés (aucun n'est le Short officiel)

| Fichier | Statut | SHA256 |
|---|---|---|
| `.cache/shorts-phase0/out/yourcut-shorts-phase0.mp4` (v1, 29 426 317 octets, 23,21 s) | Remplacée : letterbox canyon, titres doublant les captions, SRT fautif jusqu'à 25,30 s. Ne pas publier. | `9d409f3230fc114a9607ce77ae49ee80641af63d0b2aeafac337b80e9d4f2776` |
| `.cache/short-officiel-prep/yourcut-short-prep-v2.mp4` (v2 ffmpeg, 8 593 650 octets, 23,233 s, 1080×1920, H.264 30 fps, AAC) | Référence de rendu cible, QA locale faite (tâche 13b : −14,18 LUFS, true peak −3,15 dBTP, captions 29/29 en zones sûres). Pas publiable comme Short officiel. | `6501d0f4bf1f56081003c442a14d919cb8e0f2ec46b64dfe92be029053e84aed` |
| Futur montage MCP officiel | À produire via `yourcut.*` après déploiement dans le MCP Quantum unique, puis re-QA complète. Nouveau fichier = nouveau hash = nouvelle approbation. | À calculer à l'export |

Voix : Kokoro locale `ff_siwis` (synthétique, déclaration YouTube à
cocher). Script parlé : « Et si ton logiciel de montage travaillait
pour toi ? YourCut AI, par Quantum : un montage complet, pensé
d'abord pour les intelligences artificielles. Tu décris, l'IA coupe,
titre, sous-titre et mixe. Chaque action est journalisée, annulable,
vérifiée. FilmCraft, EffectCraft, SoundCraft : la base open source,
le style Quantum. YourCut AI. Le montage, enfin, qui t'obéit. »
Assets CC0/domaine public (détail dans `tache-13-short.md`).

## Titre (à approuver, ≤ 100 caractères)

Proposition (62 caractères) :

```
Et si ton logiciel de montage travaillait pour toi ? 🎬 #Shorts
```

Variante marque (43 caractères) :

```
YourCut AI : le montage qui t'obéit #Shorts
```

## Description — variante A (officielle, conditionnelle)

Utilisable **uniquement** si le fichier uploadé a réellement été
monté par une IA via YourCut AI dans le MCP Quantum unique (journal
conservé, re-QA faite sur ce hash). Sinon, cette variante est fausse
et interdite.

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

Commentaire épinglé associé (même condition) : « Ce Short a été monté
par une IA avec YourCut AI, via le MCP Quantum : elle a décrit, coupé,
titré, sous-titré et mixé, chaque action journalisée. 🎬 »

## Description — variante B (honnête pour la v2, non recommandée)

Seule variante vraie si la v2 ffmpeg était un jour uploadée telle
quelle. Recommandation des tâches 13/13b : ne pas l'uploader comme
Short officiel ; attendre le re-montage MCP et la variante A.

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

Aucun commentaire épinglé « monté par une IA » avec cette variante.

## Hashtags

`#Shorts #YourCutAI #Quantum #MontageVideo #IA`

5 hashtags ; YouTube affiche les 3 premiers au-dessus du titre.
Aucun hashtag suggérant que YourCut est open source (voir règle
d'honnêteté ci-dessus).

## Réglages recommandés (à valider par Nlox)

- Visibilité : **non répertoriée d'abord**, public seulement après
  visionnage de Nlox sur son téléphone.
- Audience : « Non, ce n'est pas conçu pour les enfants ».
- Contenu modifié/synthétique : cocher la déclaration YouTube (voix
  Kokoro) — libellé exact à confirmer dans YouTube Studio le jour J.
- Langue : français. Catégorie proposée : Sciences et technologies.
- Sous-titres : brûlés dans la vidéo ; piste séparée possible avec
  `.cache/short-officiel-prep/captions-v2.srt` (corrigé, dernier cue
  21,40–22,41 s). Ne jamais uploader l'ancien SRT fautif (25,30 s).
- Miniature : première frame = logo Y Nova Cut sur noir ; choix final
  à l'upload.

## Approbation par hash (obligatoire avant tout upload)

Aucun upload sans approbation explicite de Nlox portant sur le
**hash exact** du fichier qui partira. Toute modification du fichier
(nouveau hash), du titre, de la description ou de la variante annule
l'approbation et exige une nouvelle validation. Silence = refus.

À remplir et faire valider le jour J :

- [ ] SHA256 du fichier uploadé : `______________________________`
      (recalculé juste avant l'upload, identique au fichier visionné)
- [ ] Provenance prouvée : montage via `yourcut.*` du MCP Quantum
      unique, journal conservé (variante A) — ou variante B assumée
- [ ] Titre exact approuvé ; description et variante (A ou B) approuvées
- [ ] Chaîne de destination confirmée ; visibilité et horaire décidés
- [ ] Visionnage entier par Nlox sur ce hash : téléphone + bureau +
      sans son + son seul ; lisibilité des captions sur son appareil
- [ ] Déclaration voix synthétique cochée ; audience non-enfants
- [ ] Anti-doublon SHA256 contre les Shorts déjà publiés/programmés
      (routines Koba / Nlox Animation) fait juste avant l'upload

## Non vérifié (explicite)

- Rendu et lisibilité des captions sur l'appareil réel de Nlox ;
  écoute humaine de la v2 (mesures seulement, tâche 13b).
- Chaîne cible, horaire, libellés exacts YouTube Studio au jour J.
- Anti-doublon contre les files de publication existantes.
- Le montage MCP officiel n'existe pas encore : déploiement
  `yourcut.*` dans le MCP Quantum unique toujours en attente.
