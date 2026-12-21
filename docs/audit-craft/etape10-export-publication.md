# Étape 10, agent 3/3 — Export, interchange, publication approuvée

Préparé le 2026-12-21, skill `evidence-based-completion`.
**Aucun push, rien publié.** Les preuves ci-dessous viennent de l'exécution
réelle de la CLI officielle FilmCraft v0.21.1 déjà présente sur la machine
(`.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/filmcraft-cli`), sur son
projet démo intégré, sorties dans `/tmp/yourcut-etape10/`.

## 1. Ce qui existe déjà dans FilmCraft (prouvé)

### 45 presets d'export intégrés
Commande exécutée : `filmcraft-cli export --list-presets` → **45 presets**.
Ceux qui couvrent directement nos plateformes :

| Preset FilmCraft | Réglage |
|---|---|
| YouTube 1080p Full HD | H.264 1920×1080, VBR 1 passe, 16 Mbps |
| YouTube 2160p 4K Ultra HD | H.264 3840×2160, VBR 1 passe, 45 Mbps |
| YouTube Shorts 1080×1920 | H.264 9:16, VBR 1 passe, 12 Mbps, loudness −14 LUFS |
| TikTok 1080×1920 | H.264 9:16, VBR 1 passe, 10 Mbps, loudness −14 LUFS |
| Instagram Reels 1080×1920 | H.264 9:16, VBR 1 passe, 8 Mbps, loudness −14 LUFS |
| Social Vertical 1080×1920 | H.264 9:16, 12 Mbps |

Plus : Match Source adaptatif, Vimeo, ProRes 422/4444 (alpha), DNxHR,
H.264 High 10, APV, MXF OP1a/OP-Atom, séquences d'images
(PNG/TIFF/DPX/OpenEXR…), GIF, audio WAV/AIFF/AAC/MP3/FLAC.
Commandes associées prouvées par `commands export` :
`export.presets.list/get/save/delete/favorite/import/export`,
`export.queue.add/list/start/stop/cancel/retry/remove/move/clear`,
`export.quick`, `file.exportMedia` (réglages fins : codec, bitrate, CRF,
loudness LUFS, sous-titres incrustés ou sidecar SRT/VTT, alpha, plage).

### Export réel exécuté
```text
filmcraft-cli --demo export demo-tiktok.mp4 --preset 'TikTok 1080×1920' --start 0 --end 3
→ exported in 98.3s, fichier 3,7 Mo
ffprobe : h264 1080×1920, 24000/1001 fps, aac, durée 3,008 s
```
**Limite honnête mesurée** : 98 secondes de calcul CPU pour 3 secondes de
vidéo sur cette machine (pas d'encodage matériel Linux dans FilmCraft
0.21.1). L'export social complet d'un Shorts de 60 s serait donc très lent
en l'état. Conséquence pour YourCut : garder FFmpeg comme moteur
d'encodage rapide en rajout (processus séparé) pour les presets sociaux,
ou activer l'encodage matériel quand FilmCraft le livrera sous Linux.
À re-mesurer à chaque version.

### Interchange natif prouvé
Commande `file.exportInterchange` avec `format=edl|xml|fcpxml|otio|aaf|omf`,
plus `file.exportOtio`, `file.exportEdl`, `file.exportFcp7Xml`,
`file.exportFcpxml`, `file.exportAaf`, `file.exportOmf`, `file.exportAle`.
Exports réels du projet démo, tous en exit 0, avec **rapport de pertes**
inclus dans la réponse JSON (excellent pour notre QA) :

| Format | Taille | Rapport de pertes (extraits réels) |
|---|---|---|
| OTIO | 119 811 o | aucun (`"report": []`), schéma `Timeline.1`, temps rationnel |
| EDL | 2 317 o | « EDLs hold one video track; only V1 was exported (not V2) », médias synthétiques en reel AX |
| FCPXML | 2 379 o | transitions gardées sur V1 seulement, générateurs signalés |
| FCP7 XML | 51 403 o | générateurs écrits avec un id d'effet lisible seulement par FilmCraft |

Hashes SHA-256 des sorties de test consignés dans le journal de session.
Non testés ici : AAF, OMF, ALE, import OTIO/EDL/FCPXML (round-trip),
ouverture réelle dans Premiere/Resolve/Final Cut.

## 2. Presets YourCut à préparer (par-dessus les presets Craft)

Ne pas réinventer : créer des presets YourCut nommés Quantum, dérivés des
presets Craft via `export.presets.save`, avec QA obligatoire après export.

