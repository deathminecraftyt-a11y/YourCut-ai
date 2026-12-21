# Plan de gel des noms d'outils — P0-7 (prêt à approuver, aucun enregistrement)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier, dans
`~/workspace/YourCut-ai`. Sources intégrées : `qa-renommages-vagues.md`
(verdicts mesurés, séquence recomptée), `reconciliation-outils-vagues.md`,
`plan-registre-outils.md` (§2–§9), `registre-outils-prototype.md`,
`alias-outils-prototype.md`, `decisions-nlox-v2.md` (P0-7, P1-9/10/11),
`qa-integration-bde.md` (§2–§3). Méthode : critic-loop (§7).

**Statut honnête** : ce document est le plan de gel prêt à valider. Il ne
gèle rien par lui-même et **n'enregistre aucun outil** : le gel devient
effectif à l'approbation P0-7 (coordinateur/Nlox), l'enregistrement se
fait ensuite vague par vague prouvée, et le MCP `yourcut.*` rejoint le
MCP Quantum unique en toute dernière étape. Aucun commit.

## 1. Décisions intégrées au gel proposé

Convention (plan §2–§3) : plat `yourcut.<objet singulier>[_<qualificatif>]_<verbe final>`
de la liste fermée, anglais US, `_plan`/`_manage`/suffixes-valeurs bannis,
une valeur (format, codec, plateforme…) = un argument `enum`, jamais un
outil. Sur cette base, le gel proposé retient :

1. **Les 8 canoniques A–D** du tableau §2 (remplacent les 8 noms non
   conformes des vagues B/C/D, avant tout branchement).
2. **`publish_metric_get` au singulier** (§3) : `publish_metrics_get`
   est rejeté, pas toléré en exception.
3. **`restore` réservé aux archives** (§4) : verbe final admis
   uniquement pour restaurer une archive ; la restauration audio est un
   job `_create`.
4. **Séquence 50 → 72 → 85** (§5), avec ses conditions écrites : ce sont
   des paliers conditionnels recomptés, pas des promesses.
5. **Alias de migration jamais exposés au MCP** (§6) : résolution
   matrice/docs seulement, aucun alias enregistré comme outil.

## 2. Les 8 canoniques A–D

Vérifiés par `qa-renommages-vagues.md` §3 (prototype + sémantique de
vague) et revérifiés en lecture seule pour ce plan (§8) :

| # | Ancien (vague) | Canonique gelé proposé | Effet | Raison courte |
|---|---|---|---|---|
| 1 | `scope_read` (B) | `color_scope_list` | read | `read` hors liste, ambiguïté scopes OAuth ; domaine couleur visible ; description gelée = « série de mesures » (colonnes/peaks), sinon rouvrir `_get` (§9.4) |
| 2 | `lut_compare` (B) | `lut_diff_get` | read | un objet résultat chiffré (delta), pas une collection |
| 3 | `color_match_shots` (B) | `color_match_apply` | write | verbe final, singulier ; mono-clip contre référence, le pluriel promettait un multi-plans non prouvé |
| 4 | `audio_meters_read` (C) | `audio_meter_list` | read | double défaut (verbe + pluriel) ; série de fenêtres paginée = collection |
| 5 | `audio_ducking` (C) | `audio_ducking_create` | write | lancement de job = `_create` ; le kind de job interne peut garder son nom (kind ≠ outil) |
| 6 | `audio_dialogue_restore` (C) | `audio_dialogue_restore_create` | write | job produisant un nouvel asset, mêmes annotations/scope que n°5 ; `restore` devient qualificatif (§4) |
| 7 | `template_catalog` (D) | `template_list` | read | consomme le slot `template_list` du plan §5.5, ne s'y ajoute pas |
| 8 | `template_render` (D) | `template_render_create` | write | produit un asset via job ; ≠ `template_apply(kind=…)` du plan §5.5 (discriminant absent de D) ; coexistence future possible, descriptions différenciées obligatoires |

