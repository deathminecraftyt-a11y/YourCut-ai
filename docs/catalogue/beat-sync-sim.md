# Contrat synchronisation musicale beat-sync IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/beat_sync_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte matrice 1320 : lignes 540 (détection des battements,
`yourcut.audio_beat_detect`), 541 (montage au rythme,
`yourcut.edit_cuts_on_beats`), 1115 (montage de clips musicaux) —
à créer côté moteur. Ce prototype définit **le contrat** entre l'IA
et le moteur avant tout branchement : ce qu'une proposition de
calage de coupes sur les beats contient, ce qui est refusé, et
pourquoi rien ne s'applique sans aperçu puis plan approuvé.

**Aucune analyse audio réelle** : aucun fichier, aucune forme
d'onde, aucun échantillon n'est lu. La grille de beats est
**déclarée** par l'appelant (méthode dans l'ensemble fermé
`manual`, `metadata`, `ai_declared`) ; une méthode
`audio_analysis`/`waveform` ou une clé `audio_path`/`waveform`/
`samples` est refusée comme inconnue. Le contrat valide la grille
déclarée et borne les coupes, il ne prouve jamais qu'elle
correspond à la musique réelle.

## Sémantique et exactitude

- Grille déclarée : `bpm` rationnel dans [20, 300], période exacte
  `60 / BPM` (à 90 BPM : 2/3 s, jamais 0,666…), `first_beat_seconds`
  canonique dans [0, période) — pas de normalisation silencieuse,
  l'indice de beat 0 est le downbeat déclaré —, `beats_per_bar`
  entier dans [1, 12], `confidence` rationnelle dans [0, 1].
- Tout est **rationnel exact** `{"num": int, "den": int}` : durée,
  BPM, tolérance, espacement, confiance, temps de coupe. Aucun
  float accepté en entrée (NaN/Inf, booléens, chaînes et `den <= 0`
  refusés par construction), aucun float en sortie (testé : le JSON
  de la proposition et de l'enregistrement appliqué ne contient
  aucun littéral flottant). Les entrées non réduites (240/2 BPM,
  14/50 s) sont normalisées et donnent le même `proposal_id`.
- Bornes dures : durée dans (0, 24 h], grille de 100 000 beats max
  dans la timeline (au-delà : découper, `grid_too_dense`), aucun
  beat dans la timeline = refus (`no_beats_in_timeline`),
  dénominateur ≤ 10⁹, |numérateur| ≤ 10¹⁸. Le nombre de beats est
  calculé par formule, la grille n'est jamais énumérée.

## Coupes bornées

- 1 à 512 coupes, `cut_id` uniques, temps d'origine strictement
  croissants (aucun réordonnancement silencieux) et strictement
  dans la timeline, mode de calage dans l'ensemble fermé
  `nearest` / `previous` / `next` / `exact`.
- Déplacement de calage borné par `snap_tolerance_seconds`
  déclarée, elle-même dans (0, demi-période] : au-delà, le beat
  visé est ambigu. `nearest` exactement à mi-chemin entre deux
  beats = refus (`ambiguous_nearest_beat`) plutôt qu'un choix
  arbitraire ; `exact` hors beat = refus ; sur un beat,
  `previous`/`next`/`nearest`/`exact` restent sur place.
- Coupe calée strictement dans la timeline : calée sur 0, sur la
  durée ou hors timeline = refus. Espacement entre coupes calées
  ≥ `min_cut_spacing_seconds` déclaré (les temps d'origine, eux,
  ne sont tenus qu'à être strictement croissants — l'undo d'origines
  plus proches que l'espacement minimal reste légitime, testé).
- Tout refus est **total** (fail-closed) : aucune proposition
  partielle, aucune coupe silencieusement écartée ou décalée
  au-delà de la tolérance.

## Aperçu, verdict, application, undo

- `propose_beat_sync` retourne un **aperçu non appliqué**
  (`applied: False`, `requires_approved_plan: True`) : par coupe,
  temps d'origine, temps calé, déplacement signé exact, indice de
  beat/mesure, `is_downbeat` ; résumé (coupes déplacées, coupes sur
  downbeat, déplacement maximal exact) ; et les `undo_operations`
  en ordre inverse d'exécution qui restaureraient les origines.
  `proposal_id` SHA-256 déterministe du contenu normalisé
  (fixture de référence :
  `e51a22b910720b49839bc29e8a3397a67fc30d25c98883972c3ca89e3c30c04d`,
  proposition JSON de 2 449 octets).
- Verdict **calculé**, jamais revendiqué : `safe` seulement si la
  confiance déclarée est ≥ 9/10, sinon `uncertain`
  (`low_confidence`). Revendiquer `safe` en dessous fait échouer
  toute la demande (`unsafe_claimed_safe`), elle n'est pas
  silencieusement déclassée ; revendiquer `uncertain` à tort est
  accepté (sous-estimer est sûr).
- `apply_beat_sync(proposal, plan)` exige un plan
  `yourcut.beat-sync-plan/1` : même `proposal_id`,
  `decision: "approved"` exactement, approbateur nommé,
  `approved_cuts` couvrant exactement les coupes avec des temps
  calés rationnels **égaux** (250001/1000000 ≠ 1/4 : refusé).
  Approuver un verdict `uncertain` exige en plus
  `acknowledge_uncertain: True` (un truthy non booléen est refusé),
  et le verdict est porté tel quel — jamais blanchi. La proposition
  est revalidée et recalculée avant application : égalité complète
  exigée, tout champ altéré/ajouté (aperçu, verdict, résumé, undo,
  grille) = refus (`proposal_tampered`) ; déjà appliquée = refus.
- Même approuvée, l'application est **simulée** (`simulated: True`) :
  elle retourne les coupes qui seraient calées plus un bloc undo
  (`undo_id` SHA-256 des opérations), ne modifie ni la proposition
  (testé par copie profonde) ni aucune timeline.
- `undo_beat_sync(applied, undo_plan)` exige une décision
  `"undo"` explicite concordant exactement (`proposal_id` +
  `undo_id` + décideur nommé), revalide la cohérence interne de
  l'enregistrement (couvertures exactes, `from_seconds` égaux aux
  temps appliqués, cibles dans la timeline, `undo_id` recalculé),
  et retourne les temps d'origine restaurés en ordre de timeline,
  en simulation. Une proposition non appliquée n'est pas annulable.

