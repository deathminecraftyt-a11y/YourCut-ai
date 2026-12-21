# Reframe vertical IA — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/reframe_vertical_sim/`
(`contract.py`, `__init__.py`, tests) + ce document. Aucun commit/push,
aucun moteur touché, aucun MCP. Contexte catalogue 1320, Shorts 1080×1920 :
ce lot fige le contrat qu'un reframe IA (détection de sujet → crop 9:16)
devra respecter avant branchement FFmpeg/Craft. Il ne détecte rien et ne
rend aucun pixel.

## Verdict

Contrat simulé complet et testé en logique pure : cadrage sujet borné par
la zone sûre captions, keyframes crop monotones à vitesse bornée, aperçu
avant/après obligatoire avec acquittement des flags, refus fail-closed
(crop hors image, NaN/Inf, sujet perdu sans politique, letterbox
silencieux). **46 tests verts**, voisin `captions_burnin_sim` relancé
49/49 sans régression. Aucun rendu réel : voir « Non vérifié ».

## 1. Entrée (`validate_request`)

Requête canonique `yourcut.reframe-vertical-sim/1` : `source {width,
height}` entiers 144–7680, `mode` (`crop` défaut / `letterbox` /
`blur_pad`), `on_lost`, `require_safe_zone`, `detections[]` =
`{t_ms, present, confidence, subject {x,y,w,h} | null}` en pixels source.
Rapport `{ok, errors[], flags[]}` : erreurs = refus, flags =
signalements jamais silencieux. Champs inconnus refusés partout.

- Temps `t_ms` entiers **strictement croissants**, ≤ 180 s (Shorts ≤ 3 min).
- NaN/Inf/booléens refusés dans sujet et confiance
  (`subject_not_finite_number`, `confidence_invalid`) ; confiance ∈ [0,1].
- Sujet dégénéré ou hors source refusé (`subject_outside_source`) :
  le détecteur amont clippe explicitement, le contrat ne devine pas.
- Sujet plus grand que le crop refusé
  (`subject_larger_than_crop_refuse_letterbox`) : on refuse plutôt que
  letterboxer/zoomer en douce.
- **Jamais de letterbox silencieux** : `letterbox`/`blur_pad` sans
  `letterbox_explicit_ack=True` → `letterbox_silent_refused` ; avec ack →
  flag `letterbox_explicit_acknowledged` à acquitter à l'aperçu.

## 2. Sujet perdu — toujours signalé, politique obligatoire

Perdu = `present=False` ou confiance < 0,35 (le `subject` doit alors être
`null`, sinon `lost_subject_must_be_null`). Chaque perte émet le flag
`subject_lost`. Sans `on_lost` → refus `subject_lost_without_policy` ;
`on_lost="fail"` → refus ; `hold_last` tient le dernier crop (flag
`lost_subject_hold_last`, refus si perte au premier keyframe :
`subject_lost_at_start_no_hold`) ; `center` recentre (flag
`lost_subject_centered`). Confiance 0,35–0,60 : suivi mais flag
`low_confidence`.

## 3. Plan de crop (`plan_reframe`, `validate_plan`)

