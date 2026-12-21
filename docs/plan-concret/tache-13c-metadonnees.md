# Tâche 13c — Métadonnées honnêtes du Short dans `docs/shorts-test.md` (2026-12-21)

**Statut : FAIT EN LOCAL, RIEN PUBLIÉ, AUCUN UPLOAD, AUCUN COMMIT.**
Zone exclusive respectée : seul `docs/shorts-test.md` modifié, plus ce
checkpoint. Suite des tâches 13 (`tache-13-short.md`) et 13b
(`tache-13b-qa-short.md`), relues avant modification.

## Constat de départ (prouvé)

La tâche 13b avait préparé des métadonnées corrigées dans son
checkpoint, mais la fiche `docs/shorts-test.md` elle-même contenait
encore, aux lignes 55–62 :

1. l'affirmation fausse « montage réalisé avec YourCut AI lui-même »
   (la v2 est un montage ffmpeg de préparation, hors chaîne MCP) ;
2. le hashtag `#OpenSource` ambigu (YourCut est source-available ;
   seuls les Craft sont Apache-2.0) ;
3. la v1 comme « fichier à publier » (hash `9d409f32…f2776`), alors
   qu'elle est remplacée par la v2 et entachée de défauts connus.

## Ce qui a été fait

Réécriture de `docs/shorts-test.md` (120 insertions, 73 suppressions) :

- **Règle d'honnêteté** en tête : v2 = ffmpeg, ne prouve pas la chaîne
  MCP ; YourCut source-available, « base open source » = les Craft
  Apache-2.0 uniquement ; variante A conditionnée à un montage MCP
  réel avec journal.
- **Tableau des fichiers** : v1 (remplacée, ne pas publier, hash
  complet), v2 ffmpeg (référence de rendu cible, QA 13b, hash complet
  `6501d0f4bf1f56081003c442a14d919cb8e0f2ec46b64dfe92be029053e84aed`),
  futur montage MCP officiel (hash à calculer à l'export).
- **Titres** : proposition 62 caractères et variante marque 43
  caractères (longueurs recomptées par script, ≤ 100 ✔).
- **Variante A** (officielle, conditionnelle) : description +
  commentaire épinglé repris de la tâche 13b, utilisables uniquement
  si le fichier uploadé a réellement été monté via `yourcut.*` du MCP
  Quantum unique.
- **Variante B** (honnête pour la v2, non recommandée) : description
  « vidéo de test de préparation », sans commentaire « monté par une
  IA » ; recommandation explicite d'attendre le re-montage MCP.
- **Hashtags** : `#Shorts #YourCutAI #Quantum #MontageVideo #IA`
  (5, sans hashtag open source).
- **Réglages** : non répertoriée d'abord, audience non-enfants,
  déclaration voix synthétique Kokoro, français, Sciences et
  technologies, SRT corrigé `captions-v2.srt` seulement (ancien SRT
  fautif 25,30 s interdit), miniature logo Y.
- **Approbation par hash** : section obligatoire avant tout upload —
  approbation explicite de Nlox sur le SHA256 exact du fichier
  visionné et uploadé ; tout changement de fichier/titre/description/
  variante annule l'approbation ; silence = refus ; checklist jour J
  (provenance MCP + journal, titre/description/variante, chaîne,
  visibilité, horaire, visionnage téléphone + bureau + sans son + son
  seul, déclaration synthétique, anti-doublon SHA256 vs routines
  Koba / Nlox Animation).

## Preuves (mesurées le 2026-12-21)

- Avant : `grep` trouvait les 3 occurrences fautives lignes 55, 57, 62
  de l'ancienne fiche.
- Après : `grep -n "OpenSource|montage réalisé avec YourCut|YourCut
  open source|YourCut AI lui-même" docs/shorts-test.md` → **aucune
  occurrence**.
- Hash v2 recalculé : `6501d0f4…aed`, identique aux tâches 13/13b et
  à la fiche ; fichier présent (8 593 650 octets).
- `git diff --stat -- docs/shorts-test.md` : 1 fichier, +120/−73 ;
  aucun autre fichier touché par cette tâche (l'arbre de travail
  contient par ailleurs les modifications des autres agents, non
  touchées ici).

## Ce qui attend toujours (bloquant, hors de cette tâche)

1. Déploiement `yourcut.*` dans le MCP Quantum unique + `tools/list`
   public daté ; auth Compte Quantum bout-en-bout.
2. Re-montage du Short via cette chaîne (journal conservé), ré-export,
   re-QA complète sur le nouveau hash.
3. Approbation de Nlox par hash exact selon la checklist de la fiche.
   **Rien n'a été publié par cette tâche.**

## Non vérifié (explicite)

- Rendu/lisibilité sur l'appareil réel de Nlox ; écoute humaine.
- Chaîne cible, horaire, libellés YouTube Studio au jour J ;
  anti-doublon contre les files de publication existantes.
- Droits assets repris des tâches 13/13b (CC0/domaine public),
  non revérifiés à la source ici.