| Preset YourCut | Base | Réglages |
|---|---|---|
| `YourCut YouTube 1080p` | YouTube 1080p Full HD | 1920×1080, H.264 High, 16 Mbps, AAC 320, −14 LUFS, sous-titres sidecar SRT |
| `YourCut YouTube 4K` | YouTube 2160p 4K | 3840×2160, 45 Mbps, −14 LUFS |
| `YourCut Shorts` | YouTube Shorts 1080×1920 | 1080×1920, 12 Mbps, −14 LUFS, captions incrustées optionnelles, zones sûres vérifiées |
| `YourCut TikTok` | TikTok 1080×1920 | 1080×1920, 10 Mbps, −14 LUFS |
| `YourCut Reels` | Instagram Reels 1080×1920 | 1080×1920, 8 Mbps, −14 LUFS |
| `YourCut Master ProRes` | Apple ProRes 422 HQ | archive/remontage, PCM 24-bit 48 kHz |
| `YourCut Aperçu rapide` | Match Source Low / scale 0.5 | relecture IA et humaine avant export final |

Règles :
- Le fps de la séquence est conservé (jamais forcé sans le dire).
- Chaque export produit un rapport QA : ffprobe (codec, résolution, fps,
  durée, taille), loudness mesuré, images extraites début/milieu/fin,
  détection écran noir et silence, hash du fichier.
- Export = job en file (`export.queue.*`), annulable, journalisé, avec
  révision du projet et preset exacts dans le journal.
- Choix du moteur d'encodage : FilmCraft natif ou FFmpeg séparé selon
  vitesse mesurée, le preset reste identique côté utilisateur.

## 3. Interchange OpenTimelineIO / EDL / FCPXML

- **OTIO = format d'échange principal** : export natif prouvé sans pertes
  rapportées sur la démo. À ajouter : import OTIO et round-trip testé
  (export → import → diff timeline), adaptateurs EDL/FCP XML via la
  bibliothèque OpenTimelineIO (Apache-2.0) en rajout si l'import natif
  FilmCraft est insuffisant.
- **EDL** : compatibilité maximale mais une seule piste vidéo, pertes
  signalées dans le rapport — toujours montrer ce rapport à l'utilisateur
  et à l'IA, jamais exporter en silence.
- **FCPXML / FCP7 XML** : vers Final Cut et Premiere, pertes de
  transitions/générateurs signalées de la même façon.
- Outil MCP prévu : `yourcut.export_interchange` (déjà au plan) avec
  format, séquence, et retour obligatoire du rapport de pertes.
- Preuves à exiger avant d'annoncer « compatible » : round-trip OTIO,
  ouverture EDL/FCPXML dans au moins un logiciel cible réel ou un
  validateur, diff des clips/durées/marqueurs.

## 4. Publication : seulement approuvée

Règle non négociable, alignée sur le MCP Quantum : **rien n'est publié
sans l'approbation explicite de Nlox sur le contenu exact**.

Flux préparé :
1. L'IA prépare le montage, exporte en local, produit le rapport QA et
   des aperçus (images, durée, titre, description, hashtags proposés).
2. `yourcut.publish_preview` : l'utilisateur voit le fichier final exact,
   sa miniature, le titre et la description exacts, la plateforme et le
   compte visés, la visibilité (privé/non répertorié/public).
3. Approbation de l'utilisateur sur ce contenu exact → hash du plan.
4. `yourcut.publish` vérifie hash + révision + fichier inchangé, puis
   publie via le connecteur officiel de la plateforme (YouTube, TikTok…),
   jamais en contournant leurs règles.
5. Journal immuable : qui a approuvé, quoi, quand, lien de la vidéo
   publiée, possibilité de retirer/dé-publier proposée.
- Aucune publication automatique par défaut, aucun envoi en arrière-plan,
  aucun compte connecté sans le geste de l'utilisateur.
- Les vidéos exportées restent propres : aucun filigrane ni mention
  imposée (décision licence YourCut).

## 5. Roadmap après les 10 étapes

- **Étape 11 — Fork réel** : code Craft importé dans le monorepo YourCut,
  notices Apache, style Quantum bleu royal translucide appliqué, build
  Linux/Windows/macOS + web, CI.
- **Étape 12 — MVP IA** : noyau JSON + journal, outils `yourcut.*` dans le
  MCP Quantum, Shorts montée de bout en bout par l'IA et vérifiée.
- **Étape 13 — Rajouts moteurs** : FFmpeg encodage rapide, Whisper,
  voix, Blender/Natron/OBS/Ardour en processus séparés.
- **Étape 14 — Export/publication** : presets YourCut, QA automatique,
  interchange round-trip prouvé, publication approuvée YouTube d'abord.
- **Étape 15 — Interface humaine complète** : tablette/téléphone,
  fonds personnalisables, aperçus live, collaboration et versions.
- **Étape 16 — Distribution** : installeurs signés, mises à jour,
  notices de licences complètes, réévaluation du nom avant les stores.

## 6. Non vérifié (à ne pas prétendre)

- Import OTIO/EDL/FCPXML et round-trip ; ouverture dans Premiere/Resolve/FCP.
- AAF/OMF/ALE non exécutés ici.
- Export long (Shorts 60 s complet) et encodage matériel Linux.
- Publication YouTube/TikTok : aucun connecteur branché, aucun test fait,
  et rien ne doit être publié sans approbation de Nlox.
- Qualité visuelle de l'export TikTok de test non jugée image par image
  (seuls ffprobe et la durée sont prouvés).