- Crop = plus grand 9:16 **pair** tenant dans la source, jamais de pad :
  1920×1080 → 608×1080 ; 720×1280 → plein cadre ; 1000×1000 → 562×1000.
  Aspect toléré `|w·16 − h·9| ≤ 16` (~1 px d'arrondi), taille **constante**
  sur tout le plan (`crop_size_changes` refusé).
- Crop centré sur le sujet, borné dans l'image ; clamp signalé
  (`crop_clamped_to_image`) seulement sur un axe où le crop peut bouger
  (si le crop remplit la hauteur, aucun choix n'est perdu : pas de bruit).
- **Vitesse de panoramique bornée** : ≤ 1 largeur de crop/seconde.
  Le planificateur limite et signale (`pan_velocity_limited`, sujet
  reprojeté après limitation) ; un plan externe trop rapide est refusé
  (`crop_velocity_excessive`). Temps non monotones refusés des deux côtés.
- `validate_plan` refuse aussi : crop hors image (`crop_outside_image`),
  NaN/Inf crop ou sujet projeté, cible ≠ 1080×1920, letterbox sans flag
  d'acquittement dans le plan. Plans malformés (`flags=None`,
  `subject_out` absent, valeurs finies énormes) = refus nets, pas de crash
  (tests `HostilePlans`, passe critique).

## 4. Zone sûre captions (cadrage sujet borné)

Mêmes constantes que `captions_burnin_sim` : côtés 173 px, haut 154 px,
bande captions 1152–1440 px (60–75 % de 1920). Le sujet projeté en
1080×1920 est contrôlé à chaque keyframe : centre hors côtés
(`subject_center_outside_safe_sides`), centre au-dessus du haut sûr,
centre dans la bande captions, bas sous les captions
(`subject_under_captions`), bas sous la bande. Par défaut ce sont des
**flags** (le plan existe, l'écart est explicite et à acquitter) ;
`require_safe_zone=True` les transforme en **refus**. Exemple épinglé :
sujet collé au bord gauche (x=0, w=120 sur 1920×1080) → crop clampé à 0,
centre projeté ≈ 106 px < 173 → flag, refus en mode strict.

## 5. Aperçu avant/après + job (`build_preview`, `ReframeJobSim`)

Aperçu déterministe : `before` = source + rects crop par keyframe ;
`after` = 1080×1920 + sujet projeté + rect zone sûre + rect bande
captions + `flag_codes` triés ; hash SHA-256 du JSON canonique (stable,
sensible à tout changement de cadrage, épinglé par test). Le job
n'applique qu'avec le hash exact (`preview_hash_mismatch` sinon) **et**
l'acquittement de tous les flags (`flags_not_acknowledged` sinon) ;
`apply` idempotent, reçu `rendered: False` — simulation assumée, aucun
pixel produit.

## Preuves exactes

```
$ python3 -m unittest yourcut.catalogue.reframe_vertical_sim.test_reframe_vertical_sim
Ran 46 tests in 0.005s — OK
$ python3 -m unittest yourcut.catalogue.captions_burnin_sim.test_captions_burnin_sim
Ran 49 tests — OK (voisin, aucune régression)
$ git status --porcelain -- yourcut/catalogue/reframe_vertical_sim docs/catalogue/reframe-vertical-sim.md
?? yourcut/catalogue/reframe_vertical_sim/   (+ ce doc, non commité)
```

Couverture : crop_size (4), chemin nominal + zone sûre (2), refus entrée
dont NaN/Inf/booléen/letterbox/monotonie (11), sujet perdu (8), zone
sûre + mouvement (5), validation de plan externe (7), aperçu + job (5),
plans hostiles passe critique (4). Premier run : 4 échecs analysés et
corrigés (clamp vertical bruyant quand le crop remplit la hauteur ;
fixtures sujet trop bas / centre de bord à 178 px ≥ 173 donc dans la
zone), pas de contournement.

## Non vérifié (rendu réel)

- Aucune détection IA réelle (visage/sujet) branchée : les boîtes sont
  des entrées simulées ; qualité de suivi, multi-sujets, occlusion
  prolongée non évalués.
- Aucun rendu FFmpeg/Craft : interpolation entre keyframes (linéaire
  supposée), lissage temporel, anamorphose résiduelle de l'arrondi pair
  (608×1080 → 1080×1920, ~0,25 %) non mesurés sur pixels.
- L'aperçu est un descripteur de rects, pas une image avant/après ;
  lisibilité réelle des captions sur le sujet recadré non vérifiée.
- Seuils (confiance 0,35/0,60, vitesse 1 crop/s, bande captions
  1152 px) = choix de contrat à valider sur vidéos réelles et appareil.
- Branchement MCP : volontairement absent (dernière étape, hors zone).
