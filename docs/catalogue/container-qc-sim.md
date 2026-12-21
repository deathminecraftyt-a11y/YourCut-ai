# Contrat QC conteneur/codecs d'un export — prototype pur (déclaratif, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/container_qc_sim/`
(code + tests) et ce document. Aucun commit, aucun code existant
modifié, aucun outil MCP exposé (le MCP reste la toute dernière
étape), aucun statut de matrice promu.

Contexte : QC **déclaratif** de cohérence d'un export **déjà décrit
par l'hôte** : conteneur, pistes, codecs, durée, débits moyens,
dimensions, fps, taille déclarée. Distinct du routage/batch d'export,
du manifeste de provenance, des métadonnées de publication et de
l'archive projet. Aucun fichier n'est lu, aucun média n'est sondé,
rien n'est réencodé ni publié : les valeurs sont des déclarations
validées, pas des mesures — `measurement_status:
"declared_unverified"` dans chaque rapport.

## Entrées : deux objets fermés

- **Export décrit** `yourcut.container-qc-host/1` : `export_id`
  opaque (`[A-Za-z0-9_-]{1,64}`, jamais un chemin), `container` fermé
  (`mp4`, `mov`, `mkv`, `webm`, `m4a`, `mp3`, `wav`),
  `duration_seconds` exacte, `file_size_bytes` entier,
  `average_total_bitrate_bps` entier (débit **moyen** total, surcoût
  conteneur inclus), `tracks` (1 à 16 ; vidéo ≤ 4, audio ≤ 8,
  sous-titres ≤ 8 ; au moins une piste vidéo ou audio).
  Chaque piste : `track_id` opaque unique, `kind` fermé (`video`,
  `audio`, `subtitle`), `codec` fermé par type (vidéo : `h264`,
  `h265`, `vp8`, `vp9`, `av1`, `prores`, `mjpeg`, `mpeg4` ; audio :
  `aac`, `mp3`, `opus`, `vorbis`, `flac`, `pcm`, `ac3`, `alac` ;
  sous-titres : `mov_text`, `webvtt`, `srt`, `ass`),
  `duration_seconds` exacte, `average_bitrate_bps` entier borné par
  type, plus — selon le type, et seulement selon le type —
  `width`/`height`/`fps` (vidéo) ou `sample_rate_hz` (ensemble
  fermé 8000…192000) / `channels` 1–8 (audio). Une clé d'un autre
  type est une clé inconnue.
- **Demande IA** `yourcut.container-qc-request/1` : **exactement un**
  de `profile` (profil fermé, ci-dessous) ou `requirements`
  (exigences exactes : `container`, `expected_tracks` signature par
  signature — mêmes champs fermés que les pistes, sans identifiant,
  durée ni débit —, `min_total_bitrate_bps`,
  `max_total_bitrate_bps`) ; plus `expected_duration_seconds`
  exacte, `duration_tolerance_seconds` exacte dans [0, 60] et
  strictement inférieure à la durée attendue,
  `max_size_deviation_ratio` exact dans [0, 1/2],
  `correction_policy` fermée (`none`, `propose_review_only`,
  `propose_reencode_plan_only`), `claimed_verdict` optionnel
  (présent mais `null` = refus).
- Durées, fps et tolérances sont des **rationnels exacts**
  `{"num": int, "den": int}` : `30000/1001` ne devient jamais
  `29.97`, et un fps de `30000/1001` n'est **pas** conforme à un
  profil 30/1. Floats (donc NaN/Inf), booléens déguisés en entiers,
  chaînes-numériques et `den <= 0` refusés ; aucun float en sortie
  (testé récursivement). Bornes dures : durées ≤ 24 h, fps ≤ 240,
  dimensions 16…16384, taille ≤ 10¹⁵ octets, dénominateur ≤ 10⁹.

## Profils fermés et matrice conteneur/codecs — à revalider

Profils : `web_1080p30_mp4_h264_aac`, `web_720p30_webm_vp9_opus`,
`vertical_1080x1920_30_mp4_h264_aac`,
`archive_1080p25_mkv_h265_flac`, `master_1080p25_mov_prores_pcm`,
`podcast_mp3_44100_stereo`, `audio_m4a_aac_48000_stereo`,
`audio_wav_pcm_48000_stereo`. Chacun fixe conteneur, pistes
attendues exactes (codec, dimensions, fps, échantillonnage, canaux)
et bornes de débit total. `list_profiles()` / `get_profile(nom)`
(copie profonde) les exposent en lecture.

La matrice de compatibilité conteneur/codecs (ex. `webm` : vidéo
`vp8`/`vp9`/`av1`, audio `opus`/`vorbis`, sous-titres `webvtt` ;
`mp3` : audio `mp3` seul) et les profils sont des **choix de contrat
simplifiés, à revalider** contre les spécifications des conteneurs
et les exigences réelles des plateformes avant tout branchement.
Ils ne revendiquent aucune conformité normative : un couple réel
possible mais absent de la matrice sera signalé incompatible, et
c'est un choix assumé du prototype, pas une vérité de format.

## Deux niveaux : refus nommés vs constats QC

