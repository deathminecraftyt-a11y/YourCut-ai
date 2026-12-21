# Contrat détection d'objets IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/object_detect_sim/`
(code + tests) et ce document. Aucun commit/push, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun modèle
réel, aucun média lu.

Contexte catalogue 1320 : ligne 627 « Détection des objets »
(`yourcut.ai_objects_detect`, classée `moteur_separe` : aucun détecteur
existant, moteur local + licence des poids à choisir en sidecar typé).
Ce prototype définit le **contrat IA** au-dessus du futur moteur :
boîtes bornées, classes fermées, aperçu obligatoire, refus fail-closed.
Distinct de `face_detect_sim` (ligne 624, boîtes anonymes de visages) :
ici la sortie porte une **classe d'objet fermée**, et la déduplication
NMS se fait par frame **et par classe**.

## Classes fermées, aucune identification

- `CLASSES` (10, aucun label libre, casse stricte) : `person`,
  `vehicle`, `bicycle`, `animal`, `furniture`, `food`, `electronics`,
  `luggage`, `plant`, `sports_equipment`. Un label hors ensemble
  (`spaceship`, `Vehicle`, `""`) → refus `class_unknown`, jamais filtré
  en silence. `person` est une classe générique sans identité, pas une
  reconnaissance.
- `params.allowed_classes` : sous-ensemble **non vide, sans doublon**
  des classes fermées, normalisé dans l'ordre de `CLASSES` (l'ordre
  fourni ne crée pas de dérive d'aperçu). Un candidat d'une classe
  connue mais non autorisée est filtré avec compteur explicite
  `filtered_class_not_allowed` + avertissement.
- Sortie = `{frame, local_index, label, box, confidence}` seulement.
  L'indice local repart à zéro à chaque frame, ordre spatial stable :
  il ne désigne **pas** un même objet d'une frame à l'autre
  (`cross_frame_linking: false`, aucun suivi).
- Toute clé d'identification (`name`, `person_id`, `face_id`,
  `track_id`, `object_id`, `embedding(s)`, `landmarks`, `age`,
  `gender`, `emotion`, `ethnicity`, `race`, `biometric`, `descriptor`,
  `template`, `license_plate`, `plate_number`, `brand`, `model_name`…)
  où qu'elle apparaisse → refus `identification_forbidden`, scanné
  récursivement (profondeur ≤ 32) avant toute autre validation, à
  l'aperçu comme à l'application.
- Toute clé de modèle (`model`, `model_path`, `model_url`, `weights`,
  `checkpoint`, `onnx`, `engine_path`, `api_key`, `endpoint`, `url`,
  `path`, `file_path`) → refus `model_not_allowed`.
  `candidates_origin` doit valoir `"simulated"` : les candidats sont
  fournis par l'appelant comme la sortie brute simulée d'un futur
  moteur séparé ; toute autre origine → `model_not_allowed`.
- Autorisation obligatoire et étroite : `granted` strictement `true`
  (`1` refusé), finalité dans l'ensemble fermé `search_index` /
  `reframe` / `privacy_review` / `qc_framing` / `broll_selection`
  (une finalité `surveillance`/`identify`/`tracking_person`/… →
  `identification_forbidden`), `scope: "boxes_and_classes_only"`,
  `identification_allowed: false` strict (`0` refusé),
  `retention: "none"`. L'autorisation est déclarée par l'appelant, pas
  vérifiée auprès des ayants droit.

## Flux obligatoire en deux temps

Une instance `ObjectDetectContract` tient un registre d'aperçus en
mémoire (protégé par verrou, ≤ 64 en attente, aucune éviction
silencieuse : au-delà, refus `preview_store_full`).

1. **`create_preview(request)`** — valide tout (schéma fermé
   `yourcut.object-detect/1`, clés inconnues/manquantes = refus),
   filtre et déduplique les candidats simulés, enregistre l'aperçu et
   renvoie boîtes retenues, statistiques (dont `kept_by_class`),
   avertissements, `simulated: true`, `detection_executed: false`,
   `identification_performed: false`. Réponse mesurée **34 407 octets**
   à 256 boîtes retenues (testée < 65 536).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source + paramètres +
   autorisation **identiques** à l'aperçu. Aperçu à **usage unique** :
   dès la revue déclarée, toute tentative le consomme, réussie ou
   refusée (dérive, demande malformée, gate). Seul
   `preview_not_reviewed` refuse sans consommer. Aperçu d'une autre
   instance, inconnu ou déjà consommé → `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_detection`,
