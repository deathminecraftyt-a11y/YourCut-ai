# Contrat meter + ducking IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_meter_ducking_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun branchement
moteur/UI/MCP (le MCP reste la dernière étape). Lecture seule de
`docs/catalogue/synthese-p0-p1.md` (§ Audio : ducking préexistant par plages
de clips, faux sur clip silencieux ; DSP P1 pur non temps réel, portage Rust
= production). Ce prototype ne remplace pas `p1_audio/` : il fixe le
**contrat meter + aperçu** qui manquait (UI ducking/meter temps réel
absents), côté IA comme côté humain.

## Ce qui est livré

Logique pure, bibliothèque standard uniquement, aucune E/S :

- `contract.py` — types, bornes, validation, erreurs typées
  (`MeterDuckingError` avec `code` stable).
- `meter.py` — mesure de référence : LUFS pondéré K (2 étages BS.1770,
  coefficients par transformée bilinéaire), intégré avec porte absolue
  −70 LUFS + porte relative −10 LU (blocs 400 ms, pas 100 ms),
  momentary max (400 ms), short-term max (3 s), true-peak estimé par
  suréchantillonnage 4× (sinc fenêtré Hann rayon 8, gain DC normalisé,
  interpolation seulement là où le support du noyau est complet),
  pic échantillon, RMS.
- `ducking.py` — ducking piloté par le signal clé réel (enveloppe
  attack/release unipolaire, gain lié entre canaux), aperçu mesuré
  avant/après obligatoire, application seulement avec l'aperçu exact.

## Contrat

### Mesures bornées, unités explicites

Chaque champ porte son unité (`integrated_lufs`, `true_peak_dbtp`,
`sample_peak_dbfs`, `duration_s`, `sample_rate_hz`…) et `to_dict()` émet
un bloc `units` (`LUFS`/`dBTP`/`dBFS`/`s`/`Hz`). `validate_meter_reading_dict`
relit une mesure sérialisée : unités exactes, ensemble de champs exact,
bornes et cohérences physiques revérifiées (intégré ≤ momentary max,
true-peak ≥ pic échantillon, RMS ≤ pic, durée compatible avec la
fréquence). Plage meter : LUFS [−70, +40], dBTP [−70, +19],
pic/RMS [−70, +12,05] dBFS — les maxima couvrent toute entrée admise
(|échantillon| ≤ 4,0) ; au-delà, refus explicite, jamais de clamp.

**Aucun faux nombre** : silence, niveau sous le plancher −70 ou intégré
sous la porte absolue ⇒ champ `None` + drapeaux `is_silent` /
`below_absolute_gate`. Signal < 400 ms ⇒ `gating="single_block_short_signal"`
explicite, pas un intégré BS.1770 prétendu.

### Ducking typé, sans clamp silencieux

`DuckingParams` (gelé, validé à la construction) :

| Paramètre | Unité | Bornes |
|---|---|---|
| `threshold_dbfs` | dBFS | [−60, 0] |
| `ratio` | ratio:1 | [1, 20] |
| `attack_ms` | ms | [0,1, 1000] |
| `release_ms` | ms | [10, 5000] |
| `max_reduction_db` | dB | [0, 24] |
| `knee_db` | dB | [0, 24] |

Hors bornes, NaN, infini, booléen ou texte ⇒ refus typé. Le plafond
`max_reduction_db` est un paramètre explicite, et l'aperçu rapporte
`capped_fraction` (part des échantillons plafonnés) : rien n'est écrêté
en silence. Réduction au-dessus du seuil :
`dépassement × (1 − 1/ratio)`, genou doux quadratique si `knee_db > 0`.

### Sidechain par asset_id

`SidechainSource(source_asset_id, target_asset_id)` : identifiants
d'asset (`[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, jamais un chemin, `..`
refusé), auto-sidechain (source == cible) refusé. La clé est le signal
réel de l'asset source : une clé silencieuse produit une réduction
exactement 0 (le défaut historique « clip silencieux qui duck quand
même » est impossible par construction, et testé).

### Aperçu mesure avant/après obligatoire

`preview_ducking(...)` mesure avant/après (LUFS intégré, dBTP, deltas en
LU/dB, réduction max/moyenne, `capped_fraction`, courbe de réduction max
par tranche de 10 ms) sans livrer le signal traité.
`apply_ducking(preview, ...)` refuse sans aperçu (`apercu_manquant`) et
**recalcule l'aperçu complet** avant d'appliquer : paramètre retouché,
signal ou routage différent, ou aperçu forgé à statistiques mensongères
⇒ `apercu_incoherent`. L'aperçu porte aussi `preview_id` (SHA-256 des
paramètres, asset_id, fréquence et échantillons exacts) pour le journal
et l'approbation du geste exact.

