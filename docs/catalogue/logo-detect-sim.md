# Contrat détection de logos IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/logo_detect_sim/`
(code + tests) et ce document. Aucun commit/push, aucun `craft/`
touché, aucun outil MCP exposé (le MCP reste la dernière étape),
aucun modèle réel, aucun média lu, aucun logo tiers embarqué.

Contexte catalogue 1320 : **aucune ligne dédiée « détection de
logos »** (vérifié par grep le 2026-12-21 ; plus proches : 627
détection des objets, 708 bibliothèque de logos). Ce prototype borne
le sous-cas logo — sortie d'un futur détecteur séparé — sans inventer
de ligne ni d'identifiant d'outil. Distinct de `face_detect_sim`
(boîtes anonymes, aucune étiquette) : ici l'étiquette existe mais est
**déclarée par l'appelant**, en liste fermée.

## Étiquettes déclarées, aucun asset de marque

- `declared_labels` obligatoire : 1 à 16 slugs bornés
  (`^[a-z0-9][a-z0-9_-]{0,63}$`, uniques). Un candidat dont
  l'étiquette n'est pas déclarée → refus en bloc
  `label_not_declared`, jamais filtré silencieusement : pas de
  reconnaissance de marques ouverte.
- Toute clé d'asset/template de marque où qu'elle apparaisse
  (`embedding(s)`, `template`, `logo_asset`, `image(_url)`, `url`,
  `path`, `file`, `trademark_owner`, `owner`, `brand_id`,
  `descriptor`, `feature_vector`) → `logo_asset_forbidden`, scanné
  récursivement (profondeur ≤ 32) avant toute autre validation, à
  l'aperçu comme à l'application. Sortie = `{frame, label, box,
  confidence}` seulement ; `logo_assets_stored: false`.
- Consentement + droits déclarés, étroits : `granted` strictement
  `true`, finalité fermée `blur` / `remove` / `replace_own` /
  `qc_presence` / `compliance_review`, `scope: "boxes_only"`,
  `rights_basis` fermée `own_logo` / `licensed` / `editorial_review`
  / `privacy_blur`, `retention: "none"`. `replace_own` exige
  `own_logo` ou `licensed`, sinon `rights_invalid`.
- `candidates_origin` doit valoir `"simulated"` : candidats fournis
  par l'appelant comme sortie brute simulée d'un futur moteur séparé
  libre ; toute origine modèle → `model_not_allowed`.

## Flux obligatoire en deux temps

Une instance `LogoDetectContract` tient un registre d'aperçus en
mémoire (verrou, ≤ 64 en attente, aucune éviction silencieuse :
`preview_store_full`).

1. **`create_preview(request)`** — schéma fermé
   `yourcut.logo-detect/1` (clés inconnues/manquantes = refus),
   valide, filtre et déduplique, renvoie boîtes retenues,
   statistiques (dont `kept_by_label`), avertissements,
   `simulated: true`, `detection_executed: false`. Réponse mesurée
   **29 980 octets** au plafond (256 boîtes retenues ; testée
   < 65 536).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source +
   `declared_labels` (ordre compris) + paramètres + consentement
   **identiques** à l'aperçu. Usage unique : dès la revue déclarée,
   toute tentative consomme l'aperçu, réussie ou refusée ; seul
   `preview_not_reviewed` refuse sans consommer. Aperçu d'une autre
   instance, inconnu ou déjà consommé → `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_detection`,
`requires_human_approval: true`, `requires_separate_engine: true`,
étapes approbation → moteur séparé boîtes seulement → QA capture
avec boîtes). Ni l'aperçu ni `preview_reviewed` ni la base de droits
ne sont des preuves : assertions de l'appelant, non vérifiées ici.

## Paramètres et boîtes bornés (aucun défaut)

Source : `asset_id` borné (aucun chemin/URL), plage de frames
entière bornée (span ≤ 1 000 000). Bornes jugées après
normalisation à 1e-6 ; NaN/±Inf (`nan_or_inf`), booléens et chaînes
refusés ; chaque refus est une `LogoDetectContractError` avec `code`
stable.

