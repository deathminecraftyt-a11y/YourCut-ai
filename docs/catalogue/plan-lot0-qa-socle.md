# Plan Lot 0 — Socle QA à comportement constant (golden diff)

- Date : 2026-12-21 ~16:55 CET. Source : `plan-socle-qc-unique.md` §3
  « Lot 0 — Socle sans changement de comportement » (lui-même issu de
  `cartographie-prototypes-integration.md` §4.3/§4.4/§5).
- Nature : **plan seulement, sans appliquer**. Aucun code modifié, aucun
  prototype porté ou branché, aucun commit/push, aucun MCP. Zone
  exclusive de cette tâche : ce fichier. Skills :
  `evidence-based-completion`, `critic-loop`. Détail d'exécution du
  lot 0 du plan socle : il ne doit engendrer ni `qa-plan-*`, ni
  `plan-corrections-*` ; la suite = le code et les goldens du lot.
- Objet du lot 0 (à exécuter plus tard, sur réservation de zone) :
  extraire les checks actuels de `yourcut/qa/analyze.py` en règles
  derrière un contrat + registre (`yourcut/qa/contract.py`,
  `yourcut/qa/rules/`), **à rapport JSON strictement identique**, prouvé
  par golden diff capturé **avant** le refactor. Aucun prototype
  `*_qc_sim` n'est porté à ce stade : c'est le lot 1+. Le lot 0 ne sert
  qu'à rendre les lots suivants sûrs (un défaut = un `code` = une règle,
  pas de double verdict ancien/nouveau).

## 1. État mesuré à l'écriture (preuves, pas des souvenirs)

- HEAD `1709a71`, arbre sale (agents parallèles). Dans la zone QA :
  **un seul fichier modifié non commité, `yourcut/qa/runner.py`** —
  conséquence directe pour le rollback (§7 : jamais `git checkout`).
- `yourcut/qa/` : `analyze.py` 272 l., `runner.py` 41 l.,
  `alpha_mire.py` 342 l. (hors socle, intouché), `__init__.py` exporte
  `analyze, load_preset, QaError, Runner`, `__main__.py` CLI
  (exit 0 pass/warn, 2 fail, 1 erreur d'environnement/`QaError`),
  presets `shorts-1080x1920-30.json` et `podcast-audio.json`
  (version 1, seuils : noir 0,5 s/pix_th 0,1/fail 2,0 s, gel 2,0 s
  −60 dB, silence 0,8 s −50 dB/leading 0,5 s, loudness −14/−16 LUFS
  ±1, fail ±2, true peak −1 dBTP).
- Baseline exécutée pour ce plan (lecture seule,
  `PYTHONDONTWRITEBYTECODE=1`, FFmpeg/ffprobe 9.1) :

  ```text
  $ python3 -m unittest yourcut.qa.tests.test_synthetic yourcut.qa.tests.test_alpha_mire
  ...............
  Ran 15 tests in 32.279s
  OK
  ```

  7 cas lavfi (`test_synthetic.py` : sain, noir, noir intentionnel,
  gel+silence −inf, écrêtage, mauvais format, corrompu) + 8 cas
  `test_alpha_mire.py`. C'est la baseline à re-prouver avant/après ;
  elle ne prouve rien sur contenu réel (cf. §9).
- Aucun consommateur produit n'importe `yourcut.qa.analyze` hors
  `yourcut/qa/` (grep : seuls `yourcut.qa_report` MCP/core, qui lisent
  des rapports stockés, et un commentaire catalogue). L'API à figer est
  donc : `analyze()`, `load_preset()`, CLI, format de rapport.

## 2. Périmètre

**Dans le lot 0** : `contract.py` (types `Check`, contexte, protocole
règle, registre ordonné), `rules/` (règles extraites des checks
actuels), `analyze.py` réduit à l'orchestration (preset, SHA256,
passes FFmpeg/ffprobe via `Runner`, parsing, assemblage du rapport),
golden tests nouveaux sous `yourcut/qa/tests/`.

