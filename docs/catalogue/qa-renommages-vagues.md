# QA renommages d'outils — vagues A–D (validation, aucun enregistrement)

Date : 2026-12-21. Zone exclusive : ce fichier. Sources lues :
`reconciliation-outils-vagues.md` (§2–§4), `plan-registre-outils.md`
(§2–§5), `registre-outils-prototype.md`, `integration-b/c/d.md` (sémantique
des outils), prototype `yourcut/catalogue/registre_outils/` **en lecture
seule**. Méthode : critic-loop (passe adversariale en §5).
**Aucun outil enregistré, aucun code touché, aucun commit.**

## 1. Verdict en une ligne

Les **8 canoniques proposés passent tous** le validateur prototype
(`validate_tool_name(..., existing=EXISTING_TOOLS, is_new=True)`, effet
conforme à la vague) et le registre cumulatif A–D (50) est **OK sans
erreur**. En revanche, **7 anciens noms sur 8 sont rejetés, pas 8** :
`audio_dialogue_restore` est accepté par le prototype (voir §3.6) — le
renommage reste recommandé, mais pour une raison de gouvernance des
verbes, pas parce que le prototype le rejette. Séquence 38 → 50 → 72 →
85 (collab) recomptée et sans collision, **à condition** de corriger
`publish_metrics_get` → `publish_metric_get` (sinon le registre à 72 a
1 erreur, §4).

