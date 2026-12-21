# Contrat détection de visages anonymes IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/face_detect_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun modèle
réel, aucun média lu.

Contexte catalogue 1320 : ligne 624 « Détection des visages »
(`yourcut.ai_detect_faces`, classée `moteur_separe` : moteur libre
type MediaPipe/OpenCV en sidecar, boîtes seulement, consentement).
Ce prototype définit le **contrat IA** au-dessus du futur moteur :
boîtes anonymes bornées, aucune identification, consentement,
aperçu obligatoire, refus fail-closed. Distinct de
`face_privacy_sim` (régions de floutage déclarées) : ici on borne la
**sortie d'un détecteur**, pas l'effet de floutage.

## Aucune identification, par construction

- Sortie = `{frame, anonymous_index, box, confidence}` seulement.
  L'indice anonyme repart à zéro à chaque frame, ordre spatial
  stable : il ne désigne **pas** une même personne d'une frame à
  l'autre (`cross_frame_linking: false`, aucun suivi d'identité).
- Toute clé d'identification/biométrie où qu'elle apparaisse dans la
  demande (`name`, `person_id`, `face_id`, `track_id`, `embedding(s)`,
  `landmarks`, `age`, `gender`, `emotion`, `ethnicity`, `race`,
  `biometric`, `descriptor`, `template`…) → refus explicite
  `identification_forbidden`, scanné récursivement (profondeur ≤ 32)
  avant toute autre validation, à l'aperçu comme à l'application.
- Consentement obligatoire et étroit : `granted` strictement `true`,
  finalité dans l'ensemble fermé `privacy_blur` / `reframe` /
  `tracking` / `qc_framing` (une finalité `recognition`/`identify`/…
  → `identification_forbidden`), `scope: "boxes_only"`,
  `identification_allowed: false` strict, `retention: "none"`.
- `candidates_origin` doit valoir `"simulated"` : les candidats sont
  fournis par l'appelant comme la sortie brute simulée d'un futur
  moteur séparé ; toute origine modèle (`mediapipe`…) →
  `model_not_allowed`. Aucun champ modèle n'existe dans le schéma.

## Flux obligatoire en deux temps

Une instance `FaceDetectContract` tient un registre d'aperçus en
mémoire (protégé par verrou, ≤ 64 en attente, aucune éviction
silencieuse : au-delà, refus `preview_store_full`).

1. **`create_preview(request)`** — valide tout (schéma fermé
   `yourcut.face-detect/1`, clés inconnues/manquantes = refus),
   filtre et déduplique les candidats simulés, enregistre l'aperçu
   et renvoie boîtes anonymes retenues, statistiques, avertissements,
   `simulated: true`, `detection_executed: false`,
   `identification_performed: false`. Réponse mesurée **31 047
   octets** au plafond (512 candidats, 256 boîtes retenues ; testée
   < 65 536).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source + paramètres +
   consentement **identiques** à l'aperçu. Aperçu à **usage unique** :
   dès la revue déclarée, toute tentative le consomme, réussie ou
   refusée (dérive, demande malformée, gate). Seul
   `preview_not_reviewed` refuse sans consommer. Aperçu d'une autre
   instance, inconnu ou déjà consommé → `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_detection`,