**Hors lot 0, explicitement** : tout portage de prototype
`yourcut/catalogue/*_qc_sim` (lot 1+), tout nouvel import
`yourcut.catalogue` (compteur cartographie : reste 0), tout changement
de seuil/code/severité/texte `detail_fr`/version de preset, toute
« correction » des quirks listés §3.3, `runner.py`, `alpha_mire.py`,
presets, MCP `yourcut.*` (toute dernière étape, décision Nlox),
matrice/statuts catalogue (aucun statut ne change : le lot 0 ne prouve
aucune fonctionnalité nouvelle).

## 3. Comportement à figer (inventaire relu dans `analyze.py`)

### 3.1 Rapport et ordre

- Clés du rapport, dans l'ordre d'insertion actuel (la CLI sérialise
  sans trier) : `preset`, `preset_version`, `checks`, `unverified`
  (toujours `["Visionnage complet", "Langue de la voix", "Rendu sur
  l'appareil de Nlox"]`), puis selon le chemin `file_sha256`, `probe`,
  `loudness`, et `status` en dernier (`pass`/`warn`/`fail` = pire
  severité, `ok` 0 < `warn` 1 < `fail` 2, aucun check = `pass`).
- Check = `{"code", "severity", "detail_fr"}` + `start_s`/`end_s`
  **seulement si non-`None`**, arrondis à 3 décimales.
- Ordre d'émission des checks (comportement observable, à préserver
  exactement, le registre ne doit pas le réordonner) :
  `unreadable` (retour anticipé) → `duration_mismatch` →
  `resolution_mismatch` → `fps_mismatch` → `codec_mismatch` (vidéo) →
  `audio_missing`/`codec_mismatch` (audio) → `audio_format` →
  `decode_error` → `black_interval` (par segment) → `freeze_interval`
  → `silence`/`leading_silence` → `loudness_off_target` →
  `true_peak` → `clipping`.
- 15 codes au total : `unreadable`, `duration_mismatch`,
  `resolution_mismatch`, `fps_mismatch`, `codec_mismatch`,
  `audio_missing`, `audio_format`, `decode_error`, `black_interval`,
  `freeze_interval`, `silence`, `leading_silence`,
  `loudness_off_target`, `true_peak`, `clipping`. Chaque code doit
  apparaître dans au moins un golden (§5.3), sinon le refactor de sa
  règle n'est pas prouvé.
- Retours anticipés : fichier absent → `unreadable/fail`, **sans**
  `file_sha256` ni `probe` ; ffprobe illisible → `unreadable/fail`,
  **avec** `file_sha256`, sans `probe`. Les deux sont des goldens.
- Passes externes pour un fichier A/V complet : 7 appels `Runner`
  dans cet ordre — ffprobe, décodage complet (`-f null`), blackdetect,
  freezedetect, silencedetect, loudnorm, astats — argv inchangés,
  passes audio loudnorm/astats **séparées** (piège t17-b : astats après
  loudnorm mesurerait le signal normalisé). Aucune règle ne lance son
  propre FFmpeg ; la mesure reste dans l'orchestration au lot 0, seule
  la logique de verdict déménage dans les règles.
- `intentional` (recouvrement ≥ 80 % du segment) : noir intentionnel →
  check `black_interval/ok` émis ; gel intentionnel → **aucun** check ;
  silence intentionnel → **aucun** check. Asymétrie actuelle, figée
  telle quelle et golden-testée dans les trois cas.

### 3.2 Seuils et textes

Seuils uniquement depuis le preset (aucun défaut caché introduit dans
une règle), `version` des presets inchangée (aucune section ajoutée),
`detail_fr` déplacés **verbatim** (y compris formats `:.1f`/`:.2f`/
`:+.1f` et les valeurs interpolées : un diff de texte = un échec du
lot, pas une amélioration).

### 3.3 Quirks connus — figés, pas corrigés au lot 0

À documenter dans le rapport de lot, correction éventuelle = lot
séparé avec décision, jamais glissée dans le refactor :

