# Contrat détection de blocs de texte IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/text_detect_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun modèle
réel, aucun média lu.

Contexte catalogue 1320 : aucune ligne « détection de texte »
n'existe telle quelle ; la ligne 624 (détection des visages) note
« Visages/texte hors boîtes fournies : aucune détection
automatique », et la ligne 1239 (détection des textes illisibles,
`yourcut.qc_text_legibility`) attend des boîtes d'un OCR libre en
moteur séparé. Ce prototype définit le **contrat IA** au-dessus
d'un futur moteur séparé : localiser des **blocs de texte bornés**
à l'image. Distinct de `ocr_sim` (transcription, autre zone), de
`face_detect_sim` (visages anonymes) et du QC lisibilité (ligne
1239, qui consommerait ces boîtes) : ici on borne la **sortie d'un
détecteur de régions**, sans jamais lire le texte.

## Localiser n'est pas lire, par construction

- Sortie = `{frame, block_index, kind, box, angle_deg, confidence}`
  seulement. `kind` est une classification grossière fermée
  (`subtitle`, `title`, `sign`, `document`, `screen`, `watermark`,
  `other`), jamais le contenu. L'indice repart à zéro à chaque
  frame, en ordre de lecture approximatif (y puis x) : il ne lie
  aucun bloc d'une frame à l'autre (`cross_frame_linking: false`).
- Toute clé de contenu/transcription où qu'elle apparaisse dans la
  demande (`text`, `content`, `transcription`, `ocr_text`,
  `recognized_text`, `words`, `characters`, `language`,
  `translation`, `plate`, `document_number`…, casse insensible) →
  refus explicite `transcription_forbidden`, scanné récursivement
  (profondeur ≤ 32) avant toute autre validation, à l'aperçu comme
  à l'application. Documents, plaques et écrans filmés ne fuient
  pas par ce contrat.
- Consentement obligatoire et étroit : `granted` strictement
  `true`, finalité dans l'ensemble fermé `privacy_blur` /
  `qc_legibility` / `subtitle_qc` / `reframe_avoid` / `ocr_prepare`
  (une finalité `transcribe`/`ocr`/`read_text`/`translation` →
  `transcription_forbidden`), `scope: "boxes_only"`,
  `transcription_allowed: false` strict, `retention: "none"`.
  `ocr_prepare` prépare seulement les boîtes ; un OCR ultérieur
  exigera son propre consentement, hors de ce contrat.
- `candidates_origin` doit valoir `"simulated"` : les candidats
  sont fournis par l'appelant comme la sortie brute simulée d'un
  futur moteur séparé ; toute origine modèle (`easyocr`,
  `paddleocr`, `tesseract`…) → `model_not_allowed`. Aucun champ
  modèle n'existe dans le schéma.

## Flux obligatoire en deux temps

Une instance `TextDetectContract` tient un registre d'aperçus en
mémoire (protégé par verrou, ≤ 64 en attente, aucune éviction
silencieuse : au-delà, refus `preview_store_full`).

1. **`create_preview(request)`** — valide tout (schéma fermé
   `yourcut.text-detect/1`, clés inconnues/manquantes = refus),
   filtre et déduplique les candidats simulés, enregistre l'aperçu
   et renvoie blocs retenus, statistiques, avertissements,
   `simulated: true`, `detection_executed: false`,
   `transcription_performed: false`, `text_content_stored: false`.
   Réponse mesurée **77 210 octets** au plafond (512 blocs
   retenus ; testée < 131 072).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source + paramètres +
   consentement **identiques** à l'aperçu (formes normalisées :
   réordonner `include_kinds` n'est pas une dérive). Aperçu à
   **usage unique** : dès la revue déclarée, toute tentative le
   consomme, réussie ou refusée (dérive, demande malformée, gate).
   Seul `preview_not_reviewed` refuse sans consommer. Aperçu d'une
   autre instance, inconnu ou déjà consommé → `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_detection`,
