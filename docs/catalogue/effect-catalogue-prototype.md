# Prototype catalogue d'effets généré — logique pure (intégration D)

- **Statut** : prototype de logique pure, 2026-12-21, selon
  `integration-d.md` §2.1-2.2 (étape 1 du §3, sans le générateur).
  **EffectCraft non touché, aucun outil MCP enregistré, aucun commit,
  aucun rendu.** Le registre est **injecté** par l'appelant : ce
  prototype ne lit aucun fichier et ne connaît pas le vrai registre.
- **Zone exclusive** : `yourcut/catalogue/effect_catalogue/`
  (`catalogue.py`, `fixtures_308.py`, `test_effect_catalogue.py`,
  `__init__.py`) + ce document.

## Ce qui est implémenté

| Règle integration-d | Implémentation |
|---|---|
| §2.1 catalogue généré, fermé | `parse_registry(raw)` : liste d'effets, `{"effects": [...], "version": ...}`, ou texte/bytes JSON de ces formes. Ids `ec.<catégorie>.<nom>` uniques, triés ; erreurs structurelles (id invalide/en double, paramètre sans id/en double, registre vide/illisible, `gpu`/`status`/`params` mal typés) = échec fermé, catalogue `None`, codes stables (`duplicate_effect_id`, `invalid_json`…) |
| §2.2 types logiques fermés | `number` (bornes + quantification milli par défaut, `quantization`/`step` du registre si plus fine), `integer`, `boolean`, `enum` (options du registre), `color` (3-4 canaux 0..1), `point` ([x, y] bornés). Alias de registre normalisés (`float/slider→number`, `popup→enum`, `checkbox→boolean`…) |
| §2.2 paliers P1/P2/P3 | **P1** paramètre simple borné avec défaut valide → effet `writable`. **P2** référence de calque/fichier, expression, analyse à cache, tracking, roto/masque, courbe/dégradé/texte non modélisés, type inconnu, bornes/défaut/options absents ou invalides → paramètre listé avec `refusal_code` + motif, effet `read_only`. **P3** effet `status: partial` : ses paramètres simples passent P3, effet `conditional`, exposable seulement si ses `limits` déclarées sont acquittées ; partiel **sans** limites déclarées = `read_only` (`partial_limits_missing`). Un P2 dans un partiel domine : effet P2 |
| §2.1 pagination compacte bornée | `list_effects(category, query, gpu_only, tier, writable_only, page=1, page_size=50)` : fiches compactes seulement (`id, name, category, category_slug, gpu, tier, exposure, writable, param_count` — jamais `params`), `page_size` 1..100, détail complet par `get_effect(id)` uniquement. Réponse mesurée sur fixtures : page de 50 = 10 008 octets JSON |
| Refus honnêtes, pas de clamp | `invalid_page`, `invalid_page_size` (308 refusé), `page_out_of_range`, `unknown_category` (liste les connues), `unknown_tier`, `invalid_filter`, `invalid_query` (>128 car.), `unknown_effect` (+ suggestion proche), `unknown_param`, `invalid_type` (un booléen n'est pas un entier), `out_of_bounds`, `invalid_enum`, `invalid_color`, `invalid_point`, `not_quantized`, `not_writable_p2` (motifs joints, même params vides), `p3_limits_not_acknowledged` (limites jointes). Aucune exception sur entrée illisible |
| §2.2 validation des params | `validate_params(id, params, acknowledge_limits=False, apply_defaults=True)` : toutes les erreurs listées d'un coup, échec fermé (`normalized` vide si une erreur), défauts du registre appliqués côté hôte, `apply_defaults=False` pour une mise à jour partielle type `effect.set_params` |

API pure (aucune E/S) : `parse_registry`, `classify_param`,
`Catalogue.summary/list_effects/get_effect/validate_params`.
Résultats typés `ParseResult/Page/DetailResult/ParamsResult` avec
`ok`, `errors` (`Issue(code, message, path)`), sérialisables en dict.

## Fixtures 308 synthétiques

`fixtures_308.synthetic_registry()` : 308 effets **inventés**
(`Synthetic Effect NNN`, `ec.<catégorie>.synth_NNN`, 14 catégories +
`sim`), miroir de forme seulement du §1 (280 GPU, 1 partiel
`ec.sim.ccparticleworld` — seul id repris du plan, limites
synthétiques). Distribution déterministe : 2 paramètres simples par
effet, + `layer_ref` tous les 17e (18), + type inconnu tous les 29e
(10) → **effets P1=279, P2=28, P3=1 ; 644 paramètres (P1=614, P2=28,
P3=2) ; refus `layer_reference`×18, `unknown_param_type`×10**.
`small_registry()` couvre à la main les 6 types P1, les motifs P2
principaux, P3 avec/sans limites et l'effet sans paramètre.

Ces comptes sont ceux des fixtures, **pas** du registre réel
(308 effets / 3 283 paramètres) : le compte P1/P2 réel reste le
livrable du générateur branché sur EffectCraft (étape 1 complète).

## Tests (preuve exécutée)

```
python3 -m unittest yourcut.catalogue.effect_catalogue.test_effect_catalogue -v
# Ran 23 tests — OK
```

Couverture : parse 308 (ids uniques, résumé exact, formes liste/JSON,
tri), pagination (couverture 7 pages sans recouvrement, dernière page
8, filtres catégorie slug/affichage/GPU/palier/writable/query, taille
JSON bornée, 11 refus de pagination), classification (6 types P1,
motifs P2 par paramètre, P3 conditionnel et sans limites, 13 cas
limites de `classify_param`), validation params (défauts, normalisation,
6 erreurs simultanées échec fermé, quantification milli, suggestion
d'id, P2 refusé même vide, acquittement P3), refus de parse
(illisible, doublons, structure) et non-mutation du registre injecté.
Vérifié aussi par grep : aucun `open(`/`subprocess`/chemin EffectCraft
dans le paquet.

## Non vérifié / suite (hors prototype)

- **Registre réel non lu** : la forme injectée suppose des champs
  `id/name/category/gpu/status/limits/params[{id,type,min,max,default,
  options,quantization,unit}]`. L'adaptateur depuis
  `crates/effects/src/catalog.rs` / `docs/effects.md`, le test de
  fraîcheur et le compte P1/P2/P3 réel (3 283 paramètres) restent à
  faire — c'est lui qui dira si des types réels tombent en P2 à tort
  (ex. bornes absentes là où le registre Craft a une convention).
- Décisions integration-d §5 toujours ouvertes : quantification milli
  par défaut (retenue ici, exceptions par paramètre via
  `quantization`), P2 différé en bloc, comp hôte par clip.
- Aucun branchement : `effect_catalog` MCP, `effect.add` étendu,
  alias des 10 sémantiques, pile/presets, pont moteur et rendus
  (§3 étapes 2-8) non faits ; aucun statut matrice ne change.
