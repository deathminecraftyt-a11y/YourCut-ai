# Plan socle QC unique `yourcut/qa/` — YourCut AI by Quantum

- Date : 2026-12-21 ~16:55 CET. Source : `cartographie-prototypes-integration.md`
  (§4.3 média/QC, §4.4 audio, §5 ordre d'intégration, étape 3).
- Nature : **plan seulement**. Aucun code modifié, aucun prototype branché,
  aucun commit/push, aucun MCP. Ce document est l'exception unique à la règle
  « plus de `plan-*` » de la cartographie §5.1 : il ne doit engendrer ni
  `qa-plan-*`, ni `plan-corrections-*`. La suite = du code et des tests.
- État mesuré à l'écriture : **24 dossiers `*_qc_sim`** dans
  `yourcut/catalogue/` (+ `qa_loudness_sim`, `audio_analyze_sim`), chacun
  `contract.py` + `test_contract.py` (+ `__init__`/`__main__`), logique pure,
  **0 import hors catalogue** (cartographie §1). Aucun test exécuté ici.

## 1. Point de départ réel : le socle existe déjà à moitié

`yourcut/qa/` n'est pas vide, et c'est lui le socle — pas un nouveau module :

| Existant | Rôle | À conserver tel quel |
|---|---|---|
| `analyze.py` (272 l.) | `analyze(path, preset_id, expected_duration_s, intentional)` → rapport JSON `pass/warn/fail`, `checks[]` (`code`, `severity`, `detail_fr`, `start_s`/`end_s`), `probe`, loudness, SHA256, `unverified` obligatoire | API et format de rapport (consommés par CLI/tests) |
| `runner.py` (41 l.) | FFmpeg/ffprobe sans shell, env allowlist, timeout, plafonds, via `engines._proc.run_bounded` | Seule voie d'exécution externe autorisée |
| `presets/` | `shorts-1080x1920-30.json`, `podcast-audio.json` versionnés : `expected` (codec/résolution/fps/48 kHz), `black`, `freeze`, `silence`, `loudness` (-14 LUFS ±1, fail ±2, true peak -1 dBTP) | Source unique des seuils |
| `alpha_mire.py` (342 l.) | QC alpha Effets→Montage, verdict JSON + `unverified` | Hors socle règles : cas spécial déjà prouvé, ne pas refactorer |
| `tests/test_synthetic.py` | 7 cas lavfi (sain, noir, noir intentionnel, gel+silence, écrêtage, mauvais format, corrompu) | Base des preuves de non-régression |

**Recouvrement décisif** : `analyze.py` implémente déjà, sur mesures FFmpeg
réelles, une partie de ce que les prototypes simulent en logique pure —
conteneur/format attendu, noir, gel, silence, loudness/true peak, durée.
Brancher les prototypes tels quels créerait donc **deux sources de verdict**
pour le même défaut. Le socle sert d'abord à empêcher ça.

## 2. Principe de réutilisation des prototypes (sans les brancher encore)

Les prototypes QC partagent une forme vérifiée sur les 4 prioritaires
(`container_qc_sim` 1 582 l., `loudness_dynamics_qc_sim` 1 012 l.,
`av_sync_qc_sim` 973 l., `black_freeze_qc_sim` 681 l., tests inclus) :
validation stricte d'entrée (clés fermées, rationnels `Fraction`, scan de
valeurs interdites, erreur typée `*QcError(ValueError)`), puis verdict pur
« mesure déclarée → seuil → résultat ». Ils ne mesurent rien : la mesure
leur est fournie.

Réutilisation retenue, en trois couches — **jamais d'import direct**
`yourcut.catalogue.*` depuis le produit (le compteur d'imports de la
cartographie §5 doit rester à 0 ; l'absorption se fait par portage relu) :

1. **Mesure** (produit, existe) : ffprobe/FFmpeg via `Runner`, passes
   partagées (probe unique, loudnorm/astats séparées — piège t17-b déjà
   prouvé, cf. `qa/README.md`). Aucune règle ne lance son propre FFmpeg.
2. **Règle** (portée du prototype) : fonction pure
   `evaluate(mesure, seuils_preset) -> list[Check]`, où `Check` reprend le
   format actuel (`code`, `severity` ok/warn/fail, `detail_fr`, timecodes).
   On porte la logique de verdict et ses cas limites testés ; on **jette**
   la validation d'entrée paranoïaque du prototype (clés fermées, scan
   récursif) sauf aux frontières externes : à l'intérieur du socle, la
   mesure vient du code produit, pas d'un appelant hostile. Garder cette
   validation partout doublerait la taille sans bénéfice.
