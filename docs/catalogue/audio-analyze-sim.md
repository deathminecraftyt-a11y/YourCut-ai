# Contrat analyse audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_analyze_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320 : aucune
ligne « analyse audio IA » unique n'existe ; contrat transversal aux
lignes 531 « Détection du clipping » (`yourcut.audio_detect_clipping`),
539/540 rythme/battements, 553 « Mesure LUFS », 560 « Identification
des locuteurs » (`moteur_separe`) et 619 « Détection des silences ».
Statuts matrice inchangés. Ce prototype fixe la **demande commune**
(analyses bornées, licence modèle + poids, aperçu de faisabilité sur
mesures déclarées, forme exacte du résultat déclaré) : **aucune
analyse réelle** — aucun échantillon n'entre ni ne sort, aucune E/S
(vérifié par grep : ni `open`, ni socket, ni subprocess, ni ffmpeg).

Hors périmètre, refusé par construction (analyse inconnue) :
transcription, émotion, identification nominative d'un locuteur.
Seule une diarisation anonyme (`locuteur_1`..`locuteur_32`) avec
`consentement_voix=True` est contractée ; consentement sans analyse
locuteurs refusé aussi (minimisation).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `AnalyseParams` (8 analyses admises, ordre
  canonique, doublons/inconnues refusés), `ModelDescriptor` (licence
  du code **et** des poids), `DeclaredMeasurements`,
  `AnalyzeRequest` (lecture seule, aucun asset de sortie, mesures du
  même asset, segment minimal possible dans la durée), erreurs typées
  `AudioAnalyzeError` (code stable), relecture sérialisée
  `validate_request_dict` / `validate_measurements_dict` (champs et
  unités exacts).
