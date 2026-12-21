# Contrat QC déclaratif de la jonction boucle Shorts IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/loop_seam_qc_sim/`
(code + tests) et ce document. Aucun commit, aucun code existant
modifié, aucun outil MCP exposé (le MCP reste la dernière étape),
aucun statut de matrice promu.

Objet : contrôler la **jonction boucle** (fin → début) d'un Short à
partir de mesures **déjà décrites par l'hôte** : similarités
visuelle, audio, texte et mouvement déclarées, luminance et couleur
déclarées aux deux bords, niveau audio déclaré, état du texte et
direction/vitesse du mouvement déclarés. **Aucun média n'est lu ni
analysé** : aucun fichier, aucune image, aucun échantillon, aucun
chemin. Le contrat valide la forme, les bornes et la cohérence
interne des déclarations, calcule les écarts exacts et un verdict
prudent, et retourne une **proposition de revue humaine seulement**.
Il ne modifie jamais la vidéo, ne corrige rien automatiquement (il
n'existe aucune fonction d'application ou de correction), et **ne
prédit ni ne garantit aucune rétention, aucune audience, aucun
succès de boucle** : un verdict `pass` signifie seulement « les
mesures déclarées sont cohérentes et sous les seuils déclarés ».

## Entrée déclarée (schéma `yourcut.loop-seam-qc/1`)

- `clip_id` identifiant simple `[A-Za-z0-9_-]{1,64}` — un chemin
  (`a/b`, `../x`, `a.mp4`) est refusé ; `duration_seconds` rationnel
  dans (0, 3600] ; `seam_window_seconds` rationnel > 0 avec
  2 × fenêtre ≤ durée (sinon les fenêtres de début et de fin se
  chevauchent : `seam_window_overlap`, borne exacte acceptée).
- `method` dans l'ensemble fermé `manual` / `metadata` /
  `ai_declared` — `media_analysis` est refusée : rien n'est mesuré
  ici. `confidence` rationnelle dans [0, 1].
- `thresholds` : `warn_gap` et `max_gap` rationnels dans [0, 1],
  `warn_gap ≤ max_gap` exigé (`incoherent_thresholds` sinon).
- `start` et `end` (bords exacts de la jonction) : `luminance`,
  `color` {r, g, b}, `audio_level`, `motion_speed` rationnels
  normalisés dans [0, 1] ; `text_state` dans `absent` / `complete` /
  `partial` ; `motion_direction` dans `still` / `left` / `right` /
  `up` / `down` / `toward_camera` / `away_camera` / `mixed`.
- `similarities` : `visual`, `audio`, `text`, `motion`, rationnelles
  dans [0, 1]. `claimed_verdict` optionnel dans `pass` / `review` /
  `fail` (présent mais `null` = refusé, absent ≠ null).
- **Exactitude** : tout est rationnel exact `{"num": int, "den": int}`
  (`fractions.Fraction` en interne, dénominateur ≤ 10⁹,
  |numérateur| ≤ 10¹⁸). Floats (donc NaN/Inf), booléens déguisés en
  entiers, chaînes numériques et `den ≤ 0` refusés ; aucun float en
  sortie (testé sur le JSON). Les entrées non réduites (198/200,
  30/2) sont normalisées et donnent la même revue.
- **Clés inconnues refusées partout** : `file_path`, `media_path`,
  `frames`, `auto_correct`, `apply_fix`, `retention_prediction`,
  `guaranteed_views`, `predicted_retention`… sont des refus
  `unknown_key`, jamais honorés. Aucune liste d'entrée n'existe :
  l'entrée est de taille bornée par construction.

## Cohérence des mesures déclarées (refus nommés)

- Texte absent d'un seul bord avec similarité texte > 0, ou absent
  des deux bords avec similarité ≠ 1 : `incoherent_text_similarity`.
- `still` avec vitesse > 0, ou direction mobile avec vitesse 0 :
  `incoherent_motion_speed`. Deux bords immobiles avec similarité
  mouvement ≠ 1, immobile contre mobile ou directions opposées
  (left/right, up/down, toward/away) avec similarité > 1/2 :
  `incoherent_motion_similarity` (borne 1/2 exacte acceptée).
- Écart de luminance ou de couleur > 1/2 avec similarité visuelle
  > 1/2 : `incoherent_visual_similarity`. Écart de niveau audio
  > 1/2 avec similarité audio > 1/2 : `incoherent_audio_similarity`.

## Calculs exacts et verdict prudent

Écarts par dimension (ordre fixe, départage déterministe) :
`visual = 1 − similarité visuelle`, `audio`, `luminance = |Δ|`,
`color` = **pire canal** |Δr, Δg, Δb| (jamais une moyenne qui
masquerait un canal très différent ; les écarts par canal sont
aussi émis), `audio_level = |Δ|`, `text`, `motion`,
`motion_speed = |Δ|`. Pire écart et liste des dimensions à égalité
au pire écart émis exactement.

Verdict **calculé**, jamais revendiqué :

- `fail` si le pire écart > `max_gap` ;
- `review` si le pire écart > `warn_gap`, ou confiance déclarée
  < 9/10, ou texte partiel à un bord, mouvement `mixed`, changement
  d'état texte ou de direction entre les bords ;
