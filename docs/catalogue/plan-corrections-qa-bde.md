# Plan de corrections — QA du plan B/D/E (6 bloquants avant gel P0-7)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Lecture :
`qa-plan-corrections-bde.md` (verdict : conditionnel, 6 bloquants) et
`plan-corrections-bde.md`, revérifiés par endroits contre
`plan-registre-outils.md` (§4, §5.1–5.5, §7–8), `MATRICE-1320.md`
(ids 432–475, 771–773, 819, 848, 876–878), `yourcut/mcp/scopes.py`
(16 read + 22 write = 38, 5 renforcés) et
`yourcut/templates/index.json` (6 templates Quantum réels).
Méthode (root-cause-debugger) : pour chaque bloquant, reproduction
documentaire du défaut, hypothèses éliminées, cause racine, correction
à appliquer **par le propriétaire dans son fichier**, preuve de
fermeture et test de non-régression. Rien ci-dessous ne gèle un nom,
un compteur ou une décision Nlox : les arbitrages sont nommés comme
tels, avec une recommandation quand le plan ou la QA en porte une.

## Vue d'ensemble

| # | Bloquant (QA) | Cause racine | Propriétaire | Ferme quand |
|---|---|---|---|---|
| 1 | Total V2 « 70 » mélange deux comptabilités | Même chiffre, deux compositions ; palier V2/maturité jamais écrit par nom | Coordinateur/registre ; décisions P1-9 : Nlox | Table de composition + scénarios chiffrés au gel |
| 2 | Enveloppe +10 déjà saturée | Budget indicatif de maturité traité comme allocation | Coordinateur/registre (+ A/C pour leurs enveloppes) | Allocation nom par nom, somme prouvée par script |
| 3 | Table `ai_tool` incomplète, preuve impossible hors vague | Preuve formulée « outil gelé » alors que des ids sont légitimement hors vague | B, D, E (tables) ; coordinateur (registre + contrôle) | Zéro `ai_tool` sans statut registre, contrôle vert |
| 4 | Template : `kind` sans mapping, retour job non défini | Enum du registre inventée avant l'inventaire réel ; schéma d'appel sans schéma de retour | D + registre ; coordinateur (schéma job) | Table des 14 réels + retour/idempotence gelés |
| 5 | Preuves §6 contradictoires, ordre E0 circulaire | Dépréciation couleur et preuve croisée décidées séparément ; E0 à la fois prérequis et preuve finale | Coordinateur + B/D/E | Une seule des deux preuves, E0 en deux temps écrit |
| 6 | Approbation renforcée non appliquée partout | Critère énoncé, jamais appliqué nom par nom avant `scopes.py` | Registre/coordinateur ; B/D/E appliquent | Table des noms classés, test d'exhaustivité |

Ordre d'application : §1–2 (compteurs) et décisions Nlox en parallèle,
puis §3 (registre + contrôle, le mécanisme du gel), §4–5 (schémas et
dépendances), §6 (scopes), **puis seulement** le gel P0-7 et le premier
lot codé. Chaque correction s'applique dans le fichier du propriétaire,
un agent à la fois par fichier partagé.

## 1. Compteurs — le « 70 » est deux surfaces différentes

**Reproduction.** Registre §4 : 38 + export 9 + publication 7 +
collaboration 13 + QA 3 = 70. Plan §1.3 : 38 + A2 + B5 + C3 + D2 +
E19 + F1 = 70. Les 13 de A–D/F remplacent exactement les 13
collaboration : coïncidence, pas sous-ensemble. Hypothèse « le 70 du
registre contient déjà les vagues » éliminée par les deux additions.

**Défaut supplémentaire trouvé en revérifiant** : `share_link_create`
(F, +1 du plan) est déjà un des 13 collaboration du registre §5.3.
Donc si P1-9 bascule en groupe opt-in complet, le total est
69 + 13 = **82, pas 83** (le plan §1.3 additionne 70 + 13 et compte
`share_link_create` deux fois). Les trois scénarios à écrire tels quels
dans la synthèse et au gel, un seul étant retenu après P1-9 :