Bornes d'entrée : 1–2 canaux, longueurs égales cible/clé, fréquence
8 000–192 000 Hz entière, ≤ 480 000 échantillons/canal (prototype pur :
l'appelant découpe), échantillons finis |x| ≤ 4,0.

## Calculs de référence (signaux synthétiques déterministes)

Vérifiés par les tests, valeurs analytiques d'abord :

| Cas | Attendu analytique | Prototype |
|---|---|---|
| Coefficients K à 48 kHz | publiés BS.1770 (b₁=[1,53512485958697, −2,69169618940638, 1,19839281085285]…) | égaux à 10⁻¹² |
| Sinus 1 kHz 0 dBFS, stéréo, 1 s, 48 kHz | intégré ≈ 0,0 LUFS (référence EBU), RMS −3,0103 dBFS | +0,007 LUFS, TP 0,00 dBTP |
| Même sinus, mono | ≈ −3,0 LUFS | −3,004 LUFS |
| Même sinus à −20 dB d'amplitude | exactement −20 LU sous le mono plein niveau | écart −20,00 LU |
| Sinus fs/4 déphasé π/4 | pic échantillon −3,01 dBFS, pic vrai 0 dBTP | estimé +0,011 dBTP (erreur +0,011 dB) |
| DC constant 0,5 | true-peak = 0,5 exact | 0,5 à 10⁻¹² |
| Silence / sinus −80 dBFS | aucun niveau mesurable | `None` + drapeaux, pas −70 clampé |
| 1 s fort + 3 s à −50 dB | porte relative exclut le quasi-silence | intégré à < 1 LU du fort seul |
| Ducking, clé DC 0,5 (−6,0206 dBFS), seuil −18 dBFS, ratio 3 | réduction régime établi 11,9794 × 2/3 = 7,9863 dB | max 7,986 dB, delta intégré ≈ −7,93 LU |
| Enveloppe, échelon A | env[n] = A·(1−(1−coeff)ⁿ⁺¹), coeff = 1−exp(−1/(τ·fs)) | égal à 10⁻¹², release géométrique vérifiée |
| Genou doux 12 dB au seuil, ratio 3 | (2/3)·(6²/24) = 1,0 dB | 1,0 dB exact |
| Plafond 6 dB, clé 0 dBFS, ratio 20 | réduction brute ≈ 17,1 dB plafonnée à 6 | max 6,0 dB, `capped_fraction` > 0,9 rapportée |

Point d'attention mesuré : dans le cas ducking de référence, le delta
true-peak est ≈ 0 dB malgré −7,93 LU, parce que l'attaque (10 ms) laisse
passer le premier pic. C'est exactement le genre d'écart que l'aperçu
avant/après doit montrer avant approbation — d'où les deux deltas
(LUFS **et** dBTP) obligatoires dans l'aperçu.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.audio_meter_ducking_sim.tests.test_audio_meter_ducking_sim
# Ran 30 tests in ~8 s — OK
```

30 tests : références analytiques ci-dessus + refus négatifs (paramètres
hors bornes/NaN/infini/booléen/texte, échantillons NaN/infini/|x|>4,
fréquences hors bornes ou non entières, asset_id chemin/traversal/
auto-sidechain, longueurs différentes, aperçu absent/retouché/forgé,
lecture sérialisée trafiquée : unités, champs, NaN, incohérences
physiques). La passe critique a trouvé et corrigé trois failles avant
livraison : plage meter initiale [+12] incohérente avec l'entrée admise
|x| ≤ 4 (sinus stéréo amplitude 4 refusé à tort), aperçu forgé à
statistiques mensongères accepté sur le seul id, lectures incohérentes
(intégré > momentary) acceptées.

## Non vérifié / reste exact

- **Écoute réelle** : aucune. Ni le ducking (pompage, intelligibilité
  voix sur musique) ni le meter n'ont été entendus/confrontés sur média
  réel ; les chiffres locaux cités en contexte (ducking 8,42 dB,
  −13,97 LUFS) ne sont pas reproduits ici.
- **Portage Rust** : rien n'est porté dans SoundCraft (`crates/mix`,
  bus de clé, UI meter/ducking temps réel) ; ce contrat Python pur est
  la référence à porter, performances temps réel non mesurées
  (~1,8 s pour mesurer 1 s stéréo 48 kHz en Python pur).
- **Meter non certifié** : pas de confrontation à un meter EBU R128 de
  référence (ffmpeg loudnorm/ebur128, pyloudnorm) sur signaux de test
  officiels ; transitoire du filtre K en début de signal non compensé ;
  true-peak = estimation 4× à noyau tronqué (erreur mesurée +0,011 dB
  sur le cas fs/4, non bornée sur tout signal), bords non interpolés ;
  > 2 canaux et poids BS.1770 surround non couverts.
- **Branchement** : aucun outil MCP, aucune UI, aucune approbation
  réelle consommant `preview_id` ; l'alignement avec `p1_audio/`
  (sidechain existant) et le socle jobs/approbation P0 reste à faire
  par les zones concernées, MCP en dernier.
