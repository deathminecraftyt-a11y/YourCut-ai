# Contrat EQ/compresseur audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_eq_comp_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320 : ligne 506
« Égaliseur » (`yourcut.audio.eq_set`, EQ 7-Band SoundCraft) et ligne
507 « Compression » (`yourcut.audio.compressor_set`), toutes deux
`codee_non_prouvee`. Ce prototype fixe le **contrat IA** manquant :
paramètres bornés + aperçu sur mesures déclarées, **aucun traitement
audio réel** — aucun échantillon n'entre ni ne sort, aucune E/S
(vérifié par grep : ni `open`, ni socket, ni subprocess, ni ffmpeg).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `EqBand`, `CompressorParams`, `EqCompChain`,
  `DeclaredMeasurements`, erreurs typées `EqCompError` (code stable),
  relecture sérialisée `validate_chain_dict` /
  `validate_measurements_dict` (champs et unités exacts).
- `preview.py` — `preview_eq_comp` (aperçu statique), `gain_reduction_db`
  (courbe statique, genou doux quadratique), `validate_preview_dict`
  (recalcul exact, forgé refusé), `freeze_plan` (fige le plan exact
  approuvable, `processing_performed=False`, n'exécute rien).

## Bornes (refus fail-closed, jamais de clamp)

| Paramètre | Unité | Bornes |
|---|---|---|
| bandes | — | 1 à 7, types `low_shelf`/`peaking`/`high_shelf` (shelves aux extrémités seulement) |
| `frequency_hz` | Hz | [20, 20 000], strictement croissantes, écart ≥ 2 demi-tons, < Nyquist de la sr déclarée |
| `gain_db` | dB | [−24, +24] par bande, cumul [−36, +36] |
| `q` | Q | [0,3, 18] |
| `threshold_dbfs` | dBFS | [−60, 0] |
| `ratio` | ratio:1 | [1, 20] (> 20 = limiteur ligne 508, refusé ici) |
| `attack_ms` / `release_ms` | ms | [0,1, 1 000] / [10, 5 000] |
| `knee_db` / `makeup_gain_db` | dB | [0, 24] / [0, 24] |
| mesures déclarées | dBFS/LUFS | pic/RMS/bandes [−70, 0], RMS ≤ pic, LUFS ≤ pic + 6, sr entière [8 000, 192 000], 1–2 canaux |

NaN, infini, booléen déguisé en nombre, texte, champ inconnu/manquant,
unité fausse, `asset_id` chemin/traversal ⇒ refus typé. Silence déclaré
⇒ pic/RMS/LUFS/bandes obligatoirement `None` (aucun faux nombre) ;
LUFS inconnu ⇒ intervalle LUFS `None`, pas une invention.

## Aperçu sur mesures déclarées (modèle statique, pas un rendu)

- Par bande : niveau déclaré + gain.
- Pic : **borne supérieure prudente** `pic + somme des gains positifs`
  (les bandes se recouvrent), puis courbe statique du compresseur et
  makeup ; borne inférieure symétrique avec le cumul négatif.
- RMS/LUFS : **intervalle** [cumul négatif − GR(pic borne),
  cumul positif − GR(niveau borne)] + makeup — sans signal, on ne sait
  pas où est l'énergie dans le spectre, donc pas de faux nombre précis.
- `headroom_db`, `exceeds_full_scale_upper_bound` et avertissements
  (`eq_band_above_full_scale`, `low_headroom_upper_bound`,
  `makeup_gain_applied_in_preview`, désactivations, silence).
- `temporal_behavior_not_modeled=True` toujours : attack/release sont
  validés mais **non modélisés** (pompage, distorsion d'attaque,
  true-peak inter-échantillon non prédits).
- `preview_id` = SHA-256 canonique chaîne + mesures ; `freeze_plan`
  recalcule l'aperçu complet : paramètre retouché, mesure différente
  ou aperçu forgé (dict ou dataclass construit à la main) ⇒
  `apercu_incoherent` ; sans aperçu ⇒ `apercu_manquant`.

Référence analytique testée : bandes +3/−2/+4 dB, pic −6, RMS −18,
LUFS −16, seuil −12, ratio 4, makeup +2 ⇒ pic EQ borne +1,0 dBFS,
GR 9,75 dB (13 × 3/4), pic prédit [−15,75 ; −6,75], RMS
[−27,75 ; −9,75], LUFS [−25,75 ; −9,25], headroom 6,75 dB.
Genou doux 12 dB au seuil, ratio 3 ⇒ GR = 1,0 dB exact ; ratio 1 ⇒ 0.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.audio_eq_comp_sim.tests.test_audio_eq_comp_sim
# Ran 19 tests in 0.005s — OK
```

19 tests : référence analytique ci-dessus, genou doux, dépassement
pleine échelle signalé, silence sans faux nombre, EQ/compresseur
désactivés (makeup ignoré), aller-retours dict + JSON, plan figé, et
refus négatifs (bornes bandes/compresseur, doublons/trop proches,
shelf au milieu, cumul > 36 dB, RMS > pic, silence incohérent,
asset_id chemin, Nyquist, nombre de bandes incohérent, dicts
trafiqués, aperçu forgé). Passe critique : aperçu forgé à la main
refusé au plan, monotonie de la GR et intervalles ordonnés vérifiés
sur grille déterministe.

## Non vérifié / reste exact

- **Aucun audio réel** : ni écoute, ni réponse fréquentielle mesurée,
  ni gain-reduction mesurée sur signal ; les mesures d'entrée sont
  déclarées par l'appelant et leur provenance (meter réel) n'est pas
  prouvée ici — le contrat meter/ducking voisin reste à brancher.
- **Modèle statique seulement** : attack/release, pompage, saturation,
  phase des filtres, recouvrement réel des bandes (la borne pic est
  prudente, pas exacte) et true-peak ne sont pas prédits.
- **Branchement** : rien n'est porté dans SoundCraft
  (`dsp/src/plugins/eq.rs`, `dynamics.rs`), aucune UI, aucun outil
  MCP ; l'exécution du plan figé par le moteur, l'approbation du geste
  exact et la preuve avant/après mesurée restent à faire, MCP en
  dernier. Statuts matrice 506/507 inchangés (`codee_non_prouvee`).
