# Plan de corrections — QA de `plan-corrections-qa-bde.md` (B/D/E, registre)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Lecture :
`qa-plan-corrections-qa-bde.md` (verdict conditionnel, 5 corrections),
`plan-corrections-qa-bde.md`, `registre-outils-prototype.md`, revérifiés
par exécution contre `yourcut/catalogue/registre_outils/validation.py`
(31 tests relancés : OK), `yourcut/mcp/scopes.py`, `yourcut/mcp/jobs.py`,
`yourcut/templates/index.json` et `MATRICE-1320.md` (ids 444–475, 876–878).
Méthode (root-cause-debugger) : reproduction, hypothèses éliminées, cause
racine, correction à appliquer **par le propriétaire dans son fichier**,
preuve de fermeture, non-régression. Rien ici ne gèle un nom, un compteur
ou une décision Nlox (P0-9/P1-9/P1-10 restent à lui).

## Vue d'ensemble

| # | Défaut (QA §) | Cause racine | Propriétaire | Ferme quand |
|---|---|---|---|---|
| 1 | Prototype registre ignoré, statuts hors budget (§2) | Plan écrit comme si le registre partait de zéro ; statuts ajoutés sans sémantique de comptage | Coordinateur/registre, B | §3 réécrit sur le prototype, statut inconnu rejeté, table statut→comptage |
| 2 | Approbation par argument sans mécanisme (§3) | Classification conditionnelle posée sur une table statique (`TOOL_APPROVAL`, 1 niveau/outil) | Registre + B/D/E | Résolveur d'approbation nommé, test négatif par condition |
| 3 | Idempotence template qui collisionne (§4) | Clé = hash partiel des paramètres, au lieu du contrat existant de `jobs.py` (clé appelant + hash requête complète) | D + coordinateur jobs | Contrat §3 ci-dessous gelé, rejeu/échec/batch définis |
| 4 | Ordre circulaire, gel conditionnel, enveloppe tautologique (§5) | Preuves formulées avant l'outil qui les produit ; gel unique pour des objets de maturité différente | Coordinateur | Séquence dé-circularisée, gel en deux périmètres |
| 5 | Migration/scope_probe/inventaire A/877 (§5) | Effets de bord non tranchés dans les textes de preuve | Coordinateur + A/B/D/E | Arbitrages écrits, 877 remappé |

