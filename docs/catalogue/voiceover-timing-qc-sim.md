# Prototype — Contrat QC timing voix off IA simulé

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/voiceover_timing_qc_sim/` (`qc.py`, `fixtures.py`,
`__init__.py`, `__main__.py`, `tests/test_voiceover_timing_qc.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push,
aucun audio réel, aucune synthèse, aucune correction appliquée** :
grep vérifié, 0 référence à `voiceover_timing_qc_sim` hors de sa zone
dans `yourcut/`. Le MCP Quantum unique reste la toute dernière étape ;
rien ici ne le touche. Aucun statut de la matrice 1320 n'est promu.

## Objet

QC **déclaratif** du timing d'une voix off déjà décrite par une IA ou
un script : segments bornés et ordonnés (début/fin exacts en ms
entières), nombre de mots exact **ou** texte borné (compté en mots
par espaces, puis oublié — jamais recopié dans la sortie ni dans une
erreur), débit mots/minute déclaré, alignement aux bornes de plans
déclarés. Le prototype ne mesure aucun audio : il contrôle la
cohérence des déclarations. L'analyse d'une vraie piste voix, la
synthèse TTS et toute retouche restent hors périmètre et à prouver
séparément.

## Contrat d'entrée (fail-closed)

Objet JSON-like, champs exacts uniquement :

- `duration_ms` (entier, 1 à 14 400 000), `segments` (liste de 1 à
  1 000), `shots` optionnel (0 à 1 000 plans), `declared_wpm`
  optionnel (30 à 600), `thresholds` optionnel.
- Segment : `segment_id` opaque ASCII (`[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}`),
  `start_ms`, `end_ms`, exactement un de `word_count` (1 à 1 000) ou
  `text` (1 à 2 000 caractères, sans caractère de contrôle, sans
  motif de chemin/URL), `shot_id` opaque optionnel.
- Plan : `shot_id`, `start_ms`, `end_ms`.
- Seuils (défauts) : `min_wpm` 110, `max_wpm` 190, `max_pause_ms`
  3 000, `min_pause_ms` 120, `max_shot_outside_ms` 250,
  `min_coverage_permille` 0,
  `max_declared_wpm_deviation_permille` 100.

