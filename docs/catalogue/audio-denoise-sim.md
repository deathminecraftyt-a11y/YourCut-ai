# Contrat réduction bruit audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_denoise_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320 : ligne 521
« Réduction du bruit » (`yourcut.audio.noise_reduce`) et ligne 524
« Suppression des bruits de fond »
(`yourcut.audio.background_noise_remove`), toutes deux
`codee_non_prouvee` (afftdn ffmpeg existant, séparation IA absente).
Ce prototype fixe le **contrat IA** manquant : paramètres bornés,
licence modèle + poids, aperçu sur mesures déclarées, **aucun
traitement réel** — aucun échantillon n'entre ni ne sort, aucune E/S
(vérifié par grep : ni `open`, ni socket, ni subprocess, ni ffmpeg).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `DenoiseParams`, `ModelDescriptor` (licence du code
  **et** des poids), `DeclaredMeasurements`, `DenoiseRequest`
  (source/sortie distinctes, mesures de la source, `high_cut_hz` <
  Nyquist déclaré), erreurs typées `AudioDenoiseError` (code stable),
  relecture sérialisée `validate_request_dict` /
  `validate_measurements_dict` (champs et unités exacts).
- `preview.py` — `preview_denoise` (intervalles), `match_factor`
  (adéquation mode/type de bruit), `validate_preview_dict` (recalcul
  exact, forgé refusé), `freeze_plan` (plan exact approuvable,
  `processing_performed=False`, n'exécute rien).

## Bornes (refus fail-closed, jamais de clamp)

| Paramètre | Unité | Bornes |
|---|---|---|
| `mode` | — | `stationnaire` / `non_stationnaire` / `voix_isolee` |
| `strength` / `wet_mix` | ratio | [0, 1] |
| `max_attenuation_db` | dB | [0, 30] |
| `sensitivity_db` | dB | [0, 24] |
| `low_cut_hz` / `high_cut_hz` | Hz | [20, 500] / [1 000, 24 000], < Nyquist |
| mesures déclarées | dBFS | pic/RMS/plancher/voix [−90, 0], plancher ≤ RMS ≤ pic, voix ≤ pic, sr entière [8 000, 192 000], 1–2 canaux, durée [0,01 s, 24 h] |

Licence modèle **et** poids : permissives seulement en processus
(MIT, Apache-2.0, BSD-2/3-Clause, ISC, CC0-1.0) ; GPL/AGPL seulement
avec `engine_kind="moteur_separe"` (drapeau + warning dans l'aperçu) ;
inconnue, vide, propriétaire ou NC/ND ⇒ refus. La déclaration n'est
pas une preuve : vérification réelle hors prototype.

NaN, infini, booléen déguisé, texte, champ inconnu/manquant, unité
fausse, `asset_id` chemin/traversal, écrasement de l'original,
mesures d'un autre asset ⇒ refus typé. Silence déclaré ⇒ tous les
niveaux `None` ; voix non déclarée ⇒ SNR `None`, jamais inventé.

## Aperçu sur mesures déclarées (modèle déclaré, pas un rendu)

- Plafond d'atténuation `strength × max_attenuation_db × wet_mix`,
  facteur d'adéquation mode/bruit (1,0 adapté ; 0,5 stationnaire face
  à du non-stationnaire ; 0,6 bruit `inconnu` + warning).
- Atténuation prédite : **intervalle** [0,5 × plafond × facteur,
  plafond × facteur] ; perte voix [0, strength² × 3 dB] (× 0,5 si
  `preserve_voice`) ; gain SNR = [att. basse − perte haute, att.
  haute] ; plancher et voix prédits en intervalles dBFS.
- Plancher prédit sous −90 dBFS : signalé
  (`plancher_predit_sous_plancher_de_mesure`), **pas clampé** — ce
  n'est pas une mesure possible, juste la sortie du modèle déclaré.
- `artefact_risk` faible/modéré/élevé/sans_objet, warnings
  (`mode_inadapte_au_bruit_declare`, `snr_declare_sous_sensibilite`,
  `force_elevee_risque_artefacts`, `moteur_separe_requis`…).
- `sensitivity_db` ne sert qu'au warning SNR ; la bande
  `low_cut_hz`/`high_cut_hz` est validée mais **non modélisée**
  spectralement ; `transients_not_modeled=True` toujours.
- `preview_id` = SHA-256 canonique de la demande ; `freeze_plan`
  recalcule l'aperçu complet : retouché/forgé ⇒ `apercu_incoherent`,
  absent ⇒ `apercu_manquant`.

Référence analytique testée : strength 0,5, atténuation max 20 dB,
mode/bruit non-stationnaires, plancher −50, voix −20 dBFS ⇒ SNR
déclaré 30 dB, atténuation [5 ; 10] dB, perte voix [0 ; 0,375] dB,
plancher prédit [−60 ; −55] dBFS, gain SNR [4,625 ; 10] dB.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.audio_denoise_sim.tests.test_audio_denoise_sim
# Ran 16 tests in 0.004s — OK
grep -RnE "open\(|socket|subprocess|ffmpeg|requests|urllib|os\.|pathlib" \
  yourcut/catalogue/audio_denoise_sim/   # aucun résultat
```

16 tests : référence analytique, silence sans faux nombre, voix
inconnue, mode inadapté/bruit inconnu, force nulle, risque élevé,
plancher sous mesure signalé non clampé, moteur séparé copyleft,
intervalles ordonnés sur grille déterministe (5 forces × 5 bruits),
aller-retours dict + JSON, plan figé, aperçu forgé (dataclass et
dict) refusé, et refus négatifs (bornes/NaN/booléen/texte, licences
code et poids, mesures incohérentes, écrasement, traversal, autre
asset, Nyquist, dicts trafiqués/unités fausses).

## Non vérifié / reste exact

- **Aucun audio réel** : ni écoute, ni atténuation mesurée, ni modèle
  chargé ; les facteurs d'adéquation et la perte voix sont un modèle
  déclaré du prototype, **pas calibrés** sur un modèle réel
  (DeepFilterNet ou autre) ni sur dialogue réel. Provenance des
  mesures déclarées (meter) non prouvée.
- **Licence** : seule la déclaration SPDX est contrôlée ; licence
  réelle du code/poids d'un modèle candidat, et conformité du moteur
  séparé, restent à vérifier avant tout branchement.
- **Branchement** : rien n'est porté dans `engines/ffmpeg/dialogue.py`
  ni SoundCraft, aucune UI, aucun outil MCP ; exécution du plan figé,
  approbation du geste exact et preuve avant/après mesurée (SNR réel)
  restent à faire, MCP en dernier. Statuts matrice 521/524 inchangés
  (`codee_non_prouvee`).