Ordre d'application corrigé (remplace l'ordre du plan audité) :
**0.** extension du prototype + fichier registre + branchement
`build_matrix.py` (le mécanisme de preuve d'abord) ; **1.** allocation
enveloppes/paliers prouvée par ce contrôle ; **2.** tables B/D/E passées
au validateur ; **3.** schémas template/jobs et résolveur d'approbation ;
**4.** gel des noms/statuts/schémas ; **5.** gel des compteurs et scopes
publish après décisions Nlox. Les sommes §1–2 du plan audité ne sont
« prouvées par script » qu'à l'étape 1, jamais avant l'étape 0.

## 1. Registre — partir du prototype, fermer les statuts

**Reproduction (exécutée ici).** `validate_registry` ne connaît que
`branche|canonique|ui_only|deprecie`, plafond = `branche + canonique`.
Un statut inconnu (`canonique_v2`, `propose_hors_v2`, `alias`, ou
n'importe quoi) n'est ni rejeté ni compté : 121 entrées en statut inconnu
ne déclenchent aucun `budget_exceeded`. Pire, une entrée `ui_only` est
sautée entièrement (`continue`) : son nom n'est même pas validé. Et
`color_skin_detect` (447), `color_chroma_denoise` (475), `color_pick`
(444) sont rejetés `verb_not_closed` par le validateur. Hypothèse « le
plan §3 suffit, le prototype suivra » éliminée : appliqué tel quel, le
plan crée exactement la fuite hors budget qu'il corrige aux §1–2.

**Correction 1a — énumération fermée et comptage écrits** (coordinateur/
registre, dans le prototype puis le plan §3). Statuts seuls admis, tout
autre = erreur `unknown_status` (fail-closed, comme `scopes.py` pour un
outil inconnu) ; champs obligatoires par entrée : `palier`
(`v2|maturite|hors`), `enveloppe`, `proprietaire`, `registered` (bool).

| Statut | Plafond 120 | Cible V2 | Enveloppe | `tools/list` | `ai_tool` peut le citer |
|---|---|---|---|---|---|
| `branche` | oui | si `palier=v2` | oui | oui | oui |
| `canonique_v2` | oui | oui | oui | non, jusqu'au branchement | oui |
| `canonique_maturite` (nouveau, ex. `system_encoder_list` +15) | oui | non | oui | non | oui |
| `propose_hors_v2` (spéculatif : 447, 475…) | non | non | non | non | oui, avec propriétaire + échéance de revue |
| `alias` | non | non | non | jamais | oui, cible canonique obligatoire |
| `ui_only` | non | non | non | non | littéral `ui_only` seulement |
| `deprecie` | oui si `registered=true`, sinon non | non | non | si `registered` | non (suggestion du remplaçant) |

`canonique_maturite` lève la confusion relevée par la QA entre « planifié
maturité » et « spéculatif », tous deux rangés `propose_hors_v2` dans le
plan audité. Une entrée `ui_only` dans le fichier registre est interdite
(le littéral suffit dans la matrice) : supprime le `continue` silencieux.
Ce qui reste à construire, nommé comme lots : champs palier/enveloppe
dans `validate_registry`, fichier `registre-outils.json`, branchement
`build_matrix.py` (exit ≠ 0 sur `ai_tool` sans statut), rapport de
comptage par statut joint au gel.

**Correction 1b — quasi-homonymes : adopter l'écart mesuré du prototype.**
« Jaro-Winkler ≥ 0,90 = erreur » rejette `render_estimate_size`/`_time`
(0,960, remesuré ici), noms que le plan lui-même propose. Règle à écrire
au plan §3 : empreinte normalisée égale = erreur ; JW ≥ 0,90 avec même
verbe final et même nombre de segments = erreur ; sinon avertissement
`quasi_homonym_warning` + discriminant de description obligatoire au gel
(`system_capability_list`/`system_encoder_list` = 0,824 : sous le seuil,
mais discriminant quand même, les deux sont des `*_list` système).

**Correction 1c — noms B valides au validateur** (B, sortie du validateur
jointe au gel ; noms ci-dessous vérifiés `ok` ici, à valider par B) :
447 `color_skin_detect` → `color_skin_probe` (lecture, extension `_probe`
déjà prévue) ; 475 `color_chroma_denoise` → `color_denoise_update` ;
444 `color_pick` → alias de `color_update` si la pipette est un geste UI,
sinon `color_sample_probe` en `propose_hors_v2` — un seul des deux ;
450/451 pluriels → `color_node_update` / `color_layer_update`, anciens
noms en alias **clé nue normalisée** (`color_nodes_set`, sans préfixe
`yourcut.` : le prototype normalise la référence mais pas la clé d'alias,
vérifié ici — format à écrire au registre) ; 460–466 noms à point
(`color.set_aces_pipeline`…) : pas d'alias à point, l'`ai_tool` est
réécrit en nom canonique proposé ou `ui_only`, l'ancien nom survit en
champ provenance de la matrice. 446 : tranché avant gel, pas « si B le
prouve » sans date — `ai_tool = color_update`, preset HSL en champ
séparé, preuve avant/après sur plans réels exigée avant le branchement B ;
si la preuve échoue, repli écrit d'avance : `color_skin_update` en
`propose_hors_v2`. Jamais « `color_update` + preset » dans la cellule.

**Correction 1d — 453 ne perd pas la bibliothèque LUT** (B + registre).
La matrice (id 453) documente `lut.import/list/remove/export` et un asset
`kind=lut`. Écrit au gel : geste principal `asset_import(kind=lut)`
(discriminant obligatoire, approbation renforcée héritée d'`asset_import`,
frontière fichier inchangée), `lut_list` en champ secondaire,
`lut_remove`/`lut_export` en `propose_hors_v2` (noms valides, vérifiés)
tant qu'aucun id ne les porte en V2 — le geste existe, il n'est pas
absorbé en silence.

- **Preuve** : §3 réécrit citant le prototype ; test « 121 entrées en
  statut inconnu = rejet » et « entrée `ui_only` = rejet » ; table B
  entière passée au validateur, sortie jointe ; comptage par statut.
- **Non-régression** : les 31 tests du prototype restent verts, fixtures
  P0 inchangées ; un statut inventé dans une PR fait échouer la génération
  de matrice.

## 2. Approbation par argument — un résolveur, pas une table

**Reproduction.** `scopes.py` : 16 read + 22 write = 38, `TOOL_APPROVAL`
statique, inconnu refusé. Le plan §6 classe par argument
(`publish_create` renforcée « dès `visibility=public` »…) sans mécanisme :
la preuve d'exhaustivité registre ↔ tables passerait au vert pendant que
la condition n'est appliquée nulle part. Précédent réel, déjà dans le
code : `jobs.py` enregistre chaque kind avec `approval_level`
(`none|plan|enhanced`) et refuse au démarrage tout kind non-`none` sans
plan approuvé lié (fail-closed).

**Correction** (registre/coordinateur pour le mécanisme, B/D/E pour leurs
politiques). `TOOL_APPROVAL` devient le **niveau de base** ; chaque outil
conditionnel déclare au registre une `approval_policy` : fonction pure
`(arguments, état_cible) → none|plan|enhanced`, évaluée **avant** la
création du plan, niveau résultant inclus dans le hash du plan approuvé,
et **réévaluée à l'exécution** (l'état a pu changer entre approbation et
envoi). Argument ou état inconnu/hors énumération = refus typé, jamais
le niveau bas par défaut. Cas limites classés d'avance :

| Cas | Niveau | Raison |
|---|---|---|
| `publish_create/update`, `visibility=unlisted` | renforcée | partage externe, même non public |
| `publish_update` brouillon → public/unlisted/programmé | renforcée | la transition crée l'exposition |
| `publish_update` métadonnées d'un brouillon privé | plan | aucun effet externe |
| `thumbnail_generate` modèle externe/coût | renforcée ; refus seulement si fournisseur non consenti | trancher le « renforcée **ou refus** » du plan |
| `job_priority_set` jobs d'un autre projet/utilisateur | renforcée ; projet courant : plan | réordonnancement du travail d'autrui |
| `qa_file_check` | read/none **seulement** sur `asset_id` du projet ; chemin/URL brut refusé, fichier externe = `asset_import` (renforcée) d'abord | frontière fichier entrant du critère |
| `template_apply` | plan si sortie = asset interne réservé, aucun envoi ; renforcée si export/partage/source externe | distingue du `render_batch_create` renforcée (rendus multiples, fichier sortant) ; critère amendé en ce sens, exception `render_create` toujours dite héritée |

**Périmètre de la preuve §6** : exhaustivité sur les statuts `branche` +
`canonique_v2` (+ `canonique_maturite` avant son branchement), pas sur
`propose_hors_v2`/`alias`/`ui_only` — et la table est étendue aux noms
que la QA liste comme absents (`marketplace_item_list`, `plugin_list`,
`metadata_get/update`, `integration_handoff_create`, les 12 autres
collaboration, `automation_rule_*`, `project_archive_*`,
`system_capability_list`), chacun classé ou explicitement hors V2 avec
statut §1. Aucun nom du registre sans ligne.

- **Preuve** : politique déclarée pour chaque outil conditionnel ;
  **test négatif par condition** (même appel, `visibility` public vs
  privé, transition d'état entre plan et exécution : le niveau bas doit
  échouer) ; exhaustivité registre ↔ `TOOL_SCOPES`/`TOOL_APPROVAL`/
  politiques, verte.
- **Non-régression** : les 5 renforcés actuels inchangés ; un outil
  conditionnel sans politique déclarée = échec du contrôle §1.

## 3. Template/jobs — reprendre le contrat d'idempotence existant

**Reproduction.** La clé du plan §4 (hash template+version+props+format)
omet `project_id`, `input_asset_id`, `reduced_motion` : même titre dans
deux projets = même job rejoué. Or `jobs.py` a déjà le bon contrat :
`idempotency_key` obligatoire fournie par l'appelant (1–256 car.),
`request_hash` = hash canonique de `{kind, params}` complets, même clé +
requête différente = `idempotency_conflict`, rejeu = même job avec
`replayed: true`. Cause racine : le plan réinvente une clé plus faible
que celle du socle qu'il branche.

**Correction** (D + coordinateur jobs) : `template_apply` (et toute route
créatrice de job) exige `idempotency_key` appelant, scopée
`(project_id, outil, clé)` ; `request_hash` couvre **tous** les
paramètres du contrat D (template_id, version, props, format/fps/durée,
`input_asset_id`, `reduced_motion`, projet). Rejeu même clé + même hash =
même `{job_id, output_asset_id}`, y compris après `failed/cancelled`
(aucune relance silencieuse : nouvel essai = nouvelle clé +
`supersedes_job_id` optionnel). Durée de vie écrite : clé conservée au
moins la rétention des jobs, et pour `template_apply` dans le bundle du
projet (l'asset réservé y survit au redémarrage, les jobs mémoire non).
`pair_hash` défini ou retiré — défini : `sha256` canonique de
`{job_id, output_asset_id, request_hash}`. Asset `pending` : non listé
par `asset_list` comme utilisable (champ `status` exposé, insertion
refusée typée tant que non `succeeded`).

**Batch et retours sans `?`** : `render_batch_create` retourne
`{batch_id, jobs:[{job_id, output_asset_id}]}` ; `job_cancel` accepte
`job_id` **xor** `batch_id` (annulation de lot idempotente : pending/
running annulés, déjà `succeeded` non annulés mais marqués `superseded`,
jamais supprimés en silence — « lot annulé en entier » de la non-régression
est réécrit en ces termes). `publish_create` : retour en union discriminée
par `mode` (`prepared → {publish_id}`, `sent/scheduled → {publish_id,
job_id}`), le `job_id?` disparaît du schéma gelé.

**`job_start` et kinds** : le registre des kinds existe (`JobManager.
register(kind, approval_level)`, `kinds()` les expose) ; à écrire comme
exigence : table kinds générée depuis `kinds()`, chaque kind avec
propriétaire et outil métier éventuel ; `job_start` refuse un kind qui a
un outil métier (redirection nommée vers cet outil) et tout kind
`plan/enhanced` sans hash de plan approuvé lié — comportement actuel de
`jobs.py` (refus systématique non-`none`) conservé jusqu'au branchement
plan→job, jamais contourné.

**`kind` template** : deux champs distincts, `template_kind` (catégorie
réelle : `title|lower_third|outro`, conversion écrite `lower-third →
lower_third`, étendue par les catégories réelles des 8 moteur énumérées
par D) et le sort de `genre/workflow/broadcast` : aucun template réel ne
les porte aujourd'hui, donc `genre_profile_*` passent `propose_hors_v2`
(absorption `template_apply(kind=genre)` suspendue, suggestions
`VALUE_SEGMENTS` du prototype à corriger par son propriétaire), jusqu'à
création de templates genre avec propriétaire/ids/nombre écrits.

- **Preuve** : schéma appel+retour+idempotence au registre ; tests :
  même titre deux projets = deux jobs, rejeu après échec = même job mort
  + refus de relance sans nouvelle clé, annulation de lot partiellement
  réussi, `job_start` sur kind à outil métier refusé.
- **Non-régression** : contrat `jobs.py` inchangé pour les kinds
  existants ; aucun asset `pending`/tombstone insérable.

## 4. Gel en deux périmètres, enveloppe qui mord

- **Gel A (sans Nlox)** : noms, statuts §1, schémas §3, politiques §2,
  tables B/D/E. **Gel B (après P1-9/P1-10)** : total V2 retenu
  (69/70/82, +4 si les hors-séquence entrent en V2 → 74), scopes publish.
  P0-7 est prononcé « gel A » explicitement ; aucun document ne cite un
  total V2 avant le gel B. Lève la contradiction QA §5 (exiger le chiffre
  retenu et s'en passer).
- **Enveloppe** : la preuve porte sur les contraintes pré-enregistrées —
  cible V2 ~72 par palier et plafond 120 — pas sur « somme ≤ enveloppe
  révisée » après révision à la somme. Toute révision d'enveloppe qui
  fait dépasser la cible V2 est un arbitrage **Nlox** (le coordinateur
  propose, avec l'alternative absorption/report chiffrée) ; sous la
  cible, le coordinateur tranche et l'écrit. Une marge de réserve par
  enveloppe est écrite au gel (19 candidats pour 19 places = zéro marge,
  A/C non alloués : refusé comme allocation finale).

## 5. Points de cohérence restants

- **Migration flottants** : si la migration `gain_db`/`intensity` change
  le hash d'un plan approuvé, le plan n'est plus approuvé — ré-approbation
  explicite exigée, migration jamais silencieuse (coordinateur + B/D).
- **`scope_probe` état périmé** : tranché **refus typé** `stale_state`
  avec l'action suggérée ; un outil read/none ne re-rend jamais en
  silence (effet de bord). La re-mesure est un job explicite.
- **Inventaire de quantification** : lot nommé pour A (propriétaire A,
  échéance = avant B0 et D étape 4, comme B/D) ; B0/D4 bloqués tant que
  l'inventaire A n'est pas livré, écrit dans la séquence.
- **`export_preview` E0** : la preuve E0 est interne moteur, étiquetée
  « non-MCP » ; la route MCP n'est prouvée qu'en E2, E0 ne prétend pas
  une route qu'aucun client n'a appelée.
- **877 remappé** : la matrice dit déjà `yourcut.job_status` (ETA pendant
  rendu, `eta_ms`/`confidence` à ajouter) ; le plan audité le remappait à
  tort vers `render_estimate_time`, réservé à l'estimation **avant**
  rendu. Table E corrigée en ce sens, pas de scission d'id.

## 6. Fermeture et non vérifié

Ferme quand : prototype étendu (statuts fermés, champs palier/enveloppe)
et contrôle vert sur la matrice entière, tables B/D/E validées sortie
jointe, politiques d'approbation testées en négatif, contrat §3 gelé,
gel A prononcé, gel B en attente nommée de Nlox. Chaque correction
s'applique dans le fichier du propriétaire, un agent à la fois par
fichier partagé ; ce plan ne modifie ni le plan audité ni la QA.

Non vérifié ici : aucun code de production modifié ni rendu ; seuls le
validateur prototype (31 tests, noms/statuts/alias exécutés), `scopes.py`,
`jobs.py`, `index.json` et les ids matrice cités ont été relus/exécutés.
Catégories des 8 templates moteur, deltas A +2 / C +3, 308 effets /
3 283 paramètres, routes `blocked`, plans `integration-a/c/f/g` en entier :
repris des plans/QA, non re-prouvés. Les noms de remplacement §1c/1d sont
des propositions valides au validateur, à confirmer par B au gel.
