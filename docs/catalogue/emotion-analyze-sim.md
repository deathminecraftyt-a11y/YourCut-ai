# Contrat analyse d'émotions apparentes IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/emotion_analyze_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun modèle
réel, aucun média lu.

Contexte catalogue 1320 : ligne 626 « Détection des émotions
apparentes » (`yourcut.ai_emotion_detect`, classée `moteur_separe` :
choisir un modèle local d'expressions, étiqueter « émotion apparente »
avec confiance, valider biais/erreurs avant exposition). Ce prototype
définit le **contrat IA** au-dessus du futur moteur : segments
temporels agrégés bornés, aucune identification, consentement,
aperçu obligatoire, refus fail-closed. Distinct de
`face_detect_sim` (boîtes anonymes) : ici aucune boîte, aucun indice
de personne — seulement une timeline agrégée.

## Émotion apparente, jamais état intérieur ni diagnostic

- Sortie par segment : `{start_ms, end_ms, apparent_emotion,
  confidence, margin, scores}`. Étiquettes fermées : `neutral`,
  `joy`, `sadness`, `anger`, `fear`, `surprise`, `disgust`.
  Distribution complète exigée (exactement ces 7 clés, somme = 1 à
  1e-3 près, aucune renormalisation silencieuse, aucune étiquette
  libre ou clinique).
- `inner_state_inferred: false`, `per_person_analysis: false`,
  avertissement permanent `apparent_emotion_not_inner_state` :
  l'étiquette décrit une expression apparente simulée, pas ce
  qu'une personne ressent. Aucun champ de texte libre dans le schéma.
- Toute clé d'identification/biométrie/santé où qu'elle apparaisse
  (`name`, `person_id`, `person_index`, `face_id`, `track_id`,
  `box`, `embedding(s)`, `landmarks`, `age`, `gender`, `ethnicity`,
  `mental_state`, `diagnosis`, `heart_rate`, `voiceprint`…) → refus
  explicite `identification_forbidden`, scanné récursivement
  (profondeur ≤ 32) avant toute autre validation, à l'aperçu comme
  à l'application.
- Consentement obligatoire et étroit : `granted` strictement `true`,
  finalité d'aide au montage dans l'ensemble fermé `edit_pacing` /
  `highlight_selection` / `qc_review` / `accessibility_description`,
  `scope: "aggregate_segments_only"`, `identification_allowed:
  false` strict, `retention: "none"`. Finalités interdites
  explicites → `purpose_forbidden` (pas une simple valeur inconnue) :
  `surveillance`, `workplace_monitoring`, `education_monitoring`,
  `hiring`, `insurance`, `policing`, `advertising_targeting`,
  `manipulation`, `health_diagnosis`, `identification`, etc.
- `candidates_origin` doit valoir `"simulated"` : les candidats sont
  fournis par l'appelant comme la sortie brute simulée d'un futur
  moteur séparé ; toute origine modèle → `model_not_allowed`. Aucun
  champ modèle n'existe dans le schéma.

## Flux obligatoire en deux temps

Une instance `EmotionAnalyzeContract` tient un registre d'aperçus en
mémoire (protégé par verrou, ≤ 64 en attente, aucune éviction
silencieuse : au-delà, refus `preview_store_full`).

1. **`create_preview(request)`** — valide tout (schéma fermé
   `yourcut.emotion-analyze/1`, clés inconnues/manquantes = refus),
   filtre les candidats simulés, enregistre l'aperçu et renvoie
   segments retenus, statistiques (couverture, confiance moyenne
   pondérée durée, comptes par étiquette), avertissements,
   `simulated: true`, `analysis_executed: false`,
   `identification_performed: false`. Réponse mesurée **29 164
   octets** au plafond (128 segments retenus ; testée < 65 536).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source + paramètres +
   consentement **identiques** à l'aperçu. Aperçu à **usage unique** :
   dès la revue déclarée, toute tentative le consomme, réussie ou
   refusée. Seul `preview_not_reviewed` refuse sans consommer.
   Aperçu d'une autre instance, inconnu ou déjà consommé →
   `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_analysis`,