Refus nommés (`VoiceoverTimingQcRefusal.code`, aucune valeur fournie
échoée, seul un chemin de champ à indices) : `UNKNOWN_FIELD`,
`MISSING_FIELD`, `FORBIDDEN_PATH_FIELD` / `FORBIDDEN_PATH_VALUE`
(chemin, URL, fichier — où qu'ils apparaissent, récursif),
`FORBIDDEN_AUTO_ACTION_FIELD` (synthèse, TTS, clonage, rendu,
correction/retiming automatique), `BOOLEAN_AS_NUMBER` (booléen
déguisé), `FLOAT_NOT_ALLOWED` (tout flottant, même entier, NaN,
infini), `INTEGER_REQUIRED` (chaîne numérique incluse),
`VALUE_OUT_OF_BOUNDS`, `SEGMENTS_EMPTY` / `TOO_MANY_SEGMENTS` /
`TOO_MANY_SHOTS`, `SEGMENTS_OUT_OF_ORDER`, `SEGMENT_OVERLAP`,
`DUPLICATE_SEGMENT_ID`, `SEGMENT_OUT_OF_DURATION`,
`SEGMENT_EMPTY_RANGE`, `WORD_COUNT_AND_TEXT_BOTH_PRESENT`,
`WORD_COUNT_OR_TEXT_REQUIRED`, `TEXT_OUT_OF_BOUNDS`,
`TEXT_CONTROL_CHARACTER`, `ID_NOT_OPAQUE`, `UNKNOWN_SHOT_REFERENCE`,
`DUPLICATE_SHOT_ID`, `SHOTS_OUT_OF_ORDER`, `SHOT_OVERLAP`,
`SHOT_OUT_OF_DURATION`, `SHOT_EMPTY_RANGE`, `WPM_RANGE_INVERTED`,
`PAUSE_RANGE_INVERTED`, `PAYLOAD_TOO_DEEP` (profondeur > 8),
`NON_STRING_FIELD`, types d'objet/liste incorrects. Les tuples sont
refusés (contrat JSON-like : listes seulement).

## Calculs exacts et verdict

Aucun flottant en sortie : chaque ratio est une fraction réduite
`{numerator, denominator, milli}` (`milli` = valeur × 1 000 arrondie
demi-supérieur, entier).

- Par segment : durée, mots, débit mots/min exact, écarts bruts aux
  bornes du plan associé (`shot_start_offset_ms`,
  `shot_end_offset_ms`) et dépassement hors bornes
  (`shot_outside_ms` = partie du segment hors du plan).
- Pauses : initiale, finale, et chaque pause interne.
- Couverture parole/durée en pour mille exact ; débit global sur le
  temps de parole et sur la durée totale ; écart au débit déclaré en
  pour mille exact.
- Pire segment : plus grand dépassement relatif hors
  [`min_wpm`, `max_wpm`] ; si tous passent, le plus proche d'un bord
  (égalité : le premier).
- Violations : `RATE_TOO_SLOW`, `RATE_TOO_FAST`, `PAUSE_TOO_LONG`
  (interne), `SHOT_BOUNDS_EXCEEDED` (dépassement >
  `max_shot_outside_ms`), `COVERAGE_TOO_LOW`,
  `DECLARED_WPM_DEVIATION`.
- Avertissements : `RATE_NEAR_LIMIT` (à 5 % de la plage d'un bord),
  `PAUSE_VERY_SHORT` (0 < pause < `min_pause_ms`),
  `LEADING_PAUSE_LONG`, `TRAILING_PAUSE_LONG`, `SEGMENT_WITHOUT_SHOT`
  (plans déclarés mais segment non associé).
- Verdict calculé : `fail` si ≥ 1 violation, `review` si seulement
  des avertissements, `pass` sinon.
- Sortie = **proposition de revue seulement** : `proposal_only: true`,
  `applied: false` toujours ; `review_actions` suggère des revues
  (dont une plage de durée indicative par segment hors débit),
  jamais appliquées, aucun texte réécrit, aucun timing modifié.
- Bornes de sortie : violations ≤ 100, avertissements ≤ 50, actions
  ≤ 100, chacune avec `*_total` et `*_truncated` signalant toute
  troncature. Fonction pure : entrée jamais mutée, résultat
  déterministe et idempotent.

## Fixtures déterministes (`fixtures.py`)

- `clean_voiceover()` : 4 segments à 150 mots/min (un en texte borné),
  pauses saines, plans alignés, débit déclaré exact → `pass`.
- `broken_voiceover()` : débit trop rapide puis trop lent, pause de
  8 s, débordement de plan, couverture et écart au déclaré hors
  seuils → `fail`, 6 violations, pire segment `seg-rapide`.

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.voiceover_timing_qc_sim.tests.test_voiceover_timing_qc
Ran 28 tests in 0.082s
OK
$ python3 -m py_compile yourcut/catalogue/voiceover_timing_qc_sim/{qc,fixtures,__init__,__main__}.py .../tests/test_voiceover_timing_qc.py
PY_COMPILE_OK
$ python3 -m yourcut.catalogue.voiceover_timing_qc_sim
{"applied": false, "fixture": "clean", "verdict": "pass", ...}
{"applied": false, "fixture": "broken", "verdict": "fail",
 "violation_codes": ["RATE_TOO_FAST", "SHOT_BOUNDS_EXCEEDED",
  "RATE_TOO_SLOW", "PAUSE_TOO_LONG", "COVERAGE_TOO_LOW",
  "DECLARED_WPM_DEVIATION"], "worst_segment_id": "seg-rapide", ...}
```

## Critic-loop (relecture adversariale, corrigée et testée)

1. Un nom de champ inconnu était échoé dans l'erreur : un champ
   nommé comme un secret aurait fui. Corrigé : l'erreur ne cite que
   le chemin à indices ; test `test_unknown_field_name_never_echoed`.
2. Le scan récursif des champs interdits reprenait les noms de clés
   fournis dans le chemin d'erreur. Corrigé : seuls les noms
   constants des champs interdits sont cités.
3. Une imbrication très profonde levait `RecursionError` au lieu
   d'un refus nommé. Corrigé : `PAYLOAD_TOO_DEEP` au-delà de 8
   niveaux ; test dédié.
4. Vérifiés aussi : plage de durée suggérée toujours ordonnée même
   avec des seuils quasi égaux (399/400), troncature des
   avertissements signalée, texte secret jamais échoé, booléens et
   flottants refusés partout.

## Limites et non-vérifiés

- Déclaratif seulement : aucun audio écouté/mesuré, la fidélité des
  durées et mots déclarés à une vraie voix off n'est pas vérifiée.
- Comptage de mots = séparation par espaces : nombres, abréviations,
  élisions et langues sans espaces ne sont pas modélisés.
- Seuils par défaut indicatifs (110–190 mots/min), non validés sur
  de vraies voix ni par Nlox ; identifiants ASCII seulement.
- Aucun câblage produit/MCP, aucune UI, aucun statut matrice promu.