| Paramètre | Borne | Raison |
|---|---|---|
| `min_confidence` | [0,50 ; 0,99] | sous 0,50, faux positifs dominants |
| `max_logos_per_frame` | entier [1 ; 32] | dépassement = refus `too_many_logos`, jamais de troncature |
| `min_box_size` | [0,005 ; 0,25] (w et h) | un watermark est petit, mais pas du bruit |
| `iou_threshold` | [0,30 ; 0,90] | déduplication NMS par (frame, étiquette) |

Candidats : ≤ 512 par demande (`too_many_candidates`), ≤ 256 boîtes
retenues au total (`too_many_logos_total`). Coordonnées normalisées,
frame dans la plage, confiance [0, 1], boîte entièrement dans
[0, 1]² — débordement = `box_out_of_bounds`, **aucun clipping**.

Filtrage compté : sous-seuil (`filtered_low_confidence`), trop
petit (`filtered_too_small`), doublon NMS (`suppressed_duplicates` :
IoU strictement supérieur au seuil, même frame **et même
étiquette** — deux logos différents qui se chevauchent ne se
suppriment pas ; ordre déterministe ; IoU exactement au seuil =
conservée). Avertissements bornés : aucun logo, filtres/doublons,
frame au plafond, boîte > 50 % de la frame.

**Gates d'application** : aucun logo retenu → `apply_no_logos` ;
boîte couvrant > 80 % de la frame (aire **brute**, pas arrondie) →
`apply_box_covers_frame`. Aucun override dans le contrat.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.logo_detect_sim.test_contract
# Ran 21 tests in 0.081s — OK
```

21 tests : flux aperçu → plan (boîtes seulement, aucun asset),
filtres + NMS comptés, chevauchement d'étiquettes différentes non
supprimé, IoU exactement au seuil et valeurs aux seuils conservées,
déterminisme indépendant de l'ordre d'entrée, étiquette non déclarée
refusée en bloc, validation des étiquettes déclarées (8 variantes),
clés d'asset interdites partout (6 variantes + dans le
consentement), consentement/droits fail-closed (7 variantes +
`replace_own` propre accepté), origine modèle refusée, boîtes hors
frame sans clipping, candidats invalides (frame hors plage,
confiance > 1, booléen, NaN/Inf, clé inconnue, > 512), trop de
logos refusé sans troncature (par frame et au total), payload borné
au plafond (29 980 octets mesurés), schéma fermé/bornes/source,
aperçu obligatoire (inconnu, autre instance, non revu sans
consommation, dérive d'étiquettes avec consommation, rejeu), aperçu
échoué non enregistré, registre plein, gates (aucun logo, boîte
couvrant la frame y compris aire brute 0,8000002 arrondie à 0,8),
copie défensive contre mutation, imbrication profonde refusée.

Passe critique (critic-loop) : NMS par frame seule aurait supprimé
un logo différent chevauchant → NMS par (frame, étiquette) + test ;
étiquette libre = reconnaissance de marques ouverte → liste
déclarée fermée + refus en bloc + test ; gate d'aire sur valeur
arrondie → aire brute conservée + test ; `replace_own` sans droits
propres → croisement finalité/droits + test. Aucun code produit
n'importe ce package (grep hors zone : aucun résultat, 2026-12-21).

## Non vérifié / hors périmètre (explicite)

- **Aucun modèle réel** : ni YOLO, ni template matching, ni aucun
  poids ; licence, précision et biais d'un détecteur libre restent à
  choisir/prouver en processus séparé. Les candidats simulés ne
  prouvent rien sur de vrais logos.
- Aucun média lu, aucune frame décodée, aucun rendu d'overlay,
  aucun floutage/remplacement exécuté, aucun branchement
  Craft/FFmpeg/MCP.
- Base de droits et consentement **déclarés** par l'appelant :
  aucune vérification de propriété de marque, de licence ou de
  droit à l'image ; avis juridique hors périmètre.
- Pas de suivi temporel entre frames ; pas de regroupement en
  occurrences (une boîte par frame/étiquette retenue, c'est tout).
- Seuils (confiance ≥ 0,50, aire > 80 %, plafonds 16/32/256/512) :
  choix de contrat non calibrés sur données réelles.
- Aucune ligne catalogue dédiée : rattachement à 627/708 à trancher
  par le coordinateur, pas par ce prototype.
