# Contrat analyse de scènes IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/scene_analyze_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun modèle
réel, aucun média lu.

Contexte catalogue 1320 : contrat IA au-dessus d'un futur moteur
séparé d'analyse de scènes, voisin de la ligne 623 « Détection des
scènes » (`yourcut.ai_detect_scenes`) et de la ligne 95 « Recherche
par scène » (`yourcut.media_search_by_scene`). Distinct de
`scenes_silences_sim` (détection de coupes/silences depuis des
signaux synthétiques) : ici on borne la **sortie sémantique** d'un
analyseur — segments temporels étiquetés — avant tout usage éditorial
(chapitrage, sélection de plans, QC, recherche média).

## Aucune identification, aucun modèle, par construction

- Sortie = segments `{index, start_s, end_s, duration_s, label,
  confidence}` seulement. `label` vient d'un **vocabulaire éditorial
  fermé** (`dialogue`, `action`, `landscape`, `interior`, `exterior`,
  `closeup`, `wide_shot`, `transition`, `credits`, `other`) : aucun
  libellé libre, qui pourrait contenir un nom ou une description
  identifiante.
- Toute clé d'identification/biométrie où qu'elle apparaisse dans la
  demande (`name`, `person_id`, `face_id`, `track_id`, `embedding(s)`,
  `landmarks`, `age`, `gender`, `emotion`, `ethnicity`, `race`,
  `biometric`, `descriptor`, `template`, `transcript`…) → refus
  explicite `identification_forbidden`, scanné récursivement
  (profondeur ≤ 32) avant toute autre validation, à l'aperçu comme à
  l'application. Une variante non listée (ex. camelCase) tombe de
  toute façon sur le schéma fermé (`unknown_keys`) : fail-closed.
- Toute clé modèle/accès (`model`, `model_id`, `provider`, `api_key`,
  `endpoint`, `url`, `path`, `file`, `weights`, `checkpoint`) → refus
  `model_not_allowed`. `candidates_origin` doit valoir `"simulated"` :
  les candidats sont fournis par l'appelant comme la sortie brute
  simulée d'un futur moteur séparé ; toute origine modèle
  (`pyscenedetect`…) → `model_not_allowed`.
- Consentement obligatoire et étroit : `granted` strictement `true`,
  finalité dans l'ensemble fermé `editorial_chapters` /
  `montage_selection` / `qc_review` / `media_search` (une finalité
  `surveillance`/`recognition`/… → `identification_forbidden`),
  `scope: "segments_only"`, `identification_allowed: false` strict,
  `retention: "none"`.

## Flux obligatoire en deux temps

Une instance `SceneAnalyzeContract` tient un registre d'aperçus en
mémoire (protégé par verrou, ≤ 64 en attente, aucune éviction
silencieuse : au-delà, refus `preview_store_full`).

1. **`create_preview(request)`** — valide tout (schéma fermé
   `yourcut.scene-analyze/1`, clés inconnues/manquantes = refus),
   filtre et trie les candidats simulés, enregistre l'aperçu et
   renvoie segments retenus, statistiques, couverture, comptage par
   étiquette, avertissements, `simulated: true`,
   `analysis_executed: false`, `model_executed: false`,
   `identification_performed: false`. Réponse mesurée **28 532
   octets** au plafond (256 segments retenus ; testée < 65 536).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source + paramètres +
   consentement **identiques** à l'aperçu. Aperçu à **usage unique** :
   dès la revue déclarée, toute tentative le consomme, réussie ou
   refusée (dérive, demande malformée, gate). Seul
   `preview_not_reviewed` refuse sans consommer. Aperçu d'une autre
   instance, inconnu ou déjà consommé → `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_analysis`,