Conformes A–D inchangés, confirmés au passage : `text_update`,
`clip_speed_set` (A), `lut_list`, `lut_apply` (B). Hors compteur tant
que C4 n'est pas décidé : `audio_ducking_automation` rejeté, forme
conforme `audio_ducking_automation_update`.

Précision d'exactitude : **7 anciens noms sur 8 sont rejetés par le
prototype, pas 8** — `audio_dialogue_restore` est accepté tel quel
(verbe `restore` ajouté par le prototype, §4). Le renommage n°6 se
justifie par la gouvernance des verbes, pas par un rejet mesuré. Ne pas
écrire « 8/8 rejetés » dans les documents de vague.

## 3. `publish_metric_get` — singulier, sans exception

- Le nom du plan §5.2, `publish_metrics_get`, est **rejeté** par le
  prototype (`plural_object`, suggestion `metric`), comme l'était
  `audio_meters_read` : c'est une erreur de registre, pas un
  avertissement (QA §4.1). Avec `publish_metric_get`, les registres à
  72 et 85 passent sans erreur ; avec le pluriel, le registre à 72 a
  1 erreur.
- Gel proposé : **`publish_metric_get(publish_id)`**, read. Le pluriel
  vit dans le résultat (plusieurs métriques), pas dans l'objet.
- Propagation à faire hors de cette zone, après approbation :
  `plan-registre-outils.md` §5.2 (2 occurrences), fixtures/prototypes
  qui recopieraient le pluriel, documents de vague E. Tant que ce n'est
  pas fait, les sources se contredisent et ce plan fait foi pour le gel.
- Alias de migration : `publish_metrics_get → publish_metric_get` (§6).

## 4. `restore` — archives seulement