- `pass` sinon (écart exactement = `warn_gap` et confiance
  exactement 9/10 restent `pass` ; écart exactement = `max_gap`
  reste `review`).

Revendiquer plus optimiste que le verdict calculé fait échouer
toute la demande (`unsafe_claimed_verdict`), sans déclassement
silencieux ; revendiquer plus pessimiste est accepté et le verdict
calculé est conservé. `guaranteed_retention` comme verdict est
refusé (`unknown_verdict`).

Avertissements **bornés** : écarts au-dessus des seuils triés par
gravité décroissante (`<dimension>_gap_above_warn/max`), puis
avertissements catégoriels (`low_confidence`,
`text_partial_at_start/end`, `motion_mixed_at_start/end`,
`text_state_change`, `motion_direction_change`), au plus 8. Toute
troncature est signalée (`warnings_truncated`,
`warnings_omitted_count`) et les écarts complets des 8 dimensions
restent toujours présents ; les suggestions de revue sont calculées
avant troncature, donc jamais perdues avec elle.

## Sortie : proposition de revue seulement

`review_loop_seam(request)` retourne `applied: False`,
`auto_correction: False`, `requires_human_review: True` (même en
`pass`), `retention_prediction: "not_predicted"`, le verdict, les
écarts exacts, le pire écart, les avertissements bornés, les mesures
déclarées normalisées, et des `review_suggestions` dans un ensemble
fermé de codes d'inspection humaine (`inspect_first_last_frames`,
`listen_to_seam_join`, `check_text_across_seam`,
`check_motion_across_seam`, `confirm_declared_measures`,
`human_visual_check_of_seam`). Aucune suggestion n'est une
correction appliquée ni applicable par ce contrat. Fonction
idempotente, sans mutation de l'entrée (testé par copie profonde).
`review_id` SHA-256 du contenu normalisé (fixture de référence :
`73542b283b9f0fde48a895f98dd7ca311210dc027fa9306a9519def5472945cb`,
revue JSON compacte de 1 617 octets) : empreinte de cohérence, pas
une signature (aucun secret).

## Preuves

- `python3 -m unittest yourcut.catalogue.loop_seam_qc_sim.tests.test_loop_seam_qc_sim`
  depuis `~/workspace/YourCut-ai` → **24 tests, OK** (Python 3.12).
  Fixture calculée à la main : écarts visual 1/100, audio 1/50,
  luminance 1/100, couleur canaux (1/100, 0, 1/100), audio_level
  1/100, text 0, motion 3/100 (pire écart), motion_speed 1/100 →
  `pass` ; bornes exactes des seuils et de la confiance ; égalités
  au pire écart listées ; troncature prouvée (10 avertissements
  générés, 8 émis, 2 omis signalés, écarts complets conservés).
- `python3 -m py_compile` sur les 4 fichiers Python du prototype →
  OK. `python3 -m yourcut.catalogue.loop_seam_qc_sim` → démo JSON
  `pass`, `applied: false`, `retention_prediction: "not_predicted"`.
- Passe critique adversariale après première version : clés
  non-chaînes/tuple, verdict/méthode en liste ou dict, `clip_id` en
  bytes, seuils en liste, canal couleur en trop/manquant, clé en
  trop dans un rationnel, numérateur énorme, état texte booléen,
  objets `null`, durées/fenêtre/seuil négatifs, `auto_fix` dans un
  bord — tous refusés en `LoopSeamQcError` typée, aucune exception
  non typée ne fuit. Un trou trouvé et corrigé avec test de
  non-régression : `claimed_verdict: null` explicite était confondu
  avec absent ; il est maintenant refusé (`unknown_verdict`).

## Non vérifiés / limites assumées

- **Aucune prédiction de rétention** : ni le verdict, ni les écarts,
  ni la confiance ne disent quoi que ce soit sur le comportement des
  spectateurs, la rétention, les vues ou la réussite de la boucle.
  Toute promesse de ce type est hors contrat et refusée en entrée.
- **Mesures déclarées, non mesurées** : rien n'empêche un déclarant
  `ai_declared` de déclarer des similarités parfaites et une
  confiance de 1/1 sur une jonction réelle catastrophique. Le
  contrat prouve la cohérence interne et le respect des seuils
  déclarés, pas la vérité des mesures. Aucune analyse média réelle,
  aucune extraction de première/dernière image, aucun étalonnage des
  seuils (warn/max, 9/10, bornes 1/2 de cohérence) sur des Shorts
  réels : ce sont des choix de contrat.
- Granularité assumée : couleur en pire canal RGB normalisé (pas de
  distance perceptuelle type ΔE), luminance scalaire déclarée (pas
  d'histogramme), directions perpendiculaires (right → up) seulement
  signalées en `review`, pas refusées ; texte partiel des deux bords
  avec similarité 1 reste `review`, jamais `pass`. Pas de fenêtre
  temporelle analysée image par image, pas de fondu de jonction, pas
  de QC audio spectral : une seule description déclarée par bord.
- Branchement moteur (mesure réelle des bords, proposition de
  correction par un autre prototype sous approbation, exposition
  MCP en dernier) : hors périmètre, étapes ultérieures. Aucun statut
  de la matrice 1320 n'est promu par ce prototype.
