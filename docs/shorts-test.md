# Shorts de test YourCut AI — fiche de publication (préparation T6c)

Préparée le 2026-12-21 ~02:20 CET. **Rien n'a été publié, aucun commit
fait par cette tâche.** Fiche prête à copier-coller le jour où Nlox
donne le feu vert de publication.

## Fichier à publier

- Chemin local (non commité, `.cache/`) :
  `.cache/shorts-phase0/out/yourcut-shorts-phase0.mp4`
- SHA256 (recalculé le 2026-12-21, identique à
  `.cache/shorts-phase0/out/preuve-shorts/sha256.txt`) :

  ```
  9d409f3230fc114a9607ce77ae49ee80641af63d0b2aeafac337b80e9d4f2776
  ```

- ffprobe frais : 1080×1920 (9:16), H.264, 30 fps, durée 23,21 s,
  29 426 317 octets, ~10,1 Mb/s ; audio AAC 48 kHz stéréo.
- Loudness mesurée (`preuve-shorts/loudnorm.txt`) : −14,18 LUFS
  intégrés, true peak −3,15 dBTP — dans la cible Shorts (−14 LUFS).
- Voix : Kokoro locale `ff_siwis` (synthétique, voir notes).
- Script parlé (`.cache/shorts-phase0/captions/script.txt`) :
  « Et si ton logiciel de montage travaillait pour toi ? YourCut AI,
  par Quantum : un montage complet, pensé d'abord pour les
  intelligences artificielles. Tu décris, l'IA coupe, titre,
  sous-titre et mixe. Chaque action est journalisée, annulable,
  vérifiée. FilmCraft, EffectCraft, SoundCraft : la base open
  source, le style Quantum. YourCut AI. Le montage, enfin, qui
  t'obéit. »

## Titre (proposé, ≤ 100 caractères)

```
Et si ton logiciel de montage travaillait pour toi ? 🎬 #Shorts
```

Variante courte si le titre doit porter la marque :

```
YourCut AI : le montage qui t'obéit #Shorts
```

## Description (proposée, prête à coller)

```
YourCut AI, par Quantum : un montage complet pensé d'abord pour les
intelligences artificielles. Tu décris, l'IA coupe, titre, sous-titre
et mixe — chaque action est journalisée, annulable et vérifiée.

FilmCraft, EffectCraft, SoundCraft : la base open source, le style
Quantum.

⚠️ Vidéo de test : voix synthétique générée localement (Kokoro),
montage réalisé avec YourCut AI lui-même.

#Shorts #YourCutAI #Quantum #MontageVideo #IA #OpenSource
```

## Hashtags

`#Shorts #YourCutAI #Quantum #MontageVideo #IA #OpenSource`

(6 hashtags : YouTube n'affiche que les 3 premiers au-dessus du titre ;
`#Shorts` en premier pour la classification.)

## Réglages de publication recommandés (à valider par Nlox)

- Visibilité : **non répertoriée d'abord** (test), passage en public
  seulement après visionnage de Nlox sur son téléphone.
- Audience : « Non, ce n'est pas conçu pour les enfants ».
- Contenu modifié/synthétique : cocher la déclaration YouTube
  (voix synthétique Kokoro) — à confirmer dans l'interface au moment
  de l'upload, le libellé exact n'a pas été vérifié ici.
- Langue : français. Sous-titres : brûlés dans la vidéo ; fichier
  `.cache/shorts-phase0/captions/captions-finales.srt` disponible si
  un upload de sous-titres séparé est voulu (voir écart ci-dessous).

## Notes / écarts relevés (evidence-based-completion)

- ⚠️ **Écart captions/durée** : le SRT final court jusqu'à 25,30 s
  alors que le MP4 dure 23,21 s. Les sous-titres brûlés peuvent donc
  être décalés en fin de vidéo, ou le SRT correspond à une voix plus
  lente. À vérifier en visionnant avant publication ; ne pas uploader
  ce SRT tel quel sans contrôle.
- ⚠️ **QA visionnée non refaite** : `preuve-shorts/verdict-a-remplir.md`
  est encore vierge (PRÊT / À CORRIGER non tranché, visionnage
  téléphone + bureau + sans son + son seul non consigné). Le bilan
  `docs/BILAN-RESTE-A-FAIRE.md` (tâche 15) dit la même chose.
- L'artefact vit dans `.cache/` : non commité, perdu si le cache est
  nettoyé. Le SHA256 ci-dessus permet de prouver qu'un fichier
  retrouvé est bien celui-ci.
- Autorisation de contexte : `docs/progress.md` consigne l'accord de
  Nlox du 2026-12-21 01:28 (« Tu peux publier pour test si tu veux a
  chaque fois »). Cette fiche ne publie rien : la décision et l'upload
  restent à l'agent parent / à Nlox.

## Non vérifié (explicite)

- Rendu et lisibilité des sous-titres sur l'appareil réel de Nlox.
- Synchronisation voix/sous-titres en fin de vidéo (écart SRT ci-dessus).
- Aucune publication réelle, aucun lien YouTube, aucun test d'upload.
- Libellés exacts des réglages YouTube Studio (déclaration contenu
  synthétique) non revérifiés dans l'interface.