| Scénario P1-9 | Composition | Total |
|---|---|---:|
| A strict : collaboration `ui_only`, aucun outil | 38 + A2 + B5 + C3 + D2 + E19 | **69** |
| A + exception nommée `share_link_create` seul | 69 + 1 (1 des 13, exception écrite, expiration obligatoire) | **70** |
| B : groupe opt-in complet | 69 + 13 | **82** (cible ~72 révisée explicitement, plafond 120 tenu) |

**Palier par nom.** Quatre noms que le plan fait coder sans les compter
dans la séquence V2 : `system_encoder_list` (E2, budget système +15),
`integration_account_list` (E4/F, enveloppe +10), `template_create`,
`template_delete` (§4 ci-dessous). Pour chacun, le gel écrit **palier
V2 ou maturité** en plus du propriétaire et de l'enveloppe : si les
quatre entrent en V2, le scénario exception passe 70 → **74**, au-dessus
de la cible ~72 déclarée compatible ; s'ils sont hors V2, la vague qui
les code ne les enregistre pas avant le palier maturité. « Le total
global est le même » (plan §5.2) n'est vrai que pour le budget
maturité, jamais pour le compteur `tools/list` d'un palier.

**Un seul lot propriétaire par outil** (QA §2.5) : `export_preview`
enregistré et prouvé en **E2** (schéma réglages complet), E0 consomme
la preuve moteur interne sans enregistrer l'outil ;
`render_batch_create` enregistré et prouvé en **E1** (lot minimal sur
le socle jobs), E5 l'exerce à l'échelle sans le réenregistrer. Le delta
de chaque lot redevient vérifiable sur `tools/list` avant/après.

- **Propriétaires** : coordinateur (table de composition, paliers,
  synthèse §4) ; Nlox (P1-9) ; E (lots uniques).
- **Preuve de fermeture** : table de composition + 3 scénarios dans la
  synthèse, palier écrit pour les 4 noms, total du scénario retenu
  recompté ; aucun document ne cite « 70 » ou « 83 » sans sa composition.
- **Non-régression** : le contrôle §3 rejette un outil `canonique`
  sans palier ; somme des deltas de lots = delta du palier, recomptée.

## 2. Enveloppe +10 — saturée avant allocation

**Reproduction.** Le registre §5.5 nomme déjà, dans la seule enveloppe
média/métadonnées/templates/plugins/marketplace/intégrations +10 :
`template_list/apply/create/delete` (4), `marketplace_item_list/install`
(2), `plugin_list/install/update/remove` (4),
`integration_handoff_create` + `integration_account_list` (2),
`metadata_get/update` (2) = **14 noms pour 10 places**, avant les
5 outils B que le plan §1.3 range dans la même enveloppe (19 candidats)
et avant le « avec A/C » du plan, alors que C audio relève du +15 et
que l'enveloppe de A (+8 projet ou +15) n'est pas dite. Hypothèse
« ventiler au gel suffira » éliminée : aucune ventilation ne fait tenir
19 noms dans 10 places sans absorption, report ou révision.

**Correction** (coordinateur/registre, A et C confirment leur
enveloppe) : allocation écrite **nom par nom** au gel — nom, enveloppe,
palier, vague propriétaire — pour les enveloppes +10, +15 et +8, avec
pour chaque nom qui ne tient pas une des trois sorties explicites :
absorption en argument d'un outil existant (justification écrite),
report hors maturité (statut §3, pas un fantôme), ou **révision
d'enveloppe assumée** (ex. +10 → +19 porte la maturité 103 → 112,
sous le plafond 120, mais c'est un arbitrage coordinateur/Nlox écrit,
pas un dépassement silencieux). La recommandation de cette QA : réviser
plutôt que compresser, le plafond dur étant le vrai garde-fou.

