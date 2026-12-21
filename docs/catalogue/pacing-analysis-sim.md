# Analyse du rythme de montage IA — prototype `pacing_analysis_sim`

Prototype **logique pure** (aucun média réel, aucune perception du contenu,
aucun branchement MCP/produit, aucun statut de matrice promu). Il ne duplique
ni marqueurs/chapitres, ni suppression de silences, ni auto-edit, ni beat-sync,
ni scènes/silences, ni vitesse/ramp : il analyse seulement, de façon
déclarative, le **rythme/pacing** d'un montage déjà décrit par l'hôte, et
propose des ajustements **jamais appliqués**.

Code : `yourcut/catalogue/pacing_analysis_sim/contract.py`
(`analyze_pacing(request) -> dict`, `PacingAnalysisError` avec `.code`).

## Entrées (déclarées par l'hôte seulement)

Schéma `yourcut.pacing_analysis.request.v1`, champs fermés :

- `asset_id` / `project_id` (optionnels) : identifiants opaques
  `[A-Za-z0-9][A-Za-z0-9._-]*`, 64 caractères max, `..` refusé — aucun chemin.
- `shots` : 1 à 2000 plans `{shot_id, start_ms, duration_ms, kind?, label?}`.
  Millisecondes **entières strictes** (`type is int` : booléens et flottants,
  même entiers ou NaN, refusés), durée 1 ms à 4 h, timeline ≤ 24 h.
  `kind` fermé : `plan_large`, `plan_moyen`, `gros_plan`, `insert`, `ecran`,
  `animation`, `autre`. `label` ≤ 80 caractères, sans contrôle/format
  Unicode ni séparateur de chemin.
- `declared_gaps` (optionnel) : doit correspondre **exactement** aux trous
  réels (avant le premier plan depuis 0, et entre plans). Trou non déclaré →
  `UNDECLARED_GAP` ; trou déclaré sans trou réel → `GAP_MISMATCH`.
- `markers` (optionnel, ≤ 256) : `{marker_id, at_ms, kind?}`, triés,
  dans la timeline ; `kind` fermé : `chapitre`, `temps_fort`, `respiration`,
  `transition`. Un marqueur dans un trou déclaré produit un avertissement,
  pas un refus.
- `target` : exactement un de :
  - `profile` fermé : `short_dynamique`, `tutoriel`, `documentaire`,
    `clip_musical` (bornes indicatives ci-dessous, **à valider par Nlox**) ;
  - `bounds` explicites strictes : `min_shot_ms`, `max_shot_ms`,
    `min_cuts_per_minute_milli`, `max_cuts_per_minute_milli`
    (coupes/minute × 1000, entier exact), min ≤ max vérifié.

| Profil | Plan min | Plan max | Coupes/min |
|---|---|---|---|
| `short_dynamique` | 300 ms | 3 500 ms | 18–90 |
| `tutoriel` | 2 000 ms | 12 000 ms | 5–30 |
| `documentaire` | 2 500 ms | 20 000 ms | 3–24 |
| `clip_musical` | 250 ms | 4 000 ms | 15–120 |

## Refus nommés (fail-closed, aucun résultat partiel)