`detection_executed: false`, `embeddings_stored: false`,
`requires_human_approval: true`, `requires_separate_engine: true`,
étapes approbation → moteur séparé boîtes+classes seulement → QA
capture avec boîtes). L'aperçu prouve que l'étape d'aperçu a eu lieu
dans cette instance ; ce n'est ni une approbation humaine ni un jeton
de sécurité (`preview_reviewed` est une assertion de l'appelant).

## Paramètres et boîtes bornés (aucun défaut)

Source : `asset_id` borné (aucun chemin/URL, `fullmatch` : un `\n`
final est refusé), plage de frames entière bornée (span ≤ 1 000 000,
frames ≤ 10 000 000). Bornes jugées après normalisation à 1e-6 ;
NaN/±Inf (`nan_or_inf`), booléens et chaînes refusés partout ; chaque
refus est une `ObjectDetectContractError` avec `code` stable.

| Paramètre | Borne | Raison |
|---|---|---|
| `min_confidence` | [0,50 ; 0,99] | seuil bas = faux positifs |
| `max_objects_per_frame` | [1 ; 64] | plafond par frame, refus au-delà |
| `min_box_size` | [0,005 ; 0,25] | fraction de frame, largeur **et** hauteur |
| `iou_threshold` | [0,30 ; 0,90] | NMS par frame + classe |
| `allowed_classes` | sous-ensemble non vide de `CLASSES` | classes fermées |

Boîtes normalisées [0, 1] : `x, y ∈ [0, 1]`, `width, height ∈ ]0, 1]`,
`x+width ≤ 1`, `y+height ≤ 1` — débordement → `box_out_of_bounds`,
**aucun clipping silencieux** (le bord exact `x+width = 1` est accepté).
Candidats ≤ 512 par demande, boîtes retenues ≤ 256 au total : au-delà,
refus (`too_many_candidates` / `too_many_objects` /
`too_many_objects_total`), **aucune troncature silencieuse**. Confiance
candidate ∈ [0, 1], frame dans la plage déclarée.

Filtres déclarés, compteurs explicites : classe non autorisée,
confiance < seuil, boîte trop petite, puis NMS déterministe (confiance
décroissante, ordre de `CLASSES`, coordonnées ; suppression si IoU
**strictement** supérieur au seuil, même frame et même classe — deux
classes différentes qui se chevauchent sont conservées). Avertissements
fermés : `no_objects_detected`, `class_not_allowed_filtered`,
`low_confidence_filtered`, `small_boxes_filtered`,
`duplicates_suppressed`, `frame_at_max_objects`, `large_box_present`
(aire > 60 %).

Gates d'application : aperçu sans objet retenu → `apply_no_objects` ;
boîte couvrant > 90 % de la frame (aire brute des coordonnées
normalisées, pas l'arrondi affiché) → `apply_box_covers_frame`, faux
positif probable. Seuil plus haut que les visages (80 %) : un véhicule
ou un élément de décor peut légitimement être grand.

## Preuves exécutées (2026-12-21)

```
$ cd ~/workspace/YourCut-ai && python3 -m unittest \
    yourcut.catalogue.object_detect_sim.test_contract -v
Ran 27 tests in 0.022s
OK
$ python3 -m py_compile yourcut/catalogue/object_detect_sim/*.py
py_compile_OK
kept 256 preview_bytes 34407
```

27 tests : chemin nominal aperçu→plan, classes fermées (label inconnu/
casse/vide refusés, classe connue non autorisée filtrée+comptée,
`allowed_classes` vide/doublon/inconnu refusés, ordre indifférent),
boîtes bornées (débordement refusé sans clipping, bord exact accepté,
NaN/Inf/bool/chaîne refusés), filtres confiance/taille, NMS même classe
seulement (la plus confiante survit, autre classe conservée), indice
local remis à zéro par frame, plafonds par frame/candidats/total
refusés sans troncature, autorisation fail-closed (9 cas), clés
identité/modèle refusées partout (dont `track_id`, `license_plate`,
`model_path`, origine `yolo`), schéma fermé, bornes de paramètres,
aperçu obligatoire/usage unique/non-consommé si non revu/consommé si
dérive, gates application, registre plein sans éviction, copies
défensives des structures retournées, taille de réponse bornée.

Passe critique (critic-loop) : deux failles trouvées par reproduction
puis corrigées avec tests de non-régression — (1) `asset_id` avec `\n`
final accepté par le `$` regex → `fullmatch` ; (2) clés inconnues de
types mixtes (`{1, "extra"}`) risquant un `TypeError` dans `sorted()`
au lieu d'un refus contractuel → tri par `repr`.

## Non vérifiés / hors périmètre

- **Aucun modèle réel** : ni choix de détecteur, ni licence des poids,
  ni précision/rappel, ni latence, ni comportement sur clip connu —
  c'est le travail « moteur séparé » de la ligne 627, pas ce prototype.
- Non câblé : aucun outil MCP (dernière étape), aucune UI, aucun
  branchement timeline/recherche, aucune persistance (registre mémoire
  par instance, perdu au redémarrage), aucun test d'intégration.
- L'autorisation et `preview_reviewed` sont des assertions de
  l'appelant : ni identité de l'approbateur, ni droits sur l'asset, ni
  consentement des personnes filmées ne sont vérifiés.
- La classe `person` générique peut servir à localiser des personnes :
  le contrat interdit identification/suivi/rétention, mais l'usage réel
  devra être encadré par la politique produit et le droit applicable
  avant tout branchement.
- Concurrence : verrou par instance seulement ; pas de test de charge
  multi-processus (hors périmètre logique pure).