- **Preuve de fermeture** : table d'allocation complète, somme par
  enveloppe ≤ enveloppe révisée, vérifiée par le contrôle §3 (règle
  budget du registre §8.8 étendue par enveloppe et par palier).
- **Non-régression** : tout nouvel outil sans ligne d'allocation est
  rejeté au contrôle, comme l'exige déjà le registre §8.8.

## 3. `ai_tool` — table complète et statuts registre

**Cause racine.** La preuve du plan §7 (« zéro `ai_tool` sans outil
gelé ou existant ») est impossible pour les 14 ids hors vague B et
leurs équivalents D/E : un id hors vague a légitimement un `ai_tool`
sans outil branché. Le registre §7–8 prévoit alias et `ui_only`, mais
aucun statut pour « proposition hors V2 ». Correction préalable, par le
**coordinateur** : le fichier registre (`registre-outils.json`, proposé
au registre §8, **absent du dépôt à ce jour**) et le contrôle
anti-doublon dans `build_matrix.py` (aujourd'hui aucun contrôle
`ai_tool`, vérifié) deviennent un lot nommé, **avant le premier
enregistrement B/D/E** — sans lui le gel P0-7 est une ligne citée, pas
une porte. Statuts registre : `branche`, `canonique_v2`,
`propose_hors_v2`, `alias`, `ui_only`, `deprecie`. Preuve reformulée :
**zéro `ai_tool` sans statut registre, zéro outil gelé sans id ou
hors-vague explicite** — dans les deux sens.

**Table B 432–475 complète** (propriétaire B, validation registre ;
groupée quand le geste est identique, discriminants hors `ai_tool`) :

| Id(s) | `ai_tool` corrigé proposé | Statut / note |
|---|---|---|
| 432–440 | `yourcut.color_update` | existant, section en champ séparé |
| 441–443, 448 | `yourcut.color_update` | texte libre actuel supprimé, `sections.…` en champ séparé |
| 444 | `yourcut.color_update` (geste principal) | `color_pick` (pipette) : `propose_hors_v2`, pas un second `ai_tool` |
| 445 | `yourcut.color_update` | mode luma-only moteur à créer, noté hors `ai_tool` |
| 446 | `yourcut.color_update` + preset HSL | absorbé si B le prouve, sinon `propose_hors_v2` — B tranche, pas les deux |
| 447 | `yourcut.color_skin_detect` | lecture distincte, `propose_hors_v2` (pas absorbée par `color_update`) |
| 449 | `yourcut.color_update` (HSL hue_shift) | `color_replace` devient alias, verbe hors liste fermée |
| 450, 451 | noms actuels en alias | `propose_hors_v2`, pluriels à renommer au gel de leur vague |
| 452, 455 | `yourcut.lut_apply` | conforme |
| 453 | `yourcut.asset_import` (geste principal unique) | `lut_list` en champ secondaire, jamais « + » dans la cellule |
| 454 | `yourcut.lut_create` | `propose_hors_v2` |
| 456 | `yourcut.lut_probe` | gel §2 du plan |
| 457–459 | `yourcut.color_match_apply` | noms à point 458 absorbés, boucle côté plan |
| 460–466 | noms à point en alias | `propose_hors_v2` ou `ui_only`, un statut par id, B tranche |
| 467 | `yourcut.scope_probe` **sans gamut**, ou hors vague | la matrice dit « scope CIE absent » : inclure le gamut = développement moteur à chiffrer en lot, pas un renommage |
| 468–471 | `yourcut.scope_probe` | `kind=` hors `ai_tool`, gelé sans `gamut?` |
| 472 | à trancher B : `scope_probe` étendu ou `propose_hors_v2` | `hdr_monitoring_status` ne survit pas tel quel |
| 473 | `ui_only` (matériel/sonde) | `_plan` banni, aucun outil promis |
| 474 | `yourcut.color_update` | absorbé section HSL |
| 475 | `yourcut.color_chroma_denoise` | `propose_hors_v2` |

