# Prototype — Contrat sélection des meilleurs moments IA (highlights)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/highlights_sim/` (`selection.py`, `fixtures.py`,
`__init__.py`, `tests/test_highlights.py`).
**Simulation logique pure, aucun câblage produit/MCP, aucun commit/push,
aucun média réel lu, aucune coupe appliquée.** Le MCP Quantum unique
reste la toute dernière étape ; rien ici ne le touche. Aucun statut de
la matrice 1320 n'est promu par ce prototype.

## Objet

Préparer un Short ou un extrait en sélectionnant, de façon déclarative
et explicable, les meilleurs moments parmi des segments **déjà scorés
par l'hôte**. Le prototype ne calcule aucun score depuis un vrai média,
n'analyse ni image ni son, et ne désigne aucun segment pour suppression
automatique : la sortie est une proposition seulement. Toute insertion
future dans une timeline exige plan exact + aperçu + approbation
humaine.

Zones voisines déjà couvertes, non dupliquées ici : auto-edit,
suppression de silences, résumé vidéo, storyboard, marqueurs/chapitres,
pacing, scènes/silences, transcription, diarisation.

## Contrat d'entrée (fail-closed)

Entrée JSON stricte à trois clés exactes : `actif`, `segments`,
`demande`. Toute violation lève `HighlightsRefusal` avec un `code`
nommé ; aucun résultat partiel n'est produit.

- **Actif** : `asset_id` opaque (lettres/chiffres/`_.:-`, 128 max,
  aucun chemin) et `duree_totale` exacte > 0.
- **Temps exacts uniquement** : `{"ms": entier}` ou
  `{"num": entier, "den": entier}` (secondes rationnelles). Les
  flottants sont refusés partout (`FLOTTANT_REFUSE`), les booléens
  déguisés en nombres aussi (`ENTIER_STRICT_REQUIS`). Borne : 7 jours.
- **Segments** (1 à 500) : `segment_id` unique, `debut` + exactement un
  de `fin`/`duree`, entièrement dans la durée totale ; `scores`
  déclarés par dimension fermée (`interet`, `clarte`, `emotion`,
  `action`), entiers 0..1000, au moins une dimension ; `signaux`
  fermés optionnels (`silence`, `visage`, `texte`, `beat`, sans
  identité ni biométrie, sans doublon) ; `label` optionnel ≤ 80
  caractères, sans caractère de contrôle ni chemin.
- **Chevauchements entre candidats** : refus
  (`SEGMENTS_CHEVAUCHANTS_NON_DECLARES`) sauf déclaration explicite
  `autoriser_candidats_chevauchants: true` (candidats alternatifs ; la
  sélection reste non chevauchante). Segments adjacents
  (`fin == debut`) : pas un chevauchement.
- **Demande fermée** : exactement un de `duree_cible` (exacte, ≤ durée
  totale) ou `profil` fermé (`short_15s`, `short_30s`, `short_60s`,
  `extrait_90s`, `extrait_180s`) ; `nombre_max_moments` 1..50 ;
  `duree_min_moment`/`duree_max_moment` cohérentes
  (0 < min ≤ max, min ≤ cible) ; `ecart_minimal` ≥ 0 ; `ordre_sortie`
  fermé (`chronologique` ou `score`) ; `ponderations` optionnelles par
  dimension fermée (entiers 0..1000, au moins une > 0 ; une dimension
  absente des pondérations vaut 0, une dimension absente des scores
  d'un segment vaut 0 — jamais de renormalisation qui récompenserait
  une déclaration partielle).
- **Refus nommés** : champs inconnus (`CHAMP_INCONNU`), champs
  interdits — chemins, URL, application automatique, publication,
  suppression, timeline, secrets, identité/biométrie
  (`CHAMP_INTERDIT`) —, identifiants dupliqués, hors durée, scores hors
  bornes, profils/ordres/signaux/dimensions inconnus, taille JSON
  > 262 144 octets, chaînes > 1024 caractères, entiers démesurés,
  imbrication > 10 niveaux, types non JSON.