## 2. Preuves exécutées (lecture seule)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.registre_outils.test_registre_outils
# Ran 31 tests — OK
```

- Validation unitaire des 8 anciens + 8 canoniques + 4 conformes A–D
  (`text_update`, `clip_speed_set`, `lut_list`, `lut_apply` : tous OK,
  effets write/write/read/read) + variantes (`template_apply`,
  `audio_ducking_automation[_update]`, `publish_metric[s]_get`).
- `validate_registry` sur registres cumulatifs construits en mémoire
  (38 `branche` + nouveaux `canonique` avec justification et effet
  déduit du verbe) : 50 OK, 72 OK seulement avec `publish_metric_get`,
  85 OK avec les 13 collaboration (§4).
- Unicité/collisions : A–D = 12 noms, E = 22, collab = 13, aucun doublon
  interne, aucune collision avec les 38 existants (38 uniques, 15
  hérités gelés).
- Non-enregistrement vérifié par grep : aucun des 16 noms (8 anciens,
  8 canoniques) n'apparaît dans `yourcut/mcp/` ni `yourcut/core/`.

## 3. Verdict par nom (8 non conformes → canoniques)

| # | Ancien (vague) | Prototype sur l'ancien | Canonique | Prototype | Effet | Verdict QA |
|---|---|---|---|---|---|---|
| 1 | `scope_read` (B) | rejeté `verb_not_closed` | `color_scope_list` | OK, verbe `list` | read | **Validé, réserve sémantique** (§3.1) |
| 2 | `lut_compare` (B) | rejeté `verb_not_closed` | `lut_diff_get` | OK, verbe `get` | read | **Validé** |
| 3 | `color_match_shots` (B) | rejeté `verb_not_closed` | `color_match_apply` | OK, verbe `apply` | write | **Validé** |
| 4 | `audio_meters_read` (C) | rejeté `verb_not_closed` + `plural_object` | `audio_meter_list` | OK, verbe `list` | read | **Validé** |
| 5 | `audio_ducking` (C) | rejeté `verb_not_closed` | `audio_ducking_create` | OK, verbe `create` | write | **Validé** |
| 6 | `audio_dialogue_restore` (C) | **accepté** (verbe `restore`) | `audio_dialogue_restore_create` | OK, verbe `create` | write | **Validé, divergence prototype/réconciliation** (§3.6) |
| 7 | `template_catalog` (D) | rejeté `verb_not_closed`, suggestion `_list` | `template_list` | OK, verbe `list` | read | **Validé** |
| 8 | `template_render` (D) | rejeté `verb_not_closed` | `template_render_create` | OK, verbe `create` | write | **Validé contre `template_apply`** (§3.8) |

### 3.1 `scope_read` → `color_scope_list` — validé, maillon faible

Le renommage lève les deux défauts signalés (`read` hors liste,
ambiguïté scopes OAuth) et le domaine couleur devient visible. Réserve
critic-loop : la sortie B1 est une mesure numérique d'un instant
(colonnes/peaks bornés), pas évidemment une « collection filtrable »
au sens `_list` du plan §3 ; `color_scope_get` et `color_scope_probe`
passent aussi le validateur. Le choix `_list` ne se défend que si la
description gelée dit « série de mesures » (colonnes = collection).
Arbitrage de gel à expliciter, compteur inchangé dans les trois cas.

### 3.2 `lut_compare` → `lut_diff_get` — validé

Sortie B2 = un résultat de comparaison (delta moyen/max sur ≥2 assets) :
`_get` (un objet résultat) est plus juste que `_list`. `diff` n'est pas
dans les abréviations bannies et dit le caractère chiffré mieux que
`compare`. Aucun avertissement quasi-homonyme contre les 38 + A–D
(Jaro-Winkler vs `lut_list` = 0,850 < 0,90).

### 3.3 `color_match_shots` → `color_match_apply` — validé

`apply` = application d'opérations (plan §3), sémantique B3 mono-clip
contre référence : le pluriel `shots` promettait un multi-plans que le
moteur ne fait pas (boucle côté plan). Le canonique ne promet plus que
ce qui est prouvable.

### 3.4 `audio_meters_read` → `audio_meter_list` — validé

Cas le plus net : double rejet de l'ancien, et la sémantique C1 est
littéralement une série de fenêtres paginée (`max_windows` ≤ 600,
`offset_ms`) = collection `_list`, objet singulier `meter`.

### 3.5 `audio_ducking` → `audio_ducking_create` — validé

Lancement de job produisant un nouvel asset = `_create` au sens exact
du plan §3 (« création d'un objet ou lancement d'un job »). Le kind de
job interne `audio_ducking` peut rester inchangé : kind ≠ nom d'outil.

### 3.6 `audio_dialogue_restore` → `audio_dialogue_restore_create` — validé, divergence à trancher

**Divergence mesurée** : la réconciliation (§4) déclare `restore` hors
liste fermée — vrai dans le plan §3 d'origine. Mais le prototype a
ajouté `restore` (avec `install`/`duplicate`) à sa liste fermée, justifié
par le plan §5.5 (`project_archive_restore` : restauration d'archive,
artefact différent d'un `create`). Résultat : le prototype **accepte**
`audio_dialogue_restore` tel quel (write), et accepte aussi le
canonique en `_create`.

Le renommage reste le bon choix, par la règle d'ajout de verbe du plan
§3 : pour un job de restauration audio (nouvel asset, approbation plan,
mêmes annotations que `audio_ducking_create`), `restore` ne change ni
annotations ni scope par rapport à `create` — la justification
« archive » ne s'y transfère pas. Deux gels possibles, un seul à
écrire : (a) canonique `audio_dialogue_restore_create` et `restore`
réservé aux archives ; (b) garder `audio_dialogue_restore` en assumant
`restore` comme verbe métier audio au registre. QA recommande (a),
cohérent avec C2. Tant que le gel n'est pas écrit, ne pas affirmer
« 8/8 rejetés par le prototype » : c'est 7/8.

### 3.7 `template_catalog` → `template_list` — validé

Le prototype suggère lui-même `_list`, et le plan §5.5 nomme déjà
`template_list` : le renommage **consomme ce slot**, il ne s'y ajoute
pas (ne pas recompter la famille templates §5.5 par-dessus D).
Vigilance future mesurée : `template_delete` (§5.5) déclenchera un
avertissement quasi-homonyme (JW 0,916 vs `template_list`) — frère de
famille admis, descriptions avec exemples obligatoires, comme pour
`preset_list`/`effect_catalog` (JW 0,689/0,584 : risque sémantique,
pas orthographique).

### 3.8 `template_render` → `template_render_create` — validé contre `template_apply`

L'arbitrage laissé ouvert par la réconciliation se tranche par la
sémantique D : l'outil produit un asset via job (`output_asset_id`
alloué, props bornées), il n'applique rien à la timeline.
`template_apply` du plan §5.5 exige un discriminant `kind`
(intro/outro/workflow/broadcast/genre — présent dans
`REQUIRED_DISCRIMINANTS` du prototype) que l'outil D n'a pas.
Donc `template_render_create` pour D ; si un vrai
`template_apply(kind=…)` arrive plus tard, les deux coexistent sans
collision (JW 0,834), descriptions différenciées obligatoires.

### Hors des 8, vérifiés au passage

- `audio_ducking_automation` (C4 différé) : rejeté ; la forme
  `audio_ducking_automation_update` proposée passe (write). Hors
  compteur tant que C4 n'est pas décidé.
- Conformes A–D inchangés confirmés par le prototype :
  `text_update`, `clip_speed_set`, `lut_list`, `lut_apply`.

## 4. Séquence 38 → 72, collaboration 85 — recomptée

| Étape | Delta | Cumul | `validate_registry` |
|---|---:|---:|---|
| Base existante | — | 38 | 15 avertissements `legacy_frozen` attendus |
| A (`text_update`, `clip_speed_set`) | +2 | 40 | — |
| B (dont 3 renommés §3.1–3.3) | +5 | 45 | — |
| C (3 renommés §3.4–3.6) | +3 | 48 | — |
| D (2 renommés §3.7–3.8) | +2 | **50** | **OK, 0 erreur** (6 avert. quasi-homonymes, tous entre existants/familles) |
| E strict (export 10 + publication 7 + QA 3) | +20 | 70 | voir réserve ci-dessous |
| + `system_capability_list`, `integration_account_list` | +2 | **72** | **OK seulement avec `publish_metric_get`** |
| + collaboration 13 (§5.3 du plan) | +13 | **85** | **OK, 0 erreur** (13 avert. quasi-homonymes) |

Réserves qui conditionnent ces chiffres (reprises et précisées) :

1. **`publish_metrics_get` casse le registre à 72** : le prototype le
   rejette (`plural_object`, suggestion `metric`), comme il rejetait
   `audio_meters_read`. La réconciliation le signalait comme « réserve » ;
   mesuré ici, c'est une **erreur**, pas un avertissement. Avec
   `publish_metric_get` : 72 et 85 passent sans erreur. Alternative :
   exception pluriel assumée au registre + amendement du prototype —
   à écrire, pas à supposer.
2. Le 72 exact reste une construction conditionnelle (B = +5 avec
   `lut_compare`/`lut_diff_get` gardé, familles E rattachées à la
   vague, 2 outils système/intégration inclus, publication non
   `ui_only`) ; sans les 2 outils, 70. Le 85 suppose en plus les
   13 collaboration branchés (`share_link_create` déjà dedans, ne pas
   le recompter en vague F), toujours sous maturité ~103 et plafond
   dur 120.
3. `template_list` (§3.7) est le slot §5.5 : un futur
   `template_apply/create/delete` ajouterait +3 au-delà de ces cumuls,
   pas dedans.

## 5. Critic-loop — attaques contre cette QA

- **« Le prototype valide ses propres hypothèses. »** Vrai en partie :
  il encode le plan, donc « passe le prototype » ≠ « bon nom pour une
  IA appelante ». C'est pourquoi chaque verdict §3 est aussi jugé sur
  la sémantique de vague (sortie, job, discriminant), et §3.1/§3.6
  gardent une réserve explicite.
- **« `restore` accepté rend le renommage n°6 inutile. »** Non : sans
  gel écrit, deux listes de verbes coexistent (plan §3 vs prototype)
  et le prochain nom en `_restore` héritera de l'ambiguïté. Le coût
  du renommage avant enregistrement est une ligne ; après, une rupture
  d'API MCP.
- **« Les avertissements quasi-homonymes sont ignorés. »** Ils sont
  comptés (6 à 50, 8 à 72, 13 à 85) et aucun ne concerne un des
  8 canoniques contre les 38 + A–D ; le risque réel est sémantique
  (`template_list`/`preset_list`/`effect_catalog`/`qa_catalog_list`),
  mitigé par exemples d'appel dans les descriptions au branchement —
  non vérifiable ici, aucun outil n'étant enregistré.
- **Qu'est-ce qui ferait échouer ceci chez l'utilisateur ?** Un gel
  P0-7 qui recopierait `publish_metrics_get` ou laisserait `restore`
  sans périmètre, puis un compteur docstring faux à la première vague
  branchée. Mitigations : geler les 8 canoniques + `publish_metric_get`
  + le périmètre de `restore` en une décision, recompter le registre
  réel à chaque atterrissage de vague.

## 6. Non vérifié

- Base 38 reprise de `EXISTING_TOOLS` du prototype (registre lu dans le
  code le 2026-12-21 selon le plan) : serveur MCP réel non exercé,
  `scopes.py` non relu ; si le registre réel a bougé, resynchroniser.
- Aucun nom n'est gelé ni enregistré par cette QA : gel = arbitrage
  coordinateur/Nlox (P0-7), enregistrement = branchement par vague
  prouvée, MCP Quantum unique en toute dernière étape.
- Choix IA réel entre quasi-homonymes non testé (pas de descriptions
  d'outils à tester tant que rien n'est branché).
