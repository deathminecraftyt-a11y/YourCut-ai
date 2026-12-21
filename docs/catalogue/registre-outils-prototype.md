# Prototype du registre canonique des outils — validation pure des noms

- **Statut** : prototype de logique pure, 2026-12-21, selon
  `plan-registre-outils.md`. **Aucun outil enregistré dans le MCP, aucun
  commit, `server.py` non touché.** Le gel et les arbitrages §9 du plan
  restent en vigueur.
- **Zone** : `yourcut/catalogue/registre_outils/` (`validation.py`,
  `fixtures_p0.py`, `test_registre_outils.py`, `__init__.py`) + ce document.

## Ce qui est implémenté

| Règle du plan | Implémentation |
|---|---|
| §2 plat, un seul point | `not_flat` pour `collab.comment_create`, `publish.youtube`… ; nom nu ou `yourcut.<nom>` acceptés ; texte libre/slash/paramètres/majuscules = `format` |
| §2 objet singulier | `plural_object` (`jobs_*`, `projects_*`), exceptions `captions/series/news/canvas/lens/atlas` |
| §3 verbe final, liste fermée | `verb_not_closed` + suggestion (`audit→check`, `status→get`, `estimate→estimate_size\|estimate_time`…) ; verbes composés `estimate_size/time` ; effet déduit du verbe (`read/write/destructive`) |
| §2/§8 bannis | `manage/handle/process/do/run/plan` (`banned_segment`), abréviations `qc/dam/mgmt/db/intl/a11y`, lexique français + suffixes `-ise/-isation` (`french_segment`) |
| §1.2/§8.4 valeurs ≠ outils | `value_as_tool` avec suggestion famille+argument (`export_mp4 → render_create(container=mp4)`, `publish_youtube → publish_create(platform=youtube)`, rôles, genres, standards, codecs, formats) |
| §8.3 quasi-homonymes | empreinte normalisée (préfixe retiré, point→underscore, singularisation, synonymes `qc→qa`, tri des segments) = erreur ; Jaro-Winkler ≥ 0,90 = erreur si même verbe + même nombre de segments, sinon avertissement (voir écart ci-dessous) |
| §4 plafond dur 120 | `budget_exceeded` si `branche + canonique > 120` ; `ui_only`/`deprecie` hors plafond |
| §2 hérités gelés | `EXISTING_TOOLS` (38) et `FROZEN_LEGACY` (15 non conformes : `qa_report`, `render_status`, `job_status`, `effect_catalog`, `transition_catalog`, `audio_waveform`, `preview_frame`, `preview_contact_sheet`, `project_snapshot`, `effect_add`, `export_interchange`, `plan_preview`, `captions_get/update`, `timeline_apply_operations`) : valides avec avertissement `legacy_frozen`, rejetés si proposés comme nouveaux (`legacy_frozen_reused`) |
| §6/P0.6 discriminants | `validate_call` : `missing_discriminant`/`invalid_discriminant` (`qa_check{kind,phase}`, `collab_review_create{target_type}`, `publish_create{platform}`, `marketplace_item_*{kind}`…) |
| §7/§8.1 alias et `ai_tool` | `validate_ai_tool_reference` : nom du registre, alias connu (résolu, jamais enregistré) ou `ui_only` ; sinon `unknown_tool`. `validate_registry(aliases=…)` rejette `alias_shadow` et `alias_target_unknown` |
| §8.6/§8.8 | nouvel outil sans justification = `missing_justification` ; effet déclaré ≠ effet du verbe = `effect_mismatch` ; > 3 domaines = avertissement `semantic_overload` |

API pure (aucune E/S, aucune exception sur entrée illisible) :
`validate_tool_name(name, existing=(), aliases=(), is_new=False)`,
`validate_registry(entries, aliases=None)`, `validate_call(name, arguments)`,
`validate_ai_tool_reference(value, registry_names, aliases)`,
`fingerprint`, `jaro_winkler`, `normalize_name`, `split_verb`.
Résultats : `ValidationResult`/`RegistryResult` avec `ok`, `errors`/`warnings`
(`Issue(code, message, suggestion)`), `verb`, `effect`, `is_legacy_frozen`.

## Fixtures des 8 P0

`fixtures_p0.py` : pour chaque P0 du §6, noms canoniques acceptés, noms
proposés rejetés avec le code attendu, alias sémantiques du §7 (forme valide
mais absorbée : `captions_export`, `compatibility_check`, `job_eta_get`… —
le validateur de noms ne peut pas les rejeter, c'est la matrice qui résout),
et appels avec/sans discriminant. Exécutées par `TestFixturesP0`.

## Écart assumé vs le plan §8.3 (critic-loop, mesuré)

Jaro-Winkler ≥ 0,90 en erreur littérale rejette les noms canoniques du plan
lui-même, mesuré : `render_estimate_size`/`render_estimate_time` = 0,960
(résolution P0.1), `project_archive_create`/`_restore` = 0,956,
`share_link_create`/`_revoke` = 0,929, `render_create`/`render_batch_create`
= 0,906. Donc : empreinte égale = erreur ; JW ≥ 0,90 avec même verbe final et
même nombre de segments (variante typo/pluriel/-ise, ex. `projct_create`) =
erreur ; JW ≥ 0,90 sinon = avertissement `quasi_homonym_warning` (frère de
famille admis, choix IA à surveiller — 21 avertissements sur les 38 existants).

Autres limites assumées :

- Absorption sémantique non détectable par le nom seul (`captions_export`,
  `collab_comment_create` forme valide) : relève des alias/matrice, pas d'ici.
- Lexique français = liste fermée ASCII ; un mot français absent de la liste
  passe. `transition`/`dossier` exclus (mots anglais valides), `-ise` limité
  à des radicaux connus (pas de faux positif sur `noise`).
- Verbes `install`/`duplicate`/`restore` ajoutés à la liste fermée : le plan
  les propose lui-même (§5.5) et leur effet/scope diffère du générique.
- `validate_call` ne juge que les discriminants connus, pas le schéma complet.

## Tests

```
python3 -m unittest yourcut.catalogue.registre_outils.test_registre_outils -v
# Ran 31 tests — OK
```

Couverture : format plat/texte libre, verbe fermé et effets, bannis
manage/plan/français/abréviations, suffixes valeurs avec suggestions,
singulier, empreinte + Jaro-Winkler (valeur connue martha/marhta = 0,961),
frères canoniques en avertissement, 38 existants valides, gelés signalés et
non réutilisables, plafond 120/121, `ui_only` hors plafond, justification,
alias, discriminants, référence `ai_tool`, les 8 fixtures P0.

## Non vérifié / suite (hors prototype)

- Branchement dans `docs/catalogue/build_matrix.py` et fichier registre
  `registre-outils.json` (§8) : non faits, en attente des arbitrages §9.
- Aucun outil proposé n'est branché, enregistré ni testé dans le MCP réel.
- Les 38 noms existants sont repris du plan §2 (registre lu dans le code le
  2026-12-21) ; si le registre réel a bougé depuis, resynchroniser
  `EXISTING_TOOLS`/`FROZEN_LEGACY`.