Extensions de sens `_probe` à écrire au registre : `scope_probe`
mesure une séquence rendue après D+B (§5), `lut_probe` compare ≥ 2
assets — sinon le prochain `_probe` hérite d'une sémantique floue.

**Tables D et E** (propriétaires D et E, même format) : D —
`template_catalog → template_list`, `template_render → template_apply`,
kinds d'opération internes jamais en `ai_tool`. E, au minimum les ids
que le plan recalcule : 771–773 → `render_create` (codec en
discriminant, pas trois outils), 819 → `project_create` nom nu
(arguments en champ séparé), 848 → `preset_create`, 876 →
`job_priority_set` (`job_set_priority` alias rejeté P0.5), 877 →
`render_estimate_time` (ETA pendant rendu = champ `eta_ms` de
`job_status`), 878 → `render_estimate_size` (`render_estimate` ambigu
scindé P0.1). **Quasi-homonymes** à lister au gel avec le discriminant
de description qui les distingue : `export_preview`/`preview_frame`/
`plan_preview`, `qa_catalog_list`/`effect_catalog`/`template_list`,
`preset_*`/`template_*`, `publish_metadata_generate`/futurs
`metadata_*`, `render_status`/`job_status`.

- **Preuve de fermeture** : contrôle anti-doublon vert sur la matrice
  entière (format, verbe, quasi-homonyme Jaro-Winkler ≥ 0,90, budget
  par enveloppe/palier), rapport de comptage par statut joint au gel ;
  fixtures minimales = les 8 P0 du registre §6.
- **Non-régression** : le contrôle tourne à chaque régénération de
  matrice ; un `ai_tool` en texte libre ou sans statut fait échouer
  la génération (exit ≠ 0), pas un avertissement.

## 4. Template — mapping réel et retour job

**Reproduction.** Les 6 Quantum réels (`index.json` vérifié) :
`title-royal-center`, `title-royal-chapter` (category `title`),
`lower-third-royal-glass`, `lower-third-royal-pill` (`lower-third`),
`outro-royal-cta`, `outro-royal-credits` (`outro`). L'enum du registre
(intro/outro/workflow/broadcast/genre) n'a ni `title` ni `lower-third` :
le mapping du plan §3.1 est donc impossible tel quel. Cause racine :
enum écrite avant l'inventaire.

**Correction** (D + registre) : `kind` = catégorie réelle du template,
enum gelée `title|lower_third|outro` pour les 6 Quantum, étendue
seulement par les catégories réelles des 8 moteur que D énumère
(id → kind/source pour les 14, table au gel ; catégories moteur non
revérifiées ici). `workflow/broadcast/genre` ne survivent que si un
template réel les porte ; les `genre_profile_*` sont `alias` /
`propose_hors_v2` tant qu'aucun template genre n'existe (création =
propriétaire, ids et nombre écrits, ou `kind=genre` retiré — pas de
liste vide présentée comme catalogue). `template_create/delete` :
statut et palier écrits au gel (§1), `propose_hors_v2` recommandé
jusqu'aux 6 rendus prouvés.

**Schéma gelé avec le retour, pas seulement l'appel** (D, coordinateur
pour le socle jobs) : `template_apply` retourne
`{job_id, output_asset_id réservé, status, pair_hash}` ; l'asset est
`pending` et non insérable tant que le job n'est pas `succeeded` après
`validate_render_result`, `failed/cancelled` = asset tombstone jamais
listé comme succès ; clé d'idempotence = hash du plan approuvé
(template_id + version + props + format/fps/durée), rejeu = même
job/asset, même clé avec paramètres différents = refus typé. Même
règle pour les trois routes de création de job : l'outil métier crée
un job typé sur le socle (`template_apply`, `render_batch_create` →
`{jobs:[{job_id, output_asset_id}]}` , `publish_create` →
`{publish_id, job_id?}` selon P1-10), `job_start` générique est réservé
aux kinds sans outil métier, annulation unique par `job_cancel`, scope
hérité de l'outil créateur (§6). Props : format de schéma versionné
`{name, type, required, default, min/max, enum, max_length, unit}` ;
durée demandée dans les bornes intrinsèques du template ou refus typé
`duration_out_of_range`, jamais clamp/stretch silencieux ; refus
template hostile (`.ectemplate`/Essential Graphics importé, props hors
bornes à la définition) aux mêmes refus typés que le preset hostile.

