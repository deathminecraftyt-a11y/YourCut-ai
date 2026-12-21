# yourcut/export — livraison, interchange, publication approuvée

Vague 4, tâche 40. Source : `docs/audit-craft/etape10-export-publication.md`
§2-4 (les presets Craft et l'interchange natif y sont prouvés sur la CLI
FilmCraft ; ce paquet encode les règles YourCut par-dessus).

## Contenu

- `presets.py` — les **7 presets de livraison** de l'audit §2, catalogue
  fermé versionné : YouTube 1080p (16 Mbps, AAC 320, −14 LUFS, SRT
  sidecar), YouTube 4K (45 Mbps), Shorts (12 Mbps, zones sûres), TikTok
  (10 Mbps), Reels (8 Mbps), Master ProRes 422 HQ (PCM 24-bit/48 kHz,
  pas de normalisation), Aperçu rapide (scale 0.5). Règles encodées :
  fps de la séquence conservé (`fps_policy="sequence"`), rapport QA
  obligatoire, aucun filigrane.
- `interchange.py` — **OTIO JSON** (format principal : toutes pistes,
  gaps explicites, vitesse en `LinearTimeWarp`, effets en metadata,
  captions en markers), **EDL** CMX 3600 (une seule piste vidéo, reel
  synthétique AX signalé) et **FCPXML** 1.11 (storyline + clips
  connectés). Chaque export retourne un `InterchangeResult` avec le
  **rapport de pertes obligatoire** (`report`, entrées typées
  code/sévérité/message/clip/piste) et le SHA-256 du contenu : jamais
  d'export en silence.
- `publish.py` — **publication seulement approuvée** : `publish_preview`
  fige fichier exact (SHA-256 des octets) + titre/description/hashtags/
  plateforme/compte/visibilité/preset/révision et journalise l'aperçu ;
  `approve` journalise l'approbation humaine sur le hash exact ;
  `publish` revérifie hash approuvé, fichier inchangé octet pour octet,
  approbation au journal, expiration 1 h, usage unique et anti-doublon
  en cas de résultat inconnu, puis journalise `started` → `done`/`failed`
  dans le journal du noyau (append-only chaîné par hash).

## Sécurité / limites honnêtes

- **Aucune publication réelle dans ce paquet** : le connecteur plateforme
  (`publisher`) est injecté par l'appelant ; sans lui, refus typé
  `no_publisher`. Aucun compte n'est connecté ici.
- Le hash prouve l'identité du contenu, pas le consentement : c'est
  l'événement `publish.approved` au journal qui porte le consentement,
  et `approve()` ne doit être appelé que sur le geste de l'utilisateur.
- Non vérifié : ouverture OTIO/EDL/FCPXML dans Premiere/Resolve/Final
  Cut, round-trip import, encodage réel avec ces presets (moteur
  FilmCraft ou FFmpeg séparé, QA ffprobe/loudness à brancher), connecteur
  YouTube/TikTok réel. À prouver avant d'annoncer « compatible » ou
  « publiable » (audit §3 et §6).

## Tests

```bash
python3 -m unittest yourcut.export.tests.test_export -v
```