Règle de gel proposée, en une phrase : **le verbe final `_restore`
n'est admis que si l'objet restauré est une archive** (forme
`*_archive_restore`, ex. `project_archive_restore` du plan §5.5, où la
restauration recrée un projet depuis une archive — artefact et scope
différents d'un `_create` générique). Tout autre usage prend le verbe
générique de son effet réel :

- restauration audio/vidéo produisant un nouvel asset → `_create`
  (`audio_dialogue_restore_create`, n°6) ;
- restauration d'un état d'interface ou d'une disposition → pas un
  outil MCP par défaut (`ui_only`), sinon `_update`/`_set` justifié ;
- restauration sélective depuis un snapshot → arguments
  (`selective=[…]`, `mode=…`) des outils archive du plan §5.5, pas un
  verbe nouveau (`backup_restore_selective` reste un alias à résoudre,
  pas un canonique).

**Écart mesuré à corriger avant de prétendre la règle appliquée** : le
prototype actuel accepte `restore` sans restriction d'objet —
`audio_dialogue_restore` et même `ui_layout_restore` passent le
validateur (revérifié §8). Le gel doit donc inclure, dans la zone du
prototype registre (pas ici) : restriction du verbe `restore` aux
objets `archive`/`*_archive`, avec tests de non-régression
(`project_archive_restore` OK ; `audio_dialogue_restore`,
`ui_layout_restore` rejetés avec suggestion `_create`/`ui_only`).
Même vigilance pour les verbes voisins ajoutés par le prototype
(`install`, `duplicate`) : périmètre écrit au registre, pas implicite.

## 5. Séquence 50 → 72 → 85 (conditions comprises)

Base : 38 outils existants (registre lu dans le code le 2026-12-21
selon le plan ; à resynchroniser sur le serveur réel à chaque
atterrissage, §9.9). Avertissements quasi-homonymes comptés par la QA :
6 à 50, 8 à 72, 13 à 85 — aucun ne concerne les 8 canoniques contre
les 38 + A–D ; frères de famille admis, exemples d'appel obligatoires
dans les descriptions au branchement.

| Étape | Delta | Cumul | Conditions du chiffre |
|---|---:|---:|---|
| Base existante | — | 38 | 15 hérités gelés signalés par le prototype (voir écart §9.1) |
| A : `text_update`, `clip_speed_set` | +2 | 40 | `transition_set`/`keyframe_set` déjà comptés, delta 0 |
| B : 5 nouveaux dont 3 renommés (§2 n°1–3) | +5 | 45 | B = +5, pas +4 : `lut_diff_get` gardé (id 456) ; `color_update` étendu delta 0. Si `lut_diff_get` tombe : −1 sur toute la suite |
| C : 3 renommés (§2 n°4–6) | +3 | 48 | C4 (`audio_ducking_automation_update`, stems, temps réel) hors compteur |
| D : 2 renommés (§2 n°7–8) | +2 | **50** | `template_list` = slot §5.5 consommé ; kinds d'opération internes D (`effect.set_params`…) ≠ outils, delta 0 |
| E strict : export/rendu/jobs 10 noms, publication 7 (dont `publish_metric_get`), QA 3 | +20 | 70 | familles du plan §5.1/§5.2/§5.4 rattachées à E ; publication branchée IA (pas `ui_only`, sinon −7 et `integration_account_list` sans objet, cumul ~64–65) |
| + `system_capability_list`, `integration_account_list` | +2 | **72** | le 72 exact exige ces 2 outils système/intégration ; sans eux, annoncer **70**. Le « ~72 » d'origine du plan ne comptait pas A–D : c'est une réallocation du budget V2, pas une somme de sources |
| + collaboration 13 (plan §5.3) | +13 | **85** | seulement si P1-9 branche la collaboration en groupe opt-in (défaut recommandé : `ui_only` d'abord, palier 72). `share_link_create` est déjà dans les 13 : ne pas le recompter en vague F |

Bornes : 85 reste sous la maturité ~103 et le plafond dur 120 du plan
§4 (le « ~102 » du plan §9.2 est un écart d'une unité à corriger).
Hors de ces paliers, à budgéter séparément et jamais en silence :
`template_apply`/`template_create`/`template_delete` futurs (+3),
marketplace/plugins (P1-11), familles archive/bibliothèque/
automatisation du plan §5.5, C4 audio. L'allocation des +12 A–D dans
les enveloppes de maturité du plan §4 reste à ventiler (§9.10).

## 6. Alias — migration sans exposition

Table de migration de ce gel (9 lignes, aucun argument imposé) :

| Alias (ancien nom) | Canonique | Origine |
|---|---|---|
| `scope_read` | `color_scope_list` | vague B |
| `lut_compare` | `lut_diff_get` | vague B |
| `color_match_shots` | `color_match_apply` | vague B |
| `audio_meters_read` | `audio_meter_list` | vague C |
| `audio_ducking` | `audio_ducking_create` | vague C |
| `audio_dialogue_restore` | `audio_dialogue_restore_create` | vague C |
| `template_catalog` | `template_list` | vague D |
| `template_render` | `template_render_create` | vague D |
| `publish_metrics_get` | `publish_metric_get` | plan §5.2 |

Règles (plan §7 + prototype alias, 23 tests) :

- **Jamais un outil MCP** : une IA ne voit que les canoniques ;
  exposition d'un alias = erreur (`alias_exposed_mcp`), pas d'ombre
  (`alias_shadow`), pas de chaîne ni de cycle, cible canonique directe
  existante au registre, sinon refus typé — on ne crée jamais d'outil
  en résolvant un alias.
- **Arguments imposés = identité de l'alias** quand il y en a
  (ex. `qc_montage → qa_check{kind:edit}`) ; conflit avec l'appel =
  refus, jamais d'écrasement silencieux. Les 9 lignes ci-dessus n'en
  imposent aucun.
- **`alias_incomplet` bloque** : discriminant requis absent de
  l'origine (phase, `target_type`, `format`…) = résolution refusée, on
  ne devine pas (fixtures P0 : `render_estimate`, `checklist`).
- **Portée réelle ici** : aucun des 9 anciens noms n'a été enregistré
  ni livré (grep `yourcut/mcp` + `yourcut/core` vide, §8) ; ce sont
  donc des alias de **matrice/docs** pour résoudre les `ai_tool` des
  `spec.json` et signaler les écarts, pas des alias de compatibilité
  runtime. La réécriture mécanique des `spec.json` se fait après
  approbation, en une passe scriptée vérifiée par diff ; un alias sans
  usage après réécriture est supprimé. Si un branchement runtime de la
  table est un jour voulu, il devra exiger `table.ok` avant tout usage
  (limite assumée du prototype).
- Les noms matrice fantômes signalés par `qa-integration-bde.md` §2
  (`lut_import`, `scope_histogram/waveform/vectorscope/parade`,
  `color_gamut_check`, `color_selective_correction`…) doivent recevoir
  leur ligne d'alias ou leur renommage dans la même passe, sinon le
  contrôle anti-doublon les signalera comme outils manquants.

## 7. Critic-loop — attaques contre ce plan

- **« Le prototype valide ses propres hypothèses. »** Vrai en partie :
  il encode le plan. D'où les verdicts aussi jugés sur la sémantique
  (sortie, job, discriminant) et les réserves écrites (§2 n°1, §4).
  Le choix réel d'une IA entre quasi-homonymes (`template_list` /
  `preset_list` / `effect_catalog` / `qa_catalog_list`) reste non
  testé : pas de descriptions d'outils tant que rien n'est branché.
- **« `restore` accepté rend le renommage n°6 inutile. »** Non : sans
  périmètre écrit, deux listes de verbes coexistent (plan §3 vs
  prototype) et le prochain `_restore` hérite de l'ambiguïté. Avant
  enregistrement, le coût est une ligne ; après, une rupture d'API.
  Mais la règle « archives seulement » n'est **pas encore appliquée**
  par le prototype (§4) : la présenter comme en vigueur serait faux.
- **« 72/85 sont fabriqués. »** Assumé et écrit (§5) : les sources
  disent ~72 ; le 72 exact exige les 2 outils système/intégration, le
  85 exige P1-9 en opt-in. Présenter 72 ou 85 sans leurs conditions
  serait le défaut que ce plan corrige.
- **« Les alias perpétuent les mauvais noms. »** Ils ne sont jamais
  exposés, servent à auditer sans réécriture aveugle, et disparaissent
  après réécriture mécanique (§6). Le risque inverse — renommer en
  silence dans les `spec.json` — est pire.
- **Qu'est-ce qui ferait échouer ceci chez l'utilisateur ?** Un gel
  qui recopierait `publish_metrics_get`, laisserait `restore` sans
  périmètre, ou figerait un compteur docstring faux à la première
  vague branchée. Mitigations : les trois points sont tranchés ici en
  une décision, compteur recompté sur le registre réel à chaque
  atterrissage, exemples d'appel par famille dans les descriptions.

## 8. Preuves exécutées pour ce plan (lecture seule)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.registre_outils.test_registre_outils \
  yourcut.catalogue.alias_outils.test_alias_outils
# Ran 54 tests — OK
```

- Validation unitaire revérifiée : les 8 canoniques + `publish_metric_get`
  passent (`is_new=True`, effets conformes §2) ; `publish_metrics_get`
  rejeté `plural_object` ; `audio_dialogue_restore` et
  `ui_layout_restore` **acceptés** (écart §4) ; `project_archive_restore`
  accepté ; base prototype = 38 noms uniques.
- Non-enregistrement vérifié par grep : aucun des 9 canoniques
  (8 + `publish_metric_get`) dans `yourcut/mcp/` ni `yourcut/core/`.
- Registres cumulatifs 50/72/85 : preuves de `qa-renommages-vagues.md`
  §2/§4 (validate_registry OK, 0 erreur, avec `publish_metric_get`),
  non recalculées ici.

## 9. Décisions restantes (rapport)

Ce plan ne tranche pas les points suivants ; ils restent à
l'approbation P0-7 et aux arbitrages liés, par ordre de blocage :

1. **Approbation P0-7 elle-même** (option A recommandée : valider le
   plan + gel des enregistrements jusqu'au registre et au contrôle
   matrice) et ses **4 arbitrages inclus** : (a) `qa` contre `qc`
   (alias déprécié partout, agents 1–90 compris) ; (b) plafond dur
   120 / cible ~103 (corriger le « ~102 » du plan §9.2) ; (c) noms
   hérités gelés, pas renommés — **avec écart à harmoniser** : les
   décisions parlent de 7 noms sans verbe final, le prototype en
   signale 15 non conformes (`FROZEN_LEGACY`) ; une seule liste doit
   faire foi au registre ; (d) presets immuables
   (`preset_create`/`preset_delete`, pas d'`update`).
2. **Palier annoncé** : 72 avec les 2 outils système/intégration, ou
   70 honnête sans eux (§5) ; et confirmation que B garde
   `lut_diff_get` (+5), sinon séquence 49/71/84.
3. **P1-9 collaboration** (`ui_only` d'abord = palier 72, ou groupe
   opt-in = 85), **P1-10 publication** (envoi réel IA avec approbation
   renforcée, ou paquet préparé / `ui_only` = −7), **P1-11
   marketplace/plugins** (install de code tiers : opt-in renforcé ou
   `ui_only`). Aucun ne bloque le registre, tous changent les paliers.
4. **Description gelée de `color_scope_list`** : « série de mesures »
   assumée, ou réouverture vers `color_scope_get`/`color_scope_probe`
   (compteur inchangé dans les trois cas).
5. **Discriminant `preset_*`** : presets d'export immuables (§5.1) vs
   preset de pile d'effets (D) — même nom seulement avec `kind`
   déclaré, sinon renommage d'une des deux familles avant gel effectif.
6. **Familles futures hors paliers** : `template_apply/create/delete`
   (+3), `audio_ducking_automation_update` (C4), archive/bibliothèque/
   automatisation (§5.5) — propriétaire de vague et budget à assigner.
7. **Mise en place du registre** : fichier unique
   (`docs/catalogue/registre-outils.json` proposé), branchement du
   contrôle anti-doublon dans `build_matrix.py`, durée de vie des alias
   et moment de la réécriture mécanique des `spec.json` (passe
   scriptée + diff), traitement des noms matrice fantômes (§6).
8. **Corrections hors zone après approbation** : restriction
   `restore` du prototype + tests (§4), propagation de
   `publish_metric_get` dans le plan §5.2 et les fixtures (§3),
   correction du compteur B4 (« 5 nouveaux ») et mention du gel dans
   chaque plan de vague avant codage (`qa-integration-bde.md` §2–§3).
9. **Resynchronisation de la base 38** sur le serveur MCP réel et
   `scopes.py` avant le premier branchement, puis recomptage à chaque
   atterrissage de vague ; descriptions avec exemples d'appel par
   famille quasi-homonyme, à tester avec une vraie IA appelante.
10. **Ventilation budgétaire** des +12 A–D dans les enveloppes de
    maturité ~103 du plan §4 (export +9, publication +7, collaboration
    +13, QA +3, projet/archive +8, média/templates +10, audio/système
    +15) : plausible mais non prouvée par une allocation écrite.

## Non vérifié

- Serveur MCP réel non exercé, `scopes.py` non relu : base 38 et
  classifications reprises du plan/QA du 2026-12-21 ; des agents
  parallèles écrivent encore dans l'arbre.
- Aucun nom n'est gelé ni enregistré par ce document ; aucun code,
  aucun `spec.json`, aucun prototype touché ; aucun commit.
- Choix IA réel entre quasi-homonymes et descriptions d'outils : non
  testables tant que rien n'est branché.