- `preview.py` — `preview_analyze` : par analyse, statut
  `faisable`/`degrade`/`indetermine` et intervalle de plafond de
  confiance, fenêtres estimées, plafond de segments, intervalle de
  coût de calcul déclaré, warnings ; `validate_preview_dict`
  (recalcul exact, forgé refusé), `freeze_plan` (plan exact
  approuvable, `analysis_performed=False`, n'analyse rien).
- `results.py` — `validate_result_dict` : forme exacte acceptée d'un
  résultat **déclaré** par le futur moteur (segments bornés à la
  durée, sans chevauchement dans une analyse, silence ne chevauchant
  ni parole/musique ni locuteur, confiance ≥ seuil demandé,
  métrique seulement si l'analyse est demandée, numérotation
  locuteurs sans trou). `provenance="declaree_non_verifiee"` imposée :
  valider la forme ne prouve pas le contenu.

Analyses admises : `loudness`, `cretes_clipping`, `silences`,
`parole_musique`, `tempo_battements`, `tonalite`, `bruit_fond`,
`locuteurs` (segments seulement pour `silences`, `parole_musique`,
`locuteurs` ; métriques seulement pour les autres).

## Bornes (refus fail-closed, jamais de clamp)

| Paramètre | Unité | Bornes |
|---|---|---|
| `window_ms` / `hop_ms` | ms | [50, 5 000] / [10, 5 000], pas ≤ fenêtre |
| `min_confidence` | ratio | [0, 1] |
| `min_segment_ms` / `max_segments` | ms / segments | [100, 10 000] / [1, 10 000] |
| mesures déclarées | — | sr entière [8 000, 192 000] Hz, 1–8 canaux, durée [0,01 s, 24 h], pic/RMS/plancher/voix [−90, 0] dBFS (plancher ≤ RMS ≤ pic, voix ≤ pic), LUFS [−70, 0], crête vraie [−90, +6] dBTP ≥ pic, ratios [0, 1] disjoints (silence+parole+musique ≤ 1), clipping > 0 ⇒ pic ≥ −0,3 dBFS |
| résultat déclaré | — | segment dans la durée, ≥ `min_segment_ms`, confiance [seuil, 1], tempo [30, 300] bpm, tonalité `C_majeur`…`B_mineur`, locuteurs 1–32 |

Licence modèle **et** poids : permissives seulement en processus
(MIT, Apache-2.0, BSD-2/3-Clause, ISC, CC0-1.0) ; GPL/AGPL seulement
avec `engine_kind="moteur_separe"` (drapeau + warning dans l'aperçu) ;
inconnue, vide, propriétaire ou NC/ND ⇒ refus. La déclaration n'est
pas une preuve : vérification réelle hors prototype.

NaN, infini, booléen déguisé, texte, champ inconnu/manquant, unité
fausse, `asset_id` chemin/traversal, mesures d'un autre asset,
analyse inconnue/dupliquée, locuteurs sans consentement ⇒ refus
typé. Silence déclaré ⇒ niveaux/LUFS/crête `None`, ratios
parole/musique `None` ou 0 ; mesure optionnelle absente ⇒ `None`,
jamais inventée, et l'aperçu dégrade ou déclare `indetermine`.

## Aperçu sur mesures déclarées (modèle déclaré, pas une analyse)

- Aucun résultat inventé : ni tempo, ni tonalité, ni segment — par
  analyse seulement un statut et un intervalle de plafond de
  confiance [plafond − 0,25, plafond] (plafond ≤ 0,99). Exemples de
  règles déclarées : LUFS déclaré ⇒ `loudness` faisable 0,98, sinon
  dégradé 0,70 ; ratios parole/musique absents ⇒ `indetermine` 0,40 ;
  tempo/tonalité : durée < 5 s / 3 s ou musique déclarée absente ⇒
  `indetermine` ; SNR global déclaré < 10 dB ⇒ parole/locuteurs
  dégradés ; silence déclaré ⇒ tout `indetermine` sauf `silences`.
- Fenêtres estimées `⌊(durée − fenêtre)/pas⌋ + 1` (1 si fenêtre plus
  longue que la durée, avec warning) ; segments max estimés =
  min(`max_segments`, analyses à segments × fenêtres).
- Coût de calcul : coûts déclarés par fenêtre (0,2–4,0 ms selon
  l'analyse, table `COST_MS_PER_WINDOW`), intervalle [0,5 ×, 2 ×] le
  total — modèle du prototype, **pas mesuré** sur un moteur réel.
- Warnings déterministes (`risque_clipping_declare`,
  `plafond_confiance_sous_seuil_demande`, `moteur_separe_requis`…) ;
  `preview_id` = SHA-256 canonique de la demande ; `freeze_plan`
  recalcule l'aperçu complet : retouché/forgé ⇒ `apercu_incoherent`,
  absent ⇒ `apercu_manquant`.

Référence analytique testée : 60 s, fenêtre 1 000 ms, pas 500 ms,
analyses loudness+silences+parole_musique, LUFS et ratios déclarés ⇒
119 fenêtres, 238 segments max estimés, calcul [0,16065 ; 0,6426] s,
statuts tous `faisable`, plafonds 0,98 / 0,95 / 0,90, aucun warning.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.audio_analyze_sim.tests.test_audio_analyze_sim
# Ran 17 tests in 0.006s — OK
grep -RnE "open\(|socket|subprocess|ffmpeg|requests|urllib|os\.|pathlib" \
  yourcut/catalogue/audio_analyze_sim/   # aucun résultat
```

17 tests : référence analytique, silence sans faux nombre, mesures
absentes dégradé/indéterminé, clipping + moteur séparé, fenêtre
longue/plafond segments, intervalles ordonnés sur grille
déterministe (4 durées × 4 ratios), aller-retours dict + JSON, plan
figé, aperçu forgé refusé, résultat déclaré valide et locuteurs
anonymes cohérents, résultats incohérents refusés (autre asset,
provenance forgée, métrique non demandée, chevauchement silence,
hors durée, sous seuil, étiquette libre, nom de locuteur,
numérotation à trou), et refus négatifs (analyses
inconnues/dupliquées, bornes/NaN/booléen, consentement, licences
code et poids, mesures incohérentes dont ratios disjoints,
traversal, dicts trafiqués/unités fausses). Passe critique hostile
appliquée avant livraison : types non hachables rendus en erreur
typée, ratios silence+parole+musique > 1 refusés, plafond de
segments contrôlé avant parsing, numérotation locuteurs sans trou.

## Non vérifié / reste exact

- **Aucun audio réel** : ni écoute, ni analyse mesurée, ni modèle
  chargé ; statuts, plafonds de confiance et coûts par fenêtre sont
  un modèle déclaré du prototype, **non calibrés** sur un modèle réel
  ni sur dialogue/musique réels. Provenance des mesures déclarées
  (meter/probe) non prouvée, et un résultat déclaré validé en forme
  peut être faux en contenu.
- **Licence et consentement** : seule la déclaration SPDX et le
  drapeau `consentement_voix` sont contrôlés ; licence réelle du
  code/poids d'un modèle candidat, conformité du moteur séparé et
  recueil réel du consentement restent à vérifier avant branchement.
- **Branchement** : rien n'est porté dans les moteurs existants
  (loudness/clipping/silences déjà partiellement codés ailleurs),
  aucune UI, aucun outil MCP ; exécution du plan figé par un moteur
  séparé, approbation du geste exact et preuve sur audio réel
  (segments/métriques mesurés contre vérité terrain) restent à
  faire, MCP en dernier. Statuts matrice 531/539/540/553/560/619
  inchangés.