- **Preuve de fermeture** : table 14 templates au gel, schéma
  appel+retour+idempotence au registre, D §2.5/§3.5 réécrits dessus,
  delta D toujours +2 en V2.
- **Non-régression** (à l'implémentation D étape 5) : rejeu idempotent
  = un seul asset, job tué = aucun partiel insérable, durée hors bornes
  et template hostile refusés typés, lot annulé en entier.

## 5. Dépendances — une preuve flottants, E0 en deux temps

**Contradiction 1.** Plan §6.1 exige le même paramètre flottant écrit
via B et via D avec le même encodage hashé ; §6.4 recommande de
déprécier le kind `color` de `effect_add` vers `color_update`. Les deux
ne peuvent pas être la preuve. Correction (coordinateur + B/D,
arbitrage registre) : retenir la dépréciation (recommandée) **et**
réécrire la preuve en conséquence — test unitaire de l'encodeur commun
sur vecteurs partagés B/D/A, migration explicite des plans approuvés
(`gain_db`/`intensity` historiques), `effect_add(kind=color)` refusé
avec suggestion `color_update` après la bascule. Si au contraire une
sémantique couleur distincte est gardée, elle est écrite et bornée, et
la preuve croisée B/D reste — un seul des deux textes survit au gel.

**Inventaire de quantification** avant B0 et D étape 4 : propriétaire
coordinateur (règle), B/D/A produisent l'inventaire de leurs paramètres
(3 283 D + sections B + keyframes A) ; cas limites écrits : `-0 → 0`,
défaut omis = défaut explicite dans le hash, ordre des sections trié
canoniquement, hash sur la valeur métier quantifiée (milli-entiers,
exceptions listées par paramètre) et non sur la valeur moteur
(`lut_apply` intensity 0..1 → 0–200 moteur convertie après hash),
NaN/infini/hors bornes/perte de précision = refus typés.

**Invalidation avec l'ordre** source → D → B → `scope_probe` → export
E : version/hash de la sortie D stockés dans l'état du clip ; modifier
la pile D invalide mesure B, aperçu et export ; modifier la couleur B
invalide mesure et export ; un asset template inséré comme clip suit le
même ordre. `scope_probe` et l'export refusent ou re-mesurent un état
périmé, jamais ne le lisent comme courant.

**E0 en deux temps** (coordinateur + E) : E0a prouve les routes sur
timeline nue dès que le socle le permet (ne bloque pas la vague E) ;
E0b re-prouve au moins une route sur montage réel avec effets D +
couleur B **avant E7** (branchement `render_create`), pas avant tout E.
Socle jobs : propriétaire unique **E** (C en est client, pas
co-propriétaire), séquencé avant D étape 5 puisque `template_apply`
en dépend (§4) ; la preuve E0a ne vaut pas branchement, le store E1
est re-prouvé sur les mêmes routes.

- **Preuve de fermeture** : texte unique flottants/dépréciation au gel,
  inventaire et cas limites écrits avant B0, invalidation écrite dans
  B/D/E et la synthèse, séquence E0a/E0b et propriétaire jobs uniques.
- **Non-régression** : vecteurs d'encodage partagés en test des trois
  côtés, frame exportée E comparée à la mesure B sur le même montage
  (écart borné écrit), modification D après mesure = re-mesure forcée
  testée.

## 6. Approbation renforcée — les noms classés un par un

**Cause racine.** Le critère du plan §6.5 (envoi externe, visibilité
publique ou destruction = renforcée) n'est appliqué qu'à
`publish_create/cancel` ; `scopes.py` classe aujourd'hui 38 outils
(5 renforcés : `asset_import`, `render_create`, `voice_generate`,
`export_interchange`, `project_create`) et tout nouvel outil non classé
y entrerait par défaut ou pas du tout. Critère étendu à geler :
**envoi externe, visibilité publique, destruction, installation de
code tiers, frontière fichier entrant, coût/modèle externe, ou
réordonnancement du travail d'autrui = renforcée** ; production de
fichier interne au projet = write/plan + job journalisé ; lecture sans
effet = read. Classification proposée des 5 B + 2 D + 19 E + 4 hors
séquence, plus `share_link_create` et les installations
marketplace/plugins de l'enveloppe §2 (registre/coordinateur, B/D/E
appliquent dans `scopes.py` au lot qui enregistre) :