3. **Seuils** (preset uniquement) : aucun seuil par défaut caché dans une
   règle. Si le prototype et le preset divergent (ex. loudness), le preset
   gagne et l'écart est noté dans le lot. Un preset sans section pour une
   règle = règle désactivée, pas règle aux seuils inventés.

Structure cible (à créer au lot 0, pas avant) :

```
yourcut/qa/
  analyze.py      # orchestration inchangée en façade
  runner.py       # inchangé
  contract.py     # NOUVEAU : types Mesure/Check, protocole Règle, registre
  rules/
    __init__.py   # registre ordonné, activé par preset
    container.py  av_sync.py  black_freeze.py  loudness.py  ... (par lot)
  presets/*.json  # sections ajoutées par lot, version incrémentée
  tests/          # tests portés des prototypes + cas synthétiques lavfi
```

## 3. Ordre de migration (lots, chacun livrable et prouvable seul)

### Lot 0 — Socle sans changement de comportement
`contract.py` + registre ; les checks actuels d'`analyze.py` deviennent les
premières règles (format, noir, gel, silence, loudness) à seuils et codes
identiques. Aucun prototype porté à ce stade.
**Preuve** : rapport JSON identique (golden diff) sur les 7 cas synthétiques
existants + `test_alpha_mire` inchangé ; `python3 -m unittest
yourcut.qa.tests.test_synthetic yourcut.qa.tests.test_alpha_mire -v` vert,
sortie collée au rapport de lot.

### Lot 1 — Défauts bloquants à l'export (priorité cartographie §4.3)
| Prototype | Portage | Réconciliation |
|---|---|---|
| `container_qc_sim` | Profils conteneur/codecs/bitrates comme données de preset | Remplace les comparaisons `expected` éparses d'`analyze.py`, codes de check conservés |
| `black_freeze_qc_sim` | Logique segments + intervalles intentionnels | Fusionne avec l'existant noir/gel/silence ; un seul verdict par segment |
| `loudness_dynamics_qc_sim` | Dynamique (LRA, segments) en plus LUFS/true peak actuels | **`qa_loudness_sim` gelé** (doublon, cartographie §4.4) : seuls ses cas de test non couverts sont repris, après diff |
| `av_sync_qc_sim` | Décalage A/V sur marqueurs/départs de flux | Nouveau : mesure à produire (start_time flux, corrélation si disponible) ; si la mesure réelle n'est pas fiable, règle en `warn` + `unverified`, jamais `fail` inventé |

**Preuve par règle** : tests du prototype adaptés (entrées pures) **et**
au moins un cas lavfi réel par règle (fichier sain = pass, défaut fabriqué
= fail au bon timecode), rapport JSON joint. Sans cas réel, la règle reste
« codée non prouvée » dans la matrice, pas « prouvée ».

### Lot 2 — Audio (même socle, cartographie §4.4)
`audio_click_qc_sim`, `audio_distortion_qc_sim`, `stereo_phase_qc_sim`
portés comme règles ; `audio_analyze_sim` **pas une règle** : fournisseur
de mesures déclarées éventuel, à n'absorber que si un appelant réel en a
besoin. Gelés : `audio_automation_sim`, `audio_event_sim`,
`audio_denoise/eq_comp/filters/meter_ducking_sim` (traitement, pas QC).
**Preuve** : idem lot 1, cas synthétiques audio (clics, écrêtage, phase
inversée) générés par lavfi/astats.

### Lot 3 — Image, timeline, texte (non bloquants par défaut : `warn`)
`frame_rate_qc_sim` (VFR), `letterbox_qc_sim`, `flash_qc_sim` (photosensibilité :
seul candidat `fail` du lot, seuil à valider sur contenu réel),
`safe_zone_qc_sim`, `subtitle_qc_sim` (structure, en lien `yourcut/captions/`),
`chapter_qc_sim`, `timeline_qc_sim`, `transition_qc_sim`,
`voiceover_timing_qc_sim`. Activation par preset seulement (ex. safe_zone
sur shorts, pas sur podcast).
**Preuve** : tests purs portés + 1 cas réel par règle activée dans un preset
livré ; règles non activées = non portées, pas portées « au cas où ».