`analysis_executed: false`, `emotion_profile_stored: false`,
`requires_human_approval: true`, `requires_separate_engine: true`,
`requires_bias_validation: true`, étapes approbation → moteur séparé
agrégé seulement → QA capture timeline). L'aperçu prouve que l'étape
d'aperçu a eu lieu dans cette instance ; ce n'est ni une approbation
humaine ni un jeton de sécurité (`preview_reviewed` est une
assertion de l'appelant), et le consentement est déclaré par
l'appelant, pas vérifié auprès des personnes filmées.

## Segments et paramètres bornés (aucun défaut)

Source : `asset_id` borné (aucun chemin/URL), plage entière en ms
bornée (≤ 4 h, fin > début). Bornes flottantes jugées après
normalisation à 1e-6 ; NaN/±Inf (`nan_or_inf`), booléens et chaînes
refusés partout ; chaque refus est une
`EmotionAnalyzeContractError` avec `code` stable.

| Paramètre | Borne | Raison |
|---|---|---|
| `min_confidence` | [0,50 ; 0,99] | sous 0,50, étiquette non fiable |
| `min_margin` | [0,05 ; 0,50] | dominant − second : anti-ambiguïté (ne mord qu'à confiance basse : dominant ≥ 0,60 et somme = 1 impliquent marge ≥ 0,20) |
| `min_segment_ms` | entier [200 ; 5 000] | plus court = bruit temporel |
| `max_segment_ms` | entier [1 000 ; 60 000], ≥ min | pas d'étiquette unique sur une longue plage |
| `max_segments` | entier [1 ; 128] | dépassement = refus, jamais de troncature |

Candidats : ≤ 256 par demande (`too_many_candidates`), ≤ 128 retenus
(plafond dur). Chaque candidat = `{start_ms, end_ms, scores}` en ms
entières dans la plage déclarée — débordement =
`candidate_out_of_range`, **aucun clipping silencieux**.

Filtrage compté, jamais silencieux, dans l'ordre : durée hors
[min, max] (`filtered_duration`), confiance du dominant sous le
seuil (`filtered_low_confidence`), marge sous le seuil
(`filtered_uncertain_margin` : segment ambigu filtré comme
incertain, jamais étiqueté de force, égalité incluse). Valeurs
exactement aux seuils = conservées. Les segments **retenus** ne
doivent pas se chevaucher (`overlapping_segments`, refus en bloc,
aucune fusion silencieuse ; adjacents acceptés, chevauchement avec
un segment filtré accepté). Avertissements bornés : aucun segment,
filtres présents, étiquette unique, couverture < 25 %, plus
l'avertissement permanent d'émotion apparente.

**Gates d'application** (valeurs brutes, aucun override) : aperçu
sans segment retenu → `apply_no_segments` ; confiance moyenne
pondérée durée < 0,65 → `apply_low_confidence` ; plus de la moitié
des candidats filtrés incertains/faibles → `apply_too_uncertain`.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.emotion_analyze_sim.test_contract
# Ran 16 tests in 0.018s — OK
```

16 tests : flux aperçu → plan (segments agrégés, aucune
analyse/identification/état intérieur), filtres comptés
(durée/confiance/marge), seuils exacts conservés, chevauchement
refusé (adjacent et filtré acceptés), clés identité/santé refusées
partout (12 variantes + dans le consentement + imbrication
profonde), finalités interdites refusées (10 variantes) et
consentement strict (6 variantes), origine modèle refusée,
distribution fermée (étiquette manquante/en trop, somme ≠ 1,
> 1, NaN, booléen), bornes candidats sans clipping (> 256 inclus),
trop de segments refusé sans troncature, schéma/params/source
fermés, aperçu obligatoire (sans aperçu, autre instance, non revu
sans consommation, rejeu, dérive avec consommation), gates (aucun
segment, confiance moyenne, trop incertain), aperçu échoué non
enregistré, registre plein, déterminisme, copie défensive contre
mutation de l'appelant, payload borné au plafond (29 164 octets
mesurés).

Passe critique appliquée avant livraison : le premier test de
filtres comptait une marge impossible (dominant ≥ 0,60, somme = 1 ⇒
marge ≥ 0,20) → cas reconstruit à confiance 0,50 et limite
documentée dans le tableau des paramètres ; le test payload
débordait la plage déclarée (128 × 500 ms > 60 s, refus voulu prouvé
par l'échec) → plage étendue à 64 s et payload mesuré au plafond
exact.

## Non vérifié / hors périmètre (explicite)

- **Aucun modèle réel** : aucun poids, aucune bibliothèque
  d'expressions ; licence, précision, biais (âge, culture,
  neurodivergence, conditions de prise de vue) et validité
  scientifique de l'inférence d'émotion restent à choisir/prouver en
  processus séparé (ligne 626) avant toute exposition. Les
  candidats simulés ne prouvent rien sur de vraies expressions.
- Aucun média lu, aucune frame décodée, aucun rendu timeline, aucun
  branchement Craft/FFmpeg/MCP, aucun code produit n'importe ce
  package (vérifié par grep le 2026-12-21).
- Consentement déclaré par l'appelant : aucune preuve que les
  personnes filmées ont consenti ; aucune gestion RGPD/droits à
  l'image au-delà du refus d'identification, de rétention et des
  finalités interdites. La conformité réglementaire d'une future
  fonction d'émotion (notamment interdictions travail/éducation)
  reste à valider juridiquement avant branchement.
- Seuils (confiance ≥ 0,50, gate moyenne 0,65, ratio incertain
  50 %, plafonds 128/256) : choix de contrat non calibrés sur
  données réelles.