`detection_executed: false`, `transcription_performed: false`,
`requires_human_approval: true`, `requires_separate_engine: true`,
étapes approbation → moteur séparé boîtes seulement → QA capture
avec overlay de blocs). L'aperçu prouve que l'étape d'aperçu a eu
lieu dans cette instance ; ce n'est ni une approbation humaine ni
un jeton de sécurité (`preview_reviewed` est une assertion de
l'appelant), et le consentement est déclaré par l'appelant, pas
vérifié auprès des personnes filmées.

## Paramètres et blocs bornés (aucun défaut)

Source : `asset_id` borné (aucun chemin/URL), plage de frames
entière bornée (span ≤ 1 000 000). Bornes jugées après
normalisation à 1e-6 ; NaN/±Inf (`nan_or_inf`), booléens, chaînes
et entiers débordants refusés partout ; chaque refus est une
`TextDetectContractError` avec `code` stable.

| Paramètre | Borne | Raison |
|---|---|---|
| `min_confidence` | [0,50 ; 0,99] | sous 0,50, faux positifs dominants |
| `max_blocks_per_frame` | entier [1 ; 64] | dépassement = refus `too_many_blocks`, jamais de troncature |
| `min_box_width` | [0,005 ; 0,25] | ligne de texte large et basse : largeur et hauteur séparées |
| `min_box_height` | [0,005 ; 0,25] | idem, panneau vertical inverse |
| `iou_threshold` | [0,30 ; 0,90] | déduplication NMS par frame |
| `include_kinds` | sous-ensemble non vide, sans doublon, des 7 types | ne retenir que les régions utiles à la finalité |

Candidats : ≤ 1 024 par demande (`too_many_candidates`), ≤ 512
blocs retenus au total (`too_many_blocks_total`). Chaque candidat
= `{frame, box{x,y,width,height}, kind, angle_deg, confidence}` en
coordonnées normalisées : frame dans la plage déclarée, confiance
[0, 1], angle [-90, 90] degrés, boîte entièrement dans [0, 1]² —
débordement = `box_out_of_bounds`, **aucun clipping silencieux**.

Filtrage compté, jamais silencieux, ordre fixe type → confiance →
taille (un candidat écarté n'est compté qu'une fois) :
`filtered_kind_excluded`, `filtered_low_confidence`,
`filtered_too_small`, `suppressed_duplicates` (IoU normalisé à
1e-6 strictement supérieur au seuil avec un bloc déjà retenu de la
**même frame**, tous types confondus — la même région classée
`title` et `subtitle` reste un doublon ; ordre déterministe
confiance décroissante puis coordonnées/type/angle ; IoU exactement
au seuil = conservé). Avertissements bornés : aucun bloc, filtres/
doublons présents, frame au plafond, bloc couvrant > 50 % de la
frame, blocs inclinés (> 5°).

**Gates d'application** : aperçu sans bloc retenu →
`apply_no_blocks` ; un bloc couvrant > 90 % de la frame (aire
**brute**, pas arrondie) → `apply_box_covers_frame` (faux positif
probable). Aucun contournement/override dans le contrat.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.text_detect_sim.test_contract
# Ran 21 tests in 0.091s — OK
```

21 tests : flux aperçu → plan (blocs seulement, ordre de lecture,
indices par frame, aucune détection/transcription), filtres + NMS
comptés (type exclu, sous-seuil, trop étroit/bas, doublon IoU),
valeurs exactement aux seuils et IoU exactement au seuil
conservés, doublon inter-types supprimé mais pas inter-frame,
déterminisme indépendant de l'ordre d'entrée, payload borné au
plafond (77 210 octets mesurés), avertissements grand bloc/incliné,
clés de contenu refusées partout (8 variantes + casse + dans le
consentement), consentement/finalités de transcription refusés
(11 variantes), origine modèle refusée (5 variantes), boîtes hors
frame sans clipping, candidats invalides (frame hors plage,
confiance > 1, booléen, NaN/Inf, entier débordant, angle hors
borne, type fermé, clé inconnue/manquante), trop de candidats/
blocs refusés sans troncature (par frame et au total), imbrication
profonde refusée, schéma fermé/bornes/source (18 variantes),
aperçu obligatoire (sans aperçu, autre instance, non revu sans
consommation, rejeu), dérive params/source/consentement avec
consommation et non-dérive par réordonnancement de
`include_kinds`, demande d'application malformée consommant
l'aperçu, aperçu échoué non enregistré, registre plein, gates
(aucun bloc, bloc couvrant la frame y compris aire brute
0,9000002 arrondie à 0,9), copie défensive contre mutation de
l'appelant.

Passe critique appliquée avant livraison : le test IoU « exactement
au seuil » a d'abord échoué — IoU mathématique 0,5 = 0,5000000000000001
en flottant, devenu doublon par accident binaire → IoU normalisé à
1e-6 dans le contrat (cohérent avec les coordonnées) et test vert ;
revue des entrées hostiles : entier débordant `10**400` (refusé par
`_finite_number`, test ajouté), clés non-chaînes, types non
hachables dans `kind`/`include_kinds`, course de consommation
d'aperçu entre appels concurrents (pop sous verrou, second appel
`preview_required`).

## Non vérifié / hors périmètre (explicite)

- **Aucun modèle réel** : ni EasyOCR, ni PaddleOCR, ni Tesseract,
  ni aucun poids ; licence, précision (petits textes, inclinés,
  manuscrits, alphabets non latins), biais et performance d'un
  détecteur libre restent à choisir/prouver en processus séparé.
  Les candidats simulés ne prouvent rien sur de vrais textes.
- Aucune transcription, aucune mesure de lisibilité (contraste,
  taille de police) : la ligne 1239 et `ocr_sim` restent des zones
  distinctes qui consommeraient ces boîtes sous leur propre
  consentement.
- Aucun média lu, aucune frame décodée, aucun rendu d'overlay,
  aucun branchement Craft/FFmpeg/MCP, aucun code produit n'importe
  ce package (vérifié par grep le 2026-12-21 : aucune référence
  hors de la zone).
- Consentement déclaré par l'appelant : aucune preuve que les
  personnes filmées ou les détenteurs des documents ont consenti,
  aucune gestion de droits/RGPD au-delà du refus de transcription
  et de rétention.
- Pas de suivi temporel : relier des blocs entre frames (même
  anonymement) est hors contrat ; un sous-titre persistant produit
  un bloc par frame échantillonnée.
- Seuils (confiance ≥ 0,50, aire > 90 %, plafonds 64/512/1 024,
  angle ±90°) : choix de contrat non calibrés sur données réelles.
