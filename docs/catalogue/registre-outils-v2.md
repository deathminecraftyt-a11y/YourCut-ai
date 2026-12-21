# Registre outils v2 — prototype (logique pure, aucun enregistrement MCP)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/registre_outils_v2/`
+ ce fichier. Sources : `qa-plan-corrections-qa-qa-bde.md` (§2, §4),
`plan-gel-noms-outils.md`, `plan-registre-outils.md`, prototypes
`registre_outils/` et `alias_outils/` (lus, non modifiés). Méthode :
root-cause-debugger (reproduction avant code, §1) + critic-loop (§8).

**Statut honnête** : prototype de validation en mémoire. Aucun outil
enregistré, aucun fichier registre JSON créé, `build_matrix.py` non
branché, aucun commit/push. Aucun scénario de plafond, aucun nom et
aucune décision Nlox (P0-7, P1-9 collaboration, P1-10 publication)
n'est gelé ici.

## 1. Reproduction des défauts v1 (exécutée avant codage)

| Défaut (QA) | Reproduction mesurée sur v1 |
|---|---|
| Statut inconnu ni rejeté ni compté (§2.1) | 121 entrées `propose_hors_v2` : `tool_count=0`, aucun `budget_exceeded` |
| `ui_only` sauté sans validation (§2) | `{"name":"pas un nom!!","status":"ui_only"}` → `ok=True` |
| Registre vide = tout passe (§2.5) | `validate_ai_tool_reference("yourcut.color_skin_probe", [], {})` → `ok=True` |
| Discriminant `asset_import` absent (§4) | `validate_call("asset_import", {})` et `{"kind":"video"}` → `ok=True` |
| `template_kind` rejeté, `kind=genre` accepté (§4) | `{"kind":"genre"}` ok ; `{"template_kind":"title"}` → `missing_discriminant` |
| Alias en double mécanisme (§2.2) | entrée `{"name":"color_nodes_set","status":"alias"}` → `plural_object` : les alias réels sont invalides comme entrées |

Cause racine commune : v1 valide des **noms**, pas des **entrées de
registre** — statut, palier, enregistrement et échéance n'existaient
pas comme champs, donc rien ne pouvait les contraindre.

## 2. Invariants statut × palier × registered × enveloppe

