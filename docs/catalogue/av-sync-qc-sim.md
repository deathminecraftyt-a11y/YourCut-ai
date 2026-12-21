# Contrat QC synchronisation audio-vidéo — prototype pur (déclaratif, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/av_sync_qc_sim/`
(code + tests) et ce document. Aucun commit, aucun code existant
modifié, aucun outil MCP exposé (le MCP reste la toute dernière
étape), aucun statut de matrice promu.

Contexte : QC **déclaratif** de synchronisation audio-vidéo à partir
de repères bouche/son **déjà décrits par l'hôte**. Distinct de la
synchronisation multicaméra, du doublage/traduction voix, de la
transcription, de la diarisation et de l'analyse audio : aucun média
n'est lu, aucune synchronisation n'est mesurée, aucun décalage n'est
appliqué, aucune identité/biométrie n'existe dans le contrat. Les
instants sont des déclarations validées, pas des mesures :
`measurement_status: "declared_unverified"` dans chaque rapport.

## Entrées : deux objets fermés

- **Déclaration hôte** `yourcut.av-sync-qc-host/1` : `asset_id`
  opaque (`[A-Za-z0-9_-]{1,64}`, jamais un chemin), `duration_seconds`
  exacte, `markers` (2 à 256). Chaque repère : `marker_id` opaque
  unique, `kind` fermé (`mouth_closure`, `mouth_opening`,
  `sound_onset`, `clap`, `impact`, `beep`, `manual`),
  `video_time_seconds` exact, **exactement un** de
  `audio_time_seconds` / `offset_seconds` (signé), `confidence`
  rationnelle dans [0, 1] — déclarée, non vérifiée.
- **Demande IA** `yourcut.av-sync-qc-request/1` :
  `tolerance_seconds` exacte dans (0, 2], `max_drift_seconds` exacte
  dans [0, 10], `correction_policy` fermée (`none`,
  `propose_constant_shift`, `propose_review_only`), `claimed_verdict`
  optionnel.
- Tout est **rationnel exact** `{"num": int, "den": int}` : floats
  (donc NaN/Inf), booléens déguisés, chaînes-numériques et `den <= 0`
  refusés ; aucun float en sortie (testé récursivement). Bornes
  dures : durée ≤ 24 h, |offset| ≤ 30 s, dénominateur ≤ 10⁹,
  |numérateur| ≤ 10¹⁸.

## Sémantique et calculs exacts

- `offset = instant_audio − instant_vidéo` par repère ; positif =
  son déclaré en retard sur l'image déclarée. Le décalage constant
  candidat compensant un offset médian `m` est `−m`, jamais appliqué.
- Statistiques rationnelles : médiane (moyenne exacte des deux
  centraux si pair), min, max, écart, **dérive premier → dernier
  repère**, pente simple d'extrémités `dérive / intervalle vidéo`
  (en s/s et ppm exacts — documentée comme sensible aux repères
  extrêmes, ce n'est pas une régression ; intervalle < 1 s signalé
  par `short_drift_span_declared`), proportions exactes dans la
  tolérance autour de 0 et autour de la médiane, pire repère
  (plus grand |offset|, départage déterministe par instant),
  confiance déclarée minimale.
- Instants vidéo strictement croissants, instants audio
  déclarés/dérivés strictement croissants, tout instant dans
  [0, durée] : doublon, non-monotone ou hors durée = refus nommé.

## Verdict calculé, jamais « safe » revendiqué

Verdicts calculés, suffixe `_declared` : `in_sync_declared` (tous
dans la tolérance, bornes incluses, et |dérive| ≤ max),
`constant_offset_declared` (tous dans la tolérance autour de la
médiane, dérive contenue), `drift_to_review_declared`
(|dérive premier→dernier| > max), `inconclusive_declared`
(dispersé, ou confiance déclarée minimale < 3/10). Un repère médian
dispersé sans dérive d'extrémités est `inconclusive`, pas une
dérive inventée. Revendiquer un verdict plus optimiste que le
calcul = refus (`claimed_verdict_not_supported`) ; revendiquer plus
prudent est accepté mais jamais cru — le verdict émis reste calculé.

