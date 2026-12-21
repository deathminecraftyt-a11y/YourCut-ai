# Contrat séparation stems audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/stems_separate_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320 : lignes 532
« Séparation voix/musique » (`yourcut.audio_separate_voice_music`), 533
« Séparation des instruments » (`yourcut.audio_separate_instruments`),
534 « Extraction de la voix » (`yourcut.audio_extract_voice`), 535
« Extraction de la musique » (`yourcut.audio_extract_music`) et 653
« Séparation des sources audio » (`yourcut.audio_separate_sources`),
toutes `moteur_separe` (aucun moteur de séparation dans le code). Ce
prototype fixe le **contrat** manquant : stems fermés, licence modèle +
poids, aperçu sur mesures déclarées, **aucun modèle réel** — aucun
échantillon n'entre ni ne sort, aucune E/S (vérifié par grep : ni
`open`, ni socket, ni subprocess, ni ffmpeg, ni Demucs/Spleeter).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `SeparateParams`, `ModelDescriptor` (licence du code
  **et** des poids, empreinte SHA-256 déclarée des poids, jeu de stems
  supporté, vitesse déclarée en × temps réel), `DeclaredMeasurements`,
  `SeparateRequest` (une sortie par stem demandé, distinctes et
  distinctes de la source, mesures de la source, droits source
  confirmés obligatoires), erreurs typées `StemsSeparateError` (code
  stable), relecture sérialisée `validate_request_dict` /
  `validate_measurements_dict` (champs et unités exacts).
