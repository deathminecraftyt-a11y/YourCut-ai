# Contrat suppression silences IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/silence_cut_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun branchement
moteur/UI/MCP (le MCP reste la dernière étape). **Aucune analyse audio
réelle** : les segments de silence sont déclarés par l'appelant (détecteur
amont, IA ou humain). Contexte catalogue 1320 : lignes 619 (détection des
silences, moteur ffmpeg séparé existant) et 620 (suppression automatique,
`codee_non_prouvee` — proposition `pending_approval` jamais appliquée).
Ce prototype fixe le **contrat aperçu → approbation → application → undo**
qui manquait entre la proposition et un futur rendu.

## Ce qui est livré

Logique pure, bibliothèque standard uniquement, aucune E/S :

- `contract.py` — types, bornes, validation, erreurs typées
  (`SilenceCutError` avec `code` stable), rationnels exacts.
- `planner.py` — aperçu des coupes, relecture sérialisée par recalcul
  intégral, machine à états aperçu → appliqué → annulé.
- `tests/test_silence_cut_sim.py` — 22 tests unittest.

## Contrat

### Segments déclarés, marges rationnelles exactes

Tous les temps/marges sont des `Fraction` exactes : `int`, `Fraction` ou
chaîne `"3/20"` / `"0.15"` acceptés ; **`float` refusés** (inexacts),
booléens déguisés en nombres refusés, numérateur/dénominateur bornés à
10⁹ (anti-DoS). Source désignée par `asset_id` opaque (jamais un chemin).
Segment : `start_s`, `end_s`, `confidence` ∈ [0, 1], `source` ∈
{`declared`, `detector`, `manual`}.

Coupe d'un silence `[start, end)` :
`[start + margin_before_s, end − margin_after_s)` — `margin_before_s` est
le silence conservé après la parole précédente, `margin_after_s` celui
conservé avant la parole suivante. Défauts : marges 3/20 s, `min_silence_s`
1/2, `min_cut_s` 1/10, `min_keep_s` 1/10, `min_confidence` 4/5,
`max_removed_ratio` 9/10, `trim_edges=False`. Bornes : marges [0, 5] s,
durée (0, 86400] s, ≤ 10 000 segments ; hors bornes = refus, jamais clamp.

### Aperçu des coupes (rien n'est appliqué)

`preview_silence_cut(asset_id, duration_s, segments, params)` produit un
aperçu immuable : `cuts` (source + `dest_at_s`, position de la jonction
dans la nouvelle timeline), `keeps` (correspondance source → destination
complète), `skipped` avec raison stable, `removed_s` / `duration_after_s`
rationnels, bloc `units`, `applied: false`, empreinte SHA-256 canonique.
Sérialisation en `"num/den"` ; `validate_preview_dict` relit en
**recalculant intégralement** depuis les entrées embarquées : tout champ
en trop/manquant ou coupe retouchée est refusé (`apercu_divergent`).

Segments déclarés mais non coupés, jamais passés sous silence, par ordre
de précédence : `confiance_insuffisante`, `silence_trop_court`,
`bord_preserve` (silence en début/fin et `trim_edges=False` ; si
`trim_edges=True`, seule la marge côté parole est conservée),
`marges_absorbent` (coupe ≤ 0 ou < `min_cut_s`). Zéro segment = aperçu
no-op explicite.

### Refus fail-closed

Segments désordonnés, chevauchants **ou tangents** (fusion à la charge de
l'appelant, pas de fusion silencieuse), segment hors durée, résultat vide
(toute la timeline supprimée), ratio supprimé au-delà de
`max_removed_ratio`, fragment conservé créé < `min_keep_s` (refus plutôt
que fragmenter ou absorber la parole ; sans coupe, un clip très court
reste un no-op valide).

### Application et undo

`SilenceCutSession(preview)` revalide l'aperçu par recalcul (un aperçu
fabriqué à la main ne passe pas). `apply(approved, fingerprint)` exige
`approved is True` strict **et** l'empreinte exacte de l'aperçu revu ;
toute divergence laisse l'état inchangé. `undo(undo_token)` exige le jeton
émis à l'application et restaure la timeline d'origine (identité
source = destination). Double application, undo avant application, double
undo, jeton faux : refusés (`etat_invalide` / `jeton_undo_invalide`). Le
jeton est déterministe (dérivé de l'empreinte) : c'est un garde-fou de
cohérence du prototype, **pas** un secret ni une authentification.

## Preuves (exécutées le 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.silence_cut_sim.tests.test_silence_cut_sim -v
Ran 22 tests in 0.159s
OK
$ python3 -m py_compile yourcut/catalogue/silence_cut_sim/*.py yourcut/catalogue/silence_cut_sim/tests/*.py
PY_COMPILE_OK
```

Couverture : arithmétique exacte (silence [2,5), marges 3/20 → coupe
[43/20, 97/20), supprimé 27/10, durée après 73/10), correspondance
destination sur 2 coupes, entrées `"1/3"`/`"0.15"`, no-op, les 4 raisons
`skipped`, `trim_edges`, refus float/booléen/chemin/chevauchement/
tangence/désordre/hors durée/hors bornes/résultat vide/ratio/fragment
trop court/rationnel géant/> 10 000 segments, aller-retour sérialisé,
aperçu retouché refusé, apply sans approbation ou empreinte divergente
(état inchangé), undo restaure, machine à états. Passe critique
(adversariale) : 2 failles trouvées et corrigées avec tests — rationnels
géants non bornés, `min_keep_s` refusant un clip très court sans coupe.
`git status` limité à la zone : seul `yourcut/catalogue/silence_cut_sim/`
(+ ce document) est nouveau ; aucun commit/push.

## Non vérifiés / limites assumées

- Aucune analyse audio, aucun détecteur branché : la qualité des segments
  déclarés (seuil dB, VAD) est hors périmètre ; lignes 619/620 de la
  matrice restent `codee_non_prouvee` tant que proposition → plan approuvé
  → rendu réel + undo UI ne sont pas prouvés sur média réel.
- Aucun rendu, aucune timeline réelle modifiée, aucun branchement
  moteur/UI/MCP (MCP en dernière étape), aucun test sur appareil.
- Marges symétriques par défaut et seuils : valeurs de contrat à valider
  sur voix réelle (respirations, consonnes) avant tout usage produit.
- Ripple multi-pistes (sous-titres, marqueurs, autres pistes décalées par
  les coupes) non modélisé : l'aperçu ne couvre qu'une timeline unique.