**Refus** (`ContainerQcError`, code machine stable, aucun rapport) :
schémas/clés inconnues ou manquantes à toute profondeur, ensembles
fermés violés (aucune normalisation : `MP4`, `H264` refusés),
`track_id` dupliqué, comptes de pistes hors bornes, piste
sous-titres seule, champs de chemin/secret/commande/action
automatique refusés nommément à toute profondeur (`path`, `url`,
`api_key`, `ffmpeg_args`, `auto_reencode`, `publish`…), politiques
automatiques (`auto_reencode`, `reencode`, `publish`…), profil et
exigences à la fois ou ni l'un ni l'autre, exigences impossibles
(couple conteneur/codec hors matrice **demandé** :
`requirements_incompatible`), bornes de débit inversées, et
**incohérences dures** durée/débit/taille :

- débit total moyen déclaré inférieur à la somme des pistes ;
- surcoût conteneur `(total − somme) / somme` > 50 % ;
- taille déclarée écartée de plus de 50 % de la taille estimée
  `débit_total_moyen × durée_conteneur / 8` ;
- piste dépassant la durée du conteneur de plus de 2 s.

Ces seuils sont des choix de contrat à revalider ; aux bornes
exactes (50 %, +2 s), c'est un constat, pas un refus (testé).

**Constats** (rapport, verdict calculé) : incompatibilité
conteneur/codec **déclarée**, conteneur différent de la cible,
pistes manquantes/inattendues par multi-ensemble de signatures
(deux pistes audio identiques à identifiants distincts sont
légitimes et comptées), durée du conteneur ou d'une piste hors
tolérance, débit total hors bornes de la cible, écart de taille
hors tolérance demandée. Un export non conforme produit un rapport :
c'est le travail du QC, pas une erreur d'entrée.

## Calculs exacts et verdict

- Taille estimée rationnelle `débit_total_moyen × durée / 8`
  (peut être fractionnaire, ex. `2730667/8`), écart signé en octets
  et en ratio, surcoût conteneur en bps et en ratio, part de chaque
  piste dans la somme des débits, écarts de durée par piste (vs
  conteneur et vs attendu).
- Écarts « primaires » dimensions/fps/échantillonnage/canaux quand
  il y a exactement une piste déclarée et une attendue du type ;
  sinon `null` documenté (appariement arbitraire refusé), la
  comparaison reste par signatures.
- Verdicts calculés, suffixe `_declared`, jamais « safe » :
  `conforming_declared` (aucun constat, bornes incluses),
  `nonconforming_declared`, `incompatible_declared` (prioritaire).
  Un `claimed_verdict` plus optimiste que le verdict calculé est
  refusé (`claimed_verdict_not_supported`), y compris revendiquer
  `nonconforming_declared` quand le calcul dit incompatible.
- Avertissements bornés, sans effet sur le verdict : dimensions
  vidéo impaires, surcoût conteneur > 5 %, écart de taille au-delà
  de la moitié de la tolérance, écart de durée non nul dans la
  tolérance.
- Constats, avertissements, pistes et signatures émis bornés
  (16/4/8/8) avec totaux et drapeaux de troncature ; les constats
  sont des codes uniques, les listes de signatures comptent les
  occurrences.

## Sortie : proposition de revue seulement

`applied: False`, `auto_reencode: False`, `auto_correction: False`,
`published: False` dans chaque rapport. Selon la politique fermée,
le candidat est `null` (conforme ou `none`), `review_only`, ou
`reencode_plan_candidate` — un candidat de plan à revoir, avec
actions de revue bornées déduites des constats
(`review_container`, `review_codec_compatibility`,
`review_track_set`, `review_duration`, `review_bitrate`,
`review_file_size`) et `requires: ["exact_plan", "preview",
"human_approval"]`. Rien n'est jamais appliqué ici ; un réencodage
futur exigerait plan exact, aperçu et approbation humaine, hors de
ce prototype. Fonction pure : entrées non mutées, idempotente,
`report_id` déterministe sur le contenu normalisé (réordonner les
pistes ne le change pas ; changer le fps, si).

## Limites et non-vérifiés

- **Profils et matrice à revalider** contre spécifications et
  plateformes réelles ; seuils d'incohérence dure (50 %, +2 s) et
  bornes de débit par type également.
- Aucun fichier lu ni sondé : si l'hôte décrit faux, le rapport est
  faux avec lui (`declared_unverified`). La sémantique « débit
  moyen » doit être garantie par l'hôte ; un débit de crête décrit
  comme moyen fausserait l'écart de taille.
- Pas de langue de piste, pas de disposition (défaut/forcée), pas
  de profil/niveau de codec (ex. H.264 High@4.1), pas d'espace
  colorimétrique/HDR, pas de timecode, pas de chapitres : hors
  périmètre de cette zone.
- Les clés JSON dupliquées dans un texte source ne sont pas
  détectables une fois l'objet construit en `dict`.
- Aucun branchement moteur, aucun MCP, aucun statut de matrice
  promu : prototype de contrat seulement.

## Preuves

Depuis `~/workspace/YourCut-ai` :

- `python3 -m unittest yourcut.catalogue.container_qc_sim.test_contract`
  — 33 tests (chemins conformes profil + exigences, chaque profil
  fermé atteint et conforme, constats, bornes incluses, refus
  nommés, incohérences dures, troncatures, pureté/idempotence,
  corrections critic-loop testées).
- `python3 -m py_compile` sur les 4 fichiers Python.
- `python3 -m yourcut.catalogue.container_qc_sim` — démo JSON
  déterministe, export fictif conforme (8 250 000 bps × 60 s / 8 =
  61 875 000 octets).