Confiance de toutes les données déclarées : **`declare_non_verifie`**.
Les scores ne sont ni mesurés ni calibrés par ce prototype.

## Algorithme (glouton déterministe documenté)

1. Éligibilité : durée dans [`duree_min_moment`, `duree_max_moment`] et
   score pondéré > 0 (moyenne pondérée exacte, rationnel).
2. Classement par **densité de score pondéré par seconde** décroissante
   (rationnel exact), départage : score pondéré décroissant, début
   croissant, fin croissante, `segment_id` croissant.
3. Parcours dans cet ordre : un segment est retenu s'il respecte le
   nombre max de moments, le non-chevauchement et l'écart minimal
   vis-à-vis des déjà retenus, et s'il tient dans la durée cible
   restante — **jamais de dépassement silencieux de la cible**.
4. La sélection finale est maximale au sens de l'inclusion pour cet
   ordre de parcours (aucun segment écarté ne pourrait être ajouté
   sans violer une contrainte), mais le glouton **ne prouve ni
   l'optimalité globale ni l'impossibilité d'atteindre la cible**. Si
   la cible n'est pas atteinte, la sortie le dit honnêtement
   (`cible_atteinte: false`, durée réellement sélectionnée, écart
   exact, avertissement) sans inventer de contenu.

## Sortie (proposition seulement)

- `moments` dans l'ordre demandé, chacun avec début/fin/durée exacts
  (fraction de secondes + `ms_exact` si entier, sinon `null`), scores
  et signaux déclarés, score pondéré et densité exacts, rang de
  densité, et raisons fermées bornées (≤ 6 : dimensions fortes
  ≥ 750 déclarées, signaux déclarés, ou `score_pondere_declare`).
- Totaux recalculés exactement : durée totale sélectionnée, écart à la
  cible, score total pondéré, nombre de moments.
- `ecartes` : chaque segment non retenu compté dans exactement un
  motif fermé, par précédence déterministe — `duree_hors_bornes`,
  `score_pondere_nul`, `limite_nombre_moments`,
  `chevauchement_avec_selection`, `ecart_minimal_insuffisant`,
  `depasse_duree_restante` — avec détails bornés à 100 entrées,
  `details_total` réel et `details_tronques` signalé.
- `avertissements` bornés (candidats chevauchants déclarés, segments
  inéligibles, cible non atteinte par le glouton).
- `manifeste` non rendu : `rendu`, `timeline_modifiee`,
  `application_automatique`, `publication` et
  `suppression_automatique` tous à `false` ;
  `exige_avant_insertion: [plan_exact, apercu, approbation_humaine]`.
- Idempotence (même entrée, même sortie, JSON-sérialisable) et
  non-mutation des entrées, toutes deux testées.

## Preuves

Depuis la racine du dépôt :

```bash
python3 -m unittest yourcut.catalogue.highlights_sim.tests.test_highlights -v
python3 -m py_compile yourcut/catalogue/highlights_sim/selection.py \
  yourcut/catalogue/highlights_sim/fixtures.py \
  yourcut/catalogue/highlights_sim/tests/test_highlights.py
python3 -m yourcut.catalogue.highlights_sim.fixtures
```

Résultats et failles de la passe critic-loop : voir le rapport de
mission. La fixture `exemple_short_30s` (scores inventés pour
l'exemple) sélectionne `seg-pic` + `seg-final` = 30 s exactes.

## Limites / non-vérifiés

- Aucun média réel, aucun score mesuré ou calibré, aucune qualité de
  « meilleur moment » démontrée : la pertinence dépend entièrement des
  scores déclarés par l'hôte et des pondérations choisies.
- Algorithme glouton : pas d'optimalité globale prouvée, pas de preuve
  d'impossibilité quand la cible n'est pas atteinte (un exact borné
  resterait à concevoir si le produit l'exige).
- Aucun branchement produit, timeline, rendu, publication ou MCP ;
  aucun test sur appareil réel ; aucun statut matrice promu.
