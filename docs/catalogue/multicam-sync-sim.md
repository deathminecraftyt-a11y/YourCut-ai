# Contrat synchronisation multicaméra — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/multicam_sync_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte matrice 1320 : lignes 159 (synchronisation par forme
d'onde, `yourcut.sync_waveform`), 160 (synchronisation
multicaméra, `yourcut.multicam_create`), 186 (détection hors
synchronisation) — codées côté FilmCraft, non prouvées côté IA.
Ce prototype définit **le contrat** entre l'IA et le moteur avant
tout branchement : ce qu'une proposition de synchronisation
contient, ce qui est refusé, et pourquoi rien ne s'applique sans
plan approuvé. Aucun audio n'est lu, aucune corrélation de forme
d'onde n'est calculée : offsets, confiances et dérives sont des
déclarations d'entrée validées, pas des mesures.

## Sémantique et exactitude

- `offset_seconds` d'une caméra = position, sur la timeline de
  référence, de son temps local zéro. Intervalle sur la timeline :
  `[offset, offset + duration]`. La caméra de référence a un
  offset exactement 0.
- Tout est **rationnel exact** `{"num": int, "den": int}` :
  offsets, durées, tolérance, confiance, dérive. Aucun float
  accepté en entrée (un float n'est pas exact ; NaN/Inf, booléens,
  chaînes et `den <= 0` sont refusés par construction), aucun
  float en sortie (testé : le JSON de la proposition ne contient
  aucun littéral flottant). Un offset de 1/3 s reste 1/3, jamais
  0,333… ; les entrées non réduites (6/4) sont normalisées (3/2).
- Bornes dures : 2 à 16 caméras, |offset| et durée ≤ 24 h,
  tolérance ∈ (0, 60] s, dénominateur ≤ 10⁹ (résolution ns /
  échantillon 192 kHz), |numérateur| ≤ 10¹⁸.

## Confiance, dérive, verdict

- Confiance rationnelle ∈ [0, 1], méthode dans un ensemble fermé
  (`waveform`, `timecode`, `clap`, `manual`).
- Dérive **bornée** : |`drift_ppm`| ≤ 1000 ppm en dur (une horloge
  réelle dérive de ~10–100 ppm ; au-delà, la donnée est absurde).
  La dérive cumulée exacte en fin de clip
  (`duration × ppm / 10⁶`, rationnel) est calculée par caméra,
  ainsi que la correction proposée (`-drift_ppm`).
- Verdict **calculé**, jamais revendiqué : `safe` seulement si
  toutes les confiances ≥ 9/10 **et** toutes les dérives cumulées
  ≤ tolérance déclarée ; sinon `uncertain` avec raisons par caméra
  (`low_confidence`, `drift_exceeds_tolerance`).
- **Refus** si la demande revendique `claimed_verdict: "safe"`
  alors que le calcul donne `uncertain` : une confiance faible (ou
  une dérive excessive) présentée comme sûre fait échouer toute la
  demande (`unsafe_claimed_safe`), elle n'est pas silencieusement
  déclassée. Revendiquer `uncertain` à tort est accepté
  (sous-estimer est sûr).
- Fenêtre commune = intersection de tous les intervalles ;
  vide = refus (`no_common_overlap`) : une synchronisation sans
  recouvrement commun est invérifiable, elle n'est pas proposée.

## Proposition jamais appliquée sans plan approuvé

- `propose_sync` retourne `applied: False`,
  `requires_approved_plan: True`, et un `proposal_id` SHA-256
  déterministe du contenu normalisé (indépendant de l'ordre des
  caméras ; fixture de référence :
  `3b658e504d026cc41522986eeaab5354636dc9031daa1ee1ad3c8c1f0e3bf3ed`,
  proposition JSON de 1 353 octets).
- `apply_sync(proposal, plan)` exige un plan
  `yourcut.multicam-sync-plan/1` : même `proposal_id`,
  `decision: "approved"` exactement, approbateur nommé,
  `approved_offsets` couvrant exactement les caméras avec des
  offsets rationnels **égaux** (1500001/1000000 ≠ 3/2 : refusé).
  Approuver un verdict `uncertain` exige en plus
  `acknowledge_uncertain: True` (un truthy non booléen est
  refusé), et le verdict `uncertain` est porté tel quel dans
  l'enregistrement appliqué — jamais blanchi.
- La proposition est revalidée et recalculée avant application :
  offset, verdict ou raisons d'incertitude altérés à `proposal_id`
  inchangé = refus (`proposal_tampered`) ; proposition déjà
  appliquée = refus.
- Même approuvée, l'application est **simulée** (`simulated: True`) :
  elle retourne les placements qui seraient appliqués, ne modifie
  ni la proposition (testé par copie profonde) ni aucune timeline.

## Refus testés (fail-closed)

Offset NaN/Inf/float/chaîne/booléen, `den` 0 ou négatif, caméra
dupliquée, confiance faible ou dérive excessive revendiquées
`sûres`, confiance hors [0, 1] ou NaN, dérive > ±1000 ppm,
référence absente ou d'offset non nul, aucun recouvrement commun,
1 ou 17 caméras, clés inconnues, schéma/méthode inconnus,
tolérance/durée/offset hors bornes, `camera_id` invalide ; côté
plan : absent/incomplet, décision `rejected`/`pending`/casse
différente, autre proposition, offsets différents/manquant/en
trop/float, approbateur vide, `uncertain` non reconnu,
proposition altérée ou déjà appliquée.

## Preuves

- `python3 -m unittest yourcut.catalogue.multicam_sync_sim.test_contract`
  → **37 tests, OK** (0,01–0,07 s, Python 3.12.3), fixtures
  déterministes calculées à la main (fenêtre [3/2, 7183/2] durée
  3590 ; dérives 359/4000 et −37/1000 ; seuil de confiance 9/10
  exact accepté, 89/100 déclassé ; dérive exactement à la
  tolérance acceptée).
- Passe critique adversariale après première version : types
  exotiques (méthode liste, référence liste, caméra non-objet,
  `claimed_verdict` booléen) tous refusés proprement ; un trou
  trouvé et corrigé avec test de non-régression — des
  `uncertainty_reasons` blanchies dans une proposition forgée
  passaient (sans effet sur le verdict recalculé, mais refusées
  désormais : `proposal_tampered`).

## Non vérifiés / limites assumées

- **Audio réel** : aucune corrélation de forme d'onde, aucun clap
  détecté, aucune précision d'alignement mesurée. Le contrat ne
  prouve pas qu'un offset déclaré est juste, seulement qu'il est
  bien formé, borné et approuvé avant application.
- **Confiance déclarée, non mesurée** : rien n'empêche un
  déclarant de mettre 1/1 en méthode `manual`. Le seuil 9/10 et la
  borne 1000 ppm sont des choix de contrat, pas des valeurs
  étalonnées sur captations réelles.
- Pas de quantification image (fps/drop-frame), pas de
  sous-échantillon, pas de synchronisation en chaîne sans fenêtre
  commune (refusée ici, à rouvrir si le moteur la prouve), pas de
  correction de dérive non linéaire (ppm constant supposé).
- Pas d'anti-rejeu : le même plan peut « appliquer » deux fois la
  même proposition (simulation idempotente). Expiration de plan,
  CAS et journal relèvent des prototypes d'approbation existants,
  à composer au branchement.
- Branchement moteur (`clip.synchronize`/`clip.createMulticam`
  FilmCraft), exposition MCP et preuve bout en bout IA : hors
  périmètre, étapes ultérieures (MCP en dernier).