`detection_executed: false`, `embeddings_stored: false`,
`requires_human_approval: true`, `requires_separate_engine: true`,
étapes approbation → moteur séparé boîtes seulement → QA capture
avec boîtes). L'aperçu prouve que l'étape d'aperçu a eu lieu dans
cette instance ; ce n'est ni une approbation humaine ni un jeton de
sécurité (`preview_reviewed` est une assertion de l'appelant), et le
consentement est déclaré par l'appelant, pas vérifié auprès des
personnes filmées.

## Paramètres et boîtes bornés (aucun défaut)

Source : `asset_id` borné (aucun chemin/URL), plage de frames
entière bornée (span ≤ 1 000 000). Bornes jugées après
normalisation à 1e-6 ; NaN/±Inf (`nan_or_inf`), booléens et chaînes
refusés partout ; chaque refus est une `FaceDetectContractError`
avec `code` stable.

| Paramètre | Borne | Raison |
|---|---|---|
| `min_confidence` | [0,50 ; 0,99] | sous 0,50, faux positifs dominants |
| `max_faces_per_frame` | entier [1 ; 32] | dépassement = refus `too_many_faces`, jamais de troncature |
| `min_box_size` | [0,01 ; 0,25] (w et h) | micro-boîtes = bruit de détection |
| `iou_threshold` | [0,30 ; 0,90] | déduplication NMS par frame |

Candidats : ≤ 512 par demande (`too_many_candidates`), ≤ 256 boîtes
retenues au total (`too_many_faces_total`). Chaque candidat =
`{frame, box{x,y,width,height}, confidence}` en coordonnées
normalisées : frame dans la plage déclarée, confiance [0, 1], boîte
entièrement dans [0, 1]² — débordement = `box_out_of_bounds`,
**aucun clipping silencieux**.

Filtrage compté, jamais silencieux : confiance sous le seuil
(`filtered_low_confidence`), boîte trop petite
(`filtered_too_small`), doublon NMS (`suppressed_duplicates` :
IoU strictement supérieur au seuil avec une boîte déjà retenue de la
**même frame**, ordre déterministe confiance décroissante puis
coordonnées ; IoU exactement au seuil = conservée). Avertissements
bornés : aucun visage, filtres/doublons présents, frame au plafond,
boîte couvrant > 50 % de la frame.

**Gates d'application** : aperçu sans visage retenu →
`apply_no_faces` ; une boîte couvrant > 80 % de la frame (aire
**brute**, pas arrondie) → `apply_box_covers_frame` (faux positif
probable). Aucun contournement/override dans le contrat.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.face_detect_sim.test_contract
# Ran 22 tests in 0.023s — OK
```

22 tests : flux aperçu → plan (boîtes anonymes, indices par frame,
aucune détection/identification), filtres + NMS comptés (doublon
IoU, sous-seuil, trop petit), IoU exactement au seuil et valeurs
exactement aux seuils conservées, aucun doublon inter-frame,
déterminisme, payload borné au plafond (31 047 octets mesurés),
clés d'identité refusées partout (8 variantes + dans le
consentement), consentement/finalité d'identification refusés
(7 variantes), origine modèle refusée, boîtes hors frame sans
clipping, candidats invalides (frame hors plage, confiance > 1,
booléen, NaN/Inf, clé inconnue, > 512), trop de visages refusé sans
troncature (par frame et au total), imbrication profonde refusée,
schéma fermé/bornes/source, aperçu obligatoire (sans aperçu, autre
instance, non revu sans consommation, rejeu, dérive
params/source/consentement avec consommation), aperçu échoué non
enregistré, registre plein, gates (aucun visage, boîte couvrant la
frame y compris aire brute 0,8000002 arrondie à 0,8), copie
défensive contre mutation de l'appelant.

Passe critique appliquée avant livraison : gate d'aire jugé sur
valeur arrondie → aire brute conservée dans l'enregistrement +
test ; scan d'identité récursif sans limite → profondeur ≤ 32 +
test ; test payload initial heurtait le plafond de 256 boîtes
(comportement voulu, prouvé par l'échec) → reconstruit au plafond
exact et ajout du refus `too_many_faces_total` testé ; nom de test
IoU « égal au seuil » sans cas d'égalité réel → cas IoU = 0,5
exact ajouté.

## Non vérifié / hors périmètre (explicite)

- **Aucun modèle réel** : ni MediaPipe, ni OpenCV, ni aucun poids ;
  licence, précision, biais et performance d'un détecteur libre
  restent à choisir/prouver en processus séparé (ligne 624). Les
  candidats simulés ne prouvent rien sur de vrais visages.
- Aucun média lu, aucune frame décodée, aucun rendu d'overlay, aucun
  branchement Craft/FFmpeg/MCP, aucun code produit n'importe ce
  package (vérifié par grep le 2026-12-21).
- Consentement déclaré par l'appelant : aucune preuve que les
  personnes filmées ont consenti, aucune gestion de droits à
  l'image/RGPD au-delà du refus d'identification et de rétention.
- Pas de suivi temporel : relier des boîtes entre frames (même
  anonymement) est hors contrat ; `tracking` comme finalité ne
  crée aucune liaison ici.
- Seuils (confiance ≥ 0,50, aire > 80 %, plafonds 32/256/512) :
  choix de contrat non calibrés sur données réelles.