- `loudness_off_target` : au-delà de `fail_tolerance_lu`, severité
  reste `warn` (le nom promet un `fail` qui n'existe pas) ; seul le
  −inf donne `fail`. `true_peak` : ≥ 0 dBTP `fail`, > max preset
  `warn`. `clipping` : peak ≥ 0 dB `fail`.
- `_validate_preset` ne valide pas tout (`black.fail_duration_s`,
  `freeze.noise_db`, `silence.leading_max_s`,
  `loudness.fail_tolerance_lu`, section `expected` non bornée) : un
  preset malformé peut lever `KeyError`/`TypeError` au lieu de
  `QaError`. Idem `int(audio["sample_rate"])` dans `audio_format`.
  Le lot 0 caractérise ces exceptions (test qui les constate), il ne
  les durcit pas.
- `load_preset` : id regex `[a-z0-9][a-z0-9_-]{0,63}`, confinement au
  dossier presets, `id` cohérent — comportement de sécurité figé,
  golden sur id invalide/traversée (`../`) → `QaError`.

## 4. Architecture cible du lot 0 (à créer à l'exécution, pas avant)

```text
yourcut/qa/
  analyze.py     # façade inchangée : signature, passes, parsing, rapport
  contract.py    # NOUVEAU : Check, QaContext, protocole Rule, registre
  rules/
    __init__.py  # registre ordonné (tuple figé, testé)
    expected.py  # duration/resolution/fps/codecs/audio_missing/audio_format
    decode.py    # decode_error
    intervals.py # black_interval + freeze_interval (intentional inclus)
    silence.py   # silence + leading_silence
    loudness.py  # loudness_off_target + true_peak + clipping
  runner.py      # inchangé (modif non commitée existante : ne pas écraser)
  presets/*.json # inchangés, version 1
  tests/
    test_synthetic.py   # inchangé (7 cas)
    test_alpha_mire.py  # inchangé (8 cas, garde anti-dommage collatéral)
    test_golden.py      # NOUVEAU : golden stub + lavfi (§5)
    golden/*.json       # NOUVEAU : rapports de référence capturés avant
```

- `Check` : dataclass gelée `code/severity/detail_fr/start_s/end_s`,
  `to_dict()` reproduisant exactement le dict actuel (clés optionnelles
  absentes si `None`, arrondi 3 décimales au même endroit).
- Règle = fonction pure `evaluate(ctx) -> list[Check]` ; `ctx` porte
  preset, probe, durée, `expected_duration_s`, `intentional` et les
  mesures déjà parsées (intervalles, loudness, peaks, returncode
  décodage). Aucune règle ne fait d'E/S, ne lit de fichier, ne lance de
  processus : testable par golden stub sans FFmpeg.
- Registre = tuple ordonné déclaratif ; `analyze()` appelle les règles
  dans la séquence §3.1 entre les passes de mesure. Pas de découverte
  dynamique/plugin au lot 0 (surface d'attaque et ordre non déterministe
  pour zéro bénéfice). Un test assert l'ordre du registre.
- Portage relu ligne à ligne depuis `analyze.py` (pas de réécriture
  « équivalente » de mémoire) ; chaque bloc déplacé garde ses constantes
  et ses textes. Si un bloc ne peut pas déménager sans changer un
  résultat, il reste dans `analyze.py` et le rapport de lot le dit —
  le lot 0 n'exige pas 100 % d'extraction, il exige 0 diff.

## 5. Golden diff — le cœur de la preuve

Principe : **capturer avant de toucher**, comparer après, diff exigé
**zéro**. Toute régénération de golden après le début du refactor
invalide la preuve (on ne déplace pas la cible) : régénération
uniquement par geste explicite hors CI (variable d'environnement ou
script dédié, jamais automatique dans le test), diff relu ligne à
ligne et justifié dans le rapport de lot.

### 5.1 Niveau A — golden stub (gate permanent, déterministe)

`analyze()` accepte déjà `runner=` : injecter un faux `Runner`
(`ffmpeg`/`ffprobe` chaînes factices, `run(binary, args)` renvoyant des
réponses canned `returncode/stdout/stderr` et **journalisant les
appels**). C'est le gate qui tourne partout, sans FFmpeg, en < 1 s :

- Comparaison **stricte** : rapport parsé égal au golden JSON **et**
  ordre des clés du rapport et de chaque check égal **et** séquence
  d'appels (binaire + argv) égale au journal golden — prouve à la fois
  le verdict, le format et qu'aucune passe n'a été ajoutée/retirée/
  réordonnée (performance constante par construction).
- Cas : base saine complète ; fichier absent ; ffprobe illisible ;
  durée warn puis fail ; format faux complet (résolution+fps+codec
  vidéo+codec audio+audio_format) ; `audio_missing` ; `decode_error` ;
  noir warn/fail/intentionnel-ok ; gel warn + gel intentionnel absent ;
  silence fail (piste muette)/leading/warn/intentionnel absent ;
  loudness −inf fail ; loudness warn bande tolérance ; loudness warn
  au-delà de `fail_tolerance_lu` (quirk §3.3) ; true_peak warn puis
  fail ; clipping fail ; preset podcast (attendus `null` : pas de
  check résolution/fps/codec) ; preset id invalide → `QaError`.
  Les réponses canned de base sont mutées une à une par cas pour
  isoler chaque branche.
- Limite assumée : le stub prouve le verdict sur stderr fabriqués, pas
  que FFmpeg réel produit ces stderr — d'où le niveau B.

### 5.2 Niveau B — golden lavfi (preuve réelle, même session)

Les 6 fichiers synthétiques existants (recettes de `test_synthetic.py`
reprises telles quelles) + les appels : sain avec
`expected_duration_s=3`, noir, noir intentionnel, gel+silence,
écrêtage, mauvais format, corrompu, et sain sous preset podcast —
8 rapports + codes de sortie CLI (0/2) sur sain et noir.

- Capture **avant** refactor et comparaison **après** sur les **mêmes
  fichiers générés une seule fois** (conservés le temps du lot),
  même machine, même FFmpeg : alors le rapport complet est comparable
  tel quel, `file_sha256` et flottants loudness inclus, diff zéro
  exigé. Les deux sorties (avant/après) sont jointes au rapport de lot.
- En régression permanente (CI, autre machine/FFmpeg), la régénération
  lavfi rend `file_sha256` et les micro-flottants non reproductibles :
  le test permanent compare donc avec normalisation **explicite et
  fermée** — `file_sha256` retiré (mais asserté présent, hex 64),
  `loudness.*` et valeurs numériques de `detail_fr` comparées via
  `status` + liste ordonnée `(code, severity, start_s, end_s)` à
  ±0,05 s près. Toute autre normalisation est interdite : si un champ
  diffère hors de cette liste, le test échoue, on n'élargit pas la
  liste en silence.
- Aucun binaire média commité pour le golden (cohérent P1-8 de la
  checklist catalogue : pas de binaires dans git sans décision).

### 5.3 Couverture des codes

Le rapport de lot contient le tableau code → cas golden (A et/ou B)
pour les 15 codes §3.1. Un code sans golden = règle non prouvée =
lot non terminé, même si les tests existants passent.

## 6. Étapes d'exécution (ordre imposé, portes entre étapes)

1. **Réserver et re-mesurer** : réserver `yourcut/qa/**` dans le
   journal partagé (un seul écrivain) ; re-mesurer HEAD, statut git de
   la zone, relire `analyze.py` (l'arbre bouge : ce plan peut être
   partiellement périmé). Porte : aucun autre agent sur la zone.
2. **Snapshot de rollback** : manifeste SHA-256 de `yourcut/qa/**`
   (hors `__pycache__`) + copie intégrale du dossier hors arbre de
   travail. Porte : hash de la copie = manifeste (§7).
3. **Baseline** : relancer les 15 tests existants, sortie capturée.
   Porte : vert, sinon arrêter (on ne refactor pas sur du rouge) et
   rapporter l'échec tel quel.
4. **Golden avant** : écrire `test_golden.py` + capturer
   `tests/golden/*.json` et les 8 rapports lavfi **avec le code
   actuel non modifié** ; vérifier que le test golden passe sur le code
   d'origine (un golden qui échoue avant refactor est un bug du test).
   Porte : golden vert sur l'ancien code, tableau §5.3 complet.
5. **Refactor** : créer `contract.py` + `rules/`, déplacer les verdicts
   règle par règle, `analyze.py` garde passes/parsing/assemblage.
   Aucun autre fichier touché ; `git diff --stat` relu à chaque règle.
6. **Preuves après** (§6.1) : golden A strict, golden B même session,
   15 tests existants, CLI, temps d'`analyze()` avant/après.
   Porte : diff zéro partout, sinon §7 (rollback ou correction du
   refactor — jamais ajustement du golden/seuil/texte pour faire
   passer).
7. **Rapport de lot** : preuves collées, tableau des codes, quirks
   confirmés, non-vérifié explicite. Commit seulement si le lot est
   autorisé à committer à ce moment-là, staging nominatif
   (`yourcut/qa/` uniquement, jamais `git add -A`), message indiquant
   « comportement constant, golden diff zéro ». Push/MCP : hors lot.

### 6.1 Commandes de preuve (sorties réelles jointes au rapport)

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.qa.tests.test_golden -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.qa.tests.test_synthetic yourcut.qa.tests.test_alpha_mire -v
python3 -m yourcut.qa <sain.mp4> ; echo exit=$?      # 0 attendu
python3 -m yourcut.qa <noir.mp4> ; echo exit=$?      # 2 attendu
grep -rn "yourcut.catalogue\|from ..catalogue\|from .catalogue" yourcut/qa/ --include='*.py'   # 0 résultat
git diff --stat -- yourcut/qa                        # périmètre relu
```

Critères d'acceptation, tous requis : golden A diff zéro (rapport +
ordre des clés + journal d'appels) ; golden B diff zéro même session ;
15 tests existants verts (7+8, compteurs nommés) ; CLI exit 0/2
inchangés ; 0 import catalogue ; presets et `runner.py`/`alpha_mire.py`
hash inchangés vs manifeste étape 2 ; temps médian d'`analyze()` sur
le fichier sain (3 runs avant / 3 après, même machine) rapporté, sans
régression au-delà du bruit de mesure — le journal d'appels identique
est la preuve principale, le temps est un contrôle. Un build/CI vert
seul ne suffit pas : la surface réelle ici = rapports JSON + CLI.

## 7. Rollback

- **Déclencheurs** : golden diff non nul non expliqué par un bug du
  test prouvé avant refactor ; un des 15 tests casse ; journal d'appels
  différent ; périmètre diff qui déborde de `yourcut/qa/` ; un autre
  agent a écrit dans la zone pendant le lot.
- **Procédure** : restaurer `yourcut/qa/` depuis le snapshot étape 2
  (copie + vérification manifeste hash par hash), supprimer les
  fichiers créés (`contract.py`, `rules/`, `test_golden.py`,
  `golden/`) s'ils ne sont pas dans le snapshot. **Jamais**
  `git checkout -- yourcut/qa` : il écraserait la modification non
  commitée préexistante de `runner.py` (§1) et tout travail parallèle
  non commité dans la zone. Si le lot a été commité entre-temps :
  `git revert` du seul commit du lot, jamais de push forcé sans
  approbation explicite de Nlox.
- **Preuve de rollback** : après restauration, manifeste conforme +
  les 15 tests relancés verts + golden (s'il est conservé) vert sur le
  code restauré. Un rollback non re-prouvé n'est pas terminé.
- Le snapshot et le manifeste sont conservés jusqu'à acceptation du
  lot suivant (lot 1), puis archivés selon la décision sauvegarde
  P0-1 de la checklist catalogue — pas supprimés en silence.

## 8. Passe critique (critic-loop)

- **Golden qui grave les bugs** : le diff zéro fige aussi les quirks
  §3.3. C'est voulu au lot 0 (séparer refactor et correction), mais le
  rapport de lot doit les nommer pour qu'ils ne deviennent pas
  « comportement voulu » par oubli ; chaque quirk corrigé plus tard
  exigera un diff golden assumé et relu.
- **Stub ≠ réel** : les stderr canned peuvent diverger des formats
  FFmpeg futurs (blackdetect/loudnorm/astats parsés par regex). Le
  niveau B couvre le FFmpeg de la machine ; un changement de version
  FFmpeg en CI peut casser le parsing sans que le stub le voie —
  limite à écrire dans le rapport, pas à masquer.
- **Ordre et doublons** : le risque n°1 des lots suivants est le double
  verdict (ancien check + règle portée). Le lot 0 le prévient par le
  registre unique et le journal d'appels ; tout lot ultérieur qui
  remplace un check doit retirer l'ancien dans le même lot.
- **Flottants et locale** : `detail_fr` formate des flottants ;
  comparaison stricte niveau A, normalisation fermée niveau B (§5.2).
  Ne jamais comparer des JSON sérialisés en texte sans passer par le
  parsé + ordre des clés (espaces/échappements ≠ comportement).
- **Sécurité** : aucune nouvelle surface — pas de shell, pas de chemin
  libre nouveau, `Runner` et `load_preset` intacts, règles pures sans
  E/S. Le faux `Runner` des tests ne doit jamais être importable par le
  produit (reste dans `tests/`).
- **Performance** : 7 passes inchangées prouvées par journal ; le coût
  ajouté est des appels de fonctions pures, négligeable devant FFmpeg.
  Le vrai risque perf est aux lots 1+ (règles × passes), traité par les
  passes partagées du plan socle §2.1.
- **Cas limites** : pas de piste audio, pas de piste vidéo (preset
  podcast sur fichier audio seul : black/freeze sautés, à golden-
  tester en stub), durée nulle, VFR (`avg_frame_rate` 0/0 → fps
  `None` → `fps_mismatch` si attendu), fichier corrompu
  (`decode_error` ou `unreadable` selon le point de rupture),
  `intentional` vide/`None`. Chacun a un cas stub ou est listé
  non-vérifié dans le rapport de lot.
- **Ce qui ferait échouer chez Nlox** : rien de visible si le diff est
  zéro — c'est le but. L'échec réel serait un lot 0 « presque constant »
  qui change un seuil ou un texte en passant ; d'où la porte dure §6.6.

## 9. Limites et non-vérifié (evidence-based-completion)

- Ce plan est fondé sur la lecture de `plan-socle-qc-unique.md`,
  `analyze.py`/`runner.py`/`__init__`/`__main__`/`README.md` de
  `yourcut/qa/`, les 2 presets, `test_synthetic.py`, et l'exécution de
  la baseline 15 tests (§1). Les prototypes `*_qc_sim` n'ont **pas**
  été relus ici : hors périmètre du lot 0, à confirmer au lot 1.
- Aucun golden n'existe encore, aucun refactor n'est fait : « diff
  zéro » est le critère d'acceptation du lot, pas un résultat acquis.
- Non vérifié et hors lot 0 : seuils sur contenu réel (vrai rendu
  YourCut, Short réel), rendu sur l'appareil de Nlox, Windows/macOS,
  binaire release, CI (le golden A est conçu pour y tourner, mais
  aucun run CI n'est promis par ce plan), exposition MCP.
- Arbre en mouvement : HEAD, statut de `runner.py` et compteurs de
  tests valent à l'instantané §1 ; re-mesurer à l'étape 1 de
  l'exécution. Effort non estimé en heures : le découpage est petit et
  borné (272 lignes source), le risque est dans la preuve, pas le volume.
- Décisions qui restent à Nlox / au coordinateur : quand exécuter le
  lot 0 (après gel/sauvegarde P0-1 de la checklist catalogue si elle
  s'applique à cette zone), commit ou non à la fin du lot, et le sort
  des quirks §3.3 dans un lot ultérieur.