## Proposition seulement

`applied: False`, `auto_correction: False`,
`deletion_proposed: False` (aucun segment désigné pour suppression).
Selon la politique fermée : candidat `constant_shift_candidate`
(décalage exact `−médiane`) uniquement si le verdict est
`constant_offset_declared` et la politique
`propose_constant_shift` ; sinon `review_only` (dérive/dispersion à
revoir) ou `null` (politique `none`, ou déjà synchrone déclaré).
Chaque candidat exige `["exact_plan", "preview", "human_approval"]`
pour une éventuelle correction future, hors prototype. Toute
demande d'application automatique (`auto_apply`, politique `auto`…)
est refusée nommément, pas dégradée.

## Refus fail-closed et bornes anti-abus

Clés inconnues partout ; champs d'identité/biométrie
(`identity_field_forbidden`), chemins (`path_field_forbidden`) et
correction automatique (`auto_correction_forbidden`) refusés à
toute profondeur ; clés non-chaînes, imbrication > 8 et listes
absurdes refusées nommément (pas d'exception non nommée). Aucun
résultat partiel : toute entrée invalide lève `AvSyncQcError` avec
code stable. Avertissements triés, bornés à 16 montrés avec
`warnings_total` / `warnings_truncated` ; repères bornés à 64
montrés avec `markers_total` / `markers_truncated`. Fonction pure :
idempotente (`report_id` SHA-256 du contenu normalisé — forme
`audio_time` et forme `offset` équivalentes donnent le même id),
entrées non mutées (testé par copie profonde).

## Preuves

- `python3 -m unittest yourcut.catalogue.av_sync_qc_sim.test_contract`
  depuis `~/workspace/YourCut-ai` → **27 tests, OK** (Python 3.12),
  fixtures calculées à la main (offset constant 1/4 → candidat
  −1/4 ; dérive 1/2 sur 100 s → pente 1/200 = 5000 ppm ; médiane
  paire 3/20 ; bornes tolérance/dérive/confiance incluses testées).
- `python3 -m py_compile` sur les 4 fichiers : OK.
- `python3 -m yourcut.catalogue.av_sync_qc_sim` : démo rejouable,
  JSON déterministe, verdict `constant_offset_declared`, candidat
  −1/4 non appliqué.
- Passe critique adversariale (critic-loop) : sonde de mutation
  champ par champ (154 refus nommés, 2 acceptations légitimes —
  identifiants opaques « x » —, 0 crash) ; failles trouvées et
  corrigées avec tests de non-régression : (1) un repère médian
  dispersé était étiqueté « dérive » via l'écart max−min, corrigé en
  `inconclusive_declared` ; (2) pente d'extrémités sur intervalle
  < 1 s désormais signalée ; (3) clés non-chaînes et imbrication
  profonde refusées nommément au lieu d'exceptions brutes.

## Non vérifiés / limites assumées

- **Aucun média réel** : aucune bouche détectée, aucun son analysé,
  aucune précision d'alignement mesurée. Le contrat prouve qu'une
  déclaration est bien formée, bornée et cohérente — pas qu'elle
  est juste. Une confiance déclarée de 1/1 ne prouve rien.
- Seuils 3/10 (plancher d'inconclusivité) et 9/10 (avertissement),
  bornes 30 s / 2 s / 10 s : choix de contrat, non étalonnés sur
  captations réelles ni sur seuils perceptifs (lip-sync).
- Pente d'extrémités seulement : pas de régression, pas de dérive
  non linéaire, pas de quantification image (fps), pas de
  sous-échantillon, pas de correction par segments.
- Branchement moteur, plan d'application approuvé, aperçu réel et
  exposition MCP : hors périmètre, étapes ultérieures (MCP en
  dernier). Aucun statut de la matrice 1320 n'est promu par ce
  prototype.
