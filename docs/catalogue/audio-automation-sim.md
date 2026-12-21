# Contrat mélange audio automation IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_automation_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun branchement
moteur/UI/MCP (le MCP reste la dernière étape). Catalogue 1320, lignes
500 (Automation du volume), 501 (Automation du panoramique) et 502
(Keyframes audio), aujourd'hui `codee_non_prouvee` côté SoundCraft
(`automation.set_point param=volume/pan`) : ce prototype ne branche rien,
il fixe le **contrat IA** (points rationnels bornés + aperçu échantillons
+ refus fail-closed) à prouver ensuite sur le moteur réel.

## Ce qui est livré

Logique pure, bibliothèque standard uniquement, aucune E/S, aucun
échantillon audio lu/multiplié/écrit (`processing_performed=False`
toujours, imposé à la construction et à la relecture) :

- `contract.py` — types, bornes, validation, erreurs typées
  (`AutomationError` avec `code` stable), sérialisation canonique,
  `plan_digest` (SHA-256 du JSON canonique).
- `preview.py` — évaluation exacte des lanes aux positions
  d'échantillon demandées, gains gauche/droit, statistiques
  échantillonnées, `verify_preview` (recalcul complet depuis le plan).

## Contrat

### Points rationnels exacts et bornés

Temps (s), gain volume (linéaire) et pan sont des `fractions.Fraction`.
Entrées acceptées : `int`, `Fraction`, chaîne exacte `"p/q"` ou décimale
`"0.1"` (= 1/10 exact). **`float` refusé** (binaire inexact), booléen,
NaN/infini, exposant, espaces, `+` initial refusés. Complexité d'entrée
bornée (dénominateur réduit ≤ 1 000 000, |numérateur| ≤ 10¹²) contre les
gros entiers ; les rationnels produits par interpolation ne sont jamais
réacceptés comme points.

| Élément | Unité | Bornes |
|---|---|---|
| `volume` (valeur de point) | gain linéaire | [0, 4] |
| `pan` (valeur de point) | pan −1 (G) … +1 (D) | [−1, 1] |
| `time_s` (point) | s | [0, 86 400], ≤ `duration_s` |
| `duration_s` | s | (0, 86 400] |
| points par lane | — | [1, 1 024], temps strictement croissants |
| `channels` | — | 1 ou 2 ; pan refusé en mono |
| `track_id` | — | `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, jamais un chemin |

Hors bornes = refus typé, jamais de clamp. Points désordonnés ou en
double refusés (aucun tri silencieux). Plan sans aucune lane refusé ;
lane absente = défaut explicite signalé (volume 1, pan 0), pas un
silence. Interpolation par lane : `linear` ou `hold` uniquement
(bezier/courbes = hors contrat, refusées).

### Aperçu échantillons exact, sans traitement

`preview_samples(plan, sample_rate_hz, start_sample=0, count=1, stride=1)` :
fréquence entière [8 000, 192 000] Hz, `count` [1, 10 000], `stride`
[1, 1 000 000], entiers stricts. Temps d'échantillon exact
`index / sample_rate_hz`, interpolation en `Fraction` (aucun arrondi).
Dernier échantillon au-delà de `duration_s` = refus
(`apercu_hors_duree`), jamais d'extension ni de clamp. Avant le premier
point / après le dernier : valeur d'extrémité maintenue, région
rapportée par échantillon (`before_first`/`within`/`after_last`/`absent`)
et comptée (`endpoint_hold_count` = échantillons touchés, une fois même
si les deux lanes maintiennent).

Loi pan explicite **balance linéaire** (rationnelle) : pan ≤ 0 →
G = 1, D = 1 + pan ; pan ≥ 0 → G = 1 − pan, D = 1 ; gains effectifs
`volume × facteur`. Ce n'est **pas** une loi à puissance constante
(racines carrées = irrationnels) : `warnings` le signale
(`balance_linear_pan_law_not_constant_power`) et le choix reste au
moteur réel. En mono, `left_gain == right_gain == volume` (miroir
signalé, pas de la stéréo). Statistiques = extrema **échantillonnés**
(min/max volume/pan, max G/D), étiquetés comme tels : un pic de courbe
entre deux échantillons n'y apparaît pas (testé : pic 1 à t=1/3,
max échantillonné 3/4 aux quarts). Gain échantillonné > 1 signalé
(`sampled_gain_above_unity_clipping_not_modeled`), discontinuité `hold`
signalée (`hold_discontinuity_volume/pan`).

### Liaison plan ↔ aperçu, relecture fail-closed

L'aperçu porte `plan_digest`. `verify_preview(plan, preview)` recalcule
l'aperçu entier depuis le plan et compare la sérialisation complète :
aperçu retouché, forgé ou issu d'un autre plan refusé, jamais accepté
sur son seul digest. `validate_plan_dict` / `validate_preview_dict`
relisent la forme sérialisée : ensemble de champs exact, bloc `units`
exact, rationnels canoniques réduits (`"2/4"` refusé), cohérences
revérifiées (progression start/stride, `time_s = index/rate`,
G/D = volume × balance(pan), statistiques et compteurs recalculés,
`processing_performed is False`). Attention : `validate_preview_dict`
seul ne lie pas l'aperçu à un plan (digest et warnings non confrontés) ;
toute approbation doit passer par `verify_preview`.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.audio_automation_sim.tests.test_audio_automation_sim
# Ran 26 tests in 0.710s — OK
```