| Classe | Outils |
|---|---|
| read / aucune | `scope_probe`, `lut_probe`, `lut_list`, `template_list`, `export_preview`, `render_estimate_size/time`, `preset_list`, `publish_list`, `publish_metrics_get`, `qa_check`, `qa_file_check`, `qa_catalog_list`, `system_encoder_list`, `integration_account_list` (aucun secret en sortie) |
| write / plan | `lut_apply`, `color_match_apply`, `template_apply`, `template_create`, `preset_create`, `job_priority_set` (projet courant ; renforcée si jobs d'un autre projet/utilisateur), `publish_update` (brouillon/non public), `publish_metadata_generate`, `thumbnail_generate` (modèle local ; externe/coût = renforcée ou refus) |
| write / renforcée | `template_delete`, `preset_delete`, `interchange_import` (comme `asset_import`), `render_batch_create` (comme `render_create`), `publish_create` dès `visibility=public`, programmé ou envoi réel, `publish_update` sur publication déjà publique/programmée, `publish_cancel`, `share_link_create` ; hors séquence : `marketplace_item_install`, `plugin_install/update/remove` |

`publish_create` sous P1-10 A (paquet préparé, envoi par l'utilisateur)
garde son nom mais le registre déclare le périmètre et le scope par
argument (`visibility`, envoi ou préparation) : même nom, effet
différent = scope déclaré différent, écrit au gel, pas seulement « le
nom ne change pas ». `render_create` renforcée reste comme exception
héritée gelée si le critère la classerait plan, dite comme telle.

- **Preuve de fermeture** : table ci-dessus validée au gel, chaque lot
  classe ses outils dans `scopes.py` à l'enregistrement, aucun outil
  du registre sans scope ni approbation.
- **Non-régression** : test d'exhaustivité registre ↔ `TOOL_SCOPES`/
  `TOOL_APPROVAL` (tout nom `branche/canonique_v2` présent des deux
  côtés, inconnu = refus fail-closed déjà en place dans `scopes.py`).

## 7. Fermeture globale et non vérifié

Le gel P0-7 peut être prononcé quand : composition et scénarios §1
écrits, allocation §2 prouvée par script, registre + contrôle §3 verts
sur la matrice entière, schéma template/job §4 gelé, textes uniques §5
et classification §6 au registre. Les décisions P0-9/P1-9/P1-10 restent
à Nlox : sans elles, les plans portent les lectures conditionnelles
écrites ci-dessus, aucun chiffre choisi en silence.

Non vérifié par ce plan : aucun code exécuté, aucun test relancé, aucun
rendu ; catégories des 8 templates moteur, deltas A +2 / C +3 et leurs
enveloppes, et constats techniques repris des plans (308 effets,
3 283 paramètres, routes `blocked`) non re-prouvés ici. Les mappings
`ai_tool` et la classification §6 sont des propositions à valider par
leurs propriétaires au gel, pas des noms en vigueur.