## Refus testés (fail-closed)

Float/NaN/Inf/chaîne/booléen en rationnel, `den` 0 ou négatif,
clés inconnues (dont `audio_path`/`waveform`), méthode
`audio_analysis`/`waveform`/liste, BPM hors [20, 300],
`first_beat` hors [0, période), `beats_per_bar` 0/13/booléen/float,
confiance hors [0, 1] ou revendiquée `safe` sous 9/10, tolérance
nulle ou > demi-période, 0 ou 513 coupes, coupe dupliquée, non
croissante, sur un bord, mode inconnu, déplacement > tolérance,
`nearest` à mi-chemin, `exact` hors beat, calée sur un bord,
espacement calé insuffisant, aucun beat, grille trop dense,
schéma inconnu ; côté plan : décision autre que `approved`
(casse comprise), autre proposition, temps approuvés
différents/manquant/en trop/float, approbateur vide, `uncertain`
non reconnu, proposition altérée ou déjà appliquée ; côté undo :
décision autre que `undo`, `undo_id`/`proposal_id` discordants,
opération altérée ou incohérente, enregistrement non appliqué,
clé inconnue.

## Preuves

- `python3 -m unittest yourcut.catalogue.beat_sync_sim.tests.test_beat_sync_sim`
  → **24 tests, OK** (Python 3.12, ~0,07 s), fixtures déterministes
  calculées à la main : grille 120 BPM premier beat 1/4 (16 beats,
  dernier 31/4, 4 downbeats), coupes 7/25 → 1/4 (−3/100),
  13/10 → 5/4 (−1/20), 9/4 exact downbeat mesure 1,
  31/10 `next` → 13/4 (+3/20), 39/10 `previous` → 15/4 (−3/20),
  déplacement max 3/20 ; période 90 BPM = 2/3 exacte, calage
  3/5 → 2/3 (+1/15) ; seuil de confiance 9/10 exact accepté,
  89/100 déclassé ; tolérance = demi-période et espacement calé
  exactement au minimum acceptés.
- Passe critique adversariale après première version : types
  exotiques sondés hors tests (grille/coupe/mode/`claimed_verdict`/
  schéma en liste, BPM énorme ou minuscule, `cut_id` bytes,
  proposition/plan/undo en liste ou dict) — tous refusés en
  `BeatSyncError` typée, aucune exception non typée ne fuit. Un
  trou trouvé et corrigé avec test de non-régression : l'undo
  exigeait l'espacement minimal entre temps **d'origine** alors
  qu'il ne borne que les coupes calées — un undo légitime
  (origines à 8/25 < 2/5, calées à 1/2) aurait été refusé.

## Non vérifiés / limites assumées

- **Audio réel** : aucune détection de beats, aucun BPM mesuré,
  aucun downbeat repéré, aucune précision de calage sur musique
  réelle. Le contrat ne prouve pas que la grille déclarée est
  juste, seulement qu'elle est bien formée, bornée, aperçue et
  approuvée avant application.
- **Confiance déclarée, non mesurée** : rien n'empêche un déclarant
  `ai_declared` de mettre 1/1. Le seuil 9/10 et les bornes BPM sont
  des choix de contrat, pas des valeurs étalonnées sur morceaux
  réels.
- Grille à tempo constant seulement : pas de changement de tempo,
  pas de swing, pas de phase de mesure distincte (le beat 0 est le
  downbeat ; une grille commençant au milieu d'une mesure n'est pas
  exprimable), pas de quantification image (fps/drop-frame).
- `proposal_id`/`undo_id` sont des empreintes de cohérence, pas des
  signatures (aucun secret) : un enregistrement forgé de façon
  cohérente passerait la revalidation interne. Pas d'anti-rejeu :
  le même plan peut « appliquer » deux fois, le même undo
  « annuler » deux fois (simulations idempotentes). Expiration de
  plan, CAS et journal relèvent des prototypes d'approbation
  existants, à composer au branchement.
- Branchement moteur (détection de beats réelle, application des
  coupes à la timeline FilmCraft), exposition MCP et preuve bout en
  bout IA : hors périmètre, étapes ultérieures (MCP en dernier).