26 tests, références analytiques exactes (aucune tolérance flottante) :
rampe volume 0→1 échantillonnée aux quarts (0, 1/4, 1/2, 3/4, 1) ;
balance pan aux cinq positions (−1, −1/2, 0, 1/2, 1) ; gains combinés
(t=1/2 : L=1/2, R=1/4 ; t=1 : 1,1 ; t=3/2 : 3/8, 3/4) ; tiers exacts
(1/3→2/3 évalué à 1/3 = 4/9) ; décimal `"0.1"` = 1/10 ; hold et sa
discontinuité ; extrémités maintenues sans extrapolation ; extrema
échantillonnés ≠ extrema de courbe ; lane absente et mono explicites ;
gain 4 signalé ; lane 1 024 points + aperçu 10 000 échantillons ;
aller-retour plan/aperçu, digest stable et sensible, aperçu d'un autre
plan refusé, statistiques/G-D/`processing_performed` forgés refusés à la
relecture, plan trafiqué (champ en trop/manquant, unités, `"2/2"`,
float, booléen, kind inversé) refusé. Refus négatifs : float/booléen/
NaN/infini, chaînes non exactes (`1e-1`, espaces, `1/0`…), rationnel
trop complexe, bornes volume/pan/temps, désordre/doublon/vide/1 025
points, lane/interpolation inconnues, pan mono, point hors durée,
`track_id` chemin, paramètres d'aperçu (fréquence, count, stride,
au-delà de la durée).

Passe critique (critic-loop) avant livraison, corrigée avec preuve :
évaluation recalculant la liste des temps à chaque échantillon
(1 024 points × 10 000 échantillons) → temps précalculés une fois par
aperçu ; gain > 1 non signalé alors que le clipping n'est pas modélisé
→ warning dédié + test ; un test d'abord faux (t=3/2 lu comme t=2) a
été corrigé côté test, le code donnant la valeur exacte 3/8–3/4.

## Non vérifié / reste exact

- **Aucun rendu réel** : aucun signal n'a été multiplié par ces gains,
  aucune écoute, aucun bounce SoundCraft, aucune mesure LUFS par segment
  ni trajectoire L/R mesurée (les preuves demandées lignes 500/501
  restent entières). Clics de discontinuité `hold`, zipper noise de
  rampe raide, clipping réel au-delà de l'unité : signalés, non modélisés.
- **Loi pan** : balance linéaire choisie pour rester rationnelle ;
  l'équivalence avec la loi du moteur SoundCraft (`AutoParam::Pan`)
  n'est pas vérifiée, pas plus que la convention dB du volume moteur
  (ici gain linéaire [0, 4], aucune conversion dB prétendue).
- **Branchement** : aucun outil MCP (`yourcut.audio_volume_automation`,
  `yourcut.audio_pan_automation`, `yourcut.audio.keyframes_set`), aucune
  UI lane, aucune approbation réelle consommant `verify_preview` ;
  alignement avec `automation.set_point`/`write_range`/`thin` et le
  socle jobs/approbation reste aux zones concernées, MCP en dernier.
- **Courbes** : bezier/splines, mute/send/plugin (autres `param`
  SoundCraft), automation par clip vs par piste : hors contrat.
- Performance temps réel non mesurée (Python pur, aperçu borné à
  10 000 échantillons par construction).