### Lot 4 — Gelé, ne pas porter sans demande explicite
Cosmétiques/spéculatifs (cartographie §4.3) : `text_density_qc_sim`,
`effect_density_qc_sim`, `loop_seam_qc_sim`, `thumbnail_qc_sim`,
`compression_artifact_qc_sim`, `image_noise_qc_sim`,
`temporal_artifact_qc_sim`. Hors QC d'export : `asset_organization_qc_sim`
(organisation d'assets, autre famille). Détections `face/logo/object/
text_detect_sim`, `ocr_sim` : moteur séparé probable, hors socle logique
pure. Gel = aucun nouveau document, aucune extension ; suppression
seulement sur décision de Nlox.

## 4. Règles anti-doublon pendant la migration

- Un défaut = un `code` de check = une règle. Toute règle portée qui
  recoupe un check existant remplace ce check dans le même lot (pas de
  coexistence « ancien + nouveau » au-delà du lot).
- Aucun import `yourcut.catalogue` dans le produit, à aucun lot : portage
  relu ligne à ligne, prototype ensuite gelé. Le compteur cartographie
  reste la preuve (0 import, prototypes absorbés comptés par lot).
- Seuils : preset versionné uniquement ; incrémenter `version` du preset
  à chaque section ajoutée, sinon les rapports anciens deviennent
  incomparables.
- `unverified` obligatoire et honnête par règle (mesure non fiable,
  contenu réel non testé, appareil de Nlox non vérifié) — hérité du format
  actuel, non négociable.
- MCP `yourcut.*` : hors périmètre. Le socle reste local ; l'exposition
  MCP est la toute dernière étape (décision Nlox, cartographie §4.7).

## 5. Passe critique (critic-loop)

- **Double verdict** : le risque n°1. `analyze.py` juge déjà noir/gel/
  loudness/format ; porter `black_freeze`/`loudness_dynamics`/`container`
  sans retirer l'ancien code dans le même lot produit des rapports
  contradictoires. D'où lot 0 (refactor à comportement constant, golden
  diff) avant tout portage.
- **Dérive de seuils** : prototypes et presets ont des défauts indépendants
  (loudness ×3 sources). Sans la règle « preset seul », le même fichier
  passe ou échoue selon le chemin. Vérifier l'écart prototype/preset à
  chaque lot et le documenter dans le rapport de lot, pas ici.
- **Mesure réelle ≠ mesure déclarée** : les tests des prototypes prouvent
  le verdict sur entrées fabriquées, pas que FFmpeg produit cette mesure
  (av_sync surtout, flash, letterbox). Chaque lot exige donc un cas lavfi
  réel ; à défaut, `warn` + `unverified`, jamais `fail` bloquant.
- **Performance** : 24 règles × passes FFmpeg séparées = export ralenti.
  Passes partagées imposées (§2.1) ; mesurer le temps d'`analyze()` avant/
  après chaque lot sur un fichier de référence et le rapporter.
- **Faux positifs bloquants** : noir/gel intentionnels déjà gérés
  (`intentional`) ; toute nouvelle règle `fail` doit accepter l'équivalent
  (exception déclarée) ou rester `warn`. Un QC qui bloque un export valide
  sera contourné, puis ignoré.
- **Cas limites** : pas de piste audio, VFR, durée nulle, fichier corrompu
  (déjà `unreadable`), timecodes `Fraction` des prototypes vs secondes
  flottantes arrondies à 3 décimales du rapport actuel : convertir à la
  frontière de la règle, ne pas changer le format du rapport.
- **Ce qui ferait échouer chez Nlox** : seuils validés sur synthétique
  seulement. Avant de passer une règle en `fail` dans un preset livré :
  un vrai rendu YourCut + un Short réel passés au socle, verdicts relus.
  Non vérifiable depuis ce plan.

## 6. Limites de ce plan (evidence-based-completion)

- Fondé sur la cartographie (classification par noms, §6 de celle-ci) et
  une lecture ciblée : structure `yourcut/qa/`, signatures d'`analyze.py`/
  `runner.py`, preset shorts, en-têtes des 4 prototypes prioritaires +
  `qa_loudness_sim`/`audio_analyze_sim`. Les 24 contrats n'ont **pas** été
  lus en profondeur ; un prototype peut contenir moins (ou autre chose)
  que son nom — à confirmer au début de chaque lot, avant portage.
- Aucun test exécuté, aucun code modifié, aucun prototype branché :
  « réutilisable » est une hypothèse de forme commune, pas une preuve.
- Arbre en mouvement (266 fichiers non commités, +6 dossiers/minute lors
  de la cartographie) : recompter les `*_qc_sim` et relire `analyze.py`
  avant le lot 0 ; ce plan peut déjà être partiellement périmé.
- Effort non estimé en heures : dépend de la qualité réelle des contrats
  portés, inconnue sans lecture. Ordre et preuves, eux, sont fermes.