Énumération fermée, tout le reste = `unknown_status` (y compris
`alias`, `ui_only`, `canonique` nu, avec suggestion). Champs
obligatoires sans défaut (`missing_field`) : `name`, `status`,
`palier`, `enveloppe`, `proprietaire`, `registered` (bool strict).
Clé inconnue = `unknown_field` (une typo `echeance_revues` ne fait pas
disparaître l'échéance en silence). Entrée chaîne nue refusée.

| Statut | Palier | `registered` | Enveloppe | En plus |
|---|---|---|---|---|
| `branche` | `v2`\|`maturite` | `True` | non vide | — |
| `canonique_v2` | `v2` | `False` | non vide | `justification` |
| `canonique_maturite` | `maturite` | `False` | non vide | `justification` |
| `propose_hors_v2` | `hors` | `False` | `None` | `justification`, `echeance_revue` (§4) |
| `deprecie` | `hors` | `True`\|`False` | `None` | `remplacant` existant et canonique/branche |

Toute combinaison hors table = erreur `invariant_palier` /
`invariant_registered` / `invariant_enveloppe`, jamais un avertissement
et jamais un comptage « au choix » : `canonique_v2 + palier=hors`,
`branche + registered=false`, `canonique_v2 + registered=true` sont
tous rejetés. Le statut fait foi pour le comptage, le booléen doit
s'accorder avec lui.

Comptages : plafond dur 120 = `branche` + `canonique_v2` +
`canonique_maturite` + `deprecie` encore `registered`. Compteur V2 =
`branche` palier `v2` + `canonique_v2`. `mcp_names` = `branche` +
`deprecie registered` seuls.

Changement de sémantique assumé et nommé (QA §2.4) : un `deprecie`
encore `registered` compte au plafond et reste exposé ; le test v1
`test_ui_only_et_deprecie_hors_plafond` (entrée `deprecie` sans
`registered`, `tool_count=120` attendu) n'est **pas** portable tel quel
en v2 — ce n'est pas une non-régression, c'est le comportement corrigé.
Les tests v1 eux-mêmes restent verts, non modifiés (§9).

## 3. Alias : mécanisme unique

Un seul mécanisme survit, celui du prototype alias : table séparée
passée à `validate_registry_v2(entries, aliases=…)`, cible canonique
directe, arguments imposés = identité, conflit = refus, jamais exposé
au MCP. Le statut d'entrée `alias` est rejeté (§2). Durcissement v2 :
la cible doit être une entrée `branche`/`canonique_v2`/
`canonique_maturite` du registre — un alias vers `propose_hors_v2` ou
`deprecie` est `alias_target_unknown` (on ne cite pas un spéculatif ou
un mort par alias). `ui_only` n'est pas une entrée non plus : littéral
de matrice seulement, ce qui supprime le `continue` silencieux de v1.

## 4. Expiration `propose_hors_v2`

- `echeance_revue` (date ISO) obligatoire : absente =
  `missing_echeance_revue`, illisible = `invalid_echeance_revue`.
- `aujourd_hui` explicite obligatoire dès qu'un propose est présent
  (`expiration_unverifiable` sinon) : logique pure, pas d'horloge
  cachée, tests déterministes.
- Échéance passée = `propose_expired`, **erreur** : promouvoir en
  `canonique_*`, renouveler avec justification, ou retirer. Le jour
  même reste valide.
- Échéance à plus de 180 jours = `propose_deadline_too_far` (revue au
  moins semestrielle ; borne de prototype, à confirmer au gel — sans
  elle, une échéance à 10 ans recrée le parking illimité).
- Reste ouvert, dit : rien n'empêche de renouveler l'échéance à chaque
  revue ; un compteur de renouvellements ou un plafond de nombre de
  propose serait un arbitrage de gel, pas un défaut de ce prototype.

## 5. Registre vide fail-closed

`entries` absent/vide/illisible = `empty_registry`.
`validate_reference_v2` refuse toute référence sur registre vide ou
invalide, `ui_only` compris (`registry_invalid`) : le futur branchement
`build_matrix.py` ne peut pas être vert sur un registre fantôme.
Référence `deprecie` = `deprecated_tool` avec `remplacant` en
suggestion ; inconnue = `unknown_tool` ; alias = résolu par la table
unique avec arguments imposés fusionnés.

## 6. Discriminants requis (QA §4)

`validate_call_v2` = nom v1 + `REQUIRED_DISCRIMINANTS_V2` (base v1
conservée, trois lots QA ajoutés) :

- `asset_import(kind=video|audio|image|lut|subtitle|font)` obligatoire
  fermé — `kind=lut` (453) enfin tenu ; énumération de prototype, à
  confirmer par le propriétaire de l'import.
- `template_apply(template_kind=…)` : l'ancien `kind` = erreur nommée
  `discriminant_renamed` ; `template_kind ∈ {genre, workflow,
  broadcast}` refusé (absorption suspendue, aucun template réel ne les
  porte) ; catégories réelles non gelées ici (D les énumère). La
  suggestion v1 `template_apply(kind=genre, …)` des segments-valeurs
  genre est réécrite en renvoi `propose_hors_v2` — la correction de
  `VALUE_SEGMENTS` dans v1 reste au propriétaire de v1, hors zone.
- `color_denoise_update(kind=chroma|luma)` : le discriminant chroma
  (475) survit au renommage.
- Non tranché ici, signalé : `lut_probe` (lu en read par la QA B/D/E,
  absent du plan corrigé) doit mourir ou vivre par écrit chez B ;
  ce prototype ne le déclare pas.

## 7. Noms B validés et scénarios de plafond

Noms B (`B_VALIDATED_NAMES`, validés `is_new=True`, effet figé par
test) : `color_skin_probe` (read), `color_denoise_update`,
`color_sample_probe` (read), `color_node_update`, `color_layer_update`,
`color_skin_update`, `lut_list` (read), `lut_remove` (destructive),
`lut_export`, `color_scope_list` (read), `lut_diff_get` (read),
`color_match_apply`, `lut_apply`. Anciens noms rejetés par test :
`color_skin_detect`, `color_chroma_denoise`, `color_pick`,
`scope_read`, `lut_compare`, `color_match_shots`,
`publish_metrics_get` (pluriel ; `publish_metric_get` au singulier).
Valider un nom ne le gèle pas : gel = approbation P0-7.

Plafond : `scenario_report` rapporte le compteur V2 contre **70, 72 et
82** (marge et dépassement par scénario) sans en retenir aucun ; un
scénario ne devient contraignant que passé explicitement
(`scenario=70` → `budget_scenario_exceeded` au-delà), tout autre
chiffre = `unknown_scenario`. Le plafond dur 120 mord toujours.
**Écart de sources signalé, non tranché** : `plan-gel-noms-outils.md`
§5 annonce 70/72/**85** (72 + 13 collaboration), le plan corrigé et sa
QA parlent de 69/70/**82** ; 82 ≠ 72 + 13. Ce prototype rapporte
70/72/82 comme demandé et rejette 85 en scénario explicite tant que
l'écart n'est pas arbitré — présenter l'un des deux chiffres comme
acquis serait exactement le défaut corrigé par la QA.

## 8. Critic-loop

- « `branche` sans justification : un nouvel outil peut entrer par
  `branche` palier `maturite`. » Vrai dans ce prototype : `branche`
  suppose un branchement prouvé ailleurs (tests, scopes). Le contrôle
  registre ↔ `scopes.py`/`tools/list` réel reste à brancher hors zone ;
  sans lui, `registered=True` est déclaratif.
- « L'expiration se contourne par renouvellements. » Oui, §4 : borne
  de nombre/renouvellements = arbitrage de gel.
- « `validate_reference_v2` revalide tout le registre à chaque
  référence : O(n) par ligne de matrice. » Accepté pour un prototype
  pur ; le branchement matrice validera une fois et réutilisera le
  résultat (à faire hors zone, périmètre B/D/E d'abord selon QA §3 —
  la matrice entière compte 1 187 `ai_tool` distincts, hors de ce
  périmètre).
- « Énumérations `asset_import.kind` et `color_denoise_update.kind`
  inventées. » Assumé et écrit §6 : ce sont des propositions fermées à
  confirmer, pas des faits du code ; l'alternative (kind libre) ne
  tenait pas le discriminant.
- Qu'est-ce qui ferait échouer ceci chez l'utilisateur ? Un registre
  JSON rempli à la main sans ce contrôle branché : le prototype ne
  protège rien tant que `build_matrix.py` ne l'appelle pas en
  exit ≠ 0. C'est le lot suivant, hors zone.

## 9. Preuves exécutées (chiffres exacts)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.registre_outils_v2.test_registre_outils_v2
# Ran 25 tests — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.registre_outils.test_registre_outils \
  yourcut.catalogue.alias_outils.test_alias_outils \
  yourcut.catalogue.registre_outils_v2.test_registre_outils_v2
# Ran 79 tests — OK   (54 v1+alias inchangés + 25 v2)
```

Couverture v2 par défaut reproduit : statut inconnu ×121 rejeté,
`alias`/`ui_only`/`canonique` rejetés comme statuts, 8 combinaisons
incohérentes, champs obligatoires/typo/date illisible, deprecie
registered compté/exposé puis retiré, expiration (passée, jour même,
absente, trop loin, sans date), registre vide ×4 formes + référence
refusée même `ui_only`, alias résolu/ombre/cible propose refusée,
3 discriminants QA + suggestion genre réécrite, 13 noms B validés
avec effets + 7 anciens rejetés, scénarios 70/72/82 rapportés sur
compteur 71 (marge −1/+1/+11), scénario explicite contraignant, 85
rejeté, plafond 120 à 121 entrées.

## Non vérifié

- Aucun registre réel (JSON) construit, aucun branchement
  `build_matrix.py`, aucun contrôle contre `scopes.py`/`tools/list`
  du serveur MCP réel, aucun enregistrement.
- Énumérations de discriminants §6 et borne 180 jours §4 : propositions
  de prototype, propriétaires à confirmer.
- Écart 82 vs 85 (§7), `lut_probe` (§6), renouvellements propose (§4),
  décisions P0-7/P1-9/P1-10 : arbitrages ouverts, rien gelé ici.
- Fichiers hors zone non touchés ; aucun commit/push.
