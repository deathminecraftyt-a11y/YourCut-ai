# Stabilisation horizon IA — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/horizon_stabilize_sim/`
(`contract.py`, `__init__.py`, tests) + ce document. Aucun commit/push,
aucun moteur touché, aucun MCP. Contexte catalogue 1320 : ce lot fige le
contrat qu'une stabilisation d'horizon IA (angle détecté par keyframe →
rotation corrective + crop sûr) devra respecter avant branchement
FFmpeg/Craft. Il ne détecte rien et ne rend aucun pixel.

## Verdict

Contrat simulé complet et testé en logique pure : angle borné jamais
clampé en silence, crop sûr centré sans coins noirs à taille constante,
perte de champ et upscale bornés, horizon perdu sous politique
obligatoire, vitesse angulaire bornée, aperçu avant/après obligatoire
avec acquittement des flags, refus fail-closed. **54 tests verts**,
voisin `reframe_vertical_sim` relancé 46/46 sans régression. Aucun rendu
réel : voir « Non vérifié ».

Convention de signe : coordonnées image, y vers le bas ; `angle_deg > 0`
= l'horizon descend de gauche à droite ; correction = `-angle_deg`.
À confirmer contre le moteur réel avant branchement (un signe inversé
doublerait l'inclinaison au lieu de la corriger).

## 1. Entrée (`validate_request`)

Requête canonique `yourcut.horizon-stabilize-sim/1` : `source {width,
height}` entiers 144–7680, limites optionnelles (`max_angle_deg` défaut
12°, `min_crop_scale` défaut 0,70, `max_upscale` défaut 1,45,
`max_angular_velocity_deg_s` défaut 6°/s), `on_lost`, `require_level`,
`detections[]` = `{t_ms, present, confidence, angle_deg | null}`.
Rapport `{ok, errors[], flags[]}` : erreurs = refus, flags =
signalements jamais silencieux. Champs inconnus refusés partout.

- Temps `t_ms` entiers **strictement croissants**, ≤ 1 h, ≤ 3600 keyframes.
- NaN/Inf/booléens refusés dans angle et confiance
  (`angle_not_finite_number`, `confidence_invalid`) ; confiance ∈ [0,1].
- **Angle borné, jamais clampé** : |angle| > `max_angle_deg` →
  `angle_exceeds_bound` (on refuse, on ne redresse pas à moitié en
  douce) ; |angle| > 45° → `angle_detector_out_of_range` (sortie
  détecteur invalide, pas de repli modulo 180°). Le plafond dur de
  configuration est 30° (`limit_out_of_bounds` au-delà, idem
  `min_crop_scale` < 0,40 ou `max_upscale` > 2,0 refusés en config).
- Deadband 0,2° : horizon déjà droit, correction 0, flag
  `within_deadband` (anti-jitter). Angle à > 90 % de la borne : flag
  `angle_near_bound`. Confiance 0,35–0,60 : suivi mais flag
  `low_confidence`.

## 2. Horizon perdu — toujours signalé, politique obligatoire

Perdu = `present=False` ou confiance < 0,35 (l'`angle_deg` doit alors
être `null`, sinon `lost_angle_must_be_null`). Chaque perte émet le flag
`horizon_lost`. Sans `on_lost` → refus `horizon_lost_without_policy` ;
`on_lost="fail"` → refus ; `hold_last` tient la dernière correction
(flag `lost_horizon_hold_last`, refus si perte au premier keyframe :
`horizon_lost_at_start_no_hold`) ; `zero` revient à 0° (flag
`lost_horizon_zero`, soumis à la limite de vitesse).

## 3. Crop sûr (`safe_crop_scale`, `safe_crop_size`, `plan_stabilize`)

Plus grand rectangle **centré, même aspect que la source**, inscrit dans
l'image tournée — aucun coin noir, aucun pad, aucun changement d'aspect :
échelle `s = min(W/(W·cosθ+H·sinθ), H/(W·sinθ+H·cosθ))`, dimensions
paires arrondies vers le bas. Valeurs épinglées par test :
1920×1080 à 5° → s = 0,868705, crop 1666×938 à (127, 71) ; à 12° →
s = 0,741967 ; 1000×1000 à 10° → s = 0,863218 ; 0° → plein cadre.
Coins du crop vérifiés dans le repère tourné pour θ ∈ {1°, 3,5°, 5°,
12°, 30°}.

- **Taille constante sur tout le plan**, calée sur la pire correction
  (anti « zoom pumping ») ; flag `crop_unified_to_worst_angle` quand
  l'échelle aurait varié. Un plan externe qui change de taille est
  refusé (`crop_size_changes`), tout comme un crop non centré
  (`crop_not_centered`, le crop décalé n'existe pas en v1), un aspect
  différent (`crop_aspect_mismatch`) ou un crop plus grand que le crop
  sûr de sa correction (`crop_not_safe_for_angle` = coins noirs).
- **Perte de champ bornée** : échelle < `min_crop_scale` →
  `crop_scale_below_min` ; sortie à la taille source donc upscale
  `W/crop_w` > `max_upscale` → `upscale_exceeds_max` ; upscale > 1,05
  signalé (`upscale_significant`, à acquitter). Exemple : 12° avec
  `min_crop_scale=0,8` refusé ; 5° avec `max_upscale=1,1` refusé.
- **Vitesse angulaire bornée** : ≤ 6°/s par défaut entre keyframes. Le
  planificateur limite et signale (`angular_velocity_limited`, ex.
  saut 0°→4° en 100 ms limité à −0,6° de correction) ; un plan externe
  trop rapide est refusé (`angular_velocity_excessive`).
- Résidu = angle détecté + correction, toujours calculé et cohérent
  (`residual_inconsistent` refusé à la re-validation). |résidu| > 0,5°
  → flag `residual_excessive`, ou refus si `require_level=True`.
  Correction qui empire l'horizon (transitoire après `hold_last`) →
  flag `correction_worsens_horizon`, jamais silencieux.
- `validate_plan` refuse aussi : cible ≠ source
  (`target_must_equal_source`, pas de redimensionnement caché),
  correction hors borne, angle détecté absurde, limites incomplètes
  dans le plan, NaN/Inf, `flags=None`, > 3600 keyframes — refus nets,
  pas de crash (tests `HostilePlans` + `CriticLoopRegressions`).

## 4. Aperçu avant/après + job (`build_preview`, `HorizonJobSim`)

Aperçu déterministe : `before` = source + segment d'horizon par
keyframe (clippé au cadre, `null` si perdu) ; `after` = cible + crop +
upscale + corrections + résidus + `flag_codes` triés ; hash SHA-256 du
JSON canonique (stable, sensible à tout changement d'angle, épinglé par
test). Plan ne correspondant pas à la requête refusé
(`plan_request_mismatch`). Le job n'applique qu'avec le hash exact
(`preview_hash_mismatch` sinon) **et** l'acquittement de tous les flags
(`flags_not_acknowledged` sinon, y compris acquittement non-liste) ;
`apply` idempotent, reçu `rendered: False` — simulation assumée, aucun
pixel produit.

## Preuves exactes

```
$ python3 -m unittest yourcut.catalogue.horizon_stabilize_sim.test_horizon_stabilize_sim
Ran 54 tests in 0.052s — OK
$ python3 -m unittest yourcut.catalogue.reframe_vertical_sim.test_reframe_vertical_sim
Ran 46 tests in 0.005s — OK (voisin, aucune régression)
$ python3 -m py_compile contract.py __init__.py && grep I/O/moteur
COMPILE_OK ; NO_IO_NO_ENGINE (aucun import os/sys/subprocess/socket,
aucun open(), aucun FFmpeg/MCP dans contract.py)
$ git status --porcelain -- yourcut/catalogue/horizon_stabilize_sim docs/catalogue/horizon-stabilize-sim.md
?? yourcut/catalogue/horizon_stabilize_sim/   (+ ce doc, non commité)
```

Couverture : géométrie (7, échelles épinglées + coins dans le repère
tourné), plan nominal (6), horizon perdu (8), refus d'entrée dont
NaN/Inf/booléen/borne/config (13), plans hostiles (10), aperçu + job
(5), régressions passe critique (5). Passe critique adversariale après
le premier run vert (49/49) : 5 failles confirmées par exécution puis
corrigées fail-closed avec tests de non-régression — acquittement
non-itérable qui crashait (`TypeError`), plan externe à limites vides
accepté avec les défauts, angle détecté de 100° accepté en plan,
`safe_crop_size(NaN)` qui levait un `ValueError` brut, plafond de
keyframes absent côté plan.

## Non vérifié (rendu réel)

- Aucune détection IA réelle d'horizon branchée : les angles sont des
  entrées simulées ; précision du détecteur, faux horizons (architecture,
  mer absente), seuils de confiance réels non évalués.
- Aucun rendu FFmpeg/Craft : convention de signe de rotation non
  confrontée à un moteur, interpolation entre keyframes (linéaire
  supposée), qualité d'interpolation de rotation, netteté après upscale
  ×1,15 à 5° non mesurées sur pixels.
- Crop centré uniquement en v1 : pas de crop décalé pour préserver un
  sujet hors centre, pas de stabilisation translationnelle (shake x/y),
  pas de rolling-shutter — hors périmètre de ce contrat.
- Seuils par défaut (12°, échelle 0,70, upscale 1,45, 6°/s, deadband
  0,2°) = choix de contrat raisonnés, pas calibrés sur de vraies vidéos
  ni validés par Nlox sur appareil.
