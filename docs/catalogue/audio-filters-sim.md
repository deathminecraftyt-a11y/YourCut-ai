# Contrat filtres audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_filters_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320, section
10 (montage/traitement audio) : filtres fréquentiels correctifs,
distincts de l'EQ/compresseur lignes 506/507 (`audio_eq_comp_sim`,
gain de bande + dynamique) et adjacents aux lignes 524/525
(suppression bruits de fond / résonances, notch hum). Ce prototype
fixe le **contrat IA** : types fermés, paramètres bornés, aperçu sur
mesures déclarées, **aucun traitement audio réel** — aucun
échantillon n'entre ni ne sort, aucune E/S (vérifié par grep sur le
code hors tests : ni `open(`, ni socket, ni subprocess, ni ffmpeg,
ni requests/urllib).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `AudioFilter`, `FilterChain`, `SpectralProbe`,
  `DeclaredMeasurements`, erreurs typées `AudioFilterError` (code
  stable), relecture sérialisée `validate_chain_dict` /
  `validate_measurements_dict` (champs et unités exacts).
- `preview.py` — `response_db` / `chain_response_db` (modèle
  analytique déclaré), `preview_filters` (aperçu sur sondes),
  `validate_preview_dict` (recalcul exact, forgé refusé),
  `freeze_plan` (fige le plan exact approuvable,
  `processing_performed=False`, n'exécute rien).

## Types fermés et bornes (refus fail-closed, jamais de clamp)

| Type | Paramètres requis | Paramètres interdits (`None` exigé) |
|---|---|---|
| `high_pass` / `low_pass` | `cutoff_hz` [20, 20 000] Hz, `order` ∈ {1, 2, 4} (6/12/24 dB/oct) | `q`, `depth_db` |
| `band_pass` | `cutoff_hz` [20, 20 000] Hz, `q` [0,3, 30] | `order`, `depth_db` |
| `notch` | `cutoff_hz` [20, 20 000] Hz, `q` [0,3, 30], `depth_db` [−60, −6] dB | `order` |

Chaîne : 1 à 8 filtres ; doublon (type, cutoff) refusé même
désactivé ; parmi les activés, tout passe-haut < tout passe-bas
(sinon `bande_vide`) et `band_pass`/`notch` ne partagent pas la
même fréquence (`filtres_contradictoires`). Mesures déclarées :
pic/RMS/sondes [−70, 0] dBFS, RMS ≤ pic, LUFS ≤ pic + 6, sr entière
[8 000, 192 000], 1–2 canaux, 1 à 32 sondes strictement
croissantes, cutoff et sondes < Nyquist de la sr déclarée.

NaN, infini, booléen déguisé en nombre (y compris `order=True`),
texte, champ inconnu/manquant, unité fausse, `asset_id`
chemin/traversal, sous-classe déguisée ⇒ refus typé. Silence
déclaré ⇒ pic/RMS/LUFS/sondes obligatoirement `None` (aucun faux
nombre) ; LUFS inconnu ⇒ intervalle LUFS `None`, pas une invention.
Le niveau d'une sonde n'a pas de relation imposée au pic/RMS : sa
définition (bande, densité spectrale…) appartient à l'appelant et
reste à fixer au branchement du meter réel.

## Aperçu sur mesures déclarées (modèle analytique, pas un rendu)

Réponse en magnitude toujours ≤ 0 dB (atténuation seule) :

- `high_pass` Butterworth ordre n : `−10·log10(1 + (fc/f)^(2n))`
  (−3,01 dB à fc) ; `low_pass` symétrique ;
- `band_pass` : `−10·log10(1 + Q²·(f/fc − fc/f)²)` (0 dB à fc) ;
- `notch` : lorentzienne en dB `depth / (1 + (Q·(f/fc − fc/f))²)`,
  soit `depth_db` exactement à fc — profondeur finie **déclarée**,
  là où un vrai biquad tend vers −∞ (faux infini refusé).

Par sonde : niveau déclaré + réponse totale des filtres activés
(sans clamp : un niveau prédit sous −70 dBFS est signalé
`predicted_probe_below_declared_floor`, pas tronqué). Pic/RMS/LUFS :
**intervalle estimé borné par les sondes** [niveau + réponse min,
niveau + réponse max], étiqueté `probe_limited_estimate` — entre ou
hors sondes, la réponse réelle peut sortir de l'intervalle (creux
de notch entre deux sondes). Seule garantie **du modèle magnitude
seule** : `headroom_at_least_db = −pic` ; ce n'est pas une garantie
de rendu réel (la phase, non modélisée, peut relever un pic).
`phase_and_transient_not_modeled=True` toujours : phase, ringing,
pré-écho, transitoires et true-peak inter-échantillon non prédits.
`preview_id` = SHA-256 canonique chaîne + mesures ; `freeze_plan`
recalcule l'aperçu complet : paramètre retouché, mesure différente
ou aperçu forgé (dict ou dataclass construit à la main) ⇒
`apercu_incoherent` ; sans aperçu ⇒ `apercu_manquant`.

