# Plan B-roll IA — contrat déclaratif (prototype logique pure)

Prototype `yourcut/catalogue/broll_plan_sim/` : associer des segments de
script/voix **déclarés par l'hôte** à des besoins visuels fermés et à des
assets candidats **opaques déjà décrits**. Aucune recherche web, aucune
génération, aucun fichier lu, aucun média réel, aucune insertion timeline.
Sortie = **proposition seule** (manifeste non rendu) ; une insertion future
exigerait plan exact + aperçu + approbation humaine. Confiance :
« déclaré non vérifié » — rien n'est prouvé ici, pas même une licence
déclarée `license_verified: true` par l'hôte.

Ne duplique ni le storyboard, ni la génération image/vidéo, ni le gate
assets libres musique/B-roll, ni l'auto-edit : c'est uniquement le plan
d'affectation déclaratif, en amont de toute insertion.

## Entrées hôte (fermées, bornées)

- `segments` (1 à 200, triés, sans chevauchement) : `segment_id` opaque,
  `start_ms`, `duration_ms` entiers exacts, `need_kind` fermé
  (`establishing_shot`, `close_up`, `process`, `people`, `object`,
  `environment`, `screen`, `diagram`), `orientation` fermée
  (`any`, `landscape`, `portrait`, `square`).
- `assets` (0 à 500) : `asset_id` opaque, `kind` fermé (`video`,
  `still_image`, `animation`), `visual_kind` fermé, `duration_ms` et
  dimensions déclarées, `license` fermée (`cc0`, `public_domain`, `cc_by`,
  `cc_by_sa`, `cc_by_nc`, `proprietary_licensed`, `unknown`),
  `license_verified` booléen strict, `matches` bornés
  (`segment_id` + `relevance_permille` 0–1000 déclarée par segment).

## Demande IA (fermée)

`min_broll_ms` / `max_broll_ms` (100–60 000, max ≥ min),
`target_coverage_permille` exact (0–1000), `max_reuse_per_asset` (1–20),
`license_policy` fermée, `allow_multiple_per_segment` booléen strict
(défaut métier : un asset par besoin au plus).

Politiques licence : `strict_verified` (licence connue, commerciale admise
— `cc_by_nc` exclu — et vérifiée déclarée), `declared_only` (connue
déclarée, vérifiée ou non), `allow_unknown_declared` (inconnue tolérée avec
avertissement fermé). Un asset refusé pour licence est **nommé** dans
`rejections` avec un code fermé, jamais utilisé en silence.

## Affectation déterministe explicable

Par segment dans l'ordre temporel : candidats triés par pertinence
déclarée décroissante, tie-break stable `asset_id` croissant. Filtres
nommés : pertinence nulle, asset déjà dans le segment, `visual_kind`
différent, orientation incompatible (dérivée des dimensions déclarées),
réutilisation maximale atteinte, couverture sous `min_broll_ms`.
Couverture d'une affectation : `min(reste du segment, durée asset,
max_broll_ms)`, jamais sous le minimum. Chaque affectation porte des
raisons fermées. Les segments sans candidat ou partiellement couverts sont
signalés honnêtement (`uncovered` + raison fermée), jamais masqués.

Couverture recalculée exactement en millisecondes ; `target_met` comparé
en arithmétique exacte (`couvert × 1000 ≥ cible × total`), pas sur le
permille tronqué affiché. Affectation gloutonne explicable, **pas**
optimale globale : un asset très pertinent mais court peut passer avant un
asset plus couvrant — limite assumée et documentée.

## Sortie proposition seulement

`status: proposal_only`, `rendered: false`, `timeline_modified: false`,
`insertion_requires: [exact_plan, preview, human_approval]`,
`yourcut_credit_required: false` (aucun crédit YourCut/Quantum imposé ;
crédit asset listé uniquement si la licence déclarée l'exige : `cc_by`,
`cc_by_sa`, `cc_by_nc`). Avertissements fermés bornés (licence non
vérifiée/inconnue déclarée, réutilisation, segments non couverts,
couverture sous cible). Listes de sortie bornées à 100 avec totaux et
`truncated` ; si tronqué, `plan_complete_for_review: false`.

## Fail-closed

Champs inconnus ou interdits nommés (`generate`, `auto_insert`, `url`,
`path`, `search`, `render`…), identifiants non opaques (chemin/URL),
booléens déguisés en entiers, flottants ambigus, chevauchements, segments
non triés, doublons, `matches` vers un segment inconnu, durées incohérentes
(max < min), bornes anti-abus dépassées : refus nommé
(`status: refused`, codes fermés), **aucun plan partiel**. Une clé libre
d'attaquant n'est jamais échoée dans les erreurs. Idempotence et
non-mutation des entrées testées ; lecture seule, pas de copie profonde
(entrée cyclique refusée sans plantage).

## Preuves

```bash
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.broll_plan_sim.tests.test_broll_plan_sim
python3 -m py_compile yourcut/catalogue/broll_plan_sim/*.py \
  yourcut/catalogue/broll_plan_sim/tests/*.py
python3 -m yourcut.catalogue.broll_plan_sim   # démo rejouable
```

## Limites / non-vérifiés

Prototype logique pure : aucun média, aucune licence, aucune pertinence
réels vérifiés ; pas de recherche d'assets, pas de génération, pas
d'insertion, pas de MCP, pas de produit. Greedy non optimal (ci-dessus).
Aucun statut de la matrice 1320 n'est promu par ce prototype.