`analysis_executed: false`, `model_executed: false`,
`requires_human_approval: true`, `requires_separate_engine: true`,
étapes approbation → moteur séparé segments seulement → QA de
comparaison à l'aperçu). L'aperçu prouve que l'étape d'aperçu a eu
lieu dans cette instance ; ce n'est ni une approbation humaine ni un
jeton de sécurité (`preview_reviewed` est une assertion de
l'appelant), et le consentement est déclaré par l'appelant, pas
vérifié auprès des personnes filmées.

## Segments bornés (aucun défaut)

Source : `asset_id` opaque borné (aucun chemin/URL), `duration_s`
dans (0 ; 43 200] (12 h). Bornes jugées après normalisation à 1e-6 ;
NaN/±Inf (`nan_or_inf`), entier immense (`number_too_large`),
booléens et chaînes refusés partout ; chaque refus est une
`SceneAnalyzeContractError` avec `code` stable.

| Paramètre | Borne | Raison |
|---|---|---|
| `min_segment_s` | [0,1 ; 60] s | micro-segments = bruit d'analyse |
| `min_confidence` | [0,50 ; 0,99] | sous 0,50, étiquettes douteuses |
| `max_segments` | entier [1 ; 256] | dépassement = refus `too_many_segments`, jamais de troncature |

Candidats : ≤ 512 par demande (`too_many_candidates`). Chaque
candidat = `{start_s, end_s, label, confidence}` : confiance [0, 1],
segment entièrement dans [0, `duration_s`], non vide — débordement =
`segment_out_of_bounds`, **aucun clipping silencieux**.

Filtrage compté, jamais silencieux : confiance sous le seuil
(`filtered_low_confidence`), durée sous le minimum
(`filtered_too_short`) ; valeurs exactement aux seuils = conservées.
Segments retenus triés par début (adjacence `end == start` suivant
permise) ; **chevauchement entre retenus = refus
`overlapping_segments`**, aucune fusion ni résolution arbitraire (un
candidat filtré ne crée pas de chevauchement). Trous de couverture
permis mais mesurés (`coverage_s`, `coverage_ratio`,
avertissement `partial_coverage` sous 95 %). Avertissements bornés :
aucun segment, filtres présents, couverture partielle, plafond de
segments atteint.

**Gates d'application** : aperçu sans segment retenu →
`apply_no_segments` ; couverture **brute** (pas arrondie) < 50 % de
la durée → `apply_coverage_too_low` (analyse trop incomplète pour un
plan éditorial ; exactement 50 % passe). Aucun contournement/override
dans le contrat.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.scene_analyze_sim.test_contract
# Ran 22 tests in 0.026s — OK
```

22 tests : flux aperçu → plan (couverture complète, aucune
analyse/modèle/identification), tri + adjacence, filtres comptés et
seuils inclusifs, déterminisme et payload borné au plafond
(28 532 octets mesurés), chevauchements/doublons refusés (filtré
exclu), hors-bornes sans clipping, plafonds candidats/segments sans
troncature, étiquette libre refusée, schéma fermé/types/durée
(booléen, chaîne, NaN/Inf, entier immense), bornes de paramètres
sans défaut, consentement étroit, clés identité/modèle refusées
partout (dont imbriquées), origine modèle réel refusée, aperçu
requis/revu/usage unique/autre instance, dérive et demande malformée
consomment l'aperçu, registre plein sans éviction, gates
aucun-segment et couverture (50 % exact passe, arrondi d'affichage ne
franchit pas le gate brut), copie profonde contre mutation appelant.

Passe critique (critic-loop) : entier immense `10**400` faisait
lever `OverflowError` dans `math.isfinite` → refus propre
`number_too_large` + tests ; gate de couverture passé sur ratio brut
(l'arrondi 0,4999995 → 0,5 ne franchit plus le seuil) + test ;
variantes camelCase des clés interdites couvertes par le schéma
fermé ; `preview_id` non textuel et étiquette non hachable refusés
sans exception parasite.

## Non vérifiés / limites assumées

- Aucun moteur d'analyse réel branché ni évalué : précision des
  étiquettes, calibration des confiances, choix et licence du futur
  moteur séparé, comportement sur rushes réels — tout reste à prouver
  hors prototype.
- Le vocabulaire fermé de 10 étiquettes et les seuils (confiance
  ≥ 0,50, couverture d'application ≥ 50 %) sont des choix de contrat
  simulés, non validés sur un usage éditorial réel ; à confirmer
  avant branchement.
- Consentement et revue d'aperçu déclarés par l'appelant, non
  vérifiés auprès des personnes filmées ni d'un humain identifié ;
  aucune persistance (registre en mémoire, perdu au redémarrage).
- Aucun outil MCP exposé (dernière étape), aucune UI, aucun test sur
  appareil réel ; intégration à la matrice 1320 non faite (zone
  exclusive de cette tâche).