`INVALID_SCHEMA`, `INVALID_REQUEST`, `UNKNOWN_FIELD`, `FORBIDDEN_FIELD`
(`path`, `url`, `delete`, `remove`, `supprimer`, `apply`, `auto_apply`,
`execute`, `publish`… à n'importe quel niveau déclaré), `INVALID_NUMBER`,
`OUT_OF_BOUNDS`, `INVALID_ID`, `INVALID_LABEL`, `DUPLICATE_SHOT_ID`,
`DUPLICATE_MARKER_ID`, `NON_MONOTONE_ORDER` (débuts non strictement
croissants ou marqueurs non triés — jamais de tri silencieux),
`SHOT_OVERLAP`, `UNDECLARED_GAP`, `GAP_MISMATCH`, `UNKNOWN_PROFILE`,
`UNKNOWN_SHOT_KIND`, `UNKNOWN_MARKER_KIND`, `INVALID_TARGET`,
`MARKER_OUT_OF_TIMELINE`, `OUTPUT_TOO_LARGE`.

## Calculs exacts et déterministes

Aucun flottant dans les décisions : entiers et rationnels exacts
(`fractions.Fraction`). Chaque ratio de sortie est `{num, den, display}` :
rationnel réduit + affichage dérivé, arrondi **half-up à 3 décimales**,
jamais utilisé pour décider.

- `stats` : nombre de plans, durée timeline (0 → fin du dernier plan, trous
  inclus), durée des plans seuls, durée/nombre de trous déclarés, marqueurs,
  coupes (= plans − 1), moyenne et médiane des durées de plans (moyenne
  **hors trous**), min/max et leurs effectifs, coupes/minute exactes
  (= coupes × 60 000 / durée timeline, **trous inclus**).
- `distribution` : tranches fermées `[0,500)`, `[500,1000)`, `[1000,2000)`,
  `[2000,4000)`, `[4000,8000)`, `[8000,15000)`, `[15000,∞)` ms, effectifs
  et parts exactes.
- `profile_gap` : plans dans/hors bornes, part dans les bornes, statut
  moyenne et coupes/minute (`below_target` / `in_target` / `above_target`).
- `segments` : runs consécutifs `trop_lent` (> max) / `trop_rapide` (< min) ;
  un trou déclaré casse un segment. Ids par segment bornés à 20.
- `warnings` triés par `(start_ms, code, shot_id)` : `SHOT_TOO_LONG`,
  `SHOT_TOO_SHORT`, `DECLARED_GAP`, `MARKER_IN_GAP`,
  `CUTS_PER_MINUTE_OUT_OF_TARGET`. Clés uniformes.
- `recommendations` triées de même, **proposition seulement**
  (`applied: false`, `requires_human_approval: true` sur chacune) :
  `raccourcir_a_revoir`, `decouper_a_revoir` (durée > 2 × max),
  `allonger_a_revoir`, `revoir_densite_coupes` (direction augmenter/réduire).
  Aucun plan n'est désigné pour suppression ; aucune action d'application
  n'existe dans le contrat. Toute modification future exige plan exact +
  aperçu + approbation humaine.

Bornes anti-abus : avertissements ≤ 200, recommandations ≤ 200,
segments ≤ 100, sortie JSON ≤ 256 Kio ; toute troncature est signalée
(`truncated: true`) avec le **total réel**. Idempotent, sans mutation
de l'entrée, résultat isolé des profils internes.

## Preuves

Depuis la racine du dépôt :

```bash
python3 -m unittest yourcut.catalogue.pacing_analysis_sim.tests.test_pacing_analysis_sim -v
python3 -m py_compile yourcut/catalogue/pacing_analysis_sim/contract.py \
  yourcut/catalogue/pacing_analysis_sim/__init__.py \
  yourcut/catalogue/pacing_analysis_sim/__main__.py \
  yourcut/catalogue/pacing_analysis_sim/tests/test_pacing_analysis_sim.py
python3 -m yourcut.catalogue.pacing_analysis_sim   # démo JSON rejouable
```

## Limites / non-vérifiés

- Aucun média réel lu, aucune détection de plans/scènes, aucune perception
  du contenu : les durées sont celles déclarées par l'hôte, non vérifiées.
- Bornes des 4 profils = propositions indicatives, à valider par Nlox ;
  les bornes explicites ne sont pas contrôlées en cohérence croisée
  (un couple plan/coupes-minute impossible donne des avertissements, pas un refus).
- Aucun branchement produit/MCP (le MCP Quantum unique reste la toute
  dernière étape), aucune coupe appliquée, aucun statut de matrice promu.
