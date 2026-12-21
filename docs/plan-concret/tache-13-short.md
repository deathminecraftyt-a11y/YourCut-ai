# Tâche 13/13 — Short de test officiel : préparation locale (2026-12-21)

**Statut : PRÉPARÉ EN LOCAL, RIEN PUBLIÉ.** Le Short officiel ne part qu'après
déploiement prouvé de YourCut dans le MCP Quantum unique, puis approbation de
Nlox sur le fichier exact (voir `docs/catalogue/checklist-short-officiel.md` §0/§8
et la fiche métadonnées `docs/shorts-test.md`). Aucun upload YouTube fait ici.

## Ce qui a été fait

Reconstruction locale **v2 de préparation** (ffmpeg, explicitement PAS le montage
MCP officiel — celui-ci devra être refait via les outils `yourcut.*` pour prouver
la chaîne) corrigeant les 3 défauts connus de la v1
(`.cache/shorts-phase0/out/yourcut-shorts-phase0.mp4`, SHA256 `9d409f32…f2776`) :

1. **Letterbox supprimé** : le plan Grand Canyon (13,54–19,56 s, source 640×360)
   était affiché en bande 16:9 au milieu du 9:16. En v2, tous les plans sont
   `scale … force_original_aspect_ratio=increase + crop 1080×1920` (plein cadre).
   Limite assumée : upscale 640×360 → image canyon plus douce que les autres.
2. **Titres doublant les captions supprimés** : les 6 titres hauts (« Un montage
   complet, pensé pour les IA », « Tu décris. L'IA monte. », etc.) répétaient la
   voix/captions. En v2 : aucun titre texte, seul le logo Y Nova Cut ouvre/ferme.
3. **Captions réduites et zones sûres** : style ASS taille **57** (recommandation
   ≤57 de `captions/preuve-timings-zones-sures.md`, contre 61 en v1), marges
   latérales 175 px (texte ≤ ~68 % de largeur, bord droit < 84 % = zone boutons),
   ancre basse à ~71,5 % de hauteur (MarginV 500), fond noir translucide.
   Timings = SRT corrigé (29 cues, dernier 21,40–22,41 s ≤ 23,21 s ; l'ancien SRT
   fautif courait jusqu'à 25,30 s).

Audio : piste v1 reprise telle quelle (`-c:a copy`, voix Kokoro `ff_siwis` locale
+ musique/SFX CC0 duckés) — aucun remix, loudness inchangée.

## Plan par plans (script parlé inchangé, 23,2 s)

| Temps | Image | Voix |
|---|---|---|
| 0–2,98 s | Logo Y sur noir | « Et si ton logiciel de montage travaillait pour toi ? » |
| 2,98–8,04 s | Nuages Joshua Tree (domaine public) | « YourCut AI, par Quantum : un montage complet… » |
| 8,04–10,78 s | Ville nuit long-exposure (CC0) | « Tu décris, l'IA coupe, titre, sous-titre et mixe. » |
| 10,78–13,54 s | Étoiles Joshua Tree (domaine public) | « Chaque action est journalisée, annulable, vérifiée. » |
| 13,54–19,56 s | Grand Canyon plein cadre (domaine public) | « FilmCraft, EffectCraft, SoundCraft : la base open source, le style Quantum. » |
| 19,56–23,21 s | Logo Y sur noir | « YourCut AI. Le montage, enfin, qui t'obéit. » |

Script intégral : `.cache/shorts-phase0/captions/script.txt`. Ton/claims : aucune
promesse chiffrée ; « base open source » = les Craft Apache-2.0 (YourCut lui-même
reste source-available, cf. licence — ne pas écrire « YourCut open source »).

## Assets et droits (vérifiés dans `~/workspace/video-montage/assets/INDEX.md`, 2026-12-14)

Tous CC0/domaine public, aucun crédit requis (courtoisie possible en description) :
nuages/étoiles Joshua Tree + Grand Canyon (Wikimedia, NPS), ville-nuit (Flickr CC0),
musique `upbeat-loop` + SFX whoosh/pop/ding (Freesound CC0), logo YourCut maison,
voix Kokoro locale synthétique (déclaration contenu synthétique YouTube à cocher).
Aucun asset nouveau téléchargé pour cette tâche.

## Preuves locales (mesurées le 2026-12-21)

- Fichier : `.cache/short-officiel-prep/yourcut-short-prep-v2.mp4` (non commité)
  SHA256 `6501d0f4bf1f56081003c442a14d919cb8e0f2ec46b64dfe92be029053e84aed`,
  8 593 650 octets, 1080×1920, H.264, 30 fps, AAC, durée 23,233 s (ffprobe).
- Loudness remesurée sur la v2 : **−14,18 LUFS intégrés, true peak −3,15 dBTP**
  (cible Shorts ≈ −14 LUFS, TP ≤ −1) ✔.
- `blackdetect` (d=0,5 s) : aucune plage noire détectée ✔.
- Planche QA `.cache/short-officiel-prep/planche-v2.png` (frames 1 / 6,2 / 9,8 /
  12 / 16 / 18,5 / 21 s) visionnée : plein cadre partout (canyon inclus), aucun
  titre doublon, captions une ligne, centrées, hors zones UI haut/bas/droite ✔.
- Captions livrées aussi en fichiers : `captions-v2.srt` (corrigé) +
  `captions-v2.ass` (style v2) dans le même dossier.

## QA checklist avant publication (à refaire sur le montage MCP officiel)

- [ ] Montage refait **via `yourcut.*` du MCP Quantum unique**, journal conservé
      (la v2 ffmpeg ci-dessus ne prouve que le rendu cible, pas la chaîne MCP).
- [ ] Visionnage entier téléphone + bureau + sans son + son seul, par Nlox,
      sur le fichier au hash exact qui sera uploadé.
- [ ] Lisibilité captions taille 57 sur appareil réel (v2 non testée sur device).
- [ ] Titre/description/hashtags : base prête dans `docs/shorts-test.md`,
      à ré-approuver ; déclaration voix synthétique ; audience non-enfants ;
      non répertoriée d'abord recommandé.
- [ ] Anti-doublon SHA256 vs Shorts déjà publiés/programmés (routines Koba/Nlox
      Animation) avant tout upload.

## Ce qui attend le MCP (bloquant, hors de cette tâche)

1. Déploiement `yourcut.*` dans le MCP Quantum unique + `tools/list` public daté.
2. Auth Compte Quantum bout-en-bout pour un client IA réel, écritures sous
   approbation du contenu exact.
3. Re-montage du Short par cette chaîne + ré-export + QA ci-dessus.
4. Approbation explicite de Nlox (fichier, titre, description, chaîne, visibilité,
   horaire) — silence = refus. **Rien n'a été publié par cette tâche.**

## Non vérifié (explicite)

- Rendu sur l'appareil réel de Nlox ; écoute casque/haut-parleur de la v2
  (audio identique à la v1, déjà mesuré, mais non ré-écouté).
- Synchronisation fine voix/captions à l'œil sur toute la durée (timings prouvés
  par corrélation croisée antérieure + cues ≤ durée, pas de visionnage intégral v2).
- Libellés exacts YouTube Studio au jour de l'upload.