- `preview.py` — `preview_separation`, `validate_preview_dict`
  (recalcul exact, forgé refusé), `freeze_plan` (plan exact
  approuvable, `processing_performed=False`, n'exécute rien).

## Stems fermés (aucun stem libre)

| Mode | Jeu exact du modèle | Demande |
|---|---|---|
| `deux_stems` | `vocals`, `accompaniment` | sous-ensemble non vide |
| `quatre_stems` | `vocals`, `drums`, `bass`, `other` | sous-ensemble non vide |
| `six_stems` | `vocals`, `drums`, `bass`, `guitar`, `piano`, `other` | sous-ensemble non vide |

Le mode doit égaler exactement le jeu déclaré du modèle
(`mode_non_supporte_par_modele`) ; stem inconnu, hors mode, doublon,
jeu modèle inventé (ex. `vocals`+`drums`) ⇒ refus typé. Ordre de
sortie canonique : vocals, drums, bass, guitar, piano, other,
accompaniment.

## Bornes (refus fail-closed, jamais de clamp)

| Paramètre | Unité | Bornes |
|---|---|---|
| `shifts` | passes | entier [0, 10] |
| `overlap` | ratio | [0, 0,75] |
| `clip_mode` | — | `rescale` / `clamp` (jamais `none`) |
| `bit_depth` | bits | 16 / 24 / 32 |
| `normalize` | booléen | strict (pas de texte/nombre) |
| vitesse déclarée modèle | × temps réel | [0,05, 50], min ≤ max |
| mesures déclarées | — | sr entière [8 000, 192 000] Hz, 1–2 canaux, durée [0,01 s, 24 h], pic/RMS [−90, 0] dBFS, RMS ≤ pic, silence = pic et RMS `None` ensemble |
| `parts_energie` (optionnel) | ratio | clés exactement les stems demandés, chaque part (0, 1], somme ≤ 1, interdites sur silence déclaré |

Licence modèle **et** poids : permissives seulement en processus
(MIT, Apache-2.0, BSD-2/3-Clause, ISC, CC0-1.0) ; GPL/AGPL seulement
avec `engine_kind="moteur_separe"` (drapeau + warning dans l'aperçu) ;
inconnue, vide, propriétaire ou NC/ND ⇒ refus, pour le code comme pour
les poids. `weights_sha256` : 64 hexadécimaux minuscules requis
(déclarée, non vérifiée — aucun poids lu). Droits sur la source non
confirmés ⇒ `droits_non_confirmes`. NaN, infini, booléen déguisé,
texte, champ inconnu/manquant, unité fausse, `asset_id`
chemin/traversal, écrasement de l'original, sorties partagées ou
incomplètes, mesures d'un autre asset ⇒ refus typé. La déclaration de
licence n'est pas une preuve : vérification réelle hors prototype.

## Aperçu sur mesures déclarées (modèle déclaré, pas un rendu)

- Taille WAV estimée par stem : `round(durée × sr) × canaux ×
  (bit_depth/8) + 44` octets d'en-tête ; total = somme des stems
  demandés seulement.
- Durée de calcul en **intervalle** : `durée × (1+shifts) /
  (1−overlap)` divisé par la vitesse déclarée [min, max] ; warning
  permanent `vitesse_declaree_non_calibree_materiel_non_precise`.
- Niveaux par stem : uniquement si `parts_energie` déclarées,
  `RMS_stem = RMS_mix + 10·log10(part)` ; sans parts, `None` (jamais
  inventé) + warning ; part résiduelle `1 − somme` rapportée, warning
  si > 0,1. Le pic par stem n'est **jamais** déduit (`None` toujours).
- `quality_risk` faible/modéré/élevé/sans_objet : heuristique déclarée
  (mono, sr < 44 100, pic > −0,3 dBFS ⇒ élevé ; shifts ou overlap à 0
  ⇒ modéré ; silence ⇒ sans_objet), **non calibrée**.
  `leakage_not_modeled=True` toujours : fuite entre stems et artefacts
  non prédits.
- Warnings : moteur séparé, mono, sr basse, source proche écrêtage,
  shifts/overlap élevés, normalisation désactivée, silence déclaré…
- `preview_id` = SHA-256 canonique de la demande ; `freeze_plan`
  recalcule l'aperçu complet : retouché/forgé ⇒ `apercu_incoherent`,
  absent ⇒ `apercu_manquant`.

Référence analytique testée : 60 s, 48 kHz, stéréo, 16 bits, deux
stems, parts 0,25/0,75, RMS mix −14 dBFS, shifts 1, overlap 0,25,
vitesse déclarée [2, 4]× ⇒ 11 520 044 octets/stem, total 23 040 088,
calcul [40 ; 80] s, RMS prédits −20,02 / −15,25 dBFS, résidu 0.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.stems_separate_sim.tests.test_stems_separate_sim
# Ran 14 tests in 0.010s — OK
grep -RnE "open\(|socket|subprocess|ffmpeg|requests|urllib|os\.|pathlib|demucs|spleeter" \
  yourcut/catalogue/stems_separate_sim/   # aucun résultat
```

14 tests : référence analytique, sous-ensemble 4 stems sans parts
(niveaux `None`), six stems + résidu, silence/risques, moteur séparé
copyleft, aller-retours dict + JSON, plan figé, aperçu forgé
(dataclass et dict) refusé, grille shifts×overlap (intervalles
ordonnés, tailles 24 bits), et refus négatifs (stems fermés/mode/jeu
modèle, licences code et poids, bornes/NaN/booléen, mesures et parts
incohérentes, sorties/droits/traversal/autre asset, dicts
trafiqués/unités fausses).

## Non vérifié / reste exact

- **Aucun audio réel, aucun modèle** : ni écoute, ni séparation
  mesurée, ni modèle candidat choisi/chargé ; taille WAV, durée de
  calcul, RMS par stem et risque qualité sont le modèle déclaré du
  prototype, **non calibrés** sur un modèle réel (type Demucs) ni sur
  un mix réel. Fuite entre stems, artefacts, provenance des mesures et
  des parts d'énergie déclarées non prouvés.
- **Licence** : seules les déclarations SPDX et l'empreinte sont
  contrôlées ; licence réelle du code/poids d'un modèle candidat,
  conformité du moteur séparé et droits réels sur la source restent à
  vérifier avant tout branchement.
- **Branchement** : rien n'est porté dans les moteurs ni SoundCraft,
  aucune UI, aucun outil MCP ; choix du modèle libre, processus isolé,
  exécution du plan figé, approbation du geste exact et preuve qualité
  par stem sur mix réel restent à faire, MCP en dernier. Statuts
  matrice 532/533/534/535/653 inchangés (`moteur_separe`).