Référence analytique testée : HP 100 Hz ordre 2 + notch 50 Hz
Q 10 profondeur −30 dB + LP 8 000 Hz ordre 2 ; sondes
50/100/1 000/8 000 Hz à −20/−22/−24/−30 dBFS, pic −6, RMS −18,
LUFS −16 ⇒ réponses [−42,3045 ; −3,1430 ; −0,0022 ; −3,0103] dB,
niveaux prédits [−62,3045 ; −25,1430 ; −24,0022 ; −33,0103] dBFS,
pic estimé [−48,3045 ; −6,0022] dBFS, headroom modèle ≥ 6,0 dB,
avertissements `phase_and_transient_not_modeled`,
`probe_limited_estimate`, `strong_attenuation_at_probe`.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.audio_filters_sim.tests.test_audio_filters_sim
# Ran 19 tests in 0.004s — OK
```

19 tests : ancres analytiques (Butterworth −3,01 dB à fc,
−10·log10(17) à fc/2 ordre 2, band_pass 0 dB à fc, notch
profondeur exacte à fc), réponse ≤ 0 et monotonie HP sur grille
déterministe 20 Hz → ~20 kHz, référence ci-dessus, silence sans
faux nombre, LUFS inconnu, tout désactivé, sous-plancher non
clampé, aller-retours dict + JSON, plan figé, déterminisme/
sensibilité du `preview_id`, et refus négatifs (type inconnu,
paramètre inapplicable, ordre 3/`True`, bornes cutoff/Q/profondeur,
bande vide, band_pass+notch même fréquence, doublon désactivé,
9 filtres, RMS > pic, silence incohérent, sondes doublons,
asset_id traversal, Nyquist cutoff et sonde, dicts trafiqués,
aperçu forgé, sous-classe). Passe critique : le premier échec de
test venait du test lui-même (contribution LP à 50 Hz ≈ −6,6×10⁻⁹
dB ignorée dans l'attendu) — corrigé côté test, modèle inchangé.

## Non vérifié / reste exact

- **Aucun audio réel** : ni écoute, ni réponse fréquentielle
  mesurée, ni comparaison au biquad SoundCraft/FFmpeg réel ; les
  mesures d'entrée (dont la définition des niveaux de sonde) sont
  déclarées par l'appelant, leur provenance meter n'est pas prouvée.
- **Modèle magnitude seule** : phase/ringing/pré-écho, résonance Q
  des passe-haut/bas réels (absente du modèle Butterworth ici),
  profondeur réelle de notch selon l'implémentation, et true-peak
  ne sont pas prédits ; l'intervalle pic/RMS/LUFS est borné par les
  sondes, pas garanti.
- **Périmètre** : 1–2 canaux seulement (surround/ambisonique hors
  contrat), aucun gain/makeup (voir EQ ligne 506), aucune dynamique.
- **Branchement** : rien n'est porté dans SoundCraft ni FFmpeg,
  aucune UI, aucun outil MCP ; l'exécution du plan figé par le
  moteur, l'approbation du geste exact et la preuve avant/après
  mesurée restent à faire, MCP en dernier. Statuts matrice
  inchangés.
